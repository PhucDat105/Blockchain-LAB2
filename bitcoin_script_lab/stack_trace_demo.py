"""
stack_trace_demo.py - In ra từng bước thực thi stack của P2PKH và P2SH-multisig.
Đây là mô phỏng GIÁO DỤC (dùng hàm băm / xác thực chữ ký thật), giúp bạn
giải thích quá trình chạy script trong buổi vấn đáp.

Chạy:  python stack_trace_demo.py
"""
import os

import common
from common import (
    CBitcoinSecret, P2PKHBitcoinAddress, CScript, CMutableTxIn, CMutableTxOut,
    CMutableTransaction, COutPoint, lx, SignatureHash, SIGHASH_ALL,
    sign_p2pkh, sign_multisig, make_multisig_redeem_script,
)
from bitcoin.core import Hash160
from bitcoin.core.key import CPubKey


def short(b):
    if isinstance(b, bool):
        return str(b)
    return b.hex()[:8] + "…" if len(b) > 4 else b.hex() or "OP_0(rỗng)"


def show(step, stack):
    print(f"  {step:<34} stack = [{', '.join(short(x) for x in stack)}]")


def trace_p2pkh():
    print("=== P2PKH ===")
    key = CBitcoinSecret.from_secret_bytes(os.urandom(32))
    spk = P2PKHBitcoinAddress.from_pubkey(key.pub).to_scriptPubKey()
    tx = CMutableTransaction(
        [CMutableTxIn(COutPoint(lx("bb" * 32), 0))],
        [CMutableTxOut(50_000, spk)])
    sig_script = sign_p2pkh(tx, 0, key, spk)
    sig, pub = list(sig_script)
    pubkey_hash = list(spk)[2]

    stack = []
    stack.append(sig);                 show("push <sig>", stack)
    stack.append(pub);                 show("push <pubKey>", stack)
    stack.append(stack[-1]);           show("OP_DUP", stack)
    stack.append(Hash160(stack.pop()));show("OP_HASH160", stack)
    stack.append(pubkey_hash);         show("push <pubKeyHash>", stack)
    a, b = stack.pop(), stack.pop()
    assert a == b, "OP_EQUALVERIFY thất bại"
    show("OP_EQUALVERIFY (bằng nhau -> bỏ 2)", stack)
    pub_, sig_ = stack.pop(), stack.pop()
    ok = CPubKey(pub_).verify(SignatureHash(spk, tx, 0, SIGHASH_ALL), sig_[:-1])
    stack.append(bool(ok));            show("OP_CHECKSIG", stack)
    print(f"  => kết quả: {stack[-1]}\n")


def trace_multisig():
    print("=== P2SH 2-of-2 multisig ===")
    k1 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
    k2 = CBitcoinSecret.from_secret_bytes(os.urandom(32))
    pubs = [bytes(k1.pub), bytes(k2.pub)]
    redeem = make_multisig_redeem_script(k1.pub, k2.pub)
    from common import P2SHBitcoinAddress
    spk = P2SHBitcoinAddress.from_redeemScript(redeem).to_scriptPubKey()
    tx = CMutableTransaction(
        [CMutableTxIn(COutPoint(lx("cc" * 32), 0))],
        [CMutableTxOut(50_000, spk)])
    items = list(sign_multisig(tx, 0, [k1, k2], redeem, pubs))
    zero, s1, s2, redeem_bytes = items

    print(" -- Giai đoạn 1: chạy scriptSig rồi scriptPubKey (HASH160 <h> EQUAL)")
    stack = []
    for name, item in (("push OP_0", b""), ("push <sig1>", s1), ("push <sig2>", s2),
                       ("push <redeemScript>", redeem_bytes)):
        stack.append(item); show(name, stack)
    top = stack[-1]
    h = Hash160(stack.pop());          stack.append(h); show("OP_HASH160", stack)
    stack.append(list(spk)[1]);        show("push <scriptHash>", stack)
    ok = stack.pop() == stack.pop()
    stack.append(ok);                  show("OP_EQUAL", stack)
    print(f"  => hash(redeemScript) khớp scriptHash: {ok}")

    print(" -- Giai đoạn 2 (P2SH): chạy redeemScript với stack đã lưu: OP_0 sig1 sig2")
    sh = SignatureHash(redeem, tx, 0, SIGHASH_ALL)
    r1 = CPubKey(pubs[0]).verify(sh, s1[:-1])
    r2 = CPubKey(pubs[1]).verify(sh, s2[:-1])
    print(f"  OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG: sig1~pub1={bool(r1)}, sig2~pub2={bool(r2)}"
          f"  => {bool(r1 and r2)}")
    print(f"  (OP_0 bị OP_CHECKMULTISIG 'ăn' do lỗi off-by-one, nên bắt buộc phải có)\n")


if __name__ == "__main__":
    trace_p2pkh()
    trace_multisig()
