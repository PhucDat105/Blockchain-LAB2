"""
[T10 - Multisignature Unit Testing | Phụ trách: Huy]
Kiểm thử toàn diện `MultisigService` (2-of-2 P2SH Multisig):
- Sinh cặp khóa, redeem script 2-of-2 và địa chỉ P2SH Testnet
- Cấu trúc locking script (`OP_HASH160 <hash> OP_EQUAL`) & unlocking script (`OP_0 <sig1> <sig2> <redeem>`)
- Ký giao dịch và xác minh hai chữ ký bằng engine `VerifyScript` thật
- Luồng `spend_locked_funds`: change, ngưỡng dust, sweep 1 output, gom nhiều UTXO & xử lý lỗi.
"""

import pytest
from bitcoin.core import CMutableTransaction, CMutableTxIn, CMutableTxOut, COutPoint, Hash160, lx
from bitcoin.core.script import (
    CScript,
    OP_0,
    OP_CHECKMULTISIG,
    OP_EQUAL,
    OP_HASH160,
    SIGHASH_ALL,
    SignatureHash,
)
from bitcoin.wallet import CBitcoinSecret, P2PKHBitcoinAddress

from src.exceptions import (
    InsufficientFundsError,
    InvalidAddressError,
    InvalidKeyError,
    ScriptSigningError,
    ScriptVerificationError,
    TransactionBuildError,
)
from src.mocks import DETERMINISTIC_SEEDS, MockCoreBitcoinService, MockMultisigService
from src.models import ScriptType, UTXO
from src.multisig.service import MultisigService


@pytest.fixture
def multisig_service(mock_core: MockCoreBitcoinService) -> MultisigService:
    return MultisigService(core_service=mock_core)


def _seeded_wallet(multisig_service: MultisigService):
    return multisig_service.generate_2of2_wallet(
        secret_bytes_1=DETERMINISTIC_SEEDS["multisig_signer_1"],
        secret_bytes_2=DETERMINISTIC_SEEDS["multisig_signer_2"],
    )


# ---------------------------------------------------------------------------
# 1. Wallet Generation & Key Validation
# ---------------------------------------------------------------------------


def test_generate_2of2_wallet_deterministic_matches_mock_and_testnet(
    multisig_service: MultisigService,
    mock_multisig: MockMultisigService,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    mock_wallet = mock_multisig.generate_2of2_wallet(
        secret_bytes_1=DETERMINISTIC_SEEDS["multisig_signer_1"],
        secret_bytes_2=DETERMINISTIC_SEEDS["multisig_signer_2"],
    )

    assert wallet.p2sh_address.startswith("2")
    assert wallet.p2sh_address == mock_wallet.p2sh_address
    assert wallet.redeem_script_hex == mock_wallet.redeem_script_hex
    assert wallet.locking_script_hex == mock_wallet.locking_script_hex
    assert wallet.m_required == 2
    assert wallet.n_total == 2
    assert wallet.network == "testnet"
    assert wallet.key1.private_key_wif.startswith("c")
    assert wallet.key2.private_key_wif.startswith("c")
    assert len(bytes.fromhex(wallet.key1.public_key_hex)) == 33
    assert len(bytes.fromhex(wallet.key2.public_key_hex)) == 33


def test_generate_2of2_wallet_random_uniqueness(multisig_service: MultisigService) -> None:
    w1 = multisig_service.generate_2of2_wallet()
    w2 = multisig_service.generate_2of2_wallet()

    assert w1.p2sh_address.startswith("2")
    assert w2.p2sh_address.startswith("2")
    assert w1.p2sh_address != w2.p2sh_address
    assert w1.key1.private_key_wif != w1.key2.private_key_wif


@pytest.mark.parametrize(
    "bad_seed",
    [
        b"short",
        b"\x00" * 32,
        bytes.fromhex("FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141"),
    ],
)
def test_generate_2of2_wallet_rejects_invalid_secret_bytes(
    multisig_service: MultisigService,
    bad_seed: bytes,
) -> None:
    with pytest.raises(InvalidKeyError):
        multisig_service.generate_2of2_wallet(
            secret_bytes_1=bad_seed,
            secret_bytes_2=DETERMINISTIC_SEEDS["multisig_signer_2"],
        )


def test_generate_2of2_wallet_rejects_identical_seeds(multisig_service: MultisigService) -> None:
    seed = DETERMINISTIC_SEEDS["multisig_signer_1"]
    with pytest.raises(InvalidKeyError):
        multisig_service.generate_2of2_wallet(secret_bytes_1=seed, secret_bytes_2=seed)


# ---------------------------------------------------------------------------
# 2. Redeem Script, Locking Script & Unlocking Script Structure
# ---------------------------------------------------------------------------


def test_create_2of2_redeem_script_structure_and_validation(multisig_service: MultisigService) -> None:
    priv1 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_1"])
    priv2 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_2"])
    pub1, pub2 = bytes(priv1.pub), bytes(priv2.pub)

    redeem = multisig_service.create_2of2_redeem_script(pub1, pub2)
    ops = list(redeem)
    assert len(bytes(redeem)) == 71
    assert ops == [2, pub1, pub2, 2, OP_CHECKMULTISIG]

    with pytest.raises(InvalidKeyError):
        multisig_service.create_2of2_redeem_script(pub1, pub1)

    with pytest.raises(InvalidKeyError):
        multisig_service.create_2of2_redeem_script(b"\x02" + b"\x00" * 32, pub2)

    # Điểm x=5 không nằm trên secp256k1 (5^3 + 7 = 132 không là thặng dư bậc 2 mod p)
    off_curve = b"\x02" + (5).to_bytes(32, "big")
    with pytest.raises(InvalidKeyError):
        multisig_service.create_2of2_redeem_script(off_curve, pub2)


def test_build_locking_script_structure_and_validation(
    multisig_service: MultisigService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    locking = multisig_service.build_locking_script(wallet.p2sh_address)
    expected_hash = Hash160(bytes.fromhex(wallet.redeem_script_hex))

    assert list(locking) == [OP_HASH160, expected_hash, OP_EQUAL]
    assert len(bytes(locking)) == 23

    # Từ chối địa chỉ P2PKH, chuỗi rỗng hoặc địa chỉ sai
    for bad_addr in (recipient_testnet_address, "", "not-a-p2sh-address"):
        with pytest.raises(InvalidAddressError):
            multisig_service.build_locking_script(bad_addr)


def test_build_unlocking_script_structure_and_validation(multisig_service: MultisigService) -> None:
    wallet = _seeded_wallet(multisig_service)
    redeem = CScript(bytes.fromhex(wallet.redeem_script_hex))
    sig1 = b"\x30\x01" + b"\xaa" * 68 + bytes([SIGHASH_ALL])
    sig2 = b"\x30\x01" + b"\xbb" * 68 + bytes([SIGHASH_ALL])

    unlocking = multisig_service.build_unlocking_script(sig1, sig2, redeem)
    ops = list(unlocking)
    assert bytes(unlocking).startswith(b"\x00")
    assert ops[0] in (0, b"")  # OP_0 dummy ở đầu scriptSig
    assert ops[1] == sig1
    assert ops[2] == sig2
    assert ops[3] == bytes(redeem)

    with pytest.raises(ScriptSigningError):
        multisig_service.build_unlocking_script(b"", sig2, redeem)
    with pytest.raises(ScriptSigningError):
        multisig_service.build_unlocking_script(sig1, b"", redeem)
    with pytest.raises(ScriptSigningError):
        multisig_service.build_unlocking_script(sig1, sig2, CScript(b""))
    with pytest.raises(ScriptSigningError):
        multisig_service.build_unlocking_script(sig1, sig2, CScript(b"\x51" * 521))


# ---------------------------------------------------------------------------
# 3. Signing & VerifyScript Two-Signature Verification
# ---------------------------------------------------------------------------


def test_create_signed_transaction_single_and_multi_input_passes_verify_script(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    priv1 = CBitcoinSecret(wallet.key1.private_key_wif)
    priv2 = CBitcoinSecret(wallet.key2.private_key_wif)
    redeem = CScript(bytes.fromhex(wallet.redeem_script_hex))
    locking = CScript(bytes.fromhex(wallet.locking_script_hex))

    in1 = mock_core.create_txin("aa" * 32, 0)
    in2 = mock_core.create_txin("bb" * 32, 1)
    out1 = mock_core.create_txout(15_000, recipient_testnet_address)

    # Kiểm tra đơn đầu vào & không làm thay đổi đối tượng txin gốc của caller
    tx_single = multisig_service.create_signed_transaction([in1], [out1], [priv1, priv2], redeem)
    assert len(bytes(in1.scriptSig)) == 0
    assert mock_core.verify_input_script(tx_single.vin[0].scriptSig, locking, tx_single, 0).is_valid is True

    # Kiểm tra đa đầu vào + truyền ngược thứ tự [priv2, priv1] vẫn tự căn chỉnh đúng
    tx_multi = multisig_service.create_signed_transaction([in1, in2], [out1], [priv2, priv1], redeem)
    assert mock_core.verify_input_script(tx_multi.vin[0].scriptSig, locking, tx_multi, 0).is_valid is True
    assert mock_core.verify_input_script(tx_multi.vin[1].scriptSig, locking, tx_multi, 1).is_valid is True


def test_create_signed_transaction_rejects_invalid_keys_and_inputs(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    priv1 = CBitcoinSecret(wallet.key1.private_key_wif)
    priv2 = CBitcoinSecret(wallet.key2.private_key_wif)
    mallory = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
    redeem = CScript(bytes.fromhex(wallet.redeem_script_hex))

    txin = mock_core.create_txin("aa" * 32, 0)
    txout = mock_core.create_txout(10_000, recipient_testnet_address)

    with pytest.raises(TransactionBuildError):
        multisig_service.create_signed_transaction([], [txout], [priv1, priv2], redeem)
    with pytest.raises(TransactionBuildError):
        multisig_service.create_signed_transaction([txin], [], [priv1, priv2], redeem)

    with pytest.raises(ScriptVerificationError):
        multisig_service.create_signed_transaction([txin], [txout], [priv1], redeem)
    with pytest.raises(ScriptVerificationError):
        multisig_service.create_signed_transaction([txin], [txout], [priv1, priv2, mallory], redeem)
    with pytest.raises(ScriptVerificationError):
        multisig_service.create_signed_transaction([txin], [txout], [priv1, priv1], redeem)
    with pytest.raises(ScriptVerificationError):
        multisig_service.create_signed_transaction([txin], [txout], [priv1, mallory], redeem)

    with pytest.raises(InvalidKeyError):
        multisig_service.create_signed_transaction([txin], [txout], ["not-secret", priv2], redeem)  # type: ignore[list-item]


def test_verify_script_rejects_broken_multisig_conditions(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    priv1 = CBitcoinSecret(wallet.key1.private_key_wif)
    priv2 = CBitcoinSecret(wallet.key2.private_key_wif)
    mallory = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["mallory_attacker"])
    redeem = CScript(bytes.fromhex(wallet.redeem_script_hex))
    locking = CScript(bytes.fromhex(wallet.locking_script_hex))

    tx = CMutableTransaction(
        [CMutableTxIn(COutPoint(lx("cc" * 32), 0))],
        [mock_core.create_txout(10_000, recipient_testnet_address)],
    )
    sighash = SignatureHash(redeem, tx, 0, SIGHASH_ALL)
    sig1 = priv1.sign(sighash) + bytes([SIGHASH_ALL])
    sig2 = priv2.sign(sighash) + bytes([SIGHASH_ALL])

    # 1. Đảo thứ tự chữ ký (sig2 trước sig1) -> thất bại
    swapped_sig = CScript([OP_0, sig2, sig1, redeem])
    assert mock_core.verify_input_script(swapped_sig, locking, tx, 0).is_valid is False

    # 2. Thiếu OP_0 dummy -> thất bại
    no_dummy = CScript([sig1, sig2, redeem])
    assert mock_core.verify_input_script(no_dummy, locking, tx, 0).is_valid is False

    # 3. Chỉ có 1 chữ ký -> thất bại
    one_sig = CScript([OP_0, sig1, redeem])
    assert mock_core.verify_input_script(one_sig, locking, tx, 0).is_valid is False

    # 4. Sửa đổi số tiền đầu ra sau khi đã ký -> thất bại
    signed_tx = multisig_service.create_signed_transaction(tx.vin, tx.vout, [priv1, priv2], redeem)
    signed_tx.vout[0] = mock_core.create_txout(9_999, recipient_testnet_address)
    assert mock_core.verify_input_script(signed_tx.vin[0].scriptSig, locking, signed_tx, 0).is_valid is False

    # 5. Redeem script giả có hash không khớp với locking script -> thất bại
    fake_redeem = multisig_service.create_2of2_redeem_script(bytes(priv1.pub), bytes(mallory.pub))
    fake_sighash = SignatureHash(fake_redeem, tx, 0, SIGHASH_ALL)
    fake_sig1 = priv1.sign(fake_sighash) + bytes([SIGHASH_ALL])
    fake_sig_m = mallory.sign(fake_sighash) + bytes([SIGHASH_ALL])
    mismatched_script = CScript([OP_0, fake_sig1, fake_sig_m, fake_redeem])
    assert mock_core.verify_input_script(mismatched_script, locking, tx, 0).is_valid is False


# ---------------------------------------------------------------------------
# 4. spend_locked_funds End-to-End & Edge Cases
# ---------------------------------------------------------------------------


def test_spend_locked_funds_with_change_and_broadcast(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    mock_core.seed_utxo(
        wallet.p2sh_address,
        UTXO(
            txid="dd" * 32,
            vout=0,
            value_satoshis=50_000,
            script_pubkey_hex=wallet.locking_script_hex,
        ),
    )

    signed_res, broadcast_res = multisig_service.spend_locked_funds(
        private_key1_wif=wallet.key1.private_key_wif,
        private_key2_wif=wallet.key2.private_key_wif,
        redeem_script_hex=wallet.redeem_script_hex,
        destination_address=recipient_testnet_address,
        amount_satoshis=25_000,
        auto_broadcast=True,
    )

    assert signed_res.script_type == ScriptType.P2SH_MULTISIG_2OF2
    assert len(signed_res.outputs) == 2
    assert signed_res.outputs[0].destination_address == recipient_testnet_address
    assert signed_res.outputs[0].amount_satoshis == 25_000
    assert signed_res.outputs[0].is_change is False
    assert signed_res.outputs[1].destination_address == wallet.p2sh_address
    assert signed_res.outputs[1].is_change is True
    assert sum(o.amount_satoshis for o in signed_res.outputs) + signed_res.fee_satoshis == 50_000
    assert broadcast_res is not None and broadcast_res.success is True
    assert len(mock_core.broadcasted_txs) == 1

    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    locking = CScript(bytes.fromhex(wallet.locking_script_hex))
    assert mock_core.verify_input_script(tx_obj.vin[0].scriptSig, locking, tx_obj, 0).is_valid is True


def test_spend_locked_funds_without_broadcast_and_dust_folded_into_fee(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    # 20_000 - 18_700 - 1_000 = 300 sats (< 546 dust) -> gộp vào phí (tổng phí = 1_300 sats)
    utxo = UTXO(
        txid="ee" * 32,
        vout=1,
        value_satoshis=20_000,
        script_pubkey_hex=wallet.locking_script_hex,
    )

    signed_res, broadcast_res = multisig_service.spend_locked_funds(
        private_key1_wif=wallet.key1.private_key_wif,
        private_key2_wif=wallet.key2.private_key_wif,
        redeem_script_hex=wallet.redeem_script_hex,
        destination_address=recipient_testnet_address,
        amount_satoshis=18_700,
        utxo=utxo,
        fee_satoshis=1_000,
        auto_broadcast=False,
    )

    assert broadcast_res is None
    assert len(mock_core.broadcasted_txs) == 0
    assert len(signed_res.outputs) == 1
    assert signed_res.fee_satoshis == 1_300


def test_spend_locked_funds_exact_sweep_1_output(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    utxo_value = 30_000
    fee_1out = mock_core.estimate_fee(1, 1, ScriptType.P2SH_MULTISIG_2OF2)
    utxo = UTXO(
        txid="ff" * 32,
        vout=0,
        value_satoshis=utxo_value,
        script_pubkey_hex=wallet.locking_script_hex,
    )

    signed_res, _ = multisig_service.spend_locked_funds(
        private_key1_wif=wallet.key1.private_key_wif,
        private_key2_wif=wallet.key2.private_key_wif,
        redeem_script_hex=wallet.redeem_script_hex,
        destination_address=recipient_testnet_address,
        amount_satoshis=utxo_value - fee_1out,
        utxo=utxo,
        auto_broadcast=False,
    )

    assert len(signed_res.outputs) == 1
    assert signed_res.fee_satoshis == fee_1out
    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    locking = CScript(bytes.fromhex(wallet.locking_script_hex))
    assert mock_core.verify_input_script(tx_obj.vin[0].scriptSig, locking, tx_obj, 0).is_valid is True


def test_spend_locked_funds_multi_utxo_aggregation(
    multisig_service: MultisigService,
    mock_core: MockCoreBitcoinService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    mock_core.seed_utxo(
        wallet.p2sh_address,
        UTXO(txid="12" * 32, vout=0, value_satoshis=15_000, script_pubkey_hex=wallet.locking_script_hex),
    )
    mock_core.seed_utxo(
        wallet.p2sh_address,
        UTXO(txid="34" * 32, vout=1, value_satoshis=15_000, script_pubkey_hex=wallet.locking_script_hex),
    )

    signed_res, _ = multisig_service.spend_locked_funds(
        private_key1_wif=wallet.key1.private_key_wif,
        private_key2_wif=wallet.key2.private_key_wif,
        redeem_script_hex=wallet.redeem_script_hex,
        destination_address=recipient_testnet_address,
        amount_satoshis=22_000,
        auto_broadcast=False,
    )

    assert len(signed_res.inputs) == 2
    assert signed_res.fee_satoshis == mock_core.estimate_fee(2, 2, ScriptType.P2SH_MULTISIG_2OF2)
    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    locking = CScript(bytes.fromhex(wallet.locking_script_hex))
    for idx in range(2):
        assert mock_core.verify_input_script(tx_obj.vin[idx].scriptSig, locking, tx_obj, idx).is_valid is True


def test_spend_locked_funds_error_cases(
    multisig_service: MultisigService,
    recipient_testnet_address: str,
) -> None:
    wallet = _seeded_wallet(multisig_service)
    utxo = UTXO(txid="ab" * 32, vout=0, value_satoshis=10_000, script_pubkey_hex=wallet.locking_script_hex)

    with pytest.raises(InsufficientFundsError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=50_000,
            utxo=utxo,
        )

    with pytest.raises(InsufficientFundsError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=500,  # nhỏ hơn dust 546
            utxo=utxo,
        )

    with pytest.raises(TransactionBuildError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=0,
            utxo=utxo,
        )

    with pytest.raises(TransactionBuildError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=5_000,
            utxo=utxo,
            fee_satoshis=0,
        )

    with pytest.raises(InvalidKeyError):
        multisig_service.spend_locked_funds(
            "invalid-wif",
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=5_000,
            utxo=utxo,
        )

    with pytest.raises(ScriptSigningError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            "not-hex!",
            recipient_testnet_address,
            amount_satoshis=5_000,
            utxo=utxo,
        )

    with pytest.raises(InvalidAddressError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            "invalid-dest-address",
            amount_satoshis=5_000,
            utxo=utxo,
        )

    wrong_utxo = UTXO(
        txid="cd" * 32,
        vout=0,
        value_satoshis=10_000,
        script_pubkey_hex="76a914" + "00" * 20 + "88ac",
    )
    with pytest.raises(ScriptVerificationError):
        multisig_service.spend_locked_funds(
            wallet.key1.private_key_wif,
            wallet.key2.private_key_wif,
            wallet.redeem_script_hex,
            recipient_testnet_address,
            amount_satoshis=5_000,
            utxo=wrong_utxo,
        )
