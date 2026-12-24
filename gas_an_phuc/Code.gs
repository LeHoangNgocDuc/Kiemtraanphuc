/**
 * ============================================================================
 * AN PHÚC EDUCATION · WEBSITE NỘP BÀI KIỂM TRA TOÁN — PHIÊN BẢN V2.0 (GAS)
 * ----------------------------------------------------------------------------
 * - Đọc trực tiếp Google Sheet danh mục đã có (KHÔNG tạo bản trùng lặp):
 *   CATALOG_SPREADSHEET_ID = 1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk
 *   CATALOG_TAB            = CAY_THU_MUC
 *   HEADER_ROW = 5, DATA_START_ROW = 6, Cột B..L
 * - Thư mục gốc Google Drive đã có:
 *   ROOT_FOLDER_ID = 1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q
 * - Cache danh mục dùng chung 60 giây (CacheService), không quét full Drive khi HS mở web.
 * - Giữ nguyên lịch chấm Gemini (17:30) và Dot (18:00), không gọi API trả phí.
 * ============================================================================
 */

const APP_VERSION = '2026.12.25-v2.0-gas';
const TZ = 'Asia/Ho_Chi_Minh';
const ROOT_FOLDER_ID = '1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q';
const CATALOG_SPREADSHEET_ID = '1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk';
const CATALOG_TAB = 'CAY_THU_MUC';
const ROSTER_SPREADSHEET_ID = '1k5__Km-LjS7pV3laItIe34IgAEFozP8A3u07zhb4RW4';
const ROSTER_TAB = 'Students';
const CATALOG_HEADER_ROW = 5;
const CATALOG_DATA_START_ROW = 6;
const CATALOG_CACHE_KEY = 'AP_V2_CATALOG_CACHE';
const CATALOG_CACHE_TTL_SEC = 60;

const MAX_LOGIN_ATTEMPTS = 5;
const LOCKOUT_MINUTES = 15;
const SESSION_TTL_HOURS_STUDENT = 24 * 30;
const SESSION_TTL_HOURS_TEACHER = 12;

const HIDDEN_FOLDER_EXACT = {
  '01_de_va_dap_an': true,
  '02_bai_lam_goc': true,
  '03_bai_da_cham': true,
  '03_bai_da_cham_topo': true,
  '03_bai_da_cham_ca_lop': true,
  '04_bang_diem_excel': true,
  '05_can_xem_lai': true,
};
const HIDDEN_KEYWORDS = [
  '01_de_va_dap_an', '02_bai_lam_goc', '03_bai_da_cham', '04_bang_diem_excel', '05_can_xem_lai',
  'dap an', 'huong dan cham', 'loi giai', 'noi bo', 'bang diem', 'can xem lai', 'bai lam goc', 'bai da cham', 'xu ly noi bo',
];
const OPERATIONAL_KEYWORDS = [
  'topo', 'cham', 'ai_', '_ai', 'gemini', 'dot_', 'ket_qua', 'ket qua', 'bai_lam', 'bai lam',
  'bang_diem', 'bang diem', 'excel', 'dap_an', 'dap an', 'xem_lai', 'xem lai', 'ocr', 'draft', 'nhap', 'temp', 'tam',
];
const TERM_LABELS = { GKI: 'Giữa kỳ I', CKI: 'Cuối kỳ I', GKII: 'Giữa kỳ II', CKII: 'Cuối kỳ II' };
const TERM_ORDER = { GKI: 1, CKI: 2, GKII: 3, CKII: 4, TX: 5, KHAC: 9 };

const SHEET_NAMES = {
  HOC_SINH: 'HOC_SINH',
  LOP_HOC: 'LOP_HOC',
  DOT_THI: 'DOT_THI',
  BAI_NOP: 'BAI_NOP',
  KQ_NGUON: 'KQ_NGUON',
  CONG_BO: 'CONG_BO',
  CHAM_LAI: 'CHAM_LAI',
  CAN_XU_LY: 'CAN_XU_LY',
  NHAT_KY: 'NHAT_KY',
  CAU_HINH: 'CAU_HINH',
  // Trang nội bộ ẩn
  _AUTH: '_AUTH',
  _SESSIONS: '_SESSIONS',
  _UPLOAD_TEMP: '_UPLOAD_TEMP',
  _SYNC_STATE: '_SYNC_STATE',
};

const SHEET_HEADERS = {
  HOC_SINH: ['owner_id', 'class_id', 'grade', 'display_name', 'normalized_name', 'profile_type', 'status', 'linked_to_owner_id', 'created_at'],
  LOP_HOC: ['class_id', 'grade', 'school_year', 'has_roster', 'allow_self_register', 'updated_at'],
  DOT_THI: [
    'batch_id', 'folder_id', 'wrapper_folder_id', 'parent_id', 'grade', 'class_id',
    'school_year', 'category', 'term', 'round_no', 'exam_code', 'raw_folder_name',
    'display_title', 'drive_url', 'path', 'exam_file_id', 'exam_file_name', 'exam_file_revision',
    'has_combined_answer', 'exam_release_confirmed', 'input_folder_id', 'state',
    'open_at', 'due_at', 'allow_resubmit', 'allow_download', 'require_teacher_publish',
    'max_score', 'is_ambiguous', 'moved_warning_pending', 'updated_at',
  ],
  BAI_NOP: [
    'submission_id', 'owner_id', 'batch_id', 'class_id', 'version_no', 'review_round',
    'input_file_id', 'file_name', 'page_count', 'file_size_bytes', 'receipt',
    'client_session_id', 'state', 'submitted_at',
  ],
  KQ_NGUON: [
    'submission_id', 'student_id', 'batch_id', 'version_no', 'review_round',
    'source', 'score', 'max_score', 'result_file_id', 'graded_at',
    'status', 'needs_review', 'raw_ref', 'imported_at',
  ],
  CONG_BO: [
    'publication_id', 'submission_id', 'owner_id', 'batch_id', 'version_no', 'review_round',
    'score', 'max_score', 'chosen_file_id', 'chosen_source', 'alt_file_id', 'alt_source',
    'teacher_comment', 'published_at', 'published_by', 'state', 'is_latest',
  ],
  CHAM_LAI: [
    'request_id', 'publication_id', 'submission_id', 'batch_id', 'owner_id', 'review_round',
    'question', 'page', 'content', 'reason', 'old_score', 'new_score',
    'status', 'teacher_reply', 'created_at', 'updated_at',
  ],
  CAN_XU_LY: [
    'alert_id', 'alert_type', 'target_id', 'batch_id', 'submission_id', 'version_no', 'review_round',
    'reason', 'source_refs', 'payload_json', 'status', 'resolution_note', 'updated_at',
  ],
  NHAT_KY: ['ts', 'actor_role', 'actor_id', 'action', 'target_id', 'detail'],
  CAU_HINH: ['key', 'value', 'updated_at'],
  _AUTH: ['owner_id', 'pin_hash', 'pin_salt', 'must_change_pin', 'failed_attempts', 'locked_until', 'recovery_code_hash', 'recovery_code_salt', 'trusted_devices_json', 'note_masked', 'updated_at'],
  _SESSIONS: ['token_hash', 'role', 'owner_id', 'class_id', 'grade', 'display_name', 'profile_type', 'device_id', 'created_at', 'expires_at', 'revoked'],
  _UPLOAD_TEMP: ['client_session_id', 'owner_id', 'batch_id', 'page_index', 'temp_file_id', 'mime_type', 'size_bytes', 'status', 'created_at'],
  _SYNC_STATE: ['key', 'value', 'updated_at'],
};

const BRIDGE_SHEET_HEADERS = {
  QUEUE: ['submission_id', 'student_id', 'batch_id', 'version_no', 'review_round', 'input_file_id', 'page_count', 'submitted_at', 'status'],
  OUTPUT: ['submission_id', 'student_id', 'batch_id', 'version_no', 'review_round', 'source', 'score', 'max_score', 'result_file_id', 'graded_at', 'status', 'needs_review'],
};

// ============================================================================
// 0. HÀM CÀI ĐẶT 1 CLICK (ĐẶT ĐẦU TIÊN ĐỂ ĐƯỢC CHỌN SẴN KHI BẤM RUN)
// ============================================================================

function setupAnPhucSystem(optionalRootFolderId, optionalTeacherPassword) {
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty('SERVER_PEPPER')) {
    props.setProperty('SERVER_PEPPER', Utilities.getUuid() + Utilities.getUuid());
  }
  props.setProperty('CATALOG_SPREADSHEET_ID', CATALOG_SPREADSHEET_ID);
  props.setProperty('CATALOG_TAB', CATALOG_TAB);

  let ssId = props.getProperty('SPREADSHEET_ID');
  let ss = ssId ? SpreadsheetApp.openById(ssId) : SpreadsheetApp.create('AN_PHUC_QUAN_TRI_RIENG_TU_V2');
  ssId = ss.getId();
  props.setProperty('SPREADSHEET_ID', ssId);

  Object.keys(SHEET_HEADERS).forEach((name) => {
    let sh = ss.getSheetByName(name);
    if (!sh) sh = ss.insertSheet(name);
    const headers = SHEET_HEADERS[name];
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold').setBackground('#e8eef7');
      sh.setFrozenRows(1);
    }
    sh.getRange(1, 1, Math.max(sh.getMaxRows(), 2), headers.length).setNumberFormat('@');
    if (name.startsWith('_')) sh.hideSheet();
  });

  const def = ss.getSheetByName('Sheet1') || ss.getSheetByName('Trang tính1');
  if (def && ss.getSheets().length > 1 && def.getLastRow() === 0) ss.deleteSheet(def);

  const rootFolderId = optionalRootFolderId || props.getProperty('ROOT_FOLDER_ID') || ROOT_FOLDER_ID;
  props.setProperty('ROOT_FOLDER_ID', rootFolderId);
  const rootFolder = DriveApp.getFolderById(rootFolderId);

  const subs = {
    TEMP_UPLOAD_FOLDER_ID: '_V2_Tam_Upload_Ngoai_AI',
    AI_INPUT_FOLDER_ID: '_V2_Dau_Vao_AI_Hoan_Chinh',
    GEMINI_OUT_FOLDER_ID: '_V2_Dau_Ra_Gemini',
    DOT_OUT_FOLDER_ID: '_V2_Dau_Ra_Dot',
  };
  Object.keys(subs).forEach((k) => {
    let f = null;
    const oldId = props.getProperty(k);
    if (oldId) { try { f = DriveApp.getFolderById(oldId); } catch (_) { f = null; } }
    if (!f) {
      f = getOrCreateChildFolder_(rootFolder, subs[k]);
      props.setProperty(k, f.getId());
    }
  });

  ensureBridgeSheet_(props, 'GEMINI_SHEET_ID', 'AN_PHUC_V2_TRUNG_GIAN_GEMINI');
  ensureBridgeSheet_(props, 'DOT_SHEET_ID', 'AN_PHUC_V2_TRUNG_GIAN_DOT');

  // Đặt mật khẩu giáo viên (mặc định Anhphuc01@)
  const salt = Utilities.getUuid();
  props.setProperty('TEACHER_PASS_SALT', salt);
  props.setProperty('TEACHER_PASS_HASH', hashSecret_(optionalTeacherPassword || 'Anhphuc01@', salt));
  if (!props.getProperty('PREFERRED_RESULT_SOURCE')) props.setProperty('PREFERRED_RESULT_SOURCE', 'GEMINI');

  // Đồng bộ lần đầu cả CAY_THU_MUC (122 thư mục) & AnPhuc_CenterDB_V5!Students (368 học sinh)
  let catalogSync = null;
  try { catalogSync = syncCatalogFromSourceSheetInternal_(true); } catch (err) { catalogSync = { ok: false, error: String(err) }; }
  let rosterSync = null;
  try { rosterSync = syncRosterFromCenterDbInternal_(); } catch (err) { rosterSync = { ok: false, error: String(err) }; }
  let triggerRes = null;
  try { triggerRes = setupSyncTrigger5Min(); } catch (err) { triggerRes = { ok: false, error: String(err) }; }

  const out = {
    ok: true,
    version: APP_VERSION,
    spreadsheet_id: ssId,
    spreadsheet_url: ss.getUrl(),
    root_folder_id: rootFolderId,
    catalog_spreadsheet_id: CATALOG_SPREADSHEET_ID,
    roster_spreadsheet_id: ROSTER_SPREADSHEET_ID,
    gemini_sheet_id: props.getProperty('GEMINI_SHEET_ID'),
    dot_sheet_id: props.getProperty('DOT_SHEET_ID'),
    catalog_sync: catalogSync,
    roster_sync: rosterSync,
    trigger: triggerRes,
  };
  Logger.log(JSON.stringify(out, null, 2));
  return out;
}

// ============================================================================
// 1. WEB APP ENTRY POINT & JSON API BRIDGE (0-VND BACKEND CHO VERCEL)
// ============================================================================

const GAS_API_WHITELIST = {
  apiGetPublicStatus: apiGetPublicStatus,
  apiGetCatalogRowsPublic: apiGetCatalogRowsPublic,
  apiVerifyToken: apiVerifyToken,
  apiLogout: apiLogout,
  apiStudentSuggestNames: apiStudentSuggestNames,
  apiStudentLogin: apiStudentLogin,
  apiCreateTempProfile: apiCreateTempProfile,
  apiRecoverTempProfile: apiRecoverTempProfile,
  apiStudentHome: apiStudentHome,
  apiStudentFinalizeSubmission: apiStudentFinalizeSubmission,
  apiStudentViewResult: apiStudentViewResult,
  apiStudentRequestReview: apiStudentRequestReview,
  apiTeacherLogin: apiTeacherLogin,
  apiTeacherGetDashboard: apiTeacherGetDashboard,
  apiTeacherSyncCatalog: apiTeacherSyncCatalog,
  apiTeacherCheckExamFiles: apiTeacherCheckExamFiles,
  apiTeacherUpdateBatch: apiTeacherUpdateBatch,
  apiTeacherPreviewStudent: apiTeacherPreviewStudent,
  apiTeacherManualGrade: apiTeacherManualGrade,
  apiTeacherPublishDecision: apiTeacherPublishDecision,
  apiTeacherAddStudent: apiTeacherAddStudent,
  apiTeacherImportRosterRows: apiTeacherImportRosterRows,
};

function jsonOut_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

/**
 * Chỉ trả về siêu dữ liệu thư mục KHÔNG ẨN từ CAY_THU_MUC (không bao giờ trả tên/SĐT học sinh).
 */
function apiGetCatalogRowsPublic() {
  try {
    const records = readSourceCatalogRecords_(false);
    const filtered = records
      .filter((r) => !isHiddenFolder_(r.folder_name, r.phan_loai, r.path))
      .map((r) => ({
        grade: r.grade || '',
        class_id: r.class_id || '',
        folder_name: r.folder_name || '',
        drive_url: r.drive_url || '',
        school_year: r.school_year || '',
        level: r.level || '',
        phan_loai: r.phan_loai || '',
        path: r.path || '',
        folder_id: r.folder_id || '',
        parent_id: r.parent_id || '',
        status: r.status || 'ACTIVE',
      }));
    return {
      ok: true,
      catalog_spreadsheet_id: CATALOG_SPREADSHEET_ID,
      catalog_tab: CATALOG_TAB,
      count: filtered.length,
      records: filtered,
    };
  } catch (err) {
    return { ok: false, error: String(err && err.message ? err.message : err), records: [] };
  }
}

function doGet(e) {
  const params = (e && e.parameter) || {};
  if (params.api === '1') {
    const action = String(params.action || 'status').trim();
    if (action === 'catalog_rows') {
      return jsonOut_(apiGetCatalogRowsPublic());
    }
    return jsonOut_(apiGetPublicStatus());
  }
  const tpl = HtmlService.createTemplateFromFile('Index');
  tpl.INITIAL_BATCH = String(params.dot || '').replace(/[^A-Za-z0-9_\-]/g, '');
  tpl.INITIAL_AREA = params.khu === 'giao-vien' ? 'teacher' : 'student';
  tpl.APP_VERSION = APP_VERSION;
  return tpl
    .evaluate()
    .setTitle('An Phúc Education · Cổng Nộp Bài Kiểm Tra V2.0')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.DEFAULT)
    .addMetaTag('viewport', 'width=device-width, initial-scale=1, maximum-scale=5');
}

function doPost(e) {
  try {
    const bodyText = (e && e.postData && e.postData.contents) || '{}';
    const payload = JSON.parse(bodyText);
    const action = String(payload.action || '').trim();
    const args = Array.isArray(payload.args) ? payload.args : [];
    const fn = GAS_API_WHITELIST[action];
    if (typeof fn !== 'function') {
      return jsonOut_({ ok: false, error: 'ACTION_NOT_ALLOWED: ' + action });
    }
    const result = fn.apply(null, args);
    return jsonOut_(result === undefined ? { ok: true } : result);
  } catch (err) {
    return jsonOut_({ ok: false, error: String(err && err.message ? err.message : err) });
  }
}

// (Hàm setupAnPhucSystem đã được đưa lên đầu tệp để chọn sẵn khi bấm Run)

function ensureBridgeSheet_(props, propKey, title) {
  let id = props.getProperty(propKey);
  let ss = null;
  if (id) { try { ss = SpreadsheetApp.openById(id); } catch (_) { ss = null; } }
  if (!ss) {
    ss = SpreadsheetApp.create(title);
    id = ss.getId();
    props.setProperty(propKey, id);
  }
  ['QUEUE', 'OUTPUT'].forEach((tab) => {
    let sh = ss.getSheetByName(tab);
    if (!sh) sh = ss.insertSheet(tab);
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, BRIDGE_SHEET_HEADERS[tab].length).setValues([BRIDGE_SHEET_HEADERS[tab]]).setFontWeight('bold').setBackground('#f0f4f8');
      sh.setFrozenRows(1);
    }
    sh.getRange(1, 1, Math.max(sh.getMaxRows(), 2), BRIDGE_SHEET_HEADERS[tab].length).setNumberFormat('@');
  });
  return id;
}

function setupSyncTrigger5Min() {
  ScriptApp.getProjectTriggers().forEach((t) => {
    if (t.getHandlerFunction() === 'scheduledSyncAndReconcile') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('scheduledSyncAndReconcile').timeBased().everyMinutes(5).create();
  return { ok: true, message: 'Đã cài lịch đồng bộ V2.0 (5 phút/lần).' };
}

function scheduledSyncAndReconcile() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return { ok: false, skipped: true };
  try {
    const start = Date.now();
    const cat = syncCatalogFromSourceSheetInternal_(false);
    const ai = ingestAiResultsInternal_();
    const rec = reconcileAllInternal_();
    setSyncState_('last_trigger_run', JSON.stringify({ at: nowIso_(), duration_ms: Date.now() - start, catalog: cat.exams_count || 0, ai_imported: ai.imported || 0, published: rec.published || 0, alerts: rec.alerts || 0 }));
    return { ok: true, cat, ai, rec };
  } finally {
    lock.releaseLock();
  }
}

// ============================================================================
// 3. TIỆN ÍCH CƠ BẢN & BẢO MẬT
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

function safeText_(val) {
  if (val === null || val === undefined) return '';
  const s = String(val);
  if (!s) return '';
  const c = s.charAt(0);
  return (c === '=' || c === '+' || c === '-' || c === '@' || c === '\t' || c === '\r') ? "'" + s : s;
}

function readTable_(sheetName) {
  const sh = getSheet_(sheetName);
  const lastRow = sh.getLastRow();
  const lastCol = sh.getLastColumn();
  if (lastRow < 2 || lastCol < 1) return [];
  const values = sh.getRange(1, 1, lastRow, lastCol).getDisplayValues();
  const headers = values[0];
  const out = [];
  for (let r = 1; r < values.length; r++) {
    const obj = { _row: r + 1 };
    let empty = true;
    for (let c = 0; c < headers.length; c++) {
      if (values[r][c] !== '') empty = false;
      obj[headers[c]] = values[r][c];
    }
    if (!empty) out.push(obj);
  }
  return out;
}

function appendRowObj_(sheetName, obj) {
  const sh = getSheet_(sheetName);
  const headers = SHEET_HEADERS[sheetName];
  const row = headers.map((h) => safeText_(obj[h] !== undefined ? obj[h] : ''));
  const nextRow = sh.getLastRow() + 1;
  sh.getRange(nextRow, 1, 1, headers.length).setNumberFormat('@').setValues([row]);
  return nextRow;
}

function updateRowObj_(sheetName, rowIndex, patch) {
  const sh = getSheet_(sheetName);
  const headers = SHEET_HEADERS[sheetName];
  const cur = sh.getRange(rowIndex, 1, 1, headers.length).getDisplayValues()[0];
  const upd = headers.map((h, i) => (patch[h] !== undefined ? safeText_(patch[h]) : cur[i]));
  sh.getRange(rowIndex, 1, 1, headers.length).setNumberFormat('@').setValues([upd]);
}

function nowIso_() {
  return Utilities.formatDate(new Date(), TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00");
}

function stripAccents_(s) {
  return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D');
}

function normKey_(s) {
  return stripAccents_(s).toLowerCase().replace(/\s+/g, ' ').trim();
}

function normSlug_(s) {
  return normKey_(s).replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
}

function hashSecret_(secret, salt) {
  const pepper = PropertiesService.getScriptProperties().getProperty('SERVER_PEPPER') || 'ap-v2-pepper';
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, salt + '|' + pepper + '|' + String(secret), Utilities.Charset.UTF_8);
  return digest.map((b) => ('0' + ((b + 256) % 256).toString(16)).slice(-2)).join('');
}

function randomCode_(prefix, len) {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const hex = Utilities.getUuid().replace(/-/g, '');
  let out = '';
  for (let i = 0; i < len; i++) {
    out += chars.charAt(parseInt(hex.substr((i * 2) % (hex.length - 2), 2), 16) % chars.length);
  }
  return (prefix || '') + out;
}

function getOrCreateChildFolder_(parent, name) {
  const it = parent.getFoldersByName(name);
  return it.hasNext() ? it.next() : parent.createFolder(name);
}

function logAudit_(role, actorId, action, targetId, detail) {
  try {
    appendRowObj_(SHEET_NAMES.NHAT_KY, {
      ts: nowIso_(), actor_role: role, actor_id: actorId, action: action,
      target_id: targetId || '', detail: String(detail || '').slice(0, 500),
    });
  } catch (_) {}
}

function setConfig_(key, value) {
  const rows = readTable_(SHEET_NAMES.CAU_HINH);
  const f = rows.find((r) => r.key === key);
  if (f) updateRowObj_(SHEET_NAMES.CAU_HINH, f._row, { value: value, updated_at: nowIso_() });
  else appendRowObj_(SHEET_NAMES.CAU_HINH, { key: key, value: value, updated_at: nowIso_() });
}

function getConfig_(key, fallback) {
  const f = readTable_(SHEET_NAMES.CAU_HINH).find((r) => r.key === key);
  return f ? f.value : (fallback || '');
}

function setSyncState_(key, value) {
  const f = readTable_(SHEET_NAMES._SYNC_STATE).find((r) => r.key === key);
  if (f) updateRowObj_(SHEET_NAMES._SYNC_STATE, f._row, { value: value, updated_at: nowIso_() });
  else appendRowObj_(SHEET_NAMES._SYNC_STATE, { key: key, value: value, updated_at: nowIso_() });
}

function getSyncState_(key) {
  const f = readTable_(SHEET_NAMES._SYNC_STATE).find((r) => r.key === key);
  return f ? f.value : '';
}

function parseScore_(raw) {
  if (raw === null || raw === undefined) return null;
  const s = String(raw).trim();
  if (!s) return null;
  const nStr = s.replace(/\s+/g, '').replace(',', '.');
  if (!/^-?\d+(\.\d+)?$/.test(nStr)) return null;
  const n = Number(nStr);
  return Number.isFinite(n) ? n : null;
}

function scoresEqual_(a, b) {
  return a !== null && b !== null && Math.abs(a - b) < 1e-6;
}

function extractDriveId_(input) {
  const s = String(input || '').trim();
  if (!s) return '';
  if (/^[A-Za-z0-9_-]{12,}$/.test(s) && s.indexOf('/') === -1) return s;
  const m1 = s.match(/\/folders\/([A-Za-z0-9_-]{12,})/);
  if (m1) return m1[1];
  const m2 = s.match(/\/d\/([A-Za-z0-9_-]{12,})/);
  if (m2) return m2[1];
  const m3 = s.match(/[?&]id=([A-Za-z0-9_-]{12,})/);
  if (m3) return m3[1];
  return '';
}

// ============================================================================
// 4. ĐỘNG CƠ CÂY THƯ MỤC TỰ ĐỘNG TỪ CAY_THU_MUC (B..L TỪ DÒNG 6)
// ============================================================================

function extractGrade_(gradeCol, classCol, folderName) {
  const g = String(gradeCol || '').match(/(6|7|8|9|10|11|12)/);
  if (g) return g[1];
  const c = normKey_(classCol).match(/^(?:lop\s*)?(10|11|12|[6-9])/);
  if (c) return c[1];
  const f = normKey_(folderName).match(/(?:lop|toan|khoi)\s*(10|11|12|[6-9])/);
  return f ? f[1] : '';
}

function normalizeClassName_(classCol, gradeCol) {
  const cleaned = String(classCol || '').trim().replace(/^(?:lớp|lop)\s+/i, '').replace(/\s+/g, '').toUpperCase();
  return cleaned || extractGrade_(gradeCol, classCol, '');
}

function displaySchoolYear_(raw) {
  const s = String(raw || '').trim();
  const m = s.match(/(\d{2,4})\s*[_/\-–]\s*(\d{2,4})/);
  if (m) {
    const y1 = m[1].length === 2 ? '20' + m[1] : m[1];
    const y2 = m[2].length === 2 ? '20' + m[2] : m[2];
    return 'Năm học ' + y1 + '–' + y2;
  }
  return s || 'Năm học 2026–2027';
}

function detectCategory_(name, path, phanLoai) {
  const nk = normKey_(String(phanLoai || '') + ' ' + String(name || '') + ' ' + String(path || ''));
  if (nk.indexOf('thuong xuyen') !== -1 || nk.indexOf('ktx') !== -1 || nk.indexOf('btvn') !== -1) return 'TX';
  if (/dinh ky|gki|gkii|cki|ckii|hki|hkii|giua k[yi]|cuoi k[yi]/.test(nk)) return 'DK';
  return '';
}

function detectTerm_(name, path) {
  const list = [name, path];
  for (let i = 0; i < list.length; i++) {
    const nk = normKey_(list[i]);
    if (/\b(?:1\.\s*)?gk\s*1\b|\bgki\b|giua\s*k[yi]\s*(?:i|1)\b/.test(nk)) return 'GKI';
    if (/\b(?:3\.\s*)?gk\s*2\b|\bgkii\b|giua\s*k[yi]\s*(?:ii|2)\b/.test(nk)) return 'GKII';
    if (/\b(?:4\.\s*)?ck\s*2\b|\bckii\b|\bhkii\b|cuoi\s*k[yi]\s*(?:ii|2)\b/.test(nk)) return 'CKII';
    if (/\b(?:2\.\s*)?hk\s*1\b|\bhki\b|\bcki\b|\bck\s*1\b|cuoi\s*k[yi]\s*(?:i|1)\b/.test(nk)) return 'CKI';
  }
  return '';
}

function detectRoundNo_(name) {
  const nk = normKey_(name).replace(/(?:ma\s*)?\bde\s*[_\-]?\s*0*\d+[a-z]?\b/g, ' ');
  const m = nk.match(/(?:^|[\s_\-\.])(?:lan|l)\s*[_\-]?\s*0*(\d+)(?:$|[\s_\-\._])/);
  return m ? parseInt(m[1], 10) : null;
}

function detectExamCode_(name) {
  const m = normKey_(name).match(/(?:^|[\s_\-\.])de\s*[_\-]?\s*0*(\d+[a-z]?)(?:$|[\s_\-\.])/);
  if (!m) return '';
  return /^\d+$/.test(m[1]) ? 'D' + String(parseInt(m[1], 10)).padStart(2, '0') : 'D' + m[1].toUpperCase();
}

function isHiddenFolder_(name, phanLoai, path) {
  const ns = normSlug_(name);
  const nk = normKey_(name);
  const pk = normKey_(phanLoai);
  if (HIDDEN_FOLDER_EXACT[ns]) return true;
  for (let i = 0; i < HIDDEN_KEYWORDS.length; i++) {
    const kw = HIDDEN_KEYWORDS[i];
    if (nk.indexOf(kw) !== -1 || pk.indexOf(kw) !== -1) return true;
  }
  if (path) {
    const segs = String(path).split(/[/\\>]+/);
    for (let s = 0; s < segs.length; s++) {
      if (HIDDEN_FOLDER_EXACT[normSlug_(segs[s])]) return true;
      const sk = normKey_(segs[s]);
      for (let i = 0; i < HIDDEN_KEYWORDS.length; i++) {
        if (sk.indexOf(HIDDEN_KEYWORDS[i]) !== -1) return true;
      }
    }
  }
  return false;
}

function isOperationalFolder_(name, phanLoai) {
  if (isHiddenFolder_(name, phanLoai, '')) return true;
  const nk = normKey_(name);
  const pk = normKey_(phanLoai);
  if (/noi bo|xu ly|ket qua|bai lam|he thong|\bai\b/.test(pk)) return true;
  if (/\b(?:cki|ckii|gki|gkii|hki|hkii)\b/.test(nk) && !/topo|cham|bai_lam|bai lam|bang_diem|bang diem|dap_an|dap an|xem_lai|xem lai/.test(nk)) return false;
  return OPERATIONAL_KEYWORDS.some((kw) => nk.indexOf(kw) !== -1);
}

function buildCatalogAnalysis_(records, confirmedMap) {
  const byId = {};
  const childrenMap = {};
  records.forEach((rec) => {
    const node = Object.assign({}, rec, {
      category: detectCategory_(rec.folder_name, rec.path, rec.phan_loai),
      term: detectTerm_(rec.folder_name, rec.path),
      round_no: detectRoundNo_(rec.folder_name),
      exam_code: detectExamCode_(rec.folder_name),
      is_hidden: isHiddenFolder_(rec.folder_name, rec.phan_loai, rec.path),
      is_operational: isOperationalFolder_(rec.folder_name, rec.phan_loai),
    });
    byId[node.folder_id] = node;
    const pid = node.parent_id || '__ROOT__';
    if (!childrenMap[pid]) childrenMap[pid] = [];
    childrenMap[pid].push(node.folder_id);
  });

  const visited = {};
  function propagate(fid, pHidden, pGrade, pClass, pYear, pCat, pTerm) {
    if (visited[fid]) return;
    visited[fid] = true;
    const n = byId[fid];
    n.is_hidden = pHidden || n.is_hidden;
    if (!n.grade) n.grade = pGrade;
    if (!n.class_id) n.class_id = pClass;
    if (!n.school_year) n.school_year = pYear;
    if (!n.category) n.category = pCat || detectCategory_(n.folder_name, n.path, n.phan_loai);
    n.term = detectTerm_(n.folder_name, '') || pTerm || n.term;
    (childrenMap[fid] || []).forEach((cid) => propagate(cid, n.is_hidden, n.grade, n.class_id, n.school_year, n.category, n.term));
  }

  Object.keys(byId).forEach((fid) => {
    if (!byId[fid].parent_id || !byId[byId[fid].parent_id]) propagate(fid, false, '', '', '', '', '');
  });
  Object.keys(byId).forEach((fid) => { if (!visited[fid]) propagate(fid, false, '', '', '', '', ''); });

  const gradesMap = {};
  Object.keys(byId).forEach((fid) => {
    const n = byId[fid];
    if (n.is_hidden || !n.class_id) return;
    const g = n.grade || extractGrade_('', n.class_id, '');
    if (!g) return;
    if (!gradesMap[g]) gradesMap[g] = {};
    gradesMap[g][n.class_id] = true;
  });

  const grades = Object.keys(gradesMap).sort((a, b) => (parseInt(a, 10) || 99) - (parseInt(b, 10) || 99)).map((g) => ({
    grade: g,
    label: 'Khối ' + g,
    classes: Object.keys(gradesMap[g]).sort((a, b) => a.length - b.length || a.localeCompare(b)),
  }));

  const candIds = {};
  const candidates = [];
  Object.keys(byId).forEach((fid) => {
    const n = byId[fid];
    if (n.is_hidden || n.is_operational || !n.class_id) return;
    const isCand = n.round_no !== null || (n.term && n.exam_code);
    if (!isCand) return;
    candIds[fid] = true;
    candidates.push(n);
  });

  // Gộp thư mục lồng nhau kiểu lớp 9A: Lan 1 > CKI_Toan 9_Lan 1
  const wrapperOfChild = {};
  const wrapperWithChild = {};
  candidates.forEach((n) => {
    if (n.parent_id && candIds[n.parent_id]) {
      const p = byId[n.parent_id];
      if (p.class_id === n.class_id && p.round_no !== null && p.round_no === n.round_no && (!p.term || !n.term || p.term === n.term)) {
        wrapperOfChild[n.folder_id] = p.folder_id;
        wrapperWithChild[p.folder_id] = n.folder_id;
      }
    }
  });

  const bySlot = {};
  candidates.forEach((n) => {
    if (wrapperWithChild[n.folder_id]) return;
    const wrapperId = wrapperOfChild[n.folder_id] || '';
    const term = n.term || (wrapperId ? byId[wrapperId].term : '') || (n.category === 'TX' ? 'TX' : 'KHAC');
    const cat = n.category || (term === 'TX' ? 'TX' : 'DK');
    const rno = n.round_no !== null ? n.round_no : 1;
    const termVn = TERM_LABELS[term] || (cat === 'TX' ? 'Kiểm tra thường xuyên' : 'Kiểm tra');
    let title = termVn + ' – Lần ' + rno;
    if (n.exam_code && !/lan\s*\d+/.test(normKey_(n.folder_name))) {
      title += ' (' + n.exam_code.replace('D', 'Đề ') + ')';
    }
    const item = {
      folder_id: n.folder_id,
      wrapper_folder_id: wrapperId,
      parent_id: n.parent_id,
      grade: n.grade,
      class_id: n.class_id,
      school_year: n.school_year || 'Năm học 2026–2027',
      category: cat,
      term: term,
      round_no: rno,
      exam_code: n.exam_code || '',
      raw_folder_name: n.folder_name,
      display_title: title,
      drive_url: n.drive_url,
      path: n.path,
      is_ambiguous: false,
    };
    const slotKey = [item.class_id, item.category, item.term, item.round_no].join('|');
    if (!bySlot[slotKey]) bySlot[slotKey] = [];
    bySlot[slotKey].push(item);
  });

  const exams = [];
  const ambiguous = [];
  Object.keys(bySlot).forEach((slotKey) => {
    const grp = bySlot[slotKey];
    if (grp.length === 1) { exams.push(grp[0]); return; }
    const chosenId = (confirmedMap && confirmedMap[slotKey]) || '';
    const picked = chosenId && grp.find((x) => x.folder_id === chosenId);
    if (picked) { exams.push(picked); return; }
    const distinctCodes = {};
    grp.forEach((x) => { if (x.exam_code) distinctCodes[x.exam_code] = true; });
    if (Object.keys(distinctCodes).length === grp.length) { grp.forEach((x) => exams.push(x)); return; }
    grp[0].is_ambiguous = true;
    ambiguous.push({ slot_key: slotKey, class_id: grp[0].class_id, candidates: grp });
    exams.push(grp[0]);
  });

  exams.sort((a, b) =>
    (parseInt(a.grade, 10) || 99) - (parseInt(b.grade, 10) || 99) ||
    a.class_id.localeCompare(b.class_id) ||
    (a.category === 'TX' ? 0 : 1) - (b.category === 'TX' ? 0 : 1) ||
    (TERM_ORDER[a.term] || 9) - (TERM_ORDER[b.term] || 9) ||
    a.round_no - b.round_no
  );

  return {
    total_rows: Object.keys(byId).length,
    grades: grades,
    exams: exams,
    ambiguous_alerts: ambiguous,
  };
}

function readSourceCatalogRecords_(forceRefresh) {
  const cache = CacheService.getScriptCache();
  if (!forceRefresh) {
    const cached = cache.get(CATALOG_CACHE_KEY);
    if (cached) {
      try { return JSON.parse(cached); } catch (_) {}
    }
  }
  const ssId = PropertiesService.getScriptProperties().getProperty('CATALOG_SPREADSHEET_ID') || CATALOG_SPREADSHEET_ID;
  const tabName = PropertiesService.getScriptProperties().getProperty('CATALOG_TAB') || CATALOG_TAB;
  const ss = SpreadsheetApp.openById(ssId);
  const sh = ss.getSheetByName(tabName);
  if (!sh) throw new Error('Không tìm thấy trang "' + tabName + '" trong bảng danh mục ' + ssId);
  const lastRow = sh.getLastRow();
  if (lastRow < CATALOG_DATA_START_ROW) return [];
  const vals = sh.getRange(CATALOG_DATA_START_ROW, 2, lastRow - CATALOG_DATA_START_ROW + 1, 11).getDisplayValues();
  const records = [];
  vals.forEach((r) => {
    const fid = String(r[8] || '').trim() || extractDriveId_(r[3]);
    if (!fid) return;
    const cls = normalizeClassName_(r[1], r[0]);
    records.push({
      grade: extractGrade_(r[0], cls, r[2]),
      class_id: cls,
      folder_name: String(r[2] || '').trim(),
      drive_url: String(r[3] || '').trim() || ('https://drive.google.com/drive/folders/' + fid),
      school_year: displaySchoolYear_(r[4]),
      level: String(r[5] || '').trim(),
      phan_loai: String(r[6] || '').trim(),
      path: String(r[7] || '').trim(),
      folder_id: fid,
      parent_id: String(r[9] || '').trim(),
      status: String(r[10] || 'ACTIVE').trim(),
    });
  });
  try {
    const json = JSON.stringify(records);
    if (json.length < 95000) cache.put(CATALOG_CACHE_KEY, json, CATALOG_CACHE_TTL_SEC);
  } catch (_) {}
  return records;
}

function syncCatalogFromSourceSheetInternal_(forceRefresh) {
  const records = readSourceCatalogRecords_(forceRefresh);
  let confirmedMap = {};
  try { confirmedMap = JSON.parse(getConfig_('confirmed_folder_slots_json', '{}')); } catch (_) {}
  const analysis = buildCatalogAnalysis_(records, confirmedMap);

  const classes = readTable_(SHEET_NAMES.LOP_HOC);
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  analysis.grades.forEach((g) => {
    g.classes.forEach((cid) => {
      const hasOff = students.some((s) => s.class_id.toUpperCase() === cid.toUpperCase() && s.profile_type === 'OFFICIAL');
      const existing = classes.find((c) => c.class_id.toUpperCase() === cid.toUpperCase());
      if (existing) {
        if (hasOff && existing.has_roster !== 'true') {
          updateRowObj_(SHEET_NAMES.LOP_HOC, existing._row, { grade: g.grade, has_roster: 'true', updated_at: nowIso_() });
        }
      } else {
        appendRowObj_(SHEET_NAMES.LOP_HOC, {
          class_id: cid, grade: g.grade, school_year: 'Năm học 2026–2027',
          has_roster: hasOff ? 'true' : 'false', allow_self_register: hasOff ? 'false' : 'true', updated_at: nowIso_(),
        });
      }
    });
  });

  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const alerts = readTable_(SHEET_NAMES.CAN_XU_LY);
  let newCount = 0;
  analysis.exams.forEach((ex) => {
    const found = batches.find((b) => b.folder_id === ex.folder_id);
    if (found) {
      if (found.class_id.toUpperCase() !== ex.class_id.toUpperCase()) {
        updateRowObj_(SHEET_NAMES.DOT_THI, found._row, { moved_warning_pending: 'true', raw_folder_name: ex.raw_folder_name, path: ex.path, updated_at: nowIso_() });
        ensureAlert_(alerts, 'FOLDER_MOVED_CLASS', ex.folder_id, 'THU_MUC_DI_CHUYEN_LOP', found.class_id + ' -> ' + ex.class_id, found.batch_id, '', '1', '0', { old_class: found.class_id, new_class: ex.class_id, new_grade: ex.grade });
      } else {
        updateRowObj_(SHEET_NAMES.DOT_THI, found._row, {
          wrapper_folder_id: ex.wrapper_folder_id, parent_id: ex.parent_id, grade: ex.grade,
          school_year: ex.school_year, category: ex.category, term: ex.term, round_no: String(ex.round_no),
          exam_code: ex.exam_code, raw_folder_name: ex.raw_folder_name, display_title: ex.display_title,
          drive_url: ex.drive_url, path: ex.path, is_ambiguous: ex.is_ambiguous ? 'true' : 'false', updated_at: nowIso_(),
        });
      }
    } else {
      const codeSuf = ex.exam_code ? '_' + ex.exam_code : '';
      let bid = ('BT_' + ex.class_id + '_' + ex.term + '_L' + ex.round_no + codeSuf).toUpperCase();
      if (batches.some((b) => b.batch_id === bid)) bid += '_' + ex.folder_id.slice(-4).toUpperCase();
      appendRowObj_(SHEET_NAMES.DOT_THI, {
        batch_id: bid, folder_id: ex.folder_id, wrapper_folder_id: ex.wrapper_folder_id, parent_id: ex.parent_id,
        grade: ex.grade, class_id: ex.class_id, school_year: ex.school_year, category: ex.category, term: ex.term,
        round_no: String(ex.round_no), exam_code: ex.exam_code, raw_folder_name: ex.raw_folder_name,
        display_title: ex.display_title, drive_url: ex.drive_url, path: ex.path,
        exam_file_id: '', exam_file_name: '', exam_file_revision: '', has_combined_answer: 'false',
        exam_release_confirmed: 'true', input_folder_id: ex.folder_id, state: 'DRAFT',
        open_at: '', due_at: '', allow_resubmit: 'true', allow_download: 'true',
        require_teacher_publish: 'false', max_score: '10', is_ambiguous: ex.is_ambiguous ? 'true' : 'false',
        moved_warning_pending: 'false', updated_at: nowIso_(),
      });
      newCount++;
    }
  });

  analysis.ambiguous_alerts.forEach((amb) => {
    ensureAlert_(alerts, 'AMBIGUOUS_FOLDER', amb.slot_key, 'THU_MUC_TRUNG_DOT_CAN_XAC_NHAN', amb.candidates.map((c) => c.raw_folder_name).join(', '), '', '', '1', '0', amb);
  });

  setConfig_('last_catalog_sync_at', nowIso_());
  return { ok: true, total_rows: analysis.total_rows, grades_count: analysis.grades.length, exams_count: analysis.exams.length, new_batches: newCount };
}

// ============================================================================
// 5. PHIÊN & XÁC THỰC V2.0 (CHỌN KHỐI -> CHỌN LỚP -> ĐĂNG NHẬP)
// ============================================================================

function apiGetPublicStatus() {
  const props = PropertiesService.getScriptProperties();
  const configured = Boolean(props.getProperty('SPREADSHEET_ID'));
  if (!configured) {
    return { ok: true, version: APP_VERSION, mode: 'google_apps_script_v2', configured: false, grades: [], school_year: 'Năm học 2026–2027' };
  }
  const classes = readTable_(SHEET_NAMES.LOP_HOC);
  const gMap = {};
  classes.forEach((c) => {
    const g = c.grade || extractGrade_('', c.class_id, '');
    if (!g) return;
    if (!gMap[g]) gMap[g] = [];
    gMap[g].push({ class_id: c.class_id, has_roster: c.has_roster === 'true', allow_self_register: c.allow_self_register !== 'false' });
  });
  const grades = Object.keys(gMap).sort((a, b) => (parseInt(a, 10) || 99) - (parseInt(b, 10) || 99)).map((g) => ({
    grade: g,
    label: 'Khối ' + g,
    classes: gMap[g].map((x) => x.class_id).sort(),
    class_details: gMap[g].sort((a, b) => a.class_id.localeCompare(b.class_id)),
  }));
  return {
    ok: true, version: APP_VERSION, mode: 'google_apps_script_v2', configured: true,
    school_year: 'Năm học 2026–2027', grades: grades,
    catalog_spreadsheet_id: CATALOG_SPREADSHEET_ID, root_folder_id: ROOT_FOLDER_ID,
  };
}

function createSession_(role, ownerId, classId, grade, displayName, profileType, deviceId, ttlHours) {
  const token = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  const now = new Date();
  const exp = new Date(now.getTime() + ttlHours * 3600 * 1000);
  appendRowObj_(SHEET_NAMES._SESSIONS, {
    token_hash: hashSecret_(token, 'SESSION_SALT'),
    role: role, owner_id: ownerId, class_id: classId || '', grade: grade || '',
    display_name: displayName || '', profile_type: profileType || '', device_id: deviceId || '',
    created_at: Utilities.formatDate(now, TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00"),
    expires_at: Utilities.formatDate(exp, TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00"),
    revoked: 'false',
  });
  return token;
}

function verifySession_(token, requiredRole) {
  if (!token) throw new Error('AUTH_REQUIRED: Vui lòng đăng nhập lại.');
  const found = readTable_(SHEET_NAMES._SESSIONS).find((r) => r.token_hash === hashSecret_(token, 'SESSION_SALT'));
  if (!found || found.revoked === 'true') throw new Error('AUTH_REVOKED: Phiên đăng nhập đã hết hiệu lực.');
  if (new Date(found.expires_at).getTime() < Date.now()) throw new Error('AUTH_EXPIRED: Phiên đăng nhập đã hết hạn.');
  if (requiredRole && found.role !== requiredRole) throw new Error('FORBIDDEN: Không có quyền truy cập.');
  return found;
}

function apiVerifyToken(token) {
  try {
    const s = verifySession_(token);
    return { ok: true, session: { role: s.role, owner_id: s.owner_id, class_id: s.class_id, grade: s.grade, display_name: s.display_name, profile_type: s.profile_type } };
  } catch (err) {
    return { ok: false, error: String(err.message || err) };
  }
}

function apiLogout(token) {
  if (!token) return { ok: true };
  const f = readTable_(SHEET_NAMES._SESSIONS).find((r) => r.token_hash === hashSecret_(token, 'SESSION_SALT'));
  if (f) updateRowObj_(SHEET_NAMES._SESSIONS, f._row, { revoked: 'true' });
  return { ok: true };
}

function apiStudentSuggestNames(classId, q) {
  const clsNorm = normalizeClassName_(classId, '');
  const qNorm = normKey_(q);
  if (!clsNorm || qNorm.length < 2) return { ok: true, names: [] };
  const tokens = qNorm.split(' ').filter(Boolean);
  const rows = readTable_(SHEET_NAMES.HOC_SINH).filter(
    (s) => s.class_id.toUpperCase() === clsNorm && s.profile_type === 'OFFICIAL' && s.status === 'ACTIVE'
  );
  const map = {};
  rows.forEach((r) => {
    const nn = r.normalized_name || normKey_(r.display_name);
    if (tokens.every((t) => nn.indexOf(t) !== -1) && !map[r.display_name]) {
      map[r.display_name] = nn;
    }
  });
  const names = Object.keys(map).sort((a, b) => {
    const sa = map[a].indexOf(qNorm) === 0 ? 0 : (map[a].split(' ').pop().indexOf(qNorm) === 0 ? 1 : 2);
    const sb = map[b].indexOf(qNorm) === 0 ? 0 : (map[b].split(' ').pop().indexOf(qNorm) === 0 ? 1 : 2);
    return sa - sb || map[a].localeCompare(map[b]);
  }).slice(0, 8);
  return { ok: true, names: names };
}

function apiStudentLogin(payload) {
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const classId = normalizeClassName_(payload && payload.class_id, '');
    const fullName = String((payload && payload.full_name) || '').trim();
    const pin = String((payload && payload.pin) || '').trim(); // Giữ nguyên số 0 đầu
    if (!classId || !fullName || !pin) return { ok: false, error: 'Vui lòng nhập đầy đủ lớp, họ tên và 4 số cuối SĐT phụ huynh.' };
    if (!/^\d{4,8}$/.test(pin)) return { ok: false, error: 'PIN phải gồm 4–8 chữ số (giữ nguyên số 0 ở đầu).' };

    const cands = readTable_(SHEET_NAMES.HOC_SINH).filter(
      (s) => s.class_id.toUpperCase() === classId && s.normalized_name === normKey_(fullName) && s.profile_type === 'OFFICIAL' && s.status === 'ACTIVE'
    );
    if (!cands.length) return { ok: false, error: 'Không tìm thấy học sinh khớp trong lớp này.' };

    const authRows = readTable_(SHEET_NAMES._AUTH);
    const matched = [];
    let locked = false;
    cands.forEach((stu) => {
      const a = authRows.find((x) => x.owner_id === stu.owner_id);
      if (!a || !a.pin_hash) return;
      if (a.locked_until && new Date(a.locked_until).getTime() > Date.now()) { locked = true; return; }
      if (hashSecret_(pin, a.pin_salt) === a.pin_hash) matched.push({ stu, a });
    });

    if (!matched.length) {
      cands.forEach((stu) => {
        const a = authRows.find((x) => x.owner_id === stu.owner_id);
        if (!a) return;
        const att = (parseInt(a.failed_attempts || '0', 10) || 0) + 1;
        const patch = { failed_attempts: String(att), updated_at: nowIso_() };
        if (att >= MAX_LOGIN_ATTEMPTS) patch.locked_until = Utilities.formatDate(new Date(Date.now() + LOCKOUT_MINUTES * 60000), TZ, "yyyy-MM-dd'T'HH:mm:ss+07:00");
        updateRowObj_(SHEET_NAMES._AUTH, a._row, patch);
      });
      return { ok: false, error: locked ? 'Tài khoản đang tạm khóa do thử sai quá số lần.' : 'Họ tên hoặc 4 số cuối điện thoại chưa đúng.' };
    }
    if (matched.length > 1) return { ok: false, error: 'Có nhiều học sinh trùng tên và trùng PIN. Vui lòng nhờ thầy cấp PIN riêng.' };

    const { stu, a } = matched[0];
    updateRowObj_(SHEET_NAMES._AUTH, a._row, { failed_attempts: '0', locked_until: '', updated_at: nowIso_() });
    const ttl = payload.remember_device ? SESSION_TTL_HOURS_STUDENT : 24;
    const token = createSession_('STUDENT', stu.owner_id, stu.class_id, stu.grade, stu.display_name, stu.profile_type, payload.device_id || '', ttl);
    return { ok: true, token: token, session: { role: 'STUDENT', owner_id: stu.owner_id, class_id: stu.class_id, grade: stu.grade, display_name: stu.display_name, profile_type: stu.profile_type, must_change_pin: a.must_change_pin === 'true' } };
  } finally {
    lock.releaseLock();
  }
}

function apiCreateTempProfile(payload) {
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const classId = normalizeClassName_(payload && payload.class_id, '');
    const fullName = String((payload && payload.full_name) || '').trim();
    if (!classId || !fullName) return { ok: false, error: 'Vui lòng nhập đầy đủ lớp và họ tên.' };

    const cls = readTable_(SHEET_NAMES.LOP_HOC).find((c) => c.class_id.toUpperCase() === classId);
    const hasOff = readTable_(SHEET_NAMES.HOC_SINH).some((s) => s.class_id.toUpperCase() === classId && s.profile_type === 'OFFICIAL');
    if (hasOff || (cls && (cls.has_roster === 'true' || cls.allow_self_register === 'false'))) {
      return { ok: false, error: 'Lớp đã có danh sách chính thức. Em không thể tự đăng ký hồ sơ tạm.' };
    }

    const grade = (cls && cls.grade) || extractGrade_('', classId, '');
    const ownerId = randomCode_('TMP_', 8);
    const recoveryCode = randomCode_('KP-', 8);
    const salt = Utilities.getUuid();
    appendRowObj_(SHEET_NAMES.HOC_SINH, {
      owner_id: ownerId, class_id: classId, grade: grade, display_name: fullName,
      normalized_name: normKey_(fullName), profile_type: 'TEMP', status: 'TEMP_PENDING',
      linked_to_owner_id: '', created_at: nowIso_(),
    });
    appendRowObj_(SHEET_NAMES._AUTH, {
      owner_id: ownerId, pin_hash: '', pin_salt: '', must_change_pin: 'false',
      failed_attempts: '0', locked_until: '', recovery_code_hash: hashSecret_(recoveryCode, salt),
      recovery_code_salt: salt, trusted_devices_json: '[]', note_masked: 'Hồ sơ tạm', updated_at: nowIso_(),
    });
    const token = createSession_('STUDENT', ownerId, classId, grade, fullName, 'TEMP', payload.device_id || '', SESSION_TTL_HOURS_STUDENT);
    return { ok: true, token: token, recovery_code: recoveryCode, session: { role: 'STUDENT', owner_id: ownerId, class_id: classId, grade: grade, display_name: fullName, profile_type: 'TEMP' } };
  } finally {
    lock.releaseLock();
  }
}

function apiRecoverTempProfile(recoveryCode) {
  const code = String(recoveryCode || '').trim().toUpperCase();
  const auths = readTable_(SHEET_NAMES._AUTH);
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  for (let i = 0; i < auths.length; i++) {
    const a = auths[i];
    if (!a.recovery_code_hash || !a.recovery_code_salt) continue;
    if (hashSecret_(code, a.recovery_code_salt) === a.recovery_code_hash) {
      let stu = students.find((s) => s.owner_id === a.owner_id);
      if (stu && stu.linked_to_owner_id) stu = students.find((s) => s.owner_id === stu.linked_to_owner_id) || stu;
      if (!stu) continue;
      const token = createSession_('STUDENT', stu.owner_id, stu.class_id, stu.grade, stu.display_name, stu.profile_type, '', SESSION_TTL_HOURS_STUDENT);
      return { ok: true, token: token, session: { role: 'STUDENT', owner_id: stu.owner_id, class_id: stu.class_id, grade: stu.grade, display_name: stu.display_name, profile_type: stu.profile_type } };
    }
  }
  return { ok: false, error: 'Mã khôi phục không hợp lệ.' };
}

function resetTeacherPassword(newPass) {
  const props = PropertiesService.getScriptProperties();
  const pw = String(newPass || 'Anhphuc01@');
  const salt = Utilities.getUuid();
  props.setProperty('TEACHER_PASS_SALT', salt);
  props.setProperty('TEACHER_PASS_HASH', hashSecret_(pw, salt));
  return { ok: true, message: 'Đã đổi mật khẩu giáo viên.' };
}

function apiTeacherLogin(password) {
  const props = PropertiesService.getScriptProperties();
  const pw = String(password || '');
  const savedHash = props.getProperty('TEACHER_PASS_HASH');
  const savedSalt = props.getProperty('TEACHER_PASS_SALT') || '';
  if (!savedHash) {
    if (pw !== 'Anhphuc01@') return { ok: false, error: 'Mật khẩu giáo viên không chính xác.' };
    resetTeacherPassword(pw);
  } else if (hashSecret_(pw, savedSalt) !== savedHash) {
    return { ok: false, error: 'Mật khẩu giáo viên không chính xác.' };
  }
  const token = createSession_('TEACHER', 'TEACHER_ADMIN', '', '', 'Giáo viên quản trị', 'TEACHER', '', SESSION_TTL_HOURS_TEACHER);
  return { ok: true, token: token, session: { role: 'TEACHER', owner_id: 'TEACHER_ADMIN', display_name: 'Giáo viên quản trị' } };
}

// ============================================================================
// 6. TRANG CHỦ HỌC SINH, CÂY THƯ MỤC, NỘP BÀI, KẾT QUẢ & CHẤM LẠI
// ============================================================================

function buildStudentHomeData_(classId, ownerId) {
  const clsNorm = classId.toUpperCase();
  const batches = readTable_(SHEET_NAMES.DOT_THI).filter(
    (b) => b.class_id.toUpperCase() === clsNorm &&
           ['OPEN', 'UPCOMING', 'CLOSED'].indexOf(b.state) !== -1 &&
           b.moved_warning_pending !== 'true' &&
           !(b.has_combined_answer === 'true' && b.exam_release_confirmed !== 'true')
  ).sort((a, b) =>
    (a.category === 'TX' ? 0 : 1) - (b.category === 'TX' ? 0 : 1) ||
    (TERM_ORDER[a.term] || 9) - (TERM_ORDER[b.term] || 9) ||
    (parseInt(a.round_no, 10) || 0) - (parseInt(b.round_no, 10) || 0)
  );

  const subs = ownerId ? readTable_(SHEET_NAMES.BAI_NOP).filter((s) => s.owner_id === ownerId) : [];
  const kqs = ownerId ? readTable_(SHEET_NAMES.KQ_NGUON) : [];
  const pubs = ownerId ? readTable_(SHEET_NAMES.CONG_BO).filter((p) => p.owner_id === ownerId && p.is_latest === 'true' && p.state === 'PUBLISHED') : [];
  const reviews = ownerId ? readTable_(SHEET_NAMES.CHAM_LAI).filter((r) => r.owner_id === ownerId) : [];

  const pending = [];
  const results = [];
  const openExams = [];
  const txItems = [];
  const dkMap = {};

  batches.forEach((b) => {
    const mySubs = subs.filter((s) => s.batch_id === b.batch_id).sort((x, y) => Number(y.version_no) - Number(x.version_no));
    const sub = mySubs[0] || null;
    let statusCode = b.state === 'UPCOMING' ? 'UPCOMING' : b.state === 'CLOSED' ? 'CLOSED' : 'CHUA_NOP';
    let statusLabel = b.state === 'UPCOMING' ? 'Sắp mở' : b.state === 'CLOSED' ? 'Đã đóng' : 'Chưa nộp bài';
    let pubInfo = null;
    let revInfo = null;
    if (sub) {
      const pub = pubs.find((p) => p.submission_id === sub.submission_id);
      const rv = reviews.find((r) => r.submission_id === sub.submission_id && (r.status === 'PENDING' || r.status === 'IN_PROGRESS'));
      if (rv) { statusCode = 'DANG_CHAM_LAI'; statusLabel = 'Đang chấm lại'; revInfo = rv; }
      else if (pub) { statusCode = 'DA_TRA_BAI'; statusLabel = 'Đã có kết quả'; pubInfo = pub; }
      else {
        const myKqs = kqs.filter((k) => k.submission_id === sub.submission_id && k.version_no === sub.version_no && k.review_round === sub.review_round);
        const finals = myKqs.filter((k) => k.status === 'FINAL');
        statusCode = myKqs.length ? 'DANG_CHAM' : 'DA_NOP';
        statusLabel = myKqs.length ? (finals.length === 1 ? 'Đang chấm (1/2)' : 'Đang đối soát') : 'Đã nộp bài';
      }
    }
    const item = {
      batch_id: b.batch_id, title: b.display_title, class_id: b.class_id, grade: b.grade,
      school_year: b.school_year, category: b.category, term: b.term,
      term_label: TERM_LABELS[b.term] || b.term, round_no: parseInt(b.round_no, 10) || 1,
      batch_state: b.state, open_at: b.open_at, due_at: b.due_at,
      allow_resubmit: b.allow_resubmit !== 'false', allow_download: b.allow_download !== 'false',
      has_exam_file: Boolean(b.exam_file_id), exam_file_name: b.exam_file_name,
      status_code: statusCode, status_label: statusLabel,
      submission: sub ? { submission_id: sub.submission_id, version_no: sub.version_no, review_round: sub.review_round, page_count: sub.page_count, receipt: sub.receipt, submitted_at: sub.submitted_at } : null,
      result: pubInfo ? { publication_id: pubInfo.publication_id, score: pubInfo.score, max_score: pubInfo.max_score, published_at: pubInfo.published_at, teacher_comment: pubInfo.teacher_comment, has_graded_file: Boolean(pubInfo.chosen_file_id), allow_download: b.allow_download !== 'false' } : null,
      review: revInfo ? { request_id: revInfo.request_id, status: revInfo.status, reason: revInfo.reason } : null,
    };
    if (b.state === 'OPEN' && !sub) pending.push(item);
    if (b.state === 'OPEN') openExams.push(item);
    if (sub) results.push(item);
    if (b.category === 'TX') txItems.push(item);
    else {
      const tl = TERM_LABELS[b.term] || 'Khác';
      if (!dkMap[tl]) dkMap[tl] = [];
      dkMap[tl].push(item);
    }
  });

  const tree = [];
  if (txItems.length) tree.push({ group_key: 'TX', label: 'Kiểm tra thường xuyên', items: txItems, has_pending: txItems.some((x) => x.status_code === 'CHUA_NOP') });
  const dkKeys = Object.keys(dkMap);
  if (dkKeys.length) {
    const subgroups = dkKeys.map((k) => ({ term_label: k, items: dkMap[k], has_pending: dkMap[k].some((x) => x.status_code === 'CHUA_NOP') }));
    tree.push({ group_key: 'DK', label: 'Kiểm tra định kỳ', subgroups: subgroups, has_pending: subgroups.some((s) => s.has_pending) });
  }
  return { class_id: clsNorm, pending_count: pending.length, pending_exams: pending, tree: tree, results: results, open_exams: openExams };
}

function apiStudentHome(token) {
  const s = verifySession_(token, 'STUDENT');
  return Object.assign({ ok: true, student: { owner_id: s.owner_id, display_name: s.display_name, class_id: s.class_id, grade: s.grade, profile_type: s.profile_type } }, buildStudentHomeData_(s.class_id, s.owner_id));
}

function apiStudentFinalizeSubmission(token, payload) {
  const sess = verifySession_(token, 'STUDENT');
  const batchId = String(payload.batch_id || '').trim();
  const clientSessionId = String(payload.client_session_id || '').trim();
  const pageCount = Number(payload.page_count || 1);
  if (!batchId || !clientSessionId) return { ok: false, error: 'Thiếu mã đợt hoặc phiên nộp.' };

  const batch = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
  if (!batch || batch.class_id.toUpperCase() !== sess.class_id.toUpperCase() || batch.state !== 'OPEN') {
    return { ok: false, error: 'Đợt kiểm tra không mở hoặc không thuộc lớp của em.' };
  }

  const existing = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.owner_id === sess.owner_id && s.client_session_id === clientSessionId);
  if (existing) return { ok: true, duplicate_prevented: true, submission: existing };

  const props = PropertiesService.getScriptProperties();
  const aiInputFolder = DriveApp.getFolderById(props.getProperty('AI_INPUT_FOLDER_ID'));
  const prior = readTable_(SHEET_NAMES.BAI_NOP).filter((s) => s.owner_id === sess.owner_id && s.batch_id === batchId).length;
  if (prior > 0 && batch.allow_resubmit === 'false') return { ok: false, error: 'Giáo viên đã khóa chức năng nộp lại.' };

  const versionNo = prior + 1;
  const subId = randomCode_('SUB_', 10);
  const safeOwner = sess.owner_id.replace(/[^A-Za-z0-9]/g, '');
  // Quy ước tên tệp: 6B_CKI_L2_HS000125_V01.pdf (không có SĐT)
  const fileName = batch.class_id + '_' + batch.term + '_L' + batch.round_no + '_' + safeOwner + '_V' + String(versionNo).padStart(2, '0') + '.pdf';

  let fileId = '';
  let sizeBytes = 0;
  if (payload.merged_pdf_base64) {
    const bytes = Utilities.base64Decode(String(payload.merged_pdf_base64));
    sizeBytes = bytes.length;
    const f = aiInputFolder.createFile(Utilities.newBlob(bytes, 'application/pdf', fileName));
    fileId = f.getId();
  } else {
    return { ok: false, error: 'Thiếu tệp PDF bài làm đã ghép.' };
  }

  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const recheck = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.owner_id === sess.owner_id && s.client_session_id === clientSessionId);
    if (recheck) return { ok: true, duplicate_prevented: true, submission: recheck };
    const rec = {
      submission_id: subId, owner_id: sess.owner_id, batch_id: batchId, class_id: batch.class_id,
      version_no: String(versionNo), review_round: '0', input_file_id: fileId, file_name: fileName,
      page_count: String(pageCount), file_size_bytes: String(sizeBytes), receipt: randomCode_('BN-', 8),
      client_session_id: clientSessionId, state: 'SUBMITTED', submitted_at: nowIso_(),
    };
    appendRowObj_(SHEET_NAMES.BAI_NOP, rec);
    enqueueBridgeRow_(props.getProperty('GEMINI_SHEET_ID'), rec);
    enqueueBridgeRow_(props.getProperty('DOT_SHEET_ID'), rec);
    return { ok: true, submission: rec };
  } finally {
    lock.releaseLock();
  }
}

function enqueueBridgeRow_(sheetId, rec) {
  if (!sheetId) return;
  try {
    const sh = SpreadsheetApp.openById(sheetId).getSheetByName('QUEUE');
    if (sh) sh.appendRow([safeText_(rec.submission_id), safeText_(rec.owner_id), safeText_(rec.batch_id), safeText_(rec.version_no), safeText_(rec.review_round), safeText_(rec.input_file_id), safeText_(rec.page_count), safeText_(rec.submitted_at), 'READY']);
  } catch (_) {}
}

function apiStudentViewResult(token, publicationId) {
  const sess = verifySession_(token, 'STUDENT');
  const pub = readTable_(SHEET_NAMES.CONG_BO).find((p) => p.publication_id === publicationId && p.state === 'PUBLISHED');
  if (!pub) return { ok: false, error: 'Không tìm thấy kết quả đã công bố.' };
  if (pub.owner_id !== sess.owner_id) {
    logAudit_('STUDENT', sess.owner_id, 'CROSS_VIEW_BLOCKED', publicationId, '');
    return { ok: false, error: 'FORBIDDEN: Em không có quyền xem bài làm của học sinh khác.' };
  }
  const b = readTable_(SHEET_NAMES.DOT_THI).find((x) => x.batch_id === pub.batch_id);
  const sub = readTable_(SHEET_NAMES.BAI_NOP).find((x) => x.submission_id === pub.submission_id);
  return {
    ok: true,
    result: {
      publication_id: pub.publication_id, batch_title: b ? b.display_title : pub.batch_id,
      score: pub.score, max_score: pub.max_score, teacher_comment: pub.teacher_comment,
      submitted_at: sub ? sub.submitted_at : '', published_at: pub.published_at,
      chosen_file_id: pub.chosen_file_id, allow_download: b ? b.allow_download !== 'false' : false,
      preview_url: pub.chosen_file_id ? 'https://drive.google.com/file/d/' + pub.chosen_file_id + '/preview' : '',
    },
  };
}

function apiStudentRequestReview(token, payload) {
  const sess = verifySession_(token, 'STUDENT');
  const pub = readTable_(SHEET_NAMES.CONG_BO).find((p) => p.publication_id === payload.publication_id);
  if (!pub || pub.owner_id !== sess.owner_id) return { ok: false, error: 'FORBIDDEN: Không thể yêu cầu chấm lại bài của người khác.' };
  const dup = readTable_(SHEET_NAMES.CHAM_LAI).find((r) => r.submission_id === pub.submission_id && (r.status === 'PENDING' || r.status === 'IN_PROGRESS'));
  if (dup) return { ok: false, error: 'Bài này đang có yêu cầu chấm lại chờ xử lý.' };
  const sub = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.submission_id === pub.submission_id);
  const nextRound = String((parseInt(sub.review_round || '0', 10) || 0) + 1);
  const reqId = randomCode_('CL_', 8);
  appendRowObj_(SHEET_NAMES.CHAM_LAI, {
    request_id: reqId, publication_id: pub.publication_id, submission_id: sub.submission_id,
    batch_id: sub.batch_id, owner_id: sess.owner_id, review_round: nextRound,
    question: payload.question || '', page: payload.page || '', content: payload.content || '',
    reason: payload.reason || '', old_score: pub.score, new_score: '', status: 'PENDING',
    teacher_reply: '', created_at: nowIso_(), updated_at: nowIso_(),
  });
  updateRowObj_(SHEET_NAMES.BAI_NOP, sub._row, { review_round: nextRound });
  ensureAlert_(readTable_(SHEET_NAMES.CAN_XU_LY), 'REGRADE_REQUEST', reqId, 'YEU_CAU_CHAM_LAI', payload.reason || '', sub.batch_id, sub.submission_id, sub.version_no, nextRound, {});
  return { ok: true, request_id: reqId, review_round: nextRound };
}

// ============================================================================
// 7. NHẬP KẾT QUẢ AI, ĐỐI CHIẾU & QUẢN TRỊ GIÁO VIÊN V2.0
// ============================================================================

function ensureAlert_(alerts, alertType, targetId, reason, refs, batchId, subId, verNo, roundNo, payload) {
  if (alerts.some((a) => a.alert_type === alertType && a.target_id === targetId && a.reason === reason && a.status === 'OPEN')) return 0;
  appendRowObj_(SHEET_NAMES.CAN_XU_LY, {
    alert_id: randomCode_('AL_', 8), alert_type: alertType, target_id: targetId,
    batch_id: batchId || '', submission_id: subId || '', version_no: String(verNo || '1'),
    review_round: String(roundNo || '0'), reason: reason, source_refs: refs || '',
    payload_json: JSON.stringify(payload || {}), status: 'OPEN', resolution_note: '', updated_at: nowIso_(),
  });
  return 1;
}

function ingestAiResultsInternal_() {
  const props = PropertiesService.getScriptProperties();
  let imported = 0;
  imported += readBridgeOutput_(props.getProperty('GEMINI_SHEET_ID'), 'GEMINI');
  imported += readBridgeOutput_(props.getProperty('DOT_SHEET_ID'), 'DOT');
  return { ok: true, imported: imported };
}

function readBridgeOutput_(sheetId, source) {
  if (!sheetId) return 0;
  try {
    const sh = SpreadsheetApp.openById(sheetId).getSheetByName('OUTPUT');
    if (!sh || sh.getLastRow() < 2) return 0;
    const vals = sh.getRange(1, 1, sh.getLastRow(), sh.getLastColumn()).getDisplayValues();
    const headers = vals[0].map((h) => h.trim().toLowerCase());
    let cnt = 0;
    for (let r = 1; r < vals.length; r++) {
      const obj = {}; headers.forEach((h, i) => { obj[h] = vals[r][i]; });
      if (upsertKqNguon_(source, obj, 'SHEET:' + sheetId)) cnt++;
    }
    return cnt;
  } catch (_) { return 0; }
}

function upsertKqNguon_(source, obj, rawRef) {
  const subId = String(obj.submission_id || '').trim();
  const batchId = String(obj.batch_id || '').trim();
  const verNo = String(obj.version_no || '1').trim();
  const roundNo = String(obj.review_round || '0').trim();
  if (!subId || !batchId) return false;
  const rows = readTable_(SHEET_NAMES.KQ_NGUON);
  const f = rows.find((k) => k.submission_id === subId && k.batch_id === batchId && k.version_no === verNo && k.review_round === roundNo && k.source.toUpperCase() === source);
  const rec = {
    submission_id: subId, student_id: String(obj.student_id || ''), batch_id: batchId, version_no: verNo,
    review_round: roundNo, source: source, score: String(obj.score === undefined ? '' : obj.score).trim(),
    max_score: String(obj.max_score || '10').trim(), result_file_id: extractDriveId_(obj.result_file_id || ''),
    graded_at: String(obj.graded_at || nowIso_()), status: String(obj.status || obj.state || 'REVIEW').toUpperCase(),
    needs_review: String(obj.needs_review || 'false').toLowerCase() === 'true' ? 'true' : 'false',
    raw_ref: rawRef || '', imported_at: nowIso_(),
  };
  if (f) { updateRowObj_(SHEET_NAMES.KQ_NGUON, f._row, rec); return true; }
  appendRowObj_(SHEET_NAMES.KQ_NGUON, rec); return true;
}

function reconcileAllInternal_() {
  const preferred = PropertiesService.getScriptProperties().getProperty('PREFERRED_RESULT_SOURCE') || 'GEMINI';
  const subs = readTable_(SHEET_NAMES.BAI_NOP);
  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const kqs = readTable_(SHEET_NAMES.KQ_NGUON);
  const pubs = readTable_(SHEET_NAMES.CONG_BO);
  const alerts = readTable_(SHEET_NAMES.CAN_XU_LY);
  let published = 0, alertsCnt = 0;

  subs.forEach((sub) => {
    const batch = batches.find((b) => b.batch_id === sub.batch_id);
    if (!batch) return;
    const rel = kqs.filter((k) => k.submission_id === sub.submission_id && k.batch_id === sub.batch_id && k.version_no === sub.version_no && k.review_round === sub.review_round);
    if (!rel.length) return;
    const bySrc = {}; rel.forEach((k) => { bySrc[k.source.toUpperCase()] = k; });
    const srcs = Object.keys(bySrc);
    if (srcs.some((s) => bySrc[s].status !== 'FINAL' || bySrc[s].needs_review === 'true')) {
      alertsCnt += ensureAlert_(alerts, 'AI_RECONCILE', sub.submission_id, 'KET_QUA_LOI_HOAC_CAN_XEM', srcs.map((s) => s + ':' + bySrc[s].score).join(' | '), sub.batch_id, sub.submission_id, sub.version_no, sub.review_round, { sources: bySrc });
      return;
    }
    if (srcs.length < 2) return;
    const s1 = bySrc[srcs[0]], s2 = bySrc[srcs[1]];
    const n1 = parseScore_(s1.score), n2 = parseScore_(s2.score);
    if (n1 === null || n2 === null || !scoresEqual_(parseScore_(s1.max_score), parseScore_(s2.max_score)) || !scoresEqual_(n1, n2)) {
      alertsCnt += ensureAlert_(alerts, 'AI_RECONCILE', sub.submission_id, 'LECH_DIEM_2_NGUON', s1.source + ':' + s1.score + ' | ' + s2.source + ':' + s2.score, sub.batch_id, sub.submission_id, sub.version_no, sub.review_round, { sources: bySrc });
      return;
    }
    if (pubs.some((p) => p.submission_id === sub.submission_id && p.version_no === sub.version_no && p.review_round === sub.review_round)) return;
    if (batch.require_teacher_publish === 'true' || Number(sub.review_round) > 0) {
      alertsCnt += ensureAlert_(alerts, 'AI_RECONCILE', sub.submission_id, 'KHOP_2_2_CHO_GV_DUYET', s1.score, sub.batch_id, sub.submission_id, sub.version_no, sub.review_round, { sources: bySrc });
      return;
    }
    const chosen = bySrc[preferred] || s1;
    const alt = chosen.source === s1.source ? s2 : s1;
    pubs.forEach((p) => { if (p.submission_id === sub.submission_id && p.is_latest === 'true') updateRowObj_(SHEET_NAMES.CONG_BO, p._row, { is_latest: 'false' }); });
    appendRowObj_(SHEET_NAMES.CONG_BO, {
      publication_id: randomCode_('PUB_', 8), submission_id: sub.submission_id, owner_id: sub.owner_id,
      batch_id: sub.batch_id, version_no: sub.version_no, review_round: sub.review_round,
      score: String(n1), max_score: String(parseScore_(s1.max_score) || 10),
      chosen_file_id: chosen.result_file_id, chosen_source: chosen.source,
      alt_file_id: alt.result_file_id, alt_source: alt.source,
      teacher_comment: '', published_at: nowIso_(), published_by: 'AUTO_MATCH_2_2',
      state: 'PUBLISHED', is_latest: 'true',
    });
    published++;
  });
  return { ok: true, published: published, alerts: alertsCnt };
}

function apiTeacherGetDashboard(token) {
  verifySession_(token, 'TEACHER');
  const classes = readTable_(SHEET_NAMES.LOP_HOC);
  const students = readTable_(SHEET_NAMES.HOC_SINH);
  const batches = readTable_(SHEET_NAMES.DOT_THI);
  const subs = readTable_(SHEET_NAMES.BAI_NOP);
  const kqs = readTable_(SHEET_NAMES.KQ_NGUON);
  const pubs = readTable_(SHEET_NAMES.CONG_BO);
  const alerts = readTable_(SHEET_NAMES.CAN_XU_LY).filter((a) => a.status === 'OPEN');
  const reviews = readTable_(SHEET_NAMES.CHAM_LAI);

  const subPairs = {};
  const submissions = subs.map((s) => {
    subPairs[s.batch_id + '|' + s.owner_id] = true;
    const stu = students.find((x) => x.owner_id === s.owner_id) || {};
    const myKqs = kqs.filter((k) => k.submission_id === s.submission_id && k.version_no === s.version_no && k.review_round === s.review_round);
    const pub = pubs.find((p) => p.submission_id === s.submission_id && p.is_latest === 'true' && p.state === 'PUBLISHED');
    return Object.assign({}, s, {
      student_name: stu.display_name || s.owner_id,
      gemini: myKqs.find((k) => k.source.toUpperCase() === 'GEMINI') || null,
      dot: myKqs.find((k) => k.source.toUpperCase() === 'DOT') || null,
      published: pub || null,
      status_label: pub ? 'Đã trả bài' : myKqs.length ? 'Đang chấm' : 'Đã nộp',
    });
  });

  let unsubCount = 0;
  batches.forEach((b) => {
    if (b.state !== 'OPEN') return;
    students.forEach((st) => {
      if (st.class_id.toUpperCase() === b.class_id.toUpperCase() && !subPairs[b.batch_id + '|' + st.owner_id]) unsubCount++;
    });
  });

  return {
    ok: true,
    stats: {
      total_classes: classes.length, total_students: students.length,
      open_batches: batches.filter((b) => b.state === 'OPEN').length,
      submitted_count: subs.length, unsubmitted_count: unsubCount,
      pending_grading_count: submissions.filter((x) => x.status_label !== 'Đã trả bài').length,
      published_count: pubs.filter((p) => p.is_latest === 'true' && p.state === 'PUBLISHED').length,
      mismatch_count: alerts.filter((a) => a.reason === 'LECH_DIEM_2_NGUON').length,
      regrade_pending_count: reviews.filter((r) => r.status === 'PENDING' || r.status === 'IN_PROGRESS').length,
      last_sync_at: getConfig_('last_catalog_sync_at', ''),
    },
    classes: classes, students: students, batches: batches, submissions: submissions,
    alerts: alerts, reviews: reviews,
    config: { root_folder_id: ROOT_FOLDER_ID, catalog_spreadsheet_id: CATALOG_SPREADSHEET_ID, catalog_tab: CATALOG_TAB },
  };
}

function syncRosterFromCenterDbInternal_() {
  const ss = SpreadsheetApp.openById(ROSTER_SPREADSHEET_ID);
  const sh = ss.getSheetByName(ROSTER_TAB);
  if (!sh) return { ok: false, error: 'Không tìm thấy trang ' + ROSTER_TAB };
  const lastRow = sh.getLastRow();
  const lastCol = sh.getLastColumn();
  if (lastRow < 2) return { ok: true, inserted: 0, skipped_duplicate: 0, needs_review: 0 };
  const vals = sh.getRange(1, 1, lastRow, lastCol).getDisplayValues();
  const hdr = vals[0].map((h) => normKey_(h));
  const iName = hdr.indexOf('name');
  const iGrade = hdr.indexOf('grade');
  const iClass = hdr.indexOf('class');
  const iPhone = hdr.indexOf('parent_phone');
  const iNote = hdr.indexOf('note');
  if (iName === -1 || iGrade === -1 || iClass === -1) {
    return { ok: false, error: 'Cấu trúc cột Students không khớp.' };
  }
  let inserted = 0, skippedDup = 0, needsReview = 0;
  for (let r = 1; r < vals.length; r++) {
    const row = vals[r];
    const name = String(row[iName] || '').trim();
    const g = String(row[iGrade] || '').trim();
    const c = String(row[iClass] || '').trim();
    if (!name || (!g && !c)) continue;
    const cls = (g + c).toUpperCase().replace(/\s+/g, '');
    const phone = iPhone !== -1 ? row[iPhone] : '';
    const note = iNote !== -1 ? row[iNote] : '';
    const res = upsertStudentRecord_(cls, name, phone, note);
    if (res === 'inserted') inserted++;
    else if (res === 'inserted_review') { inserted++; needsReview++; }
    else if (res === 'duplicate') skippedDup++;
  }
  return { ok: true, inserted: inserted, skipped_duplicate: skippedDup, needs_review: needsReview };
}

function apiTeacherSyncCatalog(token) {
  verifySession_(token, 'TEACHER');
  const res = syncCatalogFromSourceSheetInternal_(true);
  let roster = null;
  try { roster = syncRosterFromCenterDbInternal_(); } catch (err) { roster = { ok: false, error: String(err) }; }
  const ai = ingestAiResultsInternal_();
  const rec = reconcileAllInternal_();
  return { ok: true, catalog: res, roster: roster, ai: ai, reconcile: rec };
}

function apiTeacherCheckExamFiles(token, classId) {
  verifySession_(token, 'TEACHER');
  const batches = readTable_(SHEET_NAMES.DOT_THI).filter((b) => !classId || b.class_id.toUpperCase() === classId.toUpperCase());
  let updated = 0;
  batches.forEach((b) => {
    try {
      const folder = DriveApp.getFolderById(b.folder_id);
      const files = folder.getFilesByType(MimeType.PDF);
      let latest = null;
      while (files.hasNext()) {
        const f = files.next();
        const nk = normKey_(f.getName());
        if (/dap an|loi giai|huong dan cham/.test(nk)) {
          if (nk.indexOf('de') !== -1) {
            updateRowObj_(SHEET_NAMES.DOT_THI, b._row, { has_combined_answer: 'true', exam_release_confirmed: 'false', exam_file_id: f.getId(), exam_file_name: f.getName() });
          }
          continue;
        }
        if (!latest || f.getLastUpdated() > latest.getLastUpdated()) latest = f;
      }
      if (latest && latest.getId() !== b.exam_file_id) {
        updateRowObj_(SHEET_NAMES.DOT_THI, b._row, { exam_file_id: latest.getId(), exam_file_name: latest.getName(), exam_file_revision: String(latest.getLastUpdated().getTime()), updated_at: nowIso_() });
        updated++;
      }
    } catch (_) {}
  });
  return { ok: true, checked_folders: batches.length, updated_exams: updated };
}

function apiTeacherUpdateBatch(token, batchId, patch) {
  verifySession_(token, 'TEACHER');
  const row = readTable_(SHEET_NAMES.DOT_THI).find((b) => b.batch_id === batchId);
  if (!row) return { ok: false, error: 'Không tìm thấy đợt thi.' };
  const safePatch = { updated_at: nowIso_() };
  ['state', 'display_title', 'open_at', 'due_at', 'allow_resubmit', 'allow_download', 'require_teacher_publish', 'exam_release_confirmed'].forEach((k) => {
    if (patch[k] !== undefined) safePatch[k] = typeof patch[k] === 'boolean' ? (patch[k] ? 'true' : 'false') : String(patch[k]);
  });
  updateRowObj_(SHEET_NAMES.DOT_THI, row._row, safePatch);
  return { ok: true };
}

function apiTeacherPreviewStudent(token, classId) {
  verifySession_(token, 'TEACHER');
  return Object.assign({ ok: true, preview_mode: true }, buildStudentHomeData_(classId, null));
}

function apiTeacherManualGrade(token, payload) {
  verifySession_(token, 'TEACHER');
  upsertKqNguon_(String(payload.source || 'TEACHER').toUpperCase(), payload, 'TEACHER_MANUAL');
  return { ok: true, reconcile: reconcileAllInternal_() };
}

function apiTeacherPublishDecision(token, payload) {
  verifySession_(token, 'TEACHER');
  const sub = readTable_(SHEET_NAMES.BAI_NOP).find((s) => s.submission_id === payload.submission_id);
  if (!sub) return { ok: false, error: 'Không tìm thấy bài nộp.' };
  const pubId = randomCode_('PUB_', 8);
  readTable_(SHEET_NAMES.CONG_BO).forEach((p) => { if (p.submission_id === sub.submission_id && p.is_latest === 'true') updateRowObj_(SHEET_NAMES.CONG_BO, p._row, { is_latest: 'false' }); });
  appendRowObj_(SHEET_NAMES.CONG_BO, {
    publication_id: pubId, submission_id: sub.submission_id, owner_id: sub.owner_id,
    batch_id: sub.batch_id, version_no: String(payload.version_no || sub.version_no),
    review_round: String(payload.review_round || sub.review_round),
    score: String(parseScore_(payload.score)), max_score: String(payload.max_score || '10'),
    chosen_file_id: extractDriveId_(payload.chosen_file_id || ''), chosen_source: String(payload.chosen_source || 'TEACHER'),
    alt_file_id: '', alt_source: '', teacher_comment: String(payload.teacher_comment || ''),
    published_at: nowIso_(), published_by: 'TEACHER_APPROVED', state: 'PUBLISHED', is_latest: 'true',
  });
  readTable_(SHEET_NAMES.CAN_XU_LY).forEach((a) => {
    if (a.submission_id === sub.submission_id && a.status === 'OPEN') updateRowObj_(SHEET_NAMES.CAN_XU_LY, a._row, { status: 'RESOLVED', resolution_note: String(payload.resolution_note || ''), updated_at: nowIso_() });
  });
  return { ok: true, publication_id: pubId };
}

function upsertStudentRecord_(clsRaw, nameRaw, phoneOrPinRaw, noteRaw) {
  const cls = normalizeClassName_(clsRaw || '', '');
  const name = String(nameRaw || '').trim();
  const digits = String(phoneOrPinRaw || '').replace(/\D/g, '');
  if (!cls || !name) return 'invalid';

  let pin4 = '';
  let validPin = false;
  let noteTag = 'CAN_KIEM_TRA_SDT';
  if (digits.length >= 9 && digits.length <= 12) {
    pin4 = digits.slice(-4);
    validPin = true;
    noteTag = 'OK_SDT';
  } else if (digits.length >= 4 && digits.length <= 8) {
    pin4 = digits;
    validPin = true;
    noteTag = 'PIN_GV_CAP';
  }

  const nname = normKey_(name);
  const existing = readTable_(SHEET_NAMES.HOC_SINH).filter(
    (s) => s.class_id.toUpperCase() === cls && s.normalized_name === nname && s.profile_type === 'OFFICIAL'
  );
  const auths = readTable_(SHEET_NAMES._AUTH);
  for (let i = 0; i < existing.length; i++) {
    const a = auths.find((x) => x.owner_id === existing[i].owner_id);
    if (!validPin && (!a || !a.pin_hash)) return 'duplicate';
    if (validPin && a && a.pin_hash && hashSecret_(pin4, a.pin_salt) === a.pin_hash) return 'duplicate';
  }

  const grade = extractGrade_('', cls, '');
  const oid = randomCode_('HS', 6);
  const salt = Utilities.getUuid();
  appendRowObj_(SHEET_NAMES.HOC_SINH, {
    owner_id: oid, class_id: cls, grade: grade, display_name: name,
    normalized_name: nname, profile_type: 'OFFICIAL', status: validPin ? 'ACTIVE' : 'PENDING_PHONE',
    linked_to_owner_id: '', created_at: nowIso_(),
  });
  appendRowObj_(SHEET_NAMES._AUTH, {
    owner_id: oid, pin_hash: validPin ? hashSecret_(pin4, salt) : '', pin_salt: validPin ? salt : '',
    must_change_pin: validPin ? 'true' : 'false', failed_attempts: '0', locked_until: '',
    recovery_code_hash: '', recovery_code_salt: '', trusted_devices_json: '[]',
    note_masked: noteTag + (noteRaw ? ' | ' + String(noteRaw).slice(0, 40) : ''), updated_at: nowIso_(),
  });

  const clsRows = readTable_(SHEET_NAMES.LOP_HOC);
  const foundCls = clsRows.find((c) => c.class_id.toUpperCase() === cls);
  if (foundCls) {
    updateRowObj_(SHEET_NAMES.LOP_HOC, foundCls._row, { has_roster: 'true', allow_self_register: 'false', updated_at: nowIso_() });
  } else {
    appendRowObj_(SHEET_NAMES.LOP_HOC, { class_id: cls, grade: grade, school_year: 'Năm học 2026–2027', has_roster: 'true', allow_self_register: 'false', updated_at: nowIso_() });
  }
  return validPin ? 'inserted' : 'inserted_review';
}

function apiTeacherAddStudent(token, payload) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  lock.waitLock(5000);
  try {
    const res = upsertStudentRecord_(payload.class_id, payload.display_name, payload.phone_or_pin, payload.note || '');
    if (res === 'invalid') return { ok: false, error: 'Vui lòng nhập đầy đủ lớp và họ tên học sinh.' };
    if (res === 'duplicate') return { ok: false, error: 'Học sinh này (cùng lớp, họ tên và mã PIN) đã tồn tại.' };
    return { ok: true, status: res };
  } finally {
    lock.releaseLock();
  }
}

function apiTeacherImportRosterRows(token, rowsFromClient) {
  verifySession_(token, 'TEACHER');
  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    let inserted = 0, skippedDup = 0, needsReview = 0;
    (rowsFromClient || []).forEach((r) => {
      const res = upsertStudentRecord_(r.class_id || '', r.display_name || '', r.phone || r.phone_or_pin || '', r.note || '');
      if (res === 'inserted') inserted++;
      else if (res === 'inserted_review') { inserted++; needsReview++; }
      else if (res === 'duplicate') skippedDup++;
    });
    return { ok: true, inserted: inserted, skipped_duplicate: skippedDup, needs_review: needsReview };
  } finally {
    lock.releaseLock();
  }
}
