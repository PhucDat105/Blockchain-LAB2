# Task 1: Giao dịch Pay-to-Public-Key-Hash (P2PKH)

## 1. Tổng quan về P2PKH

Pay-to-Public-Key-Hash (P2PKH) là mẫu giao dịch tiêu chuẩn trên mạng Bitcoin dùng để khóa UTXO vào một cặp khóa mật mã đơn. Thay vì lưu trực tiếp Public Key (33 bytes ở dạng compressed) trong Locking Script (`scriptPubKey`), giao dịch P2PKH chỉ lưu giá trị băm 20 bytes của Public Key (`pubKeyHash = RIPEMD-160(SHA-256(publicKey))`).

Cơ chế này giải quyết hai bài toán kỹ thuật:

1. Che giấu Public Key gốc khi UTXO chưa được chi tiêu. Mạng lưới chỉ quan sát thấy `pubKeyHash`, còn Public Key gốc chỉ được công bố trong Unlocking Script (`scriptSig`) tại thời điểm ký giao dịch chi tiêu.
2. Giữ kích thước `scriptPubKey` cố định ở mức 25 bytes, nhỏ hơn việc nhúng trực tiếp Public Key 33 bytes hoặc 65 bytes vào tập UTXO.

Để tạo một địa chỉ P2PKH trên mạng Bitcoin Testnet, hệ thống xuất phát từ một Private Key ngẫu nhiên 32 bytes thỏa điều kiện `1 <= k < n` trên đường cong `secp256k1`, suy ra điểm Public Key dạng compressed 33 bytes (bắt đầu bằng `0x02` hoặc `0x03`), băm hai lớp `HASH160` thu được 20 bytes `pubKeyHash`, sau đó mã hóa Base58Check với byte phiên bản Testnet `0x6F` để tạo chuỗi địa chỉ bắt đầu bằng `m` hoặc `n`.

## 2. Cấu trúc Script và Cơ chế Thực thi trên Stack

Một đầu vào chi tiêu UTXO dạng P2PKH bao gồm hai thành phần kịch bản nối tiếp nhau khi máy ảo Bitcoin đánh giá:

- Locking Script (`scriptPubKey`, 25 bytes): `OP_DUP OP_HASH160 <pubKeyHash> OP_EQUALVERIFY OP_CHECKSIG`
- Unlocking Script (`scriptSig`, 106–108 bytes; 107 bytes trong giao dịch thực nghiệm): `<signature_DER + SIGHASH_ALL> <publicKey>`

![P2PKH Script Stack Execution](evidence/p2pkh/stack_execution.svg)

Quá trình đánh giá trên Stack diễn ra tuần tự qua 7 bước từ đáy đến đỉnh:

| Bước | Thành phần hoặc Opcode | Trạng thái Stack | Diễn giải hoạt động |
| :--- | :--- | :--- | :--- |
| 1 | Đẩy `<sig>` từ `scriptSig` | `[<sig>]` | Nạp chữ ký ECDSA (kèm byte `SIGHASH_ALL = 0x01`) lên đáy Stack. |
| 2 | Đẩy `<pubKey>` từ `scriptSig` | `[<sig>, <pubKey>]` | Nạp Public Key 33 bytes lên đỉnh Stack. |
| 3 | `OP_DUP` | `[<sig>, <pubKey>, <pubKey>]` | Nhân đôi phần tử đỉnh `<pubKey>` để giữ lại một bản sao cho bước xác minh chữ ký. |
| 4 | `OP_HASH160` | `[<sig>, <pubKey>, calcHash]` | Băm phần tử đỉnh bằng SHA-256 rồi RIPEMD-160 để thu được `calcHash` dài 20 bytes. |
| 5 | Đẩy `<pubKeyHash>` | `[<sig>, <pubKey>, calcHash, <pubKeyHash>]` | Đẩy mã băm 20 bytes lưu trong `scriptPubKey` lên đỉnh Stack. |
| 6 | `OP_EQUALVERIFY` | `[<sig>, <pubKey>]` | So sánh `calcHash` với `<pubKeyHash>`. Nếu không khớp, kịch bản dừng và giao dịch bị từ chối; nếu khớp, loại bỏ cả hai phần tử đỉnh. |
| 7 | `OP_CHECKSIG` | `[TRUE]` | Tính `SignatureHash` của giao dịch theo `SIGHASH_ALL` trên `scriptPubKey`, xác minh `<sig>` bằng `<pubKey>` và trả về `TRUE` (1). |

## 3. Luồng Xử lý Giao dịch P2PKH

![P2PKH Transaction Lifecycle on Bitcoin Testnet4](evidence/p2pkh/lifecycle_flow.svg)

Quy trình chi tiêu một UTXO dạng P2PKH thực hiện tuần tự qua 8 giai đoạn:

1. Sinh cặp khóa Sender và Receiver trên mạng Testnet, kiểm tra khóa bí mật nằm trong miền hợp lệ của `secp256k1`.
2. Khóa quỹ ban đầu bằng cách nhận coin thử nghiệm vào địa chỉ Sender.
3. Truy vấn danh sách UTXO khả dụng từ API Bitcoin Testnet4 và kiểm tra số tiền gửi tối thiểu đạt ngưỡng Dust Threshold (546 satoshis).
4. Thực hiện vòng lặp ước tính phí (2 sat/vB) và chọn UTXO cho đến khi số lượng input đầu vào hội tụ.
5. Kiểm tra phần tiền thừa `change`: nếu `change >= 546` satoshis thì tạo thêm output trả về Sender; nếu `change < 546` satoshis thì không tạo output tiền thừa để tránh lỗi dust và gộp phần dư vào phí giao dịch.
6. Dựng giao dịch, tính `SignatureHash` với cờ `SIGHASH_ALL` cho từng input và ký bằng Private Key tương ứng để tạo `scriptSig`.
7. Chạy `VerifyScript` cục bộ đối chiếu trực tiếp với `script_pubkey_hex` của từng UTXO đầu vào; nếu xác minh thất bại thì hủy giao dịch trước khi phát tán.
8. Serialize giao dịch sang định dạng raw hex, broadcast lên mạng Bitcoin Testnet4 và xác nhận giao dịch được ghi nhận vào block.

## 4. Kết quả Kiểm thử và Thực nghiệm trên Bitcoin Testnet4

### 4.1 Kết quả Kiểm thử Đơn vị

Bộ kiểm thử đơn vị cho module P2PKH sử dụng engine `VerifyScript` thực tế của `python-bitcoinlib`, đạt 21/21 test cases thành công:

| Nhóm kiểm thử | Kịch bản kiểm chứng | Kết quả thực tế | Trạng thái |
| :--- | :--- | :--- | :--- |
| Sinh và nạp khóa WIF | Sinh khóa ngẫu nhiên và tất định 32 bytes; từ chối byte sai độ dài, chuỗi toàn 0, giá trị lớn hơn hoặc bằng bậc đường cong `secp256k1`, và WIF của Mainnet | Sinh đúng địa chỉ Testnet tiền tố `m`/`n`; ném `InvalidKeyError` với toàn bộ đầu vào không hợp lệ | Đạt |
| Cấu trúc Script | Kiểm tra chuỗi opcode `OP_DUP OP_HASH160 <20B> OP_EQUALVERIFY OP_CHECKSIG` và cấu trúc `<sig> <pubKey>` | Đúng định dạng chuẩn; từ chối địa chỉ P2SH tiền tố `2`, chữ ký rỗng và Public Key sai độ dài | Đạt |
| Ký và xác minh đa input | Ký giao dịch gồm 2 input với 2 Private Key khác nhau; thử ký bằng khóa của bên thứ ba | `VerifyScript` chấp nhận giao dịch hợp lệ và từ chối chữ ký sai khóa | Đạt |
| Biên Dust Threshold và hội tụ phí | Kiểm tra ngưỡng tiền thừa 545 và 546 satoshis; gom 3 UTXO trị giá 10,000 satoshis để kiểm tra vòng lặp hội tụ phí; chặn đầu ra chính nhỏ hơn 546 satoshis | Không tạo dust output; phí giao dịch hội tụ chính xác theo 3 input đầu vào | Đạt |
| Kiểm tra khớp `script_pubkey_hex` | Truyền UTXO mang `script_pubkey_hex` không khớp với WIF dùng để ký | Hệ thống phát hiện sai lệch khi chạy `VerifyScript` và ném `ScriptVerificationError` | Đạt |

### 4.2 Kết quả Thực nghiệm trên Mạng Bitcoin Testnet4

Cả hai giao dịch Lock và Spend đều được thực thi thực tế trên mạng Bitcoin Testnet4 (BIP94) ngày 02/12/2026 và đã được xác nhận thành công trong cùng Block `164,355`:

| Hạng mục thực nghiệm | Giá trị ghi nhận thực tế |
| :--- | :--- |
| Mạng thực nghiệm | Bitcoin Testnet4 (BIP94) |
| Trạng thái xác nhận | Confirmed tại Block `164,355` (`0000000000000001e190f4eb0e607a2b3dcf0c0dcb47d8a2b0226054bbec7287`) |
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
| Tệp bằng chứng & Sơ đồ | [`testnet4_evidence.json`](evidence/p2pkh/testnet4_evidence.json), [`diagrams.html`](evidence/p2pkh/diagrams.html) |

## 5. Khó khăn, Hạn chế và Bài học Kinh nghiệm

### 5.1 Các vấn đề kỹ thuật đã giải quyết

1. Chuyển đổi từ Testnet3 sang Testnet4: Mạng Testnet3 gặp tình trạng bão block vượt mốc 5.39 triệu block và cạn nguồn faucet, trong khi các endpoint `/testnet/api` vẫn trỏ về Testnet3. Hệ thống đã đồng bộ URL API và Block Explorer sang `mempool.space/testnet4` để tránh truy vấn lệch chuỗi.
2. Thứ tự byte của TXID: Block Explorer hiển thị TXID theo chuẩn Big-Endian, còn cấu trúc `COutPoint` nội bộ của Bitcoin sử dụng Little-Endian. Việc chuyển đổi nhất quán giữa hai chuẩn đảm bảo giao dịch chi tiêu tham chiếu đúng UTXO nguồn.
3. Kiểm tra biên khóa `secp256k1` và Dust Threshold: Thư viện cấp thấp không tự từ chối scalar bằng 0 hoặc vượt quá bậc đường cong khi nạp byte thô, đồng thời các nút mạng sẽ từ chối giao dịch chứa đầu ra dưới 546 satoshis. Các lớp kiểm tra bổ sung đã chặn khóa ngoài miền `1 <= k < n` và gộp tiền thừa dưới ngưỡng dust vào phí giao dịch.

### 5.2 Hạn chế của P2PKH và Bài học rút ra

P2PKH phụ thuộc vào một Private Key duy nhất, tạo ra điểm lỗi đơn: mất khóa đồng nghĩa mất quyền chi tiêu vĩnh viễn, còn lộ khóa dẫn đến mất tài sản ngay lập tức. Hạn chế này là cơ sở để chuyển sang mô hình 2-of-2 P2SH Multisignature nhằm phân tán rủi ro.

Sau khi giao dịch Spend được xác nhận trong Block `164,355`, Public Key gốc của Sender (`03f074...7d8a`) đã được công bố công khai trong `scriptSig` trên chuỗi khối. Để duy trì lớp bảo vệ của hàm băm `HASH160`, địa chỉ đã từng chi tiêu không nên được tái sử dụng cho các giao dịch nhận giá trị lớn về sau.
