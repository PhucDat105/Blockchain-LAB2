"""
[T07 - Security Test Development | Phụ trách: Khánh | Deadline: 29/11]
Triển khai `ISecurityScenarioService`:
Xây dựng và đánh giá các kịch bản kiểm thử bảo mật Bitcoin Script:
- 2 giao dịch đối chứng hợp lệ (P2PKH và 2-of-2 Multisig P2SH).
- 4 biến thể mở khóa sai (chữ ký sai, public key sai, thiếu chữ ký, redeem script không khớp).
Kết quả được chuẩn hóa sang `ScriptEvaluationResult` phục vụ T12 & T20.
"""

from typing import Optional

from src.core.compat import ensure_bitcoinlib_compat

ensure_bitcoinlib_compat()

from bitcoin.core import CMutableTransaction, CMutableTxOut  # noqa: E402
from bitcoin.core.script import (  # noqa: E402
    CScript,
    OP_0,
    OP_2,
    OP_CHECKMULTISIG,
    SIGHASH_ALL,
    SignatureHash,
)
from bitcoin.wallet import CBitcoinSecret, P2PKHBitcoinAddress, P2SHBitcoinAddress  # noqa: E402

from src.interfaces import ICoreBitcoinService, ISecurityScenarioService
from src.mocks import (
    DETERMINISTIC_SEEDS,
    MOCK_DEFAULT_TXID_MULTISIG,
    MOCK_DEFAULT_TXID_P2PKH,
    MockCoreBitcoinService,
)
from src.models import ScriptEvaluationResult


class SecurityScenarioService(ISecurityScenarioService):
    """Triển khai các kịch bản kiểm thử bảo mật Bitcoin Script (Khánh hoàn thiện ở T07)."""

    def __init__(self, core_service: Optional[ICoreBitcoinService] = None) -> None:
        self.core = core_service or MockCoreBitcoinService()

    def verify_valid_p2pkh_control(self) -> ScriptEvaluationResult:
        """
        Giao dịch đối chứng hợp lệ P2PKH:
        Chữ ký chuẩn và public key khớp pubKeyHash được VerifyScript chấp nhận.
        """
        alice = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["alice_p2pkh"])
        alice_addr = P2PKHBitcoinAddress.from_pubkey(alice.pub)
        locking = alice_addr.to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_P2PKH, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(locking, tx, 0, SIGHASH_ALL)
        alice_sig = alice.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([alice_sig, alice.pub])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="valid_p2pkh_control",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            error_reason=res.error_reason,
        )

    def test_wrong_signature_p2pkh(self) -> ScriptEvaluationResult:
        """
        Kịch bản 1: Ký giao dịch P2PKH bằng private key của kẻ tấn công (chữ ký sai).
        Giữ nguyên public key của Alice, thay chữ ký bằng chữ ký do Mallory tạo.
        Kỳ vọng: Kiểm tra chữ ký thất bại.
        """
        alice = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["alice_p2pkh"])
        mallory = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
        alice_addr = P2PKHBitcoinAddress.from_pubkey(alice.pub)
        locking = alice_addr.to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_P2PKH, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(locking, tx, 0, SIGHASH_ALL)
        wrong_sig = mallory.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([wrong_sig, alice.pub])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="wrong_signature_p2pkh",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            error_reason=res.error_reason,
        )

    def test_invalid_pubkey_p2pkh(self) -> ScriptEvaluationResult:
        """
        Kịch bản 2: Cung cấp public key không khớp với pubKeyHash trong locking script.
        Giữ nguyên chữ ký gốc của Alice, thay public key bằng của Mallory.
        Kỳ vọng: Hash của public key không khớp với pubKeyHash.
        """
        alice = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["alice_p2pkh"])
        mallory = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
        alice_addr = P2PKHBitcoinAddress.from_pubkey(alice.pub)
        locking = alice_addr.to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_P2PKH, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(locking, tx, 0, SIGHASH_ALL)
        alice_sig = alice.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([alice_sig, mallory.pub])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="invalid_pubkey_p2pkh",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            error_reason=res.error_reason,
        )

    def verify_valid_multisig_control(self) -> ScriptEvaluationResult:
        """
        Giao dịch đối chứng hợp lệ 2-of-2 Multisig P2SH:
        Đủ OP_0, 2 chữ ký đúng thứ tự và redeem script gốc được VerifyScript chấp nhận.
        """
        k1 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_1"])
        k2 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_2"])
        redeem = CScript([OP_2, k1.pub, k2.pub, OP_2, OP_CHECKMULTISIG])
        locking = P2SHBitcoinAddress.from_redeemScript(redeem).to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_MULTISIG, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(redeem, tx, 0, SIGHASH_ALL)
        sig1 = k1.sign(sighash) + bytes([SIGHASH_ALL])
        sig2 = k2.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([OP_0, sig1, sig2, redeem])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="valid_multisig_2of2_control",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            redeem_script_hex=redeem.hex(),
            error_reason=res.error_reason,
        )

    def test_missing_signature_multisig(self) -> ScriptEvaluationResult:
        """
        Kịch bản 3: Chỉ cung cấp 1 chữ ký thay vì đủ 2 chữ ký cho ví 2-of-2 Multisig.
        Bỏ chữ ký thứ hai, giữ OP_0, sig1 và redeem script gốc.
        Kỳ vọng: Chi tiêu 2-of-2 bị từ chối do không đủ chữ ký.
        """
        k1 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_1"])
        k2 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_2"])
        redeem = CScript([OP_2, k1.pub, k2.pub, OP_2, OP_CHECKMULTISIG])
        locking = P2SHBitcoinAddress.from_redeemScript(redeem).to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_MULTISIG, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(redeem, tx, 0, SIGHASH_ALL)
        sig1 = k1.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([OP_0, sig1, redeem])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="missing_signature_multisig",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            redeem_script_hex=redeem.hex(),
            error_reason=res.error_reason,
        )

    def test_mismatched_redeem_script(self) -> ScriptEvaluationResult:
        """
        Kịch bản 4: Cung cấp redeem script có hash không khớp với P2SH locking script.
        Thay redeem script bằng một script 2-of-2 khác, giữ nguyên locking script và 2 chữ ký gốc.
        Kỳ vọng: Hash của redeem script không khớp với hash đã khóa.
        """
        k1 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_1"])
        k2 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_2"])
        mallory = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
        real_redeem = CScript([OP_2, k1.pub, k2.pub, OP_2, OP_CHECKMULTISIG])
        fake_redeem = CScript([OP_2, k1.pub, mallory.pub, OP_2, OP_CHECKMULTISIG])
        locking = P2SHBitcoinAddress.from_redeemScript(real_redeem).to_scriptPubKey()
        tx = CMutableTransaction(
            [self.core.create_txin(MOCK_DEFAULT_TXID_MULTISIG, 0)],
            [CMutableTxOut(9000, locking)],
        )
        sighash = SignatureHash(real_redeem, tx, 0, SIGHASH_ALL)
        sig1 = k1.sign(sighash) + bytes([SIGHASH_ALL])
        sig2 = k2.sign(sighash) + bytes([SIGHASH_ALL])
        script_sig = CScript([OP_0, sig1, sig2, fake_redeem])
        res = self.core.verify_input_script(script_sig, locking, tx, 0)
        return ScriptEvaluationResult(
            scenario_name="mismatched_redeem_script",
            is_valid=res.is_valid,
            script_sig_hex=res.script_sig_hex,
            script_pubkey_hex=res.script_pubkey_hex,
            redeem_script_hex=fake_redeem.hex(),
            error_reason=res.error_reason,
        )

    def run_all_scenarios(self) -> list[ScriptEvaluationResult]:
        """Chạy toàn bộ 4 kịch bản bảo mật âm tính và trả về danh sách kết quả phân tích."""
        return [
            self.test_wrong_signature_p2pkh(),
            self.test_invalid_pubkey_p2pkh(),
            self.test_missing_signature_multisig(),
            self.test_mismatched_redeem_script(),
        ]
