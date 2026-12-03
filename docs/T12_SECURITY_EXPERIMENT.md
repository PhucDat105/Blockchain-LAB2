# T12 — Kết quả thực nghiệm Bitcoin Script

Khánh thực hiện trên nhánh `feat/khanh-security`, với mã kiểm thử tại commit `39dfef0`. Thí nghiệm dùng tham số Testnet, khóa mẫu và outpoint giả lập. Kết quả thể hiện việc xác minh từng input bằng `VerifyScript` của python-bitcoinlib với cờ `SCRIPT_VERIFY_P2SH`. Minh chứng broadcast và xác nhận giao dịch trên Testnet thuộc T13/T14.

## Kết quả quan sát

| Kịch bản | Kỳ vọng | Service + core thật | Service + mock core | CLI mặc định | CLI mock |
|---|---|---|---|---|---|
| P2PKH hợp lệ | Chấp nhận | Chấp nhận | Chấp nhận | N/A | N/A |
| P2SH 2-of-2 hợp lệ | Chấp nhận | Chấp nhận | Chấp nhận | N/A | N/A |
| P2PKH sai chữ ký | Từ chối | Từ chối | Từ chối | Từ chối | Từ chối |
| P2PKH sai hash public key | Từ chối | Từ chối | Từ chối | Từ chối | Từ chối |
| P2SH thiếu chữ ký | Từ chối | Từ chối | Từ chối | Từ chối | Từ chối |
| P2SH sai hash redeem script | Từ chối | Từ chối | Từ chối | Từ chối | Từ chối |

Hai cột service chạy cùng `SecurityScenarioService` với hai triển khai core. Cả hai core dùng cùng engine xác minh. CLI mặc định gọi service tích hợp, còn CLI mock gọi `MockSecurityScenarioService`. CLI chỉ xuất bốn ca âm. Các lần ký độc lập có thể tạo chữ ký khác nhau. Trường `matches_mock` đối chiếu tên ca, kết quả xác minh, loại lỗi, locking script và redeem script. [Ma trận sáu ca](evidence/t12_security_results.json) · [JSON CLI mặc định](evidence/t12_cli_security_audit.json)

## Diễn giải stack và lỗi

- **Đối chứng P2PKH.** Script mở khóa đặt chữ ký và public key Alice lên stack. `OP_DUP OP_HASH160` băm bản sao public key. `OP_EQUALVERIFY` so với hash đã khóa rồi lấy hai hash khỏi stack. `OP_CHECKSIG` dùng chữ ký và public key còn lại để xác minh giao dịch, cho kết quả đúng.
- **Đối chứng P2SH.** Script mở khóa đặt lần lượt dummy, hai chữ ký và redeem script lên stack. Locking script xác nhận hash của redeem script. Engine sau đó thực thi redeem script trên stack chứa dummy và hai chữ ký. `OP_CHECKMULTISIG` kiểm tra đủ hai chữ ký theo thứ tự hai public key, tiêu thụ dummy và trả về đúng.
- **Sai chữ ký.** Mallory ký cùng sighash của Alice. Public key Alice vẫn vượt qua bước so hash. `OP_CHECKSIG` trả về sai, dẫn đến `VerifyScriptError: scriptPubKey returned false`.
- **Sai public key.** Chữ ký Alice được giữ nguyên. Public key Mallory có hash khác giá trị đã khóa. Engine dừng ở `OP_EQUALVERIFY` với `VerifyOpFailedError`, trước bước kiểm tra chữ ký.
- **Thiếu chữ ký.** Hash redeem script vẫn khớp. Khi redeem script yêu cầu hai chữ ký, stack chỉ còn một chữ ký và dummy. Engine báo `ArgumentsInvalidError: EvalScript: OP_CHECKMULTISIG args invalid: missing dummy value` khi kiểm tra số phần tử cần cho opcode.
- **Sai redeem script.** Hai chữ ký gốc được giữ nguyên. Hash của redeem script thay thế khác hash trong locking script. `OP_EQUAL` trả về sai, dẫn đến `VerifyScriptError: scriptPubKey returned false` trước khi redeem script được thực thi.

Ca sai chữ ký và ca sai redeem script cho cùng thông báo cuối. Có thể xác định nguyên nhân nhờ dữ liệu thay đổi so với đối chứng và thứ tự các opcode. Với P2SH, hash ràng buộc nội dung điều kiện chi tiêu, còn hai chữ ký chứng minh điều kiện đó đã được đáp ứng.

## Tái lập

Từ thư mục gốc, sau khi cài dependencies, chạy:

```sh
python -m pytest tests/test_contracts_and_mocks.py tests/security -v --tb=short
BITCOIN_NETWORK=testnet USE_MOCK_SERVICES=false python -m src.cli.main security-audit
BITCOIN_NETWORK=testnet USE_MOCK_SERVICES=false python -m src.cli.main --mock security-audit
python -m pytest -q -rs
```

Bộ contract và security đạt **23 passed**, gồm các test dựng giao dịch qua `P2PKHService` và `MultisigService`. Toàn repo đạt **102 passed, 1 skipped**. Ca skip là bài E2E dành cho T15. [Log pytest](evidence/t12_pytest_output.log)
