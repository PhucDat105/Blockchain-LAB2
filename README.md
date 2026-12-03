# LAB 02 – Understanding Bitcoin's Scripting Language

## 1. Cài đặt môi trường nhanh (Windows / macOS / Linux)

```bash
# 1. Tạo và kích hoạt môi trường ảo Python (>= 3.10)
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 2. Cài đặt dependencies
pip install -r requirements.txt

# 3. Tạo file cấu hình môi trường cục bộ
cp .env.example .env
```
---

## 2. Kiểm tra môi trường & Chạy kiểm thử Hợp đồng / Mock

```bash
# Kiểm tra nhanh cấu hình mạng Bitcoin Testnet & Service Container ở chế độ Mock
python -m src.cli.main --mock --check-env

# Chạy bộ kiểm thử xác minh
pytest
```

## 3. Kiểm thử giao dịch trên Bitcoin Testnet4

### 3.1 Cấu hình chung

- Nếu chưa có `.env`, tạo từ `.env.example`. Nếu đã có `.env`, không ghi đè file; đặt các giá trị:

```dotenv
BITCOIN_NETWORK=testnet4
USE_MOCK_SERVICES=false
```

- Trên Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m src.cli.main --check-env
```

- Kết quả cần có `"network": "testnet4"` và `"mode": "testnet4"`. Không thêm `--mock` khi kiểm thử trên mạng thật.


### 3.2 Task 1 — P2PKH, chuyển từ Alice sang Bob

#### Tạo ví và nạp tiền

- Chạy lệnh hai lần: lần đầu tạo Alice (sender), lần hai tạo Bob (receiver).

```powershell
python -m src.cli.main p2pkh-keygen
python -m src.cli.main p2pkh-keygen
```

- Lưu cục bộ `private_key_wif` và `address` tương ứng. Nạp tBTC4 từ faucet hỗ trợ Testnet4 vào địa chỉ Sender (Alice); Receiver (Bob) cần có địa chỉ Testnet4
để nhận. Có thể kiểm tra hai địa chỉ trên explorer:

```text
https://mempool.space/testnet4/address/<ALICE_ADDRESS>
https://mempool.space/testnet4/address/<BOB_ADDRESS>
```

- Đợi UTXO xuất hiện trên Testnet4 API.

#### Thủ công — ký thử rồi broadcast

- Lệnh đầu tiên truy vấn UTXO qua API Testnet4 rồi ký và
xác minh cục bộ; **không broadcast**:

```powershell
$wifSecure = Read-Host "Alice WIF" -AsSecureString # nhập private_key_wif (Sender)
$wif = [System.Net.NetworkCredential]::new("", $wifSecure).Password
$receiver = "<BOB_ADDRESS>" # thay BOB_ADDRESS bằng address của Receiver, giữ nguyên ""
python -m src.cli.main p2pkh-spend --private-key-wif $wif --destination-address $receiver --amount-satoshis 10000 # thay bằng số tiền muốn gửi
```

- Nếu kết quả hợp lệ, chạy lại với `--broadcast` để gửi giao dịch:

```powershell
python -m src.cli.main p2pkh-spend --private-key-wif $wif --destination-address $receiver --amount-satoshis 10000 --broadcast
Remove-Variable wif, wifSecure
```

- `10000` là số satoshi nhận; phí được tính riêng. Tra TXID tại
`https://mempool.space/testnet4/tx/<TXID>`.

#### Tự động — broadcast bằng script

```powershell
python run_task1_testnet4.py
```

- Script hỏi private_key_wif của Sender (nhập ẩn), địa chỉ của Receiver và số satoshi; tự lấy UTXO, ký, xác minh rồi broadcast.
- Kiểm tra kỹ địa chỉ nhận và số tiền trước khi chạy; script không hỏi xác nhận broadcast.

### 3.3 Task 2 — P2SH Multisig 2-of-2

#### Tạo ví và nạp tiền

```powershell
python -m src.cli.main multisig-gen
```

- Lưu cục bộ `key1.private_key_wif`, `key2.private_key_wif`, `redeem_script_hex` và `p2sh_address`.
Nạp tBTC4 vào `p2sh_address`, rồi đợi UTXO xuất hiện trên Testnet4 API. Kiểm tra địa chỉ trên explorer:

```text
https://mempool.space/testnet4/address/<P2SH_ADDRESS>
```

- Không chia sẻ WIF, ghi vào Git hoặc đưa vào log/ảnh chụp công khai.

#### Thủ công — ký thử rồi broadcast

- Nhập signer WIF bằng prompt ẩn. Dùng đúng redeem script của ví vừa tạo và địa chỉ Bob trên Testnet4.
Lệnh đầu tiên truy vấn UTXO qua API Testnet4 rồi ký và xác minh cục bộ; nó **không broadcast**:

```powershell
$wif1Secure = Read-Host "WIF signer 1" -AsSecureString
$wif2Secure = Read-Host "WIF signer 2" -AsSecureString
$wif1 = [System.Net.NetworkCredential]::new("", $wif1Secure).Password
$wif2 = [System.Net.NetworkCredential]::new("", $wif2Secure).Password
$redeemScript = "<REDEEM_SCRIPT_HEX>"
$receiver = "<BOB_ADDRESS>"
python -m src.cli.main multisig-spend --private-key1-wif $wif1 --private-key2-wif $wif2 --redeem-script-hex $redeemScript --destination-address $receiver --amount-satoshis 10000
```

- Nếu kết quả hợp lệ, chạy lại với `--broadcast`:

```powershell
python -m src.cli.main multisig-spend --private-key1-wif $wif1 --private-key2-wif $wif2 --redeem-script-hex $redeemScript --destination-address $receiver --amount-satoshis 10000 --broadcast
Remove-Variable wif1, wif2, wif1Secure, wif2Secure
```

#### Tự động — broadcast bằng script

```powershell
python run_task2_testnet4.py
```

- Script hỏi WIF signer 1, WIF signer 2 (cả hai nhập ẩn), địa chỉ của Receiver và số satoshi; tự động dựng redeem script,
lấy UTXO, ký, xác minh rồi broadcast. Nhập hai WIF đúng thứ tự `key1`, `key2` để địa chỉ suy ra trùng với
ví đã nạp. Script không hỏi xác nhận broadcast.

=> Với cả hai task, WIF vẫn được truyền tạm thời cho tiến trình CLI/script trên máy local; chỉ chạy trên máy đáng tin cậy.
tBTC4 chỉ dùng thử nghiệm, không có giá trị tiền thật.

## 4. Cấu trúc thư mục dự án (`<Code>`)

```text
Code/
├── .env.example                     # Mẫu cấu hình mạng Bitcoin Testnet & API
├── pyproject.toml                   # Cấu hình Python package & Pytest
├── requirements.txt                 # Danh sách thư viện phụ thuộc
├── docs/
│   ├── ARCHITECTURE_AND_CONTRACTS.md # Đặc tả kiến trúc, Git branch & Interface Contract (T01, T02)
│   └── evidence/                    # Lưu TXID, log thực nghiệm Testnet & Security (T12, T13, T14)
├── src/
│   ├── config.py                    # [T01 - Đạt] Cấu hình Bitcoin Testnet & biến môi trường
│   ├── exceptions.py                # [T02 - Đạt] Hệ thống Custom Exceptions dùng chung
│   ├── models.py                    # [T02 - Đạt] Data Contracts / DTOs chuẩn hóa
│   ├── interfaces.py                # [T02 - Đạt] Interfaces (ICoreBitcoinService, IP2PKHService...)
│   ├── mocks.py                     # [T02 - Đạt] Bộ Mocks/Stubs chạy độc lập không cần mạng thật
│   ├── core/                        # [T03 - Đạt] Bitcoin Core Utilities & OpenSSL compat
│   ├── p2pkh/                       # [T04 - Nguyên] Module P2PKH (Task 1)
│   ├── multisig/                    # [T05 - Huy] Module 2-of-2 Multisig P2SH (Task 2)
│   ├── cli/                         # [T06 - Ngân] Application Entry Point & điều phối CLI
│   └── security/                    # [T07 - Khánh] Kịch bản kiểm thử bảo mật Bitcoin Script
└── tests/
    ├── conftest.py                  # Pytest fixtures dùng chung
    ├── test_contracts_and_mocks.py  # Kiểm thử xác minh T01 & T02
    ├── unit/                        # Unit tests riêng cho T08 (Đạt), T09 (Nguyên), T10 (Huy)
    ├── security/                    # Security tests cho T07, T12 (Khánh)
    └── e2e/                         # End-to-End tests cho T15 (Ngân)
```
