# HANDOFF – `bitcoin_script_lab` (bản thu gọn cho báo cáo v03)

- **Branch:** `feat/khanh-bitcoin-script-lab` (tách từ `main` @ `ae5b45c`)
- **Commit:**
  - `50d0360` – thêm code gốc từ `bitcoin_script_lab.zip`, chưa sửa
  - `9ba7bf0` – sửa lỗi + cải tiến (chi tiết bên dưới)
- **Trạng thái:** đã kiểm chứng offline + đọc dữ liệu Testnet4. **Chưa broadcast** – Bước 4–7 của runbook cần người giữ WIF chạy.
- **Môi trường kiểm chứng:** Ubuntu 24.04.4 LTS, Python 3.12.3. Chưa thử trên Windows (Bước 8).

---

## 1. Kết quả chạy runbook trên code GỐC (commit `50d0360`)

| Bước | Kết quả |
|---|---|
| 1 – Cài đặt | ĐẠT |
| 2 – `py_compile`, `stack_trace_demo.py` | ĐẠT |
| 2 – `selftest.py` | **KHÔNG ĐẠT**: 10/10 PASS nhưng ca 2 ra `OP_EQUALVERIFY failed` thay vì `scriptPubKey returned false` |
| 3 – Cấu hình mạng | **Sẽ KHÔNG ĐẠT**: `API_BASE` mặc định `blockstream.info/testnet/api` = testnet3 |

### Lỗi 1 – code test sai (`selftest.py`, ca 2)
`sign_p2pkh(tx, 0, other, spk)` đưa vào **pubkey của kẻ gian** → script dừng ở `OP_EQUALVERIFY`, không bao giờ tới `OP_CHECKSIG`. Ca 2 trùng ca 3, và kịch bản “ký bằng khóa khác nhưng dùng đúng pubkey của chủ” (luận điểm chính của T20) không được test. Ý định test và kỳ vọng runbook đều đúng; chỉ code test sai.

### Lỗi 2 – code chính sai mạng (`common.py`)
API mặc định trỏ testnet3 trong khi bài làm dùng Testnet4 (đúng cảnh báo trong T17 §5.1). Không sửa thì tra UTXO và broadcast nhầm chuỗi.

### Lỗi 3 – phát hiện khi chạy: treo trên máy không có IPv6
`mempool.space` trả 16 địa chỉ, IPv6 trước. `requests` (khác `curl`) thử tuần tự từng địa chỉ IPv6 → treo hàng phút. Tái hiện: `curl -6 https://mempool.space/` timeout, còn ép IPv4 thì request mất 0,1 s.

---

## 2. Thay đổi trong commit `9ba7bf0`

| File | Thay đổi | Lấy ý tưởng từ `main` |
|---|---|---|
| `common.py` | API mặc định `https://mempool.space/testnet4/api`; từ chối endpoint không phải Testnet4 (bỏ qua bằng `ALLOW_NON_TESTNET4=1`) | `src/config.py` guard lệch mạng |
| `common.py` | Mặc định chỉ IPv4 (`USE_IPV6=1` để bật lại); timeout `(10, 30)`; thử lại 3 lần khi lỗi mạng / 429 / 5xx | API fallback của `bitcoin_service.py` |
| `common.py` | Tự tìm `libcrypto*.dll` (Windows) / Homebrew OpenSSL (macOS) trước khi import bitcoinlib | `src/core/compat.py` (chỉ phần libcrypto; bitcoinlib 0.12 đã có ripemd160 thuần Python) |
| `common.py` | Gộp nhiều UTXO, lớn trước; ký + `VerifyScript` **từng input**; phí trả về = tổng in − tổng out | `select_utxos` largest-first |
| `common.py` | Giới hạn fee-rate 1–500 sat/vB; so txid node trả về với txid dự kiến sau broadcast | Kiểm tra đầu vào chặt |
| `task*_spend.py` | Dùng API nhiều UTXO; thay `assert` bằng thông báo lỗi; chặn 2 WIF trùng nhau (multisig) | — |
| `selftest.py` | Sửa ca 2 (khóa lạ + pubkey đúng → `OP_CHECKSIG` false); thêm 4 ca builder | — |
| `make_wallets.py` | Mới: tạo file ví từ WIF cũ, nhập ẩn, kiểm tra địa chỉ, không ghi đè nếu thiếu `--force` | — |
| `README.md` | Ghi rõ Testnet4, các biến môi trường, ghi chú Windows | — |

Giữ nguyên điểm mạnh của bản mới: code phẳng (~870 dòng, 2 thư viện phụ thuộc), WIF nằm trong file ví đã `.gitignore` (không truyền qua tham số dòng lệnh như `main`), `stack_trace_demo.py`, cờ `STANDARD_FLAGS` giống node thật.

---

## 3. Kết quả kiểm chứng sau sửa

```
python selftest.py            -> Kết quả: 14/14 test đúng như mong đợi.
  ca 2: P2PKH: người khác ký, dùng đúng pubkey của chủ (CHECKSIG) -> scriptPubKey returned false
  builder: 1 input 456 sat/226 B | 2 input P2PKH 756 sat/374 B | 2 input multisig 1194 sat/593 B | thiếu tiền -> báo lỗi
python stack_trace_demo.py    -> P2PKH => True; hash(redeemScript) khớp scriptHash: True; multisig => True
common.API_BASE               -> https://mempool.space/testnet4/api
common.explorer_url('TXID')   -> https://mempool.space/testnet4/tx/TXID
UTXO n3f5LjQ6…uc3 (P2PKH)     -> 09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59:1  152233 sat
UTXO 2N73L8xq…Jz5 (P2SH)      -> 6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba:1  218098 sat
ESPLORA_API=…/testnet/api     -> bị từ chối, exit 1
```

Dry-run bằng **ví tạm sinh ngẫu nhiên** (không phải ví thật, không broadcast), `--amount 100000 --fee-rate 2`:

| | Phí | Kích thước | Khoảng runbook |
|---|---|---|---|
| Task 1 – P2PKH, UTXO 152233 | 454 sat | 225 B | 452–460 / 224–226 ✔ |
| Task 2 – Multisig, UTXO 218098 | 676 sat | 335 B | 668–678 / 333–336 ✔ |

Ca lỗi: ví rỗng → hướng dẫn faucet; `--fee-rate 0.5` → từ chối; gửi quá số dư → `Không đủ tiền`.

---

## 4. Minh chứng (commit sau `370254e`)

- Spend có cờ `--evidence`: tự ghi `evidence/task*_<dryrun|broadcast>.txt` (UTF-8, kèm stderr, che `--wif`) và `.json` (txid, input, output, phí, raw hex; lưu **trước** khi broadcast để lỗi vẫn còn raw hex).
- `collect_evidence.py`: chạy selftest/stack trace, tải UTXO + lock tx + spend tx, suy lock TXID từ vin, đối soát 6 điều kiện, quét WIF (regex WIF testnet + so với WIF thật trong ví), sinh `evidence/SUMMARY.md` = bảng “Mẫu kết quả”.
- stdout tự chuyển UTF-8 → không cần `$env:PYTHONUTF8` trên Windows; tránh lỗi UTF-16 của `tee` trong PowerShell 5.
- Quy trình đầy đủ: **`RUNBOOK.md`** (thay runbook v1).
- Đã thu sẵn trong `evidence/`: `env.txt`, `selftest_output.txt`, `stack_trace_output.txt`, `task{1,2}_utxo_now.json`, `task{1,2}_lock_tx.json`, `SUMMARY.md`.
- Còn thiếu (cần WIF / chụp tay): dry-run, broadcast, spend tx, 4 ảnh.

## 4b. Thay đổi so với runbook v1

- Bước 2: `selftest.py` in **14** dòng `[PASS]`, dòng cuối `Kết quả: 14/14 test đúng như mong đợi.` Ca 2 đổi tên thành `P2PKH: người khác ký, dùng đúng pubkey của chủ (CHECKSIG)`.
- Bước 4: `make_wallets.py` đã có sẵn trong repo, không cần tạo tay.
- Bước 5: output thêm dòng `[+] Tìm thấy N UTXO, tổng X sat` và đuôi `| 1 input, 2 output` ở dòng phí. Nếu ví có nhiều UTXO nhỏ, có thể dùng >1 input (phí/kích thước khi đó lớn hơn khoảng trong runbook – vẫn hợp lệ, ghi lại).

---

## 5. Việc còn lại

| # | Việc | Người làm |
|---|---|---|
| 1 | Review code trên branch này (checklist mục 6) | Team coding |
| 2 | `RUNBOOK.md` Bước 4: `python make_wallets.py` (nhập ẩn 3 WIF) | Người giữ khóa |
| 3 | Bước 5–6: dry-run rồi `--broadcast`, cả hai kèm `--evidence`; chụp console | Người giữ khóa |
| 4 | Bước 7: `python collect_evidence.py --spend1 … --spend2 …`; chụp explorer | Người giữ khóa |
| 5 | Bước 8: Windows, `python collect_evidence.py --offline` → 14/14 | Ai có máy Windows |
| 6 | Chép bảng trong `evidence/SUMMARY.md` vào báo cáo v03 | Người viết báo cáo |

---

## 6. Checklist cho người review

- [ ] `python selftest.py` → 14/14 trên máy mình.
- [ ] Đọc `common.build_signed_tx`: vòng lặp phí hội tụ, phí ≥ kích thước × fee-rate, phí trả về = in − out.
- [ ] `sign_fn(tx, i)` ký đúng input `i`; với P2SH ký trên redeem script.
- [ ] Không có chỗ nào in / log WIF (trừ `task*_generate.py` in khóa **mới** sinh, như bản gốc).
- [ ] `task1_wallet.json`, `task2_wallet.json`, `.venv/` không bị commit.
- [ ] Đồng ý mặc định IPv4-only (có `USE_IPV6=1` để tắt).
- [ ] Dry-run bằng ví tạm, trong thư mục riêng để không đè ví thật:
  ```bash
  mkdir /tmp/t && cd /tmp/t && export PYTHONPATH=<đường_dẫn>/bitcoin_script_lab
  python $PYTHONPATH/task1_p2pkh_generate.py
  python $PYTHONPATH/task1_p2pkh_spend.py --to n2E54yXeJu6KYWVGg19vKff7RZ97FNwnR7 --amount 100000 --fee-rate 2 \
      --txid 09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59 --vout 1 --value 152233
  ```
