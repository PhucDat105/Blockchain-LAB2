# Tóm tắt minh chứng – sinh tự động bởi `collect_evidence.py`

Thời điểm: 2026-12-04T15:46:37+00:00 · API: `https://mempool.space/testnet4/api`

| Mục | Task 1 – P2PKH | Task 2 – Multisig 2-of-2 |
|---|---|---|
| OS / Python | Linux 7.0.0-44-generic / Python 3.12.3 | Linux 7.0.0-44-generic / Python 3.12.3 |
| Commit code | `306664e` | `306664e` |
| selftest | 14/14 ✔ | 14/14 ✔ |
| stack_trace_demo | ✔ | ✔ |
| Lock TXID : vout (UTXO đầu vào) | — | — |
| Giá trị UTXO đầu vào (sat) | — | — |
| Địa chỉ gửi | — | — |
| Spend TXID | — | — |
| Output người nhận | — | — |
| Output tiền thừa | — | — |
| Fee (sat) | — | — |
| Size (byte) / weight | — | — |
| Block height / time | — | — |
| Đối soát tự động | — | — |
| Ảnh console / explorer | **thiếu** / **thiếu** | **thiếu** / **thiếu** |

## UTXO đang có tại địa chỉ nguồn
- task1: `09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59:1 (152233 sat, confirmed)`
- task2: `6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba:1 (218098 sat, confirmed)`

## Giao dịch lock (tạo ra UTXO được chi)
- task1: `09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59` · block 164355 · vout 1 = 152233 sat · https://mempool.space/testnet4/tx/09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59
- task2: `6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba` · block 164451 · vout 1 = 218098 sat · https://mempool.space/testnet4/tx/6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba

## Quét lộ khóa
Sạch – không thấy WIF / private key.

## Còn thiếu
- `task1_dryrun.txt`
- `task2_dryrun.txt`
- `task1_broadcast.txt`
- `task2_broadcast.txt`
- `task1_spend_tx.json`
- `task2_spend_tx.json`
- `task1_console.png`
- `task2_console.png`
- `task1_explorer.png`
- `task2_explorer.png`
