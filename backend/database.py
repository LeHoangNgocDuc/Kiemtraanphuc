from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import Settings, now_vn_iso
from .security import hash_password


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('TEACHER', 'ADMIN')),
    full_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_code TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    grade TEXT NOT NULL,
    class_name TEXT NOT NULL,
    login_code TEXT NOT NULL UNIQUE,
    pin_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_students_class ON students(grade, class_name);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('TEACHER', 'STUDENT')),
    actor_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS curriculum_catalog (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    subject_slug TEXT NOT NULL,
    grade TEXT NOT NULL,
    book_source TEXT NOT NULL,
    chapter_no INTEGER NOT NULL,
    chapter_code TEXT NOT NULL,
    chapter_title TEXT NOT NULL,
    lesson_no INTEGER NOT NULL,
    lesson_code TEXT NOT NULL,
    lesson_title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(subject_slug, grade, book_source, chapter_code, lesson_code)
);

CREATE TABLE IF NOT EXISTS uploaded_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_ext TEXT NOT NULL,
    sha256_hash TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    subject TEXT NOT NULL,
    subject_slug TEXT NOT NULL,
    grade TEXT NOT NULL,
    book_source TEXT NOT NULL,
    has_math_or_drawings INTEGER NOT NULL DEFAULT 0,
    is_scan_or_low_text INTEGER NOT NULL DEFAULT 0,
    analysis_summary_json TEXT NOT NULL DEFAULT '{}',
    uploaded_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (uploaded_by) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_uploaded_docs_sha256 ON uploaded_documents(sha256_hash);

CREATE TABLE IF NOT EXISTS document_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    row_order INTEGER NOT NULL,
    detected_chapter TEXT NOT NULL DEFAULT '',
    detected_lesson TEXT NOT NULL DEFAULT '',
    detected_sheet_title TEXT NOT NULL DEFAULT '',
    location_label TEXT NOT NULL DEFAULT '',
    page_start INTEGER,
    page_end INTEGER,
    match_status TEXT NOT NULL CHECK (match_status IN ('DA_KHOP_DANH_MUC', 'CAN_PHAN_LOAI', 'DA_CHON_TAY')),
    match_note TEXT NOT NULL DEFAULT '',
    catalog_id INTEGER,
    approved_batch_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE CASCADE,
    FOREIGN KEY (catalog_id) REFERENCES curriculum_catalog(id)
);

CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_code TEXT NOT NULL UNIQUE,
    display_title TEXT NOT NULL,
    assignment_type TEXT NOT NULL CHECK (assignment_type IN ('BTVN', 'KT_ANH')),
    subject TEXT NOT NULL,
    subject_slug TEXT NOT NULL,
    grade TEXT NOT NULL,
    class_name TEXT NOT NULL,
    book_source TEXT NOT NULL,
    catalog_id INTEGER NOT NULL,
    chapter_code TEXT NOT NULL,
    chapter_title TEXT NOT NULL,
    lesson_code TEXT NOT NULL,
    lesson_title TEXT NOT NULL,
    due_at_iso TEXT NOT NULL,
    expected_pages INTEGER NOT NULL DEFAULT 1,
    require_two_sided INTEGER NOT NULL DEFAULT 0,
    allow_blank_back_confirm INTEGER NOT NULL DEFAULT 0,
    allow_resubmit INTEGER NOT NULL DEFAULT 1,
    allow_late INTEGER NOT NULL DEFAULT 1,
    allow_unlisted_student INTEGER NOT NULL DEFAULT 0,
    public_list_enabled INTEGER NOT NULL DEFAULT 1,
    grading_mode TEXT NOT NULL CHECK (grading_mode IN ('AUTO_KEY', 'MANUAL_PHOTO', 'HYBRID')),
    rubric_json TEXT NOT NULL DEFAULT '{}',
    rubric_version INTEGER NOT NULL DEFAULT 1,
    drive_status TEXT NOT NULL CHECK (drive_status IN ('CHUA_SAN_SANG', 'SAN_SANG', 'LOI_DRIVE')),
    drive_error TEXT NOT NULL DEFAULT '',
    drive_folder_tree_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('CHUA_SAN_SANG', 'DANG_MO', 'DA_DONG')),
    source_document_id INTEGER,
    source_suggestion_id INTEGER,
    created_by INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (catalog_id) REFERENCES curriculum_catalog(id),
    FOREIGN KEY (source_document_id) REFERENCES uploaded_documents(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS batch_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL,
    file_role TEXT NOT NULL CHECK (file_role IN ('DE_BAI', 'DAP_AN_HDC', 'PHIEU_TRA_LOI')),
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    local_path TEXT NOT NULL,
    drive_file_id TEXT NOT NULL DEFAULT '',
    student_visible INTEGER NOT NULL DEFAULT 0,
    sha256_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES batches(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_code TEXT NOT NULL UNIQUE,
    batch_id INTEGER NOT NULL,
    student_id INTEGER,
    guest_claim_token_hash TEXT,
    claimed_full_name TEXT NOT NULL,
    claimed_class_name TEXT NOT NULL,
    identity_status TEXT NOT NULL CHECK (identity_status IN ('DA_XAC_MINH', 'CHO_XAC_MINH_DANH_TINH')),
    verified_by INTEGER,
    verified_at TEXT,
    active_version_no INTEGER NOT NULL DEFAULT 0,
    private_access_token_hash TEXT,
    private_access_token_hint TEXT NOT NULL DEFAULT '',
    private_token_issued_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    FOREIGN KEY (student_id) REFERENCES students(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_submissions_batch_student
ON submissions(batch_id, student_id) WHERE student_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS submission_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,
    client_attempt_token TEXT NOT NULL UNIQUE,
    finalize_idempotency_key TEXT,
    upload_state TEXT NOT NULL CHECK (upload_state IN ('DANG_TAI_ANH', 'HOAN_TAT')),
    grading_status TEXT NOT NULL CHECK (grading_status IN (
        'CHUA_NOP_XONG',
        'DA_NOP_DU',
        'DANG_CHAM',
        'DA_CHAM_NHAP',
        'CAN_XEM_LAI',
        'DA_DOI_SOAT',
        'DA_CONG_BO',
        'CO_BAN_SUA_CHO_CONG_BO_LAI'
    )),
    is_selected_for_grading INTEGER NOT NULL DEFAULT 0,
    is_late INTEGER NOT NULL DEFAULT 0,
    expected_pages_snapshot INTEGER NOT NULL DEFAULT 1,
    uploaded_pages_count INTEGER NOT NULL DEFAULT 0,
    blank_back_confirmed INTEGER NOT NULL DEFAULT 0,
    missing_page_note TEXT NOT NULL DEFAULT '',
    quality_warnings_json TEXT NOT NULL DEFAULT '[]',
    direct_answers_json TEXT NOT NULL DEFAULT '{}',
    receipt_code TEXT UNIQUE,
    manifest_drive_file_id TEXT NOT NULL DEFAULT '',
    ready_trigger_drive_file_id TEXT NOT NULL DEFAULT '',
    instant_trigger_status TEXT NOT NULL DEFAULT '',
    submitted_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (submission_id) REFERENCES submissions(id) ON DELETE CASCADE,
    UNIQUE(submission_id, version_no)
);

CREATE TABLE IF NOT EXISTS submission_pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_version_id INTEGER NOT NULL,
    page_no INTEGER NOT NULL,
    original_filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    local_path TEXT NOT NULL,
    drive_file_id TEXT NOT NULL DEFAULT '',
    sha256_hash TEXT NOT NULL,
    dhash TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    blur_score REAL NOT NULL DEFAULT 0.0,
    rotation_deg INTEGER NOT NULL DEFAULT 0,
    is_blurry INTEGER NOT NULL DEFAULT 0,
    is_duplicate INTEGER NOT NULL DEFAULT 0,
    uploaded_at TEXT NOT NULL,
    FOREIGN KEY (submission_version_id) REFERENCES submission_versions(id) ON DELETE CASCADE,
    UNIQUE(submission_version_id, page_no)
);

CREATE TABLE IF NOT EXISTS grade_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_version_id INTEGER NOT NULL UNIQUE,
    rubric_version_applied INTEGER NOT NULL DEFAULT 1,
    question_scores_json TEXT NOT NULL DEFAULT '{}',
    annotations_json TEXT NOT NULL DEFAULT '[]',
    total_score REAL,
    has_missing_or_unreadable_pages INTEGER NOT NULL DEFAULT 0,
    incomplete_reason TEXT NOT NULL DEFAULT '',
    review_flag INTEGER NOT NULL DEFAULT 0,
    review_reason TEXT NOT NULL DEFAULT '',
    teacher_comment TEXT NOT NULL DEFAULT '',
    graded_pdf_local_path TEXT NOT NULL DEFAULT '',
    graded_pdf_drive_file_id TEXT NOT NULL DEFAULT '',
    reconciliation_file_path TEXT NOT NULL DEFAULT '',
    reconciliation_drive_file_id TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL CHECK (source_type IN (
        'CODE_AUTO', 'TEACHER_MANUAL', 'EXTERNAL_IMPORT', 'TEACHER_AI_DRAFT'
    )),
    graded_by TEXT NOT NULL DEFAULT '',
    graded_at TEXT NOT NULL,
    published_score_snapshot REAL,
    published_comment_snapshot TEXT NOT NULL DEFAULT '',
    published_pdf_path_snapshot TEXT NOT NULL DEFAULT '',
    published_pdf_drive_id_snapshot TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    published_by TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (submission_version_id) REFERENCES submission_versions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS publication_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_version_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('PUBLISH', 'EDIT_AFTER_PUBLISH', 'REPUBLISH')),
    old_score REAL,
    new_score REAL,
    old_comment TEXT NOT NULL DEFAULT '',
    new_comment TEXT NOT NULL DEFAULT '',
    old_pdf_drive_id TEXT NOT NULL DEFAULT '',
    new_pdf_drive_id TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (submission_version_id) REFERENCES submission_versions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS review_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL,
    submission_id INTEGER,
    submission_version_id INTEGER,
    source TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    detail TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    drive_file_id TEXT NOT NULL DEFAULT '',
    resolved INTEGER NOT NULL DEFAULT 0,
    resolved_by TEXT NOT NULL DEFAULT '',
    resolved_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (batch_id) REFERENCES batches(id)
);

CREATE TABLE IF NOT EXISTS instant_trigger_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL,
    submission_version_id INTEGER NOT NULL,
    trigger_type TEXT NOT NULL,
    status TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    input_digest_sha256 TEXT NOT NULL DEFAULT '',
    rubric_version INTEGER NOT NULL DEFAULT 1,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    finished_at TEXT,
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    FOREIGN KEY (submission_version_id) REFERENCES submission_versions(id)
);

CREATE TABLE IF NOT EXISTS system_runtime_config (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


DEFAULT_CURRICULUM = [
    # Toán Khối 6 - Kết nối tri thức (chứa "Bài 1" ở nhiều chương khác nhau để kiểm thử phân biệt chặt)
    ("Toán", "Toan", "6", "Kết nối tri thức", 1, "Chuong_01", "Chương I. Tập hợp các số tự nhiên", 1, "Bai_01", "Bài 1. Tập hợp"),
    ("Toán", "Toan", "6", "Kết nối tri thức", 1, "Chuong_01", "Chương I. Tập hợp các số tự nhiên", 2, "Bai_02", "Bài 2. Cách ghi số tự nhiên"),
    ("Toán", "Toan", "6", "Kết nối tri thức", 2, "Chuong_02", "Chương II. Tính chia hết trong tập hợp các số tự nhiên", 1, "Bai_01", "Bài 1. Quan hệ chia hết và tính chất"),
    ("Toán", "Toan", "6", "Kết nối tri thức", 2, "Chuong_02", "Chương II. Tính chia hết trong tập hợp các số tự nhiên", 2, "Bai_02", "Bài 2. Dấu hiệu chia hết"),
    ("Toán", "Toan", "6", "Kết nối tri thức", 3, "Chuong_03", "Chương III. Số nguyên", 1, "Bai_01", "Bài 1. Tập hợp các số nguyên"),
    ("Toán", "Toan", "6", "Kết nối tri thức", 3, "Chuong_03", "Chương III. Số nguyên", 2, "Bai_02", "Bài 2. Phép cộng và phép trừ số nguyên"),
    # Toán Khối 9 - Kết nối tri thức
    ("Toán", "Toan", "9", "Kết nối tri thức", 1, "Chuong_01", "Chương I. Phương trình và hệ hai phương trình bậc nhất hai ẩn", 1, "Bai_01", "Bài 1. Khái niệm phương trình và hệ hai phương trình bậc nhất hai ẩn"),
    ("Toán", "Toan", "9", "Kết nối tri thức", 1, "Chuong_01", "Chương I. Phương trình và hệ hai phương trình bậc nhất hai ẩn", 2, "Bai_02", "Bài 2. Giải hệ hai phương trình bậc nhất hai ẩn"),
    ("Toán", "Toan", "9", "Kết nối tri thức", 2, "Chuong_02", "Chương II. Phương trình và bất phương trình bậc nhất một ẩn", 1, "Bai_01", "Bài 1. Phương trình quy về phương trình bậc nhất một ẩn"),
    ("Toán", "Toan", "9", "Kết nối tri thức", 3, "Chuong_03", "Chương III. Căn bậc hai và căn bậc ba", 1, "Bai_01", "Bài 1. Căn bậc hai và căn thức bậc hai"),
    ("Toán", "Toan", "9", "Kết nối tri thức", 99, "On_tap_CKI", "Ôn tập & Kiểm tra Cuối kỳ I", 1, "De_CKI", "Đề kiểm tra Cuối học kỳ I"),
]


class DatabaseManager:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self, settings: Settings) -> None:
        now = now_vn_iso()
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            # Khởi tạo tài khoản Giáo viên thử nghiệm nếu chưa có
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ?",
                (settings.pilot_teacher_username,),
            ).fetchone()
            if not existing:
                conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, full_name, created_at)
                    VALUES (?, ?, 'TEACHER', ?, ?)
                    """,
                    (
                        settings.pilot_teacher_username,
                        hash_password(settings.pilot_teacher_password),
                        settings.pilot_teacher_name,
                        now,
                    ),
                )

            # Khởi tạo danh mục chương/bài mẫu đã duyệt
            for item in DEFAULT_CURRICULUM:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO curriculum_catalog (
                        subject, subject_slug, grade, book_source,
                        chapter_no, chapter_code, chapter_title,
                        lesson_no, lesson_code, lesson_title, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*item, now),
                )

            # Lưu cấu hình mặc định của cổng chấm tức thì và Drive folder thử nghiệm
            default_runtime = {
                "google_drive_root_folder_id": settings.google_drive_root_folder_id,
                "pilot_root_folder_name": settings.pilot_root_folder_name,
                "pilot_only_guard": settings.pilot_only_guard,
                "drive_mode": settings.drive_mode,
                "instant_trigger_on_submit": settings.instant_trigger_on_submit,
                "instant_webhook_url": settings.instant_webhook_url,
                "instant_ai_grading_enabled": settings.instant_ai_grading_enabled,
                "instant_ai_provider": settings.instant_ai_provider,
                "gemini_grader_account_hint": settings.gemini_grader_account_hint,
                "ai_daily_token_budget": settings.ai_daily_token_budget,
            }
            for k, v in default_runtime.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO system_runtime_config (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
