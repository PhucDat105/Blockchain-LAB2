# T19 — System Workflow và E2E Testing

## 1. System workflow

```mermaid
flowchart TD
    U["Người dùng / E2E test"] --> CLI["CLI: src.cli.main"]
    CLI --> CFG["Đọc cấu hình và phân tích command"]
    CFG --> MOCK{"Mock được bật?"}

    MOCK -- "Có: --mock hoặc USE_MOCK_SERVICES=true" --> MS["Mock service container"]
    MS --> MC["MockCoreBitcoinService"]
    MC --> MP["Mock P2PKH / Multisig / Security services"]
    MP --> ROUTER

    MOCK -- "Không" --> RS["Real service container"]
    RS --> BC["BitcoinCoreService"]
    BC --> RP["P2PKH / Multisig / Security services"]
    RP --> ROUTER

    ROUTER{"Command"} --> KEY["Key generation / lock-info"]
    ROUTER --> P2["P2PKH spend"]
    ROUTER --> M2["2-of-2 P2SH Multisig spend"]
    ROUTER --> SEC["Security audit"]

    KEY --> OUT["Kết quả JSON"]
    P2 --> UTXO["Lấy và chọn UTXO"]
    M2 --> UTXO
    UTXO --> SIGN["Dựng transaction, ký và VerifyScript"]
    SIGN --> BROADCAST{"Có --broadcast?"}
    BROADCAST -- "Không" --> OUT
    BROADCAST -- "Có, mock" --> SIM["Giả lập broadcast; không gọi mạng"]
    BROADCAST -- "Có, real" --> NET["Broadcast qua Testnet REST API"]
    SIM --> OUT
    NET --> OUT
    SEC --> VERIFY["Chạy các kịch bản kiểm tra Bitcoin Script"]
    VERIFY --> OUT
```

Trong E2E suite, CLI được gọi với `--mock`: các luồng keygen, ký, kiểm tra script và broadcast giả lập
được kiểm tra mà không gửi giao dịch hoặc dùng tBTC4. Khi chạy chế độ thật, service lấy UTXO và chỉ gửi
giao dịch lên Testnet nếu có `--broadcast`.

## 2. Kết quả E2E Testing

### Cách chạy

Từ thư mục gốc repository trên Windows:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_workflow.py
```

### Kết quả ghi nhận

Chạy ngày **2026-12-03** với Python 3.12.10 và pytest 9.2.0:
E2E suite: **5 passed** (0.76 giây). Toàn bộ test suite: **105 passed** (4.01 giây).

| E2E test | Nội dung kiểm thử | Kết quả | Ghi chú |
| :--- | :--- | :---: | :--- |
| `test_p2pkh_keygen_and_lock_info` | Sinh ví P2PKH bằng mock; gọi `lock-info` và đối chiếu locking script | **PASSED** | Địa chỉ Testnet và script đầu ra hợp lệ, script lấy từ `lock-info` khớp kết quả keygen |
| `test_p2pkh_spend_builds_transaction_and_broadcast_is_opt_in` | Ký giao dịch P2PKH; kiểm tra không broadcast mặc định và broadcast giả lập khi có cờ | **PASSED** | Chế độ ký-only trả `broadcast: null`; có `--broadcast` trả `success: true`, `is_mock: true` |
| `test_multisig_generation_and_spend` | Sinh ví 2-of-2 P2SH và dựng giao dịch chi tiêu | **PASSED** | CLI nhận `multisig-spend`, tạo giao dịch P2SH 2-of-2 và không broadcast khi thiếu cờ |
| `test_cli_rejects_incomplete_manual_utxo` | Truyền bộ thông tin UTXO thủ công không đầy đủ | **PASSED** | CLI trả lỗi và exit code `1` như mong đợi |
| `test_full_e2e_workflow` | Chạy liên tiếp check-env, P2PKH keygen/lock-info/spend, Multisig keygen/lock-info/spend và security audit | **PASSED** | Bao phủ cả ký-only và broadcast giả lập; tất cả lệnh dùng `--mock`, không phát giao dịch thật |

Lỗi tên subcommand Multisig đã được sửa thành `multisig-spend`; cả kiểm thử E2E và `multisig-spend --help`
đều xác nhận command hoạt động. Luồng tích hợp đầy đủ chạy bằng mock, không phải giao dịch trên mạng Testnet thật.
