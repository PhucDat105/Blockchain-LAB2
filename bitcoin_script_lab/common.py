"""
common.py - Tiện ích dùng chung cho Task 1 (P2PKH) và Task 2 (Multisig 2-of-2).

LƯU Ý QUAN TRỌNG: SelectParams('testnet') phải được gọi TRƯỚC khi tạo bất kỳ
địa chỉ nào, nếu không thư viện sẽ tạo địa chỉ mainnet. Vì vậy mọi script đều
phải `import common` đầu tiên.

Các hàm create_txin / create_txout / create_signed_transaction / broadcast_tx
trong đề bài là giả mã (python-bitcoinlib không có sẵn). Ở đây ta tự cài đặt
tương đương bằng các lớp thật của thư viện.
"""
import ctypes.util
import glob
import json
import math
import os
import sys
import time

import requests

# Windows: khi pipe/redirect, stdout mặc định cp1252 -> in tiếng Việt lỗi UnicodeEncodeError.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure") and (_stream.encoding or "").lower() != "utf-8":
        _stream.reconfigure(encoding="utf-8", errors="replace")


def _patch_libcrypto_lookup():
    """
    Windows / macOS: ctypes.util.find_library('ssl') trả về None nên
    bitcoin.core.key gọi LoadLibrary(None) -> TypeError ngay khi import.
    Ta chỉ can thiệp khi KHÔNG tìm thấy OpenSSL; Linux bình thường không bị ảnh hưởng.
    """
    orig = ctypes.util.find_library
    if orig("ssl") or orig("libeay32"):
        return
    candidates = []
    for prefix in {sys.prefix, sys.base_prefix}:
        candidates += glob.glob(os.path.join(prefix, "DLLs", "libcrypto*.dll"))
        candidates += glob.glob(os.path.join(prefix, "Library", "bin", "libcrypto*.dll"))
    candidates += ["/opt/homebrew/opt/openssl@3/lib/libcrypto.dylib",
                   "/usr/local/opt/openssl@3/lib/libcrypto.dylib"]
    found = next((c for c in candidates if os.path.isfile(c)), None)
    if found:
        ctypes.util.find_library = (
            lambda name: orig(name) or (found if name in ("ssl.35", "ssl", "libeay32") else None))


_patch_libcrypto_lookup()   # phải chạy TRƯỚC khi import bitcoin.wallet / bitcoin.core.key

from bitcoin import SelectParams  # noqa: E402

# Testnet4 (BIP94) dùng cùng tiền tố địa chỉ (m/n, 2) và WIF với testnet3,
# nên tham số "testnet" của thư viện dùng được cho cả hai.
SelectParams("testnet")  # <-- bắt buộc, phải chạy trước mọi thứ khác

from bitcoin.core import (  # noqa: E402
    COutPoint, CMutableTxIn, CMutableTxOut, CMutableTransaction, ValidationError, lx, b2x, b2lx,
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

# API kiểu Esplora. Mặc định Testnet4 (mempool.space). Có thể đổi bằng biến môi trường.
# CẢNH BÁO: ".../testnet/api" (blockstream, mempool) là sổ cái TESTNET3 - khác chuỗi hoàn toàn.
TESTNET4_API = "https://mempool.space/testnet4/api"
API_BASE = os.environ.get("ESPLORA_API", TESTNET4_API).rstrip("/")

DUST_LIMIT = 546          # satoshi - output nhỏ hơn mức này bị node từ chối
DEFAULT_FEE_RATE = 2      # sat/vByte, dùng khi không lấy được ước lượng từ mạng
MIN_FEE_RATE = 1          # sat/vByte - dưới mức này node trả "min relay fee not met"
MAX_FEE_RATE = 500        # sat/vByte - chặn gõ nhầm làm mất tiền vào phí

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
# Nhiều mạng gia đình / ký túc xá không có IPv6 thật nhưng DNS vẫn trả IPv6 trước;
# requests (khác curl) không tự chuyển sang IPv4 nên treo hàng phút. Mặc định chỉ dùng IPv4.
if os.environ.get("USE_IPV6") != "1":
    import urllib3.util.connection as _u3conn
    _u3conn.HAS_IPV6 = False


def _check_api_network():
    """Chặn lệch mạng: code dùng Testnet4, API phải là Testnet4 (giống guard của src/config.py)."""
    if "/testnet4" not in API_BASE and os.environ.get("ALLOW_NON_TESTNET4") != "1":
        sys.exit(f"[!] ESPLORA_API={API_BASE} không phải endpoint Testnet4.\n"
                 f"    Dùng {TESTNET4_API} (mặc định), hoặc đặt ALLOW_NON_TESTNET4=1 nếu cố ý.")


def _api(method, path, retries=3, **kw):
    """Gọi API, thử lại khi lỗi mạng / 429 / 5xx (backoff 1s, 2s)."""
    _check_api_network()
    last = None
    for attempt in range(retries):
        try:
            r = requests.request(method, f"{API_BASE}{path}", timeout=(10, 30), **kw)
            if r.status_code != 429 and r.status_code < 500:
                return r
            last = requests.HTTPError(f"HTTP {r.status_code}: {r.text[:200]}", response=r)
        except (requests.ConnectionError, requests.Timeout) as e:
            last = e
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    raise last


def fetch_utxos(address, min_conf=1):
    """Lấy danh sách UTXO của một địa chỉ, mới nhất sau cùng."""
    r = _api("GET", f"/address/{address}/utxo")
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
        r = _api("GET", "/fee-estimates", retries=1)
        r.raise_for_status()
        est = r.json()
        rate = est.get("6") or est.get("3") or default
        return min(max(float(MIN_FEE_RATE), float(rate)), float(MAX_FEE_RATE))
    except (requests.RequestException, ValueError):
        return float(default)


def broadcast_tx(raw_hex):
    """Phát giao dịch lên mạng testnet. Trả về txid."""
    try:
        r = _api("POST", "/tx", data=raw_hex)
    except requests.RequestException as e:
        sys.exit(f"[!] Broadcast thất bại (lỗi mạng: {e}). Raw hex ở trên vẫn dùng được.")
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
# Dựng giao dịch chi tiêu một hoặc nhiều UTXO của cùng một địa chỉ
# --------------------------------------------------------------------------
def select_utxos(utxos, target):
    """Largest-first: chọn UTXO lớn trước cho tới khi đủ `target` -> ít input nhất, phí thấp nhất."""
    chosen, total = [], 0
    for u in sorted(utxos, key=lambda u: (-u["value"], u["txid"], u["vout"])):
        chosen.append(u)
        total += u["value"]
        if total >= target:
            return chosen
    raise ValueError(f"Không đủ tiền: tổng {len(chosen)} UTXO = {total} sat < cần {target} sat.")


def _build(utxos, dest_script, change_script, amount, fee, sign_fn):
    value = sum(u["value"] for u in utxos)
    if amount is None:                       # sweep: gửi hết trừ phí
        amount = value - fee
    change = value - amount - fee
    if amount < DUST_LIMIT:
        raise ValueError(f"Số tiền gửi ({amount} sat) nhỏ hơn dust limit ({DUST_LIMIT}).")
    if change < 0:
        raise ValueError(f"Không đủ tiền: UTXO {value} sat < amount {amount} + fee {fee}.")

    txins = [CMutableTxIn(COutPoint(lx(u["txid"]), u["vout"])) for u in utxos]
    outs = [CMutableTxOut(amount, dest_script)]
    if change >= DUST_LIMIT:                 # có tiền thừa -> trả về địa chỉ nguồn
        outs.append(CMutableTxOut(change, change_script))
    # (change < dust thì bỏ output, phần lẻ đó thành phí - phí thực tế tính lại ở dưới)
    tx = CMutableTransaction(txins, outs)
    for i, txin in enumerate(tx.vin):        # ký SAU khi đã có đủ input + output
        txin.scriptSig = sign_fn(tx, i)
    return tx


def build_signed_tx(utxos, dest_address, amount, fee_rate, change_script, script_pubkey, sign_fn):
    """
    Dựng + ký + kiểm tra cục bộ từng input. Phí lặp tới khi phí >= kích thước thật * fee_rate.
    amount=None nghĩa là gửi toàn bộ các UTXO trừ phí.
    sign_fn(tx, i) trả về scriptSig cho input thứ i.
    Trả về (tx, phí thực tế = tổng input - tổng output, danh sách UTXO đã dùng).
    """
    if not (MIN_FEE_RATE <= fee_rate <= MAX_FEE_RATE):
        raise ValueError(f"fee-rate {fee_rate} sat/vB nằm ngoài [{MIN_FEE_RATE}, {MAX_FEE_RATE}].")
    if not utxos:
        raise ValueError("Không có UTXO nào để chi tiêu.")
    dest_script = CBitcoinAddress(dest_address).to_scriptPubKey()

    fee = 0
    for _ in range(5):
        chosen = list(utxos) if amount is None else select_utxos(utxos, amount + fee)
        tx = _build(chosen, dest_script, change_script, amount, fee, sign_fn)
        # +2 byte/input dự phòng: chữ ký DER dài 71-73 byte tùy lần ký
        needed = math.ceil((len(tx.serialize()) + 2 * len(chosen)) * fee_rate)
        if needed <= fee:
            break
        fee = needed
    else:
        raise ValueError("Không tính được phí ổn định (thử lại với --fee-rate khác).")

    # Xác thực script cục bộ như node thật sẽ làm, cho TỪNG input (ném lỗi nếu sai)
    for i, txin in enumerate(tx.vin):
        VerifyScript(txin.scriptSig, script_pubkey, tx, i, STANDARD_FLAGS)

    real_fee = sum(u["value"] for u in chosen) - sum(o.nValue for o in tx.vout)
    return tx, real_fee, chosen


def pick_utxos(address, txid, vout, value, min_conf):
    """Dùng UTXO do người dùng chỉ định, hoặc lấy mọi UTXO của địa chỉ trên mạng."""
    if txid is not None:
        if vout is None or value is None:
            sys.exit("[!] Khi dùng --txid phải kèm cả --vout và --value (satoshi).")
        if len(txid) != 64 or any(c not in "0123456789abcdefABCDEF" for c in txid):
            sys.exit("[!] --txid phải là chuỗi hex dài đúng 64 ký tự.")
        if vout < 0 or value <= 0:
            sys.exit("[!] --vout phải >= 0 và --value phải > 0.")
        return [{"txid": txid.lower(), "vout": vout, "value": value}]
    try:
        utxos = fetch_utxos(address, min_conf)
    except requests.RequestException as e:
        sys.exit(f"[!] Không gọi được API ({API_BASE}): {type(e).__name__}.\n"
                 f"    Kiểm tra mạng, hoặc tự tra UTXO trên block explorer Testnet4 rồi chạy lại với\n"
                 f"    --txid <txid> --vout <n> --value <satoshi>.")
    if not utxos:
        sys.exit(f"[!] Chưa thấy UTXO nào cho {address}. Hãy xin tiền từ faucet và chờ "
                 f"giao dịch được xác nhận (hoặc dùng --min-conf 0 để chấp nhận chưa xác nhận).")
    print(f"[+] Tìm thấy {len(utxos)} UTXO, tổng {sum(u['value'] for u in utxos)} sat")
    return utxos


def print_inputs(chosen):
    for u in chosen:
        print(f"[+] UTXO sẽ dùng: {u['txid']}:{u['vout']}  ({u['value']} sat)")


# --------------------------------------------------------------------------
# Minh chứng: tự ghi output (UTF-8) + bản ghi JSON vào evidence/
# --------------------------------------------------------------------------
EVIDENCE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence")
_evidence = {}


class _Tee:
    def __init__(self, console, logfile):
        self.console, self.logfile = console, logfile

    def write(self, s):
        self.console.write(s)
        self.logfile.write(s)
        self.logfile.flush()
        return len(s)

    def flush(self):
        self.console.flush()
        self.logfile.flush()

    def __getattr__(self, name):
        return getattr(self.console, name)


def redact_argv(argv):
    """Che giá trị của --wif để không lọt WIF vào file minh chứng."""
    out, hide = [], False
    for a in argv:
        if hide:
            out.append("***")
            hide = False
        elif a == "--wif":
            out.append(a)
            hide = True
        elif a.startswith("--wif="):
            out.append("--wif=***")
        else:
            out.append(a)
    return out


def start_evidence(task, broadcast):
    """Bật ghi minh chứng cho lệnh spend: evidence/<task>_<dryrun|broadcast>.txt + .json"""
    import platform
    from datetime import datetime, timezone
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    name = f"{task}_{'broadcast' if broadcast else 'dryrun'}"
    f = open(os.path.join(EVIDENCE_DIR, name + ".txt"), "w", encoding="utf-8")
    f.write(f"# {datetime.now(timezone.utc).isoformat(timespec='seconds')} | "
            f"{platform.platform()} | Python {platform.python_version()} | API {API_BASE}\n"
            f"$ python {' '.join(redact_argv(sys.argv))}\n\n")
    sys.stdout = _Tee(sys.stdout, f)
    sys.stderr = _Tee(sys.stderr, f)     # lỗi sys.exit(...) cũng được ghi lại
    _evidence.update(name=name, task=task)
    print(f"[i] Ghi minh chứng vào evidence/{name}.txt và .json")


def _save_evidence_json(tx, fee, chosen, broadcast_txid):
    if not _evidence:
        return
    from datetime import datetime, timezone
    record = {
        "task": _evidence["task"],
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "api": API_BASE,
        "txid_expected": b2lx(tx.GetTxid()),
        "txid_broadcast": broadcast_txid,
        "fee_sat": fee,
        "size_bytes": len(tx.serialize()),
        "inputs": chosen or [],
        "outputs": [{"value": o.nValue, "address": str(CBitcoinAddress.from_scriptPubKey(o.scriptPubKey))}
                    for o in tx.vout],
        "raw_hex": b2x(tx.serialize()),
    }
    path = os.path.join(EVIDENCE_DIR, _evidence["name"] + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)


def finish(tx, fee, do_broadcast, chosen=None):
    raw = b2x(tx.serialize())
    expected = b2lx(tx.GetTxid())
    print(f"[+] Phí: {fee} sat | kích thước: {len(tx.serialize())} byte"
          f" | {len(tx.vin)} input, {len(tx.vout)} output")
    print(f"[+] txid (dự kiến): {expected}")
    print(f"[+] Raw tx hex:\n{raw}")
    if do_broadcast:
        _save_evidence_json(tx, fee, chosen, None)   # lưu trước: broadcast lỗi vẫn còn raw hex
        txid = broadcast_tx(raw)
        _save_evidence_json(tx, fee, chosen, txid)
        print(f"[+] ĐÃ BROADCAST. txid = {txid}\n    Xem tại: {explorer_url(txid)}")
        if txid != expected:
            print(f"[!] CẢNH BÁO: txid node trả về khác txid dự kiến ({expected}).")
    else:
        _save_evidence_json(tx, fee, chosen, None)
        print("\n[i] Chưa broadcast (dry-run). Thêm --broadcast để phát lên mạng, "
              "hoặc dán hex ở trên vào trang 'broadcast transaction' của mempool.space/testnet4.")
