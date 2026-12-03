# Kế hoạch hoàn thành T12 — Security Experiment

**Phụ trách:** Khánh · **Hạn:** 02/12 · **Trạng thái:** Đã thực thi, chờ review PR · **Nhánh làm việc:** `feat/khanh-security`

Kết quả đã ghi trong [báo cáo thực nghiệm T12](T12_SECURITY_EXPERIMENT.md). Các bước dưới đây ghi lại kế hoạch và tiêu chí nghiệm thu.

## 1. Mục tiêu và ngữ cảnh hiện tại

Thực thi bộ kịch bản kiểm thử bảo mật đã xây dựng ở [T07](T07_PLAN.md) sau khi các module `T03–T06` và `T11` đã được tích hợp lên `origin/main`, ghi nhận raw results vào `docs/evidence/`, và phân tích chi tiết nguyên nhân giao dịch/script không hợp lệ ở mức Bitcoin Script & Stack để làm đầu vào cho `T20`.

- **Phụ thuộc T07 và T11.** T12 dùng bộ kịch bản T07 trên bản tích hợp T11 để xác minh script offline bằng `VerifyScript` với cờ `SCRIPT_VERIFY_P2SH`. Minh chứng broadcast và TXID trên Testnet thuộc T13/T14.
- **Quyền sở hữu file (chống merge conflict):**
  - Chỉnh sửa code/test: `tests/security/test_security.py` *(không tự ý sửa `src/interfaces.py`, `src/models.py`, `src/exceptions.py` hay module của thành viên khác)*.
  - Lưu kế hoạch, raw results & phân tích: `docs/T12_PLAN.md`, `docs/evidence/t12_*`, `docs/T12_SECURITY_EXPERIMENT.md`.

---

## 2. Các bước triển khai chi tiết

### Bước 1 — Đồng bộ code tích hợp từ `origin/main` vào `feat/khanh-security`
Trước khi triển khai, `feat/khanh-security` đang ở commit T07 (`4ec6375`), trong khi `origin/main` (`6033bb1`) đã có `BitcoinCoreService` (`T03`), `P2PKHService` (`T04`), `MultisigService` (`T05`) và CLI `security-audit` (`T06`, `T11`).

- [x] Kiểm tra cây làm việc sạch trên `feat/khanh-security` (`git status`).
- [x] Cập nhật nhánh `main` local từ `origin/main` (`git checkout main && git pull origin main`).
- [x] Merge `main` vào `feat/khanh-security` (`git checkout feat/khanh-security && git merge main`), xử lý xung đột nếu có.
- [x] Chạy thử toàn bộ `pytest` sau khi merge để xác nhận nền tảng `T03–T11` ổn định trên môi trường `.venv`.

### Bước 2 — Mở rộng bộ test tích hợp trong `tests/security/test_security.py`
Giữ nguyên toàn bộ 8 test T07 dùng `MockCoreBitcoinService`, đồng thời bổ sung nhóm test tích hợp sau `T03–T06` ngay trong `tests/security/test_security.py` (không sửa code của các module khác):

- [x] **2.1. Khai báo fixtures dùng service thật (offline, không cần mạng):**
  - [x] Fixture `real_core` khởi tạo `BitcoinCoreService(config=app_config)` (hoặc `DEFAULT_CONFIG`).
  - [x] Fixture `real_security_service(real_core)` khởi tạo `SecurityScenarioService(core_service=real_core)`.
  - [x] Fixture `real_p2pkh(real_core)` khởi tạo `P2PKHService(core_service=real_core)` và `real_multisig(real_core)` khởi tạo `MultisigService(core_service=real_core)`.
- [x] **2.2. Kiểm chứng `SecurityScenarioService` chạy trên `BitcoinCoreService` thật (`T03`):**
  - [x] Viết test xác nhận 2 ca đối chứng `verify_valid_p2pkh_control()` và `verify_valid_multisig_control()` trên `real_security_service` đều trả `is_valid is True`, `error_reason is None`, `script_sig_hex` & `script_pubkey_hex` không rỗng (và `redeem_script_hex` không rỗng với P2SH).
  - [x] Chạy bốn ca âm qua `SecurityScenarioService` với từng core. Mỗi ca phải trả `is_valid=False` và có lý do từ chối. Khi hai lần chạy tự ký giao dịch, so các trường ổn định gồm `scenario_name`, `is_valid`, loại lỗi (hoặc `None` cho đối chứng), `script_pubkey_hex` và `redeem_script_hex`. Lưu nguyên `script_sig_hex` và `error_reason` của lần chạy làm bằng chứng. Chữ ký có thể khác dù khóa và giao dịch giống nhau. Nếu cần đối chiếu từng byte, ký một lần rồi đưa cùng giao dịch, input index và cặp script vào cả hai verifier.
- [x] **2.3. Đối chiếu với giao dịch thật tạo từ `P2PKHService` (`T04`) & `MultisigService` (`T05`):**
  - [x] **P2PKH đối chứng + 2 biến thể lỗi từ `P2PKHService`:**
    - [x] Tạo keypair Alice (`DETERMINISTIC_SEEDS["alice_p2pkh"]`) và Mallory (`DETERMINISTIC_SEEDS["mallory_attacker"]`) qua `real_p2pkh.generate_keypair(...)`, locking script qua `real_p2pkh.build_locking_script(alice.address)`.
    - [x] Dựng `txin` (`real_core.create_txin(MOCK_DEFAULT_TXID_P2PKH, 0)`), `txout` (`real_core.create_txout(9000, alice.address)`), ký bằng `real_p2pkh.create_signed_transaction([txin], [txout], [CBitcoinSecret(alice.private_key_wif)])` → chạy `real_core.verify_input_script(tx.vin[0].scriptSig, locking_alice, tx, 0)` và assert `is_valid is True`.
    - [x] Biến thể A — chữ ký sai. Trên chính giao dịch đối chứng, dùng khóa Mallory ký `SignatureHash(locking_alice, tx, 0, SIGHASH_ALL)` rồi nối byte `SIGHASH_ALL`. Dùng `real_p2pkh.build_unlocking_script` ghép chữ ký đó với public key Alice. Xác minh cùng input và locking script Alice. Bước so hash public key phải thành công, còn chữ ký phải bị từ chối tại `OP_CHECKSIG`.
    - [x] Biến thể lỗi B (public key sai từ `P2PKHService`): lấy `sig_alice` hợp lệ, ghép `real_p2pkh.build_unlocking_script(sig_alice, bytes.fromhex(mallory.public_key_hex))` → verify qua `real_core.verify_input_script` và assert `is_valid is False` + `error_reason` có `VerifyOpFailedError`.
  - [x] **2-of-2 P2SH Multisig đối chứng + 2 biến thể lỗi từ `MultisigService`:**
    - [x] Tạo ví 2-of-2 `(k1, k2)` (`DETERMINISTIC_SEEDS["multisig_signer_1"]`, `["multisig_signer_2"]`) qua `real_multisig.generate_2of2_wallet(...)`, lấy `redeem_real`, `locking_real = real_multisig.build_locking_script(wallet.p2sh_address)`.
    - [x] Ký giao dịch hợp lệ bằng `real_multisig.create_signed_transaction([txin], [txout], [priv1, priv2], redeem_real)` → verify qua `real_core.verify_input_script(tx.vin[0].scriptSig, locking_real, tx, 0)` và assert `is_valid is True`.
    - [x] Biến thể lỗi C (thiếu 1 chữ ký từ `MultisigService`): tách `sig1` từ `tx.vin[0].scriptSig` hợp lệ, dựng `CScript([OP_0, sig1, redeem_real])` → verify qua `real_core.verify_input_script` và assert `is_valid is False` + `error_reason` có `ArgumentsInvalidError`.
    - [x] Biến thể lỗi D (sai redeem script từ `MultisigService`): tạo `fake_redeem = real_multisig.create_2of2_redeem_script(pub1, pub_mallory)`, ghép `real_multisig.build_unlocking_script(sig1, sig2, fake_redeem)` với `locking_real` → verify qua `real_core.verify_input_script` và assert `is_valid is False` + `error_reason` có `VerifyScriptError`.
- [x] **2.4. Kiểm tra luồng CLI `security-audit` (`T06`):**
  - [x] Gọi `src.cli.main.main(["--mock", "security-audit"])` và `src.cli.main.main(["security-audit"])` (dùng `capsys` của pytest).
  - [x] Assert cả hai trả exit code `0`, `stderr` rỗng, `stdout` parse JSON hợp lệ với `network == DEFAULT_CONFIG.network`, `mode` lần lượt là `"mock"` và `DEFAULT_CONFIG.network`.
  - [x] Assert `payload["scenarios"]` có đúng 4 phần tử theo thứ tự `["wrong_signature_p2pkh", "invalid_pubkey_p2pkh", "missing_signature_multisig", "mismatched_redeem_script"]`, tất cả đều có `is_valid is False`, `error_reason` khác rỗng, và 2 ca multisig có `redeem_script_hex` khác rỗng.

### Bước 3 — Thực thi security tests & lưu raw results vào `docs/evidence/`
Thực thi đầy đủ các lệnh kiểm thử sau khi hoàn tất Bước 2 và lưu raw artifacts với tiền tố `t12_` (tránh trùng file `T13`, `T14` của Nguyên và Huy):

- [x] **3.1. Chạy Pytest suite và lưu log kết quả (`docs/evidence/t12_pytest_output.log`):**
  - [x] Chạy `/home/chung/.venv/bin/python -m pytest tests/test_contracts_and_mocks.py tests/security -v --tb=short` và ghi toàn bộ output vào `docs/evidence/t12_pytest_output.log`.
  - [x] Kiểm tra log đạt `100% PASSED`, `0 failed`, `0 skipped`; ghi nhận tổng số test và thời gian thực thi.
- [x] **3.2. Chạy CLI `security-audit` và lưu JSON output (`docs/evidence/t12_cli_security_audit.json`):**
  - [x] Chạy `/home/chung/.venv/bin/python -m src.cli.main security-audit > docs/evidence/t12_cli_security_audit.json` (chế độ real `BitcoinCoreService`, offline).
  - [x] Chạy `python -m src.cli.main --mock security-audit` và đối chiếu bốn ca âm theo các trường ổn định ở bước 2.2. CLI mặc định dùng `SecurityScenarioService(BitcoinCoreService)` khi cấu hình tắt mock. CLI `--mock` dùng `MockSecurityScenarioService(MockCoreBitcoinService)`.
- [x] **3.3. Xuất raw evaluation matrix đầy đủ 6 ca (`docs/evidence/t12_security_results.json`):**
  - [x] Chạy script Python ngắn gọi `SecurityScenarioService(BitcoinCoreService())` cho cả **2 đối chứng hợp lệ + 4 ca âm tính**, đồng thời đối chiếu với `P2PKHService`/`MultisigService` và `MockCoreBitcoinService`.
  - [x] Ghi nhánh, commit, thời gian chạy, network, engine và cờ xác minh. Với từng ca, ghi `scenario_name`, `category`, `expected_valid`, `is_valid`, `script_sig_hex`, `script_pubkey_hex`, `redeem_script_hex`, `error_reason` và `matches_mock`. Tính `matches_mock` bằng cách đối chiếu các trường ổn định ở bước 2.2 giữa hai lần chạy cùng `SecurityScenarioService` với core thật và mock core.
- [x] **3.4. Kiểm tra an toàn bằng chứng:**
  - [x] Rà soát 3 tệp trong `docs/evidence/` (`t12_pytest_output.log`, `t12_cli_security_audit.json`, `t12_security_results.json`) xác nhận chỉ chứa dữ liệu test xác định từ `DETERMINISTIC_SEEDS`, không chứa `.env`, WIF thật hay khóa có tBTC.
  - [x] Kiểm tra `git status` để chắc chắn các tệp raw result được git track hợp lệ (không bị `.gitignore` chặn).

### Bước 4 — Phân tích nguyên nhân giao dịch / script không hợp lệ (`docs/T12_SECURITY_EXPERIMENT.md`)
Lập tài liệu tổng hợp kết quả thực nghiệm và phân tích cơ chế Stack/Opcode của Bitcoin VM (tuân thủ quy chế mục 7 trong `Lab 02.pdf`: **không chèn source code** để tái sử dụng trực tiếp cho `T20` và `Report.pdf`):

- [x] Lập bảng sáu dòng với kết quả kỳ vọng, kết quả service/pytest trên từng core, kết quả CLI mặc định và CLI `--mock`. Hai đối chứng lấy bằng chứng từ service/pytest và ghi `N/A` ở cả hai cột CLI. Bốn ca âm lấy thêm kết quả quan sát từ hai lệnh CLI ở bước 3.2.
- [x] Mô tả luồng thực thi Stack chuẩn của 2 giao dịch đối chứng (`valid_p2pkh_control` và `valid_multisig_2of2_control`).
- [x] Phân tích nguyên nhân thất bại ở mức opcode/stack cho từng kịch bản lỗi:
  - [x] `wrong_signature_p2pkh`: qua `OP_DUP OP_HASH160 <pubKeyHash> OP_EQUALVERIFY` vì giữ đúng public key của Alice, nhưng `OP_CHECKSIG` xác thực ECDSA thất bại nên đẩy `False` lên stack (`VerifyScriptError: scriptPubKey returned false`).
  - [x] `invalid_pubkey_p2pkh`: `HASH160(mallory_pub) != <alice_pubKeyHash>`, nên `OP_EQUALVERIFY` thất bại và dừng thực thi ngay trước khi chạm tới `OP_CHECKSIG` (`VerifyOpFailedError: EvalScript: OP_EQUALVERIFY failed`).
  - [x] `missing_signature_multisig`: qua Pha 1 P2SH (`HASH160(redeem)` khớp), nhưng ở Pha 2 `OP_CHECKMULTISIG` cần pop 2 chữ ký + 1 dummy element (`OP_0` do lỗi off-by-one lịch sử); khi thiếu 1 chữ ký thì stack cạn phần tử dummy (`ArgumentsInvalidError: EvalScript: OP_CHECKMULTISIG args invalid: missing dummy value`).
  - [x] `mismatched_redeem_script`: `HASH160(fake_redeem) != <real_scriptHash>`, nên bị từ chối ngay tại Pha 1 P2SH (`OP_HASH160 <scriptHash> OP_EQUAL`) trước khi giải mã hay thực thi Pha 2 (`VerifyScriptError: scriptPubKey returned false`).
- [x] Rút ra các nhận xét an toàn bảo mật sơ bộ (tính chất fail-closed của Bitcoin Script, vai trò cam kết hash trong P2PKH/P2SH, tách biệt xác thực dữ liệu mở khóa và ràng buộc khóa) để chuyển tiếp sang `T20`.

### Bước 5 — Nghiệm thu, commit & tạo PR
- [x] Chạy `python -m pytest -v -rs` sau lần chỉnh sửa cuối. Bộ security phải chạy đủ và pass. Với toàn repo, đối chiếu mốc trước T12 tại `6033bb1` (93 passed, 1 skipped do test E2E của T15) và ghi lý do của từng ca skip.
- [x] Kiểm tra `git status` và `git diff` chỉ gồm các file thuộc phạm vi `T12` (`tests/security/test_security.py`, `docs/T12_PLAN.md`, `docs/T12_SECURITY_EXPERIMENT.md`, `docs/evidence/t12_*`).
- [x] Commit thay đổi trên `feat/khanh-security`, push lên `origin/feat/khanh-security` và mở Pull Request vào `main` để Ngân review trước `T15`.

---

## 3. Checklist nghiệm thu cuối T12

- [x] Nhánh `feat/khanh-security` đã merge đầy đủ `origin/main` (`T03–T11`) và không phát sinh xung đột.
- [x] Bộ test trong `tests/security/test_security.py` kiểm chứng được cả `MockCoreBitcoinService`, `BitcoinCoreService` thật, đối chiếu `P2PKHService`/`MultisigService`, và CLI `security-audit`.
- [x] Thư mục `docs/evidence/` lưu đủ 3 tệp raw results (`t12_pytest_output.log`, `t12_cli_security_audit.json`, `t12_security_results.json`) khớp 100% với lần chạy thực tế.
- [x] Tài liệu `docs/T12_SECURITY_EXPERIMENT.md` hoàn chỉnh bảng kết quả và phân tích Stack cho 2 đối chứng + 4 ca lỗi, không chứa source code.
- [x] Toàn bộ suite có 0 failed, các ca security đều pass, các ca skip đã được giải thích và PR `feat/khanh-security` → `main` đã sẵn sàng.
