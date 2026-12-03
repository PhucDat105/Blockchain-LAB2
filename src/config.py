"""
[T01 - Project Initialization | Upgraded for BIP 94 Testnet4 & Legacy Testnet3]
Quản lý cấu hình môi trường, tham số chuỗi khối (`TestNetParams` / `TestNet4Params`)
và đồng bộ hóa REST API / Explorer endpoints cho từng mạng Bitcoin.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from src.core.compat import ensure_bitcoinlib_compat
from src.exceptions import ConfigurationError

# Luôn kích hoạt bản vá OpenSSL trước khi import `bitcoin`
ensure_bitcoinlib_compat()
import bitcoin  # noqa: E402
import bitcoin.core  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

SATOSHIS_PER_BTC = 100_000_000

SUPPORTED_NETWORKS = ("testnet", "testnet3", "testnet4", "signet", "regtest", "mainnet")
TESTNET_LIKE_NETWORKS = ("testnet", "testnet3", "testnet4", "signet", "regtest")


class TestNet4Params(bitcoin.TestNetParams):
    """
    Tham số mạng Bitcoin Testnet4 chuẩn đặc tả BIP 94 (Bitcoin Core >= 28.0):
    - Khác Testnet3 ở P2P Magic Bytes (`0x1c163f28`), cổng P2P (`48333`), RPC (`48332`) và DNS Seeds.
    - Giữ nguyên tiền tố Base58 (`PUBKEY_ADDR=111`, `SCRIPT_ADDR=196`, `SECRET_KEY=239`)
      và Bech32 HRP (`tb`) giống Testnet3 để tương thích chuẩn ví & Bitcoin Script.
    """

    MESSAGE_START = b"\x1c\x16\x3f\x28"
    DEFAULT_PORT = 48333
    RPC_PORT = 48332
    DNS_SEEDS = (
        ("sprovoost.nl", "seed.testnet4.bitcoin.sprovoost.nl"),
        ("wiz.biz", "seed.testnet4.wiz.biz"),
    )
    BASE58_PREFIXES = {
        "PUBKEY_ADDR": 111,
        "SCRIPT_ADDR": 196,
        "SECRET_KEY": 239,
    }
    BECH32_HRP = "tb"


# Bộ cấu hình API & Block Explorer đồng bộ theo đúng từng mạng
NETWORK_PRESETS: dict[str, dict[str, str]] = {
    "testnet": {
        "api_base_url": "https://mempool.space/testnet/api",
        "api_fallback_url": "https://blockstream.info/testnet/api",
        "explorer_tx_prefix": "https://mempool.space/testnet/tx",
    },
    "testnet3": {
        "api_base_url": "https://mempool.space/testnet/api",
        "api_fallback_url": "https://blockstream.info/testnet/api",
        "explorer_tx_prefix": "https://mempool.space/testnet/tx",
    },
    "testnet4": {
        "api_base_url": "https://mempool.space/testnet4/api",
        # Không đặt fallback sang Blockstream `/testnet/api` (vốn là sổ cái Testnet3!)
        "api_fallback_url": "",
        "explorer_tx_prefix": "https://mempool.space/testnet4/tx",
    },
    "signet": {
        "api_base_url": "https://mempool.space/signet/api",
        "api_fallback_url": "",
        "explorer_tx_prefix": "https://mempool.space/signet/tx",
    },
    "regtest": {
        "api_base_url": "http://127.0.0.1:3002/api",
        "api_fallback_url": "",
        "explorer_tx_prefix": "http://127.0.0.1:3002/tx",
    },
    "mainnet": {
        "api_base_url": "https://mempool.space/api",
        "api_fallback_url": "https://blockstream.info/api",
        "explorer_tx_prefix": "https://mempool.space/tx",
    },
}


def _validate_endpoint_network_consistency(network: str, url: str, field_name: str) -> None:
    """Chặn lỗi cấu hình lệch sổ cái giữa Testnet3 (`/testnet/`) và Testnet4 (`/testnet4/`)."""
    if not url:
        return
    lowered = url.lower()
    if network == "testnet4" and ("/testnet/api" in lowered or lowered.endswith("/testnet/tx")):
        raise ConfigurationError(
            f"Cấu hình lệch mạng: BITCOIN_NETWORK='testnet4' nhưng {field_name}='{url}' "
            "đang trỏ vào endpoint Testnet3 (`/testnet/`). Hãy dùng `/testnet4/` hoặc để trống biến này."
        )
    if network in ("testnet", "testnet3") and "/testnet4/" in lowered:
        raise ConfigurationError(
            f"Cấu hình lệch mạng: BITCOIN_NETWORK='{network}' (Testnet3) nhưng {field_name}='{url}' "
            "đang trỏ vào endpoint Testnet4 (`/testnet4/`). Hãy đặt BITCOIN_NETWORK=testnet4."
        )


@dataclass(frozen=True)
class AppConfig:
    """Cấu hình tập trung cho ứng dụng Bitcoin Script Lab 02."""

    network: str = "testnet"
    testnet_api_base_url: str = "https://mempool.space/testnet/api"
    testnet_api_fallback_url: str = "https://blockstream.info/testnet/api"
    testnet_explorer_tx_prefix: str = "https://mempool.space/testnet/tx"
    http_timeout_seconds: int = 15
    default_fee_rate_sat_vb: int = 2
    dust_threshold_satoshis: int = 546
    use_mock_services: bool = False

    @property
    def is_testnet_like(self) -> bool:
        """Trả về `True` nếu đang chạy trên mạng thử nghiệm (`testnet`, `testnet3`, `testnet4`, `signet`, `regtest`)."""
        return self.network in TESTNET_LIKE_NETWORKS

    @classmethod
    def for_network(cls, network: str, use_mock_services: bool = False) -> "AppConfig":
        """Tạo nhanh `AppConfig` với toàn bộ API & Explorer URL đồng bộ chuẩn theo tên mạng."""
        normalized = network.strip().lower()
        if normalized not in SUPPORTED_NETWORKS:
            raise ConfigurationError(
                f"Mạng Bitcoin không hợp lệ: '{network}'. Hỗ trợ: {', '.join(SUPPORTED_NETWORKS)}"
            )
        preset = NETWORK_PRESETS[normalized]
        return cls(
            network=normalized,
            testnet_api_base_url=preset["api_base_url"],
            testnet_api_fallback_url=preset["api_fallback_url"],
            testnet_explorer_tx_prefix=preset["explorer_tx_prefix"],
            use_mock_services=use_mock_services,
        )

    @classmethod
    def from_env(cls) -> "AppConfig":
        """
        Đọc cấu hình từ biến môi trường (hoặc `.env`) và tự động đồng bộ API/Explorer
        theo `BITCOIN_NETWORK` (`testnet` / `testnet3` / `testnet4` / `signet` / `regtest` / `mainnet`).
        """
        network = os.getenv("BITCOIN_NETWORK", "testnet").strip().lower()
        if network not in SUPPORTED_NETWORKS:
            raise ConfigurationError(
                f"BITCOIN_NETWORK không hợp lệ: '{network}'. Hỗ trợ: {', '.join(SUPPORTED_NETWORKS)}"
            )

        preset = NETWORK_PRESETS[network]

        raw_base = os.getenv("TESTNET_API_BASE_URL")
        api_base_url = (
            raw_base.strip().rstrip("/")
            if raw_base and raw_base.strip()
            else preset["api_base_url"]
        )

        raw_fallback = os.getenv("TESTNET_API_FALLBACK_URL")
        if raw_fallback is None:
            api_fallback_url = preset["api_fallback_url"]
        else:
            api_fallback_url = raw_fallback.strip().rstrip("/")

        raw_explorer = os.getenv("TESTNET_EXPLORER_TX_PREFIX")
        explorer_tx_prefix = (
            raw_explorer.strip().rstrip("/")
            if raw_explorer and raw_explorer.strip()
            else preset["explorer_tx_prefix"]
        )

        _validate_endpoint_network_consistency(network, api_base_url, "TESTNET_API_BASE_URL")
        _validate_endpoint_network_consistency(network, api_fallback_url, "TESTNET_API_FALLBACK_URL")
        _validate_endpoint_network_consistency(network, explorer_tx_prefix, "TESTNET_EXPLORER_TX_PREFIX")

        use_mock_raw = os.getenv("USE_MOCK_SERVICES", "false").strip().lower()
        return cls(
            network=network,
            testnet_api_base_url=api_base_url,
            testnet_api_fallback_url=api_fallback_url,
            testnet_explorer_tx_prefix=explorer_tx_prefix,
            http_timeout_seconds=int(os.getenv("HTTP_TIMEOUT_SECONDS", "15")),
            default_fee_rate_sat_vb=int(os.getenv("DEFAULT_FEE_RATE_SAT_VB", "2")),
            dust_threshold_satoshis=int(os.getenv("DUST_THRESHOLD_SATOSHIS", "546")),
            use_mock_services=use_mock_raw in ("1", "true", "yes", "on"),
        )

    def build_explorer_tx_url(self, txid: str) -> str:
        """Tạo đường dẫn xem chi tiết giao dịch trên Block Explorer đúng với mạng đang chọn."""
        return f"{self.testnet_explorer_tx_prefix}/{txid}"


def init_bitcoin_network(network: str = "testnet") -> str:
    """
    Thiết lập tham số mạng toàn cục cho `python-bitcoinlib`:
    - `'testnet'` / `'testnet3'`: nạp `bitcoin.TestNetParams` (Testnet3 legacy, port 18333).
    - `'testnet4'`: nạp `TestNet4Params` chuẩn BIP 94 (port 48333, magic `0x1c163f28`, cùng tiền tố địa chỉ `m`/`n` & `2`).
    - `'signet'` / `'regtest'` / `'mainnet'`: nạp tham số tương ứng của `python-bitcoinlib`.
    """
    ensure_bitcoinlib_compat()
    normalized = network.strip().lower()
    if normalized not in SUPPORTED_NETWORKS:
        raise ConfigurationError(
            f"Mạng Bitcoin không được hỗ trợ: {network}. Hỗ trợ: {', '.join(SUPPORTED_NETWORKS)}"
        )

    if normalized == "testnet4":
        bitcoin.SelectParams("testnet")
        bitcoin.params = bitcoin.core.coreparams = TestNet4Params()
    elif normalized in ("testnet", "testnet3"):
        bitcoin.SelectParams("testnet")
    else:
        bitcoin.SelectParams(normalized)

    return normalized


# Tự động chọn mạng cấu hình ngay khi nạp module
DEFAULT_CONFIG = AppConfig.from_env()
init_bitcoin_network(DEFAULT_CONFIG.network)
