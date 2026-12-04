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
check("P2PKH: người khác (không có private key) ký", sign_p2pkh(tx, 0, other, spk), spk, tx, False)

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

print(f"\nKết quả: {sum(results)}/{len(results)} test đúng như mong đợi.")
raise SystemExit(0 if all(results) else 1)
