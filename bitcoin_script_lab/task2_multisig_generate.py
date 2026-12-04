"""
Task 2 - Bước 1: Tạo địa chỉ P2SH multisig 2-of-2 (testnet).

Chạy:
  python task2_multisig_generate.py                       # tự sinh 2 khóa
  python task2_multisig_generate.py --pubkeys <hex1> <hex2>   # dùng public key được cấp
                                                          # (khi đó muốn chi tiêu phải có
                                                          #  private key tương ứng)
"""
import argparse
import os

import common
from common import (
    CBitcoinSecret, P2SHBitcoinAddress, make_multisig_redeem_script, save_wallet,
)

WALLET = "task2_wallet.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pubkeys", nargs=2, metavar=("PUB1", "PUB2"),
                    help="2 public key (hex) được cung cấp sẵn")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    data = {}
    if args.pubkeys:
        pub1, pub2 = (bytes.fromhex(p) for p in args.pubkeys)
    else:
        key1 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
        key2 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
        pub1, pub2 = key1.pub, key2.pub
        data["wifs"] = [str(key1), str(key2)]
        print("Private Key 1 (WIF):", key1)
        print("Private Key 2 (WIF):", key2)

    # Redeem script: OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG
    redeem_script = make_multisig_redeem_script(pub1, pub2)
    # Địa chỉ P2SH = Base58Check(version || HASH160(redeem_script))
    address = P2SHBitcoinAddress.from_redeemScript(redeem_script)

    print("Public Key 1     :", bytes(pub1).hex())
    print("Public Key 2     :", bytes(pub2).hex())
    print("Redeem Script    :", redeem_script.hex())
    print("Redeem (asm)     :", repr(redeem_script))
    print("Multisig Address :", address)
    print("scriptPubKey     :", repr(address.to_scriptPubKey()), " (OP_HASH160 <scriptHash> OP_EQUAL)")

    data.update({
        "pubkeys": [bytes(pub1).hex(), bytes(pub2).hex()],
        "redeem_script": redeem_script.hex(),
        "address": str(address),
    })
    save_wallet(WALLET, data, force=args.force)
    print("\n[i] Bước tiếp theo: gửi testnet BTC từ faucet tới địa chỉ multisig trên.")


if __name__ == "__main__":
    main()
