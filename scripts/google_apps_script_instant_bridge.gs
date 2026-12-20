/**
 * GOOGLE APPS SCRIPT CẦU NỐI KÍCH HOẠT CHẤM TỨC THÌ (TÙY CHỌN CHO TÀI KHOẢN lehoangngocducnt@gmail.com)
 * ---------------------------------------------------------------------------------------------------------
 * Mục đích:
 * - Lịch hẹn 17h00 trên giao diện web Gemini (Scheduled Actions) không có cổng gọi sớm từ web ngoài,
 *   và theo Đặc tả Mục 5, chúng ta GIỮ NGUYÊN, không sửa lịch 17h00 hiện có.
 * - Khi muốn "CÓ BÀI NỘP ĐỦ LÀ CHẤM LIỀN NGAY LẬP TỨC" trên thư mục Drive 1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q:
 *   1. Mở https://script.google.com bằng tài khoản lehoangngocducnt@gmail.com -> Dự án mới -> Dán file này.
 *   2. Bấm Triển khai (Deploy) -> Ứng dụng web (Web App) -> Quyền truy cập: Bất kỳ ai có link -> Copy URL Web App.
 *   3. Dán URL đó vào mục "URL Webhook kích hoạt bộ chấm" trong Khu vực Giáo viên (hoặc biến INSTANT_WEBHOOK_URL trong .env).
 *   4. Ngay giây học sinh bấm Hoàn tất nộp bài (DA_NOP_DU), máy chủ An Phúc bắn sự kiện sang Apps Script này
 *      để ghi nhận hàng đợi chấm tức thì hoặc gọi Gemini API chấm nháp lưu vào 05_Can_xem_lai (luôn ở trạng thái NHÁP).
 */

const TARGET_ROOT_FOLDER_ID = '1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q';

function doPost(e) {
  try {
    const payload = JSON.parse(e.postData.contents);
    if (payload.event !== 'SUBMISSION_READY_FOR_IMMEDIATE_GRADING') {
      return ContentService.createTextOutput(JSON.stringify({ ok: false, reason: 'ignored_event' }))
        .setMimeType(ContentService.MimeType.JSON);
    }

    const rootFolder = DriveApp.getFolderById(TARGET_ROOT_FOLDER_ID);
    const logName = '_QUEUE_CHAM_LIEN_' + payload.batch_code + '_' + payload.submission_code + '_L' + payload.version_no + '.json';

    // Ghi phiếu yêu cầu chấm tức thì kèm đủ 3 khóa đối soát (batch_code + submission_code + version_no)
    rootFolder.createFile(logName, JSON.stringify({
      received_at: new Date().toISOString(),
      batch_code: payload.batch_code,
      submission_code: payload.submission_code,
      version_no: payload.version_no,
      rubric_version: payload.rubric_version,
      input_digest_sha256: payload.input_digest_sha256,
      page_files: payload.page_files,
      draft_only: true
    }, null, 2), MimeType.PLAIN_TEXT);

    return ContentService.createTextOutput(JSON.stringify({
      ok: true,
      queued_immediately: true,
      file: logName
    })).setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({
      ok: false,
      error: String(err)
    })).setMimeType(ContentService.MimeType.JSON);
  }
}
