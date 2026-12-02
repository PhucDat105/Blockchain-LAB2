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

import pytest

from src.mocks import MockCoreBitcoinService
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
