"""
[T05 - Multisignature Implementation | Phụ trách: Huy]
Triển khai `IMultisigService` (Task 2 - Lab 02):
- Sinh 2 cặp khóa, tạo 2-of-2 Redeem Script (`OP_2 <pubkey1> <pubkey2> OP_2 OP_CHECKMULTISIG`)
- Suy ra địa chỉ P2SH Testnet & tạo Locking Script (`OP_HASH160 <scriptHash> OP_EQUAL`)
- Ký giao dịch đa chữ ký & tạo Unlocking Script (`OP_0 <sig1> <sig2> <redeem_script>`)
- Luồng chi tiêu quỹ P2SH Multisig trọn gói `spend_locked_funds` qua `ICoreBitcoinService`.
"""

import os
from typing import Optional, Sequence

from src.config import DEFAULT_CONFIG, AppConfig
from src.core.compat import ensure_bitcoinlib_compat

ensure_bitcoinlib_compat()

from src.exceptions import (  # noqa: E402
    InsufficientFundsError,
    InvalidAddressError,
    InvalidKeyError,
    ScriptSigningError,
    ScriptVerificationError,
    TransactionBuildError,
)
from src.interfaces import ICoreBitcoinService, IMultisigService  # noqa: E402
from src.models import (  # noqa: E402
    BroadcastResult,
    KeyPairInfo,
    MultisigWalletInfo,
    ScriptType,
    SignedTransactionResult,
    TxInputSpec,
    TxOutputSpec,
    UTXO,
)

from bitcoin.core import CMutableTransaction, CMutableTxIn, CMutableTxOut, b2lx, x  # noqa: E402
from bitcoin.core.script import (  # noqa: E402
    CScript,
    OP_0,
    OP_2,
    OP_CHECKMULTISIG,
    OP_EQUAL,
    OP_HASH160,
    SIGHASH_ALL,
    SignatureHash,
)
from bitcoin.wallet import CBitcoinSecret, P2PKHBitcoinAddress, P2SHBitcoinAddress  # noqa: E402

# Tham số đường cong secp256k1 và giới hạn kích thước phần tử Bitcoin Script
_SECP256K1_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_SECP256K1_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_MAX_SCRIPT_ELEMENT_SIZE = 520


def _validate_secret_bytes(secret_bytes: bytes, label: str) -> bytes:
    """Kiểm tra khóa bí mật 32 bytes hợp lệ trong miền giá trị [1, N - 1] của secp256k1."""
    if not isinstance(secret_bytes, (bytes, bytearray)):
        raise InvalidKeyError(f"{label} phải là kiểu bytes hoặc bytearray.")
    raw = bytes(secret_bytes)
    if len(raw) != 32:
        raise InvalidKeyError(f"{label} phải dài đúng 32 bytes (nhận được {len(raw)} bytes).")
    scalar = int.from_bytes(raw, "big")
    if not (1 <= scalar < _SECP256K1_N):
        raise InvalidKeyError(f"{label} nằm ngoài miền hợp lệ [1, N - 1] của đường cong secp256k1.")
    return raw


def _validate_pubkey_bytes(pubkey_bytes: bytes, label: str) -> bytes:
    """Kiểm tra public key SEC1 (33 bytes compressed hoặc 65 bytes uncompressed) thuộc đường cong secp256k1."""
    if not isinstance(pubkey_bytes, (bytes, bytearray)):
        raise InvalidKeyError(f"{label} phải là kiểu bytes hoặc bytearray.")
    pk = bytes(pubkey_bytes)
    if len(pk) == 33 and pk[0] in (0x02, 0x03):
        x_coord = int.from_bytes(pk[1:], "big")
        if not (1 <= x_coord < _SECP256K1_P):
            raise InvalidKeyError(f"{label} có tọa độ X ngoài phạm vi secp256k1.")
        rhs = (pow(x_coord, 3, _SECP256K1_P) + 7) % _SECP256K1_P
        # Kiểm tra rhs là thặng dư bậc hai mod p bằng tiêu chuẩn Euler
        if pow(rhs, (_SECP256K1_P - 1) // 2, _SECP256K1_P) != 1:
            raise InvalidKeyError(f"{label} không phải điểm hợp lệ trên đường cong secp256k1.")
        return pk

    if len(pk) == 65 and pk[0] == 0x04:
        x_coord = int.from_bytes(pk[1:33], "big")
        y_coord = int.from_bytes(pk[33:65], "big")
        if not (1 <= x_coord < _SECP256K1_P and 1 <= y_coord < _SECP256K1_P):
            raise InvalidKeyError(f"{label} có tọa độ (X, Y) ngoài phạm vi secp256k1.")
        lhs = pow(y_coord, 2, _SECP256K1_P)
        rhs = (pow(x_coord, 3, _SECP256K1_P) + 7) % _SECP256K1_P
        if (lhs - rhs) % _SECP256K1_P != 0:
            raise InvalidKeyError(f"{label} không nằm trên đường cong secp256k1.")
        return pk

    raise InvalidKeyError(
        f"{label} sai định dạng public key SEC1 (cần 33 bytes nén 0x02/0x03 hoặc 65 bytes 0x04, nhận {len(pk)} bytes)."
    )


def _extract_2of2_pubkeys(redeem_script: CScript) -> tuple[bytes, bytes]:
    """Giải mã và kiểm tra cấu trúc chuẩn `OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG`."""
    if not isinstance(redeem_script, (CScript, bytes, bytearray)):
        raise ScriptVerificationError("Redeem script phải là CScript hoặc bytes.")
    raw = bytes(redeem_script)
    if not raw:
        raise ScriptVerificationError("Redeem script không được rỗng.")
    if len(raw) > _MAX_SCRIPT_ELEMENT_SIZE:
        raise ScriptVerificationError(
            f"Redeem script vượt quá giới hạn P2SH ({len(raw)} > {_MAX_SCRIPT_ELEMENT_SIZE} bytes)."
        )

    script = CScript(raw)
    try:
        ops = list(script)
    except Exception as exc:
        raise ScriptVerificationError(f"Không thể phân tích opcode của redeem script: {exc}") from exc

    # Lưu ý: CScript.__iter__ trả về Python int `2` cho opcode OP_2
    if len(ops) != 5 or ops[0] not in (2, OP_2) or ops[3] not in (2, OP_2) or ops[4] != OP_CHECKMULTISIG:
        raise ScriptVerificationError(
            "Redeem script không đúng cấu trúc 2-of-2 multisig (OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG)."
        )

    try:
        pub1 = _validate_pubkey_bytes(ops[1], "redeem_script.pubkey1")
        pub2 = _validate_pubkey_bytes(ops[2], "redeem_script.pubkey2")
    except InvalidKeyError as exc:
        raise ScriptVerificationError(f"Redeem script chứa public key không hợp lệ: {exc}") from exc

    if pub1 == pub2:
        raise ScriptVerificationError("Hai public key trong redeem script 2-of-2 phải khác nhau.")
    return pub1, pub2


class MultisigService(IMultisigService):
    """Triển khai nghiệp vụ 2-of-2 Multisig P2SH cho Task 2 (Huy hoàn thiện ở T05)."""

    def __init__(
        self,
        core_service: ICoreBitcoinService,
        config: Optional[AppConfig] = None,
    ) -> None:
        self.core = core_service
        self.config = config if config is not None else getattr(core_service, "config", DEFAULT_CONFIG)

    def generate_2of2_wallet(
        self,
        secret_bytes_1: Optional[bytes] = None,
        secret_bytes_2: Optional[bytes] = None,
    ) -> MultisigWalletInfo:
        """Sinh 2 cặp khóa, tạo 2-of-2 `redeem_script` và suy ra địa chỉ P2SH Testnet."""
        s1 = os.urandom(32) if secret_bytes_1 is None else _validate_secret_bytes(secret_bytes_1, "secret_bytes_1")
        if secret_bytes_2 is None:
            s2 = os.urandom(32)
            while s2 == s1:
                s2 = os.urandom(32)
        else:
            s2 = _validate_secret_bytes(secret_bytes_2, "secret_bytes_2")

        if s1 == s2:
            raise InvalidKeyError("Hai private key cho ví 2-of-2 Multisig phải khác nhau.")

        priv1 = CBitcoinSecret.from_secret_bytes(s1)
        priv2 = CBitcoinSecret.from_secret_bytes(s2)
        pub1 = bytes(priv1.pub)
        pub2 = bytes(priv2.pub)

        redeem_script = self.create_2of2_redeem_script(pub1, pub2)
        p2sh_addr = P2SHBitcoinAddress.from_redeemScript(redeem_script)
        locking_script = self.build_locking_script(str(p2sh_addr))

        return MultisigWalletInfo(
            key1=KeyPairInfo(
                private_key_wif=str(priv1),
                public_key_hex=pub1.hex(),
                address=str(P2PKHBitcoinAddress.from_pubkey(priv1.pub)),
                network=self.config.network,
            ),
            key2=KeyPairInfo(
                private_key_wif=str(priv2),
                public_key_hex=pub2.hex(),
                address=str(P2PKHBitcoinAddress.from_pubkey(priv2.pub)),
                network=self.config.network,
            ),
            redeem_script_hex=redeem_script.hex(),
            locking_script_hex=locking_script.hex(),
            p2sh_address=str(p2sh_addr),
            m_required=2,
            n_total=2,
            network=self.config.network,
        )

    def create_2of2_redeem_script(self, pubkey1_bytes: bytes, pubkey2_bytes: bytes) -> CScript:
        """Tạo 2-of-2 Multisig Redeem Script: `OP_2 <pubkey1> <pubkey2> OP_2 OP_CHECKMULTISIG`."""
        pk1 = _validate_pubkey_bytes(pubkey1_bytes, "pubkey1_bytes")
        pk2 = _validate_pubkey_bytes(pubkey2_bytes, "pubkey2_bytes")
        if pk1 == pk2:
            raise InvalidKeyError("Hai public key trong 2-of-2 redeem script phải khác nhau.")
        return CScript([OP_2, pk1, pk2, OP_2, OP_CHECKMULTISIG])

    def build_locking_script(self, p2sh_address: str) -> CScript:
        """Tạo P2SH Locking Script (`scriptPubKey`): `OP_HASH160 <scriptHash> OP_EQUAL`."""
        if not isinstance(p2sh_address, str) or not p2sh_address.strip():
            raise InvalidAddressError("Địa chỉ P2SH không được rỗng.")
        try:
            addr = P2SHBitcoinAddress(p2sh_address.strip())
        except Exception as exc:
            raise InvalidAddressError(f"Địa chỉ P2SH không hợp lệ: {p2sh_address}") from exc
        return CScript([OP_HASH160, bytes(addr), OP_EQUAL])

    def build_unlocking_script(
        self,
        sig1_with_hashtype: bytes,
        sig2_with_hashtype: bytes,
        redeem_script: CScript,
    ) -> CScript:
        """
        Tạo P2SH 2-of-2 Multisig Unlocking Script (`scriptSig`):
        `OP_0 <sig1> <sig2> <serialized_redeem_script>`.
        """
        if not isinstance(sig1_with_hashtype, (bytes, bytearray)) or not sig1_with_hashtype:
            raise ScriptSigningError("Chữ ký thứ nhất (sig1_with_hashtype) không được rỗng.")
        if not isinstance(sig2_with_hashtype, (bytes, bytearray)) or not sig2_with_hashtype:
            raise ScriptSigningError("Chữ ký thứ hai (sig2_with_hashtype) không được rỗng.")
        if not isinstance(redeem_script, (CScript, bytes, bytearray)) or not bytes(redeem_script):
            raise ScriptSigningError("Redeem script không được rỗng.")

        redeem_bytes = bytes(redeem_script)
        if len(redeem_bytes) > _MAX_SCRIPT_ELEMENT_SIZE:
            raise ScriptSigningError(
                f"Redeem script vượt quá giới hạn P2SH ({len(redeem_bytes)} > {_MAX_SCRIPT_ELEMENT_SIZE} bytes)."
            )

        # OP_0 bắt buộc ở đầu để xử lý lỗi off-by-one của OP_CHECKMULTISIG (NULLDUMMY / BIP-147)
        return CScript([OP_0, bytes(sig1_with_hashtype), bytes(sig2_with_hashtype), CScript(redeem_bytes)])

    def create_signed_transaction(
        self,
        txins: Sequence[CMutableTxIn],
        txouts: Sequence[CMutableTxOut],
        private_keys: Sequence[CBitcoinSecret],
        redeem_script: CScript,
    ) -> CMutableTransaction:
        """Tạo và ký giao dịch chi tiêu quỹ từ địa chỉ 2-of-2 Multisig P2SH."""
        if not txins:
            raise TransactionBuildError("Danh sách đầu vào (txins) không được rỗng.")
        if not txouts:
            raise TransactionBuildError("Danh sách đầu ra (txouts) không được rỗng.")
        if len(private_keys) != 2:
            raise ScriptVerificationError(
                f"Ví 2-of-2 Multisig yêu cầu đúng 2 private keys để ký (nhận được {len(private_keys)})."
            )

        for idx, key in enumerate(private_keys):
            if not isinstance(key, CBitcoinSecret):
                raise InvalidKeyError(f"private_keys[{idx}] phải là đối tượng CBitcoinSecret.")

        pub1, pub2 = _extract_2of2_pubkeys(redeem_script)
        key_by_pub = {bytes(key.pub): key for key in private_keys}
        if set(key_by_pub.keys()) != {pub1, pub2}:
            raise ScriptVerificationError(
                "Hai private key không khớp với cặp public key trong 2-of-2 redeem script."
            )

        # Sắp xếp chữ ký theo đúng thứ tự public key trong redeem_script để OP_CHECKMULTISIG duyệt hợp lệ
        signer1, signer2 = key_by_pub[pub1], key_by_pub[pub2]
        tx = CMutableTransaction(
            [CMutableTxIn.from_txin(ti) for ti in txins],
            [CMutableTxOut.from_txout(to) for to in txouts],
        )
        redeem_cscript = CScript(bytes(redeem_script))

        for idx, txin in enumerate(tx.vin):
            sighash = SignatureHash(redeem_cscript, tx, idx, SIGHASH_ALL)
            sig1 = signer1.sign(sighash) + bytes([SIGHASH_ALL])
            sig2 = signer2.sign(sighash) + bytes([SIGHASH_ALL])
            txin.scriptSig = self.build_unlocking_script(sig1, sig2, redeem_cscript)

        return tx

    def spend_locked_funds(
        self,
        private_key1_wif: str,
        private_key2_wif: str,
        redeem_script_hex: str,
        destination_address: str,
        amount_satoshis: int,
        utxo: Optional[UTXO] = None,
        fee_satoshis: Optional[int] = None,
        auto_broadcast: bool = False,
    ) -> tuple[SignedTransactionResult, Optional[BroadcastResult]]:
        """
        Luồng nghiệp vụ trọn gói cho CLI (T06) và Thực nghiệm Testnet (T14):
        Lấy UTXO -> tính phí & tiền thừa (change) -> ký bằng 2 khóa + redeem script -> xác minh -> broadcast.
        """
        dust = self.config.dust_threshold_satoshis
        if isinstance(amount_satoshis, bool) or not isinstance(amount_satoshis, int) or amount_satoshis <= 0:
            raise TransactionBuildError("Số tiền gửi (amount_satoshis) phải là số nguyên dương.")
        if amount_satoshis < dust:
            raise InsufficientFundsError(
                f"Số tiền gửi {amount_satoshis} sats nhỏ hơn ngưỡng dust ({dust} sats)."
            )
        if fee_satoshis is not None:
            if isinstance(fee_satoshis, bool) or not isinstance(fee_satoshis, int) or fee_satoshis <= 0:
                raise TransactionBuildError("Phí giao dịch (fee_satoshis) phải là số nguyên dương.")

        priv1 = self._parse_wif(private_key1_wif, "private_key1_wif")
        priv2 = self._parse_wif(private_key2_wif, "private_key2_wif")
        redeem_script = self._parse_redeem_script_hex(redeem_script_hex)

        pub1, pub2 = _extract_2of2_pubkeys(redeem_script)
        if {bytes(priv1.pub), bytes(priv2.pub)} != {pub1, pub2}:
            raise ScriptVerificationError(
                "Cặp WIF private key được cung cấp không khớp với redeem script."
            )

        p2sh_address = str(P2SHBitcoinAddress.from_redeemScript(redeem_script))
        locking_script = self.build_locking_script(p2sh_address)

        # Kiểm tra sớm tính hợp lệ của địa chỉ nhận trước khi truy vấn/chọn UTXO
        recipient_txout = self.core.create_txout(amount_satoshis, destination_address)

        if utxo is not None:
            if utxo.script_pubkey_hex and utxo.script_pubkey_hex.lower() != locking_script.hex().lower():
                raise ScriptVerificationError(
                    "UTXO được chỉ định có scriptPubKey không khớp với địa chỉ P2SH của redeem script."
                )
            utxos = [utxo]
        else:
            utxos = self.core.fetch_utxos(p2sh_address)

        selected, change = self._select_utxos_with_fee(utxos, amount_satoshis, fee_satoshis)

        txins = [self.core.create_txin(u.txid, u.vout) for u in selected]
        txouts = [recipient_txout]
        out_specs = [
            TxOutputSpec(
                destination_address=destination_address,
                amount_satoshis=amount_satoshis,
                is_change=False,
            )
        ]
        if change >= dust:
            txouts.append(self.core.create_txout(change, p2sh_address))
            out_specs.append(
                TxOutputSpec(
                    destination_address=p2sh_address,
                    amount_satoshis=change,
                    is_change=True,
                )
            )

        signed_tx = self.create_signed_transaction(txins, txouts, [priv1, priv2], redeem_script)

        # Tự xác minh từng đầu vào bằng VerifyScript trước khi trả kết quả hay broadcast
        for idx, vin in enumerate(signed_tx.vin):
            eval_res = self.core.verify_input_script(vin.scriptSig, locking_script, signed_tx, idx)
            if not eval_res.is_valid:
                raise ScriptVerificationError(
                    f"Xác minh cục bộ thất bại tại input #{idx}: {eval_res.error_reason}"
                )

        actual_fee = sum(u.value_satoshis for u in selected) - sum(o.amount_satoshis for o in out_specs)
        raw_hex = self.core.serialize_tx(signed_tx)

        result = SignedTransactionResult(
            txid=b2lx(signed_tx.GetTxid()),
            raw_tx_hex=raw_hex,
            script_type=ScriptType.P2SH_MULTISIG_2OF2,
            inputs=[
                TxInputSpec(
                    txid=u.txid,
                    vout=u.vout,
                    value_satoshis=u.value_satoshis,
                    script_pubkey_hex=u.script_pubkey_hex or locking_script.hex(),
                )
                for u in selected
            ],
            outputs=out_specs,
            fee_satoshis=actual_fee,
            vsize_bytes=len(signed_tx.serialize()),
            unlocking_scripts_hex=[vin.scriptSig.hex() for vin in signed_tx.vin],
        )
        broadcast_res = self.core.broadcast_tx(signed_tx) if auto_broadcast else None
        return result, broadcast_res

    def _parse_wif(self, wif: str, label: str) -> CBitcoinSecret:
        if not isinstance(wif, str) or not wif.strip():
            raise InvalidKeyError(f"{label} không được rỗng.")
        try:
            return CBitcoinSecret(wif.strip())
        except Exception as exc:
            raise InvalidKeyError(f"{label} không đúng định dạng WIF trên Testnet: {exc}") from exc

    def _parse_redeem_script_hex(self, redeem_script_hex: str) -> CScript:
        if not isinstance(redeem_script_hex, str) or not redeem_script_hex.strip():
            raise ScriptSigningError("redeem_script_hex không được rỗng.")
        try:
            raw = x(redeem_script_hex.strip())
        except Exception as exc:
            raise ScriptSigningError(f"redeem_script_hex không phải chuỗi hex hợp lệ: {exc}") from exc
        if not raw:
            raise ScriptSigningError("Redeem script giải mã từ hex bị rỗng.")
        return CScript(raw)

    def _select_utxos_with_fee(
        self,
        utxos: Sequence[UTXO],
        amount_satoshis: int,
        fee_satoshis: Optional[int],
    ) -> tuple[list[UTXO], int]:
        if fee_satoshis is not None:
            return self.core.select_utxos(utxos, amount_satoshis, fee_satoshis)

        num_inputs_guess = 1
        for _ in range(4):
            fee_2out = self.core.estimate_fee(num_inputs_guess, 2, ScriptType.P2SH_MULTISIG_2OF2)
            try:
                selected, change = self.core.select_utxos(utxos, amount_satoshis, fee_2out)
            except InsufficientFundsError:
                # Thử chế độ sweep 1 đầu ra (không tạo change output) nếu 2 đầu ra bị thiếu sát ngưỡng phí
                sweep_inputs = max(len(utxos), 1)
                fee_1out = self.core.estimate_fee(sweep_inputs, 1, ScriptType.P2SH_MULTISIG_2OF2)
                selected, change = self.core.select_utxos(utxos, amount_satoshis, fee_1out)
                if len(selected) != sweep_inputs:
                    refined_fee = self.core.estimate_fee(len(selected), 1, ScriptType.P2SH_MULTISIG_2OF2)
                    selected, change = self.core.select_utxos(utxos, amount_satoshis, refined_fee)
                return selected, change

            if len(selected) == num_inputs_guess:
                return selected, change
            num_inputs_guess = len(selected)

        return selected, change
