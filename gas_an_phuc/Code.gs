/**
 * ============================================================================
 * AN PHÚC · WEB NỘP BÀI & TRẢ BÀI (GOOGLE APPS SCRIPT + SHEETS + DRIVE)
 * Phụ lục triển khai ngày 20/12/2026
 * ----------------------------------------------------------------------------
 * - Không phát sinh chi phí máy chủ, tên miền, CSDL hay API chấm mới.
 * - Giữ nguyên bản gốc Vercel/FastAPI/SQLite để đối chiếu, không ghi đè.
 * - Tách riêng vùng AI đọc/ghi khỏi bảng quản trị & tệp danh sách điện thoại.
 * - Mọi hàm máy chủ đều kiểm tra phiên (_SESSIONS), quyền, lớp, đợt, owner_id.
 * ============================================================================
 */

const APP_VERSION = '2026.12.20-gas-v1';
const TZ = 'Asia/Ho_Chi_Minh';
const MAX_LOGIN_ATTEMPTS = 5;
const LOCKOUT_MINUTES = 15;
const SESSION_TTL_HOURS_STUDENT = 24 * 7;
const SESSION_TTL_HOURS_TEACHER = 12;
const DRIVE_SYNC_CACHE_KEY = 'AP_DRIVE_SYNC_LAST_TS';
const DRIVE_SYNC_MIN_INTERVAL_MS = 4 * 60 * 1000; // 4 phút chống cả lớp cùng quét
const STORAGE_QUOTA_WARN_MB = 12000; // Cảnh báo trước khi chạm 15 GB miễn phí

const SHEET_NAMES = {
  HOC_SINH: 'HOC_SINH',
  DOT_THI: 'DOT_THI',
  BAI_NOP: 'BAI_NOP',
  KQ_NGUON: 'KQ_NGUON',
  CONG_BO: 'CONG_BO',
  CHAM_LAI: 'CHAM_LAI',
  CAN_XU_LY: 'CAN_XU_LY',
  // Các trang nội bộ chỉ máy chủ & giáo viên quản trị (tuyệt đối không chia sẻ cho AI/HS)
  _AUTH: '_AUTH',
  _SESSIONS: '_SESSIONS',
  _UPLOAD_TEMP: '_UPLOAD_TEMP',
  _SYNC_STATE: '_SYNC_STATE',
  _AUDIT: '_AUDIT',
};

const SHEET_HEADERS = {
  HOC_SINH: ['owner_id', 'class_id', 'display_name', 'normalized_name', 'profile_type', 'status'],
  DOT_THI: [
    'batch_id', 'year', 'class_id', 'category', 'term', 'round_no',
    'exam_code', 'exam_revision', 'exam_file_id', 'input_folder_id', 'state',
    'title', 'allow_temp_profile', 'require_teacher_publish', 'exam_type',
    'max_score', 'class_access_code', 'is_paper_exam'
  ],
  BAI_NOP: [
    'submission_id', 'owner_id', 'batch_id', 'version_no', 'input_file_id',
    'page_count', 'submitted_at', 'receipt', 'state', 'client_session_id',
    'file_size_bytes', 'review_round', 'notes'
  ],
  KQ_NGUON: [
    'submission_id', 'batch_id', 'version_no', 'review_round', 'source',
    'score', 'max_score', 'file_id', 'file_revision', 'state', 'needs_review',
    'imported_at', 'raw_ref'
  ],
  CONG_BO: [
    'publication_id', 'submission_id', 'version_no', 'review_round', 'score',
    'max_score', 'chosen_file_id', 'chosen_source', 'published_at', 'state',
    'published_by', 'alt_file_id', 'alt_source'
  ],
  CHAM_LAI: [
    'request_id', 'publication_id', 'submission_id', 'batch_id', 'owner_id',
    'review_round', 'question', 'page', 'reason', 'status', 'teacher_reply',
    'created_at', 'updated_at'
  ],
  CAN_XU_LY: [
    'alert_id', 'submission_id', 'batch_id', 'version_no', 'review_round',
    'reason', 'source_refs', 'status', 'resolution_note', 'updated_at'
  ],
  _AUTH: [
    'owner_id', 'pin_hash', 'pin_salt', 'must_change_pin', 'failed_attempts',
    'locked_until', 'recovery_code_hash', 'recovery_code_salt', 'note_masked', 'updated_at'
  ],
  _SESSIONS: [
    'token_hash', 'role', 'owner_id', 'class_id', 'display_name', 'profile_type',
    'created_at', 'expires_at', 'revoked', 'user_agent'
  ],
  _UPLOAD_TEMP: [
    'client_session_id', 'owner_id', 'batch_id', 'page_index', 'temp_file_id',
    'mime_type', 'size_bytes', 'status', 'created_at'
  ],
  _SYNC_STATE: ['key', 'value', 'updated_at'],
  _AUDIT: ['ts', 'actor_role', 'actor_id', 'action', 'target_id', 'detail'],
};

const BRIDGE_SHEET_HEADERS = {
  QUEUE: ['submission_id', 'batch_id', 'version_no', 'review_round', 'input_file_id', 'page_count', 'submitted_at', 'status'],
  OUTPUT: ['submission_id', 'batch_id', 'version_no', 'review_round', 'score', 'max_score', 'result_file_id', 'state', 'needs_review'],
};

// ============================================================================
// 1. WEB APP ENTRY POINT
// ============================================================================

function doGet(e) {
  const tpl = HtmlService.createTemplateFromFile('Index');
  const params = (e && e.parameter) || {};
  tpl.INITIAL_BATCH = String(params.dot || '').replace(/[^A-Za-z0-9_\-]/g, '');
  tpl.INITIAL_AREA = params.khu === 'giao-vien' ? 'teacher' : 'student';
  tpl.APP_VERSION = APP_VERSION;

  return tpl
    .evaluate()
    .setTitle('An Phúc · Nộp bài & Trả bài')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.DEFAULT)
    .addMetaTag('viewport', 'width=device-width, initial-scale=1, maximum-scale=5');
}

// ============================================================================
// 2. KHỞI TẠO HỆ THỐNG (CHẠY 1 LẦN TRONG EDITOR BỞI GIÁO VIÊN)
// ============================================================================

/**
 * Khởi tạo bảng tính quản trị riêng, 7 trang chuẩn + trang bảo mật ẩn,
 * cấu trúc thư mục Drive riêng tư và 2 bảng trung gian cho Gemini & Dot.
 * Lưu ID vào ScriptProperties. Không bật "Xuất bản lên web".
 */
function setupAnPhucSystem(optionalRootFolderId, optionalTeacherPassword) {
  const props = PropertiesService.getScriptProperties();

  if (!props.getProperty('SERVER_PEPPER')) {
    props.setProperty('SERVER_PEPPER', Utilities.getUuid() + Utilities.getUuid());
  }

  // 1) Bảng tính quản trị riêng của giáo viên
  let ssId = props.getProperty('SPREADSHEET_ID');
  let ss;
  if (ssId) {
    ss = SpreadsheetApp.openById(ssId);
  } else {
    ss = SpreadsheetApp.create('AN_PHUC_QUAN_TRI_RIENG_TU');
    ssId = ss.getId();
    props.setProperty('SPREADSHEET_ID', ssId);
  }

  Object.keys(SHEET_HEADERS).forEach((name) => {
    let sh = ss.getSheetByName(name);
    if (!sh) sh = ss.insertSheet(name);
    const headers = SHEET_HEADERS[name];
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, headers.length).setValues([headers]);
      sh.getRange(1, 1, 1, headers.length).setFontWeight('bold').setBackground('#e8eef7');
      sh.setFrozenRows(1);
    }
    // Khóa định dạng văn bản thuần để không chạy công thức hay mất số 0 đầu
    sh.getRange(1, 1, Math.max(sh.getMaxRows(), 2), headers.length).setNumberFormat('@');
    if (name.startsWith('_')) {
      sh.hideSheet();
    }
  });

  // Xóa Sheet1 mặc định nếu còn trống
  const defaultSheet = ss.getSheetByName('Sheet1') || ss.getSheetByName('Trang tính1');
  if (defaultSheet && ss.getSheets().length > 1 && defaultSheet.getLastRow() === 0) {
    ss.deleteSheet(defaultSheet);
  }

  // 2) Thư mục gốc Drive riêng tư
  let rootFolderId = optionalRootFolderId || props.getProperty('ROOT_FOLDER_ID');
  let rootFolder;
  if (rootFolderId) {
    rootFolder = DriveApp.getFolderById(rootFolderId);
  } else {
    rootFolder = DriveApp.createFolder('AN_PHUC_KHO_RIENG_TU_GAS');
    rootFolderId = rootFolder.getId();
  }
  props.setProperty('ROOT_FOLDER_ID', rootFolderId);

  const subFolders = {
    EXAMS_FOLDER_ID: '01_De_Thi_Goc',
    TEMP_UPLOAD_FOLDER_ID: '02_Tam_Upload_Ngoai_AI',
    AI_INPUT_FOLDER_ID: '03_Dau_Vao_AI_Hoan_Chinh',
    GEMINI_OUT_FOLDER_ID: '04_Dau_Ra_Gemini',
    DOT_OUT_FOLDER_ID: '05_Dau_Ra_Dot',
    PERSONAL_ARCHIVE_FOLDER_ID: '06_Ban_Luu_Ca_Nhan',
    ADMIN_PRIVATE_FOLDER_ID: '99_Quan_Tri_Rieng_Khong_Chia_AI',
  };

  Object.keys(subFolders).forEach((key) => {
    const existingId = props.getProperty(key);
    let f;
    if (existingId) {
      try {
        f = DriveApp.getFolderById(existingId);
      } catch (_) {
        f = null;
      }
    }
    if (!f) {
      f = getOrCreateChildFolder_(rootFolder, subFolders[key]);
      props.setProperty(key, f.getId());
    }
  });

  // 3) Hai tệp Google Sheets trung gian riêng cho Gemini và Dot
  ensureBridgeSheet_(props, 'GEMINI_SHEET_ID', 'AN_PHUC_TRUNG_GIAN_GEMINI');
  ensureBridgeSheet_(props, 'DOT_SHEET_ID', 'AN_PHUC_TRUNG_GIAN_DOT');

  // 4) Mật khẩu giáo viên mặc định (bắt buộc đổi khi triển khai thật)
  if (optionalTeacherPassword || !props.getProperty('TEACHER_PASS_HASH')) {
    const initPass = optionalTeacherPassword || 'AnPhuc@GV2026';
    const salt = Utilities.getUuid();
    props.setProperty('TEACHER_PASS_SALT', salt);
    props.setProperty('TEACHER_PASS_HASH', hashSecret_(initPass, salt));
  }

  if (!props.getProperty('PREFERRED_RESULT_SOURCE')) {
    props.setProperty('PREFERRED_RESULT_SOURCE', 'GEMINI');
  }
  if (!props.getProperty('AUTO_PUBLISH_PRACTICE')) {
    props.setProperty('AUTO_PUBLISH_PRACTICE', 'true');
  }

  // 5) Lưu pageToken ban đầu cho Drive.Changes.list
  try {
    const startToken = Drive.Changes.getStartPageToken().startPageToken;
    props.setProperty('DRIVE_CHANGES_TOKEN', String(startToken));
  } catch (err) {
    // Drive Advanced Service chưa bật thì vẫn không làm hỏng khởi tạo
    logAudit_('SYSTEM', 'setup', 'DRIVE_CHANGES_TOKEN_WARN', '', String(err));
  }

  return {
    ok: true,
    spreadsheet_id: ssId,
    spreadsheet_url: ss.getUrl(),
    root_folder_id: rootFolderId,
    gemini_sheet_id: props.getProperty('GEMINI_SHEET_ID'),
    dot_sheet_id: props.getProperty('DOT_SHEET_ID'),
    gemini_out_folder_id: props.getProperty('GEMINI_OUT_FOLDER_ID'),
    dot_out_folder_id: props.getProperty('DOT_OUT_FOLDER_ID'),
    ai_input_folder_id: props.getProperty('AI_INPUT_FOLDER_ID'),
    message: 'Đã khởi tạo hoàn tất bảng quản trị riêng, thư mục Drive và 2 bảng trung gian AI.',
  };
}

function ensureBridgeSheet_(props, propKey, title) {
  let id = props.getProperty(propKey);
  let ss;
  if (id) {
    try {
      ss = SpreadsheetApp.openById(id);
    } catch (_) {
      ss = null;
    }
  }
  if (!ss) {
    ss = SpreadsheetApp.create(title);
    id = ss.getId();
    props.setProperty(propKey, id);
  }
  ['QUEUE', 'OUTPUT'].forEach((tabName) => {
    let sh = ss.getSheetByName(tabName);
    if (!sh) sh = ss.insertSheet(tabName);
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, BRIDGE_SHEET_HEADERS[tabName].length).setValues([BRIDGE_SHEET_HEADERS[tabName]]);
      sh.getRange(1, 1, 1, BRIDGE_SHEET_HEADERS[tabName].length).setFontWeight('bold').setBackground('#f0f4f8');
      sh.setFrozenRows(1);
    }
    sh.getRange(1, 1, Math.max(sh.getMaxRows(), 2), BRIDGE_SHEET_HEADERS[tabName].length).setNumberFormat('@');
  });
  const defaultSheet = ss.getSheetByName('Sheet1') || ss.getSheetByName('Trang tính1');
  if (defaultSheet && ss.getSheets().length > 1 && defaultSheet.getLastRow() === 0) {
    ss.deleteSheet(defaultSheet);
  }
  return id;
}

/**
 * Cài lịch đồng bộ tập trung 5 phút/lần (tối ưu trong hạn mức 90 phút/ngày của Gmail cá nhân).
 */
function setupSyncTrigger5Min() {
  const existing = ScriptApp.getProjectTriggers();
  existing.forEach((t) => {
    if (t.getHandlerFunction() === 'scheduledSyncAndReconcile') {
      ScriptApp.deleteTrigger(t);
    }
  });
  ScriptApp.newTrigger('scheduledSyncAndReconcile').timeBased().everyMinutes(5).create();
  return { ok: true, message: 'Đã cài lịch đồng bộ tập trung 5 phút/lần.' };
}

/**
 * Lịch chạy nền tập trung: đồng bộ Drive + đọc kết quả 2 AI + đối chiếu.
 */
function scheduledSyncAndReconcile() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return { ok: false, skipped: true, reason: 'busy' };
  try {
    const start = Date.now();
    const syncRes = syncDriveChangesInternal_(true);
    const aiRes = ingestAiResultsInternal_();
    const recRes = reconcileAllInternal_();
    const durationMs = Date.now() - start;
    setSyncState_('last_trigger_run', JSON.stringify({
      at: nowIso_(),
      duration_ms: durationMs,
      drive_changes: syncRes.changes_processed || 0,
      ai_imported: aiRes.imported || 0,
      reconciled_published: recRes.published || 0,
      alerts_created: recRes.alerts || 0,
    }));
    return { ok: true, duration_ms: durationMs, syncRes, aiRes, recRes };
  } finally {
    lock.releaseLock();
  }
}

// ============================================================================
// 3. TIỆN ÍCH BẢO MẬT, SHEETS, ĐỊNH DẠNG VĂN BẢN THUẦN
// ============================================================================

function getAdminSpreadsheet_() {
  const id = PropertiesService.getScriptProperties().getProperty('SPREADSHEET_ID');
  if (!id) throw new Error('Chưa khởi tạo hệ thống. Vui lòng chạy setupAnPhucSystem() trước.');
  return SpreadsheetApp.openById(id);
}

function getSheet_(name) {
  const ss = getAdminSpreadsheet_();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    const headers = SHEET_HEADERS[name] || [];
    if (headers.length) {
      sh.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold');
      sh.setFrozenRows(1);
    }
    if (name.startsWith('_')) sh.hideSheet();
  }
  return sh;
}

/** Chống formula injection khi ghi dữ liệu tự nhập vào Google Sheets */
function safeText_(val) {
  if (val === null || val === undefined) return '';
  const s = String(val);
  if (!s) return '';
  const first = s.charAt(0);
  if (first === '=' || first === '+' || first === '-' || first === '@' || first === '\t' || first === '\r') {
    return "'" + s;
  }
  return s;
}

function readTable_(sheetName) {
  const sh = getSheet_(sheetName);
  const lastRow = sh.getLastRow();
  const lastCol = sh.getLastColumn();
  if (lastRow < 2 || lastCol < 1) return [];
  const values = sh.getRange(1, 1, lastRow, lastCol).getDisplayValues();
  const headers = values[0];
  const rows = [];
  for (let r = 1; r < values.length; r++) {
    const obj = { _row: r + 1 };
    let empty = true;
    for (let c = 0; c < headers.length; c++) {
      const h = headers[c];
      const v = values[r][c];
      if (v !== '') empty = false;
      obj[h] = v;
    }
    if (!empty) rows.push(obj);
  }
  return rows;
}

function appendRowObj_(sheetName, obj) {
  const sh = getSheet_(sheetName);
  const headers = SHEET_HEADERS[sheetName];
  const row = headers.map((h) => safeText_(obj[h] !== undefined ? obj[h] : ''));
  const nextRow = sh.getLastRow() + 1;
  const range = sh.getRange(nextRow, 1, 1, headers.length);
  range.setNumberFormat('@');
  range.setValues([row]);
  return nextRow;
}

function updateRowObj_(sheetName, rowIndex, patchObj) {
  const sh = getSheet_(sheetName);
  const headers = SHEET_HEADERS[sheetName];
  const current = sh.getRange(rowIndex, 1, 1, headers.length).getDisplayValues()[0];
  const updated = headers.map((h, i) =>
    patchObj[h] !== undefined ? safeText_(patchObj[h]) : current[i]
  );
  const range = sh.getRange(rowIndex, 1, 1, headers.length);
  range.setNumberFormat('@');
  range.setValues([updated]);
}

function nowIso_() {
  return Utilities.formatDate(new Date(), TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00");
}

function normalizeText_(s) {
  return String(s || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

function hashSecret_(secret, salt) {
  const pepper = PropertiesService.getScriptProperties().getProperty('SERVER_PEPPER') || 'ap-pepper';
  const raw = salt + '|' + pepper + '|' + String(secret);
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, raw, Utilities.Charset.UTF_8);
  return digest.map((b) => ('0' + ((b + 256) % 256).toString(16)).slice(-2)).join('');
}

function randomCode_(prefix, len) {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let out = '';
  const bytes = Utilities.getUuid().replace(/-/g, '');
  for (let i = 0; i < len; i++) {
    const idx = parseInt(bytes.substr((i * 2) % (bytes.length - 2), 2), 16) % chars.length;
    out += chars.charAt(idx);
  }
  return prefix ? prefix + out : out;
}

function getOrCreateChildFolder_(parent, name) {
  const it = parent.getFoldersByName(name);
  if (it.hasNext()) return it.next();
  return parent.createFolder(name);
}

function logAudit_(actorRole, actorId, action, targetId, detail) {
  try {
    appendRowObj_(SHEET_NAMES._AUDIT, {
      ts: nowIso_(),
      actor_role: actorRole,
      actor_id: actorId,
      action: action,
      target_id: targetId,
      detail: String(detail || '').slice(0, 500),
    });
  } catch (_) {}
}

function setSyncState_(key, value) {
  const rows = readTable_(SHEET_NAMES._SYNC_STATE);
  const found = rows.find((r) => r.key === key);
  if (found) {
    updateRowObj_(SHEET_NAMES._SYNC_STATE, found._row, { value: value, updated_at: nowIso_() });
  } else {
    appendRowObj_(SHEET_NAMES._SYNC_STATE, { key: key, value: value, updated_at: nowIso_() });
  }
}

function getSyncState_(key) {
  const rows = readTable_(SHEET_NAMES._SYNC_STATE);
  const found = rows.find((r) => r.key === key);
  return found ? found.value : '';
}

function parseScore_(raw) {
  if (raw === null || raw === undefined) return null;
  const s = String(raw).trim();
  if (s === '') return null;
  const normalized = s.replace(/\s+/g, '').replace(',', '.');
  if (!/^-?\d+(\.\d+)?$/.test(normalized)) return null;
  const n = Number(normalized);
  return Number.isFinite(n) ? n : null;
}

function scoresEqual_(a, b) {
  if (a === null || b === null) return false;
  return Math.abs(a - b) < 1e-6;
}

function extractDriveId_(input) {
  const s = String(input || '').trim();
  if (!s) return '';
  if (/^[A-Za-z0-9_-]{18,}$/.test(s)) return s;
  const m1 = s.match(/\/d\/([A-Za-z0-9_-]{15,})/);
  if (m1) return m1[1];
  const m2 = s.match(/[?&]id=([A-Za-z0-9_-]{15,})/);
  if (m2) return m2[1];
  return '';
}

// ============================================================================
// 4. PHIÊN ĐĂNG NHẬP & PHÂN QUYỀN (CHỈ DỰA VÀO TOKEN MÁY CHỦ)
// ============================================================================

function createSession_(role, ownerId, classId, displayName, profileType, ttlHours) {
  const token = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  const tokenHash = hashSecret_(token, 'SESSION_SALT');
  const created = new Date();
  const expires = new Date(created.getTime() + ttlHours * 3600 * 1000);
  appendRowObj_(SHEET_NAMES._SESSIONS, {
    token_hash: tokenHash,
    role: role,
    owner_id: ownerId,
    class_id: classId || '',
    display_name: displayName || '',
    profile_type: profileType || '',
    created_at: Utilities.formatDate(created, TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00"),
    expires_at: Utilities.formatDate(expires, TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00"),
    revoked: 'false',
    user_agent: 'html_service',
  });
  return token;
}

function verifySession_(token, requiredRole) {
  if (!token || typeof token !== 'string') {
    throw new Error('AUTH_REQUIRED: Vui lòng đăng nhập lại.');
  }
  const tokenHash = hashSecret_(token, 'SESSION_SALT');
  const rows = readTable_(SHEET_NAMES._SESSIONS);
  const found = rows.find((r) => r.token_hash === tokenHash);
  if (!found || found.revoked === 'true') {
    throw new Error('AUTH_REVOKED: Phiên đăng nhập đã hết hiệu lực hoặc đã bị thu hồi.');
  }
  if (new Date(found.expires_at).getTime() < Date.now()) {
    throw new Error('AUTH_EXPIRED: Phiên đăng nhập đã hết hạn.');
  }
  if (requiredRole && found.role !== requiredRole) {
    throw new Error('FORBIDDEN: Bạn không có quyền thực hiện thao tác này.');
  }
  return found;
}

function apiGetPublicStatus() {
  const props = PropertiesService.getScriptProperties();
  const configured = Boolean(props.getProperty('SPREADSHEET_ID') && props.getProperty('ROOT_FOLDER_ID'));
  return {
    ok: true,
    version: APP_VERSION,
    server_time_vn: nowIso_(),
    mode: 'google_apps_script',
    configured: configured,
    classes: configured ? listDistinctClasses_() : [],
  };
}

function listDistinctClasses_() {
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const set = {};
  students.forEach((s) => { if (s.class_id && s.status !== 'DISABLED') set[s.class_id] = true; });
  batches.forEach((b) => { if (b.class_id) set[b.class_id] = true; });
  return Object.keys(set).sort();
}

function apiVerifyToken(token) {
  try {
    const s = verifySession_(token);
    let mustChangePin = false;
    if (s.role === 'STUDENT') {
      const auth = readTable_(SHEET_NAMES._AUTH).find((a) => a.owner_id === s.owner_id);
      mustChangePin = Boolean(auth && auth.must_change_pin === 'true');
    }
    return {
      ok: true,
      session: {
        role: s.role,
        owner_id: s.owner_id,
        class_id: s.class_id,
        display_name: s.display_name,
        profile_type: s.profile_type,
        must_change_pin: mustChangePin,
      },
    };
  } catch (err) {
    return { ok: false, error: String(err.message || err) };
  }
}

function apiLogout(token) {
  if (!token) return { ok: true };
  const tokenHash = hashSecret_(token, 'SESSION_SALT');
  const rows = readTable_(SHEET_NAMES._SESSIONS);
  const found = rows.find((r) => r.token_hash === tokenHash);
  if (found) {
    updateRowObj_(SHEET_NAMES._SESSIONS, found._row, { revoked: 'true' });
  }
  return { ok: true };
}

function apiTeacherLogin(password) {
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const props = PropertiesService.getScriptProperties();
    const hash = props.getProperty('TEACHER_PASS_HASH');
    const salt = props.getProperty('TEACHER_PASS_SALT');
    if (!hash || !salt) {
      return { ok: false, error: 'Chưa khởi tạo mật khẩu giáo viên. Hãy chạy setupAnPhucSystem().' };
    }
    const candidate = hashSecret_(String(password || ''), salt);
    if (candidate !== hash) {
      logAudit_('ANON', 'teacher', 'LOGIN_FAILED', 'TEACHER', 'Sai mật khẩu');
      return { ok: false, error: 'Mật khẩu giáo viên không chính xác.' };
    }
    const token = createSession_('TEACHER', 'TEACHER_ADMIN', '', 'Giáo viên quản trị', 'TEACHER', SESSION_TTL_HOURS_TEACHER);
    logAudit_('TEACHER', 'TEACHER_ADMIN', 'LOGIN_OK', '', '');
    return {
      ok: true,
      token: token,
      session: { role: 'TEACHER', owner_id: 'TEACHER_ADMIN', display_name: 'Giáo viên quản trị', profile_type: 'TEACHER' },
    };
  } finally {
    lock.releaseLock();
  }
}

function apiStudentLogin(payload) {
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const classId = String((payload && payload.class_id) || '').trim();
    const fullName = String((payload && payload.full_name) || '').trim();
    const pin = String((payload && payload.pin) || '').trim(); // Giữ nguyên chuỗi & số 0 đầu

    if (!classId || !fullName || !pin) {
      return { ok: false, error: 'Vui lòng nhập đầy đủ lớp, họ tên và 4 số cuối SĐT phụ huynh (PIN).' };
    }
    if (!/^\d{4,8}$/.test(pin)) {
      return { ok: false, error: 'PIN phải là chuỗi chữ số (4–8 số, giữ nguyên số 0 đầu).' };
    }

    const norm = normalizeText_(fullName);
    const students = readTable_(SHEET_NAMES.HOC_SINH);
    const authRows = readTable_(SHEET_NAMES._AUTH);

    // Cho phép chọn chính xác owner_id nếu trùng tên sau khi máy chủ trả cờ duplicate_name
    let candidates = students.filter(
      (s) => normalizeText_(s.class_id) === normalizeText_(classId) &&
             s.normalized_name === norm &&
             s.status === 'ACTIVE' &&
             s.profile_type === 'OFFICIAL'
    );

    if (candidates.length === 0) {
      return {
        ok: false,
        code: 'NOT_FOUND',
        error: 'Không tìm thấy hồ sơ khớp trong danh sách lớp này. Bạn có thể tạo hồ sơ tạm nếu chưa có trong danh sách.',
      };
    }

    // Nếu trùng tên, so khớp PIN trên từng ứng viên để tránh lộ thông tin không cần thiết
    const matched = [];
    let lockedFound = false;
    for (let i = 0; i < candidates.length; i++) {
      const stu = candidates[i];
      const auth = authRows.find((a) => a.owner_id === stu.owner_id);
      if (!auth || !auth.pin_hash) continue;
      if (auth.locked_until && new Date(auth.locked_until).getTime() > Date.now()) {
        lockedFound = true;
        continue;
      }
      if (hashSecret_(pin, auth.pin_salt) === auth.pin_hash) {
        matched.push({ stu, auth });
      }
    }

    if (matched.length === 0) {
      // Tăng bộ đếm thử sai cho ứng viên tương ứng
      candidates.forEach((stu) => {
        const auth = authRows.find((a) => a.owner_id === stu.owner_id);
        if (!auth) return;
        const attempts = (parseInt(auth.failed_attempts || '0', 10) || 0) + 1;
        const patch = { failed_attempts: String(attempts), updated_at: nowIso_() };
        if (attempts >= MAX_LOGIN_ATTEMPTS) {
          patch.locked_until = Utilities.formatDate(new Date(Date.now() + LOCKOUT_MINUTES * 60000), TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00");
        }
        updateRowObj_(SHEET_NAMES._AUTH, auth._row, patch);
      });
      if (lockedFound) {
        return { ok: false, error: 'Tài khoản đang tạm khóa do thử sai quá số lần. Vui lòng thử lại sau hoặc nhờ thầy mở khóa.' };
      }
      return { ok: false, error: 'Thông tin đăng nhập hoặc PIN không đúng.' };
    }

    if (matched.length > 1) {
      return {
        ok: false,
        code: 'AMBIGUOUS_DUPLICATE',
        error: 'Có nhiều học sinh trùng tên và trùng PIN. Vui lòng báo thầy cấp mã PIN riêng để phân biệt.',
      };
    }

    const { stu, auth } = matched[0];
    updateRowObj_(SHEET_NAMES._AUTH, auth._row, { failed_attempts: '0', locked_until: '', updated_at: nowIso_() });

    const token = createSession_('STUDENT', stu.owner_id, stu.class_id, stu.display_name, stu.profile_type, SESSION_TTL_HOURS_STUDENT);
    logAudit_('STUDENT', stu.owner_id, 'LOGIN_OK', stu.class_id, '');
    return {
      ok: true,
      token: token,
      session: {
        role: 'STUDENT',
        owner_id: stu.owner_id,
        class_id: stu.class_id,
        display_name: stu.display_name,
        profile_type: stu.profile_type,
        must_change_pin: auth.must_change_pin === 'true',
      },
    };
  } finally {
    lock.releaseLock();
  }
}

/** Tạo hồ sơ tạm cho lớp chưa có danh sách / thiếu tên / chờ kiểm tra số */
function apiCreateTempProfile(payload) {
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const classId = String((payload && payload.class_id) || '').trim();
    const fullName = String((payload && payload.full_name) || '').trim();
    if (!classId || !fullName) {
      return { ok: false, error: 'Vui lòng nhập đầy đủ lớp và họ tên.' };
    }

    const ownerId = 'TMP_' + randomCode_('', 10);
    const recoveryCode = randomCode_('KP-', 8);
    const salt = Utilities.getUuid();

    appendRowObj_(SHEET_NAMES.HOC_SINH, {
      owner_id: ownerId,
      class_id: classId,
      display_name: fullName,
      normalized_name: normalizeText_(fullName),
      profile_type: 'TEMP',
      status: 'TEMP_PENDING',
    });

    appendRowObj_(SHEET_NAMES._AUTH, {
      owner_id: ownerId,
      pin_hash: '',
      pin_salt: '',
      must_change_pin: 'false',
      failed_attempts: '0',
      locked_until: '',
      recovery_code_hash: hashSecret_(recoveryCode, salt),
      recovery_code_salt: salt,
      note_masked: 'Hồ sơ tạm tự tạo',
      updated_at: nowIso_(),
    });

    const token = createSession_('STUDENT', ownerId, classId, fullName, 'TEMP', SESSION_TTL_HOURS_STUDENT);
    logAudit_('STUDENT', ownerId, 'TEMP_PROFILE_CREATED', classId, fullName);
    return {
      ok: true,
      token: token,
      recovery_code: recoveryCode,
      session: {
        role: 'STUDENT',
        owner_id: ownerId,
        class_id: classId,
        display_name: fullName,
        profile_type: 'TEMP',
        must_change_pin: false,
      },
      message: 'Đã tạo hồ sơ tạm. Hãy lưu lại mã khôi phục để xem lại lịch sử khi đổi máy.',
    };
  } finally {
    lock.releaseLock();
  }
}

/** Khôi phục hồ sơ tạm bằng mã khôi phục riêng */
function apiRecoverTempProfile(recoveryCode) {
  const code = String(recoveryCode || '').trim().toUpperCase();
  if (!code) return { ok: false, error: 'Vui lòng nhập mã khôi phục.' };
  const authRows = readTable_(SHEET_NAMES._AUTH);
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  for (let i = 0; i < authRows.length; i++) {
    const a = authRows[i];
    if (!a.recovery_code_hash || !a.recovery_code_salt) continue;
    if (hashSecret_(code, a.recovery_code_salt) === a.recovery_code_hash) {
      const stu = students.find((s) => s.owner_id === a.owner_id);
      if (!stu || stu.status === 'DISABLED') continue;
      const token = createSession_('STUDENT', stu.owner_id, stu.class_id, stu.display_name, stu.profile_type, SESSION_TTL_HOURS_STUDENT);
      return {
        ok: true,
        token: token,
        session: {
          role: 'STUDENT',
          owner_id: stu.owner_id,
          class_id: stu.class_id,
          display_name: stu.display_name,
          profile_type: stu.profile_type,
          must_change_pin: false,
        },
      };
    }
  }
  return { ok: false, error: 'Mã khôi phục không hợp lệ.' };
}

/** Cho học sinh đổi PIN sau lần đăng nhập đầu */
function apiChangeOwnPin(token, oldPin, newPin) {
  const sess = verifySession_(token, 'STUDENT');
  const oPin = String(oldPin || '').trim();
  const nPin = String(newPin || '').trim();
  if (!/^\d{4,8}$/.test(nPin)) {
    return { ok: false, error: 'PIN mới phải gồm 4–8 chữ số (giữ nguyên số 0 đầu).' };
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const auth = readTable_(SHEET_NAMES._AUTH).find((a) => a.owner_id === sess.owner_id);
    if (!auth || !auth.pin_hash) return { ok: false, error: 'Hồ sơ này không dùng PIN.' };
    if (hashSecret_(oPin, auth.pin_salt) !== auth.pin_hash) {
      return { ok: false, error: 'PIN hiện tại không đúng.' };
    }
    const newSalt = Utilities.getUuid();
    updateRowObj_(SHEET_NAMES._AUTH, auth._row, {
      pin_hash: hashSecret_(nPin, newSalt),
      pin_salt: newSalt,
      must_change_pin: 'false',
      updated_at: nowIso_(),
    });
    logAudit_('STUDENT', sess.owner_id, 'PIN_CHANGED', sess.owner_id, '');
    return { ok: true, message: 'Đã đổi PIN thành công.' };
  } finally {
    lock.releaseLock();
  }
}

// ============================================================================
// 5. NHẬP DANH SÁCH HỌC SINH TỪ TRANG Tat_ca (B/C/D/E TỪ DÒNG 4)
// ============================================================================

/**
 * Đọc tệp danh sách đã cung cấp qua trang giáo viên:
 * - Chỉ đọc trang Tat_ca từ dòng 4, cột B/C/D/E (Lớp, Tên, Điện thoại, Ghi chú).
 * - Không nhập lặp các trang lớp.
 * - Đối chiếu 367 tổng / 345 đủ định dạng / 22 cần kiểm tra.
 * - Không lưu SĐT hay PIN rõ vào vùng AI đọc hoặc bảng HOC_SINH.
 */
function apiTeacherImportRosterRows(token, rowsFromClient, dryRun) {
  verifySession_(token, 'TEACHER');
  if (!Array.isArray(rowsFromClient) || rowsFromClient.length === 0) {
    return { ok: false, error: 'Không có dòng dữ liệu nào để nhập.' };
  }

  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    const existing = readTable_(SHEET_NAMES.HOC_SINH);
    const existingByKey = {};
    existing.forEach((s) => {
      if (s.profile_type === 'OFFICIAL') {
        const k = normalizeText_(s.class_id) + '|' + s.normalized_name;
        if (!existingByKey[k]) existingByKey[k] = [];
        existingByKey[k].push(s);
      }
    });

    let totalRows = 0;
    let validCount = 0;
    let reviewCount = 0;
    let inserted = 0;
    let skippedDup = 0;
    const issues = [];
    const seenInFile = {};

    const toAppendStudents = [];
    const toAppendAuth = [];

    rowsFromClient.forEach((r, idx) => {
      const classId = String(r.class_id || r.B || '').trim();
      const displayName = String(r.display_name || r.C || '').trim();
      const phoneRaw = String(r.phone || r.D || '').trim();
      const note = String(r.note || r.E || '').trim();
      if (!classId && !displayName && !phoneRaw) return;
      totalRows++;

      const digits = phoneRaw.replace(/\D/g, '');
      const hasValidPhone = digits.length >= 9 && digits.length <= 12;
      const pin4 = hasValidPhone ? digits.slice(-4) : '';
      const normName = normalizeText_(displayName);
      const dupKey = normalizeText_(classId) + '|' + normName;
      seenInFile[dupKey] = (seenInFile[dupKey] || 0) + 1;

      const isDupName = seenInFile[dupKey] > 1;
      const isValidFormat = Boolean(classId && displayName && hasValidPhone);

      if (isValidFormat) {
        validCount++;
      } else {
        reviewCount++;
        issues.push({
          row_no: r.row_no || (idx + 4),
          class_id: classId,
          display_name: displayName,
          reason: !classId ? 'Thiếu lớp' : !displayName ? 'Thiếu họ tên' : 'SĐT thiếu/sai định dạng',
        });
      }

      if (dryRun) return;

      // Không tự ghi đè nếu đã tồn tại cùng lớp + cùng tên (chỉ tránh nhập lặp khi chạy lại)
      const prevCount = (existingByKey[dupKey] || []).length;
      if (prevCount >= seenInFile[dupKey]) {
        skippedDup++;
        return;
      }

      const ownerId = 'HS_' + randomCode_('', 8);
      const status = isValidFormat ? 'ACTIVE' : 'PENDING_PHONE';
      toAppendStudents.push({
        owner_id: ownerId,
        class_id: classId,
        display_name: displayName,
        normalized_name: normName,
        profile_type: 'OFFICIAL',
        status: status,
      });

      const salt = Utilities.getUuid();
      toAppendAuth.push({
        owner_id: ownerId,
        pin_hash: pin4 ? hashSecret_(pin4, salt) : '',
        pin_salt: pin4 ? salt : '',
        must_change_pin: pin4 ? 'true' : 'false',
        failed_attempts: '0',
        locked_until: '',
        recovery_code_hash: '',
        recovery_code_salt: '',
        note_masked: (isDupName ? 'TRUNG_TEN ' : '') + (hasValidPhone ? 'OK_SDT' : 'CAN_KIEM_TRA_SDT') + (note ? ' | ' + note.slice(0, 40) : ''),
        updated_at: nowIso_(),
      });
      inserted++;
    });

    if (!dryRun && toAppendStudents.length > 0) {
      const shStu = getSheet_(SHEET_NAMES.HOC_SINH);
      const shAuth = getSheet_(SHEET_NAMES._AUTH);
      const stuStart = shStu.getLastRow() + 1;
      const stuVals = toAppendStudents.map((o) => SHEET_HEADERS.HOC_SINH.map((h) => safeText_(o[h])));
      shStu.getRange(stuStart, 1, stuVals.length, SHEET_HEADERS.HOC_SINH.length).setNumberFormat('@').setValues(stuVals);

      const authStart = shAuth.getLastRow() + 1;
      const authVals = toAppendAuth.map((o) => SHEET_HEADERS._AUTH.map((h) => safeText_(o[h])));
      shAuth.getRange(authStart, 1, authVals.length, SHEET_HEADERS._AUTH.length).setNumberFormat('@').setValues(authVals);
      logAudit_('TEACHER', 'TEACHER_ADMIN', 'IMPORT_ROSTER', '', 'total=' + totalRows + ',inserted=' + inserted + ',review=' + reviewCount);
    }

    return {
      ok: true,
      dry_run: Boolean(dryRun),
      summary: {
        total_rows: totalRows,
        valid_format: validCount,
        needs_review: reviewCount,
        inserted: inserted,
        skipped_existing: skippedDup,
        expected_check: { total: 367, valid: 345, review: 22 },
      },
      issues: issues.slice(0, 50),
    };
  } finally {
    lock.releaseLock();
  }
}

/** Giáo viên nhập trực tiếp từ Spreadsheet ID chứa trang Tat_ca (chỉ đọc) */
function apiTeacherImportRosterFromSheetId(token, rosterSheetUrlOrId, dryRun) {
  verifySession_(token, 'TEACHER');
  const id = extractDriveId_(rosterSheetUrlOrId);
  if (!id) return { ok: false, error: 'ID hoặc liên kết Google Sheets danh sách không hợp lệ.' };
  const ss = SpreadsheetApp.openById(id);
  const sh = ss.getSheetByName('Tat_ca');
  if (!sh) return { ok: false, error: 'Không tìm thấy trang "Tat_ca" trong bảng tính danh sách.' };
  const lastRow = sh.getLastRow();
  if (lastRow < 4) return { ok: false, error: 'Trang Tat_ca chưa có dữ liệu từ dòng 4.' };
  // Cột B=2, C=3, D=4, E=5
  const vals = sh.getRange(4, 2, lastRow - 3, 4).getDisplayValues();
  const rows = vals.map((v, i) => ({
    row_no: i + 4,
    class_id: v[0],
    display_name: v[1],
    phone: v[2],
    note: v[3],
  }));
  return apiTeacherImportRosterRows(token, rows, dryRun);
}

// ============================================================================
// 6. DANH MỤC ĐỀ & ĐỒNG BỘ DRIVE QUA Drive.Changes.list
// ============================================================================

function parseExamMetadataFromName_(name, folderPath) {
  const full = (folderPath ? folderPath + '/' : '') + String(name || '');
  const yearMatch = full.match(/20\d{2}/);
  const classMatch = full.match(/(?:lop|khối|khoi|t)?\s*([6-9][A-Z0-9]*)/i);
  const isEndTerm1 = /2\.\s*HKI|CKI|Cuoi\s*ki\s*I|Cuoi\s*ky\s*I/i.test(full);
  const term = isEndTerm1 ? 'CKI' : (/HKII|CKII/i.test(full) ? 'CKII' : (/GKI/i.test(full) ? 'GKI' : (/GKII/i.test(full) ? 'GKII' : 'KHAC')));
  // Không biến "Đề 01" thành "Lần 1"
  const roundMatch = full.match(/(?:Lần|Lan)\s*(\d+)/i);
  const examCodeMatch = full.match(/(?:Đề|De)\s*0*(\d+[A-Z]?)/i);
  const isAnswer = /(?:^|[_\s\-])(DA|dap\s*an|loi\s*giai|huong\s*dan\s*cham)(?:[_\s\-.]|$)/i.test(String(name || ''));
  const isCombinedWithKey = /(?:de\s*va\s*dap\s*an|kem\s*loi\s*giai|co\s*dap\s*an)/i.test(String(name || ''));

  return {
    year: yearMatch ? yearMatch[0] : String(new Date().getFullYear()),
    class_id: classMatch ? classMatch[1].toUpperCase() : '',
    term: term,
    round_no: roundMatch ? roundMatch[1] : '1',
    exam_code: examCodeMatch ? ('D' + String(examCodeMatch[1]).padStart(2, '0')) : '',
    is_answer_or_combined: isAnswer || isCombinedWithKey,
  };
}

function syncDriveChangesInternal_(force) {
  const cache = CacheService.getScriptCache();
  if (!force) {
    const lastTs = Number(cache.get(DRIVE_SYNC_CACHE_KEY) || '0');
    if (Date.now() - lastTs < DRIVE_SYNC_MIN_INTERVAL_MS) {
      return { ok: true, skipped_by_cache: true, changes_processed: 0 };
    }
  }

  const props = PropertiesService.getScriptProperties();
  let pageToken = props.getProperty('DRIVE_CHANGES_TOKEN');
  const examsFolderId = props.getProperty('EXAMS_FOLDER_ID');
  const geminiOutId = props.getProperty('GEMINI_OUT_FOLDER_ID');
  const dotOutId = props.getProperty('DOT_OUT_FOLDER_ID');

  if (!pageToken) {
    try {
      pageToken = String(Drive.Changes.getStartPageToken().startPageToken);
      props.setProperty('DRIVE_CHANGES_TOKEN', pageToken);
    } catch (err) {
      return { ok: false, error: 'Chưa bật dịch vụ Drive API nâng cao (Drive v3): ' + err };
    }
  }

  let changesProcessed = 0;
  let newExamsIndexed = 0;
  let currentToken = pageToken;
  let nextPageToken = null;
  const batches = readTable_(SHEET_NAMES.DOT_THI);

  do {
    const resp = Drive.Changes.list(currentToken, {
      includeRemoved: true,
      pageSize: 100,
      fields: 'nextPageToken,newStartPageToken,changes(fileId,removed,file(id,name,mimeType,parents,trashed,version,modifiedTime))',
    });

    const changes = resp.changes || [];
    changes.forEach((ch) => {
      changesProcessed++;
      if (!ch.file || ch.removed || ch.file.trashed) return;
      const parents = ch.file.parents || [];

      // Cập nhật exam_revision nếu tệp đề thay đổi
      if (examsFolderId && parents.indexOf(examsFolderId) !== -1) {
        const meta = parseExamMetadataFromName_(ch.file.name, '');
        if (meta.is_answer_or_combined) return; // Ẩn đáp án / tệp gộp lời giải
        const existing = batches.find((b) => b.exam_file_id === ch.file.id);
        if (existing) {
          updateRowObj_(SHEET_NAMES.DOT_THI, existing._row, {
            exam_revision: String(ch.file.version || ch.file.modifiedTime || ''),
          });
        } else {
          const batchId = ('BT_' + meta.year + '_' + (meta.class_id || 'CHUNG') + '_' + meta.term + '_L' + meta.round_no + '_' + (meta.exam_code || randomCode_('', 4))).toUpperCase();
          appendRowObj_(SHEET_NAMES.DOT_THI, {
            batch_id: batchId,
            year: meta.year,
            class_id: meta.class_id || 'CHUNG',
            category: 'KIEM_TRA',
            term: meta.term,
            round_no: meta.round_no,
            exam_code: meta.exam_code || 'D01',
            exam_revision: String(ch.file.version || '1'),
            exam_file_id: ch.file.id,
            input_folder_id: props.getProperty('AI_INPUT_FOLDER_ID') || '',
            state: 'DRAFT',
            title: ch.file.name.replace(/\.[^/.]+$/, ''),
            allow_temp_profile: 'true',
            require_teacher_publish: 'true',
            exam_type: 'IMPORTANT',
            max_score: '10',
            class_access_code: '',
            is_paper_exam: 'false',
          });
          newExamsIndexed++;
        }
      }

      // Đánh dấu cần đọc lại kết quả AI nếu có tệp mới trong vùng đầu ra
      if ((geminiOutId && parents.indexOf(geminiOutId) !== -1) || (dotOutId && parents.indexOf(dotOutId) !== -1)) {
        setSyncState_('ai_output_dirty', 'true');
      }
    });

    if (resp.newStartPageToken) {
      props.setProperty('DRIVE_CHANGES_TOKEN', String(resp.newStartPageToken));
    }
    nextPageToken = resp.nextPageToken || null;
    if (nextPageToken) currentToken = nextPageToken;
  } while (nextPageToken);

  cache.put(DRIVE_SYNC_CACHE_KEY, String(Date.now()), 300);
  return { ok: true, changes_processed: changesProcessed, new_exams_indexed: newExamsIndexed };
}

function apiTeacherSyncNow(token) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) {
    return { ok: false, error: 'Hệ thống đang đồng bộ, vui lòng đợi vài giây rồi thử lại.' };
  }
  try {
    const syncRes = syncDriveChangesInternal_(true);
    const aiRes = ingestAiResultsInternal_();
    const recRes = reconcileAllInternal_();
    return { ok: true, sync: syncRes, ai: aiRes, reconcile: recRes, synced_at: nowIso_() };
  } finally {
    lock.releaseLock();
  }
}

function apiTeacherCreateBatch(token, payload) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const props = PropertiesService.getScriptProperties();
    const year = String(payload.year || new Date().getFullYear()).trim();
    const classId = String(payload.class_id || '9A').trim();
    const term = String(payload.term || 'CKI').trim();
    const roundNo = String(payload.round_no || '1').trim();
    const examCode = String(payload.exam_code || 'D01').trim();
    const batchId = String(payload.batch_id || (year + '_' + classId + '_' + term + '_L' + roundNo + '_' + examCode)).replace(/[^A-Za-z0-9_\-]/g, '').toUpperCase();

    const existing = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
    if (existing) {
      return { ok: false, error: 'Mã đợt thi đã tồn tại: ' + batchId };
    }

    appendRowObj_(SHEET_NAMES.DOT_THI, {
      batch_id: batchId,
      year: year,
      class_id: classId,
      category: String(payload.category || 'KIEM_TRA'),
      term: term,
      round_no: roundNo,
      exam_code: examCode,
      exam_revision: '1',
      exam_file_id: extractDriveId_(payload.exam_file_id || ''),
      input_folder_id: props.getProperty('AI_INPUT_FOLDER_ID') || '',
      state: String(payload.state || 'OPEN'),
      title: String(payload.title || ('Đợt ' + batchId)),
      allow_temp_profile: payload.allow_temp_profile === false ? 'false' : 'true',
      require_teacher_publish: payload.exam_type === 'PRACTICE' ? 'false' : 'true',
      exam_type: payload.exam_type === 'PRACTICE' ? 'PRACTICE' : 'IMPORTANT',
      max_score: String(payload.max_score || '10'),
      class_access_code: String(payload.class_access_code || '').trim(),
      is_paper_exam: payload.is_paper_exam ? 'true' : 'false',
    });
    logAudit_('TEACHER', 'TEACHER_ADMIN', 'CREATE_BATCH', batchId, payload.title || '');
    return { ok: true, batch_id: batchId };
  } finally {
    lock.releaseLock();
  }
}

function apiTeacherUpdateBatchState(token, batchId, newState) {
  verifySession_(token, 'TEACHER');
  const allowed = ['DRAFT', 'OPEN', 'CLOSED', 'ARCHIVED'];
  if (allowed.indexOf(newState) === -1) return { ok: false, error: 'Trạng thái không hợp lệ.' };
  const row = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
  if (!row) return { ok: false, error: 'Không tìm thấy đợt thi.' };
  updateRowObj_(SHEET_NAMES.DOT_THI, row._row, { state: newState });
  return { ok: true };
}

// ============================================================================
// 7. CỔNG HỌC SINH: XEM ĐỢT, TẢI TRANG TUẦN TỰ, NỘP BÀI CHỐNG TRÙNG
// ============================================================================

function apiStudentListBatches(token, classAccessCode) {
  const sess = verifySession_(token, 'STUDENT');
  // Đồng bộ nền nhẹ nếu chỉ mục đã cũ (có cache + khóa ngắn)
  try { syncDriveChangesInternal_(false); } catch (_) {}

  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const subs = readTable_(SHEET_NAMES.BAI_NOP).filter((s) => s.owner_id === sess.owner_id);
  const pubs = readTable_(SHEET_NAMES.CONG_BO);
  const kqs = readTable_(SHEET_NAMES.KQ_NGUON);
  const codeInput = String(classAccessCode || '').trim().toUpperCase();

  const visible = batches.filter((b) => {
    if (b.state !== 'OPEN') return false;
    const sameClass = normalizeText_(b.class_id) === normalizeText_(sess.class_id) || b.class_id === 'CHUNG';
    if (!sameClass) return false;
    if (sess.profile_type === 'TEMP' && b.allow_temp_profile === 'false') return false;
    if (b.class_access_code && b.class_access_code.toUpperCase() !== codeInput) return false;
    return true;
  });

  const result = visible.map((b) => {
    const mySubs = subs.filter((s) => s.batch_id === b.batch_id).sort((x, y) => Number(y.version_no) - Number(x.version_no));
    const latest = mySubs[0] || null;
    let statusText = 'Chưa nộp';
    let score = null;
    let maxScore = b.max_score || '10';
    let publicationId = null;
    let canViewGraded = false;

    if (latest) {
      const pub = pubs.find(
        (p) => p.submission_id === latest.submission_id &&
               p.version_no === latest.version_no &&
               p.review_round === latest.review_round &&
               p.state === 'PUBLISHED'
      );
      if (pub) {
        statusText = 'Đã công bố';
        score = pub.score;
        maxScore = pub.max_score || maxScore;
        publicationId = pub.publication_id;
        canViewGraded = Boolean(pub.chosen_file_id);
      } else {
        const distinctSources = {};
        kqs.forEach((k) => {
          if (k.submission_id === latest.submission_id && k.version_no === latest.version_no && k.review_round === latest.review_round && k.state === 'FINAL') {
            distinctSources[k.source] = true;
          }
        });
        const cnt = Object.keys(distinctSources).length;
        statusText = cnt === 0 ? 'Đã nộp' : (cnt === 1 ? 'Đã nhận 1/2 kết quả' : 'Đang đối soát / chờ thầy duyệt');
      }
    }

    return {
      batch_id: b.batch_id,
      title: b.title || b.batch_id,
      year: b.year,
      class_id: b.class_id,
      term: b.term,
      round_no: b.round_no,
      exam_code: b.exam_code,
      is_paper_exam: b.is_paper_exam === 'true',
      has_exam_file: Boolean(b.exam_file_id),
      latest_submission: latest ? {
        submission_id: latest.submission_id,
        version_no: latest.version_no,
        review_round: latest.review_round,
        page_count: latest.page_count,
        submitted_at: latest.submitted_at,
        receipt: latest.receipt,
        status_text: statusText,
        score: score,
        max_score: maxScore,
        publication_id: publicationId,
        can_view_graded: canViewGraded,
      } : null,
    };
  });

  return { ok: true, batches: result };
}

/** Tải từng trang tạm ngoài vùng AI quét (hỗ trợ resume khi mất mạng) */
function apiStudentUploadTempPage(token, payload) {
  const sess = verifySession_(token, 'STUDENT');
  const batchId = String(payload.batch_id || '').trim();
  const clientSessionId = String(payload.client_session_id || '').trim();
  const pageIndex = Number(payload.page_index || 1);
  const mimeType = String(payload.mime_type || 'image/jpeg');
  const base64Data = String(payload.base64_data || '');

  if (!batchId || !clientSessionId || !base64Data) {
    return { ok: false, error: 'Thiếu dữ liệu trang tải lên.' };
  }

  const batch = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
  if (!batch || batch.state !== 'OPEN') {
    return { ok: false, error: 'Đợt thi hiện không mở nhận bài.' };
  }

  const props = PropertiesService.getScriptProperties();
  const tempFolder = DriveApp.getFolderById(props.getProperty('TEMP_UPLOAD_FOLDER_ID'));

  // Kiểm tra idempotency: nếu trang đã tải thành công trong cùng session thì trả lại ID cũ
  const existingTemp = readTable_(SHEET_NAMES._UPLOAD_TEMP).find(
    (u) => u.client_session_id === clientSessionId && u.owner_id === sess.owner_id && Number(u.page_index) === pageIndex && u.status === 'UPLOADED'
  );
  if (existingTemp) {
    return { ok: true, reused: true, temp_file_id: existingTemp.temp_file_id, page_index: pageIndex };
  }

  // Ghi tệp ngoài lock để không giữ khóa khi tải ảnh/PDF
  const decoded = Utilities.base64Decode(base64Data);
  const ext = mimeType === 'application/pdf' ? 'pdf' : 'jpg';
  const fileName = 'TEMP_' + clientSessionId + '_P' + pageIndex + '.' + ext;
  const blob = Utilities.newBlob(decoded, mimeType, fileName);
  const file = tempFolder.createFile(blob);

  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    appendRowObj_(SHEET_NAMES._UPLOAD_TEMP, {
      client_session_id: clientSessionId,
      owner_id: sess.owner_id,
      batch_id: batchId,
      page_index: String(pageIndex),
      temp_file_id: file.getId(),
      mime_type: mimeType,
      size_bytes: String(decoded.length),
      status: 'UPLOADED',
      created_at: nowIso_(),
    });
  } finally {
    lock.releaseLock();
  }

  return { ok: true, temp_file_id: file.getId(), page_index: pageIndex, size_bytes: decoded.length };
}

/**
 * Hoàn tất nộp bài:
 * - Nhận 1 tệp PDF đã ghép trên thiết bị (hoặc danh sách trang đã tải tạm).
 * - Dùng LockService.getScriptLock() kiểm tra chống nộp trùng theo client_session_id.
 * - Chỉ báo "Đã nộp" sau khi xác nhận ID tệp đã lưu thành công trong vùng AI đọc.
 */
function apiStudentFinalizeSubmission(token, payload) {
  const sess = verifySession_(token, 'STUDENT');
  const batchId = String(payload.batch_id || '').trim();
  const clientSessionId = String(payload.client_session_id || '').trim();
  const pageCount = Number(payload.page_count || 1);
  const mergedPdfBase64 = payload.merged_pdf_base64 ? String(payload.merged_pdf_base64) : '';

  if (!batchId || !clientSessionId) {
    return { ok: false, error: 'Thiếu mã đợt hoặc mã phiên nộp bài.' };
  }

  const batch = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
  if (!batch || batch.state !== 'OPEN') {
    return { ok: false, error: 'Đợt thi hiện không mở nhận bài.' };
  }

  const props = PropertiesService.getScriptProperties();
  const aiInputFolder = DriveApp.getFolderById(batch.input_folder_id || props.getProperty('AI_INPUT_FOLDER_ID'));

  // Kiểm tra nhanh nếu phiên này đã hoàn tất trước đó
  const existingSub = readTable_(SHEET_NAMES.BAI_NOP).find(
    (s) => s.client_session_id === clientSessionId && s.owner_id === sess.owner_id && s.state === 'SUBMITTED'
  );
  if (existingSub) {
    return { ok: true, duplicate_prevented: true, submission: existingSub };
  }

  // Tạo tệp đầu vào hoàn chỉnh ngoài lock
  let finalFileId = '';
  let totalBytes = 0;
  const submissionId = 'SUB_' + randomCode_('', 10);

  if (mergedPdfBase64) {
    const bytes = Utilities.base64Decode(mergedPdfBase64);
    totalBytes = bytes.length;
    const fileName = batchId + '__' + submissionId + '__V1__R0.pdf';
    const file = aiInputFolder.createFile(Utilities.newBlob(bytes, 'application/pdf', fileName));
    finalFileId = file.getId();
  } else {
    const tempPages = readTable_(SHEET_NAMES._UPLOAD_TEMP)
      .filter((u) => u.client_session_id === clientSessionId && u.owner_id === sess.owner_id && u.status === 'UPLOADED')
      .sort((a, b) => Number(a.page_index) - Number(b.page_index));
    if (tempPages.length === 0) {
      return { ok: false, error: 'Chưa có trang bài làm nào được tải lên thành công.' };
    }
    const targetSubFolder = getOrCreateChildFolder_(aiInputFolder, batchId + '__' + submissionId);
    tempPages.forEach((tp) => {
      const f = DriveApp.getFileById(tp.temp_file_id);
      f.makeCopy('P' + String(tp.page_index).padStart(2, '0') + '_' + submissionId + '.jpg', targetSubFolder);
      totalBytes += Number(tp.size_bytes || 0);
    });
    finalFileId = targetSubFolder.getId();
  }

  // Khóa ngắn để ghi trạng thái chuẩn & chống trùng
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const allSubs = readTable_(SHEET_NAMES.BAI_NOP);
    const recheck = allSubs.find(
      (s) => s.client_session_id === clientSessionId && s.owner_id === sess.owner_id && s.state === 'SUBMITTED'
    );
    if (recheck) {
      return { ok: true, duplicate_prevented: true, submission: recheck };
    }

    const priorVersions = allSubs.filter((s) => s.owner_id === sess.owner_id && s.batch_id === batchId);
    const versionNo = String(priorVersions.length + 1);
    const receipt = 'BN-' + randomCode_('', 8);
    const submittedAt = nowIso_();

    const record = {
      submission_id: submissionId,
      owner_id: sess.owner_id,
      batch_id: batchId,
      version_no: versionNo,
      input_file_id: finalFileId,
      page_count: String(pageCount),
      submitted_at: submittedAt,
      receipt: receipt,
      state: 'SUBMITTED',
      client_session_id: clientSessionId,
      file_size_bytes: String(totalBytes),
      review_round: '0',
      notes: '',
    };
    appendRowObj_(SHEET_NAMES.BAI_NOP, record);

    // Đẩy hàng đợi vào 2 bảng trung gian cho Gemini & Dot (chỉ có mã bài, mã đợt, ID tệp)
    enqueueBridgeRow_(props.getProperty('GEMINI_SHEET_ID'), record);
    enqueueBridgeRow_(props.getProperty('DOT_SHEET_ID'), record);

    logAudit_('STUDENT', sess.owner_id, 'SUBMIT_OK', submissionId, 'batch=' + batchId + ',v=' + versionNo);
    return { ok: true, submission: record, message: 'Đã nộp bài thành công!' };
  } finally {
    lock.releaseLock();
  }
}

function enqueueBridgeRow_(bridgeSheetId, subRecord) {
  if (!bridgeSheetId) return;
  try {
    const ss = SpreadsheetApp.openById(bridgeSheetId);
    const sh = ss.getSheetByName('QUEUE');
    if (!sh) return;
    sh.appendRow([
      safeText_(subRecord.submission_id),
      safeText_(subRecord.batch_id),
      safeText_(subRecord.version_no),
      safeText_(subRecord.review_round),
      safeText_(subRecord.input_file_id),
      safeText_(subRecord.page_count),
      safeText_(subRecord.submitted_at),
      'READY',
    ]);
  } catch (err) {
    logAudit_('SYSTEM', 'bridge', 'ENQUEUE_WARN', subRecord.submission_id, String(err));
  }
}

/** Xem bài đã chấm qua máy chủ xác thực chủ + bản công bố (không mở public link) */
function apiStudentViewGradedFile(token, publicationId) {
  const sess = verifySession_(token, 'STUDENT');
  const pub = readTable_(SHEET_NAMES.CONG_BO).find((p) => p.publication_id === publicationId && p.state === 'PUBLISHED');
  if (!pub) return { ok: false, error: 'Chưa có bản công bố hợp lệ.' };

  const sub = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.submission_id === pub.submission_id);
  if (!sub || sub.owner_id !== sess.owner_id) {
    logAudit_('STUDENT', sess.owner_id, 'CROSS_VIEW_BLOCKED', publicationId, '');
    return { ok: false, error: 'FORBIDDEN: Bạn không có quyền xem bài làm của người khác.' };
  }

  if (!pub.chosen_file_id) {
    return { ok: false, error: 'Bản công bố này chưa có tệp bài đã chấm đính kèm.' };
  }

  try {
    const file = DriveApp.getFileById(pub.chosen_file_id);
    const blob = file.getBlob();
    const bytes = blob.getBytes();
    if (bytes.length > 8 * 1024 * 1024) {
      return { ok: false, error: 'Tệp quá lớn để tải một lần (>8MB). Hãy nhờ thầy chia nhỏ trang.' };
    }
    return {
      ok: true,
      file_name: file.getName(),
      mime_type: blob.getContentType(),
      base64: Utilities.base64Encode(bytes),
    };
  } catch (err) {
    return { ok: false, error: 'Không đọc được tệp bài đã chấm: ' + err };
  }
}

/** Học sinh gửi yêu cầu chấm lại (giữ nguyên bài & điểm cũ, tăng review_round) */
function apiStudentRequestReview(token, payload) {
  const sess = verifySession_(token, 'STUDENT');
  const publicationId = String(payload.publication_id || '').trim();
  const question = String(payload.question || '').trim();
  const page = String(payload.page || '').trim();
  const reason = String(payload.reason || '').trim();

  if (!publicationId || !reason) {
    return { ok: false, error: 'Vui lòng nêu rõ lý do yêu cầu chấm lại.' };
  }

  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const pub = readTable_(SHEET_NAMES.CONG_BO).find((p) => p.publication_id === publicationId);
    if (!pub) return { ok: false, error: 'Không tìm thấy bản công bố.' };
    const sub = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.submission_id === pub.submission_id);
    if (!sub || sub.owner_id !== sess.owner_id) {
      return { ok: false, error: 'FORBIDDEN: Không thể yêu cầu chấm lại bài của người khác.' };
    }

    const nextRound = String((parseInt(sub.review_round || '0', 10) || 0) + 1);
    const reqId = 'CL_' + randomCode_('', 8);
    appendRowObj_(SHEET_NAMES.CHAM_LAI, {
      request_id: reqId,
      publication_id: publicationId,
      submission_id: sub.submission_id,
      batch_id: sub.batch_id,
      owner_id: sess.owner_id,
      review_round: nextRound,
      question: question,
      page: page,
      reason: reason,
      status: 'PENDING',
      teacher_reply: '',
      created_at: nowIso_(),
      updated_at: nowIso_(),
    });

    // Giữ nguyên bản công bố cũ, chỉ đánh dấu vòng chấm mới cho bản nộp
    updateRowObj_(SHEET_NAMES.BAI_NOP, sub._row, { review_round: nextRound });

    // Đẩy vào hàng đợi 2 AI với review_round mới
    const props = PropertiesService.getScriptProperties();
    const updatedSub = Object.assign({}, sub, { review_round: nextRound });
    enqueueBridgeRow_(props.getProperty('GEMINI_SHEET_ID'), updatedSub);
    enqueueBridgeRow_(props.getProperty('DOT_SHEET_ID'), updatedSub);

    logAudit_('STUDENT', sess.owner_id, 'REQUEST_REVIEW', reqId, 'round=' + nextRound);
    return { ok: true, request_id: reqId, review_round: nextRound, message: 'Đã gửi yêu cầu chấm lại. Điểm cũ vẫn được giữ nguyên trong lúc chờ đối chiếu mới.' };
  } finally {
    lock.releaseLock();
  }
}

// ============================================================================
// 8. NHẬP KẾT QUẢ 2 AI (CSV/JSON HOẶC 2 BẢNG SHEETS TRUNG GIAN) & ĐỐI CHIẾU
// ============================================================================

function ingestAiResultsInternal_() {
  const props = PropertiesService.getScriptProperties();
  let imported = 0;

  // Nguồn xác định hoàn toàn từ ID tệp/vùng đầu ra đã cấu hình
  imported += readBridgeOutputSheet_(props.getProperty('GEMINI_SHEET_ID'), 'GEMINI');
  imported += readBridgeOutputSheet_(props.getProperty('DOT_SHEET_ID'), 'DOT');
  imported += readCsvJsonFromFolder_(props.getProperty('GEMINI_OUT_FOLDER_ID'), 'GEMINI');
  imported += readCsvJsonFromFolder_(props.getProperty('DOT_OUT_FOLDER_ID'), 'DOT');

  setSyncState_('ai_output_dirty', 'false');
  return { ok: true, imported: imported };
}

function readBridgeOutputSheet_(sheetId, source) {
  if (!sheetId) return 0;
  try {
    const ss = SpreadsheetApp.openById(sheetId);
    const sh = ss.getSheetByName('OUTPUT');
    if (!sh || sh.getLastRow() < 2) return 0;
    const values = sh.getRange(1, 1, sh.getLastRow(), sh.getLastColumn()).getDisplayValues();
    const headers = values[0].map((h) => h.trim().toLowerCase());
    let count = 0;
    for (let r = 1; r < values.length; r++) {
      const obj = {};
      headers.forEach((h, i) => { obj[h] = values[r][i]; });
      if (upsertKqNguon_(source, obj, 'SHEET:' + sheetId + '#R' + (r + 1))) count++;
    }
    return count;
  } catch (err) {
    logAudit_('SYSTEM', source, 'BRIDGE_READ_ERR', sheetId, String(err));
    return 0;
  }
}

function readCsvJsonFromFolder_(folderId, source) {
  if (!folderId) return 0;
  let count = 0;
  try {
    const folder = DriveApp.getFolderById(folderId);
    const files = folder.getFiles();
    while (files.hasNext()) {
      const f = files.next();
      const name = f.getName().toLowerCase();
      if (!name.endsWith('.csv') && !name.endsWith('.json')) continue;
      const text = f.getBlob().getDataAsString('UTF-8');
      if (name.endsWith('.json')) {
        const parsed = JSON.parse(text);
        const list = Array.isArray(parsed) ? parsed : [parsed];
        list.forEach((item) => {
          if (upsertKqNguon_(source, item, 'JSON:' + f.getId())) count++;
        });
      } else {
        const csvRows = Utilities.parseCsv(text);
        if (csvRows.length < 2) continue;
        const headers = csvRows[0].map((h) => h.trim().toLowerCase());
        for (let r = 1; r < csvRows.length; r++) {
          const obj = {};
          headers.forEach((h, i) => { obj[h] = csvRows[r][i]; });
          if (upsertKqNguon_(source, obj, 'CSV:' + f.getId())) count++;
        }
      }
    }
  } catch (err) {
    logAudit_('SYSTEM', source, 'FOLDER_READ_ERR', folderId, String(err));
  }
  return count;
}

function upsertKqNguon_(source, item, rawRef) {
  const submissionId = String(item.submission_id || '').trim();
  const batchId = String(item.batch_id || '').trim();
  const versionNo = String(item.version_no || '1').trim();
  const reviewRound = String(item.review_round || '0').trim();
  if (!submissionId || !batchId) return false;

  const existingRows = readTable_(SHEET_NAMES.KQ_NGUON);
  const found = existingRows.find(
    (k) => k.submission_id === submissionId &&
           k.batch_id === batchId &&
           k.version_no === versionNo &&
           k.review_round === reviewRound &&
           k.source === source
  );

  const scoreVal = item.score === '' || item.score === null || item.score === undefined ? '' : String(item.score).trim();
  const stateVal = String(item.state || 'REVIEW').trim().toUpperCase();
  const needsReview = String(item.needs_review || 'false').trim().toLowerCase() === 'true' ? 'true' : 'false';
  const fileId = extractDriveId_(item.result_file_id || item.file_id || '');

  const rec = {
    submission_id: submissionId,
    batch_id: batchId,
    version_no: versionNo,
    review_round: reviewRound,
    source: source,
    score: scoreVal,
    max_score: String(item.max_score || '10').trim(),
    file_id: fileId,
    file_revision: String(item.file_revision || '1'),
    state: stateVal,
    needs_review: needsReview,
    imported_at: nowIso_(),
    raw_ref: rawRef || '',
  };

  if (found) {
    if (found.score === rec.score && found.state === rec.state && found.file_id === rec.file_id && found.needs_review === rec.needs_review) {
      return false; // Không đổi
    }
    updateRowObj_(SHEET_NAMES.KQ_NGUON, found._row, rec);
  } else {
    appendRowObj_(SHEET_NAMES.KQ_NGUON, rec);
  }
  return true;
}

/**
 * Đối chiếu kết quả 2 nguồn (Gemini & Dot) theo đúng quy tắc Mục 6:
 * - Ô trống != 0; 8,5 == 8.50 trên cùng thang.
 * - Không lấy trung bình, không tự chọn điểm cao hơn, không đếm 1 nguồn 2 lần.
 * - Tự công bố bài luyện tập; bài quan trọng đưa duyệt hoặc cảnh báo Cần xử lý.
 */
function reconcileAllInternal_() {
  const props = PropertiesService.getScriptProperties();
  const preferred = props.getProperty('PREFERRED_RESULT_SOURCE') || 'GEMINI';

  const subs = readTable_(SHEET_NAMES.BAI_NOP);
  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const kqs = readTable_(SHEET_NAMES.KQ_NGUON);
  const pubs = readTable_(SHEET_NAMES.CONG_BO);
  const alerts = readTable_(SHEET_NAMES.CAN_XU_LY);

  let published = 0;
  let alertsCreated = 0;

  subs.forEach((sub) => {
    const batch = batches.find((b) => b.batch_id === sub.batch_id);
    if (!batch) return;
    const relevant = kqs.filter(
      (k) => k.submission_id === sub.submission_id &&
             k.batch_id === sub.batch_id &&
             k.version_no === sub.version_no &&
             k.review_round === sub.review_round
    );
    if (relevant.length === 0) return;

    const bySource = {};
    relevant.forEach((k) => { bySource[k.source] = k; });
    const sources = Object.keys(bySource);

    // Kiểm tra nếu có bất kỳ bản nào cần REVIEW hoặc thiếu tệp
    const hasReviewFlag = sources.some((src) => bySource[src].state !== 'FINAL' || bySource[src].needs_review === 'true');
    if (hasReviewFlag) {
      alertsCreated += ensureAlert_(alerts, sub, 'KET_QUA_TAM_HOAC_CAN_XEM', sources.map((s) => s + ':' + bySource[s].score + '(' + bySource[s].state + ')').join('; '));
      return;
    }

    if (sources.length < 2) return; // Mới nhận 1/2 kết quả -> giữ chờ

    const s1 = bySource[sources[0]];
    const s2 = bySource[sources[1]];
    const n1 = parseScore_(s1.score);
    const n2 = parseScore_(s2.score);
    const m1 = parseScore_(s1.max_score);
    const m2 = parseScore_(s2.max_score);

    if (n1 === null || n2 === null) {
      alertsCreated += ensureAlert_(alerts, sub, 'DIEM_TRONG_HOAC_LOI_DINH_DANG', sources[0] + ':' + s1.score + ' | ' + sources[1] + ':' + s2.score);
      return;
    }
    if (!scoresEqual_(m1, m2)) {
      alertsCreated += ensureAlert_(alerts, sub, 'KHAC_THANG_DIEM', sources[0] + ':/' + s1.max_score + ' | ' + sources[1] + ':/' + s2.max_score);
      return;
    }
    if (!scoresEqual_(n1, n2)) {
      alertsCreated += ensureAlert_(alerts, sub, 'LECH_DIEM_2_NGUON', sources[0] + ':' + s1.score + ' | ' + sources[1] + ':' + s2.score);
      return;
    }

    // Đã khớp 2/2 nguồn cùng thang, cùng vòng
    const existingPub = pubs.find(
      (p) => p.submission_id === sub.submission_id &&
             p.version_no === sub.version_no &&
             p.review_round === sub.review_round
    );
    if (existingPub) return;

    const chosen = bySource[preferred] || s1;
    const alt = chosen.source === s1.source ? s2 : s1;
    const isImportant = batch.exam_type === 'IMPORTANT' || batch.require_teacher_publish === 'true' || Number(sub.review_round) > 0;

    if (isImportant) {
      alertsCreated += ensureAlert_(alerts, sub, 'KHOP_2_2_CHO_GIAO_VIEN_DUYET', chosen.source + ':' + chosen.score + ' == ' + alt.source + ':' + alt.score);
      return;
    }

    appendRowObj_(SHEET_NAMES.CONG_BO, {
      publication_id: 'PUB_' + randomCode_('', 8),
      submission_id: sub.submission_id,
      version_no: sub.version_no,
      review_round: sub.review_round,
      score: String(n1),
      max_score: String(m1),
      chosen_file_id: chosen.file_id,
      chosen_source: chosen.source,
      published_at: nowIso_(),
      state: 'PUBLISHED',
      published_by: 'AUTO_MATCH_2_2',
      alt_file_id: alt.file_id,
      alt_source: alt.source,
    });
    published++;
  });

  return { ok: true, published: published, alerts: alertsCreated };
}

function ensureAlert_(alertsTable, sub, reason, sourceRefs) {
  const exists = alertsTable.find(
    (a) => a.submission_id === sub.submission_id &&
           a.version_no === sub.version_no &&
           a.review_round === sub.review_round &&
           a.reason === reason &&
           a.status === 'OPEN'
  );
  if (exists) return 0;
  appendRowObj_(SHEET_NAMES.CAN_XU_LY, {
    alert_id: 'AL_' + randomCode_('', 8),
    submission_id: sub.submission_id,
    batch_id: sub.batch_id,
    version_no: sub.version_no,
    review_round: sub.review_round,
    reason: reason,
    source_refs: sourceRefs,
    status: 'OPEN',
    resolution_note: '',
    updated_at: nowIso_(),
  });
  return 1;
}

// ============================================================================
// 9. API GIÁO VIÊN: TỔNG QUAN, DUYỆT, NHẬP KẾT QUẢ THỦ CÔNG, QUẢN LÝ PIN
// ============================================================================

function apiTeacherGetDashboard(token) {
  verifySession_(token, 'TEACHER');
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const subs = readTable_(SHEET_NAMES.BAI_NOP);
  const kqs = readTable_(SHEET_NAMES.KQ_NGUON);
  const pubs = readTable_(SHEET_NAMES.CONG_BO);
  const alerts = readTable_(SHEET_NAMES.CAN_XU_LY);
  const reviews = readTable_(SHEET_NAMES.CHAM_LAI);

  const totalBytes = subs.reduce((acc, s) => acc + (Number(s.file_size_bytes || 0) || 0), 0);
  const estMb = Math.round((totalBytes / (1024 * 1024)) * 100) / 100;
  const props = PropertiesService.getScriptProperties();

  return {
    ok: true,
    stats: {
      students_total: students.length,
      students_official: students.filter((s) => s.profile_type === 'OFFICIAL').length,
      students_temp: students.filter((s) => s.profile_type === 'TEMP').length,
      students_pending_phone: students.filter((s) => s.status === 'PENDING_PHONE').length,
      batches_open: batches.filter((b) => b.state === 'OPEN').length,
      submissions_total: subs.length,
      published_total: pubs.filter((p) => p.state === 'PUBLISHED').length,
      alerts_open: alerts.filter((a) => a.status === 'OPEN').length,
      reviews_pending: reviews.filter((r) => r.status === 'PENDING').length,
      storage_est_mb: estMb,
      storage_warning: estMb >= STORAGE_QUOTA_WARN_MB,
    },
    last_trigger_run: getSyncState_('last_trigger_run'),
    config_ids: {
      spreadsheet_id: props.getProperty('SPREADSHEET_ID') || '',
      root_folder_id: props.getProperty('ROOT_FOLDER_ID') || '',
      gemini_sheet_id: props.getProperty('GEMINI_SHEET_ID') || '',
      dot_sheet_id: props.getProperty('DOT_SHEET_ID') || '',
      gemini_out_folder_id: props.getProperty('GEMINI_OUT_FOLDER_ID') || '',
      dot_out_folder_id: props.getProperty('DOT_OUT_FOLDER_ID') || '',
    },
    batches: batches,
    submissions: subs.slice(-100).reverse().map((s) => {
      const stu = students.find((x) => x.owner_id === s.owner_id) || {};
      const myKqs = kqs.filter((k) => k.submission_id === s.submission_id && k.version_no === s.version_no && k.review_round === s.review_round);
      const pub = pubs.find((p) => p.submission_id === s.submission_id && p.version_no === s.version_no && p.review_round === s.review_round && p.state === 'PUBLISHED');
      return Object.assign({}, s, {
        student_name: stu.display_name || s.owner_id,
        class_id: stu.class_id || '',
        profile_type: stu.profile_type || '',
        kq_sources: myKqs,
        published_score: pub ? pub.score : '',
        publication_id: pub ? pub.publication_id : '',
      });
    }),
    alerts: alerts.filter((a) => a.status === 'OPEN'),
    reviews: reviews.filter((r) => r.status === 'PENDING'),
    students: students,
  };
}

/** Nút Giáo viên nhập kết quả thủ công khi AI chưa tự ghi được */
function apiTeacherManualGrade(token, payload) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const source = String(payload.source || 'TEACHER').toUpperCase();
    const ok = upsertKqNguon_(source, {
      submission_id: payload.submission_id,
      batch_id: payload.batch_id,
      version_no: payload.version_no || '1',
      review_round: payload.review_round || '0',
      score: payload.score,
      max_score: payload.max_score || '10',
      result_file_id: payload.result_file_id || '',
      state: payload.state || 'FINAL',
      needs_review: payload.needs_review ? 'true' : 'false',
    }, 'TEACHER_MANUAL');

    const recRes = reconcileAllInternal_();
    return { ok: true, updated: ok, reconcile: recRes };
  } finally {
    lock.releaseLock();
  }
}

/** Giáo viên duyệt công bố điểm từ Cần xử lý (hoặc sau khi kiểm tra 2 bản cạnh nhau) */
function apiTeacherPublishDecision(token, payload) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const submissionId = String(payload.submission_id || '').trim();
    const versionNo = String(payload.version_no || '1').trim();
    const reviewRound = String(payload.review_round || '0').trim();
    const score = parseScore_(payload.score);
    const maxScore = parseScore_(payload.max_score || '10');
    const chosenFileId = extractDriveId_(payload.chosen_file_id || '');
    const chosenSource = String(payload.chosen_source || 'TEACHER').trim();
    const note = String(payload.resolution_note || '').trim();

    if (!submissionId || score === null || maxScore === null) {
      return { ok: false, error: 'Điểm hoặc mã bài không hợp lệ.' };
    }

    const pubs = readTable_(SHEET_NAMES.CONG_BO);
    const existing = pubs.find((p) => p.submission_id === submissionId && p.version_no === versionNo && p.review_round === reviewRound);
    const pubId = existing ? existing.publication_id : ('PUB_' + randomCode_('', 8));
    const rec = {
      publication_id: pubId,
      submission_id: submissionId,
      version_no: versionNo,
      review_round: reviewRound,
      score: String(score),
      max_score: String(maxScore),
      chosen_file_id: chosenFileId,
      chosen_source: chosenSource,
      published_at: nowIso_(),
      state: 'PUBLISHED',
      published_by: 'TEACHER_APPROVED',
      alt_file_id: extractDriveId_(payload.alt_file_id || ''),
      alt_source: String(payload.alt_source || ''),
    };

    if (existing) {
      updateRowObj_(SHEET_NAMES.CONG_BO, existing._row, rec);
    } else {
      appendRowObj_(SHEET_NAMES.CONG_BO, rec);
    }

    // Đóng cảnh báo liên quan
    readTable_(SHEET_NAMES.CAN_XU_LY).forEach((a) => {
      if (a.submission_id === submissionId && a.version_no === versionNo && a.review_round === reviewRound && a.status === 'OPEN') {
        updateRowObj_(SHEET_NAMES.CAN_XU_LY, a._row, { status: 'RESOLVED', resolution_note: note, updated_at: nowIso_() });
      }
    });

    logAudit_('TEACHER', 'TEACHER_ADMIN', 'PUBLISH_DECISION', pubId, 'score=' + score);
    return { ok: true, publication_id: pubId };
  } finally {
    lock.releaseLock();
  }
}

/** Giáo viên phản hồi yêu cầu chấm lại */
function apiTeacherReplyReview(token, requestId, status, teacherReply) {
  verifySession_(token, 'TEACHER');
  const rows = readTable_(SHEET_NAMES.CHAM_LAI);
  const found = rows.find((r) => r.request_id === requestId);
  if (!found) return { ok: false, error: 'Không tìm thấy yêu cầu chấm lại.' };
  updateRowObj_(SHEET_NAMES.CHAM_LAI, found._row, {
    status: status || 'DONE',
    teacher_reply: String(teacherReply || ''),
    updated_at: nowIso_(),
  });
  return { ok: true };
}

/** Giáo viên đặt lại PIN cho học sinh (giữ số 0 đầu) & mở khóa tài khoản */
function apiTeacherResetStudentPin(token, ownerId, newPin) {
  verifySession_(token, 'TEACHER');
  const pin = String(newPin || '').trim();
  if (!/^\d{4,8}$/.test(pin)) {
    return { ok: false, error: 'PIN phải gồm 4–8 chữ số.' };
  }
  const auth = readTable_(SHEET_NAMES._AUTH).find((a) => a.owner_id === ownerId);
  const salt = Utilities.getUuid();
  const patch = {
    pin_hash: hashSecret_(pin, salt),
    pin_salt: salt,
    must_change_pin: 'true',
    failed_attempts: '0',
    locked_until: '',
    updated_at: nowIso_(),
  };
  if (auth) {
    updateRowObj_(SHEET_NAMES._AUTH, auth._row, patch);
  } else {
    appendRowObj_(SHEET_NAMES._AUTH, Object.assign({ owner_id: ownerId, recovery_code_hash: '', recovery_code_salt: '', note_masked: 'CAP_PIN_MOI' }, patch));
  }
  // Thu hồi các phiên cũ để đảm bảo an toàn
  readTable_(SHEET_NAMES._SESSIONS).forEach((s) => {
    if (s.owner_id === ownerId && s.revoked !== 'true') {
      updateRowObj_(SHEET_NAMES._SESSIONS, s._row, { revoked: 'true' });
    }
  });
  logAudit_('TEACHER', 'TEACHER_ADMIN', 'RESET_PIN', ownerId, '');
  return { ok: true, message: 'Đã đặt lại PIN và thu hồi các phiên đăng nhập cũ của học sinh.' };
}

/** Giáo viên thu hồi toàn bộ phiên của 1 học sinh */
function apiTeacherRevokeStudentSessions(token, ownerId) {
  verifySession_(token, 'TEACHER');
  let count = 0;
  readTable_(SHEET_NAMES._SESSIONS).forEach((s) => {
    if (s.owner_id === ownerId && s.revoked !== 'true') {
      updateRowObj_(SHEET_NAMES._SESSIONS, s._row, { revoked: 'true' });
      count++;
    }
  });
  return { ok: true, revoked_count: count };
}

/** Xuất báo cáo CSV điểm (giữ ô trống cho chưa có điểm, tuyệt đối không ghi 0) */
function apiTeacherExportScoresCsv(token, batchId) {
  verifySession_(token, 'TEACHER');
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  const subs = readTable_(SHEET_NAMES.BAI_NOP).filter((s) => !batchId || s.batch_id === batchId);
  const pubs = readTable_(SHEET_NAMES.CONG_BO).filter((p) => p.state === 'PUBLISHED');

  const lines = ['owner_id,class_id,display_name,batch_id,submission_id,version_no,review_round,score,max_score,state'];
  subs.forEach((s) => {
    const stu = students.find((x) => x.owner_id === s.owner_id) || {};
    const pub = pubs.find((p) => p.submission_id === s.submission_id && p.version_no === s.version_no && p.review_round === s.review_round);
    const cols = [
      s.owner_id,
      stu.class_id || '',
      stu.display_name || '',
      s.batch_id,
      s.submission_id,
      s.version_no,
      s.review_round,
      pub ? pub.score : '', // Giữ trống nếu chưa công bố
      pub ? pub.max_score : '',
      pub ? 'PUBLISHED' : 'PENDING',
    ].map((c) => '"' + String(c).replace(/"/g, '""') + '"');
    lines.push(cols.join(','));
  });
  return { ok: true, csv: lines.join('\r\n'), filename: 'diem_an_phuc_' + (batchId || 'tat_ca') + '.csv' };
}
