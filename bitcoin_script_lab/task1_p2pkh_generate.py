"""
Task 1 - Bước 1: Tạo khóa + địa chỉ P2PKH (testnet), in ra scriptPubKey.

Chạy:  python task1_p2pkh_generate.py
Sau đó: xin testnet BTC từ faucet về địa chỉ được in ra.
"""
import argparse
import os

import common
from common import CBitcoinSecret, P2PKHBitcoinAddress, save_wallet

WALLET = "task1_wallet.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="ghi đè ví cũ")
    args = ap.parse_args()

    # 1. Private key: 32 byte ngẫu nhiên an toàn (os.urandom dùng CSPRNG của hệ điều hành)
    private_key = CBitcoinSecret.from_secret_bytes(os.urandom(32))
    # 2. Public key = private_key * G trên đường cong secp256k1
    public_key = private_key.pub
    # 3. Address = Base58Check(version || HASH160(public_key))
    address = P2PKHBitcoinAddress.from_pubkey(public_key)
    # 4. scriptPubKey: điều kiện "khóa" tiền vào địa chỉ này
    script_pubkey = address.to_scriptPubKey()

    print("Private Key (WIF):", private_key)
    print("Public Key       :", public_key.hex())
    print("Bitcoin Address  :", address)
    print("scriptPubKey     :", repr(script_pubkey))
    print("  (OP_DUP OP_HASH160 <pubKeyHash> OP_EQUALVERIFY OP_CHECKSIG)")

    save_wallet(WALLET, {
        "wif": str(private_key),
        "pubkey": public_key.hex(),
        "address": str(address),
    }, force=args.force)
    print("\n[i] Bước tiếp theo: gửi testnet BTC từ faucet tới địa chỉ trên.")


if __name__ == "__main__":
    main()
