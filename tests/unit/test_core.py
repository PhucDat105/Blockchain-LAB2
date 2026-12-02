"""
[T08 - Core Unit Testing | Phụ trách: Đạt]
Bộ kiểm thử đơn vị toàn diện cho `BitcoinCoreService` (`T03`):
1. Khởi tạo Transaction Input (`create_txin`) & kiểm chứng đảo byte endianness (`lx`/`b2lx`).
2. Khởi tạo Transaction Output (`create_txout`) cho P2PKH & P2SH, chặn địa chỉ sai mạng và ngưỡng dust.
3. Đóng gói & giải mã giao dịch (`serialize_tx`, `deserialize_tx`) cùng các trường hợp dữ liệu hỏng.
4. Tính phí giao dịch (`estimate_fee`) cho P2PKH và 2-of-2 P2SH Multisig, tính đơn điệu theo số input.
5. Thuật toán chọn UTXO (`select_utxos`) tối ưu số lượng input, xử lý thiếu quỹ và UTXO rỗng.
6. Xác minh Bitcoin Script cục bộ (`verify_input_script`) cho cả P2PKH và 2-of-2 P2SH.
7. Truy vấn UTXO (`fetch_utxos`) và phát tán giao dịch (`broadcast_tx`) với cơ chế Failover tự động
   giữa Primary API -> Fallback API và xử lý đầy đủ lỗi mạng / timeout / HTTP 5xx / HTTP 400 reject.
"""

from typing import Any
from unittest.mock import MagicMock

import pytest
import requests

from src.config import AppConfig
from src.core.bitcoin_service import (
    BitcoinCoreService,
    broadcast_tx,
    create_txin,
    create_txout,
)
from src.exceptions import (
    InsufficientFundsError,
    InvalidAddressError,
    NetworkBroadcastError,
    TransactionBuildError,
    UTXONotFoundError,
)
from src.mocks import DETERMINISTIC_SEEDS
from src.models import ScriptType, UTXO

from bitcoin.core import CMutableTransaction, b2lx  # noqa: E402
from bitcoin.core.script import (  # noqa: E402
    CScript,
    OP_0,
    OP_2,
    OP_CHECKMULTISIG,
    SIGHASH_ALL,
    SignatureHash,
)
from bitcoin.wallet import (  # noqa: E402
    CBitcoinSecret,
    P2PKHBitcoinAddress,
    P2SHBitcoinAddress,
)


# =============================================================================
# Fixtures cục bộ cho T08
# =============================================================================


@pytest.fixture
def test_config() -> AppConfig:
    return AppConfig(
        network="testnet",
        testnet_api_base_url="https://primary.testnet.example/api",
        testnet_api_fallback_url="https://fallback.testnet.example/api",
        testnet_explorer_tx_prefix="https://mempool.space/testnet/tx",
        http_timeout_seconds=5,
        default_fee_rate_sat_vb=2,
        dust_threshold_satoshis=546,
    )


@pytest.fixture
def mock_http_session() -> MagicMock:
    session = MagicMock(spec=requests.Session)
    session.headers = {}
    return session


@pytest.fixture
def core_service(test_config: AppConfig, mock_http_session: MagicMock) -> BitcoinCoreService:
    return BitcoinCoreService(config=test_config, session=mock_http_session)


@pytest.fixture
def sample_addresses() -> dict[str, Any]:
    k1 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["alice_p2pkh"])
    k2 = CBitcoinSecret.from_secret_bytes(DETERMINISTIC_SEEDS["multisig_signer_2"])
    p2pkh_addr = P2PKHBitcoinAddress.from_pubkey(k1.pub)
    redeem_script = CScript([OP_2, k1.pub, k2.pub, OP_2, OP_CHECKMULTISIG])
    p2sh_addr = P2SHBitcoinAddress.from_redeemScript(redeem_script)
    return {
        "k1": k1,
        "k2": k2,
        "p2pkh": str(p2pkh_addr),
        "p2pkh_script_hex": p2pkh_addr.to_scriptPubKey().hex(),
        "redeem_script": redeem_script,
        "p2sh": str(p2sh_addr),
        "p2sh_script_hex": p2sh_addr.to_scriptPubKey().hex(),
    }


def _make_response(status_code: int = 200, json_data: Any = None, text: str = "") -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    if json_data is not None:
        resp.json.return_value = json_data
    else:
        resp.json.side_effect = ValueError("No JSON payload")
    return resp


# =============================================================================
# 1. Kiểm thử create_txin & create_txout
# =============================================================================


def test_create_txin_endianness_and_standalone_helper(core_service: BitcoinCoreService) -> None:
    sample_txid = "0123456789abcdef" * 4
    txin = core_service.create_txin(sample_txid, 2)
    # b2lx chuyển ngược từ little-endian nội bộ ra chuỗi hiển thị big-endian phải khớp tuyệt đối
    assert b2lx(txin.prevout.hash) == sample_txid
    assert txin.prevout.n == 2

    # Kiểm tra hàm helper mức module khớp Lab 02.pdf
    txin_helper = create_txin(sample_txid.upper(), 0)
    assert b2lx(txin_helper.prevout.hash) == sample_txid
    assert txin_helper.prevout.n == 0


@pytest.mark.parametrize(
    ("bad_txid", "bad_vout"),
    [
        ("", 0),
        ("abcd", 0),
        ("zz" * 32, 0),
        ("aa" * 32, -1),
        ("aa" * 32, 0xFFFFFFFF + 1),
        ("aa" * 32, True),
    ],
)
def test_create_txin_rejects_invalid_inputs(
    core_service: BitcoinCoreService,
    bad_txid: str,
    bad_vout: Any,
) -> None:
    with pytest.raises(TransactionBuildError):
        core_service.create_txin(bad_txid, bad_vout)


def test_create_txout_p2pkh_and_p2sh(
    core_service: BitcoinCoreService,
    sample_addresses: dict[str, Any],
) -> None:
    out_p2pkh = core_service.create_txout(15_000, sample_addresses["p2pkh"])
    assert out_p2pkh.nValue == 15_000
    assert out_p2pkh.scriptPubKey.hex() == sample_addresses["p2pkh_script_hex"]

    out_p2sh = create_txout(25_000, sample_addresses["p2sh"])
    assert out_p2sh.nValue == 25_000
    assert out_p2sh.scriptPubKey.hex() == sample_addresses["p2sh_script_hex"]


@pytest.mark.parametrize(
    "invalid_addr",
    [
        "",
        "   ",
        "not-a-bitcoin-address",
        "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",  # Mainnet P2PKH
        "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy",  # Mainnet P2SH
        "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4",  # Mainnet Bech32
    ],
)
def test_create_txout_rejects_invalid_or_mainnet_addresses(
    core_service: BitcoinCoreService,
    invalid_addr: str,
) -> None:
    with pytest.raises(InvalidAddressError):
        core_service.create_txout(10_000, invalid_addr)


@pytest.mark.parametrize("bad_amount", [0, -500, 545, False])
def test_create_txout_rejects_dust_or_non_positive_amount(
    core_service: BitcoinCoreService,
    sample_addresses: dict[str, Any],
    bad_amount: Any,
) -> None:
    with pytest.raises(TransactionBuildError):
        core_service.create_txout(bad_amount, sample_addresses["p2pkh"])


# =============================================================================
# 2. Kiểm thử Serialization & Deserialization
# =============================================================================


def test_serialize_and_deserialize_roundtrip(
    core_service: BitcoinCoreService,
    sample_addresses: dict[str, Any],
) -> None:
    txin = core_service.create_txin("ab" * 32, 1)
    txout = core_service.create_txout(12_345, sample_addresses["p2pkh"])
    tx = CMutableTransaction([txin], [txout])

    raw_hex = core_service.serialize_tx(tx)
    restored = core_service.deserialize_tx(raw_hex)

    assert b2lx(restored.GetTxid()) == b2lx(tx.GetTxid())
    assert len(restored.vin) == 1
    assert b2lx(restored.vin[0].prevout.hash) == "ab" * 32
    assert restored.vin[0].prevout.n == 1
    assert len(restored.vout) == 1
    assert restored.vout[0].nValue == 12_345


@pytest.mark.parametrize(
    "corrupted_hex",
    [
        "",
        "   ",
        "not_hex_data",
        "01000000",  # Truncated transaction
        "01000000000000000000ffff",  # Malformed / extra trailing bytes
    ],
)
def test_deserialize_rejects_corrupted_hex(
    core_service: BitcoinCoreService,
    corrupted_hex: str,
) -> None:
    with pytest.raises(TransactionBuildError):
        core_service.deserialize_tx(corrupted_hex)


def test_serialize_rejects_non_transaction_object(core_service: BitcoinCoreService) -> None:
    with pytest.raises(TransactionBuildError):
        core_service.serialize_tx({"not": "a_tx"})  # type: ignore[arg-type]


# =============================================================================
# 3. Kiểm thử Tính phí giao dịch (estimate_fee) & Chọn UTXO (select_utxos)
# =============================================================================


def test_estimate_fee_monotonicity_and_script_types(core_service: BitcoinCoreService) -> None:
    fee_1in_p2pkh = core_service.estimate_fee(1, 2, ScriptType.P2PKH, fee_rate_sat_vb=2)
    fee_2in_p2pkh = core_service.estimate_fee(2, 2, ScriptType.P2PKH, fee_rate_sat_vb=2)
    fee_1in_multisig = core_service.estimate_fee(1, 2, ScriptType.P2SH_MULTISIG_2OF2, fee_rate_sat_vb=2)

    # 1 in (148) + 2 out (68) + 10 overhead = 226 vB * 2 = 452 sats
    assert fee_1in_p2pkh == 452
    assert fee_2in_p2pkh > fee_1in_p2pkh
    # Multisig 2-of-2 tốn nhiều dữ liệu chữ ký + redeem script hơn P2PKH
    assert fee_1in_multisig > fee_1in_p2pkh


@pytest.mark.parametrize(
    ("n_in", "n_out", "rate"),
    [
        (0, 1, 2),
        (-1, 1, 2),
        (1, 0, 2),
        (1, 2, 0),
        (1, 2, -3),
        (True, 1, 2),
    ],
)
def test_estimate_fee_rejects_invalid_parameters(
    core_service: BitcoinCoreService,
    n_in: Any,
    n_out: Any,
    rate: Any,
) -> None:
    with pytest.raises(TransactionBuildError):
        core_service.estimate_fee(n_in, n_out, ScriptType.P2PKH, fee_rate_sat_vb=rate)


def test_select_utxos_greedy_largest_first_and_edge_cases(core_service: BitcoinCoreService) -> None:
    utxos = [
        UTXO(txid="11" * 32, vout=0, value_satoshis=4_000, confirmed=True),
        UTXO(txid="22" * 32, vout=1, value_satoshis=15_000, confirmed=True),
        UTXO(txid="33" * 32, vout=0, value_satoshis=8_000, confirmed=False),
    ]

    # Chỉ cần 1 UTXO lớn nhất (15_000) cho khoản chi 10_000 + phí 500
    selected_single, change_single = core_service.select_utxos(utxos, 10_000, 500)
    assert len(selected_single) == 1
    assert selected_single[0].value_satoshis == 15_000
    assert change_single == 4_500

    # Cần gộp 2 UTXO (15_000 + 8_000 = 23_000) cho khoản chi 20_000 + phí 1_000
    selected_multi, change_multi = core_service.select_utxos(utxos, 20_000, 1_000)
    assert [u.value_satoshis for u in selected_multi] == [15_000, 8_000]
    assert change_multi == 2_000

    # Khớp chính xác không dư tiền thừa (change == 0)
    selected_exact, change_exact = core_service.select_utxos(utxos, 26_000, 1_000)
    assert len(selected_exact) == 3
    assert change_exact == 0

    # Vượt quá tổng số dư 27_000 -> InsufficientFundsError
    with pytest.raises(InsufficientFundsError):
        core_service.select_utxos(utxos, 26_500, 1_000)

    # Danh sách rỗng -> UTXONotFoundError
    with pytest.raises(UTXONotFoundError):
        core_service.select_utxos([], 1_000, 200)


# =============================================================================
# 4. Kiểm thử Xác minh Bitcoin Script cục bộ (verify_input_script)
# =============================================================================


def test_verify_input_script_valid_and_invalid_p2pkh_and_multisig(
    core_service: BitcoinCoreService,
    sample_addresses: dict[str, Any],
) -> None:
    k1 = sample_addresses["k1"]
    k2 = sample_addresses["k2"]
    redeem = sample_addresses["redeem_script"]

    # 4.1 P2PKH hợp lệ & sai chữ ký
    tx_p2pkh = CMutableTransaction(
        [core_service.create_txin("aa" * 32, 0)],
        [core_service.create_txout(9_000, sample_addresses["p2pkh"])],
    )
    p2pkh_locking = P2PKHBitcoinAddress(sample_addresses["p2pkh"]).to_scriptPubKey()
    sighash_1 = SignatureHash(p2pkh_locking, tx_p2pkh, 0, SIGHASH_ALL)
    good_sig_1 = k1.sign(sighash_1) + bytes([SIGHASH_ALL])
    bad_sig_1 = k2.sign(sighash_1) + bytes([SIGHASH_ALL])

    ok_p2pkh = core_service.verify_input_script(
        CScript([good_sig_1, k1.pub]), p2pkh_locking, tx_p2pkh, 0
    )
    assert ok_p2pkh.is_valid is True

    fail_p2pkh = core_service.verify_input_script(
        CScript([bad_sig_1, k1.pub]), p2pkh_locking, tx_p2pkh, 0
    )
    assert fail_p2pkh.is_valid is False
    assert fail_p2pkh.error_reason is not None

    # 4.2 P2SH 2-of-2 Multisig hợp lệ & chỉ số in_idx vượt biên
    tx_p2sh = CMutableTransaction(
        [core_service.create_txin("bb" * 32, 0)],
        [core_service.create_txout(9_000, sample_addresses["p2pkh"])],
    )
    p2sh_locking = P2SHBitcoinAddress(sample_addresses["p2sh"]).to_scriptPubKey()
    sighash_ms = SignatureHash(redeem, tx_p2sh, 0, SIGHASH_ALL)
    sig_k1 = k1.sign(sighash_ms) + bytes([SIGHASH_ALL])
    sig_k2 = k2.sign(sighash_ms) + bytes([SIGHASH_ALL])

    ok_p2sh = core_service.verify_input_script(
        CScript([OP_0, sig_k1, sig_k2, redeem]), p2sh_locking, tx_p2sh, 0
    )
    assert ok_p2sh.is_valid is True

    out_of_bounds = core_service.verify_input_script(
        CScript([OP_0, sig_k1, sig_k2, redeem]), p2sh_locking, tx_p2sh, 5
    )
    assert out_of_bounds.is_valid is False
    assert "IndexError" in (out_of_bounds.error_reason or "")


# =============================================================================
# 5. Kiểm thử Truy vấn UTXO, Broadcast & Xử lý lỗi Network / Failover
# =============================================================================


def test_fetch_utxos_parses_confirmed_filter_and_derives_script(
    core_service: BitcoinCoreService,
    mock_http_session: MagicMock,
    sample_addresses: dict[str, Any],
) -> None:
    api_payload = [
        {
            "txid": "cc" * 32,
            "vout": 1,
            "value": 12_000,
            "status": {"confirmed": False},
        },
        {
            "txid": "dd" * 32,
            "vout": 0,
            "value": 45_000,
            "status": {"confirmed": True, "block_height": 2_900_123},
        },
    ]
    mock_http_session.get.return_value = _make_response(200, json_data=api_payload)

    all_utxos = core_service.fetch_utxos(sample_addresses["p2pkh"], only_confirmed=False)
    assert len(all_utxos) == 2
    assert all_utxos[0].value_satoshis == 45_000
    assert all_utxos[0].script_pubkey_hex == sample_addresses["p2pkh_script_hex"]
    assert all_utxos[0].block_height == 2_900_123

    confirmed_only = core_service.fetch_utxos(sample_addresses["p2pkh"], only_confirmed=True)
    assert len(confirmed_only) == 1
    assert confirmed_only[0].txid == "dd" * 32


def test_fetch_utxos_failover_on_timeout_and_total_outage(
    core_service: BitcoinCoreService,
    mock_http_session: MagicMock,
    sample_addresses: dict[str, Any],
) -> None:
    # Trường hợp 1: Primary bị Timeout -> tự động chuyển sang Fallback và lấy dữ liệu thành công
    mock_http_session.get.side_effect = [
        requests.Timeout("Primary API timed out"),
        _make_response(
            200,
            json_data=[
                {"txid": "ee" * 32, "vout": 0, "value": 30_000, "status": {"confirmed": True}}
            ],
        ),
    ]
    utxos = core_service.fetch_utxos(sample_addresses["p2sh"])
    assert len(utxos) == 1
    assert utxos[0].value_satoshis == 30_000
    assert utxos[0].script_pubkey_hex == sample_addresses["p2sh_script_hex"]
    assert mock_http_session.get.call_count == 2

    # Trường hợp 2: Cả Primary (ConnectionError) và Fallback (HTTP 503) đều lỗi -> NetworkBroadcastError
    mock_http_session.get.reset_mock()
    mock_http_session.get.side_effect = [
        requests.ConnectionError("DNS resolution failed"),
        _make_response(503, text="Service Unavailable"),
    ]
    with pytest.raises(NetworkBroadcastError, match="Không thể kết nối"):
        core_service.fetch_utxos(sample_addresses["p2sh"])


def test_broadcast_tx_success_failover_and_consensus_rejection(
    core_service: BitcoinCoreService,
    mock_http_session: MagicMock,
    sample_addresses: dict[str, Any],
) -> None:
    tx = CMutableTransaction(
        [core_service.create_txin("ff" * 32, 0)],
        [core_service.create_txout(10_000, sample_addresses["p2pkh"])],
    )
    expected_txid = b2lx(tx.GetTxid())

    # 1. Primary lỗi 502 Bad Gateway -> Fallback thành công 200 OK
    mock_http_session.post.side_effect = [
        _make_response(502, text="Bad Gateway"),
        _make_response(200, text=expected_txid),
    ]
    res = core_service.broadcast_tx(tx)
    assert res.success is True
    assert res.txid == expected_txid
    assert res.provider == "BlockstreamTestnetAPI"
    assert res.is_mock is False
    assert expected_txid in res.explorer_url
    assert mock_http_session.post.call_count == 2

    # 2. Node Bitcoin từ chối giao dịch do lỗi xác minh script (HTTP 400) -> dừng ngay, không gọi Fallback
    mock_http_session.post.reset_mock()
    mock_http_session.post.side_effect = [
        _make_response(
            400,
            text="sendrawtransaction RPC error: {\"code\":-26,\"message\":\"mandatory-script-verify-flag-failed\"}",
        )
    ]
    with pytest.raises(NetworkBroadcastError, match="mandatory-script-verify-flag-failed"):
        core_service.broadcast_tx(core_service.serialize_tx(tx))
    assert mock_http_session.post.call_count == 1

    # 3. Chuỗi hex hỏng bị chặn cục bộ trước khi gửi HTTP
    mock_http_session.post.reset_mock()
    with pytest.raises(TransactionBuildError):
        broadcast_tx("deadbeef")
    assert mock_http_session.post.call_count == 0


# =============================================================================
# 6. Kiểm thử Chuyển đổi & Đồng bộ Mạng Testnet3 vs Testnet4 (BIP 94)
# =============================================================================


def test_testnet4_chain_params_and_preset_synchronization(monkeypatch: pytest.MonkeyPatch) -> None:
    import bitcoin
    from src.config import TestNet4Params, init_bitcoin_network
    from src.exceptions import ConfigurationError

    # 1. Nạp tham số BIP 94 Testnet4
    assert init_bitcoin_network("testnet4") == "testnet4"
    assert isinstance(bitcoin.params, TestNet4Params)
    assert bitcoin.params.DEFAULT_PORT == 48333
    assert bitcoin.params.RPC_PORT == 48332
    assert bitcoin.params.MESSAGE_START == b"\x1c\x16\x3f\x28"
    assert bitcoin.params.BASE58_PREFIXES == {
        "PUBKEY_ADDR": 111,
        "SCRIPT_ADDR": 196,
        "SECRET_KEY": 239,
    }

    # 2. Chỉ cần đổi BITCOIN_NETWORK=testnet4, toàn bộ API & Explorer tự đồng bộ sang /testnet4/
    monkeypatch.setenv("BITCOIN_NETWORK", "testnet4")
    monkeypatch.delenv("TESTNET_API_BASE_URL", raising=False)
    monkeypatch.delenv("TESTNET_API_FALLBACK_URL", raising=False)
    monkeypatch.delenv("TESTNET_EXPLORER_TX_PREFIX", raising=False)

    cfg_t4 = AppConfig.from_env()
    assert cfg_t4.network == "testnet4"
    assert cfg_t4.testnet_api_base_url == "https://mempool.space/testnet4/api"
    assert cfg_t4.testnet_api_fallback_url == ""
    assert cfg_t4.build_explorer_tx_url("1234") == "https://mempool.space/testnet4/tx/1234"

    # 3. Chặn lỗi cấu hình lệch mạng (BITCOIN_NETWORK=testnet4 nhưng trỏ nhầm endpoint Testnet3)
    monkeypatch.setenv("TESTNET_API_BASE_URL", "https://mempool.space/testnet/api")
    with pytest.raises(ConfigurationError, match="lệch mạng"):
        AppConfig.from_env()

    monkeypatch.setenv("BITCOIN_NETWORK", "testnet3")
    monkeypatch.setenv("TESTNET_API_BASE_URL", "https://mempool.space/testnet4/api")
    with pytest.raises(ConfigurationError, match="lệch mạng"):
        AppConfig.from_env()

    # Khôi phục tham số mặc định cho các test khác
    init_bitcoin_network("testnet")
    assert bitcoin.params.DEFAULT_PORT == 18333


def test_bitcoin_core_service_routes_to_testnet4_without_testnet3_fallback(
    mock_http_session: MagicMock,
    sample_addresses: dict[str, Any],
) -> None:
    cfg_t4 = AppConfig.for_network("testnet4")
    svc_t4 = BitcoinCoreService(config=cfg_t4, session=mock_http_session)

    # Chặn địa chỉ Mainnet trên Testnet4
    with pytest.raises(InvalidAddressError):
        svc_t4.create_txout(10_000, "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")

    # Fetch UTXO gọi đúng /testnet4/api
    mock_http_session.get.return_value = _make_response(
        200,
        json_data=[{"txid": "ab" * 32, "vout": 0, "value": 20_000, "status": {"confirmed": True}}],
    )
    utxos = svc_t4.fetch_utxos(sample_addresses["p2pkh"])
    assert len(utxos) == 1
    called_get_url = mock_http_session.get.call_args[0][0]
    assert called_get_url.startswith("https://mempool.space/testnet4/api/address/")

    # Broadcast gọi đúng /testnet4/api/tx và trả explorer /testnet4/tx/<txid>
    tx = CMutableTransaction(
        [svc_t4.create_txin("ab" * 32, 0)],
        [svc_t4.create_txout(10_000, sample_addresses["p2pkh"])],
    )
    expected_txid = b2lx(tx.GetTxid())
    mock_http_session.post.return_value = _make_response(200, text=expected_txid)
    res = svc_t4.broadcast_tx(tx)
    assert res.provider == "MempoolTestnet4API"
    assert res.explorer_url == f"https://mempool.space/testnet4/tx/{expected_txid}"

