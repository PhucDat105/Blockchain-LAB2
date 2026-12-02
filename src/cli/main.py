"""Application entry point for the Bitcoin Script Lab 02 CLI (T06)."""

import argparse
import json
import sys
from dataclasses import dataclass
from typing import Optional, Sequence, TextIO

from src.config import DEFAULT_CONFIG
from src.core.bitcoin_service import BitcoinCoreService
from src.exceptions import BitcoinLabError, TransactionBuildError
from src.interfaces import (
    ICoreBitcoinService,
    IMultisigService,
    IP2PKHService,
    ISecurityScenarioService,
)
from src.mocks import (
    MockCoreBitcoinService,
    MockMultisigService,
    MockP2PKHService,
    MockSecurityScenarioService,
)
from src.models import UTXO
from src.multisig.service import MultisigService
from src.p2pkh.service import P2PKHService
from src.security.scenarios import SecurityScenarioService


@dataclass
class ServiceContainer:
    """Service bundle wired through the T02 interface contracts."""

    core: ICoreBitcoinService
    p2pkh: IP2PKHService
    multisig: IMultisigService
    security: ISecurityScenarioService


def build_service_container(use_mock: bool = False) -> ServiceContainer:
    """Build the real Testnet services or the offline mock implementations."""
    if use_mock or DEFAULT_CONFIG.use_mock_services:
        mock_core = MockCoreBitcoinService(DEFAULT_CONFIG)
        return ServiceContainer(
            core=mock_core,
            p2pkh=MockP2PKHService(mock_core),
            multisig=MockMultisigService(mock_core),
            security=MockSecurityScenarioService(mock_core),
        )

    real_core = BitcoinCoreService(DEFAULT_CONFIG)
    return ServiceContainer(
        core=real_core,
        p2pkh=P2PKHService(real_core),
        multisig=MultisigService(real_core),
        security=SecurityScenarioService(real_core),
    )


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return parsed


def _add_utxo_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--utxo-txid", help="Optional 64-character transaction ID.")
    command.add_argument("--utxo-vout", type=_non_negative_int, help="Optional UTXO output index.")
    command.add_argument(
        "--utxo-value-satoshis",
        type=_positive_int,
        help="Required with --utxo-txid/--utxo-vout when selecting a specific UTXO.",
    )
    command.add_argument(
        "--utxo-script-pubkey-hex",
        help="Optional previous-output locking script, as hex.",
    )


def _make_utxo(args: argparse.Namespace) -> Optional[UTXO]:
    supplied = (
        args.utxo_txid is not None,
        args.utxo_vout is not None,
        args.utxo_value_satoshis is not None,
    )
    if not any(supplied):
        if args.utxo_script_pubkey_hex is not None:
            raise TransactionBuildError(
                "--utxo-script-pubkey-hex requires a complete --utxo-txid, --utxo-vout, "
                "and --utxo-value-satoshis."
            )
        return None
    if not all(supplied):
        raise TransactionBuildError(
            "A specific UTXO requires --utxo-txid, --utxo-vout, and --utxo-value-satoshis."
        )

    try:
        txid_bytes = bytes.fromhex(args.utxo_txid)
    except ValueError as exc:
        raise TransactionBuildError("--utxo-txid must contain only hexadecimal characters.") from exc
    if len(txid_bytes) != 32:
        raise TransactionBuildError("--utxo-txid must be exactly 64 hexadecimal characters.")

    script_pubkey_hex = args.utxo_script_pubkey_hex or ""
    try:
        bytes.fromhex(script_pubkey_hex)
    except ValueError as exc:
        raise TransactionBuildError("--utxo-script-pubkey-hex must contain valid hexadecimal.") from exc

    return UTXO(
        txid=args.utxo_txid.lower(),
        vout=args.utxo_vout,
        value_satoshis=args.utxo_value_satoshis,
        script_pubkey_hex=script_pubkey_hex.lower(),
    )


def _write_json(payload: object, stream: Optional[TextIO] = None) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False), file=stream or sys.stdout)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="LAB 02 - Bitcoin Scripting Language (P2PKH & 2-of-2 P2SH Multisig)"
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use in-memory services; do not connect to Testnet.",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="Check configured network and service wiring.",
    )
    commands = parser.add_subparsers(dest="command")

    commands.add_parser("p2pkh-keygen", help="Generate a P2PKH Testnet keypair and locking script.")

    lock_info = commands.add_parser("lock-info", help="Show the locking script for an address.")
    lock_info.add_argument(
        "--script-type",
        choices=("p2pkh", "p2sh-multisig-2of2"),
        required=True,
    )
    lock_info.add_argument("--address", required=True)

    p2pkh_spend = commands.add_parser(
        "p2pkh-spend",
        help="Build and sign a P2PKH spend; add --broadcast to send it to the configured network.",
    )
    p2pkh_spend.add_argument("--private-key-wif", required=True, help="P2PKH Testnet WIF.")
    p2pkh_spend.add_argument("--destination-address", required=True)
    p2pkh_spend.add_argument("--amount-satoshis", type=_positive_int, required=True)
    p2pkh_spend.add_argument("--fee-satoshis", type=_non_negative_int)
    p2pkh_spend.add_argument("--broadcast", action="store_true")
    _add_utxo_arguments(p2pkh_spend)

    commands.add_parser("multisig-gen", help="Generate a 2-of-2 P2SH multisig wallet.")

    multisig_spend = commands.add_parser(
        "multisig-spend",
        help="Build and sign a 2-of-2 multisig spend; add --broadcast to send it.",
    )
    multisig_spend.add_argument("--private-key1-wif", required=True, help="First Testnet signer WIF.")
    multisig_spend.add_argument("--private-key2-wif", required=True, help="Second Testnet signer WIF.")
    multisig_spend.add_argument("--redeem-script-hex", required=True)
    multisig_spend.add_argument("--destination-address", required=True)
    multisig_spend.add_argument("--amount-satoshis", type=_positive_int, required=True)
    multisig_spend.add_argument("--fee-satoshis", type=_positive_int)
    multisig_spend.add_argument("--broadcast", action="store_true")
    _add_utxo_arguments(multisig_spend)

    commands.add_parser("security-audit", help="Run the four Bitcoin Script rejection scenarios.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Parse CLI arguments, dispatch through T02 service interfaces, and print JSON results."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None and not args.check_env:
        parser.print_help()
        return 0

    try:
        use_mock = args.mock or DEFAULT_CONFIG.use_mock_services
        container = build_service_container(use_mock=args.mock)
        mode = "mock" if use_mock else DEFAULT_CONFIG.network

        if args.check_env:
            sample_p2pkh = container.p2pkh.generate_keypair()
            sample_multisig = container.multisig.generate_2of2_wallet()
            _write_json(
                {
                    "status": "OK",
                    "network": DEFAULT_CONFIG.network,
                    "mode": mode,
                    "sample_p2pkh_address": sample_p2pkh.address,
                    "sample_p2sh_multisig_address": sample_multisig.p2sh_address,
                }
            )
            return 0

        if args.command == "p2pkh-keygen":
            keypair = container.p2pkh.generate_keypair()
            _write_json(
                {
                    **keypair.to_dict(),
                    "locking_script_hex": container.p2pkh.build_locking_script(keypair.address).hex(),
                    "mode": mode,
                    "security_warning": "Keep the private key secret; never commit it to source control.",
                }
            )
        elif args.command == "lock-info":
            if args.script_type == "p2pkh":
                locking_script = container.p2pkh.build_locking_script(args.address)
            else:
                locking_script = container.multisig.build_locking_script(args.address)
            _write_json(
                {
                    "network": DEFAULT_CONFIG.network,
                    "script_type": args.script_type,
                    "address": args.address,
                    "locking_script_hex": locking_script.hex(),
                }
            )
        elif args.command == "p2pkh-spend":
            signed, broadcast = container.p2pkh.spend_locked_funds(
                private_key_wif=args.private_key_wif,
                destination_address=args.destination_address,
                amount_satoshis=args.amount_satoshis,
                utxo=_make_utxo(args),
                fee_satoshis=args.fee_satoshis,
                auto_broadcast=args.broadcast,
            )
            _write_json(
                {
                    "network": DEFAULT_CONFIG.network,
                    "mode": mode,
                    "signed_transaction": signed.to_dict(),
                    "broadcast": broadcast.to_dict() if broadcast else None,
                }
            )
        elif args.command == "multisig-gen":
            wallet = container.multisig.generate_2of2_wallet()
            _write_json(
                {
                    **wallet.to_dict(),
                    "mode": mode,
                    "security_warning": "Both private keys are required; keep them secret and separate.",
                }
            )
        elif args.command == "multisig-spend":
            signed, broadcast = container.multisig.spend_locked_funds(
                private_key1_wif=args.private_key1_wif,
                private_key2_wif=args.private_key2_wif,
                redeem_script_hex=args.redeem_script_hex,
                destination_address=args.destination_address,
                amount_satoshis=args.amount_satoshis,
                utxo=_make_utxo(args),
                fee_satoshis=args.fee_satoshis,
                auto_broadcast=args.broadcast,
            )
            _write_json(
                {
                    "network": DEFAULT_CONFIG.network,
                    "mode": mode,
                    "signed_transaction": signed.to_dict(),
                    "broadcast": broadcast.to_dict() if broadcast else None,
                }
            )
        elif args.command == "security-audit":
            _write_json(
                {
                    "network": DEFAULT_CONFIG.network,
                    "mode": mode,
                    "scenarios": [result.to_dict() for result in container.security.run_all_scenarios()],
                }
            )
        return 0
    except BitcoinLabError as exc:
        _write_json({"error": str(exc)}, stream=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
