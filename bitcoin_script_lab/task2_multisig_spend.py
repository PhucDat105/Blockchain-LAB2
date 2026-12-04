"""
Task 2 - Bước 2: Chi tiêu số tiền từ địa chỉ multisig 2-of-2.

Ví dụ:
  python task2_multisig_spend.py --to <địa_chỉ_nhận_testnet>              # dry-run
  python task2_multisig_spend.py --to <địa_chỉ_nhận_testnet> --broadcast
  python task2_multisig_spend.py --to <addr> --wif <WIF1> --wif <WIF2>    # khóa nhập tay
"""
import argparse

import common
from common import (
    CBitcoinSecret, CBitcoinAddress, CScript, P2SHBitcoinAddress,
    load_wallet, pick_utxos, print_inputs, build_signed_tx, sign_multisig, fetch_fee_rate, finish,
)

WALLET = "task2_wallet.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True)
    ap.add_argument("--amount", type=int, default=None)
    ap.add_argument("--wif", action="append", help="private key WIF (cần đủ 2 khóa)")
    ap.add_argument("--txid")
    ap.add_argument("--vout", type=int)
    ap.add_argument("--value", type=int)
    ap.add_argument("--fee-rate", type=float, default=None)
    ap.add_argument("--min-conf", type=int, default=1)
    ap.add_argument("--broadcast", action="store_true")
    ap.add_argument("--evidence", action="store_true",
                    help="ghi output + JSON vào evidence/task2_<dryrun|broadcast>.*")
    args = ap.parse_args()
    if args.evidence:
        common.start_evidence("task2", args.broadcast)

    w = load_wallet(WALLET)
    redeem_script = CScript(bytes.fromhex(w["redeem_script"]))
    redeem_pubkeys = [bytes.fromhex(p) for p in w["pubkeys"]]
    address = P2SHBitcoinAddress.from_redeemScript(redeem_script)
    if str(address) != w["address"]:
        raise SystemExit(f"[!] {WALLET}: redeem script ra địa chỉ {address}, không khớp {w['address']}.")
    script_pubkey = address.to_scriptPubKey()
    CBitcoinAddress(args.to)

    wifs = args.wif or w.get("wifs")
    if not wifs or len(wifs) < 2:
        raise SystemExit("[!] 2-of-2 cần ĐỦ 2 private key (trong ví hoặc qua --wif).")
    try:
        privs = [CBitcoinSecret(x) for x in wifs]
    except Exception:   # không in lại WIF
        raise SystemExit("[!] Có WIF không hợp lệ (sai định dạng / checksum).")
    unknown = [p for p in privs if bytes(p.pub) not in redeem_pubkeys]
    if unknown:
        raise SystemExit("[!] Có private key không thuộc redeem script này.")
    if len({bytes(p.pub) for p in privs}) < 2:
        raise SystemExit("[!] Hai private key trùng nhau - 2-of-2 cần 2 khóa KHÁC nhau.")

    utxos = pick_utxos(str(address), args.txid, args.vout, args.value, args.min_conf)
    fee_rate = args.fee_rate if args.fee_rate else (
        fetch_fee_rate() if args.txid is None else common.DEFAULT_FEE_RATE)

    try:
        tx, fee, chosen = build_signed_tx(
            utxos, args.to, args.amount, fee_rate,
            change_script=script_pubkey,
            script_pubkey=script_pubkey,
            sign_fn=lambda tx, i: sign_multisig(tx, i, privs, redeem_script, redeem_pubkeys),
        )
    except (ValueError, common.ValidationError) as e:   # thiếu tiền / dust / script sai
        raise SystemExit(f"[!] {type(e).__name__}: {e}")
    print_inputs(chosen)
    print("[+] Script đã được xác thực cục bộ (OP_0 <sig1> <sig2> <redeemScript> -> True)")
    finish(tx, fee, args.broadcast, chosen)


if __name__ == "__main__":
    main()
