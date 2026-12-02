"""
[T04 - P2PKH Implementation | Phụ trách: Nguyên]
Triển khai `IP2PKHService` cho giao dịch Pay-to-Public-Key-Hash trên Bitcoin Testnet.
"""

import os
from typing import Optional, Sequence

from src.config import DEFAULT_CONFIG
from src.exceptions import (
    InvalidAddressError,
    InvalidKeyError,
    ScriptSigningError,
    ScriptVerificationError,
    TransactionBuildError,
    UTXONotFoundError,
)
from src.interfaces import ICoreBitcoinService, IP2PKHService
from src.models import (
    BroadcastResult,
    KeyPairInfo,
    ScriptType,
    SignedTransactionResult,
    TxInputSpec,
    TxOutputSpec,
    UTXO,
)

from bitcoin.core import CMutableTransaction, CMutableTxIn, CMutableTxOut, b2lx  # noqa: E402
from bitcoin.core.script import (  # noqa: E402
    OP_CHECKSIG,
    OP_DUP,
    OP_EQUALVERIFY,
    OP_HASH160,
    SIGHASH_ALL,
    CScript,
    SignatureHash,
)
from bitcoin.wallet import CBitcoinSecret, P2PKHBitcoinAddress  # noqa: E402


_SECP256K1_ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


class P2PKHService(IP2PKHService):
    """Triển khai nghiệp vụ P2PKH cho Task 1."""

    def __init__(self, core_service: ICoreBitcoinService) -> None:
        self.core = core_service

    def _keypair_from_secret(self, secret: CBitcoinSecret) -> KeyPairInfo:
        address = P2PKHBitcoinAddress.from_pubkey(secret.pub)
        return KeyPairInfo(
            private_key_wif=str(secret),
            public_key_hex=bytes(secret.pub).hex(),
            address=str(address),
            network=DEFAULT_CONFIG.network,
        )

    def generate_keypair(self, secret_bytes: Optional[bytes] = None) -> KeyPairInfo:
        if secret_bytes is None:
            raw_secret = os.urandom(32)
        else:
            if not isinstance(secret_bytes, (bytes, bytearray)) or len(secret_bytes) != 32:
                raise InvalidKeyError("secret_bytes phải có đúng 32 bytes.")
            raw_secret = bytes(secret_bytes)

        scalar = int.from_bytes(raw_secret, "big")
        if not (1 <= scalar < _SECP256K1_ORDER):
            raise InvalidKeyError("secret_bytes nằm ngoài khoảng khóa hợp lệ của secp256k1 (1 <= k < n).")

        try:
            secret = CBitcoinSecret.from_secret_bytes(raw_secret)
        except Exception as exc:
            raise InvalidKeyError(f"Không thể tạo khóa bí mật từ secret_bytes: {exc}") from exc

        return self._keypair_from_secret(secret)

    def load_keypair_from_wif(self, wif: str) -> KeyPairInfo:
        if not isinstance(wif, str) or not wif.strip():
            raise InvalidKeyError("Chuỗi WIF không được rỗng.")

        try:
            secret = CBitcoinSecret(wif.strip())
        except Exception as exc:
            raise InvalidKeyError(f"WIF không hợp lệ cho mạng {DEFAULT_CONFIG.network}: {exc}") from exc

        return self._keypair_from_secret(secret)

    def build_locking_script(self, p2pkh_address: str) -> CScript:
        if not isinstance(p2pkh_address, str) or not p2pkh_address.strip():
            raise InvalidAddressError("Địa chỉ P2PKH không được rỗng.")

        try:
            addr = P2PKHBitcoinAddress(p2pkh_address.strip())
        except Exception as exc:
            raise InvalidAddressError(f"Địa chỉ P2PKH không hợp lệ: {p2pkh_address}") from exc

        return CScript([OP_DUP, OP_HASH160, bytes(addr), OP_EQUALVERIFY, OP_CHECKSIG])

    def build_unlocking_script(
        self,
        signature_with_hashtype: bytes,
        public_key_bytes: bytes,
    ) -> CScript:
        if not isinstance(signature_with_hashtype, (bytes, bytearray)) or len(signature_with_hashtype) == 0:
            raise ScriptSigningError("Chữ ký (kèm hashtype) không được rỗng.")
        if not isinstance(public_key_bytes, (bytes, bytearray)) or len(public_key_bytes) not in (33, 65):
            raise ScriptSigningError("Public key phải là dạng compressed (33 bytes) hoặc uncompressed (65 bytes).")

        return CScript([bytes(signature_with_hashtype), bytes(public_key_bytes)])

    def create_signed_transaction(
        self,
        txins: Sequence[CMutableTxIn],
        txouts: Sequence[CMutableTxOut],
        private_keys: Sequence[CBitcoinSecret],
    ) -> CMutableTransaction:
        if not txins:
            raise TransactionBuildError("Giao dịch phải có ít nhất 1 input.")
        if not txouts:
            raise TransactionBuildError("Giao dịch phải có ít nhất 1 output.")
        if len(txins) != len(private_keys):
            raise ScriptSigningError(
                f"Số lượng private_keys ({len(private_keys)}) phải khớp với số lượng txins ({len(txins)})."
            )

        tx = CMutableTransaction(list(txins), list(txouts))

        for idx, (txin, secret) in enumerate(zip(tx.vin, private_keys)):
            if not isinstance(secret, CBitcoinSecret):
                raise InvalidKeyError(f"private_keys[{idx}] phải là CBitcoinSecret.")

            sender_addr = str(P2PKHBitcoinAddress.from_pubkey(secret.pub))
            locking_script = self.build_locking_script(sender_addr)
            try:
                sighash = SignatureHash(locking_script, tx, idx, SIGHASH_ALL)
                signature_with_hashtype = secret.sign(sighash) + bytes([SIGHASH_ALL])
            except Exception as exc:
                raise ScriptSigningError(f"Ký input {idx} thất bại: {exc}") from exc

            txin.scriptSig = self.build_unlocking_script(signature_with_hashtype, bytes(secret.pub))

        return tx

    def spend_locked_funds(
        self,
        private_key_wif: str,
        destination_address: str,
        amount_satoshis: int,
        utxo: Optional[UTXO] = None,
        fee_satoshis: Optional[int] = None,
        auto_broadcast: bool = False,
    ) -> tuple[SignedTransactionResult, Optional[BroadcastResult]]:
        if amount_satoshis < DEFAULT_CONFIG.dust_threshold_satoshis:
            raise TransactionBuildError(
                f"Số tiền gửi (amount_satoshis={amount_satoshis}) phải >= ngưỡng dust "
                f"({DEFAULT_CONFIG.dust_threshold_satoshis} satoshis)."
            )
        if fee_satoshis is not None and fee_satoshis < 0:
            raise TransactionBuildError("Phí giao dịch (fee_satoshis) không được âm.")

        key_info = self.load_keypair_from_wif(private_key_wif)
        secret = CBitcoinSecret(private_key_wif.strip())

        utxos = [utxo] if utxo is not None else self.core.fetch_utxos(key_info.address)
        if not utxos:
            raise UTXONotFoundError(f"Không tìm thấy UTXO khả dụng cho địa chỉ {key_info.address}.")

        if fee_satoshis is not None:
            fee = fee_satoshis
            selected, change = self.core.select_utxos(utxos, amount_satoshis, fee)
        else:
            num_inputs_est = 1
            while True:
                fee = self.core.estimate_fee(num_inputs_est, 2, ScriptType.P2PKH)
                selected, change = self.core.select_utxos(utxos, amount_satoshis, fee)
                if len(selected) == num_inputs_est:
                    break
                num_inputs_est = len(selected)

        txins = [self.core.create_txin(item.txid, item.vout) for item in selected]
        txouts = [self.core.create_txout(amount_satoshis, destination_address)]
        out_specs = [
            TxOutputSpec(
                destination_address=destination_address,
                amount_satoshis=amount_satoshis,
                is_change=False,
            )
        ]

        # Tránh tạo dust output < 546 satoshis bằng cách gộp phần dư nhỏ vào phí miner
        if change >= DEFAULT_CONFIG.dust_threshold_satoshis:
            txouts.append(self.core.create_txout(change, key_info.address))
            out_specs.append(
                TxOutputSpec(
                    destination_address=key_info.address,
                    amount_satoshis=change,
                    is_change=True,
                )
            )
            actual_fee = fee
        else:
            actual_fee = fee + change

        signed_tx = self.create_signed_transaction(txins, txouts, [secret] * len(txins))

        sender_locking_script = self.build_locking_script(key_info.address)
        for idx, (txin, item) in enumerate(zip(signed_tx.vin, selected)):
            if item.script_pubkey_hex:
                try:
                    expected_script = CScript(bytes.fromhex(item.script_pubkey_hex))
                except ValueError as exc:
                    raise TransactionBuildError(
                        f"script_pubkey_hex không hợp lệ tại input {idx}: {exc}"
                    ) from exc
            else:
                expected_script = sender_locking_script

            eval_res = self.core.verify_input_script(txin.scriptSig, expected_script, signed_tx, idx)
            if not eval_res.is_valid:
                raise ScriptVerificationError(
                    f"Xác minh P2PKH script thất bại tại input {idx}: {eval_res.error_reason}"
                )

        raw_tx_hex = self.core.serialize_tx(signed_tx)
        signed_result = SignedTransactionResult(
            txid=b2lx(signed_tx.GetTxid()),
            raw_tx_hex=raw_tx_hex,
            script_type=ScriptType.P2PKH,
            inputs=[
                TxInputSpec(
                    txid=item.txid,
                    vout=item.vout,
                    value_satoshis=item.value_satoshis,
                    script_pubkey_hex=item.script_pubkey_hex or sender_locking_script.hex(),
                )
                for item in selected
            ],
            outputs=out_specs,
            fee_satoshis=actual_fee,
            vsize_bytes=len(signed_tx.serialize()),
            unlocking_scripts_hex=[vin.scriptSig.hex() for vin in signed_tx.vin],
        )

        broadcast_result = self.core.broadcast_tx(signed_tx) if auto_broadcast else None
        return signed_result, broadcast_result
