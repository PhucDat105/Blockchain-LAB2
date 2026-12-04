# RUNBOOK v2 – Kiểm chứng `bitcoin_script_lab` trên Testnet4 + thu minh chứng

**Mục tiêu:** tạo **2 giao dịch spend mới trên Testnet4 bằng chính code này** và có đủ minh chứng trong `evidence/` cho báo cáo v03.

**Khác v1:** code tự ghi minh chứng (UTF-8, có cả lỗi stderr, WIF bị che) bằng cờ `--evidence`; `collect_evidence.py` tự tải dữ liệu on-chain, suy ra lock TXID, đối soát số liệu, quét lộ khóa và sinh `evidence/SUMMARY.md` (chính là bảng “Mẫu kết quả”). Không cần `tee`, không cần `$env:PYTHONUTF8`.

**Quy tắc an toàn:**
- KHÔNG in, log, commit hoặc gửi ra ngoài WIF / `task1_wallet.json` / `task2_wallet.json`.
- Không chụp/lưu output của `task*_generate.py` (in WIF mới sinh).
- Bước nào không ĐẠT: DỪNG, giữ nguyên file trong `evidence/` (đã có nguyên văn lỗi), báo lại.

---

## Bước 1 – Cài đặt
```bash
cd bitcoin_script_lab
python -m venv .venv
source .venv/bin/activate            # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
**ĐẠT khi:** cài không lỗi, Python ≥ 3.10.

## Bước 2+3 – Offline + mạng (chưa cần khóa)
```bash
python collect_evidence.py
```
**ĐẠT khi** `evidence/SUMMARY.md` có:
- `selftest` = **14/14 ✔** (10 ca script + 4 ca builder; ca 2 là `P2PKH: người khác ký, dùng đúng pubkey của chủ (CHECKSIG)` → `scriptPubKey returned false`), `stack_trace_demo` = ✔.
- Mục *UTXO đang có*: task1 `09234c89…:1 (152233 sat, confirmed)`, task2 `6c683b79…:1 (218098 sat, confirmed)`.
- Mục *Quét lộ khóa*: Sạch.

`evidence/env.txt` phải có `API_BASE : https://mempool.space/testnet4/api`. Nếu một task “không còn UTXO” → Phương án B.

## Bước 4 – Tạo file ví từ khóa cũ (người giữ khóa tự chạy)
```bash
python make_wallets.py
```
Nhập ẩn: WIF Alice, WIF multisig 1, WIF multisig 2. **ĐẠT khi:** `[+] OK: đã tạo task1_wallet.json và task2_wallet.json …`

## Bước 5 – Dry-run (ghi minh chứng)
```bash
python task1_p2pkh_spend.py   --to n2E54yXeJu6KYWVGg19vKff7RZ97FNwnR7 --amount 100000 --fee-rate 2 --evidence
python task2_multisig_spend.py --to mnPG9MMDUiECewLRh1VhvAgcF3x5nQd1cX --amount 100000 --fee-rate 2 --evidence
```
**ĐẠT khi:**
| | Task 1 | Task 2 |
|---|---|---|
| UTXO sẽ dùng | `09234c89…:1 (152233 sat)` | `6c683b79…:1 (218098 sat)` |
| Xác thực cục bộ | `scriptSig + scriptPubKey -> True` | `OP_0 <sig1> <sig2> <redeemScript> -> True` |
| Phí / kích thước | 452–460 sat / 224–226 B, `1 input, 2 output` | 668–678 sat / 333–336 B, `1 input, 2 output` |

Tạo ra `evidence/task{1,2}_dryrun.txt` + `.json`.

## Bước 6 – Broadcast (ghi minh chứng)
Cùng lệnh Bước 5, thêm `--broadcast`:
```bash
python task1_p2pkh_spend.py   --to n2E54yXeJu6KYWVGg19vKff7RZ97FNwnR7 --amount 100000 --fee-rate 2 --evidence --broadcast
python task2_multisig_spend.py --to mnPG9MMDUiECewLRh1VhvAgcF3x5nQd1cX --amount 100000 --fee-rate 2 --evidence --broadcast
```
**ĐẠT khi:** in `[+] ĐÃ BROADCAST. txid = <64 hex>` và **không** có dòng `CẢNH BÁO: txid node trả về khác`.
Chụp console → `evidence/task1_console.png`, `evidence/task2_console.png`.
Lỗi `Broadcast thất bại (400): …` → DỪNG; raw hex vẫn nằm trong `evidence/task*_broadcast.json`.

## Bước 7 – Xác nhận on-chain + tổng hợp (sau ~10–30 phút)
```bash
python collect_evidence.py --spend1 <TXID_TASK1> --spend2 <TXID_TASK2>
```
**ĐẠT khi** trong `SUMMARY.md` mỗi task có đủ 6 dấu ✔ ở *Đối soát tự động*:
tổng input = output + phí · input từ đúng địa chỉ · có output tới địa chỉ nhận · đã confirmed · txid trùng bản ghi broadcast của code · phí trùng phí code tính.
Chưa confirmed → chờ rồi chạy lại đúng lệnh này.

Chụp trang `https://mempool.space/testnet4/tx/<txid>` (thấy *Confirmed*, input, output, fee) → `evidence/task1_explorer.png`, `evidence/task2_explorer.png`, rồi chạy lại lệnh trên để mục *Còn thiếu* = “Đủ.”

## Bước 8 – Windows
Trên Windows: Bước 1 rồi `python collect_evidence.py --offline`. **ĐẠT khi** `selftest` = 14/14. Chụp → `evidence/windows_selftest.png`.
(Lỗi `TypeError … LoadLibrary` lẽ ra đã được `common.py` xử lý; nếu vẫn gặp: DỪNG, gửi nguyên văn + `python -c "import sys; print(sys.base_prefix)"`.)

## Bước 9 – Trước khi nén nộp
```bash
python collect_evidence.py --scan-only     # exit 0 = sạch
```
Kiểm tra cả ảnh bằng mắt (không có WIF). Không đưa `task*_wallet.json` vào bài nộp.

---

## Phương án B – UTXO cũ đã bị chi
```bash
cp task1_wallet.json task1_wallet.backup.json    # sao lưu trước
python task1_p2pkh_generate.py --force           # hoặc task2_multisig_generate.py --force (KHÔNG chụp output)
```
Xin tBTC từ faucet Testnet4 vào địa chỉ in ra, chờ 1 xác nhận, rồi làm Bước 5–7. Lock TXID (giao dịch faucet) được `collect_evidence.py` tự suy ra từ input của giao dịch spend.

---

## Danh mục `evidence/` khi hoàn tất

| File | Sinh bởi |
|---|---|
| `env.txt`, `selftest_output.txt`, `stack_trace_output.txt` | `collect_evidence.py` |
| `task{1,2}_utxo_now.json`, `task{1,2}_lock_tx.json` | `collect_evidence.py` |
| `task{1,2}_dryrun.txt/.json`, `task{1,2}_broadcast.txt/.json` | spend `--evidence` |
| `task{1,2}_spend_tx.json` | `collect_evidence.py --spend1/--spend2` |
| `SUMMARY.md` | `collect_evidence.py` (bảng kết quả cho báo cáo) |
| `task{1,2}_console.png`, `task{1,2}_explorer.png`, `windows_selftest.png` | chụp tay |
