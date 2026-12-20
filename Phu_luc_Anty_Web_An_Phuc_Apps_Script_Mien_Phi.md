# AN PHÚC · Phương án web dùng Google Apps Script, Sheets và Drive

**Phụ lục giao cho Anty · 20/12/2026**

Mục tiêu là không phát sinh tiền thuê máy chủ, tên miền, cơ sở dữ liệu hay API chấm mới khi còn trong hạn mức miễn phí. Tận dụng các tài khoản chấm thầy đã có. Giáo viên và học sinh vào một đường dẫn web của Google. Tệp điện thoại, bảng điểm và thư mục bài làm luôn riêng tư.

## 1. Phạm vi thay đổi so với bản Vercel

Anty hãy làm một nhánh triển khai Google Apps Script riêng. Khi chọn nhánh này, thay phần Vercel, FastAPI triển khai trên máy chủ, PostgreSQL, webhook Drive và lịch cron trong bản đặc tả trước bằng các thành phần bên dưới. Giữ bản gốc để đối chiếu, không ghi đè dữ liệu cũ. Không mua dịch vụ, bật thanh toán hay thay đổi hai tác vụ AI của thầy.

| Thành phần | Nhiệm vụ |
|---|---|
| Apps Script Web App | Phục vụ giao diện, xác thực, phân quyền, nhận bài, đồng bộ, đối chiếu điểm và hiển thị kết quả. Dùng địa chỉ triển khai kết thúc bằng `/exec`. |
| Google Sheets riêng của giáo viên | Ghi danh mục, mã người nộp, mã bài, phiên bản, ID tệp, trạng thái, điểm của mỗi bên, kết quả đã công bố và yêu cầu chấm lại. |
| Google Drive riêng tư | Lưu đề học sinh, đáp án giáo viên, bản nộp hoàn chỉnh, ảnh/PDF đã chấm và tệp kết quả từng nguồn. |
| Gemini và Dot | Giữ quy trình chấm độc lập của thầy, dự kiến lần lượt 17 giờ 30 và 18 giờ hằng ngày, giờ Việt Nam. Chỉ đọc, ghi trong phạm vi được cấp. |

Giao diện React/Vite cũ gọi FastAPI tại `/api/…`. Apps Script chạy mã máy chủ JavaScript. Cần chuyển các hàm nghiệp vụ, thay kết nối `apiFetch` bằng lớp giao tiếp `google.script.run` có xử lý lỗi và đóng gói giao diện tương thích HTML Service. Việc thay SQLite bằng Sheets riêng lẻ chưa đủ để đưa web cũ lên Apps Script. Giữ chức năng scan ở trình duyệt, dùng chọn ảnh hoặc camera tiêu chuẩn khi trình duyệt hạn chế camera trong khung nhúng.

## 2. Nguyên tắc nhận đúng học sinh

1. Dùng bảng tính quản trị riêng. Nhập tệp danh sách đã cung cấp qua trang giáo viên, đọc `Tat_ca` từ dòng 4, dùng B/C/D/E cho lớp, tên, điện thoại và ghi chú. Không nhập lặp các trang lớp. Đối chiếu lần đầu với 367 học sinh, 345 dòng đủ định dạng và 22 dòng cần kiểm tra. Không đưa mật khẩu, điện thoại hoặc tệp danh sách vào vùng AI đọc.
2. Khi có danh sách, đăng nhập theo lớp, họ tên và bốn số cuối SĐT phụ huynh. Giữ PIN dạng chuỗi, kể cả số 0 đầu. Lưu dữ liệu xác thực an toàn, không lưu PIN rõ trong Sheet. Giới hạn số lần thử, cho thầy thu hồi phiên, đổi mã, xử lý trùng tên. Nếu muốn tăng bảo vệ, cho học sinh đổi PIN sau lần đầu.
3. Lớp chưa có danh sách, thiếu tên hoặc còn chờ kiểm tra số vẫn được tự điền tên. Tạo hồ sơ tạm và mã khôi phục riêng. Không tự nhập chung với hồ sơ có sẵn. Giới hạn các đề chưa công khai theo quyền thành viên hoặc mã lớp do thầy cấp.
4. Máy chủ cấp mã chủ bài ổn định `owner_id` cho cả hai loại hồ sơ. Khi nộp, máy chủ sinh `submission_id` ngẫu nhiên và lưu quan hệ với `owner_id`. Khi xem kết quả, lấy chủ từ phiên đã xác thực. Không nhận ID học sinh do trình duyệt tự khai làm bằng chứng sở hữu. Không tự ghép bằng tên, STT, PIN hoặc thời gian tạo tệp.
5. Chỉ công khai đường dẫn đến màn hình đăng nhập nếu tài khoản cho phép triển khai cho khách. Web App có thể chạy dưới quyền người triển khai. Mọi hàm máy chủ phải kiểm tra phiên, quyền, lớp và đợt. Dùng trang quản trị riêng chỉ giáo viên truy cập. Không dựa vào email Google của khách, URL chứa mã bí mật hay việc ẩn nút trong giao diện để cấp quyền.

**Điều kiện mở thật.** Thư mục gốc cũ và một số thư mục kết quả đã có quyền xem khi biết liên kết tại lần rà soát trước. Yêu cầu chủ sở hữu kiểm tra lại, giới hạn quyền cả thư mục cha và con, xác nhận tài khoản chấm vẫn có quyền cần thiết. Tạo vùng thử riêng tư nếu quyền chưa rõ. Không chia sẻ bảng tính quản trị cho học sinh, không bật “Xuất bản lên web”.

## 3. Bố trí dữ liệu tối thiểu

Tên dưới đây là các trang trong bảng tính quản trị. Tệp này chỉ ứng dụng và giáo viên quản lý. Nếu AI cần quyền sửa, cấp tệp trung gian riêng cho từng nguồn, không chia quyền chỉ bằng cách giấu một trang.

| Trang | Cột chính |
|---|---|
| HOC_SINH | owner_id, class_id, display_name, normalized_name, profile_type, status |
| DOT_THI | batch_id, year, class_id, category, term, round_no, exam_code, exam_revision, exam_file_id, input_folder_id, state |
| BAI_NOP | submission_id, owner_id, batch_id, version_no, input_file_id, page_count, submitted_at, receipt, state |
| KQ_NGUON | submission_id, batch_id, version_no, review_round, source, score, max_score, file_id, file_revision, state, needs_review |
| CONG_BO | publication_id, submission_id, version_no, review_round, score, chosen_file_id, published_at, state |
| CHAM_LAI | request_id, publication_id, review_round, question, page, reason, status, teacher_reply |
| CAN_XU_LY | alert_id, submission_id, reason, source_refs, status, updated_at |

Tách hồ sơ đăng nhập, khóa máy chủ và dữ liệu phiên khỏi các tệp trao đổi. Giới hạn quyền biên tập. Kiểm tra dữ liệu trước khi ghi Sheet, lưu tên và nội dung tự nhập dưới dạng văn bản thuần để không chạy công thức. Không lưu nội dung ảnh hoặc PDF dạng chuỗi trong ô. Chỉ lưu ID tệp và thông tin cần tra cứu.

## 4. Từ lúc có đề đến lúc nhận bài

- Đọc đúng thư mục gốc đã chỉ định trong đặc tả trước. Lập danh mục theo năm, lớp, loại, kỳ, lần và mã đề. Dùng ID để theo dõi thay đổi. Nhánh `2. HKI` hiện dùng cho cuối kỳ I. Không biến `Đề 01` thành `Lần 1`. Giữ quy tắc ẩn đáp án, ẩn tệp gộp cả lời giải và nhận bài khi đã phát đề giấy.
- Thay quét liên tục toàn Drive bằng chỉ mục ban đầu và đọc thay đổi từ `Drive.Changes.list` qua dịch vụ Drive nâng cao. Lưu token sau khi đã ghi thành công từng trang. Kiểm tra cả ID cha cũ và mới. Dùng một lịch đồng bộ tập trung 5 phút/lần cho bản thử. Cho phép kiểm tra sớm khi giáo viên nhấn **Đồng bộ ngay** hoặc khi học sinh mở đợt mà chỉ mục đã cũ. Dùng khóa ngắn và bộ nhớ đệm chung để cả lớp không cùng quét Drive.
- Nút **Quét bài** cho sửa góc, nắn phối cảnh, xoay, chỉnh sáng, phóng to và sắp xếp. Nén theo chất lượng đọc được. Tải tuần tự từng trang vào vùng tạm ngoài nơi AI quét, có mã phiên và mã trang. Mạng đứt thì tải tiếp trang còn thiếu.
- Khi đã đủ trang, chuyển đúng một bộ bài hoàn chỉnh đến nơi AI đọc. Giữ mã bài và bản nộp trong tên hoặc bản ghi kèm. Nếu hai bộ chấm nhận PDF, ưu tiên ghép một PDF trên thiết bị. Nếu chỉ nhận ảnh, phải xác định cách cả hai nhận biết bộ bài đã hoàn chỉnh trước khi mở thật.
- Dùng `LockService.getScriptLock()` cho đoạn kiểm tra và ghi trạng thái ngắn. Không giữ khóa khi tải ảnh, đọc PDF hay quét Drive. Tạo khóa chống nộp trùng, ghi trạng thái đang xử lý, xác nhận ID tệp lưu thành công rồi mới báo **Đã nộp**. Nếu Drive đã có tệp nhưng Sheet chưa cập nhật, lần thử sau tìm lại đúng mã phiên để hoàn tất.
- Chạy trước một bài giả hai trang để xác minh vị trí hai AI đọc, nơi từng bên ghi, mã bài có giữ nguyên và có cần thầy bấm xác nhận hay không. Không mặc định `02_Bai_lam_goc` là đầu vào. Không suy diễn nguồn từ giờ tạo tệp.

## 5. Để hai AI trả được kết quả mà không thấy danh sách điện thoại

**Cách ưu tiên.** Mỗi bên để lại PDF/ảnh riêng của học sinh cùng một dòng có cấu trúc trong tệp CSV hoặc JSON tại vùng đầu ra riêng mà tài khoản đó ghi được. Apps Script đọc đầu ra rồi tự cập nhật KQ_NGUON. Có thể dùng bảng điểm hiện hữu nếu đã có đủ mã và trạng thái. Không dùng riêng tên PDF để nhận diện.

**Nếu thầy muốn gửi link Google Sheets cho AI.** Dùng hai tệp Google Sheets trung gian riêng biệt, một cho Gemini, một cho Dot. Mỗi AI chỉ được sửa tệp của chính nguồn mình. Apps Script ghi sẵn danh sách bài chờ có mã và ID tệp được phép đọc. AI chỉ điền kết quả hoặc ghi thêm dòng vào trang đầu ra của tệp đó. Không chia sẻ bảng quản trị, tệp danh sách lớp hay số điện thoại. Liên kết chỉ định vị tệp, quyền ghi và khả năng hoàn tất không cần xác nhận phải được kiểm thử trên đúng tài khoản.

**Mẫu cột dùng chung cho cả hai cách**

```csv
submission_id,batch_id,version_no,review_round,score,max_score,result_file_id,state,needs_review
TEST_A01,TEST_9A_CKI_L2_D01,1,0,8.25,10,TEST_FILE_01,FINAL,false
```

- Nguồn được ứng dụng xác định từ ID tệp hoặc vùng đầu ra đã cấu hình. Nếu nhận đường dẫn Drive, trích ID và kiểm tra tệp nằm trong vùng đầu ra hợp lệ của đúng đợt, đúng người, đúng nguồn. Không mở URL tùy ý.
- Thử một lượt ghi thật với dữ liệu giả, để tác vụ tự chạy trong khi thầy không bấm gì. Nếu chỉ có câu trả lời ở khung chat, yêu cầu cấp quyền hay xác nhận thủ công, bộ phận đó chưa tự động. Nếu cả hai cách đều chưa ghi được, cung cấp nút **Giáo viên nhập kết quả** và giữ trạng thái chờ.
- Không dựa vào `onEdit` để nhận thay đổi do API hoặc mã tự ghi. Sau khi Apps Script nhập xong, gọi đối chiếu trực tiếp. Đọc bù theo lịch khi AI ghi vào tệp riêng từ bên ngoài.

**Câu lệnh bổ sung cho mỗi tác vụ chấm**

> Giữ nguyên quy tắc chấm Toán đã có. Mỗi lần chạy, chỉ xử lý bộ bài đã hoàn tất còn thiếu kết quả của nguồn mình. Đọc mã bài, mã đợt, bản nộp và vòng chấm từ dữ liệu bàn giao. Lưu bản đã đánh dấu riêng cho từng học sinh và ghi đủ các trường theo mẫu. Chỉ ghi FINAL sau khi tệp kết quả đã lưu thành công. Nếu chưa đọc rõ, thiếu mã, thiếu trang hoặc chưa ghi được tệp, đặt trạng thái REVIEW và không tự cho 0. Không thay đổi bảng danh tính, quyền Drive, điểm của nguồn kia hay kết quả công bố. Nếu bị chặn quyền, báo rõ bước chưa hoàn tất.

## 6. Đối chiếu, trả bài và chấm lại

| Tình huống | Xử lý |
|---|---|
| Chưa có kết quả hoặc chỉ có một bên | Hiện “Đã nộp” hoặc “Đã nhận 1/2 kết quả”. Chưa hiện điểm. |
| Cùng mã đợt, mã bài, bản nộp, vòng chấm, cùng thang, hai điểm khớp, đủ tệp và không có cờ cần xem | Công bố một lần, chọn một bản cá nhân theo quy tắc thầy đã cấu hình. Lưu cả hai bản để đối chiếu. |
| Lệch điểm, không rõ chủ, thiếu trang hoặc kết quả tạm | Báo thầy tại Cần xử lý. Cho xem hai bản cạnh nhau và quyết định. |
| Học sinh đổi máy | Xác thực lại rồi trả đúng lịch sử dựa trên owner_id. Hồ sơ tạm có mã khôi phục riêng. |
| Học sinh bấm Yêu cầu chấm lại | Ghi lý do, câu/trang, giữ nguyên bài và điểm cũ, tăng review_round. Chỉ dùng kết quả mới của đúng vòng. Nếu thay đổi điểm đã công bố, thầy xác nhận trước khi trả. |

Với 8,5 và 8.50 trên cùng thang, coi là trùng. Ô trống khác điểm 0. Không lấy điểm trung bình, không tự chọn điểm cao hơn và không đếm một nguồn hai lần. Tự trả phản hồi cho bài luyện tập. Để giáo viên duyệt điểm được dùng cho quyết định học tập quan trọng.

Nút **Xem bài đã chấm** mở trong web. Máy chủ xác thực chủ và bản công bố trước mỗi lần đọc ảnh/PDF. Với tệp nhỏ, có thể trả dữ liệu đã xác thực qua `google.script.run` rồi tạo Blob cục bộ. Tệp lớn cần thử chia phần và ghép lại hoặc xem theo trang. Không mở quyền xem bằng liên kết cho mọi người để xử lý lỗi không đọc được tệp.

## 7. Điều kiện giữ chi phí tăng thêm ở mức 0 đồng

- Dùng đường dẫn của Google, giữ Drive API ở Standard Tier, không bật gói trả phí hoặc thuê tên miền. Tận dụng tài khoản Gemini và Dot hiện có. Phí thuê bao sẵn có, nếu có, vẫn giữ nguyên.
- Với tài khoản Gmail cá nhân, Google hiện nêu 6 phút cho mỗi lần thực thi, 30 lượt thực thi đồng thời mỗi người dùng, 90 phút tổng thời gian chạy trigger mỗi ngày. Đây là hạn mức thực thi, không tương đương giới hạn 30 học sinh trong danh sách. Không gửi email cho từng trang hay từng học sinh. Ưu tiên hai lịch hiện có.
- Ví dụ chạy 5 phút/lần suốt ngày có 288 lượt. Nếu mỗi lượt mất 5 giây thì tiêu thụ khoảng 24 phút/ngày. Chạy mỗi phút với cùng thời lượng sẽ tốn 120 phút/ngày. Theo dõi số liệu thật rồi chỉnh tần suất. Ưu tiên đọc phần thay đổi và ghi hàng loạt.
- Với 367 bài, mỗi bài gồm 3 ảnh 0,5 MB và 2 PDF kết quả 1 MB/bản, một đợt chiếm khoảng 1,28 GB. Đây là ví dụ giả định chưa tính tệp tạm, phiên bản cũ, đề, Gmail và Photos. Cảnh báo dung lượng trước khi nhận đợt lớn. Cho thầy sao lưu và lựa chọn lưu trữ theo năm, không tự xóa.
- Thử 5 học sinh trước, sau đó thử 40–50 phiên giả lập nộp gần nhau. Đo tỷ lệ tải thành công, thời gian nhận biên nhận, số lượt thử lại, lỗi hạn mức, số bài bị trùng và quyền xem chéo. Khi quá tải, giữ nháp và tự thử lại có giãn nhịp. Chỉ mở rộng sau khi không còn mất hoặc nhầm bài.

## 8. Căn cứ kỹ thuật

- [Google Apps Script và tài khoản Gmail](https://workspace.google.com/products/apps-script/) · [Web Apps](https://developers.google.com/apps-script/guides/web) · [Giao tiếp và tải tệp](https://developers.google.com/apps-script/guides/html/communication)
- [Hạn mức Apps Script](https://developers.google.com/apps-script/guides/services/quotas) · [Trigger](https://developers.google.com/apps-script/guides/triggers/installable) · [Khóa đồng thời](https://developers.google.com/apps-script/reference/lock/lock-service)
- [Drive API và hạn mức](https://developers.google.com/workspace/drive/api/guides/quotas) · [Đọc thay đổi](https://developers.google.com/workspace/drive/api/guides/manage-changes) · [Sheets API](https://developers.google.com/workspace/sheets/api/limits) · [Dung lượng tài khoản Google](https://support.google.com/drive/answer/6374270?hl=vi)
- [Xác nhận chỉnh sửa trong Gemini](https://support.google.com/gemini/answer/17094507?hl=en) · [Quyền truy cập của tác vụ ChatGPT](https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt)
