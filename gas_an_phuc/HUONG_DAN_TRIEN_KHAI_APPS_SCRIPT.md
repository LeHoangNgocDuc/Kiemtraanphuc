# Hướng dẫn triển khai Web An Phúc (Google Apps Script · Sheets · Drive)

Thư mục `gas_an_phuc/` là **nhánh triển khai Google Apps Script riêng biệt** theo Phụ lục ngày 20/12/2026. Bản gốc React/Vite + FastAPI + SQLite (`backend/`, `frontend/`) được **giữ nguyên** để đối chiếu, không bị ghi đè.

## 1. Thành phần trong `gas_an_phuc/`

| Tệp | Vai trò |
|---|---|
| `appsscript.json` | Cấu hình runtime V8, múi giờ `Asia/Ho_Chi_Minh`, bật dịch vụ nâng cao `Drive` v3, Web App `USER_DEPLOYING`. |
| `Code.gs` | Toàn bộ máy chủ Apps Script: 7 trang chuẩn (`HOC_SINH`, `DOT_THI`, `BAI_NOP`, `KQ_NGUON`, `CONG_BO`, `CHAM_LAI`, `CAN_XU_LY`) + 5 trang bảo mật ẩn (`_AUTH`, `_SESSIONS`, `_UPLOAD_TEMP`, `_SYNC_STATE`, `_AUDIT`), đồng bộ `Drive.Changes.list`, khóa `LockService.getScriptLock()`, đối chiếu điểm Gemini & Dot, chấm lại `review_round`, 2 bảng trung gian AI. |
| `Index.html` | Giao diện HTML Service đóng gói sẵn: giao tiếp `google.script.run`, tự động bật chế độ **Xem trước cục bộ** khi mở ngoài Apps Script; tích hợp **Quét bài** (camera/ảnh, xoay 90°, chỉnh sáng/tương phản, sửa 4 góc nắn phối cảnh, sắp xếp trang, **ghép 1 PDF hoàn chỉnh trên thiết bị**). |

## 2. Triển khai lên Google Apps Script (0 đồng)

1. Mở https://script.google.com bằng tài khoản Google riêng của thầy → bấm **Dự án mới**.
2. Vào **Cài đặt dự án** → bật **Hiển thị tệp kê khai "appsscript.json"**.
3. Dán nội dung các tệp vào dự án:
   - `appsscript.json`
   - `Code.gs`
   - Thêm tệp HTML mới đặt tên đúng **`Index`** (không thêm `.html`) rồi dán nội dung `Index.html`.
4. Kiểm tra mục **Dịch vụ (Services)** đã có **Drive API (v3)** với định danh `Drive`.
5. Trong trình soạn thảo, chọn hàm `setupAnPhucSystem` → bấm **Chạy** (lần đầu cấp quyền cho chính tài khoản của thầy).
   - Hàm này tự tạo:
     - Bảng tính quản trị riêng tư `AN_PHUC_QUAN_TRI_RIENG_TU` (không bật "Xuất bản lên web", không chia sẻ cho học sinh hay AI).
     - Cấu trúc Drive riêng tư (`01_De_Thi_Goc` … `06_Ban_Luu_Ca_Nhan`).
     - 2 bảng tính trung gian tách biệt: `AN_PHUC_TRUNG_GIAN_GEMINI` và `AN_PHUC_TRUNG_GIAN_DOT`.
   - Khuyến nghị truyền mật khẩu giáo viên mạnh ngay khi gọi hoặc đổi trong Script Properties (`TEACHER_PASS_SALT` / `TEACHER_PASS_HASH`).
6. Chạy hàm `setupSyncTrigger5Min` 1 lần để cài lịch đồng bộ tập trung **5 phút/lần** (tiết kiệm trong hạn mức 90 phút trigger/ngày của Gmail cá nhân).
7. Bấm **Triển khai (Deploy) → Triển khai mới (New deployment) → Ứng dụng web (Web app)**:
   - Thực thi dưới dạng: **Tôi (Me / USER_DEPLOYING)**
   - Ai có quyền truy cập: **Bất kỳ ai (Anyone)** nếu tài khoản cho phép, để mở màn hình đăng nhập.
   - Lấy URL kết thúc bằng `/exec` gửi cho học sinh (vào trang giáo viên bằng `?khu=giao-vien`).

## 3. Phân quyền an toàn trước khi mở thật

1. Kiểm tra lại thư mục gốc Drive và các thư mục con: **tắt quyền xem qua liên kết công khai**.
2. **Không bao giờ** chia sẻ `AN_PHUC_QUAN_TRI_RIENG_TU`, tệp danh sách lớp hay SĐT phụ huynh cho Gemini hoặc Dot.
3. Với **Gemini** và **Dot**, chỉ cấp quyền:
   - Đọc thư mục `03_Dau_Vao_AI_Hoan_Chinh`
   - Ghi đúng vùng đầu ra riêng của từng bên (`04_Dau_Ra_Gemini` / `AN_PHUC_TRUNG_GIAN_GEMINI` cho Gemini; `05_Dau_Ra_Dot` / `AN_PHUC_TRUNG_GIAN_DOT` cho Dot).
4. Thử trước **1 bài giả 2 trang** để xác nhận cả hai tác vụ tự đọc, tự ghi đúng mẫu:
   ```csv
   submission_id,batch_id,version_no,review_round,score,max_score,result_file_id,state,needs_review
   TEST_A01,TEST_9A_CKI_L2_D01,1,0,8.25,10,TEST_FILE_01,FINAL,false
   ```
5. Nếu tác vụ nào còn đòi xác nhận thủ công, dùng nút **+ Giáo viên nhập kết quả** trong Khu vực Giáo viên.

## 4. Nhập danh sách học sinh

- Vào Khu vực Giáo viên → tab **Nhập danh sách Tat_ca**.
- Dán ID/link Google Sheets có trang `Tat_ca` (đọc từ dòng 4, cột B/C/D/E: lớp, tên, điện thoại, ghi chú) hoặc chọn tệp CSV.
- Đối chiếu lần đầu: **367 học sinh / 345 đủ định dạng / 22 cần kiểm tra**.
- Mã PIN (4 số cuối SĐT) được băm SHA-256 + salt ngẫu nhiên trong trang ẩn `_AUTH`, giữ nguyên số 0 đầu.

## 5. Xem trước cục bộ (không cần deploy)

Chạy `start_gas_preview.bat` hoặc mở trực tiếp `gas_an_phuc/Index.html` qua HTTP server cổng `8080`:
- Học sinh mẫu: Lớp `9A` · Tên `Nguyễn Minh An` · PIN `0123`
- Giáo viên mẫu: Mật khẩu `AnPhuc@GV2026`
