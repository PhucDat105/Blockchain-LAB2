"""Prompt for a P2PKH sender WIF, receiver address, and amount; broadcast on Testnet4."""

import getpass
import sys

from src.config import DEFAULT_CONFIG
from src.core.bitcoin_service import BitcoinCoreService
from src.exceptions import BitcoinLabError
from src.p2pkh.service import P2PKHService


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

    private_key_wif = getpass.getpass("Private_key_wif (Sender, hidden): ").strip()
    receiver_address = input("Address (Receiver): ").strip()
    amount_text = input("Amount-satoshis: ").strip()

    try:
        amount_satoshis = int(amount_text)
    except ValueError:
        print("Error: Amount-satoshis must be an integer.", file=sys.stderr)
        return 1

    try:
        service = P2PKHService(BitcoinCoreService(DEFAULT_CONFIG))
        sender = service.load_keypair_from_wif(private_key_wif)
        print("Sender address:", sender.address)

        signed, broadcast = service.spend_locked_funds(
            private_key_wif=private_key_wif,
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
