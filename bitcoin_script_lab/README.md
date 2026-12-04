# Lab: Bitcoin Script (Testnet4) – P2PKH và Multisig 2-of-2

Thư viện: `python-bitcoinlib` (đề dùng `from bitcoin import *`, `bitcoin.wallet`).
Mạng: **Bitcoin Testnet4 (BIP94)**, API mặc định `https://mempool.space/testnet4/api`.
`SelectParams("testnet")` vẫn đúng vì Testnet4 dùng chung tiền tố địa chỉ (`m`/`n`, `2`) và WIF với testnet3.

## Cài đặt
```
pip install -r requirements.txt
```

## Kiểm thử offline (không cần mạng/faucet)
```
python selftest.py          # 14 test: 10 ca script (đúng + bị từ chối) + 4 ca bộ dựng tx nhiều UTXO
python stack_trace_demo.py  # in từng bước stack của P2PKH và P2SH multisig
```

## Task 1 – P2PKH
```
python task1_p2pkh_generate.py                 # tạo khóa + địa chỉ, lưu task1_wallet.json
# -> xin testnet BTC từ faucet về địa chỉ in ra, chờ xác nhận (>= 1 confirmation)
python task1_p2pkh_spend.py --to <địa_chỉ_nhận>               # dry-run: dựng, ký, xác thực cục bộ
python task1_p2pkh_spend.py --to <địa_chỉ_nhận> --broadcast   # phát lên mạng
```

## Task 2 – Multisig 2-of-2 (P2SH)
```
python task2_multisig_generate.py              # tạo 2 khóa + redeem script + địa chỉ P2SH
# (nếu đề cấp sẵn public key: python task2_multisig_generate.py --pubkeys <hex1> <hex2>)
# -> xin testnet BTC từ faucet về địa chỉ multisig
python task2_multisig_spend.py --to <địa_chỉ_nhận>
python task2_multisig_spend.py --to <địa_chỉ_nhận> --broadcast
```

## Tùy chọn hữu ích
- `--amount <sat>`: chỉ gửi một phần, tiền thừa quay về địa chỉ nguồn (mặc định gửi hết mọi UTXO trừ phí).
  Nếu một UTXO không đủ, code tự gộp nhiều UTXO (chọn lớn trước) và ký từng input.
- `--txid --vout --value`: chỉ định UTXO thủ công (không cần gọi API khi dựng giao dịch).
- `--fee-rate <sat/vB>`: tự đặt mức phí, giới hạn 1–500. `--min-conf 0`: chấp nhận UTXO chưa xác nhận.
- Biến môi trường `ESPLORA_API`: đổi API. Code **từ chối** endpoint không phải Testnet4
  (ví dụ `.../testnet/api` là testnet3); đặt `ALLOW_NON_TESTNET4=1` nếu cố ý dùng mạng khác.
- Mặc định chỉ kết nối IPv4 (tránh treo trên mạng không có IPv6); đặt `USE_IPV6=1` để bật IPv6.
- Lỗi mạng / 429 / 5xx được thử lại 3 lần.
- Nếu không broadcast được qua script, dán raw hex vào trang "Broadcast transaction" của mempool.space/testnet4.

## Minh chứng cho báo cáo
Xem `RUNBOOK.md`. Tóm tắt:
```
python collect_evidence.py                                  # offline + UTXO + lock tx -> evidence/
python task1_p2pkh_spend.py ... --evidence [--broadcast]    # tự ghi evidence/task1_<dryrun|broadcast>.txt/.json
python collect_evidence.py --spend1 <TXID> --spend2 <TXID>  # tải tx on-chain, đối soát, sinh evidence/SUMMARY.md
python collect_evidence.py --scan-only                      # quét lộ WIF trước khi nộp
```

## Windows
`common.py` tự tìm `libcrypto*.dll` đi kèm Python khi `ctypes.util.find_library('ssl')` trả về `None`
(lỗi `TypeError ... LoadLibrary` khi import `bitcoin.wallet`). Không cần cài OpenSSL riêng.

## Dùng lại khóa cũ (báo cáo v02)
```
python make_wallets.py      # nhập ẩn 3 WIF, kiểm tra khớp địa chỉ rồi mới ghi task*_wallet.json
```

## Cấu trúc
| File | Vai trò |
|---|---|
| `common.py` | Tiện ích: ký P2PKH/multisig, dựng tx, tính phí, gọi API, lưu ví |
| `task1_p2pkh_generate.py` / `task1_p2pkh_spend.py` | Task 1 |
| `task2_multisig_generate.py` / `task2_multisig_spend.py` | Task 2 |
| `selftest.py`, `stack_trace_demo.py` | Kiểm thử offline, minh họa stack |
| `make_wallets.py` | Tạo file ví từ WIF cũ (nhập ẩn) |
| `collect_evidence.py`, `RUNBOOK.md` | Thu thập / đối soát minh chứng, quy trình kiểm chứng |

## Lưu ý
- `task*_wallet.json` chứa **private key (WIF)** – chỉ dùng cho testnet, đừng nộp kèm/commit.
- Không dùng các khóa này cho mainnet.
