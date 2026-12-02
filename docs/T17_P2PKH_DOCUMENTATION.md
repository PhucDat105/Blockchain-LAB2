# Task 1: Giao dịch Pay-to-Public-Key-Hash (P2PKH)

## 1. Tổng quan về P2PKH

Pay-to-Public-Key-Hash (P2PKH) khóa UTXO bằng mã băm 20 bytes của Public Key (`pubKeyHash = RIPEMD-160(SHA-256(publicKey))`) trong `scriptPubKey` thay cho Public Key gốc dài 33 bytes. Cách thiết kế này mang lại hai lợi ích:

1. Che giấu Public Key gốc khi UTXO chưa được chi tiêu. Mạng lưới chỉ thấy `pubKeyHash`, còn Public Key gốc chỉ xuất hiện trong `scriptSig` khi UTXO được chi tiêu.
2. Giữ kích thước `scriptPubKey` cố định ở mức 25 bytes, nhỏ hơn 33 bytes (compressed) hoặc 65 bytes (uncompressed) của Public Key gốc.

Để tạo một địa chỉ P2PKH trên mạng Bitcoin Testnet, hệ thống tạo Private Key ngẫu nhiên 32 bytes thỏa điều kiện `1 <= k < n` trên đường cong `secp256k1`, suy ra Public Key dạng compressed 33 bytes (bắt đầu bằng `0x02` hoặc `0x03`), tính `HASH160` thu được 20 bytes `pubKeyHash`, rồi mã hóa Base58Check với byte phiên bản Testnet `0x6F` để ra địa chỉ bắt đầu bằng `m` hoặc `n`.

## 2. Cấu trúc Script và Cơ chế Thực thi trên Stack

Khi chi tiêu một UTXO P2PKH, máy ảo Bitcoin ghép `scriptSig` (trong input của giao dịch chi tiêu) với `scriptPubKey` (trong UTXO nguồn) để thực thi:

- `scriptPubKey` (25 bytes): `OP_DUP OP_HASH160 <pubKeyHash> OP_EQUALVERIFY OP_CHECKSIG`
- `scriptSig` (106–108 bytes; 107 bytes trong giao dịch thực nghiệm): `<signature_DER + SIGHASH_ALL> <publicKey>`

![P2PKH Script Stack Execution](evidence/p2pkh/stack_execution.svg)

Quá trình đánh giá trên Stack diễn ra qua 7 bước từ đáy lên đỉnh:

| Bước | Thành phần hoặc Opcode | Trạng thái Stack | Diễn giải hoạt động |
| :--- | :--- | :--- | :--- |
| 1 | Đẩy `<sig>` từ `scriptSig` | `[<sig>]` | Đẩy chữ ký ECDSA (gồm byte cờ `SIGHASH_ALL = 0x01`) vào Stack. |
| 2 | Đẩy `<pubKey>` từ `scriptSig` | `[<sig>, <pubKey>]` | Đẩy Public Key 33 bytes lên đỉnh Stack. |
| 3 | `OP_DUP` | `[<sig>, <pubKey>, <pubKey>]` | Nhân đôi `<pubKey>` ở đỉnh Stack để giữ lại một bản sao cho bước kiểm tra chữ ký. |
| 4 | `OP_HASH160` | `[<sig>, <pubKey>, calcHash]` | Băm phần tử đỉnh bằng SHA-256 rồi RIPEMD-160 để thu được `calcHash` dài 20 bytes. |
| 5 | Đẩy `<pubKeyHash>` | `[<sig>, <pubKey>, calcHash, <pubKeyHash>]` | Đẩy `<pubKeyHash>` trong `scriptPubKey` lên đỉnh Stack. |
| 6 | `OP_EQUALVERIFY` | `[<sig>, <pubKey>]` | So sánh `calcHash` với `<pubKeyHash>`. Nếu không khớp, kịch bản dừng và giao dịch bị từ chối; nếu khớp, loại bỏ cả hai phần tử đỉnh. |
| 7 | `OP_CHECKSIG` | `[TRUE]` | Tính `SignatureHash` của giao dịch theo `SIGHASH_ALL` trên `scriptPubKey`, kiểm tra `<sig>` bằng `<pubKey>` và trả về `TRUE`. |

## 3. Luồng Xử lý Giao dịch P2PKH

![P2PKH Transaction Lifecycle on Bitcoin Testnet4](evidence/p2pkh/lifecycle_flow.svg)

Quy trình chi tiêu một UTXO P2PKH gồm 8 bước:

1. Sinh cặp khóa Sender và Receiver trên Testnet, kiểm tra Private Key nằm trong khoảng `1 <= k < n` của `secp256k1`.
2. Nạp tBTC4 vào địa chỉ Sender để tạo UTXO nguồn.
3. Truy vấn UTXO khả dụng của Sender từ API Testnet4 và kiểm tra số tiền gửi đạt tối thiểu 546 satoshis (ngưỡng dust).
4. Lặp ước tính phí (2 sat/vB) và chọn UTXO cho đến khi số lượng input không đổi.
5. Nếu tiền thừa >= 546 satoshis, tạo output trả về Sender; nếu < 546 satoshis, gộp phần dư này vào phí giao dịch để tránh tạo dust output.
6. Dựng giao dịch, tính `SignatureHash` với cờ `SIGHASH_ALL` cho từng input và ký bằng Private Key tương ứng để tạo `scriptSig`.
7. Chạy `VerifyScript` cục bộ với `script_pubkey_hex` của từng UTXO; nếu thất bại thì dừng trước khi phát tán.
8. Serialize giao dịch sang raw hex, broadcast lên Testnet4 và chờ xác nhận trong block.

## 4. Kết quả Kiểm thử và Thực nghiệm trên Bitcoin Testnet4

### 4.1 Kết quả Kiểm thử Đơn vị

Bộ kiểm thử đơn vị cho module P2PKH dùng `VerifyScript` của `python-bitcoinlib`, đạt 21/21 test cases:

| Nhóm kiểm thử | Kịch bản kiểm chứng | Kết quả ghi nhận | Trạng thái |
| :--- | :--- | :--- | :--- |
| Sinh và nạp khóa WIF | Sinh khóa ngẫu nhiên và tất định 32 bytes; từ chối byte sai độ dài, chuỗi toàn 0, giá trị >= bậc đường cong `secp256k1`, và WIF của Mainnet | Sinh đúng địa chỉ Testnet tiền tố `m`/`n`; ném `InvalidKeyError` với các đầu vào không hợp lệ | Đạt |
| Cấu trúc Script | Kiểm tra chuỗi opcode `OP_DUP OP_HASH160 <20B> OP_EQUALVERIFY OP_CHECKSIG` và cấu trúc `<sig> <pubKey>` | Đúng định dạng; từ chối địa chỉ P2SH tiền tố `2`, chữ ký rỗng và Public Key sai độ dài | Đạt |
| Ký và xác minh đa input | Ký giao dịch gồm 2 input với 2 Private Key khác nhau; thử ký bằng khóa sai | `VerifyScript` chấp nhận giao dịch hợp lệ và từ chối chữ ký sai khóa | Đạt |
| Biên Dust Threshold và hội tụ phí | Kiểm tra ngưỡng tiền thừa 545 và 546 satoshis; gom 3 UTXO trị giá 10,000 satoshis để kiểm tra vòng lặp hội tụ phí; chặn output đích nhỏ hơn 546 satoshis | Không tạo dust output; phí giao dịch tính đúng theo 3 input | Đạt |
| Kiểm tra khớp `script_pubkey_hex` | Truyền UTXO mang `script_pubkey_hex` không khớp với WIF dùng để ký | `VerifyScript` phát hiện sai lệch và ném `ScriptVerificationError` | Đạt |

### 4.2 Kết quả Thực nghiệm trên Mạng Bitcoin Testnet4

Hai giao dịch Lock và Spend được thực thi trên Bitcoin Testnet4 (BIP94) ngày 02/12/2026 và xác nhận trong Block 164,355:

| Hạng mục thực nghiệm | Giá trị ghi nhận |
| :--- | :--- |
| Mạng thực nghiệm | Bitcoin Testnet4 (BIP94) |
| Trạng thái xác nhận | Confirmed tại Block 164,355 (`0000000000000001e190f4eb0e607a2b3dcf0c0dcb47d8a2b0226054bbec7287`) |
| Địa chỉ Sender | `n3f5LjQ6y1Sykaj8KaU1LDfPp9jpZpzuc3` |
| Public Key của Sender | `03f0746891a970684b28578bc6d1b19c4ebd42097b014edcff1e76c4c7680f7d8a` |
| Địa chỉ Receiver | `n2E54yXeJu6KYWVGg19vKff7RZ97FNwnR7` |
| Lock TXID | `a76afc193e4c788a52ea8998bee00efc96aaed944d740d7b9e9ef7d8956f80de` |
| Lock Output | `vout = 0`, giá trị 252,685 satoshis (0.00252685 tBTC4) |
| Lock `scriptPubKey` | `76a914f2dbfa0e74ca6a1f09e6cb3d35de1f55e8d7ea7c88ac` |
| Spend TXID | `09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59` |
| Output 0 (Receiver) | 100,000 satoshis (0.00100000 tBTC4) |
| Output 1 (Change về Sender) | 152,233 satoshis (0.00152233 tBTC4) |
| Phí giao dịch và kích thước | 452 satoshis, 226 vbytes (weight 904, tương ứng 2 sat/vB) |
| Phương trình cân bằng UTXO | 252,685 = 100,000 + 152,233 + 452 satoshis |
| Block Explorer (Lock) | https://mempool.space/testnet4/tx/a76afc193e4c788a52ea8998bee00efc96aaed944d740d7b9e9ef7d8956f80de |
| Block Explorer (Spend) | https://mempool.space/testnet4/tx/09234c8919f27b268b37e4e2d14ad6d10e6dd5206a14e0b7438919969e542d59 |

## 5. Khó khăn, Hạn chế và Bài học Kinh nghiệm

### 5.1 Các vấn đề kỹ thuật đã giải quyết

1. Chuyển đổi từ Testnet3 sang Testnet4: Mạng Testnet3 gặp bão block vượt mốc 5.39 triệu block và cạn faucet, trong khi các endpoint `/testnet/api` vẫn trỏ về Testnet3. Hệ thống đã đổi URL API và Block Explorer sang `mempool.space/testnet4` để tránh truy vấn nhầm mạng Testnet3.
2. Thứ tự byte của TXID: Block Explorer hiển thị TXID theo chuẩn Big-Endian, còn cấu trúc `COutPoint` của Bitcoin dùng Little-Endian. Chuyển đổi nhất quán giữa hai chuẩn giúp giao dịch chi tiêu tham chiếu đúng UTXO nguồn.
3. Kiểm tra biên khóa `secp256k1` và Dust Threshold: Hàm tạo khóa từ byte thô không tự từ chối scalar bằng 0 hoặc >= bậc đường cong, còn các nút mạng từ chối giao dịch có output dưới 546 satoshis. Service kiểm tra và chặn khóa ngoài miền `1 <= k < n`, đồng thời gộp tiền thừa dưới ngưỡng dust vào phí giao dịch.

### 5.2 Hạn chế của P2PKH và Bài học rút ra

P2PKH phụ thuộc vào một Private Key duy nhất: mất khóa sẽ không thể chi tiêu UTXO, còn lộ khóa khiến người khác chiếm đoạt được tài sản. Mô hình 2-of-2 P2SH Multisignature khắc phục điểm lỗi đơn này bằng cách yêu cầu chữ ký từ hai khóa độc lập.

Sau khi giao dịch Spend được xác nhận trong Block 164,355, Public Key gốc của Sender (`03f074...7d8a`) đã hiển thị trong `scriptSig` trên chuỗi khối. Để giữ nguyên cơ chế che giấu Public Key gốc phía sau `HASH160`, không nên tái sử dụng địa chỉ đã từng chi tiêu.
