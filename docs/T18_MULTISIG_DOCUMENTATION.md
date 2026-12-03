# Tài liệu Chuyên đề Task 2: Giao dịch Đa chữ ký 2-of-2 P2SH Multisignature (`T18`)

> **Phạm vi tài liệu:** Tài liệu này trình bày cơ sở lý thuyết, thiết kế hệ thống, trạng thái ngăn xếp (Stack) khi thực thi Bitcoin Script, kết quả kiểm thử cục bộ (`T10`), kết quả thực nghiệm trên mạng **Bitcoin Testnet4** (`T14`), phân tích bảo mật và bài học kinh nghiệm cho **Task 2 – 2-of-2 Multisignature Transactions** (phụ trách: **Huy**).
>
> **Tuân thủ quy chế môn học (`Lab 02.pdf` – Mục 7):** Tài liệu hoàn toàn **không chèn mã nguồn lập trình**, chỉ sử dụng phân tích học thuật, ký hiệu opcode của Bitcoin Script, sơ đồ luồng/ngăn xếp và bảng số liệu.

---

## 1. Tổng quan về 2-of-2 Multisignature và Cơ chế P2SH (BIP-16)

### 1.1 Khái niệm Đa chữ ký (*M-of-N Multisignature*)
Trong giao dịch Bitcoin truyền thống (**P2PKH** – *Pay-to-Public-Key-Hash*), quyền chi tiêu một UTXO gắn liền với **duy nhất một cặp khóa mật mã** (1-of-1). Mô hình này tồn tại rủi ro điểm lỗi đơn (*Single Point of Failure*): nếu khóa riêng tư bị lộ, tài sản bị đánh cắp ngay lập tức; nếu khóa bị mất, tài sản mất vĩnh viễn.

**Multisignature (Multisig)** theo chuẩn **BIP-11** cho phép thiết lập điều kiện chi tiêu đòi hỏi ít nhất $M$ chữ ký hợp lệ từ tập gồm $N$ khóa công khai ($1 \le M \le N$). Trong phạm vi Lab 02, nhóm triển khai cấu hình **2-of-2 Multisig** ($M = 2, N = 2$):
- Một quỹ Bitcoin được khóa vào hai khóa công khai độc lập ($\text{pubKey}_1$ và $\text{pubKey}_2$).
- Để mở khóa và chi tiêu UTXO này, giao dịch chi tiêu bắt buộc phải đính kèm **cả hai chữ ký số ECDSA hợp lệ** được tạo ra từ hai khóa riêng tư tương ứng ($\text{privKey}_1$ và $\text{privKey}_2$). Thiếu một trong hai chữ ký hoặc sai khóa đều bị mạng Bitcoin từ chối.

### 1.2 Tại sao cần Pay-to-Script-Hash (P2SH – BIP-16)?
Nếu nhúng trực tiếp kịch bản đa chữ ký (*Bare Multisig*) vào đầu ra giao dịch (`scriptPubKey`), người gửi phải biết và lưu toàn bộ các khóa công khai vào tập UTXO (*UTXO set*) của toàn mạng lưới, gây phình to kích thước `scriptPubKey`, làm lộ điều kiện chi tiêu trước khi tiêu tiền và buộc **người gửi** gánh thêm phí lưu trữ kịch bản phức tạp.

Chuẩn **P2SH (BIP-16)** giải quyết vấn đề trên bằng cách đảo ngược trách nhiệm lưu trữ kịch bản:
1. **Khi khóa quỹ (*Locking*):** Toàn bộ kịch bản đa chữ ký gọi là **Redeem Script** được băm bằng `HASH160` ($\text{RIPEMD-160}(\text{SHA-256}(\text{redeemScript}))$) để tạo thành một chuỗi 20 bytes (*Script Hash*), sau đó mã hóa Base58Check với byte phiên bản Testnet `0xC4` (196) thành **Địa chỉ P2SH** bắt đầu bằng ký tự `2`. Đầu ra `scriptPubKey` chỉ lưu giá trị băm 20 bytes này.
2. **Khi mở khóa quỹ (*Unlocking*):** **Người chi tiêu** có trách nhiệm cung cấp cả chữ ký lẫn nguyên bản `redeemScript` trong phần đầu vào (`scriptSig`). Các nút mạng Bitcoin sẽ kiểm tra tính toàn vẹn của `redeemScript` thông qua giá trị băm trước khi thực thi các điều kiện bên trong nó.

### 1.3 Bảng so sánh P2PKH, Bare Multisig và P2SH 2-of-2 Multisig

| Tiêu chí so sánh | P2PKH (Task 1) | Bare Multisig (2-of-2) | P2SH 2-of-2 Multisig (Task 2) |
| :--- | :--- | :--- | :--- |
| **Tiền tố địa chỉ Testnet** | `m` hoặc `n` | Không có địa chỉ chuẩn ngắn | `2` |
| **Kích thước `scriptPubKey`** | 25 bytes cố định | ~71 bytes (chứa 2 pubkey 33B) | **23 bytes cố định** |
| **Quyền riêng tư trước khi tiêu** | Chỉ lộ `pubKeyHash` | Lộ toàn bộ cấu trúc 2-of-2 và pubkeys | **Ẩn hoàn toàn điều kiện chi tiêu** |
| **Gánh nặng phí kịch bản** | Thấp | Người gửi chịu | Chuyển sang người nhận khi mở khóa |
| **Phân tách trách nhiệm** | 1 chủ thể duy nhất | Người gửi phải cấu hình script dài | Người gửi chỉ cần 1 địa chỉ `2...` |

---

## 2. Cấu trúc Kịch bản và Cơ chế Thực thi 2 Pha trên Stack

### 2.1 Thành phần kịch bản của ví 2-of-2 P2SH Multisig
- **Redeem Script (71 bytes với 2 compressed public keys 33 bytes):**
  ```text
  OP_2 <pubKey1 (33 bytes)> <pubKey2 (33 bytes)> OP_2 OP_CHECKMULTISIG
  ```
- **Locking Script (`scriptPubKey` – 23 bytes):**
  ```text
  OP_HASH160 <scriptHash (20 bytes)> OP_EQUAL
  ```
  Trong đó: $\text{scriptHash} = \text{RIPEMD-160}(\text{SHA-256}(\text{redeemScript}))$.
- **Unlocking Script (`scriptSig` – 219 bytes trong giao dịch thực nghiệm Testnet4):**
  ```text
  OP_0 <sig1> <sig2> <serialized redeemScript>
  ```
  *(Chữ ký $\text{sig}_1, \text{sig}_2$ được nối thêm 1 byte cờ `SIGHASH_ALL = 0x01` ở cuối để cam kết toàn bộ đầu vào và đầu ra của giao dịch).*

### 2.2 Cơ chế đánh giá 2 Pha của Bitcoin Virtual Machine

![2-of-2 P2SH Multisig Script Stack Execution](evidence/multisig/stack_execution.svg)

Khi xác minh đầu vào của một giao dịch P2SH (với cờ chuẩn `SCRIPT_VERIFY_P2SH`), máy ảo Bitcoin không gộp thẳng như P2PKH mà thực thi qua **hai pha tách biệt** trên ngăn xếp (Stack):

#### Pha 1: Xác thực cam kết băm của Redeem Script (`scriptSig` + `scriptPubKey`)
Mục tiêu của Pha 1 là chứng minh `redeemScript` mà người chi tiêu cung cấp khớp chính xác với `<scriptHash>` đã khóa trong UTXO.

| Bước | Lệnh đang thực thi | Trạng thái Stack (từ đáy $\rightarrow$ đỉnh) | Diễn giải |
| :---: | :--- | :--- | :--- |
| **1** | Đẩy dữ liệu từ `scriptSig` | `[OP_0, sig1, sig2, <redeemScript>]` | Nạp phần tử giả `OP_0`, hai chữ ký và chuỗi byte `redeemScript` lên ngăn xếp. |
| **2** | `OP_HASH160` *(từ `scriptPubKey`)* | `[OP_0, sig1, sig2, HASH160(<redeemScript>)]` | Lấy phần tử trên cùng (`<redeemScript>`) băm SHA-256 rồi RIPEMD-160. |
| **3** | Đẩy `<scriptHash>` | `[OP_0, sig1, sig2, calcHash, <scriptHash>]` | Đẩy mã băm 20 bytes được lưu trong `scriptPubKey` lên đỉnh Stack. |
| **4** | `OP_EQUAL` | `[OP_0, sig1, sig2, TRUE]` | So sánh hai mã băm; nếu khác nhau, giao dịch lập tức bị từ chối. |
| **5** | Kết thúc Pha 1 | `[OP_0, sig1, sig2]` | Máy ảo kiểm tra đỉnh Stack là `TRUE`, sau đó khôi phục trạng thái trước khi chạy `scriptPubKey` (giữ lại `[OP_0, sig1, sig2]`) để bước vào Pha 2. |

#### Pha 2: Giải tuần tự và thực thi Redeem Script
Mục tiêu của Pha 2 là thực thi các điều kiện bên trong `<redeemScript>` trên phần ngăn xếp còn lại `[OP_0, sig1, sig2]`.

| Bước | Lệnh bên trong `redeemScript` | Trạng thái Stack (từ đáy $\rightarrow$ đỉnh) | Diễn giải |
| :---: | :--- | :--- | :--- |
| **6** | Trạng thái đầu Pha 2 | `[OP_0, sig1, sig2]` | Dữ liệu chữ ký được giữ lại từ `scriptSig`. |
| **7** | `OP_2` | `[OP_0, sig1, sig2, 2]` | Đẩy số lượng chữ ký yêu cầu ($M = 2$). |
| **8** | `<pubKey1>`, `<pubKey2>` | `[OP_0, sig1, sig2, 2, pubKey1, pubKey2]` | Đẩy lần lượt hai khóa công khai 33 bytes lên Stack. |
| **9** | `OP_2` | `[OP_0, sig1, sig2, 2, pubKey1, pubKey2, 2]` | Đẩy tổng số khóa công khai ($N = 2$). |
| **10** | `OP_CHECKMULTISIG` | `[TRUE]` | Lấy $N=2$ pubkeys, $M=2$ chữ ký **và thêm 1 phần tử giả `OP_0` ở đáy**, xác minh từng chữ ký ECDSA theo đúng thứ tự trên giá trị băm giao dịch (`SignatureHash` tính theo `redeemScript`). |

### 2.3 Giải thích hai điểm kỹ thuật cốt lõi trong 2-of-2 Multisig

1. **Lỗi lịch sử Off-by-One của `OP_CHECKMULTISIG` và phần tử giả `OP_0`:**
   Trong mã nguồn gốc của Bitcoin Core, vòng lặp của opcode `OP_CHECKMULTISIG` gặp lỗi đếm lệch 1 phần tử (*off-by-one bug*), dẫn đến việc pop dư đúng **1 phần tử** khỏi ngăn xếp sau khi đã lấy đủ $N$ khóa công khai và $M$ chữ ký. Vì việc sửa trực tiếp opcode này sẽ gây chia tách mạng (*hard fork*), giao thức Bitcoin giữ nguyên hành vi và quy định mọi `scriptSig` sử dụng `OP_CHECKMULTISIG` **bắt buộc phải chèn thêm 1 phần tử đệm đứng đầu**. Theo quy tắc chuẩn **NULLDUMMY (BIP-147)**, phần tử đệm này phải là `OP_0` (mảng byte rỗng) để ngăn ngừa lỗi biến đổi mã giao dịch (*transaction malleability*). Nếu thiếu `OP_0`, Stack bị thiếu phần tử và giao dịch thất bại ngay lập tức.

2. **Bắt buộc đồng bộ thứ tự chữ ký (`sig1`, `sig2`) với khóa công khai (`pubKey1`, `pubKey2`):**
   Opcode `OP_CHECKMULTISIG` duyệt các chữ ký và khóa công khai **theo đúng thứ tự tuyến tính từ đầu đến cuối** (không quay lui). Do đó, trong `scriptSig`, chữ ký thứ nhất phải tương ứng với `pubKey1` và chữ ký thứ hai phải tương ứng với `pubKey2`. Nếu đảo ngược `sig2` lên trước `sig1` trong ví 2-of-2, `OP_CHECKMULTISIG` sẽ báo xác minh thất bại. Trong hệ thống của nhóm, dịch vụ Multisig chủ động trích xuất thứ tự cặp khóa từ `redeemScript` trước khi ký để đảm bảo không bao giờ xảy ra sai lệch thứ tự kể cả khi người dùng truyền khóa không theo thứ tự.

---

## 3. Thiết kế Luồng Nghiệp vụ trong Hệ thống

![2-of-2 P2SH Multisig Transaction Lifecycle on Bitcoin Testnet4](evidence/multisig/lifecycle_flow.svg)

Trong kiến trúc chung của dự án (**Dependency Inversion**), module Multisignature (`T05`) đóng vai trò xử lý logic mật mã 2-of-2 P2SH và phối hợp với module Core (`T03`) thông qua giao diện trừu tượng nhằm thao tác UTXO, ước tính phí, tạo đầu vào/đầu ra, kiểm tra cục bộ và phát tán giao dịch theo 8 bước:

1. Sinh 2 cặp khóa Private/Public ngẫu nhiên trên đường cong `secp256k1` ($1 \le k < n$), dựng `redeemScript` 2-of-2 dài 71 bytes, băm `HASH160` và mã hóa thành địa chỉ P2SH Testnet (bắt đầu bằng `2`).
2. Nạp tBTC4 từ faucet vào địa chỉ P2SH để tạo UTXO nguồn bị khóa bởi `scriptPubKey` (`OP_HASH160 <scriptHash> OP_EQUAL`).
3. Truy vấn UTXO khả dụng từ API Bitcoin Testnet4 và kiểm tra số tiền gửi đạt tối thiểu ngưỡng dust (**546 satoshis**).
4. Ước tính phí giao dịch riêng cho P2SH 2-of-2 (~297 vbytes mỗi đầu vào, lớn gấp đôi đầu vào P2PKH ~148 vbytes do `scriptSig` chứa 2 chữ ký DER và `redeemScript`) với đơn giá 2 sat/vB, lặp chọn UTXO đến khi số input ổn định.
5. Nếu tiền thừa (`change`) $\ge$ 546 satoshis, tạo thêm một đầu ra tiền thừa trả về lại chính địa chỉ P2SH; nếu nhỏ hơn 546 satoshis, gộp phần dư vào phí thợ đào để tránh bị nút mạng từ chối lỗi *dust*.
6. Dựng giao dịch, tính `SignatureHash` trên chính **`redeemScript`** với cờ `SIGHASH_ALL`, dùng cả hai khóa riêng ký theo đúng thứ tự và đóng gói `scriptSig` bắt đầu bằng `OP_0`.
7. Tự xác minh cục bộ mọi đầu vào bằng máy ảo Bitcoin Script (`VerifyScript` với cờ `SCRIPT_VERIFY_P2SH`); nếu sai lệch, chặn giao dịch trước khi phát tán.
8. Chuyển giao dịch sang dạng raw hex và phát tán lên mạng Bitcoin Testnet4.

---

## 4. Kết quả Kiểm thử Cục bộ (`T10`) và Thực nghiệm Testnet4 (`T14`)

### 4.1 Kết quả Kiểm thử Đơn vị Cục bộ (`T10`)
Bộ kiểm thử đơn vị (17 test cases) cho module Multisig đã được thực thi bằng `pytest` kết hợp với engine `VerifyScript` thật của thư viện `python-bitcoinlib` (bật cờ `SCRIPT_VERIFY_P2SH`), bao phủ cả luồng chuẩn và các kịch bản biên/tấn công:

| Nhóm kiểm thử | Kịch bản kiểm chứng | Kết quả kỳ vọng | Trạng thái |
| :--- | :--- | :--- | :---: |
| **Sinh ví & Địa chỉ P2SH** | Sinh ví tất định & ngẫu nhiên; kiểm tra tiền tố Testnet `2...`, WIF `c...`, compressed pubkey 33B | Đúng chuẩn Testnet; từ chối seed sai độ dài, toàn 0, $\ge n$, hoặc 2 seed trùng nhau | Đạt |
| **Cấu trúc Redeem & Locking Script** | Kiểm tra opcode `OP_2 <pub1> <pub2> OP_2 OP_CHECKMULTISIG` (71B) và `OP_HASH160 <20B> OP_EQUAL` (23B) | Đúng cấu trúc; từ chối khóa công khai không nằm trên đường cong `secp256k1` hoặc địa chỉ P2PKH | Đạt |
| **Cấu trúc Unlocking Script** | Kiểm tra `OP_0` đứng đầu, theo sau là 2 chữ ký và `redeemScript` | Đúng cấu trúc; từ chối chữ ký rỗng hoặc `redeemScript` vượt quá 520 bytes | Đạt |
| **Ký & Xác minh 2 chữ ký** | Giao dịch 1 input, 2 inputs, và trường hợp truyền ngược thứ tự khóa `[priv2, priv1]` | Hệ thống tự căn chỉnh theo `redeemScript`; vượt qua `VerifyScript` thật | Đạt |
| **Kịch bản bảo mật âm tính** | Thiếu chữ ký thứ 2; thiếu `OP_0`; đảo thứ tự `sig2, sig1`; sửa đổi số tiền output; `redeemScript` sai hash | Toàn bộ bị `VerifyScript` hoặc lớp kiểm tra từ chối (`is_valid = False`) | Đạt |
| **Luồng chi tiêu trọn gói** | Chi tiêu có tiền thừa (`change`), chi tiêu sát ngưỡng dust (`< 546` sats), chi tiêu toàn bộ (`sweep` 1 output), gom nhiều UTXO | Hạch toán chính xác từng satoshi, không tạo dust output, tự xác minh trước khi trả về | Đạt |

### 4.2 Kết quả Thực nghiệm trên Mạng Bitcoin Testnet4 (`T14`)

Hai giao dịch Lock (nạp từ Testnet4 faucet) và Spend (chi tiêu từ địa chỉ 2-of-2 P2SH bằng 2 chữ ký hợp lệ) được thực thi trực tiếp trên mạng **Bitcoin Testnet4 (BIP-94)** ngày 02/12/2026 và đã được xác nhận trong **Block 164,451**:

| Hạng mục thực nghiệm | Giá trị ghi nhận thực tế |
| :--- | :--- |
| **Mạng thực nghiệm** | Bitcoin Testnet4 (BIP-94) |
| **Trạng thái xác nhận trên mạng** | **Confirmed tại Block 164,451** (`000000000000000095088054b3b87a2662dec546afdcf889793fc162893a5988`, `block_time = 1796233683`, phát tán qua `MempoolTestnetAPI`, `is_mock = false`) |
| **Địa chỉ P2SH 2-of-2 Multisig** | `2N73L8xq9UEa2wHrztDbTTXqt95ParZFJz5` |
| **Public Key 1 (33 bytes)** | `026da8af7182d93eaa366f0f85faff77b26ee97737c33a96baaf5209cc08c2dbb8` |
| **Public Key 2 (33 bytes)** | `025ea92657f27ae8a453c754888b6dab662d23b0f470b4cabf996db5e7cc31aa25` |
| **Redeem Script (Hex, 71 bytes)** | `5221026da8af7182d93eaa366f0f85faff77b26ee97737c33a96baaf5209cc08c2dbb821025ea92657f27ae8a453c754888b6dab662d23b0f470b4cabf996db5e7cc31aa2552ae` |
| **Locking Script (`scriptPubKey`, 23 bytes)** | `a9149751e7244489945322858772dbbf3f0faca7d2b487` |
| **Địa chỉ Receiver (P2PKH)** | `mnPG9MMDUiECewLRh1VhvAgcF3x5nQd1cX` |
| **Lock TXID (Faucet $\rightarrow$ P2SH)** | `970e0b7fb693f2163af680760c77300738b09f2113abe7f9e63e89bb998b331d` |
| **Lock Output** | `vout = 1`, giá trị **318,848 satoshis** (`0.00318848 tBTC4`) |
| **Spend TXID (P2SH $\rightarrow$ Receiver)** | `6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba` |
| **Output 0 (Receiver)** | **100,000 satoshis** (`0.00100000 tBTC4`) |
| **Output 1 (Change về lại P2SH)** | **218,098 satoshis** (`0.00218098 tBTC4`) |
| **Phí giao dịch & Kích thước** | **750 satoshis**, **335 vbytes** (~2.24 sat/vB) |
| **Phương trình cân bằng UTXO** | `318,848 = 100,000 + 218,098 + 750` satoshis |
| **Block Explorer (Lock TX)** | https://mempool.space/testnet4/tx/970e0b7fb693f2163af680760c77300738b09f2113abe7f9e63e89bb998b331d |
| **Block Explorer (Spend TX)** | https://mempool.space/testnet4/tx/6c683b7916804b5d00bca1cb86cd4bf1dce1e7b6e7dfcc9411a704170453d0ba |
| **Tệp bằng chứng lưu trữ** | `docs/evidence/multisig/testnet4_evidence.json` |

---

## 5. Phân tích Bảo mật, Ứng dụng Thực tế và Bài học Kinh nghiệm

### 5.1 Giá trị bảo mật & Ứng dụng thực tế của 2-of-2 Multisig
1. **Đồng quản trị tài sản doanh nghiệp (*Shared Treasury*):** Hai đồng sáng lập hoặc hai phòng ban (Kế toán và Giám đốc) mỗi bên giữ một khóa riêng; không cá nhân nào có thể tự ý chuyển tiền đơn phương.
2. **Bảo mật đa thiết bị / Xác thực 2 yếu tố (*2FA Wallet*):** Một khóa lưu trên máy tính cá nhân, khóa còn lại lưu trên ví phần cứng hoặc điện thoại. Kẻ tấn công chiếm được một thiết bị vẫn không thể đánh cắp Bitcoin.
3. **Nền tảng cho kênh thanh toán Layer 2 (*Lightning Network*):** Kênh thanh toán hai chiều được mở bằng cách hai bên cùng khóa vốn vào một địa chỉ **2-of-2 Multisig**, đảm bảo mọi giao dịch cập nhật số dư đều phải có sự đồng thuận của cả hai phía.

### 5.2 Hạn chế của mô hình 2-of-2 và Khuyến nghị mở rộng
- **Rủi ro mất khả năng chi tiêu vĩnh viễn:** Vì yêu cầu đủ $2/2$ chữ ký, nếu **một trong hai** khóa riêng bị mất hoặc một bên từ chối hợp tác ký (*uncooperative party*), toàn bộ số Bitcoin bị khóa trong địa chỉ P2SH sẽ **kẹt vĩnh viễn**.
- **Giải pháp thực tế:** Với các hệ thống ký quỹ (*Escrow*) hoặc lưu trữ dài hạn, thực tế thường dùng mô hình **2-of-3 Multisig** (có thêm trọng tài thứ ba giữ khóa dự phòng) để vừa chống gian lận đơn phương, vừa có phương án khôi phục khi một bên mất khóa.
- **Giới hạn kích thước P2SH:** Bitcoin quy định độ dài tối đa của một phần tử đẩy lên Stack là **520 bytes**, giới hạn số lượng khóa công khai tối đa trong một P2SH Multisig chuẩn.

### 5.3 Khó khăn khi triển khai & Bài học rút ra
1. **Lỗi thiếu `OP_0` khi xây dựng `scriptSig`:** Nếu bỏ qua `OP_0` đứng đầu, `VerifyScript` báo lỗi thiếu phần tử hoặc vi phạm quy tắc `NULLDUMMY`. Qua đó hiểu sâu cơ chế tương thích ngược (*soft-fork* vs *hard-fork*) trong lịch sử phát triển giao thức Bitcoin.
2. **Nhầm lẫn `scriptPubKey` và `redeemScript` khi tính `SignatureHash`:** Khác với P2PKH băm theo `scriptPubKey`, P2SH bắt buộc truyền chính **`redeemScript`** làm tham số `scriptCode` cho `SignatureHash`. Nếu truyền `scriptPubKey` (`OP_HASH160 ... OP_EQUAL`), chữ ký sinh ra sẽ bị toàn mạng lưới từ chối.
3. **Thứ tự chữ ký và chiều byte `txid`:** Khi tạo đầu vào giao dịch phải đảo byte `txid` từ Big-Endian (Explorer) sang Little-Endian (nội bộ Bitcoin), đồng thời phải căn chỉnh chữ ký khớp đúng thứ tự khóa công khai trong `redeemScript` trước khi đóng gói giao dịch.
4. **Chọn mạng Testnet4 đồng bộ với hệ sinh thái nhóm:** Khi kiểm tra thực tế, `mempool.space/testnet4/api` gặp hiện tượng chặn faucet yêu cầu tài khoản GitHub đặc biệt hoặc gián đoạn mạng cục bộ; việc phối hợp chọn đúng sổ cái Bitcoin Testnet4 (BIP-94) và sử dụng faucet công khai chuẩn Testnet4 đảm bảo toàn bộ dữ liệu UTXO của Task 1 và Task 2 thống nhất trên cùng một chuỗi khối.
5. **Lớp tương thích đa nền tảng:** Trên môi trường Windows với Python 3.14 và OpenSSL 3.x, `python-bitcoinlib` gặp lỗi nạp thư viện động và thuật toán `RIPEMD-160`. Nhờ lớp tương thích tập trung ở lõi hệ thống, module Multisig vận hành ổn định giữa các máy thành viên.

---

## 6. Tài liệu Tham khảo

1. Antonopoulos, A. M. (2017). *Mastering Bitcoin: Programming the Open Blockchain* (2nd ed.). O'Reilly Media (Chương 6 & 7: Transactions, Advanced Scripts & P2SH).
2. Bitcoin Improvement Proposal **BIP-11**: *M-of-N Standard Transactions* — https://github.com/bitcoin/bips/blob/master/bip-0011.mediawiki
3. Bitcoin Improvement Proposal **BIP-16**: *Pay to Script Hash* — https://github.com/bitcoin/bips/blob/master/bip-0016.mediawiki
4. Bitcoin Improvement Proposal **BIP-147**: *Dealing with dummy stack element malleability (NULLDUMMY)* — https://github.com/bitcoin/bips/blob/master/bip-0147.mediawiki
5. Bitcoin Developer Reference — *Transactions, P2SH & Script Opcodes* — https://developer.bitcoin.org/devguide/transactions.html
6. `python-bitcoinlib` Documentation & Source — https://github.com/petertodd/python-bitcoinlib
7. Tài liệu đặc tả kiến trúc nội bộ nhóm: `docs/ARCHITECTURE_AND_CONTRACTS.md` và đề bài `Lab 02.pdf`.
