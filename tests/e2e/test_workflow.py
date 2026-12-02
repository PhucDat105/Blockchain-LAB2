"""
[Skeleton cho T15 - Final E2E Testing | Phụ trách: Ngân | Deadline: 03/12]
Kiểm thử toàn bộ hệ thống sau khi merge T03-T10.
"""

import json

import pytest

from src.cli.main import main
from src.mocks import MockP2PKHService


def test_p2pkh_keygen_and_lock_info(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--mock", "p2pkh-keygen"]) == 0
    keypair = json.loads(capsys.readouterr().out)
    assert keypair["network"] == "testnet"
    assert keypair["address"].startswith(("m", "n"))
    assert keypair["locking_script_hex"]
    assert keypair["private_key_wif"]

    assert main(
        ["--mock", "lock-info", "--script-type", "p2pkh", "--address", keypair["address"]]
    ) == 0
    locking = json.loads(capsys.readouterr().out)
    assert locking["locking_script_hex"] == keypair["locking_script_hex"]


def test_p2pkh_spend_builds_transaction_and_broadcast_is_opt_in(
    capsys: pytest.CaptureFixture[str],
    recipient_testnet_address: str,
) -> None:
    keypair = MockP2PKHService().generate_keypair()
    common_args = [
        "--mock",
        "p2pkh-spend",
        "--private-key-wif",
        keypair.private_key_wif,
        "--destination-address",
        recipient_testnet_address,
        "--amount-satoshis",
        "10000",
    ]

    assert main(common_args) == 0
    signed_only = json.loads(capsys.readouterr().out)
    assert signed_only["signed_transaction"]["script_type"] == "P2PKH"
    assert signed_only["broadcast"] is None

    assert main([*common_args, "--broadcast"]) == 0
    broadcast = json.loads(capsys.readouterr().out)["broadcast"]
    assert broadcast["success"] is True
    assert broadcast["is_mock"] is True


def test_multisig_generation_and_spend(capsys: pytest.CaptureFixture[str], recipient_testnet_address: str) -> None:
    assert main(["--mock", "multisig-gen"]) == 0
    wallet = json.loads(capsys.readouterr().out)
    assert wallet["p2sh_address"].startswith("2")
    assert wallet["m_required"] == wallet["n_total"] == 2
    assert wallet["redeem_script_hex"]

    assert main(
        [
            "--mock",
            "multisig-spend",
            "--private-key1-wif",
            wallet["key1"]["private_key_wif"],
            "--private-key2-wif",
            wallet["key2"]["private_key_wif"],
            "--redeem-script-hex",
            wallet["redeem_script_hex"],
            "--destination-address",
            recipient_testnet_address,
            "--amount-satoshis",
            "10000",
        ]
    ) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["signed_transaction"]["script_type"] == "P2SH_MULTISIG_2OF2"
    assert result["broadcast"] is None


def test_cli_rejects_incomplete_manual_utxo(capsys: pytest.CaptureFixture[str]) -> None:
    keypair = MockP2PKHService().generate_keypair()
    assert main(
        [
            "--mock",
            "p2pkh-spend",
            "--private-key-wif",
            keypair.private_key_wif,
            "--destination-address",
            keypair.address,
            "--amount-satoshis",
            "10000",
            "--utxo-txid",
            "11" * 32,
        ]
    ) == 1
    assert "requires" in json.loads(capsys.readouterr().err)["error"]


@pytest.mark.skip(reason="TODO [T15 - Ngân]: Bật sau khi tích hợp toàn bộ các module ở T11.")
def test_full_e2e_workflow_placeholder() -> None:
    pass
