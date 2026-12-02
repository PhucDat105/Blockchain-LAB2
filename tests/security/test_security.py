"""
[T07 & T12 Verification Suite - Security Test Scenarios | Phụ trách: Khánh]
Kiểm thử toàn diện 4 kịch bản bảo mật và 2 giao dịch đối chứng:
1. Giao dịch đối chứng P2PKH hợp lệ và 2-of-2 Multisig P2SH hợp lệ được VerifyScript chấp nhận.
2. Kịch bản chữ ký sai trên P2PKH (wrong_signature_p2pkh) bị từ chối.
3. Kịch bản public key sai / không khớp pubKeyHash trên P2PKH (invalid_pubkey_p2pkh) bị từ chối.
4. Kịch bản thiếu chữ ký trên 2-of-2 Multisig (missing_signature_multisig) bị từ chối.
5. Kịch bản redeem script không khớp P2SH hash (mismatched_redeem_script) bị từ chối.
6. `run_all_scenarios()` trả về đúng 4 kịch bản âm tính với đầy đủ metadata theo contract.
"""

import json

import pytest
from bitcoin.core.script import CScript, OP_0, SIGHASH_ALL, SignatureHash
from bitcoin.wallet import CBitcoinSecret

from src.cli import main as cli
from src.config import AppConfig
from src.core.bitcoin_service import BitcoinCoreService
from src.multisig.service import MultisigService
from src.p2pkh.service import P2PKHService

from src.mocks import (
    DETERMINISTIC_SEEDS,
    MOCK_DEFAULT_TXID_MULTISIG,
    MOCK_DEFAULT_TXID_P2PKH,
    MockCoreBitcoinService,
)
from src.models import ScriptEvaluationResult
from src.security.scenarios import SecurityScenarioService


@pytest.fixture
def security_service(mock_core: MockCoreBitcoinService) -> SecurityScenarioService:
    """Khởi tạo SecurityScenarioService với MockCoreBitcoinService đã cấu hình Testnet."""
    return SecurityScenarioService(core_service=mock_core)


def test_valid_p2pkh_control_accepted(security_service: SecurityScenarioService) -> None:
    """Xác nhận giao dịch đối chứng P2PKH hợp lệ được engine chấp nhận."""
    result = security_service.verify_valid_p2pkh_control()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "valid_p2pkh_control"
    assert result.is_valid is True
    assert result.error_reason is None
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0


def test_valid_multisig_control_accepted(security_service: SecurityScenarioService) -> None:
    """Xác nhận giao dịch đối chứng 2-of-2 Multisig P2SH hợp lệ được engine chấp nhận."""
    result = security_service.verify_valid_multisig_control()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "valid_multisig_2of2_control"
    assert result.is_valid is True
    assert result.error_reason is None
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0
    assert result.redeem_script_hex is not None
    assert len(result.redeem_script_hex) > 0


def test_wrong_signature_p2pkh_rejected(security_service: SecurityScenarioService) -> None:
    """Ca 1: Dùng chữ ký từ khóa khác (Mallory) nhưng giữ public key của Alice -> Thất bại."""
    result = security_service.test_wrong_signature_p2pkh()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "wrong_signature_p2pkh"
    assert result.is_valid is False
    assert result.error_reason is not None and len(result.error_reason) > 0
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0


def test_invalid_pubkey_p2pkh_rejected(security_service: SecurityScenarioService) -> None:
    """Ca 2: Dùng public key khác (Mallory) không khớp pubKeyHash trong locking script -> Thất bại."""
    result = security_service.test_invalid_pubkey_p2pkh()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "invalid_pubkey_p2pkh"
    assert result.is_valid is False
    assert result.error_reason is not None and len(result.error_reason) > 0
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0


def test_missing_signature_multisig_rejected(security_service: SecurityScenarioService) -> None:
    """Ca 3: Ví 2-of-2 nhưng chỉ cung cấp 1 chữ ký -> Thất bại."""
    result = security_service.test_missing_signature_multisig()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "missing_signature_multisig"
    assert result.is_valid is False
    assert result.error_reason is not None and len(result.error_reason) > 0
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0
    assert result.redeem_script_hex is not None and len(result.redeem_script_hex) > 0


def test_mismatched_redeem_script_rejected(security_service: SecurityScenarioService) -> None:
    """Ca 4: Cung cấp redeem script khác không khớp hash đã khóa ở P2SH -> Thất bại."""
    result = security_service.test_mismatched_redeem_script()

    assert isinstance(result, ScriptEvaluationResult)
    assert result.scenario_name == "mismatched_redeem_script"
    assert result.is_valid is False
    assert result.error_reason is not None and len(result.error_reason) > 0
    assert len(result.script_sig_hex) > 0
    assert len(result.script_pubkey_hex) > 0
    assert result.redeem_script_hex is not None and len(result.redeem_script_hex) > 0


def test_run_all_scenarios_returns_exact_four_cases(
    security_service: SecurityScenarioService,
) -> None:
    """`run_all_scenarios()` phải trả đúng 4 ca âm tính, không trùng lặp và đều bị từ chối."""
    results = security_service.run_all_scenarios()

    assert len(results) == 4
    scenario_names = [item.scenario_name for item in results]
    expected_names = [
        "wrong_signature_p2pkh",
        "invalid_pubkey_p2pkh",
        "missing_signature_multisig",
        "mismatched_redeem_script",
    ]
    assert scenario_names == expected_names
    assert len(set(scenario_names)) == 4

    for item in results:
        assert item.is_valid is False, f"Ca {item.scenario_name} phải bị từ chối"
        assert item.error_reason is not None and len(item.error_reason) > 0
        assert len(item.script_sig_hex) > 0
        assert len(item.script_pubkey_hex) > 0

    # Hai ca P2SH phải có redeem_script_hex
    p2sh_results = [r for r in results if "multisig" in r.scenario_name or "redeem" in r.scenario_name]
    assert len(p2sh_results) == 2
    for item in p2sh_results:
        assert item.redeem_script_hex is not None and len(item.redeem_script_hex) > 0


def test_security_scenario_service_default_instantiation() -> None:
    """Xác nhận SecurityScenarioService có thể khởi tạo mặc định không cần truyền core_service."""
    service = SecurityScenarioService()
    res = service.verify_valid_p2pkh_control()
    assert res.is_valid is True


# Expected failure class and script metadata for each offline experiment.
CASES = [
    ("verify_valid_p2pkh_control", "valid_p2pkh_control", None, False),
    ("verify_valid_multisig_control", "valid_multisig_2of2_control", None, True),
    ("test_wrong_signature_p2pkh", "wrong_signature_p2pkh", "VerifyScriptError", False),
    ("test_invalid_pubkey_p2pkh", "invalid_pubkey_p2pkh", "VerifyOpFailedError", False),
    ("test_missing_signature_multisig", "missing_signature_multisig", "ArgumentsInvalidError", True),
    ("test_mismatched_redeem_script", "mismatched_redeem_script", "VerifyScriptError", True),
]


@pytest.fixture
def real_core(app_config):
    return BitcoinCoreService(app_config)


def check_evaluation(result, error_type):
    assert result.is_valid is (error_type is None)
    if error_type is None:
        assert result.error_reason is None
    else:
        assert result.error_reason.split(":", 1)[0] == error_type


@pytest.mark.parametrize("method,name,error_type,is_p2sh", CASES)
def test_integrated_scenario(real_core, security_service, method, name, error_type, is_p2sh):
    actual = getattr(SecurityScenarioService(real_core), method)()
    reference = getattr(security_service, method)()
    for result in (actual, reference):
        check_evaluation(result, error_type)
        assert result.scenario_name == name
        assert result.script_sig_hex and result.script_pubkey_hex
        assert bool(result.redeem_script_hex) == is_p2sh
    assert actual.script_pubkey_hex == reference.script_pubkey_hex
    assert actual.redeem_script_hex == reference.redeem_script_hex


def test_p2pkh_service_security_variants(real_core):
    service = P2PKHService(real_core)
    alice = service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    mallory = service.generate_keypair(DETERMINISTIC_SEEDS["mallory_attacker"])
    locking = service.build_locking_script(alice.address)
    tx = service.create_signed_transaction(
        [real_core.create_txin(MOCK_DEFAULT_TXID_P2PKH, 0)],
        [real_core.create_txout(9000, alice.address)],
        [CBitcoinSecret(alice.private_key_wif)],
    )
    control = tx.vin[0].scriptSig
    check_evaluation(real_core.verify_input_script(control, locking, tx, 0), None)
    alice_sig, alice_pub = list(control)
    digest = SignatureHash(locking, tx, 0, SIGHASH_ALL)
    other_sig = CBitcoinSecret(mallory.private_key_wif).sign(digest) + bytes([SIGHASH_ALL])
    wrong_sig = service.build_unlocking_script(other_sig, alice_pub)
    wrong_pub = service.build_unlocking_script(alice_sig, bytes.fromhex(mallory.public_key_hex))
    check_evaluation(real_core.verify_input_script(wrong_sig, locking, tx, 0), "VerifyScriptError")
    check_evaluation(real_core.verify_input_script(wrong_pub, locking, tx, 0), "VerifyOpFailedError")


def test_multisig_service_security_variants(real_core):
    service = MultisigService(real_core)
    wallet = service.generate_2of2_wallet(
        DETERMINISTIC_SEEDS["multisig_signer_1"], DETERMINISTIC_SEEDS["multisig_signer_2"]
    )
    redeem = CScript(bytes.fromhex(wallet.redeem_script_hex))
    locking = service.build_locking_script(wallet.p2sh_address)
    tx = service.create_signed_transaction(
        [real_core.create_txin(MOCK_DEFAULT_TXID_MULTISIG, 0)],
        [real_core.create_txout(9000, wallet.p2sh_address)],
        [CBitcoinSecret(key.private_key_wif) for key in (wallet.key1, wallet.key2)],
        redeem,
    )
    control = tx.vin[0].scriptSig
    check_evaluation(real_core.verify_input_script(control, locking, tx, 0), None)
    _, sig1, sig2, _ = list(control)
    missing_sig = CScript([OP_0, sig1, redeem])
    other_key = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
    other_redeem = service.create_2of2_redeem_script(bytes.fromhex(wallet.key1.public_key_hex), other_key.pub)
    wrong_redeem = service.build_unlocking_script(sig1, sig2, other_redeem)
    check_evaluation(real_core.verify_input_script(missing_sig, locking, tx, 0), "ArgumentsInvalidError")
    check_evaluation(real_core.verify_input_script(wrong_redeem, locking, tx, 0), "VerifyScriptError")


def test_cli_security_audit_modes(capsys, monkeypatch):
    monkeypatch.setattr(cli, "DEFAULT_CONFIG", AppConfig(network="testnet", use_mock_services=False))
    outputs = []
    for flags, mode in [([], "testnet"), (["--mock"], "mock")]:
        assert cli.main([*flags, "security-audit"]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        payload = json.loads(captured.out)
        assert payload["network"] == "testnet" and payload["mode"] == mode
        stable = []
        for row, (_, name, error_type, is_p2sh) in zip(payload["scenarios"], CASES[2:], strict=True):
            assert row["scenario_name"] == name and row["is_valid"] is False
            assert row["error_reason"].split(":", 1)[0] == error_type
            assert row["script_sig_hex"] and row["script_pubkey_hex"]
            assert bool(row["redeem_script_hex"]) == is_p2sh
            stable.append((row["script_pubkey_hex"], row["redeem_script_hex"]))
        outputs.append(stable)
    assert outputs[0] == outputs[1]
