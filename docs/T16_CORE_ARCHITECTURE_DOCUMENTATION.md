# Tài liệu Kiến trúc Hệ thống, Tầng Tiện ích Lõi và Luồng Giao dịch (`T16`)

## 1. Kiến trúc Hệ thống

Hệ thống thực hành Bitcoin Script trong bài Lab 02 được thiết kế theo mô hình phân tầng kết hợp nguyên lý đảo ngược phụ thuộc (Dependency Inversion). Mục tiêu của kiến trúc này là tách biệt hoàn toàn logic xây dựng kịch bản mật mã (P2PKH và 2-of-2 P2SH Multisignature) khỏi chi tiết giao tiếp mạng và hạ tầng hệ điều hành, đồng thời cho phép năm thành viên phát triển độc lập trên từng phân hệ mà không chờ đợi lẫn nhau.

![Kiến trúc Phân tầng và Đảo ngược Phụ thuộc Hệ thống](evidence/core/system_architecture.svg)

Kiến trúc gồm năm tầng chức năng liên kết từ trên xuống dưới:

1. **Tầng điều phối ứng dụng và giao diện dòng lệnh:** Đóng vai trò điểm vào duy nhất của chương trình, chịu trách nhiệm phân tích tham số người dùng, khởi tạo bộ chứa dịch vụ (chọn giữa chế độ chạy mạng thực hoặc chế độ giả lập trong bộ nhớ) và xuất kết quả chuẩn hóa ở định dạng JSON.
2. **Tầng hợp đồng giao diện, mô hình dữ liệu và ngoại lệ chung:** Định nghĩa bốn giao diện trừu tượng cố định cho bốn miền nghiệp vụ (tiện ích lõi Bitcoin, giao dịch P2PKH, giao dịch đa chữ ký 2-of-2 P2SH và kịch bản kiểm thử bảo mật). Mọi dữ liệu trao đổi giữa các phân hệ đều đi qua các bản ghi bất biến với hai quy ước bắt buộc: giá trị tiền tệ luôn biểu diễn bằng số nguyên đơn vị *satoshi* ($1\text{ BTC} = 100{,}000{,}000\text{ satoshis}$) để loại bỏ sai số dấu phẩy động, và dữ liệu nhị phân (khóa công khai, kịch bản, chữ ký, giao dịch thô) luôn chuẩn hóa thành chuỗi thập lục phân (hex).
3. **Tầng nghiệp vụ kịch bản và kiểm thử bảo mật:** Gồm ba phân hệ độc lập thực thi các yêu cầu cốt lõi của bài lab:
   - Phân hệ P2PKH xử lý khóa đơn, tạo địa chỉ tiền tố `m`/`n`, dựng kịch bản khóa 25 bytes và ký mở khóa đơn chữ ký.
   - Phân hệ Multisignature 2-of-2 P2SH quản lý cặp hai khóa, dựng kịch bản chuộc (*Redeem Script*), tạo địa chỉ tiền tố `2`, căn chỉnh thứ tự hai chữ ký ECDSA và chèn phần tử đệm `OP_0`.
   - Phân hệ kiểm thử bảo mật thiết lập các ca đối chứng hợp lệ và bốn kịch bản tấn công/sai lệch điều kiện mở khóa để đối chiếu hành vi từ chối của máy ảo Bitcoin Script.
4. **Tầng tiện ích lõi Bitcoin và bộ giả lập song song:** Cung cấp các phép toán nền tảng về UTXO, ước lượng phí, dựng khung giao dịch, tuần tự hóa nhị phân, chạy máy ảo xác minh kịch bản cục bộ và phát tán giao dịch. Song song với bản triển khai kết nối mạng thực, hệ thống duy trì một bộ giả lập lưu UTXO trong bộ nhớ RAM nhưng vẫn gọi trực tiếp bộ máy xác minh kịch bản chuẩn của Bitcoin. Nhờ đó, các phân hệ P2PKH, Multisig, CLI và Security đều có thể kiểm thử toàn trình ngay khi chưa cần vòi cấp phát tBTC (faucet).
5. **Tầng cấu hình chuỗi khối và tương thích nền tảng:** Xử lý nạp thư viện mật mã mức hệ điều hành (OpenSSL 3.x và thuật toán băm RIPEMD-160), đồng thời quản lý đồng bộ bộ tham số chuỗi khối và điểm cuối REST API cho cả Bitcoin Testnet4 (BIP-94) lẫn Testnet3 truyền thống.

---

## 2. Cấu trúc Tổ chức Dự án

Toàn bộ mã nguồn, bộ kiểm thử tự động và tư liệu thực nghiệm được đặt gọn trong thư mục dự án theo bố cục phân tách rõ quyền sở hữu từng tệp tin giữa các thành viên:

| Phân khu trong dự án | Thành phần chức năng chính | Vai trò trong hệ thống |
| :--- | :--- | :--- |
| **Cấu hình gốc & Môi trường** | Khai báo gói Python, danh sách thư viện phụ thuộc, tệp mẫu biến môi trường mạng thử nghiệm và quy tắc loại trừ tệp nhạy cảm | Chuẩn hóa môi trường cài đặt và ngăn rò rỉ khóa bí mật cá nhân lên kho lưu trữ chung. |
| **Mô hình, Hợp đồng & Ngoại lệ** | Định nghĩa bản ghi dữ liệu bất biến, bốn giao diện dịch vụ trừu tượng, phân cấp ngoại lệ nghiệp vụ và bộ dịch vụ giả lập nội bộ | Giữ ổn định giao ước lập trình giữa năm thành viên từ giai đoạn thiết kế ban đầu. |
| **Phân hệ Tiện ích Lõi (Core)** | Lớp tương thích OpenSSL/RIPEMD-160 đa nền tảng và dịch vụ lõi thao tác UTXO, phí, khung giao dịch, xác minh script, phát tán REST | Cung cấp hạ tầng giao dịch dùng chung cho toàn bộ các loại kịch bản Bitcoin Script. |
| **Phân hệ Kịch bản P2PKH** | Dịch vụ sinh khóa đơn, tạo kịch bản khóa/mở khóa P2PKH và điều phối chi tiêu quỹ đơn chữ ký | Thực thi trọn vẹn yêu cầu của Task 1 trên mạng thử nghiệm Bitcoin. |
| **Phân hệ Đa chữ ký 2-of-2** | Dịch vụ tạo Redeem Script 2-of-2, địa chỉ P2SH, ký hai khóa đúng thứ tự và chi tiêu quỹ đa chữ ký | Thực thi trọn vẹn yêu cầu của Task 2 theo chuẩn BIP-11, BIP-16 và BIP-147. |
| **Phân hệ Điều phối Dòng lệnh** | Trình phân tích lệnh con, bộ khởi tạo phụ thuộc và xuất báo cáo kết quả thực thi | Kết nối thống nhất tất cả phân hệ thành một công cụ thực thi đầu-cuối. |
| **Phân hệ Kiểm thử Bảo mật** | Các kịch bản mô phỏng chữ ký sai, khóa công khai lạ, thiếu chữ ký và lệch kịch bản chuộc | Kiểm chứng ranh giới an toàn của Bitcoin Script phục vụ Task 3. |
| **Hệ thống Kiểm thử & Bằng chứng** | Bộ kiểm thử hợp đồng, kiểm thử đơn vị cho từng phân hệ, kiểm thử tích hợp dòng lệnh và kho lưu bằng chứng thực nghiệm | Đảm bảo 95 kịch bản kiểm thử tự động vận hành ổn định và lưu vết TXID xác nhận trên chuỗi khối. |

Việc tách mỗi phân hệ vào một nhánh thư mục riêng và khóa chặt tầng hợp đồng giao diện từ đầu giúp năm nhánh phát triển song song ghép lại ở giai đoạn tích hợp mà không phát sinh xung đột logic giữa các phần nghiệp vụ.

---

## 3. Tầng Tiện ích Lõi Bitcoin (Core Utilities)

Tầng tiện ích lõi đóng vai trò cầu nối giữa mô hình dữ liệu mức ứng dụng và các cấu trúc nhị phân mức giao thức của mạng Bitcoin. Phân hệ này bao gồm sáu nhóm cơ chế kỹ thuật chính:

### 3.1 Đồng bộ tham số mạng Testnet4 (BIP-94) và kiểm tra địa chỉ
Hệ thống hỗ trợ chuyển đổi tường minh giữa mạng Bitcoin Testnet4 (theo đặc tả BIP-94 với chuỗi định danh gói tin P2P `0x1c163f28`, cổng P2P `48333`, cổng RPC `48332`) và mạng Testnet3 truyền thống (cổng P2P `18333`). Cả hai mạng dùng chung bộ byte phiên bản Base58Check (`111` tức `0x6F` cho địa chỉ P2PKH bắt đầu bằng `m` hoặc `n`; `196` tức `0xC4` cho địa chỉ P2SH bắt đầu bằng `2`; `239` tức `0xEF` cho khóa bí mật WIF nén bắt đầu bằng `c`) cùng tiền tố Bech32 `tb`.

Trước mọi thao tác tạo đầu ra hoặc truy vấn mạng, bộ kiểm tra địa chỉ giải mã checksum Base58Check/Bech32 và đối chiếu phiên bản mạng hiện hành. Mọi địa chỉ sai cấu trúc hoặc thuộc mạng chính Mainnet (`1...`, `3...`, `bc1...`) đều bị chặn ngay tại chỗ để tránh nguy cơ gửi nhầm hoặc tạo kịch bản khóa sai mạng.

### 3.2 Truy vấn UTXO và thuật toán chọn quỹ tham lam tất định
Khi truy vấn danh sách UTXO chưa chi tiêu của một địa chỉ thông qua giao diện Esplora REST, phản hồi JSON từ máy chủ chỉ cung cấp mã giao dịch, chỉ số đầu ra, số lượng satoshi và trạng thái xác nhận khối mà lược bỏ trường kịch bản khóa (`scriptPubKey`). Tầng lõi tự động tái tạo chuỗi hex `scriptPubKey` chuẩn xác từ địa chỉ đã xác thực để điền đầy đủ vào từng bản ghi UTXO, phục vụ bước kiểm tra kịch bản cục bộ sau khi ký.

Trong bước chọn nguồn quỹ cho khoản chi tiêu, thuật toán lọc bỏ các mục không hợp lệ và sắp xếp các UTXO khả dụng theo thứ tự tất định: ưu tiên giá trị satoshi giảm dần, sau đó ưu tiên UTXO đã được xác nhận trong khối, rồi mới xét thứ tự từ điển của mã giao dịch và chỉ số đầu ra. Việc gom từ UTXO lớn nhất xuống giúp giảm số lượng đầu vào cần ký, từ đó giảm kích thước giao dịch và tiết kiệm phí mạng lưới. Nếu tổng toàn bộ UTXO khả dụng vẫn nhỏ hơn tổng số tiền gửi cộng phí, tầng lõi dừng sớm và báo lỗi thiếu số dư kèm số liệu đối chiếu cụ thể.

### 3.3 Mô hình ước tính phí giao dịch theo kích thước ảo (vByte)
Phí giao dịch được tính dựa trên đơn giá phí cấu hình (mặc định 2 sat/vB trên mạng thử nghiệm) nhân với kích thước ước lượng của giao dịch Legacy theo từng loại kịch bản mở khóa:

$$\text{Kích thước ước lượng (vB)} = \left(10 + \Delta_{\text{varint}}(N_{\text{in}}) + \Delta_{\text{varint}}(N_{\text{out}})\right) + N_{\text{in}} \times S_{\text{in}} + N_{\text{out}} \times 34$$

Trong đó:
- Khung cố định của giao dịch chiếm 10 bytes (4 bytes phiên bản, tối thiểu 1 byte đếm số đầu vào, 1 byte đếm số đầu ra và 4 bytes thời gian khóa `nLockTime`), cộng thêm phần bù độ dài biến thiên CompactSize $\Delta_{\text{varint}}$ nếu số lượng đầu vào hoặc đầu ra từ 253 trở lên.
- Mỗi đầu ra tiêu chuẩn chiếm tối đa 34 vbytes (8 bytes giá trị satoshi, 1 byte độ dài và 25 bytes cho P2PKH hoặc 23 bytes cho P2SH).
- Kích thước mỗi đầu vào $S_{\text{in}}$ phụ thuộc trực tiếp vào kịch bản mở khóa: **148 vbytes** đối với P2PKH (36 bytes điểm tham chiếu, 1 byte độ dài, khoảng 107 bytes chữ ký DER kèm khóa công khai nén 33 bytes, và 4 bytes `nSequence`) và **297 vbytes** đối với P2SH 2-of-2 Multisig (do phải mang phần tử đệm `OP_0`, hai chữ ký DER khoảng 72–73 bytes mỗi chữ ký và toàn bộ kịch bản chuộc dài 71 bytes).
- Hàm ước tính phí luôn bảo đảm mức sàn tối thiểu 1 sat/vB để đáp ứng ngưỡng chuyển tiếp tối thiểu (*minimum relay fee*) của các nút Bitcoin Core.

### 3.4 Dựng đầu vào/đầu ra, chuẩn hóa chiều byte và bảo vệ ngưỡng Dust
Khi khởi tạo đầu vào giao dịch (`TxIn`), tầng lõi kiểm tra mã giao dịch nguồn phải gồm đúng 64 ký tự hex và đảo ngược thứ tự 32 bytes từ dạng hiển thị Big-Endian sang dạng lưu trữ nội bộ Little-Endian của cấu trúc `OutPoint`. Khi khởi tạo đầu ra giao dịch (`TxOut`), ngoài việc kiểm tra địa chỉ đích, tầng lõi áp đặt ngưỡng tối thiểu **546 satoshis** (ngưỡng *dust* tiêu chuẩn cho đầu ra Legacy). Mọi yêu cầu tạo đầu ra nhỏ hơn 546 satoshis đều bị từ chối ngay từ bước dựng khung giao dịch nhằm ngăn nút mạng từ chối giao dịch ở bước phát tán.

### 3.5 Tuần tự hóa nhị phân và xác minh kịch bản cục bộ
Bộ chuyển đổi nhị phân hỗ trợ đóng gói đối tượng giao dịch sang chuỗi hex thô và giải mã ngược lại để kiểm tra tính toàn vẹn cấu trúc (chặn các chuỗi rỗng, sai ký tự hex, bị cắt cụt giữa chừng hoặc thừa byte rác ở cuối). Đặc biệt, tầng lõi tích hợp trực tiếp bộ máy đánh giá kịch bản của Bitcoin với cờ xác thực P2SH (BIP-16). Nhờ cơ chế này, mọi đầu vào sau khi ký đều được chạy thử qua máy ảo ngăn xếp ngay trên máy cục bộ trước khi gửi lên mạng; đồng thời phân hệ kiểm thử bảo mật có thể đo lường chính xác từng lỗi vi phạm trên ngăn xếp.

### 3.6 Phát tán giao dịch và cơ chế chuyển đổi dự phòng (Failover)
Quá trình phát tán giao dịch (`POST /tx`) và truy vấn UTXO phân biệt rạch ròi hai nhóm lỗi:
- **Lỗi vi phạm quy tắc giao thức hoặc mempool (HTTP 400):** Khi nút Bitcoin từ chối giao dịch do chữ ký sai, kịch bản trả về `FALSE`, phí quá thấp hoặc UTXO đã bị chi tiêu, hệ thống dừng ngay lập tức và chuyển nguyên văn thông điệp từ chối của nút Bitcoin lên tầng trên mà không thử lại vô ích ở máy chủ khác.
- **Lỗi sự cố hạ tầng mạng (quá thời gian chờ, đứt kết nối DNS, HTTP 429 hoặc HTTP 5xx):** Khi máy chủ chính gặp sự cố tạm thời và mạng hiện hành có cấu hình máy chủ dự phòng cùng sổ cái (chẳng hạn giữa Mempool và Blockstream trên Testnet3), hệ thống tự động chuyển tiếp yêu cầu sang máy chủ dự phòng. Trên Testnet4, đường dẫn dự phòng sang Testnet3 được ngắt chủ động để tuyệt đối không xảy ra hiện tượng truy vấn hoặc phát tán nhầm sổ cái.

Toàn bộ sáu nhóm chức năng trên đã được kiểm chứng tự động qua **39 ca kiểm thử đơn vị chuyên biệt** (`T08`) bao phủ cả dữ liệu chuẩn, biên số học, dữ liệu hỏng và mô phỏng đứt kết nối/chuyển đổi dự phòng mạng.

---

## 4. Luồng Xử lý Giao dịch Tổng quát

Mặc dù P2PKH và 2-of-2 P2SH Multisig khác nhau ở cấu trúc kịch bản khóa và cách tạo chữ ký mở khóa, cả hai loại giao dịch trong hệ thống đều vận hành thống nhất trên một đường ống xử lý gồm mười bước:

![Luồng Xử lý và Kiểm chứng Giao dịch Bitcoin Tổng quát](evidence/core/transaction_flow.svg)

1. **Khởi tạo tham số mạng và kiểm tra đầu vào:** Hệ thống nạp cấu hình mạng (mặc định khuyến nghị `testnet4` khi chạy thực nghiệm), xác thực định dạng khóa bí mật WIF, địa chỉ người nhận và kiểm tra số tiền cần chuyển đạt từ 546 satoshis trở lên.
2. **Truy vấn tập UTXO nguồn:** Nếu người dùng không chỉ định thủ công một UTXO cụ thể, phân hệ kịch bản gọi tầng lõi truy vấn danh sách UTXO khả dụng của địa chỉ người gửi trên mạng thử nghiệm và gắn kèm kịch bản khóa tương ứng cho từng UTXO.
3. **Lặp hội tụ phí và chọn UTXO:** Với trường hợp tính phí tự động, hệ thống khởi đầu với giả định 1 đầu vào và 2 đầu ra (người nhận + tiền thừa), ước tính mức phí theo loại kịch bản (148 vB/input cho P2PKH hoặc 297 vB/input cho P2SH 2-of-2) rồi gọi thuật toán chọn UTXO tham lam. Nếu cần gộp nhiều hơn 1 UTXO để đủ tiền, hệ thống cập nhật lại số đầu vào thực tế và tính lại phí cho đến khi số lượng đầu vào giữa hai lần liên tiếp khớp nhau.
4. **Quyết định đầu ra tiền thừa quanh mốc Dust (546 satoshis):** Sau khi chốt tập UTXO đầu vào và mức phí, phần tiền thừa ($\text{change} = \sum \text{UTXO} - \text{số tiền gửi} - \text{phí dự kiến}$) được đối chiếu với ngưỡng 546 satoshis. Nếu đạt từ 546 satoshis trở lên, hệ thống tạo thêm đầu ra thứ hai hoàn trả tiền thừa về lại chính địa chỉ người gửi; nếu nhỏ hơn 546 satoshis, hệ thống lược bỏ đầu ra hoàn trả và cộng phần lẻ này vào phí giao dịch thực tế cho thợ đào.
5. **Dựng khung giao dịch chưa ký:** Tầng lõi chuyển đổi từng cặp `(txid, vout)` đã chọn thành danh sách `TxIn` (đã đảo chiều byte sang Little-Endian) và chuyển danh sách người nhận/tiền thừa thành các `TxOut` chứa `scriptPubKey`.
6. **Tính giá trị băm cam kết và ký số ECDSA:** Tầng nghiệp vụ kịch bản tính giá trị băm giao dịch (`SignatureHash`) với cờ `SIGHASH_ALL` (`0x01`) để ràng buộc chữ ký với toàn bộ đầu vào và đầu ra. Với P2PKH, dữ liệu đưa vào hàm băm là `scriptPubKey` của UTXO nguồn và kết quả ghép thành `<sig> <pubKey>`. Với P2SH 2-of-2, dữ liệu đưa vào hàm băm là `redeemScript` 71 bytes và kết quả từ hai khóa bí mật được căn chỉnh đúng thứ tự khóa công khai để ghép thành `OP_0 <sig1> <sig2> <redeemScript>`.
7. **Xác minh kịch bản cục bộ trước phát tán:** Từng đầu vào đã gắn `scriptSig` được đưa qua máy ảo xác minh cục bộ đối chiếu với `scriptPubKey` của UTXO nguồn tương ứng (bật cờ P2SH). Nếu bất kỳ đầu vào nào không vượt qua bước đánh giá trên ngăn xếp, giao dịch bị hủy ngay lập tức trước khi chạm tới tầng mạng.
8. **Tuần tự hóa nhị phân và tính TXID:** Giao dịch hợp lệ được tuần tự hóa thành chuỗi byte nhị phân (xuất ra chuỗi hex thô) và băm kép SHA-256 (đảo chiều hiển thị Big-Endian) để thu được mã định danh giao dịch `txid`.
9. **Phát tán lên mạng thử nghiệm:** Khi bật tùy chọn phát tán, chuỗi giao dịch thô được gửi qua phương thức `POST /tx` tới máy chủ Esplora REST API của mạng tương ứng, kèm cơ chế tự động chuyển đổi dự phòng nếu gặp lỗi kết nối hoặc quá tải máy chủ.
10. **Ghi nhận kết quả và lưu trữ bằng chứng:** Hệ thống trả về bản ghi tổng hợp gồm `txid`, chuỗi giao dịch thô, chi tiết đầu vào/đầu ra, phí thực tế, kích thước byte và đường dẫn tra cứu trực tiếp trên Block Explorer để phục vụ đối chiếu trên chuỗi khối.

---

## 5. Khó khăn Kỹ thuật khi Triển khai và Hướng Giải quyết

Trong quá trình xây dựng nền tảng và tích hợp toàn hệ thống, nhóm đã gặp và xử lý bốn trở ngại kỹ thuật thực tế:

### 5.1 Lỗi nạp thư viện động OpenSSL 3.x và thiếu hụt thuật toán RIPEMD-160 trên Python hiện đại
- **Vấn đề gặp phải:** Khi chạy thư viện `python-bitcoinlib` trên Windows với Python 3.14, chương trình sập ngay thời điểm nạp mô-đun khóa mật mã do hàm dò tìm thư viện hệ thống chỉ tìm các tên tệp cũ từ thời OpenSSL 1.0/1.1 (`ssl`, `libeay32`), dẫn đến kết quả rỗng dù bộ cài Python đã đóng gói sẵn `libcrypto-3.dll`. Bên cạnh đó, trên một số môi trường Linux sử dụng OpenSSL 3.0 trở lên, nhà cung cấp thuật toán cũ (*legacy provider*) bị tắt mặc định khiến phép băm `RIPEMD-160` (thành phần bắt buộc của `OP_HASH160` khi tạo địa chỉ và xác minh kịch bản) ném ngoại lệ không hỗ trợ. Ngoài ra, nếu nạp mô-đun thư viện Bitcoin trước khi kích hoạt bản vá hoặc sắp xếp thứ tự nạp chồng chéo giữa mô-đun cấu hình và mô-đun lõi, trình thông dịch sẽ gặp lỗi phụ thuộc vòng (*circular import*).
- **Hướng giải quyết:** Nhóm xây dựng một lớp tương thích đa nền tảng độc lập được kích hoạt tự động ngay điểm vào gốc của gói mã nguồn. Lớp này tự động định vị tệp thư viện động `libcrypto` đi kèm môi trường Python (hoặc đường dẫn hệ thống trên Windows, macOS, Linux) khi cơ chế tìm mặc định trả về rỗng, đồng thời kiểm tra sớm `RIPEMD-160` và tự động chuyển sang bộ tính `RIPEMD-160` thuần Python tuân thủ đặc tả ISO/IEC 10118-3 nếu OpenSSL hệ thống vô hiệu hóa thuật toán này. Thứ tự nạp tại mô-đun khởi tạo và bộ khung kiểm thử cũng được tách phẳng để triệt tiêu hoàn toàn xung đột phụ thuộc vòng.

### 5.2 Sự phân tách sổ cái và điểm cuối API giữa Bitcoin Testnet3 và Testnet4 (BIP-94)
- **Vấn đề gặp phải:** Bản phát hành hiện hành của `python-bitcoinlib` chỉ định nghĩa lớp tham số cho mạng Testnet3 cũ, và cấu hình mặc định ban đầu trỏ về đường dẫn `/testnet/api` (Testnet3). Trong thực tế triển khai thực nghiệm, mạng Testnet3 thường xuyên biến động độ khó và phần lớn các vòi cấp phát tBTC miễn phí đã chuyển sang cấp phát coin trên mạng **Testnet4 (BIP-94)**. Nếu thành viên xin coin từ vòi Testnet4 nhưng chạy cấu hình Testnet3 thì truy vấn UTXO luôn trả về rỗng; nguy hiểm hơn, nếu chỉ sửa thủ công URL chính sang `/testnet4/api` mà bỏ sót URL dự phòng mặc định ở `blockstream.info/testnet/api` (vốn thuộc sổ cái Testnet3), cơ chế chuyển đổi dự phòng khi mạng chập chờn sẽ âm thầm chuyển yêu cầu sang nhầm chuỗi khối.
- **Hướng giải quyết:** Nhóm mở rộng tầng cấu hình để định nghĩa tường minh bộ tham số chuỗi khối Testnet4 theo chuẩn BIP-94 và thiết lập bảng ánh xạ điểm cuối đồng bộ theo tên mạng. Khi người dùng chọn `testnet4`, toàn bộ đường dẫn truy vấn UTXO, phát tán giao dịch và đường dẫn Block Explorer tự động chuyển đồng bộ sang `/testnet4/...`, đồng thời ngắt đường dẫn dự phòng sang máy chủ Testnet3. Hệ thống cũng bổ sung bộ kiểm tra chéo lúc khởi động để chặn ngay trường hợp cấu hình biến môi trường lệch pha giữa tên mạng và đường dẫn URL, kết hợp cố định môi trường kiểm thử mặc định để các tệp cấu hình cá nhân không làm sai lệch kết quả chạy kiểm thử tự động của nhóm.

### 5.3 Sai lệch thứ tự byte của mã giao dịch (Big-Endian và Little-Endian)
- **Vấn đề gặp phải:** Trong giao thức Bitcoin, mã băm giao dịch (`txid`) hiển thị trên các trình khám phá khối và vòi cấp phát tBTC được biểu diễn theo thứ tự byte **Big-Endian** (byte có trọng số lớn đứng đầu). Ngược lại, trường mã băm giao dịch trước bên trong cấu trúc nhị phân `OutPoint` của đầu vào giao dịch lại bắt buộc lưu theo thứ tự **Little-Endian** (đảo ngược hoàn toàn 32 bytes). Nếu chuyển thẳng chuỗi hex hiển thị thành mảng byte mà không đảo chiều, giao dịch vẫn đóng gói và ký thành công trên máy cục bộ nhưng khi phát tán lên mạng sẽ bị nút Bitcoin từ chối với lỗi không tìm thấy đầu vào tham chiếu.
- **Hướng giải quyết:** Tầng tiện ích lõi quy hoạch toàn bộ thao tác chuyển đổi chiều byte về đúng hai biên giao tiếp: luôn đảo từ Big-Endian sang Little-Endian ngay khi khởi tạo `TxIn` và luôn đảo ngược từ Little-Endian ra Big-Endian khi trích xuất `txid` từ giao dịch đã ký, kèm theo các ca kiểm thử đối xứng hai chiều để khóa chặt hành vi này.

### 5.4 Vòng lặp phụ thuộc giữa chọn UTXO, tính phí giao dịch và xử lý tiền thừa dưới ngưỡng Dust
- **Vấn đề gặp phải:** Mức phí cần trả tỷ lệ thuận với kích thước byte của giao dịch (phụ thuộc chủ yếu vào số lượng UTXO đầu vào được chọn), nhưng số lượng UTXO cần lấy ra lại phụ thuộc vào tổng số tiền cộng phí. Nếu ước tính phí cố định cho một đầu vào trong khi thực tế phải gom hai hoặc ba UTXO nhỏ, phí thực tế trên mỗi vByte sẽ tụt xuống dưới mức tối thiểu. Ngược lại, nếu sau khi trừ phí còn dư một khoản tiền lẻ nhỏ hơn 546 satoshis và vẫn tạo đầu ra hoàn trả bình thường, giao dịch sẽ bị mạng lưới từ chối vì vi phạm quy tắc chống đầu ra rác (*dust output*).
- **Hướng giải quyết:** Nhóm kết hợp hàm ước tính phí tăng đơn điệu nghiêm ngặt theo số lượng đầu vào với thuật toán chọn UTXO tham lam giảm dần theo mệnh giá. Nhờ tính đơn điệu này, vòng lặp cập nhật lại phí theo số lượng đầu vào đã chọn luôn hội tụ sau số bước tối đa bằng số UTXO hiện có mà không bao giờ dao động vô hạn. Ở bước chốt đầu ra, phần tiền thừa dưới 546 satoshis được tự động gộp thẳng vào phí thợ đào thay vì tạo thêm đầu ra hoàn trả.

---

## 6. Tài liệu Tham khảo

1. Antonopoulos, A. M. (2017). *Mastering Bitcoin: Programming the Open Blockchain* (2nd ed., Chương 6: Transactions, tr. 117–150; Chương 7: Advanced Transactions and Scripting, tr. 151–174). O'Reilly Media.
2. Bitcoin Improvement Proposal **BIP-11**: Gavin Andresen (2011), *M-of-N Standard Transactions*, https://github.com/bitcoin/bips/blob/master/bip-0011.mediawiki
3. Bitcoin Improvement Proposal **BIP-16**: Gavin Andresen (2012), *Pay to Script Hash*, https://github.com/bitcoin/bips/blob/master/bip-0016.mediawiki
4. Bitcoin Improvement Proposal **BIP-94**: Fabian Jahr (2024), *Testnet 4*, https://github.com/bitcoin/bips/blob/master/bip-0094.mediawiki
5. Bitcoin Core Developer Documentation — *Transactions & P2P Network Reference*, https://developer.bitcoin.org/reference/transactions.html
6. Thư viện mã nguồn mở `python-bitcoinlib` (v0.12.2), https://github.com/petertodd/python-bitcoinlib
7. Tài liệu giao diện lập trình Mempool.space Esplora REST API (Testnet3 & Testnet4), https://mempool.space/testnet4/docs/api/rest
