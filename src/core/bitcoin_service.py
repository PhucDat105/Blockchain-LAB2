"""
[T03 - Bitcoin Core Utilities | Phụ trách: Đạt]
Triển khai đầy đủ `ICoreBitcoinService`:
1. Nhóm hàm lõi Offline (Ưu tiên 1 - phục vụ trực tiếp T04, T05, T06, T07):
   - Tạo Transaction Input (`create_txin`) & Output (`create_txout`)
   - Ước tính phí giao dịch chuẩn theo kích thước vbytes (`estimate_fee`)
   - Thuật toán chọn UTXO tham lam tối ưu số lượng đầu vào (`select_utxos`)
   - Đóng gói & giải mã giao dịch (`serialize_tx`, `deserialize_tx`)
   - Xác minh Bitcoin Script cục bộ chuẩn consensus (`verify_input_script`)
2. Nhóm hàm kết nối mạng Bitcoin Testnet (Ưu tiên 2 - phục vụ T13, T14, T15):
   - Truy vấn UTXO thực tế (`fetch_utxos`)
   - Phát tán giao dịch (`broadcast_tx`)
   - Hỗ trợ tự động chuyển đổi dự phòng (Failover) giữa Mempool.space Testnet API
     và Blockstream.info Testnet API khi gặp lỗi mạng / timeout / HTTP 5xx / 429.
"""

from typing import Any, Optional, Sequence, Union

import requests

from src.config import DEFAULT_CONFIG, AppConfig
from src.exceptions import (
    InsufficientFundsError,
    InvalidAddressError,
    NetworkBroadcastError,
    TransactionBuildError,
    UTXONotFoundError,
)
from src.interfaces import ICoreBitcoinService
from src.models import BroadcastResult, ScriptEvaluationResult, ScriptType, UTXO

from bitcoin.core import (  # noqa: E402
    CMutableTxIn,
    CMutableTxOut,
    COutPoint,
    CTransaction,
    b2lx,
    lx,
)
from bitcoin.core.script import CScript  # noqa: E402
from bitcoin.core.scripteval import SCRIPT_VERIFY_P2SH, VerifyScript  # noqa: E402
from bitcoin.wallet import CBitcoinAddress  # noqa: E402

# Kích thước ước lượng (bytes/vbytes) cho giao dịch Bitcoin Legacy (P2PKH & P2SH 2-of-2)
_TX_FIXED_OVERHEAD_BYTES = 10  # 4B version + 1B vin count + 1B vout count + 4B locktime
_P2PKH_INPUT_VBYTES = 148  # 36B outpoint + 1B len + ~107B scriptSig + 4B sequence
_P2SH_2OF2_INPUT_VBYTES = 297  # 36B outpoint + 3B len/push + 1B OP_0 + 2*73B sigs + 71B redeem + 4B seq
_STANDARD_OUTPUT_VBYTES = 34  # 8B value + 1B len + 25B scriptPubKey
_MAX_UINT32 = 0xFFFFFFFF


def _is_strict_int(value: Any) -> bool:
    """Kiểm tra kiểu `int` chặt chẽ (loại trừ `bool` vì trong Python `isinstance(True, int)` là True)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _varint_extra_bytes(count: int) -> int:
    """Số byte tăng thêm của Bitcoin CompactSize VarInt khi số lượng input/output >= 253."""
    if count < 0xFD:
        return 0
    if count <= 0xFFFF:
        return 2
    if count <= 0xFFFFFFFF:
        return 4
    return 8


class BitcoinCoreService(ICoreBitcoinService):
    """
    Triển khai thực tế `ICoreBitcoinService` cho mạng Bitcoin Testnet.
    Cho phép truyền `session` tùy chỉnh để phục vụ Unit Testing (T08) độc lập không cần internet.
    """

    def __init__(
        self,
        config: AppConfig = DEFAULT_CONFIG,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.config = config
        self._session = session or requests.Session()
        self._session.headers.setdefault("User-Agent", "BitcoinScriptLab2/0.1")

    # =========================================================================
    # Internal Validation & Provider Failover Helpers
    # =========================================================================

    def _get_api_providers(self) -> list[tuple[str, str]]:
        """Danh sách các REST API endpoints theo thứ tự ưu tiên (Primary -> Fallback)."""
        is_t4 = self.config.network == "testnet4"
        primary_label = "MempoolTestnet4API" if is_t4 else "MempoolTestnetAPI"
        fallback_label = "FallbackTestnet4API" if is_t4 else "BlockstreamTestnetAPI"

        providers: list[tuple[str, str]] = []
        if self.config.testnet_api_base_url:
            providers.append((primary_label, self.config.testnet_api_base_url.rstrip("/")))
        if (
            self.config.testnet_api_fallback_url
            and self.config.testnet_api_fallback_url.rstrip("/")
            != self.config.testnet_api_base_url.rstrip("/")
        ):
            providers.append((fallback_label, self.config.testnet_api_fallback_url.rstrip("/")))
        if not providers:
            raise NetworkBroadcastError("Chưa cấu hình bất kỳ Testnet REST API URL nào trong AppConfig.")
        return providers

    def _validate_address(self, address: str) -> CBitcoinAddress:
        """Kiểm tra định dạng và phiên bản mạng (Testnet3 / Testnet4) của địa chỉ Bitcoin."""
        if not isinstance(address, str) or not address.strip():
            raise InvalidAddressError("Địa chỉ Bitcoin không được để trống.")
        cleaned = address.strip()
        # Chặn sớm tiền tố Bech32 của Mainnet nếu đang cấu hình trên các mạng thử nghiệm
        if self.config.is_testnet_like and cleaned.lower().startswith("bc1"):
            raise InvalidAddressError(
                f"Địa chỉ '{cleaned}' thuộc Bitcoin Mainnet, không hợp lệ trên mạng {self.config.network}."
            )
        try:
            return CBitcoinAddress(cleaned)
        except Exception as exc:
            raise InvalidAddressError(
                f"Địa chỉ Bitcoin '{cleaned}' không hợp lệ hoặc sai mạng ({self.config.network}): {exc}"
            ) from exc

    @staticmethod
    def _validate_txid(txid: str) -> str:
        """Xác minh `txid` là chuỗi hex 64 ký tự (32 bytes)."""
        if not isinstance(txid, str) or not txid.strip():
            raise TransactionBuildError("TXID không được rỗng.")
        cleaned = txid.strip().lower()
        if len(cleaned) != 64:
            raise TransactionBuildError(
                f"TXID phải có đúng 64 ký tự hex (nhận được {len(cleaned)} ký tự)."
            )
        try:
            bytes.fromhex(cleaned)
        except ValueError as exc:
            raise TransactionBuildError(f"TXID chứa ký tự không phải hệ thập lục phân (hex): {txid}") from exc
        return cleaned

    # =========================================================================
    # Priority 1: Offline Transaction, Fee, UTXO Selection & Script Utilities
    # =========================================================================

    def select_utxos(
        self,
        utxos: Sequence[UTXO],
        amount_satoshis: int,
        fee_satoshis: int,
    ) -> tuple[list[UTXO], int]:
        """
        Chọn tập UTXO theo chiến lược tham lam giá trị lớn trước (Largest-First Greedy)
        nhằm giảm số lượng input và tối ưu phí giao dịch, đồng thời đảm bảo vòng lặp ước lượng
        phí ở các module P2PKH / Multisig luôn hội tụ tất định.
        """
        if not _is_strict_int(amount_satoshis) or amount_satoshis <= 0:
            raise TransactionBuildError("Số tiền cần chi tiêu (amount_satoshis) phải là số nguyên dương.")
        if not _is_strict_int(fee_satoshis) or fee_satoshis < 0:
            raise TransactionBuildError("Phí giao dịch (fee_satoshis) phải là số nguyên không âm.")

        if not utxos:
            raise UTXONotFoundError("Danh sách UTXO rỗng, không có nguồn quỹ để chi tiêu.")

        spendable = [u for u in utxos if _is_strict_int(u.value_satoshis) and u.value_satoshis > 0]
        if not spendable:
            raise UTXONotFoundError("Không có UTXO nào có giá trị lớn hơn 0 satoshis.")

        # Sắp xếp tất định: giá trị giảm dần -> ưu tiên đã confirm -> txid/vout tăng dần
        ordered = sorted(
            spendable,
            key=lambda u: (-u.value_satoshis, not u.confirmed, u.txid, u.vout),
        )

        required = amount_satoshis + fee_satoshis
        selected: list[UTXO] = []
        accumulated = 0

        for candidate in ordered:
            selected.append(candidate)
            accumulated += candidate.value_satoshis
            if accumulated >= required:
                return selected, accumulated - required

        raise InsufficientFundsError(
            f"Số dư không đủ: cần {required} satoshis (gửi {amount_satoshis} + phí {fee_satoshis}), "
            f"nhưng tổng {len(spendable)} UTXO khả dụng chỉ có {accumulated} satoshis."
        )

    def estimate_fee(
        self,
        num_inputs: int,
        num_outputs: int,
        script_type: ScriptType = ScriptType.P2PKH,
        fee_rate_sat_vb: Optional[int] = None,
    ) -> int:
        """Ước tính phí giao dịch (satoshis) dựa trên kích thước giao dịch theo loại script."""
        if not _is_strict_int(num_inputs) or num_inputs <= 0:
            raise TransactionBuildError("Số lượng đầu vào (num_inputs) phải là số nguyên >= 1.")
        if not _is_strict_int(num_outputs) or num_outputs <= 0:
            raise TransactionBuildError("Số lượng đầu ra (num_outputs) phải là số nguyên >= 1.")

        rate = self.config.default_fee_rate_sat_vb if fee_rate_sat_vb is None else fee_rate_sat_vb
        if not _is_strict_int(rate) or rate <= 0:
            raise TransactionBuildError("Đơn giá phí (fee_rate_sat_vb) phải là số nguyên >= 1.")

        if script_type == ScriptType.P2PKH:
            input_vbytes = _P2PKH_INPUT_VBYTES
        elif script_type == ScriptType.P2SH_MULTISIG_2OF2:
            input_vbytes = _P2SH_2OF2_INPUT_VBYTES
        else:
            raise TransactionBuildError(f"Loại script không được hỗ trợ khi tính phí: {script_type}")

        overhead = (
            _TX_FIXED_OVERHEAD_BYTES
            + _varint_extra_bytes(num_inputs)
            + _varint_extra_bytes(num_outputs)
        )
        estimated_vsize = overhead + (num_inputs * input_vbytes) + (num_outputs * _STANDARD_OUTPUT_VBYTES)
        # Đảm bảo tối thiểu đạt mức relay fee 1 sat/vByte của Bitcoin Core
        return max(estimated_vsize * rate, estimated_vsize)

    def create_txin(self, txid: str, output_index: int) -> CMutableTxIn:
        """
        Tạo `CMutableTxIn` từ `txid` (hex big-endian) và chỉ số `output_index` (vout).
        Sử dụng `lx(txid)` để đảo thứ tự byte sang định dạng little-endian nội bộ của Bitcoin.
        """
        cleaned_txid = self._validate_txid(txid)
        if not _is_strict_int(output_index) or not (0 <= output_index <= _MAX_UINT32):
            raise TransactionBuildError(
                f"Chỉ số output_index (vout) phải nằm trong khoảng [0, {_MAX_UINT32}], nhận: {output_index!r}"
            )
        return CMutableTxIn(COutPoint(lx(cleaned_txid), output_index))

    def create_txout(self, amount_to_send: int, destination_address: str) -> CMutableTxOut:
        """
        Tạo `CMutableTxOut` khóa `amount_to_send` (satoshis) vào `destination_address`.
        Kiểm tra địa chỉ hợp lệ trước và chặn tạo output dưới ngưỡng dust.
        """
        addr_obj = self._validate_address(destination_address)
        if not _is_strict_int(amount_to_send) or amount_to_send < self.config.dust_threshold_satoshis:
            raise TransactionBuildError(
                f"Số tiền đầu ra ({amount_to_send} satoshis) phải là số nguyên >= ngưỡng dust "
                f"({self.config.dust_threshold_satoshis} satoshis)."
            )
        return CMutableTxOut(amount_to_send, addr_obj.to_scriptPubKey())

    def serialize_tx(self, tx: CTransaction) -> str:
        """Chuyển đổi `CTransaction` / `CMutableTransaction` sang chuỗi raw hex."""
        if not isinstance(tx, CTransaction):
            raise TransactionBuildError(
                f"Đối tượng cần serialize phải là CTransaction/CMutableTransaction, nhận: {type(tx).__name__}"
            )
        try:
            return tx.serialize().hex()
        except Exception as exc:
            raise TransactionBuildError(f"Lỗi khi serialize giao dịch sang hex: {exc}") from exc

    def deserialize_tx(self, raw_tx_hex: str) -> CTransaction:
        """Giải mã chuỗi raw transaction hex thành đối tượng `CTransaction` bất biến."""
        if not isinstance(raw_tx_hex, str) or not raw_tx_hex.strip():
            raise TransactionBuildError("Chuỗi raw_tx_hex không được rỗng.")
        cleaned = raw_tx_hex.strip()
        try:
            raw_bytes = bytes.fromhex(cleaned)
        except ValueError as exc:
            raise TransactionBuildError(f"Chuỗi raw_tx_hex không phải định dạng hex hợp lệ: {exc}") from exc

        try:
            tx = CTransaction.deserialize(raw_bytes)
        except Exception as exc:
            raise TransactionBuildError(f"Không thể giải mã cấu trúc giao dịch Bitcoin: {exc}") from exc

        return tx

    def verify_input_script(
        self,
        script_sig: CScript,
        script_pubkey: CScript,
        tx_to: CTransaction,
        in_idx: int = 0,
    ) -> ScriptEvaluationResult:
        """
        Đánh giá cặp `(scriptSig, scriptPubKey)` bằng máy ảo Bitcoin Script (`VerifyScript`)
        với cờ `SCRIPT_VERIFY_P2SH` để kiểm chứng chính xác cả P2PKH lẫn 2-of-2 P2SH Multisig.
        """
        if not isinstance(script_sig, CScript) or not isinstance(script_pubkey, CScript):
            raise TransactionBuildError("script_sig và script_pubkey phải là đối tượng CScript.")
        if not isinstance(tx_to, CTransaction):
            raise TransactionBuildError("tx_to phải là đối tượng CTransaction / CMutableTransaction.")
        if not _is_strict_int(in_idx) or not (0 <= in_idx < len(tx_to.vin)):
            return ScriptEvaluationResult(
                scenario_name="verify_input_script",
                is_valid=False,
                script_sig_hex=script_sig.hex(),
                script_pubkey_hex=script_pubkey.hex(),
                error_reason=f"IndexError: Chỉ số input in_idx={in_idx} nằm ngoài phạm vi vin (len={len(tx_to.vin)}).",
            )

        try:
            VerifyScript(script_sig, script_pubkey, tx_to, in_idx, (SCRIPT_VERIFY_P2SH,))
            return ScriptEvaluationResult(
                scenario_name="verify_input_script",
                is_valid=True,
                script_sig_hex=script_sig.hex(),
                script_pubkey_hex=script_pubkey.hex(),
            )
        except Exception as exc:
            return ScriptEvaluationResult(
                scenario_name="verify_input_script",
                is_valid=False,
                script_sig_hex=script_sig.hex(),
                script_pubkey_hex=script_pubkey.hex(),
                error_reason=f"{type(exc).__name__}: {exc}",
            )

    # =========================================================================
    # Priority 2: Online Bitcoin Testnet Queries & Broadcast (with Failover)
    # =========================================================================

    def fetch_utxos(self, address: str, only_confirmed: bool = False) -> list[UTXO]:
        """
        Truy vấn danh sách UTXO của `address` trên mạng Bitcoin Testnet qua Esplora REST API.
        Tự động chuyển sang API dự phòng nếu API chính bị timeout, lỗi kết nối hoặc HTTP 429/5xx.
        """
        addr_obj = self._validate_address(address)
        cleaned_addr = address.strip()
        derived_script_hex = addr_obj.to_scriptPubKey().hex()

        errors: list[str] = []
        payload: Optional[Any] = None

        for provider_name, base_url in self._get_api_providers():
            url = f"{base_url}/address/{cleaned_addr}/utxo"
            try:
                resp = self._session.get(url, timeout=self.config.http_timeout_seconds)
            except requests.RequestException as exc:
                errors.append(f"{provider_name} ({url}): {type(exc).__name__}: {exc}")
                continue

            if resp.status_code == 200:
                try:
                    payload = resp.json()
                    break
                except ValueError as exc:
                    errors.append(f"{provider_name}: Phản hồi JSON không hợp lệ ({exc})")
                    continue

            if resp.status_code in (429, 500, 502, 503, 504):
                errors.append(f"{provider_name}: HTTP {resp.status_code} ({resp.text.strip()[:160]})")
                continue

            # Lỗi 4xx khác (ví dụ 400 Bad Request từ API) dừng ngay không cần thử lại
            raise NetworkBroadcastError(
                f"Truy vấn UTXO thất bại từ {provider_name} (HTTP {resp.status_code}): {resp.text.strip()}"
            )

        if payload is None:
            raise NetworkBroadcastError(
                "Không thể kết nối tới các Bitcoin Testnet API để truy vấn UTXO. Chi tiết: "
                + " | ".join(errors)
            )

        if not isinstance(payload, list):
            raise NetworkBroadcastError(
                f"Dữ liệu UTXO trả về không đúng định dạng danh sách JSON: {type(payload).__name__}"
            )

        utxos: list[UTXO] = []
        for raw_item in payload:
            if not isinstance(raw_item, dict):
                continue
            status_info = raw_item.get("status") if isinstance(raw_item.get("status"), dict) else {}
            is_confirmed = bool(status_info.get("confirmed", False))
            if only_confirmed and not is_confirmed:
                continue

            txid = str(raw_item.get("txid", "")).strip().lower()
            vout = raw_item.get("vout")
            value = raw_item.get("value")
            if len(txid) != 64 or not _is_strict_int(vout) or not _is_strict_int(value):
                continue

            script_hex = str(raw_item.get("scriptpubkey") or derived_script_hex)
            block_height = status_info.get("block_height")
            utxos.append(
                UTXO(
                    txid=txid,
                    vout=vout,
                    value_satoshis=value,
                    script_pubkey_hex=script_hex,
                    confirmed=is_confirmed,
                    block_height=block_height if _is_strict_int(block_height) else None,
                )
            )

        return sorted(utxos, key=lambda u: (-u.value_satoshis, not u.confirmed, u.txid, u.vout))

    def broadcast_tx(self, tx: Union[CTransaction, str]) -> BroadcastResult:
        """
        Phát tán giao dịch (`CTransaction` hoặc `raw_tx_hex`) lên mạng Bitcoin Testnet (`POST /tx`).
        - Kiểm tra tính toàn vẹn cấu trúc giao dịch cục bộ trước khi gửi.
        - Nếu node Bitcoin từ chối giao dịch do sai luật consensus/mempool (HTTP 400), ném
          `NetworkBroadcastError` kèm nguyên nhân gốc từ node.
        - Nếu gặp sự cố hạ tầng mạng (timeout, DNS, HTTP 429/5xx), tự động failover sang API dự phòng.
        """
        if isinstance(tx, str):
            parsed_tx = self.deserialize_tx(tx)
            raw_hex = tx.strip().lower()
        elif isinstance(tx, CTransaction):
            raw_hex = self.serialize_tx(tx)
            parsed_tx = tx
        else:
            raise TransactionBuildError(
                f"Tham số tx để broadcast phải là CTransaction hoặc chuỗi hex, nhận: {type(tx).__name__}"
            )

        computed_txid = b2lx(parsed_tx.GetTxid())
        errors: list[str] = []

        for provider_name, base_url in self._get_api_providers():
            url = f"{base_url}/tx"
            try:
                resp = self._session.post(
                    url,
                    data=raw_hex,
                    headers={"Content-Type": "text/plain"},
                    timeout=self.config.http_timeout_seconds,
                )
            except requests.RequestException as exc:
                errors.append(f"{provider_name} ({url}): {type(exc).__name__}: {exc}")
                continue

            if resp.status_code in (200, 201):
                returned_txid = resp.text.strip().strip('"') or computed_txid
                return BroadcastResult(
                    txid=returned_txid,
                    success=True,
                    explorer_url=self.config.build_explorer_tx_url(returned_txid),
                    provider=provider_name,
                    message="Broadcast giao dịch lên mạng Bitcoin Testnet thành công.",
                    is_mock=False,
                )

            if resp.status_code in (429, 500, 502, 503, 504):
                errors.append(f"{provider_name}: HTTP {resp.status_code} ({resp.text.strip()[:160]})")
                continue

            # HTTP 400 từ Esplora chứa thông báo từ chối trực tiếp từ Bitcoin Core RPC (sendrawtransaction)
            raise NetworkBroadcastError(
                f"Giao dịch bị mạng Bitcoin Testnet từ chối tại {provider_name} "
                f"(HTTP {resp.status_code}): {resp.text.strip()}"
            )

        raise NetworkBroadcastError(
            "Không thể broadcast giao dịch do tất cả Testnet API đều lỗi kết nối. Chi tiết: "
            + " | ".join(errors)
        )


# =============================================================================
# Standalone Helper Functions (tương thích trực tiếp với mã giả trong Lab 02.pdf)
# =============================================================================


def create_txin(txid: str, output_index: int) -> CMutableTxIn:
    """Hàm tiện ích mức module khớp chữ ký mẫu trong `Lab 02.pdf`."""
    return BitcoinCoreService().create_txin(txid, output_index)


def create_txout(amount_to_send: int, destination_address: str) -> CMutableTxOut:
    """Hàm tiện ích mức module khớp chữ ký mẫu trong `Lab 02.pdf`."""
    return BitcoinCoreService().create_txout(amount_to_send, destination_address)


def broadcast_tx(tx: Union[CTransaction, str]) -> BroadcastResult:
    """Hàm tiện ích mức module khớp chữ ký mẫu trong `Lab 02.pdf`."""
    return BitcoinCoreService().broadcast_tx(tx)
