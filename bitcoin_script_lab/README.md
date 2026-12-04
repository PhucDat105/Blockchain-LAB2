# Lab: Bitcoin Script (testnet) – P2PKH và Multisig 2-of-2

Thư viện: `python-bitcoinlib` (đề dùng `from bitcoin import *`, `bitcoin.wallet`).
Mạng: **testnet** (đã gọi `SelectParams("testnet")` trong `common.py`).

## Cài đặt
```
pip install -r requirements.txt
```

## Kiểm thử offline (không cần mạng/faucet)
```
python selftest.py          # 10 test: đúng + các trường hợp script bị từ chối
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
- `--amount <sat>`: chỉ gửi một phần, tiền thừa quay về địa chỉ nguồn (mặc định gửi hết trừ phí).
- `--txid --vout --value`: chỉ định UTXO thủ công (không cần gọi API khi dựng giao dịch).
- `--fee-rate <sat/vB>`: tự đặt mức phí. `--min-conf 0`: chấp nhận UTXO chưa xác nhận.
- Biến môi trường `ESPLORA_API`: đổi API (mặc định `https://blockstream.info/testnet/api`,
  có thể dùng `https://mempool.space/testnet/api`).
- Nếu không broadcast được qua script, dán raw hex vào trang "Broadcast transaction" của block explorer testnet.

## Cấu trúc
| File | Vai trò |
|---|---|
| `common.py` | Tiện ích: ký P2PKH/multisig, dựng tx, tính phí, gọi API, lưu ví |
| `task1_p2pkh_generate.py` / `task1_p2pkh_spend.py` | Task 1 |
| `task2_multisig_generate.py` / `task2_multisig_spend.py` | Task 2 |
| `selftest.py`, `stack_trace_demo.py` | Kiểm thử offline, minh họa stack |

## Lưu ý
- `task*_wallet.json` chứa **private key (WIF)** – chỉ dùng cho testnet, đừng nộp kèm/commit.
- Không dùng các khóa này cho mainnet.
