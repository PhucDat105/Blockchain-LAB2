"""Tạo task1_wallet.json / task2_wallet.json từ khóa CŨ (đã dùng trong báo cáo v02).

Chạy trong thư mục bitcoin_script_lab:  python make_wallets.py
WIF được nhập ẩn (getpass), không in ra màn hình. File ví đã có trong .gitignore.
Dùng --force để ghi đè ví đang có.
"""
import argparse
import getpass
import os

import common
from common import CBitcoinSecret, CScript, P2PKHBitcoinAddress, P2SHBitcoinAddress, save_wallet

P2PKH_ADDR = "n3f5LjQ6y1Sykaj8KaU1LDfPp9jpZpzuc3"
P2SH_ADDR = "2N73L8xq9UEa2wHrztDbTTXqt95ParZFJz5"
PUBKEYS = ["026da8af7182d93eaa366f0f85faff77b26ee97737c33a96baaf5209cc08c2dbb8",
           "025ea92657f27ae8a453c754888b6dab662d23b0f470b4cabf996db5e7cc31aa25"]
REDEEM = "5221" + PUBKEYS[0] + "21" + PUBKEYS[1] + "52ae"


def read_wif(prompt):
    try:
        return CBitcoinSecret(getpass.getpass(prompt).strip())
    except Exception:   # sai định dạng / checksum - không in lại chuỗi đã nhập
        raise SystemExit("[!] WIF không hợp lệ (sai định dạng hoặc checksum).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="ghi đè task*_wallet.json đang có")
    args = ap.parse_args()
    existing = [f for f in ("task1_wallet.json", "task2_wallet.json") if os.path.exists(f)]
    if existing and not args.force:   # kiểm tra trước khi hỏi WIF, tránh ghi dở 1 file
        raise SystemExit(f"[!] Đã có {', '.join(existing)}. Sao lưu rồi chạy lại với --force.")

    alice = read_wif("WIF Alice (P2PKH sender): ")
    addr = str(P2PKHBitcoinAddress.from_pubkey(alice.pub))
    if addr != P2PKH_ADDR:
        raise SystemExit(f"[!] WIF Alice ra địa chỉ {addr}, không phải {P2PKH_ADDR}")

    k1 = read_wif("WIF multisig key 1: ")
    k2 = read_wif("WIF multisig key 2: ")
    if sorted([k1.pub.hex(), k2.pub.hex()]) != sorted(PUBKEYS):
        raise SystemExit("[!] Hai WIF multisig không khớp 2 public key trong redeem script cũ")
    if str(P2SHBitcoinAddress.from_redeemScript(CScript(bytes.fromhex(REDEEM)))) != P2SH_ADDR:
        raise SystemExit("[!] Redeem script không ra đúng địa chỉ P2SH")

    save_wallet("task1_wallet.json",
                {"wif": str(alice), "pubkey": alice.pub.hex(), "address": addr}, force=args.force)
    save_wallet("task2_wallet.json",
                {"wifs": [str(k1), str(k2)], "pubkeys": PUBKEYS, "redeem_script": REDEEM,
                 "address": P2SH_ADDR}, force=args.force)
    print("[+] OK: đã tạo task1_wallet.json và task2_wallet.json (khớp địa chỉ trong báo cáo)")


if __name__ == "__main__":
    main()
