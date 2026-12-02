# Kế hoạch hoàn thành T07 — Security Test Development

**Phụ trách:** Khánh · **Giai đoạn:** Stage 1 – Development · **Mốc:** 29/11

## Mục tiêu và liên hệ với đề Lab 02

Xác minh offline rằng Bitcoin Script chấp nhận hai giao dịch đối chứng hợp lệ và từ chối bốn biến thể có dữ liệu mở khóa sai. Đây là phạm vi T07 do nhóm phân công.

- **§4.3–4.4, P2PKH** yêu cầu khóa và chi tiêu thành công trên Testnet. Hai ca P2PKH kiểm tra điều kiện xác minh chữ ký và khớp hash public key.
- **§5.3–5.4, P2SH multisig 2-of-2** yêu cầu khóa và chi tiêu thành công trên Testnet. Hai ca multisig kiểm tra yêu cầu đủ chữ ký và khớp hash redeem script.
- **§6.1–6.3, Analysis and Reflection** yêu cầu phân tích bảo mật, ứng dụng, ưu điểm và giới hạn của Bitcoin Script. T07 cung cấp kết quả để tái sử dụng ở T12 và T20. Minh chứng khóa và chi tiêu thành công trên Testnet thuộc T13 và T14.

Nguồn đề bài: `Lab 02-4.pdf`, trang 3–6. Xem thêm [phân công và hợp đồng giao tiếp](ARCHITECTURE_AND_CONTRACTS.md#checklist-hoàn-thành-t07--khánh--2911).

## Các bước triển khai

1. **Chuẩn bị môi trường trên nhánh `feat/khanh-security`.** Cài dependencies theo [README](../README.md). Dùng cấu hình Testnet của T01 và các contract, fixture, mock của T02. `MockCoreBitcoinService.verify_input_script` gọi `VerifyScript` thật với cờ `SCRIPT_VERIFY_P2SH`, nên có thể chạy toàn bộ T07 offline.
2. **Dựng hai giao dịch đối chứng.** Dùng khóa mẫu và UTXO giả lập. Tạo một giao dịch P2PKH với chữ ký và public key khớp locking script, cùng một giao dịch P2SH 2-of-2 có `OP_0`, hai chữ ký theo thứ tự khóa và redeem script gốc. Chạy xác minh cả hai và kiểm tra `is_valid is True` trước khi dùng chúng làm mẫu.
3. **Hoàn thiện bốn phương thức trong [`src/security/scenarios.py`](../src/security/scenarios.py).** Tạo biến thể độc lập cho từng ca. Giữ nguyên output đang chi tiêu, locking script, input index và các trường giao dịch ảnh hưởng đến chữ ký. Chỉ thay dữ liệu mở khóa nêu trong bảng. Gọi `verify_input_script` qua core được truyền vào service.

   | Phương thức | Dữ liệu thay đổi | Kết quả mong đợi |
   |---|---|---|
   | `test_wrong_signature_p2pkh` | Thay chữ ký bằng chữ ký đúng định dạng tạo từ khóa khác. Giữ public key gốc. | Public key vẫn khớp hash, nhưng kiểm tra chữ ký thất bại. |
   | `test_invalid_pubkey_p2pkh` | Thay public key bằng public key đúng định dạng từ cặp khóa khác. Giữ chữ ký gốc. | Kiểm tra hash public key thất bại. |
   | `test_missing_signature_multisig` | Bỏ một chữ ký. Giữ `OP_0`, chữ ký còn lại và redeem script gốc. | Redeem script vẫn khớp hash, nhưng điều kiện đủ hai chữ ký thất bại. |
   | `test_mismatched_redeem_script` | Thay redeem script bằng một script 2-of-2 khác. Giữ hai chữ ký gốc. | Kiểm tra hash redeem script thất bại. |

4. **Trả kết quả theo contract.** Đặt `scenario_name` theo tên phương thức bỏ tiền tố `test_`. Lấy `is_valid` và `error_reason` từ kết quả xác minh. Ghi `script_sig_hex`, `script_pubkey_hex` và `redeem_script_hex` cho hai ca P2SH. `run_all_scenarios()` trả đúng bốn kết quả ca âm.
5. **Thay test placeholder** trong [`tests/security/test_security.py`](../tests/security/test_security.py). Khởi tạo `SecurityScenarioService` với fixture `mock_core`. Test hai đối chứng, bốn ca âm và danh sách tên từ `run_all_scenarios()`. Kiểm tra `error_reason` có nội dung và tránh phụ thuộc vào câu chữ của thông báo lỗi thư viện.
6. **Chạy nghiệm thu và ghi lại kết quả.** Lưu lệnh chạy, thống kê pass/skip và kết quả từng ca để dùng lại ở T12 và T20. Khi T03–T05 sẵn sàng, đối chiếu với verifier và các service thật. Kiểm tra luồng CLI sau khi T06 có `security-audit`.

```bash
python -m pytest tests/test_contracts_and_mocks.py tests/security
```

## Checklist nghiệm thu T07

- [x] Bốn phương thức trong `SecurityScenarioService` gọi engine xác minh qua core và phản ánh kết quả engine trả về.
- [x] Giao dịch đối chứng P2PKH và P2SH 2-of-2 đều trả `is_valid=True`.
- [x] Bốn biến thể đều trả `is_valid=False` và có `error_reason`. Mỗi ca chỉ thay dữ liệu mở khóa được chỉ định trong bảng.
- [x] Kết quả có đúng tên và hex của các script đã đưa vào xác minh. Hai ca P2SH có `redeem_script_hex`.
- [x] `run_all_scenarios()` trả đúng bốn kết quả, mỗi tên xuất hiện một lần.
- [x] Lệnh pytest ở trên chạy thành công offline, toàn bộ ca T07 được thực thi và bảng kết quả có đủ hai đối chứng cùng bốn ca âm.
