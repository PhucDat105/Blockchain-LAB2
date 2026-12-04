"""
selftest.py - Kiểm thử OFFLINE (không cần mạng, không cần faucet).

Mục đích: chứng minh code ký/xác thực đúng, và minh họa vì sao script
thất bại khi sai (rất hữu ích để trả lời vấn đáp).

Chạy:  python selftest.py
"""
import os

from bitcoin.core import ValidationError

import common
from common import (
    CBitcoinSecret, P2PKHBitcoinAddress, P2SHBitcoinAddress, CScript,
    CMutableTxIn, CMutableTxOut, CMutableTransaction, COutPoint, lx,
    SignatureHash, SIGHASH_ALL, OP_0, VerifyScript, VerifyScriptError,
    STANDARD_FLAGS, sign_p2pkh, sign_multisig, make_multisig_redeem_script,
    build_signed_tx,
)

FAKE_TXID = "aa" * 32
results = []


def new_tx(dest_value=90_000):
    txin = CMutableTxIn(COutPoint(lx(FAKE_TXID), 0))
    dest = P2PKHBitcoinAddress.from_pubkey(CBitcoinSecret.from_secret_bytes(os.urandom(32)).pub)
    txout = CMutableTxOut(dest_value, dest.to_scriptPubKey())
    return CMutableTransaction([txin], [txout])


def check(name, script_sig, script_pubkey, tx, should_pass):
    try:
        VerifyScript(script_sig, script_pubkey, tx, 0, STANDARD_FLAGS)
        ok = True
        why = ""
    except ValidationError as e:   # gồm cả VerifyScriptError và EvalScriptError
        ok = False
        why = f"({e})"
    passed = (ok == should_pass)
    results.append(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<58} -> script {'hợp lệ' if ok else 'BỊ TỪ CHỐI'} {why[:70]}")


# ---------------- Task 1: P2PKH ----------------
key = CBitcoinSecret.from_secret_bytes(os.urandom(32))
other = CBitcoinSecret.from_secret_bytes(os.urandom(32))
addr = P2PKHBitcoinAddress.from_pubkey(key.pub)
spk = addr.to_scriptPubKey()

tx = new_tx()
check("P2PKH: chữ ký + pubkey đúng", sign_p2pkh(tx, 0, key, spk), spk, tx, True)

tx = new_tx()
sh = SignatureHash(spk, tx, 0, SIGHASH_ALL)
# Kẻ gian biết pubkey của chủ (công khai) nhưng chỉ ký được bằng khóa của mình:
# HASH160(pubkey) khớp -> qua OP_EQUALVERIFY, rồi OP_CHECKSIG trả về False.
forged_sig = CScript([other.sign(sh) + bytes([SIGHASH_ALL]), key.pub])
check("P2PKH: người khác ký, dùng đúng pubkey của chủ (CHECKSIG)", forged_sig, spk, tx, False)

tx = new_tx()
sh = SignatureHash(spk, tx, 0, SIGHASH_ALL)
forged = CScript([key.sign(sh) + bytes([SIGHASH_ALL]), other.pub])   # sig đúng nhưng pubkey sai
check("P2PKH: pubkey không khớp hash trong địa chỉ (EQUALVERIFY)", forged, spk, tx, False)

tx = new_tx()
good_sig = sign_p2pkh(tx, 0, key, spk)
tx.vout[0].nValue -= 1000                                   # sửa output SAU khi ký
check("P2PKH: sửa số tiền sau khi ký (chữ ký mất hiệu lực)", good_sig, spk, tx, False)

# ---------------- Task 2: Multisig 2-of-2 ----------------
k1 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
k2 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
pubs = [bytes(k1.pub), bytes(k2.pub)]
redeem = make_multisig_redeem_script(k1.pub, k2.pub)
maddr = P2SHBitcoinAddress.from_redeemScript(redeem)
mspk = maddr.to_scriptPubKey()

tx = new_tx()
check("Multisig 2-of-2: đủ 2 chữ ký, đúng thứ tự",
      sign_multisig(tx, 0, [k1, k2], redeem, pubs), mspk, tx, True)

tx = new_tx()
check("Multisig 2-of-2: chỉ có 1 chữ ký",
      sign_multisig(tx, 0, [k1], redeem, pubs), mspk, tx, False)

tx = new_tx()
sh = SignatureHash(redeem, tx, 0, SIGHASH_ALL)
s1, s2 = (k.sign(sh) + bytes([SIGHASH_ALL]) for k in (k1, k2))
check("Multisig 2-of-2: sai thứ tự chữ ký (sig2, sig1)",
      CScript([OP_0, s2, s1, redeem]), mspk, tx, False)
check("Multisig 2-of-2: thiếu OP_0 (lỗi off-by-one)",
      CScript([s1, s2, redeem]), mspk, tx, False)

k3 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
tx = new_tx()
check("Multisig 2-of-2: một chữ ký từ khóa lạ",
      sign_multisig(tx, 0, [k1, k3], redeem, pubs + [bytes(k3.pub)]), mspk, tx, False)

tx = new_tx()
check("Multisig 2-of-2: sai redeem script (hash không khớp)",
      CScript([OP_0, s1, s2, make_multisig_redeem_script(k1.pub, k3.pub)]), mspk, tx, False)

# ---------------- Bộ dựng giao dịch (build_signed_tx) với nhiều UTXO ----------------
def check_builder(name, fn):
    try:
        detail = fn()
        ok = True
    except (ValueError, ValidationError) as e:
        ok, detail = False, f"({e})"
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<58} -> {detail[:70]}")


def fake_utxos(*values):
    return [{"txid": f"{i + 1:02x}" * 32, "vout": i, "value": v} for i, v in enumerate(values)]


DEST = str(P2PKHBitcoinAddress.from_pubkey(other.pub))


def build_and_check(utxos, amount, script_pubkey, sign_fn, want_inputs):
    tx, fee, chosen = build_signed_tx(utxos, DEST, amount, 2, script_pubkey, script_pubkey, sign_fn)
    size = len(tx.serialize())
    in_sum, out_sum = sum(u["value"] for u in chosen), sum(o.nValue for o in tx.vout)
    if len(tx.vin) != want_inputs:
        raise ValueError(f"dùng {len(tx.vin)} input, mong đợi {want_inputs}")
    if in_sum - out_sum != fee or fee < size * 2:
        raise ValueError(f"phí sai: in-out={in_sum - out_sum}, báo {fee}, size={size}")
    return f"{len(tx.vin)} input, phí {fee} sat, {size} byte, mọi input VerifyScript=True"


u3 = fake_utxos(30_000, 150_000, 50_000)
p2pkh_sign = lambda tx, i: sign_p2pkh(tx, i, key, spk)  # noqa: E731
ms_sign = lambda tx, i: sign_multisig(tx, i, [k1, k2], redeem, pubs)  # noqa: E731
check_builder("Builder P2PKH: 1 UTXO lớn nhất là đủ (largest-first)",
              lambda: build_and_check(u3, 100_000, spk, p2pkh_sign, 1))
check_builder("Builder P2PKH: cần gộp 2 UTXO",
              lambda: build_and_check(u3, 170_000, spk, p2pkh_sign, 2))
check_builder("Builder Multisig: cần gộp 2 UTXO",
              lambda: build_and_check(u3, 170_000, mspk, ms_sign, 2))


def expect_insufficient():
    try:
        build_signed_tx(u3, DEST, 300_000, 2, spk, spk, p2pkh_sign)
    except ValueError as e:
        return f"bị từ chối đúng ({e})"
    raise ValueError("không báo thiếu tiền")


check_builder("Builder: tổng UTXO không đủ -> báo lỗi, không dựng tx", expect_insufficient)

print(f"\nKết quả: {sum(results)}/{len(results)} test đúng như mong đợi.")
raise SystemExit(0 if all(results) else 1)
