# T20 — Phân tích bảo mật và bài học từ Bitcoin Script

## Điều kiện nào quyết định quyền chi tiêu?

Khi khóa một output P2PKH, người gửi ghi hash của public key vào locking script. Khi chi tiêu, người nhận cung cấp public key và chữ ký. Trong đối chứng T12, Alice đáp ứng cả hai điều kiện. Khi giữ nguyên chữ ký Alice và thay public key, script dừng ở `OP_EQUALVERIFY`. Khi giữ đúng public key Alice nhưng dùng khóa Mallory ký cùng dữ liệu giao dịch, bước so hash thành công rồi `OP_CHECKSIG` trả về sai. Hai kết quả giải thích vì sao biết public key của Alice vẫn chưa đủ để chi tiêu output của cô. [Ma trận kết quả T12](https://github.com/PhucDat105/Blockchain-LAB2/blob/866e5a82de8fda27e1fcad45819d5b2f4b1b1eb1/docs/evidence/t12_security_results.json)

Với P2SH, output cam kết với hash của toàn bộ redeem script. Trong bài lab, redeem script quy định hai public key và yêu cầu đủ hai chữ ký. Đối chứng có đủ hai chữ ký được chấp nhận. Khi bỏ một chữ ký, redeem script vẫn khớp hash nhưng stack thiếu phần tử cho `OP_CHECKMULTISIG`. Khi giữ hai chữ ký gốc và thay redeem script, bước so hash thất bại trước khi script thay thế được thực thi. Như vậy, quy tắc 2-of-2 do redeem script đặt ra, còn P2SH ràng buộc người chi tiêu với đúng quy tắc đã chọn lúc nhận tiền. [Phân tích stack của T12](https://github.com/PhucDat105/Blockchain-LAB2/blob/866e5a82de8fda27e1fcad45819d5b2f4b1b1eb1/docs/T12_SECURITY_EXPERIMENT.md)

## Chọn P2PKH hay P2SH 2-of-2?

| Tình huống | Lợi ích | Giới hạn |
|---|---|---|
| Ví cá nhân dùng P2PKH | Chủ ví có thể tự ký thanh toán bằng một khóa. Việc tạo và kiểm tra giao dịch chỉ cần một chữ ký. | Người có bản sao khóa bí mật cũng có thể ký. Nếu mất mọi bản sao, chủ ví mất khả năng chi tiêu. |
| Quỹ chung do hai người quản lý bằng P2SH 2-of-2 | Khi mỗi người giữ riêng một khóa, một người không thể tự chuyển tiền. Lộ một khóa vẫn chưa đủ để chi tiêu. | Nếu một bên tạm từ chối ký, hai bên vẫn có thể thực hiện khoản chi khi đạt đồng thuận. Nếu một khóa và mọi bản sao của nó bị mất vĩnh viễn, hai bên sẽ không thể tạo đủ chữ ký cho một giao dịch mới để chi tiêu output 2-of-2 này. |

Về phí, input P2SH 2-of-2 trong bài lab mang hai chữ ký và redeem script, nên thường lớn hơn input P2PKH mang một chữ ký và một public key. Khi giữ nguyên các phần còn lại của giao dịch và cùng mức phí trên mỗi vbyte, phần kích thước tăng thêm làm tăng phí dự kiến. Đây là suy luận từ cấu trúc input. T12 đo kết quả xác minh script.

## Bitcoin Script bảo đảm được điều gì?

Với quỹ chung, mỗi node có thể tự kiểm tra hai chữ ký trên giao dịch theo đúng quy tắc đã cam kết lúc nhận tiền. Ưu điểm của quy tắc này là một người giữ khóa không thể tự ý chuyển tiền, và các node có thể xác minh điều đó độc lập.

Giả sử cả hai người cùng duyệt một giao dịch ghi nhầm địa chỉ nhận. Hai chữ ký vẫn hợp lệ cho chính giao dịch đó, dù khoản chi đi sai mục đích. Tương tự, nếu quỹ chỉ thanh toán sau khi giao hàng, người ký phải kiểm tra bằng chứng giao hàng từ bên ngoài trước khi ký. Redeem script 2-of-2 chỉ ràng buộc việc chi tiền với hai chữ ký.

## Bài học từ thực nghiệm

Hai ca sai chữ ký P2PKH và sai redeem script P2SH cùng trả thông báo cuối `scriptPubKey returned false`. Muốn xác định nguyên nhân, cần một đối chứng hợp lệ, thay đúng một thành phần rồi đối chiếu vị trí kiểm tra trong script. Với các lần ký độc lập, tiêu chí so sánh là điều kiện được chấp nhận hoặc bị từ chối, loại lỗi và các script cố định. Chữ ký có thể khác từng byte. [Kết quả CLI của bốn ca âm](https://github.com/PhucDat105/Blockchain-LAB2/blob/866e5a82de8fda27e1fcad45819d5b2f4b1b1eb1/docs/evidence/t12_cli_security_audit.json)

T12 xác minh từng input offline trên outpoint giả lập. Cả hai triển khai core dùng cùng engine `VerifyScript`, nên việc kết quả trùng nhau cho thấy các đường gọi trong ứng dụng nhất quán trên sáu ca đã chạy. Việc một giao dịch dùng UTXO thực được phát lên mạng và được xác nhận cần bằng chứng Testnet từ T13/T14. [Phạm vi và lệnh tái lập T12](https://github.com/PhucDat105/Blockchain-LAB2/blob/866e5a82de8fda27e1fcad45819d5b2f4b1b1eb1/docs/T12_SECURITY_EXPERIMENT.md)
