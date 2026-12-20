# HỒ SƠ BÀN GIAO BẢN THỬ NGHIỆM (PILOT) — WEB NỘP BÀI & TRẢ BÀI AN PHÚC

> **TRẠNG THÁI TRUNG THỰC CỦA BẢN BÀN GIAO**:
> Đây là **Bản chạy thử độc lập (Pilot trên máy chủ cục bộ + dữ liệu giả lập)**, **CHƯA ĐƯA CHO HỌC SINH THẬT** và **chưa ghi trực tiếp lên Google Drive thật** cho tới khi thầy đặt khóa kết nối (Service Account JSON hoặc OAuth token của tài khoản thử) vào thư mục `./secrets/` và chuyển `DRIVE_MODE` trong `.env`. Toàn bộ mã nguồn, CSDL, phiên đăng nhập và 5 ca kiểm thử nghiệm thu đã vận hành thực tế trên máy chủ FastAPI + SQLite + kho Drive Sandbox `Studio_BTVN_Pilot`.

---

## 1. Cách mở Web thử & Tài khoản vào vai thử

- **Thư mục dự án độc lập (Git repository riêng)**: `d:\19_Web_Cham_De_KT\web_nop_bai_an_phuc`
  *(Hoàn toàn tách rời khỏi web cũ, DNS cũ, bảng điểm cũ và không chạm tới các thư mục ngoài dự án).*
- **Khởi động nhanh máy chủ**: Chạy tệp `start_pilot_server.bat` (hoặc máy chủ đang mở sẵn tại cổng `8000`).
- **Link Web thử nghiệm**:
  - **Trang Học sinh (chung)**: `http://127.0.0.1:8000/`
  - **Link riêng mở thẳng Đợt mẫu đã tạo**: `http://127.0.0.1:8000/?dot=DOT_261219_Toan6_C01B01_1292`
  - **Khu vực Giáo viên**: `http://127.0.0.1:8000/?khu=giao-vien`

### Tài khoản vào vai thử nghiệm
1. **Vai Giáo viên**:
   - Tài khoản: `gv_anphuc_pilot`
   - Mật khẩu: `AnPhuc@Pilot2026`
2. **Vai Học sinh giả lập (đã nạp từ `seed_data/danh_sach_lop_6A1_gia_lap.csv`)**:
   - **Học sinh 1 (trùng tên)**: Họ tên `Nguyễn Hoàng Nam` (`HS6A1_01`, Lớp `6A1`) — Mã đăng nhập: `nam6a1_01` / PIN: `111222`
   - **Học sinh 2 (trùng tên 100% với HS 1)**: Họ tên `Nguyễn Hoàng Nam` (`HS6A1_02`, Lớp `6A1`) — Mã đăng nhập: `nam6a1_02` / PIN: `333444`
   - **Học sinh 3 (để trống kiểm thử Chưa nộp)**: Họ tên `Trần Minh Châu` (`HS6A1_03`, Lớp `6A1`) — Mã đăng nhập: `chau6a1_03` / PIN: `555666`
   - **Học sinh 4**: Họ tên `Lê Thảo Nguyên` (`HS6A1_04`, Lớp `6A1`) — Mã đăng nhập: `nguyen6a1_04` / PIN: `777888`
   - **Vai Học sinh chưa có trong danh sách**: Đăng xuất tài khoản HS, mở link đợt bài, điền Họ tên + Lớp → bài tự động vào trạng thái `Chờ xác minh danh tính` (không lộ danh sách lớp công khai).

---

## 2. Hướng dẫn nối vào thư mục Google Drive `1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q`

Hệ thống đã cấu hình sẵn `GOOGLE_DRIVE_ROOT_FOLDER_ID=1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q` trong `.env` và khóa an toàn `PILOT_ONLY_GUARD=true` (luôn tạo nhánh con `Studio_BTVN_Pilot / Mon / Khoi_X / Chuong_XX / Bai_YY / Ma_dot / 01..05` bên trong folder đó, không quét/xóa/ghi đè bất kỳ dữ liệu nào có sẵn).

### Cách A (Khuyên dùng cho máy chủ web chạy 24/7 — Service Account):
1. Trong Google Cloud Console (project thử nghiệm riêng), bật **Google Drive API** và tạo **Service Account** → tải tệp khóa JSON lưu vào:
   `d:\19_Web_Cham_De_KT\web_nop_bai_an_phuc\secrets\service_account_pilot.json`
2. Mở thư mục Google Drive `https://drive.google.com/drive/u/1/folders/1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q` (tài khoản `lehoangngocducnt@gmail.com`) → bấm **Chia sẻ (Share)** cho địa chỉ email của Service Account với quyền **Người chỉnh sửa (Editor)** *(không bật chia sẻ công khai "Bất kỳ ai có liên kết")*.
3. Trong tệp `.env`, đổi:
   ```env
   DRIVE_MODE=google_service_account
   ```
4. Khởi động lại máy chủ và kiểm tra tại **Khu vực Giáo viên → Tab 4 (Cấu hình Drive)**.

### Cách B (Dùng OAuth2 trực tiếp của tài khoản `lehoangngocducnt@gmail.com`):
1. Lưu tệp OAuth Desktop Client JSON vào `./secrets/oauth_client_secret_pilot.json`.
2. Chạy lệnh:
   ```powershell
   .\.venv\Scripts\python.exe scripts\oauth_drive_setup.py
   ```
   Đăng nhập trình duyệt bằng tài khoản `lehoangngocducnt@gmail.com` để sinh `./secrets/oauth_token_pilot.json`.
3. Đổi `DRIVE_MODE=google_oauth` trong `.env` và khởi động lại máy chủ.

---

## 3. Giải đáp & Cơ chế "Có bài nộp đủ là gọi chấm liền" (Gemini vs ChatGPT, không chờ 17h00)

1. **Về câu hỏi gọi Gemini hay ChatGPT & lịch hẹn 17h00 trên `lehoangngocducnt@gmail.com`**:
   - Lịch tự động sau 17h00 mà thầy tạo trên ứng dụng web Gemini của tài khoản `lehoangngocducnt@gmail.com` chạy theo bộ hẹn giờ nội bộ của Google (Google không mở cổng cho web bên ngoài bấm chạy sớm lịch chat đó). Theo đúng **Mục 5 Đặc tả**, hệ thống mới **tuyệt đối không sửa hay can thiệp lịch 17h00 hiện có**.
   - Ở bản đầu mặc định (`INSTANT_AI_GRADING_ENABLED=false`), web chạy **0 tốn token AI**: mọi câu Trắc nghiệm nhiều lựa chọn, Đúng/Sai (thang không cộng đều 0.1 / 0.25 / 0.5 / 1.0) và Đáp số ngắn đều được chấm **tức thì bằng code Python (< 1 giây)** ngay khi học sinh nộp bài.
2. **Cách hệ thống kích hoạt chấm liền ngay giây học sinh nộp đủ trang (`DA_NOP_DU`)**:
   - **Tín hiệu trên Drive + Webhook tức thì (`INSTANT_TRIGGER_ON_SUBMIT=true`)**: Ngay khi học sinh hoàn tất nộp đủ ảnh, máy chủ lập tức ghi tệp tín hiệu `_READY_<Ma_bai>_L<Lan>.json` vào `02_Bai_lam_goc` trên Drive `1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q` và gọi `INSTANT_WEBHOOK_URL` (kèm mẫu cầu nối Google Apps Script tại `scripts/google_apps_script_instant_bridge.gs` cho tài khoản `lehoangngocducnt@gmail.com`) để quy trình chấm bên thầy nhận biết và xử lý ngay mà không cần đợi tới 17h00.
   - **Worker AI chấm nháp độc lập cho Giáo viên (`backend/instant_trigger.py`)**: Hỗ trợ cả **Gemini** (`gemini-2.5-flash` — đọc ảnh Toán tiếng Việt tốt, chi phí thấp) lẫn **OpenAI ChatGPT** (`gpt-4o-mini`). Khi đơn vị duyệt và thầy bật `INSTANT_AI_GRADING_ENABLED=true` + điền API key vào `.env`, worker ngầm phía giáo viên sẽ chấm ngay khi có bài nộp đủ, với đầy đủ 4 chốt an toàn Mục 5:
     - Tách hoàn toàn khỏi web học sinh;
     - Bọc dữ liệu bài làm chống prompt injection (coi bài làm là dữ liệu đọc, không phải lệnh);
     - Đo token từng bài, khóa cứng trần `AI_DAILY_TOKEN_BUDGET`, và **không chấm lại** nếu ảnh + phiên bản thang điểm (`rubric_version`) không đổi;
     - Kết quả luôn lưu ở trạng thái **Nháp (`DA_CHAM_NHAP`)** kèm tệp JSON đối soát riêng trong `05_Can_xem_lai`, chờ thầy duyệt mới công bố.

---

## 4. Kết quả chạy kiểm thử 5 Ca Nghiệm Thu Bắt Buộc (`tests/test_5_acceptance_cases.py`)

Lệnh kiểm tra lại bất cứ lúc nào:
```powershell
.\.venv\Scripts\python.exe -m pytest -v tests\test_5_acceptance_cases.py
```

| Ca nghiệm thu | Kịch bản kiểm thử tự động | Kết quả |
| :--- | :--- | :---: |
| **Ca 1** | Tải tệp `De_Toan_6_Hai_Chuong_Cung_Co_Bai_1.docx` có 2 chương cùng chứa `"Bài 1"`, có công thức OMML + hình vẽ, có `"Bài 1. Tính..."` trong thân bài tập và 1 mục mơ hồ. Hệ thống phân đúng 2 `catalog_id` khác nhau, không tách nhầm bài tập con, giữ nguyên 100% SHA-256 tệp gốc, chặn tự tạo folder cho mục mơ hồ, phát hiện khi nhập lại cùng tệp, và chặn `403` khi học sinh cố mở tệp đáp án. | **PASSED** |
| **Ca 2** | Học sinh tải xong Trang 1 rồi gặp lỗi mất kết nối khi tải Trang 2 → chưa có biên nhận, chưa tính đã nộp. Khôi phục kết nối thử lại cùng phiên tải Trang 2 thành công + nhấn nút Hoàn tất 2 lần liên tiếp → chỉ có đúng 1 bài hoàn tất, đúng thứ tự trang `[1, 2]`, cấp 1 biên nhận `BN-...`. | **PASSED** |
| **Ca 3** | Hai học sinh giả lập trùng họ tên `"Nguyễn Hoàng Nam"` (`HS6A1_01` & `HS6A1_02`) và 2 khách vãng lai trùng tên → tách riêng hoàn toàn. Chép link bài bạn, đổi mã bài trên URL, hoặc dùng mã biên nhận `BN-...` để xem điểm/tải PDF đều bị máy chủ chặn `403 Forbidden`. Chỉ đúng tài khoản đã xác minh hoặc mã xem riêng `XEM-...` mới mở được. | **PASSED** |
| **Ca 4** | Học sinh nộp Lần 2 trước khi điểm Lần 1 về (cả chấm tay lẫn gói đối soát điểm ngoài) → điểm Lần 1 bị chặn (`409` / chuyển vào `Cần xem lại`), tuyệt đối không xuất hiện dưới Lần 2. Chưa công bố thì API học sinh trả `official_score: null`. Sửa sau công bố lưu lịch sử và chờ công bố lại. Xuất Excel giữ ô điểm **TRỐNG** (không ghi `0`) kèm cột lý do cho học sinh chưa nộp hoặc bài chưa chốt. | **PASSED** |
| **Ca 5** | Giả lập gửi ảnh từ iPhone Safari (xoay 90° + cảnh báo ảnh mờ) và Android Chrome; bật giả lập lỗi Google Drive khi tạo folder và khi chốt nộp bài → trung thực báo lỗi `CHUA_SAN_SANG` / `502` (không báo thành công giả); khi Drive phục hồi bấm thử lại không sinh folder trùng. Xác nhận các tệp ngoài dự án không bị thay đổi. | **PASSED** |

---

## 5. Danh sách phần chưa triển khai / Cần thực hiện trước khi mở cho học sinh thật

1. **Chưa gắn khóa Google Drive thật vào `./secrets/`**: Hiện đang để mặc định `DRIVE_MODE=local_sandbox` để chạy thử an toàn 100%. Cần đặt `service_account_pilot.json` (hoặc chạy `oauth_drive_setup.py`) và kiểm tra tạo folder thật trên `1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q` trước khi thử với lớp nhỏ.
2. **Chưa triển khai lên tên miền HTTPS công khai**: Máy chủ hiện đang chạy cục bộ (`http://127.0.0.1:8000`). Để học sinh mở camera chụp ảnh trực tiếp trên điện thoại iPhone/Android qua mạng 4G/Wi-Fi ngoài, cần đưa dự án lên VPS / Cloud độc lập có chứng chỉ **HTTPS** riêng (trình duyệt di động yêu cầu HTTPS mới cấp quyền `capture="environment"` trên tên miền từ xa) và đổi `APP_SECRET_KEY` + mật khẩu giáo viên mạnh.
3. **Nhận dạng phiếu tô trắc nghiệm OMR bằng thị giác máy tính từ ảnh chụp (`Giay bai lam.pdf`)**: Hiện tại phần trắc nghiệm/đúng-sai/trả lời ngắn chấm tự động bằng code thông qua ô chọn đáp án trực tiếp khi nộp bài (hoặc đối soát từ gói chấm ngoài), còn trên ảnh chụp giáo viên có công cụ click khoanh viền rỗng xanh/đỏ trực quan và xuất PDF mở lề trắng; chưa tự động quét tọa độ bóng tô chì OMR từ ảnh chụp nghiêng.
4. **Chuyển từ SQLite sang PostgreSQL nếu quy mô lớn**: Với 1–10 lớp học thử nghiệm, SQLite chế độ `WAL` hiện tại đáp ứng rất gọn nhẹ; nếu mở rộng toàn trung tâm hàng nghìn học sinh nộp đồng thời vào cùng một phút cuối giờ kiểm tra, nên trỏ sang PostgreSQL riêng trên máy chủ triển khai.
