"""Prompt for two multisig signer WIFs, a receiver, and amount; broadcast on Testnet4."""

import getpass
import sys

from src.config import DEFAULT_CONFIG
from src.core.bitcoin_service import BitcoinCoreService
from src.exceptions import BitcoinLabError, InvalidKeyError
from src.multisig.service import MultisigService

from bitcoin.wallet import CBitcoinSecret, P2SHBitcoinAddress


def _parse_wif(wif: str, label: str) -> CBitcoinSecret:
    try:
        return CBitcoinSecret(wif)
    except Exception as exc:
        raise InvalidKeyError(f"{label} is not a valid Testnet WIF: {exc}") from exc


def main() -> int:
    if DEFAULT_CONFIG.network != "testnet4":
        print(
            "Error: set BITCOIN_NETWORK=testnet4 in .env before running this script.",
            file=sys.stderr,
        )
        return 1
    if DEFAULT_CONFIG.use_mock_services:
        print(
            "Error: set USE_MOCK_SERVICES=false in .env; this script broadcasts to Testnet4.",
            file=sys.stderr,
        )
        return 1

    wif1 = getpass.getpass("Private_key_wif (Signer 1, hidden): ").strip()
    wif2 = getpass.getpass("Private_key_wif (Signer 2, hidden): ").strip()
    receiver_address = input("Address (Receiver): ").strip()
    amount_text = input("Amount-satoshis: ").strip()

    try:
        amount_satoshis = int(amount_text)
    except ValueError:
        print("Error: Amount-satoshis must be an integer.", file=sys.stderr)
        return 1

    try:
        signer1 = _parse_wif(wif1, "Signer 1")
        signer2 = _parse_wif(wif2, "Signer 2")
        core = BitcoinCoreService(DEFAULT_CONFIG)
        service = MultisigService(core)
        redeem_script = service.create_2of2_redeem_script(
            bytes(signer1.pub),
            bytes(signer2.pub),
        )
        sender_address = str(P2SHBitcoinAddress.from_redeemScript(redeem_script))
        print("Multisig sender address:", sender_address)

        signed, broadcast = service.spend_locked_funds(
            private_key1_wif=wif1,
            private_key2_wif=wif2,
            redeem_script_hex=redeem_script.hex(),
            destination_address=receiver_address,
            amount_satoshis=amount_satoshis,
            auto_broadcast=True,
        )
    except BitcoinLabError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if broadcast is None:
        print("Error: transaction was signed but no broadcast result was returned.", file=sys.stderr)
        return 1
    if not broadcast.success or broadcast.is_mock:
        print("Error: transaction was not broadcast to Testnet4.", file=sys.stderr)
        print(broadcast.message, file=sys.stderr)
        return 1

    print("Signed TXID:", signed.txid)
    print("Fee (satoshis):", signed.fee_satoshis)
    print("Broadcast success:", broadcast.success)
    print("Explorer:", broadcast.explorer_url)
    print(broadcast.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
