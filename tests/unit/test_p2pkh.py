"""
[T09 - P2PKH Unit Testing | Phụ trách: Nguyên]
Kiểm thử toàn diện `P2PKHService` (T04): keypair, P2PKH locking/unlocking script,
ký giao dịch đơn/đa input, ngưỡng dust, xử lý lỗi và xác minh qua `VerifyScript` thật.
"""

import pytest
from bitcoin.core import lx
from bitcoin.core.script import (
    OP_CHECKSIG,
    OP_DUP,
    OP_EQUALVERIFY,
    OP_HASH160,
)
from bitcoin.wallet import CBitcoinSecret

from src.exceptions import (
    InsufficientFundsError,
    InvalidAddressError,
    InvalidKeyError,
    ScriptSigningError,
    ScriptVerificationError,
    TransactionBuildError,
    UTXONotFoundError,
)
from src.mocks import (
    DETERMINISTIC_SEEDS,
    MockCoreBitcoinService,
    MockMultisigService,
)
from src.models import ScriptType, UTXO
from src.p2pkh.service import P2PKHService


@pytest.fixture
def p2pkh_service(mock_core: MockCoreBitcoinService) -> P2PKHService:
    return P2PKHService(core_service=mock_core)


def test_generate_keypair_random_and_deterministic(p2pkh_service: P2PKHService) -> None:
    kp_rand_1 = p2pkh_service.generate_keypair()
    kp_rand_2 = p2pkh_service.generate_keypair()
    assert kp_rand_1.address != kp_rand_2.address
    assert kp_rand_1.address[0] in ("m", "n")
    assert kp_rand_1.network == "testnet"

    kp_det = p2pkh_service.generate_keypair(secret_bytes=DETERMINISTIC_SEEDS["alice_p2pkh"])
    kp_loaded = p2pkh_service.load_keypair_from_wif(kp_det.private_key_wif)
    assert kp_loaded == kp_det


@pytest.mark.parametrize("bad_secret", [b"", b"short", b"\x01" * 31, b"\x01" * 33, b"\x00" * 32, b"\xff" * 32])
def test_generate_keypair_rejects_invalid_secret_bytes(
    p2pkh_service: P2PKHService,
    bad_secret: bytes,
) -> None:
    with pytest.raises(InvalidKeyError):
        p2pkh_service.generate_keypair(secret_bytes=bad_secret)


@pytest.mark.parametrize(
    "bad_wif",
    [
        "",
        "   ",
        "not-a-valid-wif",
        "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn",  # Mainnet WIF
    ],
)
def test_load_keypair_from_wif_rejects_invalid_wif(
    p2pkh_service: P2PKHService,
    bad_wif: str,
) -> None:
    with pytest.raises(InvalidKeyError):
        p2pkh_service.load_keypair_from_wif(bad_wif)


def test_build_locking_script_structure_and_validation(
    p2pkh_service: P2PKHService,
    mock_multisig: MockMultisigService,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    script_pubkey = p2pkh_service.build_locking_script(kp.address)

    ops = list(script_pubkey)
    assert len(ops) == 5
    assert ops[0] == OP_DUP
    assert ops[1] == OP_HASH160
    assert isinstance(ops[2], bytes) and len(ops[2]) == 20
    assert ops[3] == OP_EQUALVERIFY
    assert ops[4] == OP_CHECKSIG

    p2sh_addr = mock_multisig.generate_2of2_wallet().p2sh_address
    with pytest.raises(InvalidAddressError):
        p2pkh_service.build_locking_script(p2sh_addr)

    with pytest.raises(InvalidAddressError):
        p2pkh_service.build_locking_script("invalid-address")


def test_build_unlocking_script_structure_and_validation(p2pkh_service: P2PKHService) -> None:
    fake_sig = b"\x30\x44" + b"\x01" * 68 + b"\x01"
    fake_pub = b"\x02" + b"\xaa" * 32
    script_sig = p2pkh_service.build_unlocking_script(fake_sig, fake_pub)

    elements = list(script_sig)
    assert elements == [fake_sig, fake_pub]

    with pytest.raises(ScriptSigningError):
        p2pkh_service.build_unlocking_script(b"", fake_pub)

    with pytest.raises(ScriptSigningError):
        p2pkh_service.build_unlocking_script(fake_sig, b"\x02" * 10)


def test_create_signed_transaction_verifies_and_rejects_wrong_key(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
) -> None:
    alice_kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    bob_kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["bob_recipient"])
    alice_secret = CBitcoinSecret(alice_kp.private_key_wif)
    bob_secret = CBitcoinSecret(bob_kp.private_key_wif)

    txins = [
        mock_core.create_txin("aa" * 32, 0),
        mock_core.create_txin("bb" * 32, 1),
    ]
    txouts = [mock_core.create_txout(15_000, recipient_testnet_address)]

    signed_tx = p2pkh_service.create_signed_transaction(txins, txouts, [alice_secret, bob_secret])
    alice_lock = p2pkh_service.build_locking_script(alice_kp.address)
    bob_lock = p2pkh_service.build_locking_script(bob_kp.address)

    assert mock_core.verify_input_script(signed_tx.vin[0].scriptSig, alice_lock, signed_tx, 0).is_valid is True
    assert mock_core.verify_input_script(signed_tx.vin[1].scriptSig, bob_lock, signed_tx, 1).is_valid is True

    # Ký bằng khóa của kẻ tấn công nhưng mở UTXO của Alice phải bị VerifyScript từ chối
    mallory_kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["mallory_attacker"])
    mallory_secret = CBitcoinSecret(mallory_kp.private_key_wif)
    wrong_tx = p2pkh_service.create_signed_transaction([txins[0]], txouts, [mallory_secret])
    wrong_eval = mock_core.verify_input_script(wrong_tx.vin[0].scriptSig, alice_lock, wrong_tx, 0)
    assert wrong_eval.is_valid is False


def test_create_signed_transaction_input_validation(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    secret = CBitcoinSecret(kp.private_key_wif)
    txin = mock_core.create_txin("cc" * 32, 0)
    txout = mock_core.create_txout(10_000, recipient_testnet_address)

    with pytest.raises(TransactionBuildError):
        p2pkh_service.create_signed_transaction([], [txout], [])

    with pytest.raises(TransactionBuildError):
        p2pkh_service.create_signed_transaction([txin], [], [secret])

    with pytest.raises(ScriptSigningError):
        p2pkh_service.create_signed_transaction([txin, txin], [txout], [secret])


def test_spend_locked_funds_with_change_and_broadcast(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    utxo = UTXO(txid="11" * 32, vout=0, value_satoshis=50_000)

    signed_res, broadcast_res = p2pkh_service.spend_locked_funds(
        private_key_wif=kp.private_key_wif,
        destination_address=recipient_testnet_address,
        amount_satoshis=20_000,
        utxo=utxo,
        fee_satoshis=1_000,
        auto_broadcast=True,
    )

    assert signed_res.script_type == ScriptType.P2PKH
    assert signed_res.fee_satoshis == 1_000
    assert len(signed_res.outputs) == 2
    assert signed_res.outputs[0].amount_satoshis == 20_000
    assert signed_res.outputs[0].is_change is False
    assert signed_res.outputs[1].amount_satoshis == 29_000
    assert signed_res.outputs[1].is_change is True
    assert broadcast_res is not None
    assert broadcast_res.success is True
    assert broadcast_res.txid == signed_res.txid

    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    assert tx_obj.vin[0].prevout.hash == lx(utxo.txid)
    assert tx_obj.vin[0].prevout.n == utxo.vout
    assert tx_obj.vout[0].nValue == 20_000
    assert tx_obj.vout[1].nValue == 29_000
    locking_script = p2pkh_service.build_locking_script(kp.address)
    eval_res = mock_core.verify_input_script(tx_obj.vin[0].scriptSig, locking_script, tx_obj, 0)
    assert eval_res.is_valid is True


@pytest.mark.parametrize(
    ("change_sats", "expected_outputs", "expected_fee"),
    [
        (545, 1, 1_545),
        (546, 2, 1_000),
    ],
)
def test_spend_locked_funds_dust_threshold_boundary(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
    change_sats: int,
    expected_outputs: int,
    expected_fee: int,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    utxo = UTXO(txid="22" * 32, vout=0, value_satoshis=20_000 + 1_000 + change_sats)

    signed_res, broadcast_res = p2pkh_service.spend_locked_funds(
        private_key_wif=kp.private_key_wif,
        destination_address=recipient_testnet_address,
        amount_satoshis=20_000,
        utxo=utxo,
        fee_satoshis=1_000,
        auto_broadcast=False,
    )

    assert broadcast_res is None
    assert len(signed_res.outputs) == expected_outputs
    assert signed_res.fee_satoshis == expected_fee

    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    assert len(tx_obj.vout) == expected_outputs


def test_spend_locked_funds_multi_utxo_fee_convergence(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    for idx, tx_byte in enumerate(("33", "44", "55")):
        mock_core.seed_utxo(kp.address, UTXO(txid=tx_byte * 32, vout=idx, value_satoshis=10_000))

    signed_res, _ = p2pkh_service.spend_locked_funds(
        private_key_wif=kp.private_key_wif,
        destination_address=recipient_testnet_address,
        amount_satoshis=19_500,
        auto_broadcast=False,
    )

    expected_fee = mock_core.estimate_fee(3, 2, ScriptType.P2PKH)
    assert len(signed_res.inputs) == 3
    assert signed_res.fee_satoshis == expected_fee
    tx_obj = mock_core.deserialize_tx(signed_res.raw_tx_hex)
    locking_script = p2pkh_service.build_locking_script(kp.address)
    for idx in range(3):
        assert mock_core.verify_input_script(tx_obj.vin[idx].scriptSig, locking_script, tx_obj, idx).is_valid


def test_spend_locked_funds_rejects_mismatched_utxo_script_pubkey(
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
) -> None:
    alice_kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    mallory_kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["mallory_attacker"])
    mallory_utxo = UTXO(
        txid="66" * 32,
        vout=0,
        value_satoshis=50_000,
        script_pubkey_hex=p2pkh_service.build_locking_script(mallory_kp.address).hex(),
    )

    with pytest.raises(ScriptVerificationError):
        p2pkh_service.spend_locked_funds(
            private_key_wif=alice_kp.private_key_wif,
            destination_address=recipient_testnet_address,
            amount_satoshis=20_000,
            utxo=mallory_utxo,
            fee_satoshis=1_000,
        )


def test_spend_locked_funds_error_cases(
    mock_core: MockCoreBitcoinService,
    p2pkh_service: P2PKHService,
    recipient_testnet_address: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kp = p2pkh_service.generate_keypair(DETERMINISTIC_SEEDS["alice_p2pkh"])
    small_utxo = UTXO(txid="55" * 32, vout=0, value_satoshis=5_000)

    with pytest.raises(TransactionBuildError):
        p2pkh_service.spend_locked_funds(kp.private_key_wif, recipient_testnet_address, 0, utxo=small_utxo)

    with pytest.raises(TransactionBuildError):
        p2pkh_service.spend_locked_funds(kp.private_key_wif, recipient_testnet_address, 545, utxo=small_utxo)

    with pytest.raises(TransactionBuildError):
        p2pkh_service.spend_locked_funds(
            kp.private_key_wif,
            recipient_testnet_address,
            1_000,
            utxo=small_utxo,
            fee_satoshis=-1,
        )

    with pytest.raises(InsufficientFundsError):
        p2pkh_service.spend_locked_funds(
            kp.private_key_wif,
            recipient_testnet_address,
            4_500,
            utxo=small_utxo,
            fee_satoshis=1_000,
        )

    with pytest.raises(InvalidAddressError):
        p2pkh_service.spend_locked_funds(
            kp.private_key_wif,
            "invalid-dest-address",
            1_000,
            utxo=small_utxo,
            fee_satoshis=500,
        )

    monkeypatch.setattr(mock_core, "fetch_utxos", lambda _addr: [])
    with pytest.raises(UTXONotFoundError):
        p2pkh_service.spend_locked_funds(kp.private_key_wif, recipient_testnet_address, 1_000)
