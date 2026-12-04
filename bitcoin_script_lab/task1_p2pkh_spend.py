"""
Task 1 - Bước 2: Chi tiêu số tiền đã khóa vào địa chỉ P2PKH.

Ví dụ:
  # tự tìm UTXO trên mạng, kiểm tra cục bộ, chưa broadcast
  python task1_p2pkh_spend.py --to <địa_chỉ_nhận_testnet>

  # broadcast thật
  python task1_p2pkh_spend.py --to <địa_chỉ_nhận> --broadcast

  # chỉ định UTXO thủ công (không cần mạng để dựng tx)
  python task1_p2pkh_spend.py --to <địa_chỉ> --txid <txid> --vout 0 --value 100000
"""
import argparse

import common
from common import (
    CBitcoinSecret, P2PKHBitcoinAddress, CBitcoinAddress,
    load_wallet, pick_utxos, print_inputs, build_signed_tx, sign_p2pkh, fetch_fee_rate, finish,
)

WALLET = "task1_wallet.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True, help="địa chỉ testnet nhận tiền")
    ap.add_argument("--amount", type=int, default=None,
                    help="số satoshi gửi (bỏ trống = gửi hết mọi UTXO trừ phí)")
    ap.add_argument("--txid")
    ap.add_argument("--vout", type=int)
    ap.add_argument("--value", type=int, help="giá trị UTXO (satoshi), dùng cùng --txid")
    ap.add_argument("--fee-rate", type=float, default=None, help="sat/vByte")
    ap.add_argument("--min-conf", type=int, default=1, help="0 = chấp nhận UTXO chưa xác nhận")
    ap.add_argument("--broadcast", action="store_true")
    ap.add_argument("--evidence", action="store_true",
                    help="ghi output + JSON vào evidence/task1_<dryrun|broadcast>.*")
    args = ap.parse_args()
    if args.evidence:
        common.start_evidence("task1", args.broadcast)

    w = load_wallet(WALLET)
    try:
        private_key = CBitcoinSecret(w["wif"])
    except Exception:   # không in lại WIF
        raise SystemExit(f"[!] WIF trong {WALLET} không hợp lệ (sai định dạng / checksum).")
    address = P2PKHBitcoinAddress.from_pubkey(private_key.pub)
    if str(address) != w["address"]:
        raise SystemExit(f"[!] {WALLET}: WIF ra địa chỉ {address}, không khớp {w['address']}.")
    script_pubkey = address.to_scriptPubKey()
    CBitcoinAddress(args.to)  # ném lỗi nếu địa chỉ nhận sai định dạng / sai mạng

    utxos = pick_utxos(str(address), args.txid, args.vout, args.value, args.min_conf)
    fee_rate = args.fee_rate if args.fee_rate else (
        fetch_fee_rate() if args.txid is None else common.DEFAULT_FEE_RATE)

    try:
        tx, fee, chosen = build_signed_tx(
            utxos, args.to, args.amount, fee_rate,
            change_script=script_pubkey,          # tiền thừa quay về chính địa chỉ này
            script_pubkey=script_pubkey,
            sign_fn=lambda tx, i: sign_p2pkh(tx, i, private_key, script_pubkey),
        )
    except (ValueError, common.ValidationError) as e:   # thiếu tiền / dust / script sai
        raise SystemExit(f"[!] {type(e).__name__}: {e}")
    print_inputs(chosen)
    print("[+] Script đã được xác thực cục bộ (scriptSig + scriptPubKey -> True)")
    finish(tx, fee, args.broadcast, chosen)


if __name__ == "__main__":
    main()
