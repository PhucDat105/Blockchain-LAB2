"""
common.py - Tiện ích dùng chung cho Task 1 (P2PKH) và Task 2 (Multisig 2-of-2).

LƯU Ý QUAN TRỌNG: SelectParams('testnet') phải được gọi TRƯỚC khi tạo bất kỳ
địa chỉ nào, nếu không thư viện sẽ tạo địa chỉ mainnet. Vì vậy mọi script đều
phải `import common` đầu tiên.

Các hàm create_txin / create_txout / create_signed_transaction / broadcast_tx
trong đề bài là giả mã (python-bitcoinlib không có sẵn). Ở đây ta tự cài đặt
tương đương bằng các lớp thật của thư viện.
"""
import json
import math
import os
import sys

import requests
from bitcoin import SelectParams

SelectParams("testnet")  # <-- bắt buộc, phải chạy trước mọi thứ khác

from bitcoin.core import (  # noqa: E402
    COutPoint, CMutableTxIn, CMutableTxOut, CMutableTransaction, lx, b2x, b2lx,
)
from bitcoin.core.script import (  # noqa: E402
    CScript, SignatureHash, SIGHASH_ALL,
    OP_0, OP_2, OP_CHECKMULTISIG,
)
from bitcoin.core.scripteval import (  # noqa: E402
    VerifyScript, VerifyScriptError,
    SCRIPT_VERIFY_P2SH, SCRIPT_VERIFY_STRICTENC, SCRIPT_VERIFY_DERSIG,
    SCRIPT_VERIFY_LOW_S, SCRIPT_VERIFY_NULLDUMMY,
)
from bitcoin.wallet import (  # noqa: E402
    CBitcoinSecret, CBitcoinAddress, P2PKHBitcoinAddress, P2SHBitcoinAddress,
)

# API kiểu Esplora (Blockstream / mempool.space). Có thể đổi bằng biến môi trường.
API_BASE = os.environ.get("ESPLORA_API", "https://blockstream.info/testnet/api").rstrip("/")

DUST_LIMIT = 546          # satoshi - output nhỏ hơn mức này bị node từ chối
DEFAULT_FEE_RATE = 2      # sat/vByte, dùng khi không lấy được ước lượng từ mạng

# Các cờ kiểm tra "chuẩn" (standardness) giống node thật khi relay giao dịch
STANDARD_FLAGS = (
    SCRIPT_VERIFY_P2SH, SCRIPT_VERIFY_STRICTENC, SCRIPT_VERIFY_DERSIG,
    SCRIPT_VERIFY_LOW_S, SCRIPT_VERIFY_NULLDUMMY,
)


# --------------------------------------------------------------------------
# Lưu / đọc ví (CHỈ dùng cho testnet!)
# --------------------------------------------------------------------------
def save_wallet(path, data, force=False):
    if os.path.exists(path) and not force:
        sys.exit(f"[!] {path} đã tồn tại. Dùng --force để ghi đè "
                 f"(cẩn thận: mất khóa riêng = mất tiền trong ví cũ).")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"[+] Đã lưu ví vào {path}")


def load_wallet(path):
    if not os.path.exists(path):
        sys.exit(f"[!] Không thấy {path}. Hãy chạy script generate trước.")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# Giao tiếp mạng (Esplora API)
# --------------------------------------------------------------------------
def fetch_utxos(address, min_conf=1):
    """Lấy danh sách UTXO của một địa chỉ, mới nhất sau cùng."""
    r = requests.get(f"{API_BASE}/address/{address}/utxo", timeout=30)
    r.raise_for_status()
    utxos = []
    for u in r.json():
        confirmed = u.get("status", {}).get("confirmed", False)
        if min_conf > 0 and not confirmed:
            continue
        utxos.append({"txid": u["txid"], "vout": u["vout"], "value": u["value"]})
    return utxos


def fetch_fee_rate(default=DEFAULT_FEE_RATE):
    """Ước lượng phí (sat/vB) cho ~6 block; lỗi mạng thì dùng mặc định."""
    try:
        r = requests.get(f"{API_BASE}/fee-estimates", timeout=15)
        r.raise_for_status()
        est = r.json()
        rate = est.get("6") or est.get("3") or default
        return max(1.0, float(rate))
    except Exception:
        return float(default)


def broadcast_tx(raw_hex):
    """Phát giao dịch lên mạng testnet. Trả về txid."""
    r = requests.post(f"{API_BASE}/tx", data=raw_hex, timeout=30)
    if r.status_code != 200:
        sys.exit(f"[!] Broadcast thất bại ({r.status_code}): {r.text}")
    return r.text.strip()


def explorer_url(txid):
    base = API_BASE.replace("/api", "")
    return f"{base}/tx/{txid}"


# --------------------------------------------------------------------------
# Ký giao dịch
# --------------------------------------------------------------------------
def sign_p2pkh(tx, in_idx, priv, script_pubkey):
    """scriptSig = <signature> <publicKey>"""
    sighash = SignatureHash(script_pubkey, tx, in_idx, SIGHASH_ALL)
    sig = priv.sign(sighash) + bytes([SIGHASH_ALL])
    return CScript([sig, priv.pub])


def sign_multisig(tx, in_idx, privs, redeem_script, redeem_pubkeys):
    """
    scriptSig = OP_0 <sig1> <sig2> <redeemScript>

    - OP_0: phần tử đệm do lỗi off-by-one của OP_CHECKMULTISIG.
    - Với P2SH, ta ký trên *redeem script* (không phải scriptPubKey).
    - Thứ tự chữ ký PHẢI khớp thứ tự public key trong redeem script.
    """
    sighash = SignatureHash(redeem_script, tx, in_idx, SIGHASH_ALL)
    sig_by_pub = {bytes(p.pub): p.sign(sighash) + bytes([SIGHASH_ALL]) for p in privs}
    ordered = [sig_by_pub[bytes(pk)] for pk in redeem_pubkeys if bytes(pk) in sig_by_pub]
    return CScript([OP_0, *ordered, redeem_script])


def make_multisig_redeem_script(pub1, pub2):
    """2-of-2: OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG"""
    return CScript([OP_2, bytes(pub1), bytes(pub2), OP_2, OP_CHECKMULTISIG])


# --------------------------------------------------------------------------
# Dựng giao dịch chi tiêu 1 UTXO
# --------------------------------------------------------------------------
def _build(utxo, dest_script, change_script, amount, fee, sign_fn):
    value = utxo["value"]
    if amount is None:                       # sweep: gửi hết trừ phí
        amount = value - fee
    change = value - amount - fee
    if amount < DUST_LIMIT:
        raise ValueError(f"Số tiền gửi ({amount} sat) nhỏ hơn dust limit ({DUST_LIMIT}).")
    if change < 0:
        raise ValueError(f"Không đủ tiền: UTXO {value} sat < amount {amount} + fee {fee}.")

    txin = CMutableTxIn(COutPoint(lx(utxo["txid"]), utxo["vout"]))
    outs = [CMutableTxOut(amount, dest_script)]
    if change >= DUST_LIMIT:                 # có tiền thừa -> trả về địa chỉ nguồn
        outs.append(CMutableTxOut(change, change_script))
    tx = CMutableTransaction([txin], outs)
    txin.scriptSig = sign_fn(tx)             # ký SAU khi đã có đủ output
    return tx


def build_signed_tx(utxo, dest_address, amount, fee_rate, change_script, script_pubkey, sign_fn):
    """
    Dựng + ký + kiểm tra cục bộ. Tính phí bằng cách dựng thử 2 lần để biết kích thước thật.
    amount=None nghĩa là gửi toàn bộ UTXO trừ phí.
    """
    dest_script = CBitcoinAddress(dest_address).to_scriptPubKey()
    fee = 1000
    for _ in range(2):
        tx = _build(utxo, dest_script, change_script, amount, fee, sign_fn)
        fee = math.ceil((len(tx.serialize()) + 2) * fee_rate)   # +2 byte dự phòng độ dài chữ ký
    tx = _build(utxo, dest_script, change_script, amount, fee, sign_fn)

    # Xác thực script cục bộ như node thật sẽ làm (ném lỗi nếu sai)
    VerifyScript(tx.vin[0].scriptSig, script_pubkey, tx, 0, STANDARD_FLAGS)
    return tx, fee


def pick_utxo(address, txid, vout, value, min_conf):
    """Dùng UTXO do người dùng chỉ định, hoặc tự tìm UTXO lớn nhất trên mạng."""
    if txid is not None:
        if vout is None or value is None:
            sys.exit("[!] Khi dùng --txid phải kèm cả --vout và --value (satoshi).")
        if len(txid) != 64 or any(c not in "0123456789abcdefABCDEF" for c in txid):
            sys.exit("[!] --txid phải là chuỗi hex dài đúng 64 ký tự.")
        return {"txid": txid, "vout": vout, "value": value}
    try:
        utxos = fetch_utxos(address, min_conf)
    except requests.RequestException as e:
        sys.exit(f"[!] Không gọi được API ({API_BASE}): {type(e).__name__}.\n"
                 f"    Kiểm tra mạng, hoặc tự tra UTXO trên block explorer testnet rồi chạy lại với\n"
                 f"    --txid <txid> --vout <n> --value <satoshi>.")
    if not utxos:
        sys.exit(f"[!] Chưa thấy UTXO nào cho {address}. Hãy xin tiền từ faucet và chờ "
                 f"giao dịch được xác nhận (hoặc dùng --min-conf 0 để chấp nhận chưa xác nhận).")
    utxo = max(utxos, key=lambda u: u["value"])
    print(f"[+] UTXO sẽ dùng: {utxo['txid']}:{utxo['vout']}  ({utxo['value']} sat)")
    return utxo


def finish(tx, fee, do_broadcast):
    raw = b2x(tx.serialize())
    print(f"[+] Phí: {fee} sat | kích thước: {len(tx.serialize())} byte")
    print(f"[+] txid (dự kiến): {b2lx(tx.GetTxid())}")
    print(f"[+] Raw tx hex:\n{raw}")
    if do_broadcast:
        txid = broadcast_tx(raw)
        print(f"[+] ĐÃ BROADCAST. txid = {txid}\n    Xem tại: {explorer_url(txid)}")
    else:
        print("\n[i] Chưa broadcast (dry-run). Thêm --broadcast để phát lên mạng, "
              "hoặc dán hex ở trên vào trang 'broadcast transaction' của block explorer testnet.")
