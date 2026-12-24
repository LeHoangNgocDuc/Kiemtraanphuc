from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from .catalog_tree import (
    CATALOG_DATA_START_ROW,
    CATALOG_SPREADSHEET_ID,
    CATALOG_TAB,
    ROOT_FOLDER_ID,
    TERM_LABELS,
    CatalogMemoryCache,
    build_catalog_analysis,
    extract_drive_id_from_url,
    fetch_catalog_from_google_sheets,
    norm_key,
    parse_catalog_csv,
    parse_sheet_rows_to_records,
)
from .config import Settings, VN_TZ, now_vn, now_vn_iso
from .database import DatabaseManager
from .security import generate_session_token, sha256_text, verify_password

V2_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS v2_catalog_rows (
    folder_id TEXT PRIMARY KEY,
    parent_id TEXT NOT NULL DEFAULT '',
    grade TEXT NOT NULL DEFAULT '',
    class_id TEXT NOT NULL DEFAULT '',
    class_raw TEXT NOT NULL DEFAULT '',
    folder_name TEXT NOT NULL DEFAULT '',
    drive_url TEXT NOT NULL DEFAULT '',
    school_year_raw TEXT NOT NULL DEFAULT '',
    school_year TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT '',
    phan_loai TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_classes (
    class_id TEXT PRIMARY KEY,
    grade TEXT NOT NULL,
    school_year TEXT NOT NULL DEFAULT 'Năm học 2026–2027',
    has_roster INTEGER NOT NULL DEFAULT 0,
    allow_self_register INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_students (
    owner_id TEXT PRIMARY KEY,
    class_id TEXT NOT NULL,
    grade TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    profile_type TEXT NOT NULL CHECK (profile_type IN ('OFFICIAL', 'TEMP')),
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    pin_hash TEXT NOT NULL DEFAULT '',
    pin_salt TEXT NOT NULL DEFAULT '',
    must_change_pin INTEGER NOT NULL DEFAULT 0,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT NOT NULL DEFAULT '',
    recovery_hash TEXT NOT NULL DEFAULT '',
    recovery_salt TEXT NOT NULL DEFAULT '',
    trusted_devices_json TEXT NOT NULL DEFAULT '[]',
    linked_to_owner_id TEXT NOT NULL DEFAULT '',
    note_masked TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_v2_students_cls_name ON v2_students(class_id, normalized_name);

CREATE TABLE IF NOT EXISTS v2_batches (
    batch_id TEXT PRIMARY KEY,
    folder_id TEXT UNIQUE NOT NULL,
    wrapper_folder_id TEXT NOT NULL DEFAULT '',
    parent_id TEXT NOT NULL DEFAULT '',
    grade TEXT NOT NULL,
    class_id TEXT NOT NULL,
    school_year TEXT NOT NULL DEFAULT 'Năm học 2026–2027',
    category TEXT NOT NULL DEFAULT 'DK',
    term TEXT NOT NULL DEFAULT 'CKI',
    round_no INTEGER NOT NULL DEFAULT 1,
    exam_code TEXT NOT NULL DEFAULT '',
    raw_folder_name TEXT NOT NULL DEFAULT '',
    display_title TEXT NOT NULL,
    drive_url TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    exam_file_id TEXT NOT NULL DEFAULT '',
    exam_file_name TEXT NOT NULL DEFAULT '',
    exam_file_revision TEXT NOT NULL DEFAULT '',
    has_combined_answer INTEGER NOT NULL DEFAULT 0,
    exam_release_confirmed INTEGER NOT NULL DEFAULT 1,
    input_folder_id TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'DRAFT',
    open_at TEXT NOT NULL DEFAULT '',
    due_at TEXT NOT NULL DEFAULT '',
    allow_resubmit INTEGER NOT NULL DEFAULT 1,
    allow_download INTEGER NOT NULL DEFAULT 1,
    require_teacher_publish INTEGER NOT NULL DEFAULT 0,
    max_score REAL NOT NULL DEFAULT 10.0,
    is_ambiguous INTEGER NOT NULL DEFAULT 0,
    moved_warning_pending INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_submissions (
    submission_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    class_id TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    review_round INTEGER NOT NULL DEFAULT 0,
    input_file_id TEXT NOT NULL DEFAULT '',
    file_name TEXT NOT NULL DEFAULT '',
    storage_path TEXT NOT NULL DEFAULT '',
    page_count INTEGER NOT NULL DEFAULT 1,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    receipt TEXT NOT NULL,
    client_session_id TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'SUBMITTED',
    submitted_at TEXT NOT NULL,
    UNIQUE(owner_id, client_session_id)
);

CREATE INDEX IF NOT EXISTS idx_v2_subs_owner ON v2_submissions(owner_id);
CREATE INDEX IF NOT EXISTS idx_v2_subs_batch ON v2_submissions(batch_id);

CREATE TABLE IF NOT EXISTS v2_upload_pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_session_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    page_index INTEGER NOT NULL,
    temp_path TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'image/jpeg',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(owner_id, client_session_id, page_index)
);

CREATE TABLE IF NOT EXISTS v2_kq_nguon (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id TEXT NOT NULL,
    student_id TEXT NOT NULL DEFAULT '',
    batch_id TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    review_round INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    score_raw TEXT NOT NULL DEFAULT '',
    score_num REAL,
    max_score REAL NOT NULL DEFAULT 10.0,
    result_file_id TEXT NOT NULL DEFAULT '',
    graded_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'REVIEW',
    needs_review INTEGER NOT NULL DEFAULT 0,
    raw_ref TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL,
    UNIQUE(submission_id, batch_id, version_no, review_round, source)
);

CREATE TABLE IF NOT EXISTS v2_cong_bo (
    publication_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    version_no INTEGER NOT NULL DEFAULT 1,
    review_round INTEGER NOT NULL DEFAULT 0,
    score REAL NOT NULL,
    max_score REAL NOT NULL DEFAULT 10.0,
    chosen_file_id TEXT NOT NULL DEFAULT '',
    chosen_source TEXT NOT NULL DEFAULT '',
    alt_file_id TEXT NOT NULL DEFAULT '',
    alt_source TEXT NOT NULL DEFAULT '',
    teacher_comment TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    published_by TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'PUBLISHED',
    is_latest INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS v2_cham_lai (
    request_id TEXT PRIMARY KEY,
    publication_id TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    review_round INTEGER NOT NULL DEFAULT 1,
    question TEXT NOT NULL DEFAULT '',
    page TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    old_score TEXT NOT NULL DEFAULT '',
    new_score TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING',
    teacher_reply TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_can_xu_ly (
    alert_id TEXT PRIMARY KEY,
    alert_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    batch_id TEXT NOT NULL DEFAULT '',
    submission_id TEXT NOT NULL DEFAULT '',
    version_no INTEGER NOT NULL DEFAULT 1,
    review_round INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL,
    source_refs TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'OPEN',
    resolution_note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_nhat_ky (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS v2_cau_hinh (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS v2_sessions (
    token_hash TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('STUDENT', 'TEACHER')),
    owner_id TEXT NOT NULL,
    class_id TEXT NOT NULL DEFAULT '',
    grade TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    profile_type TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0
);
"""

V2_TEACHER_COOKIE = "anphuc_v2_teacher_sid"
V2_STUDENT_COOKIE = "anphuc_v2_student_sid"
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _rand_code(prefix: str, length: int = 8) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    body = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix}{body}"


def _hash_pin(secret_val: str, salt: str, pepper: str) -> str:
    return hashlib.sha256(f"{salt}|{pepper}|{secret_val}".encode("utf-8")).hexdigest()


def _parse_score(raw: Any) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "":
        return None
    s = re.sub(r"\s+", "", s).replace(",", ".")
    if not re.match(r"^-?\d+(?:\.\d+)?$", s):
        return None
    return float(s)


def _scores_equal(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) < 1e-6


def _log_audit(conn: sqlite3.Connection, role: str, actor_id: str, action: str, target_id: str = "", detail: str = "") -> None:
    conn.execute(
        "INSERT INTO v2_nhat_ky(ts, actor_role, actor_id, action, target_id, detail) VALUES(?,?,?,?,?,?)",
        (now_vn_iso(), role, actor_id, action, target_id, str(detail)[:500]),
    )


def _get_config(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM v2_cau_hinh WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def _set_config(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO v2_cau_hinh(key, value, updated_at) VALUES(?,?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """,
        (key, str(value), now_vn_iso()),
    )


def _ensure_alert(
    conn: sqlite3.Connection,
    alert_type: str,
    target_id: str,
    reason: str,
    source_refs: str = "",
    batch_id: str = "",
    submission_id: str = "",
    version_no: int = 1,
    review_round: int = 0,
    payload: dict[str, Any] | None = None,
) -> int:
    exists = conn.execute(
        """
        SELECT alert_id FROM v2_can_xu_ly
        WHERE alert_type=? AND target_id=? AND version_no=? AND review_round=? AND reason=? AND status='OPEN'
        """,
        (alert_type, target_id, version_no, review_round, reason),
    ).fetchone()
    if exists:
        return 0
    conn.execute(
        """
        INSERT INTO v2_can_xu_ly(
            alert_id, alert_type, target_id, batch_id, submission_id, version_no, review_round,
            reason, source_refs, payload_json, status, resolution_note, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,'OPEN','',?)
        """,
        (
            _rand_code("AL_", 8),
            alert_type,
            target_id,
            batch_id,
            submission_id,
            version_no,
            review_round,
            reason,
            source_refs,
            json.dumps(payload or {}, ensure_ascii=False),
            now_vn_iso(),
        ),
    )
    return 1


def _sync_catalog_records_into_db(
    conn: sqlite3.Connection,
    records: list[dict[str, str]],
    source_label: str,
) -> dict[str, Any]:
    """
    Đồng bộ bản ghi từ CAY_THU_MUC vào v2_catalog_rows, v2_classes, v2_batches.
    - Bảo vệ quan hệ theo FOLDER_ID: đổi tên cùng lớp -> giữ batch_id & bài nộp.
    - Di chuyển sang lớp khác -> tạo cảnh báo FOLDER_MOVED_CLASS trong v2_can_xu_ly.
    - Thư mục lồng nhau (9A) -> gộp 1 thẻ Lần 1 duy nhất.
    - Thư mục mơ hồ (6A/7A/11) -> báo giáo viên xác nhận bằng FOLDER_ID.
    """
    now = now_vn_iso()
    for rec in records:
        conn.execute(
            """
            INSERT INTO v2_catalog_rows(
                folder_id, parent_id, grade, class_id, class_raw, folder_name, drive_url,
                school_year_raw, school_year, level, phan_loai, path, status, synced_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(folder_id) DO UPDATE SET
                parent_id=excluded.parent_id,
                grade=excluded.grade,
                class_id=excluded.class_id,
                class_raw=excluded.class_raw,
                folder_name=excluded.folder_name,
                drive_url=excluded.drive_url,
                school_year_raw=excluded.school_year_raw,
                school_year=excluded.school_year,
                level=excluded.level,
                phan_loai=excluded.phan_loai,
                path=excluded.path,
                status=excluded.status,
                synced_at=excluded.synced_at
            """,
            (
                rec["folder_id"],
                rec["parent_id"],
                rec["grade"],
                rec["class_id"],
                rec["class_raw"],
                rec["folder_name"],
                rec["drive_url"],
                rec["school_year_raw"],
                rec["school_year"],
                rec["level"],
                rec["phan_loai"],
                rec["path"],
                rec["status"],
                now,
            ),
        )

    confirmed_raw = _get_config(conn, "confirmed_folder_slots_json", "{}")
    try:
        confirmed_map = json.loads(confirmed_raw)
    except Exception:
        confirmed_map = {}

    all_rows = [dict(r) for r in conn.execute("SELECT * FROM v2_catalog_rows").fetchall()]
    analysis = build_catalog_analysis(all_rows, confirmed_map)

    # Cập nhật bảng LOP_HOC tự động theo danh mục (không ghi đè thiết lập has_roster/allow_self_register)
    for g in analysis["grades"]:
        for cls_id in g["classes"]:
            has_official = conn.execute(
                "SELECT 1 FROM v2_students WHERE class_id=? AND profile_type='OFFICIAL' LIMIT 1",
                (cls_id,),
            ).fetchone()
            conn.execute(
                """
                INSERT INTO v2_classes(class_id, grade, school_year, has_roster, allow_self_register, updated_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(class_id) DO UPDATE SET
                    grade=excluded.grade,
                    has_roster=CASE WHEN ? THEN 1 ELSE v2_classes.has_roster END,
                    updated_at=excluded.updated_at
                """,
                (cls_id, g["grade"], "Năm học 2026–2027", 1 if has_official else 0, 0 if has_official else 1, now, 1 if has_official else 0),
            )

    # Cập nhật DOT_THI bằng khóa ổn định FOLDER_ID
    new_batches = 0
    renamed_batches = 0
    moved_alerts = 0
    for exam in analysis["exams"]:
        fid = exam["folder_id"]
        existing = conn.execute("SELECT * FROM v2_batches WHERE folder_id=?", (fid,)).fetchone()
        if existing:
            if existing["class_id"] != exam["class_id"]:
                # Di chuyển sang lớp khác -> KHÔNG tự đổi class_id, báo giáo viên xác nhận và bảo vệ bài nộp cũ
                conn.execute(
                    "UPDATE v2_batches SET moved_warning_pending=1, raw_folder_name=?, path=?, drive_url=?, updated_at=? WHERE batch_id=?",
                    (exam["raw_folder_name"], exam["path"], exam["drive_url"], now, existing["batch_id"]),
                )
                moved_alerts += _ensure_alert(
                    conn,
                    alert_type="FOLDER_MOVED_CLASS",
                    target_id=fid,
                    batch_id=existing["batch_id"],
                    reason="THU_MUC_DI_CHUYEN_LOP",
                    source_refs=f"{existing['class_id']} -> {exam['class_id']} ({exam['raw_folder_name']})",
                    payload={"old_class": existing["class_id"], "new_class": exam["class_id"], "new_grade": exam["grade"], "folder_id": fid},
                )
            else:
                if existing["raw_folder_name"] != exam["raw_folder_name"] or existing["display_title"] != exam["display_title"]:
                    renamed_batches += 1
                conn.execute(
                    """
                    UPDATE v2_batches SET
                        wrapper_folder_id=?, parent_id=?, grade=?, school_year=?, category=?, term=?,
                        round_no=?, exam_code=?, raw_folder_name=?, display_title=?, drive_url=?, path=?,
                        is_ambiguous=?, updated_at=?
                    WHERE batch_id=?
                    """,
                    (
                        exam["wrapper_folder_id"],
                        exam["parent_id"],
                        exam["grade"],
                        exam["school_year"],
                        exam["category"],
                        exam["term"],
                        int(exam["round_no"]),
                        exam["exam_code"],
                        exam["raw_folder_name"],
                        exam["display_title"],
                        exam["drive_url"],
                        exam["path"],
                        1 if exam["is_ambiguous"] else 0,
                        now,
                        existing["batch_id"],
                    ),
                )
        else:
            code_suffix = f"_{exam['exam_code']}" if exam["exam_code"] else ""
            base_bid = f"BT_{exam['class_id']}_{exam['term']}_L{exam['round_no']}{code_suffix}".upper()
            bid = base_bid
            if conn.execute("SELECT 1 FROM v2_batches WHERE batch_id=?", (bid,)).fetchone():
                bid = f"{base_bid}_{fid[-4:].upper()}"
            conn.execute(
                """
                INSERT INTO v2_batches(
                    batch_id, folder_id, wrapper_folder_id, parent_id, grade, class_id, school_year,
                    category, term, round_no, exam_code, raw_folder_name, display_title, drive_url, path,
                    input_folder_id, state, is_ambiguous, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'DRAFT', ?, ?)
                """,
                (
                    bid,
                    fid,
                    exam["wrapper_folder_id"],
                    exam["parent_id"],
                    exam["grade"],
                    exam["class_id"],
                    exam["school_year"],
                    exam["category"],
                    exam["term"],
                    int(exam["round_no"]),
                    exam["exam_code"],
                    exam["raw_folder_name"],
                    exam["display_title"],
                    exam["drive_url"],
                    exam["path"],
                    fid,
                    1 if exam["is_ambiguous"] else 0,
                    now,
                ),
            )
            new_batches += 1

    amb_count = 0
    for amb in analysis["ambiguous_alerts"]:
        amb_count += _ensure_alert(
            conn,
            alert_type="AMBIGUOUS_FOLDER",
            target_id=amb["slot_key"],
            reason="THU_MUC_TRUNG_DOT_CAN_XAC_NHAN",
            source_refs=", ".join(c["raw_folder_name"] for c in amb["candidates"]),
            payload=amb,
        )

    _set_config(conn, "last_catalog_sync_at", now)
    _set_config(conn, "last_catalog_source", source_label)
    _log_audit(conn, "SYSTEM", source_label, "SYNC_CATALOG", CATALOG_SPREADSHEET_ID, f"rows={len(records)},new={new_batches},renamed={renamed_batches},moved={moved_alerts}")

    return {
        "source": source_label,
        "synced_at": now,
        "total_rows": analysis["total_rows"],
        "visible_rows": analysis["visible_rows"],
        "hidden_rows_filtered": analysis["hidden_rows_filtered"],
        "grades_count": len(analysis["grades"]),
        "classes_count": len(analysis["classes"]),
        "exams_count": len(analysis["exams"]),
        "new_batches": new_batches,
        "renamed_batches": renamed_batches,
        "moved_alerts": moved_alerts,
        "ambiguous_alerts": amb_count,
        "collapsed_nested_pairs": analysis["collapsed_nested_pairs"],
    }


def _reconcile_v2(conn: sqlite3.Connection) -> dict[str, int]:
    """
    Đối chiếu nghiêm ngặt kết quả Gemini và Dot (Mục IX.3):
    - Chỉ đối chiếu khi cùng submission_id, version_no, review_round, max_score.
    - 8,0 == 8.0 -> công bố 1 bản hợp lệ (nếu require_teacher_publish=0).
    - Lệch điểm / lỗi / needs_review=1 -> CAN_XU_LY.
    - Chỉ 1 bên có điểm -> tiếp tục chờ (Đang chấm).
    - Không lấy trung bình, không chọn điểm cao hơn, không trả đồng thời 2 bản.
    """
    preferred = _get_config(conn, "preferred_ai_source", "GEMINI").upper()
    subs = conn.execute("SELECT * FROM v2_submissions WHERE state='SUBMITTED'").fetchall()
    published = 0
    alerts = 0
    now = now_vn_iso()

    for sub in subs:
        batch = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (sub["batch_id"],)).fetchone()
        if not batch:
            continue
        kqs = conn.execute(
            """
            SELECT * FROM v2_kq_nguon
            WHERE submission_id=? AND batch_id=? AND version_no=? AND review_round=?
            """,
            (sub["submission_id"], sub["batch_id"], sub["version_no"], sub["review_round"]),
        ).fetchall()
        if not kqs:
            continue

        by_src = {r["source"].upper(): dict(r) for r in kqs}
        srcs = list(by_src.keys())

        # Bất kỳ lỗi / REVIEW / needs_review=1 nào -> báo giáo viên (kể cả khi trùng điểm)
        has_flag = any(
            by_src[s]["status"].upper() != "FINAL" or int(by_src[s]["needs_review"]) == 1
            for s in srcs
        )
        if has_flag:
            refs = "; ".join(f"{s}:{by_src[s]['score_raw']}({by_src[s]['status']})" for s in srcs)
            alerts += _ensure_alert(
                conn, "AI_RECONCILE", sub["submission_id"], "KET_QUA_LOI_HOAC_CAN_XEM", refs,
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=sub["review_round"],
                payload={"sources": by_src},
            )
            continue

        if len(srcs) < 2:
            continue  # Mới 1/2 kết quả -> tiếp tục chờ

        s1, s2 = by_src[srcs[0]], by_src[srcs[1]]
        n1, n2 = s1["score_num"], s2["score_num"]
        m1, m2 = float(s1["max_score"]), float(s2["max_score"])
        refs = f"{s1['source']}:{s1['score_raw']} | {s2['source']}:{s2['score_raw']}"

        if n1 is None or n2 is None:
            alerts += _ensure_alert(
                conn, "AI_RECONCILE", sub["submission_id"], "DIEM_TRONG_HOAC_LOI_DINH_DANG", refs,
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=sub["review_round"],
                payload={"sources": by_src},
            )
            continue

        if not _scores_equal(m1, m2):
            alerts += _ensure_alert(
                conn, "AI_RECONCILE", sub["submission_id"], "KHAC_THANG_DIEM", f"/{m1} vs /{m2}",
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=sub["review_round"],
                payload={"sources": by_src},
            )
            continue

        if not _scores_equal(n1, n2):
            alerts += _ensure_alert(
                conn, "AI_RECONCILE", sub["submission_id"], "LECH_DIEM_2_NGUON", refs,
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=sub["review_round"],
                payload={"sources": by_src},
            )
            continue

        existing_pub = conn.execute(
            """
            SELECT publication_id FROM v2_cong_bo
            WHERE submission_id=? AND version_no=? AND review_round=?
            """,
            (sub["submission_id"], sub["version_no"], sub["review_round"]),
        ).fetchone()
        if existing_pub:
            continue

        if int(batch["require_teacher_publish"]) == 1 or int(sub["review_round"]) > 0:
            alerts += _ensure_alert(
                conn, "AI_RECONCILE", sub["submission_id"], "KHOP_2_2_CHO_GV_DUYET", refs,
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=sub["review_round"],
                payload={"sources": by_src},
            )
            continue

        chosen = by_src.get(preferred, s1)
        alt = s2 if chosen["source"] == s1["source"] else s1
        pub_id = _rand_code("PUB_", 8)
        conn.execute("UPDATE v2_cong_bo SET is_latest=0 WHERE submission_id=?", (sub["submission_id"],))
        conn.execute(
            """
            INSERT INTO v2_cong_bo(
                publication_id, submission_id, owner_id, batch_id, version_no, review_round,
                score, max_score, chosen_file_id, chosen_source, alt_file_id, alt_source,
                teacher_comment, published_at, published_by, state, is_latest
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'PUBLISHED',1)
            """,
            (
                pub_id, sub["submission_id"], sub["owner_id"], sub["batch_id"],
                sub["version_no"], sub["review_round"], n1, m1,
                chosen["result_file_id"], chosen["source"], alt["result_file_id"], alt["source"],
                "", now, "AUTO_MATCH_2_2",
            ),
        )
        published += 1

    return {"published": published, "alerts": alerts}


# =============================================================================
# PYDANTIC PAYLOADS
# =============================================================================
class V2StudentLoginPayload(BaseModel):
    class_id: str
    full_name: str
    pin: str
    device_id: str = ""
    remember_device: bool = True


class V2TempProfilePayload(BaseModel):
    class_id: str
    full_name: str
    device_id: str = ""


class V2RecoverPayload(BaseModel):
    recovery_code: str
    device_id: str = ""


class V2TeacherLoginPayload(BaseModel):
    username: str = ""
    password: str


class V2FinalizeSubPayload(BaseModel):
    batch_id: str
    client_session_id: str
    page_count: int = Field(default=1, ge=1, le=50)
    merged_pdf_base64: str = ""


class V2ReviewPayload(BaseModel):
    publication_id: str
    question: str = ""
    page: str = ""
    content: str = ""
    reason: str


class V2BatchUpdatePayload(BaseModel):
    state: str | None = None
    display_title: str | None = None
    open_at: str | None = None
    due_at: str | None = None
    allow_resubmit: bool | None = None
    allow_download: bool | None = None
    require_teacher_publish: bool | None = None
    exam_release_confirmed: bool | None = None
    exam_file_id: str | None = None
    exam_file_name: str | None = None


class V2AiResultPayload(BaseModel):
    submission_id: str
    student_id: str = ""
    batch_id: str
    version_no: int = 1
    review_round: int = 0
    source: str
    score: str | float | None = ""
    max_score: float = 10.0
    result_file_id: str = ""
    graded_at: str = ""
    status: str = "FINAL"
    needs_review: bool = False


class V2PublishDecisionPayload(BaseModel):
    submission_id: str
    version_no: int = 1
    review_round: int = 0
    score: str | float
    max_score: float = 10.0
    chosen_file_id: str = ""
    chosen_source: str = "TEACHER"
    teacher_comment: str = ""
    resolution_note: str = ""


class V2LinkTempPayload(BaseModel):
    temp_owner_id: str
    official_owner_id: str


class V2ConfirmFolderPayload(BaseModel):
    slot_key: str
    folder_id: str


class V2ConfirmMovePayload(BaseModel):
    alert_id: str
    accept_move: bool = True


class V2ClassConfigPayload(BaseModel):
    has_roster: bool | None = None
    allow_self_register: bool | None = None


class V2ReplyReviewPayload(BaseModel):
    status: str = "DONE"
    teacher_reply: str = ""
    new_score: str | float | None = None


class V2AddStudentPayload(BaseModel):
    class_id: str
    display_name: str
    phone_or_pin: str = ""
    note: str = ""


class V2SyncConfigPayload(BaseModel):
    gas_backend_url: str = ""
    catalog_csv_url: str = ""


def create_v2_router(db: DatabaseManager, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v2", tags=["An Phuc V2.0"])
    cache = CatalogMemoryCache(ttl_sec=60.0)
    pepper = settings.secret_key

    with db.connect() as conn:
        conn.executescript(V2_SCHEMA_SQL)
        # Ghi cấu hình mặc định
        _set_config(conn, "root_folder_id", _get_config(conn, "root_folder_id", ROOT_FOLDER_ID))
        _set_config(conn, "catalog_spreadsheet_id", _get_config(conn, "catalog_spreadsheet_id", CATALOG_SPREADSHEET_ID))
        _set_config(conn, "catalog_tab", _get_config(conn, "catalog_tab", CATALOG_TAB))
        conn.commit()

    def _sign_token(self_payload: dict[str, Any]) -> str:
        raw_b = json.dumps(self_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw_b).decode("ascii").rstrip("=")
        import hmac
        sig = hmac.new(pepper.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"v2.{b64}.{sig}"

    def _verify_signed_token(token: str) -> dict[str, Any] | None:
        if not token or not token.startswith("v2."):
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        _, b64, sig = parts
        import hmac
        expected = hmac.new(pepper.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            padded = b64 + "=" * ((4 - len(b64) % 4) % 4)
            return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        except Exception:
            return None

    def _create_session(
        conn: sqlite3.Connection,
        role: str,
        owner_id: str,
        class_id: str = "",
        grade: str = "",
        display_name: str = "",
        profile_type: str = "",
        device_id: str = "",
        days: int = 7,
    ) -> str:
        expires = (now_vn() + timedelta(days=days)).isoformat(timespec="seconds")
        tok_payload = {
            "role": role,
            "owner_id": owner_id,
            "class_id": class_id,
            "grade": grade,
            "display_name": display_name,
            "profile_type": profile_type,
            "device_id": device_id,
            "expires_at": expires,
            "jti": secrets.token_hex(8),
        }
        raw_tok = _sign_token(tok_payload)
        tok_hash = sha256_text(raw_tok)
        conn.execute(
            """
            INSERT INTO v2_sessions(
                token_hash, role, owner_id, class_id, grade, display_name, profile_type,
                device_id, created_at, expires_at, revoked
            ) VALUES(?,?,?,?,?,?,?,?,?,?,0)
            """,
            (tok_hash, role, owner_id, class_id, grade, display_name, profile_type, device_id, now_vn_iso(), expires),
        )
        return raw_tok

    def _require_session(request: Request, role: str, auth_header: str | None = None) -> dict[str, Any]:
        cookie_name = V2_TEACHER_COOKIE if role == "TEACHER" else V2_STUDENT_COOKIE
        raw = ""
        if auth_header and auth_header.lower().startswith("bearer "):
            raw = auth_header[7:].strip()
        if not raw:
            raw = request.cookies.get(cookie_name) or ""
        if not raw:
            raise HTTPException(status_code=401, detail="AUTH_REQUIRED: Vui lòng đăng nhập lại.")

        signed = _verify_signed_token(raw)
        if signed is not None:
            if signed.get("expires_at", "") < now_vn_iso():
                raise HTTPException(status_code=401, detail="AUTH_EXPIRED: Phiên đăng nhập đã hết hạn.")
            if signed.get("role") != role:
                raise HTTPException(status_code=403, detail="FORBIDDEN: Không có quyền truy cập.")
            # Kiểm tra nếu phiên đã bị thu hồi chủ động trong DB hiện tại
            tok_hash = sha256_text(raw)
            with db.connect() as conn:
                row = conn.execute("SELECT revoked FROM v2_sessions WHERE token_hash=?", (tok_hash,)).fetchone()
            if row and int(row["revoked"]) == 1:
                raise HTTPException(status_code=401, detail="AUTH_REVOKED: Phiên đăng nhập đã bị thu hồi.")
            return signed

        tok_hash = sha256_text(raw)
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM v2_sessions WHERE token_hash=?", (tok_hash,)).fetchone()
        if not row or int(row["revoked"]) == 1:
            raise HTTPException(status_code=401, detail="AUTH_REVOKED: Phiên đăng nhập đã hết hiệu lực.")
        if row["expires_at"] < now_vn_iso():
            raise HTTPException(status_code=401, detail="AUTH_EXPIRED: Phiên đăng nhập đã hết hạn.")
        if row["role"] != role:
            raise HTTPException(status_code=403, detail="FORBIDDEN: Không có quyền truy cập.")
        return dict(row)

    def _get_cached_catalog(force: bool = False) -> dict[str, Any]:
        if not force:
            hit = cache.get()
            if hit is not None:
                return hit

        with db.connect() as conn:
            row_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM v2_catalog_rows").fetchone()["cnt"]
            last_attempt_str = _get_config(conn, "last_auto_sync_attempt_ts", "0")
            try:
                last_attempt_ts = float(last_attempt_str)
            except ValueError:
                last_attempt_ts = 0.0

        import time as _time
        # Tự động thử đồng bộ 1 lần từ nguồn thật (Sheets API / GAS Bridge / CSV export) nếu bảng rỗng (giãn cách >= 60s)
        if row_cnt == 0 and (_time.time() - last_attempt_ts >= 60.0):
            with db.connect() as conn:
                _set_config(conn, "last_auto_sync_attempt_ts", str(_time.time()))
                conn.commit()
            try:
                fetched, src = fetch_catalog_from_google_sheets(settings)
                with db.connect() as conn:
                    _sync_catalog_records_into_db(conn, fetched, src)
                    _set_config(conn, "last_sync_error", "")
                    conn.commit()
            except Exception as exc:
                with db.connect() as conn:
                    _set_config(conn, "last_sync_error", str(exc)[:600])
                    conn.commit()

        with db.connect() as conn:
            confirmed_raw = _get_config(conn, "confirmed_folder_slots_json", "{}")
            try:
                confirmed_map = json.loads(confirmed_raw)
            except Exception:
                confirmed_map = {}
            rows = [dict(r) for r in conn.execute("SELECT * FROM v2_catalog_rows").fetchall()]
            cls_rows = {r["class_id"]: dict(r) for r in conn.execute("SELECT * FROM v2_classes").fetchall()}
            last_sync = _get_config(conn, "last_catalog_sync_at", "")
            last_src = _get_config(conn, "last_catalog_source", "unconfigured")
            last_err = _get_config(conn, "last_sync_error", "")

        analysis = build_catalog_analysis(rows, confirmed_map)
        # Bổ sung cờ has_roster / allow_self_register từ v2_classes (tuyệt đối KHÔNG trả tên hay SĐT)
        for g in analysis["grades"]:
            g["class_details"] = [
                {
                    "class_id": cid,
                    "has_roster": bool(cls_rows.get(cid, {}).get("has_roster", 0)),
                    "allow_self_register": bool(cls_rows.get(cid, {}).get("allow_self_register", 1)),
                }
                for cid in g["classes"]
            ]
        # Nếu v2_classes có lớp chưa có trong CAY_THU_MUC cũng hiển thị động
        known_classes = set(analysis["classes"])
        for cid, crow in cls_rows.items():
            if cid not in known_classes:
                gval = crow["grade"]
                g_entry = next((x for x in analysis["grades"] if x["grade"] == gval), None)
                if not g_entry:
                    g_entry = {"grade": gval, "label": f"Khối {gval}", "classes": [], "class_details": []}
                    analysis["grades"].append(g_entry)
                g_entry["classes"].append(cid)
                g_entry["class_details"].append({
                    "class_id": cid,
                    "has_roster": bool(crow["has_roster"]),
                    "allow_self_register": bool(crow["allow_self_register"]),
                })
        analysis["grades"].sort(key=lambda x: int(x["grade"]) if str(x["grade"]).isdigit() else 99)
        result = {
            "grades": analysis["grades"],
            "total_rows": analysis["total_rows"],
            "visible_rows": analysis["visible_rows"],
            "hidden_rows_filtered": analysis["hidden_rows_filtered"],
            "last_sync_at": last_sync,
            "last_source": last_src,
            "last_sync_error": last_err,
            "catalog_spreadsheet_id": CATALOG_SPREADSHEET_ID,
            "root_folder_id": ROOT_FOLDER_ID,
            "cache_ttl_sec": 60,
        }
        cache.set(result)
        return result

    # -------------------------------------------------------------------------
    # PUBLIC: CHỌN KHỐI -> CHỌN LỚP (KHÔNG LỘ DANH SÁCH HỌC SINH HAY SĐT)
    # -------------------------------------------------------------------------
    @router.get("/catalog/grades")
    def get_grades() -> dict[str, Any]:
        cat = _get_cached_catalog(False)
        return {
            "ok": True,
            "school_year": "Năm học 2026–2027",
            "grades": cat["grades"],
            "total_folders_indexed": cat["total_rows"],
            "last_sync_at": cat["last_sync_at"],
            "last_source": cat["last_source"],
            "last_sync_error": cat["last_sync_error"],
            "catalog_spreadsheet_id": cat["catalog_spreadsheet_id"],
            "root_folder_id": cat["root_folder_id"],
        }

    # -------------------------------------------------------------------------
    # AUTH HỌC SINH (MỤC V) + GỢI Ý TÊN CÓ DẤU / KHÔNG DẤU (CHỈ TÊN, KHÔNG SĐT/PIN)
    # -------------------------------------------------------------------------
    @router.get("/student/suggest-names")
    def student_suggest_names(class_id: str = Query(...), q: str = Query(default="")) -> dict[str, Any]:
        cls_norm = class_id.strip().upper().replace("LỚP", "").replace("LOP", "").strip()
        q_norm = norm_key(q)
        if not cls_norm or len(q_norm) < 2:
            return {"ok": True, "names": []}
        tokens = [t for t in q_norm.split(" ") if t]
        with db.connect() as conn:
            rows = conn.execute(
                """
                SELECT display_name, normalized_name FROM v2_students
                WHERE UPPER(class_id)=? AND profile_type='OFFICIAL' AND status='ACTIVE'
                """,
                (cls_norm,),
            ).fetchall()
        matched_map: dict[str, str] = {}
        for r in rows:
            nname = r["normalized_name"]
            if all(t in nname for t in tokens):
                if r["display_name"] not in matched_map:
                    matched_map[r["display_name"]] = nname
        # Ưu tiên khớp từ đầu chuỗi / từ cuối tên (tên gọi chính) rồi sắp theo bảng chữ cái
        sorted_names = sorted(
            matched_map.keys(),
            key=lambda disp: (
                0 if matched_map[disp].startswith(q_norm) else (1 if matched_map[disp].split(" ")[-1].startswith(q_norm) else 2),
                matched_map[disp],
            ),
        )[:8]
        return {"ok": True, "names": sorted_names}

    @router.post("/student/login")
    def student_login(payload: V2StudentLoginPayload, response: Response) -> dict[str, Any]:
        class_id = payload.class_id.strip().upper().replace("LỚP", "").replace("LOP", "").strip()
        full_name = payload.full_name.strip()
        pin = payload.pin.strip()  # Giữ nguyên chuỗi & số 0 đầu
        if not class_id or not full_name or not pin:
            raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ lớp, họ tên và 4 số cuối SĐT phụ huynh.")
        if not re.match(r"^\d{4,8}$", pin):
            raise HTTPException(status_code=400, detail="Mã PIN phải gồm 4–8 chữ số (giữ nguyên số 0 ở đầu).")

        nname = norm_key(full_name)
        with db.connect() as conn:
            cands = conn.execute(
                """
                SELECT * FROM v2_students
                WHERE UPPER(class_id)=? AND normalized_name=? AND profile_type='OFFICIAL' AND status='ACTIVE'
                """,
                (class_id, nname),
            ).fetchall()
            if not cands:
                raise HTTPException(status_code=401, detail="Không tìm thấy học sinh khớp trong lớp này. Em kiểm tra lại họ tên nhé.")

            matched = []
            locked = False
            now_str = now_vn_iso()
            for stu in cands:
                if stu["locked_until"] and stu["locked_until"] > now_str:
                    locked = True
                    continue
                if stu["pin_hash"] and _hash_pin(pin, stu["pin_salt"], pepper) == stu["pin_hash"]:
                    matched.append(stu)

            if not matched:
                for stu in cands:
                    att = int(stu["failed_attempts"]) + 1
                    locked_until = (now_vn() + timedelta(minutes=LOCKOUT_MINUTES)).isoformat(timespec="seconds") if att >= MAX_LOGIN_ATTEMPTS else ""
                    conn.execute(
                        "UPDATE v2_students SET failed_attempts=?, locked_until=?, updated_at=? WHERE owner_id=?",
                        (att, locked_until, now_vn_iso(), stu["owner_id"]),
                    )
                conn.commit()
                if locked:
                    raise HTTPException(status_code=429, detail="Tài khoản tạm khóa do nhập sai quá số lần. Vui lòng thử lại sau hoặc nhờ thầy mở khóa.")
                raise HTTPException(status_code=401, detail="Họ tên hoặc 4 số cuối điện thoại chưa đúng.")

            if len(matched) > 1:
                raise HTTPException(
                    status_code=409,
                    detail="Có hai học sinh trùng họ tên và trùng mã PIN. Vui lòng báo thầy cấp mã PIN riêng để phân biệt.",
                )

            stu = matched[0]
            trusted = []
            try:
                trusted = json.loads(stu["trusted_devices_json"] or "[]")
            except Exception:
                trusted = []
            if payload.device_id and payload.device_id not in trusted:
                trusted.append(payload.device_id)
                trusted = trusted[-10:]

            conn.execute(
                "UPDATE v2_students SET failed_attempts=0, locked_until='', trusted_devices_json=?, updated_at=? WHERE owner_id=?",
                (json.dumps(trusted), now_vn_iso(), stu["owner_id"]),
            )
            days = 30 if payload.remember_device else 1
            tok = _create_session(conn, "STUDENT", stu["owner_id"], stu["class_id"], stu["grade"], stu["display_name"], stu["profile_type"], payload.device_id, days=days)
            _log_audit(conn, "STUDENT", stu["owner_id"], "LOGIN_OK", stu["class_id"])
            conn.commit()

        response.set_cookie(
            key=V2_STUDENT_COOKIE, value=tok, httponly=True, samesite="lax",
            max_age=(30 if payload.remember_device else 1) * 86400,
        )
        return {
            "ok": True,
            "token": tok,
            "session": {
                "role": "STUDENT",
                "owner_id": stu["owner_id"],
                "class_id": stu["class_id"],
                "grade": stu["grade"],
                "display_name": stu["display_name"],
                "profile_type": stu["profile_type"],
                "must_change_pin": bool(stu["must_change_pin"]),
            },
        }

    @router.post("/student/register-temp")
    def student_register_temp(payload: V2TempProfilePayload, response: Response) -> dict[str, Any]:
        class_id = payload.class_id.strip().upper().replace("LỚP", "").replace("LOP", "").strip()
        full_name = payload.full_name.strip()
        if not class_id or not full_name:
            raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ lớp và họ tên.")

        with db.connect() as conn:
            cls = conn.execute("SELECT * FROM v2_classes WHERE UPPER(class_id)=?", (class_id,)).fetchone()
            # CHẶN tuyệt đối việc tự đăng ký vượt qua đăng nhập ở lớp đã có danh sách
            if cls and (int(cls["has_roster"]) == 1 or int(cls["allow_self_register"]) == 0):
                raise HTTPException(
                    status_code=403,
                    detail="Lớp này đã có danh sách học sinh chính thức. Em không thể tự đăng ký hồ sơ tạm.",
                )
            has_official = conn.execute(
                "SELECT 1 FROM v2_students WHERE UPPER(class_id)=? AND profile_type='OFFICIAL' LIMIT 1",
                (class_id,),
            ).fetchone()
            if has_official:
                raise HTTPException(
                    status_code=403,
                    detail="Lớp này đã có danh sách học sinh chính thức. Em vui lòng đăng nhập bằng 4 số cuối SĐT phụ huynh.",
                )

            grade = cls["grade"] if cls else (re.match(r"^(10|11|12|[6-9])", class_id).group(1) if re.match(r"^(10|11|12|[6-9])", class_id) else "")
            if not cls:
                conn.execute(
                    "INSERT OR IGNORE INTO v2_classes(class_id, grade, school_year, has_roster, allow_self_register, updated_at) VALUES(?,?,?,?,?,?)",
                    (class_id, grade, "Năm học 2026–2027", 0, 1, now_vn_iso()),
                )
            owner_id = _rand_code("TMP_", 8)
            recovery_code = _rand_code("KP-", 8)
            salt = secrets.token_hex(12)
            now = now_vn_iso()
            conn.execute(
                """
                INSERT INTO v2_students(
                    owner_id, class_id, grade, display_name, normalized_name, profile_type, status,
                    recovery_hash, recovery_salt, trusted_devices_json, created_at, updated_at
                ) VALUES(?,?,?,?,?,'TEMP','TEMP_PENDING',?,?,?,?,?)
                """,
                (
                    owner_id, class_id, grade, full_name, norm_key(full_name),
                    _hash_pin(recovery_code, salt, pepper), salt,
                    json.dumps([payload.device_id] if payload.device_id else []),
                    now, now,
                ),
            )
            tok = _create_session(conn, "STUDENT", owner_id, class_id, grade, full_name, "TEMP", payload.device_id, days=30)
            _log_audit(conn, "STUDENT", owner_id, "TEMP_REGISTER", class_id, full_name)
            conn.commit()

        response.set_cookie(key=V2_STUDENT_COOKIE, value=tok, httponly=True, samesite="lax", max_age=30 * 86400)
        return {
            "ok": True,
            "token": tok,
            "recovery_code": recovery_code,
            "session": {
                "role": "STUDENT", "owner_id": owner_id, "class_id": class_id,
                "grade": grade, "display_name": full_name, "profile_type": "TEMP",
            },
        }

    @router.post("/student/recover")
    def student_recover(payload: V2RecoverPayload, response: Response) -> dict[str, Any]:
        code = payload.recovery_code.strip().upper()
        if not code:
            raise HTTPException(status_code=400, detail="Vui lòng nhập mã khôi phục.")
        with db.connect() as conn:
            rows = conn.execute("SELECT * FROM v2_students WHERE recovery_hash != ''").fetchall()
            found = None
            for r in rows:
                if _hash_pin(code, r["recovery_salt"], pepper) == r["recovery_hash"]:
                    found = r
                    break
            if not found:
                raise HTTPException(status_code=401, detail="Mã khôi phục không hợp lệ.")
            target_owner = found["linked_to_owner_id"] or found["owner_id"]
            stu = conn.execute("SELECT * FROM v2_students WHERE owner_id=?", (target_owner,)).fetchone() or found
            tok = _create_session(conn, "STUDENT", stu["owner_id"], stu["class_id"], stu["grade"], stu["display_name"], stu["profile_type"], payload.device_id, days=30)
            conn.commit()

        response.set_cookie(key=V2_STUDENT_COOKIE, value=tok, httponly=True, samesite="lax", max_age=30 * 86400)
        return {
            "ok": True,
            "token": tok,
            "session": {
                "role": "STUDENT", "owner_id": stu["owner_id"], "class_id": stu["class_id"],
                "grade": stu["grade"], "display_name": stu["display_name"], "profile_type": stu["profile_type"],
            },
        }

    @router.get("/student/me")
    def student_me(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        return {"ok": True, "session": sess}

    @router.post("/student/logout")
    def student_logout(request: Request, response: Response, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        raw = request.cookies.get(V2_STUDENT_COOKIE) or (authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else "")
        if raw:
            with db.connect() as conn:
                conn.execute("UPDATE v2_sessions SET revoked=1 WHERE token_hash=?", (sha256_text(raw),))
                conn.commit()
        response.delete_cookie(V2_STUDENT_COOKIE)
        return {"ok": True}

    def _build_student_home_data(conn: sqlite3.Connection, class_id: str, owner_id: str | None) -> dict[str, Any]:
        """Xây dựng trang chủ & cây thư mục lọc CHẶT theo lớp trên máy chủ."""
        cls_norm = class_id.strip().upper()
        batches = conn.execute(
            """
            SELECT * FROM v2_batches
            WHERE UPPER(class_id)=? AND state IN ('OPEN', 'UPCOMING', 'CLOSED') AND moved_warning_pending=0
            ORDER BY CASE WHEN category='TX' THEN 0 ELSE 1 END,
                     CASE term WHEN 'GKI' THEN 1 WHEN 'CKI' THEN 2 WHEN 'GKII' THEN 3 WHEN 'CKII' THEN 4 ELSE 9 END,
                     round_no ASC, exam_code ASC
            """,
            (cls_norm,),
        ).fetchall()

        subs_by_batch: dict[str, dict[str, Any]] = {}
        pubs_by_sub: dict[str, dict[str, Any]] = {}
        reviews_by_sub: dict[str, dict[str, Any]] = {}
        kqs_by_sub: dict[str, list[dict[str, Any]]] = {}

        if owner_id:
            for s in conn.execute("SELECT * FROM v2_submissions WHERE owner_id=? ORDER BY version_no ASC", (owner_id,)).fetchall():
                subs_by_batch[s["batch_id"]] = dict(s)
                kqs_by_sub[s["submission_id"]] = [
                    dict(k) for k in conn.execute(
                        "SELECT * FROM v2_kq_nguon WHERE submission_id=? AND version_no=? AND review_round=?",
                        (s["submission_id"], s["version_no"], s["review_round"]),
                    ).fetchall()
                ]
            for p in conn.execute("SELECT * FROM v2_cong_bo WHERE owner_id=? AND is_latest=1 AND state='PUBLISHED'", (owner_id,)).fetchall():
                pubs_by_sub[p["submission_id"]] = dict(p)
            for rv in conn.execute("SELECT * FROM v2_cham_lai WHERE owner_id=? ORDER BY created_at DESC", (owner_id,)).fetchall():
                if rv["submission_id"] not in reviews_by_sub:
                    reviews_by_sub[rv["submission_id"]] = dict(rv)

        pending_exams: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        tree_tx: list[dict[str, Any]] = []
        tree_dk: dict[str, list[dict[str, Any]]] = {}

        for b in batches:
            if int(b["has_combined_answer"]) == 1 and int(b["exam_release_confirmed"]) == 0:
                continue  # Chặn tệp gộp đề + đáp án chưa được GV xác nhận
            sub = subs_by_batch.get(b["batch_id"])
            status_code = "UPCOMING" if b["state"] == "UPCOMING" else ("CLOSED" if b["state"] == "CLOSED" else "CHUA_NOP")
            status_label = "Sắp mở" if b["state"] == "UPCOMING" else ("Đã đóng" if b["state"] == "CLOSED" else "Chưa nộp bài")
            score = None
            pub_info = None
            review_info = None
            if sub:
                pub = pubs_by_sub.get(sub["submission_id"])
                rv = reviews_by_sub.get(sub["submission_id"])
                if rv and rv["status"] in ("PENDING", "IN_PROGRESS"):
                    status_code = "DANG_CHAM_LAI"
                    status_label = "Đang chấm lại"
                    review_info = rv
                elif pub:
                    status_code = "DA_TRA_BAI"
                    status_label = "Đã có kết quả"
                    score = pub["score"]
                    pub_info = pub
                else:
                    kqs = [k for k in kqs_by_sub.get(sub["submission_id"], []) if k["status"] == "FINAL"]
                    if len(kqs) >= 2 or any(k["status"] != "FINAL" or int(k["needs_review"]) == 1 for k in kqs_by_sub.get(sub["submission_id"], [])):
                        status_code = "DANG_CHAM"
                        status_label = "Đang đối soát"
                    elif len(kqs) == 1:
                        status_code = "DANG_CHAM"
                        status_label = "Đang chấm (1/2)"
                    else:
                        status_code = "DA_NOP"
                        status_label = "Đã nộp bài"

            item = {
                "batch_id": b["batch_id"],
                "folder_id": b["folder_id"],
                "title": b["display_title"],
                "school_year": b["school_year"],
                "class_id": b["class_id"],
                "grade": b["grade"],
                "category": b["category"],
                "term": b["term"],
                "term_label": TERM_LABELS.get(b["term"], b["term"]),
                "round_no": b["round_no"],
                "exam_code": b["exam_code"],
                "batch_state": b["state"],
                "open_at": b["open_at"],
                "due_at": b["due_at"],
                "allow_resubmit": bool(b["allow_resubmit"]),
                "allow_download": bool(b["allow_download"]),
                "has_exam_file": bool(b["exam_file_id"]),
                "exam_file_name": b["exam_file_name"],
                "status_code": status_code,
                "status_label": status_label,
                "submission": {
                    "submission_id": sub["submission_id"],
                    "version_no": sub["version_no"],
                    "review_round": sub["review_round"],
                    "page_count": sub["page_count"],
                    "receipt": sub["receipt"],
                    "submitted_at": sub["submitted_at"],
                } if sub else None,
                "result": {
                    "publication_id": pub_info["publication_id"],
                    "score": score,
                    "max_score": pub_info["max_score"],
                    "published_at": pub_info["published_at"],
                    "teacher_comment": pub_info["teacher_comment"],
                    "has_graded_file": bool(pub_info["chosen_file_id"]),
                    "allow_download": bool(b["allow_download"]),
                } if pub_info else None,
                "review": {
                    "request_id": review_info["request_id"],
                    "status": review_info["status"],
                    "reason": review_info["reason"],
                } if review_info else None,
            }

            if b["state"] == "OPEN" and not sub:
                pending_exams.append(item)
            if sub:
                results.append(item)
            if b["category"] == "TX":
                tree_tx.append(item)
            else:
                tlabel = TERM_LABELS.get(b["term"], "Khác")
                tree_dk.setdefault(tlabel, []).append(item)

        # Ưu tiên bài sắp hết hạn / mới nhất
        pending_exams.sort(key=lambda x: (x["due_at"] or "9999", -int(x["round_no"])))
        tree_groups = []
        if tree_tx:
            tree_groups.append({"group_key": "TX", "label": "Kiểm tra thường xuyên", "items": tree_tx, "has_pending": any(i["status_code"] == "CHUA_NOP" for i in tree_tx)})
        if tree_dk:
            subgroups = [
                {"term_label": lbl, "items": items, "has_pending": any(i["status_code"] == "CHUA_NOP" for i in items)}
                for lbl, items in tree_dk.items()
            ]
            tree_groups.append({"group_key": "DK", "label": "Kiểm tra định kỳ", "subgroups": subgroups, "has_pending": any(sg["has_pending"] for sg in subgroups)})

        return {
            "class_id": cls_norm,
            "pending_count": len(pending_exams),
            "pending_exams": pending_exams,
            "tree": tree_groups,
            "results": results,
            "open_exams": [x for x in (tree_tx + [i for arr in tree_dk.values() for i in arr]) if x["batch_state"] == "OPEN"],
        }

    @router.get("/student/home")
    def student_home(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        with db.connect() as conn:
            data = _build_student_home_data(conn, sess["class_id"], sess["owner_id"])
        return {
            "ok": True,
            "student": {
                "owner_id": sess["owner_id"],
                "display_name": sess["display_name"],
                "class_id": sess["class_id"],
                "grade": sess["grade"],
                "profile_type": sess["profile_type"],
            },
            **data,
        }

    @router.get("/student/exams/{batch_id}/preview-url")
    def student_exam_preview(batch_id: str, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (batch_id,)).fetchone()
        if not b or b["class_id"].upper() != sess["class_id"].upper() or b["state"] != "OPEN":
            raise HTTPException(status_code=403, detail="FORBIDDEN: Em không có quyền xem đề kiểm tra này.")
        if int(b["has_combined_answer"]) == 1 and int(b["exam_release_confirmed"]) == 0:
            raise HTTPException(status_code=403, detail="Đề này đang chờ giáo viên xác nhận ẩn đáp án.")
        if not b["exam_file_id"]:
            raise HTTPException(status_code=404, detail="Đợt kiểm tra này chưa có tệp đề PDF.")
        return {
            "ok": True,
            "exam_file_id": b["exam_file_id"],
            "exam_file_name": b["exam_file_name"] or f"De_{b['batch_id']}.pdf",
            "preview_url": f"https://drive.google.com/file/d/{b['exam_file_id']}/preview",
        }

    # -------------------------------------------------------------------------
    # NỘP BÀI TUẦN TỰ + CHỐNG TRÙNG + QUY ƯỚC TÊN TỆP (MỤC VIII)
    # -------------------------------------------------------------------------
    @router.post("/student/upload-page")
    async def student_upload_page(
        request: Request,
        batch_id: str = Form(...),
        client_session_id: str = Form(...),
        page_index: int = Form(...),
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (batch_id,)).fetchone()
            if not b or b["class_id"].upper() != sess["class_id"].upper() or b["state"] != "OPEN":
                raise HTTPException(status_code=403, detail="Đợt kiểm tra không mở cho lớp của em.")
            existing = conn.execute(
                "SELECT * FROM v2_upload_pages WHERE owner_id=? AND client_session_id=? AND page_index=?",
                (sess["owner_id"], client_session_id, page_index),
            ).fetchone()
            if existing:
                return {"ok": True, "reused": True, "page_index": page_index, "size_bytes": existing["size_bytes"]}

        raw = await file.read()
        temp_dir = settings.uploads_dir / "v2_temp" / client_session_id
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_path = temp_dir / f"P{page_index:02d}.jpg"
        temp_path.write_bytes(raw)

        with db.connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO v2_upload_pages(client_session_id, owner_id, batch_id, page_index, temp_path, mime_type, size_bytes, created_at)
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (client_session_id, sess["owner_id"], batch_id, page_index, str(temp_path), file.content_type or "image/jpeg", len(raw), now_vn_iso()),
            )
            conn.commit()
        return {"ok": True, "reused": False, "page_index": page_index, "size_bytes": len(raw)}

    @router.post("/student/finalize-submission")
    def student_finalize_submission(
        payload: V2FinalizeSubPayload,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT * FROM v2_submissions WHERE owner_id=? AND client_session_id=?",
                (sess["owner_id"], payload.client_session_id),
            ).fetchone()
            if existing:
                return {"ok": True, "duplicate_prevented": True, "submission": dict(existing)}

            b = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (payload.batch_id,)).fetchone()
            if not b or b["class_id"].upper() != sess["class_id"].upper() or b["state"] != "OPEN":
                raise HTTPException(status_code=403, detail="Đợt kiểm tra không mở hoặc không thuộc lớp của em.")

            prior = conn.execute(
                "SELECT COUNT(*) AS cnt FROM v2_submissions WHERE owner_id=? AND batch_id=?",
                (sess["owner_id"], payload.batch_id),
            ).fetchone()["cnt"]
            if prior > 0 and int(b["allow_resubmit"]) == 0:
                raise HTTPException(status_code=403, detail="Giáo viên đã khóa chức năng nộp lại cho đợt kiểm tra này.")

            ver_no = prior + 1
            sub_id = _rand_code("SUB_", 10)
            # Quy ước tên tệp: 6B_CKI_L2_HS000125_V01.pdf (KHÔNG có số điện thoại)
            safe_owner = re.sub(r"[^A-Za-z0-9]", "", sess["owner_id"])
            file_name = f"{b['class_id']}_{b['term']}_L{b['round_no']}_{safe_owner}_V{ver_no:02d}.pdf"

            out_dir = settings.local_drive_root / "v2_submissions" / b["class_id"] / b["batch_id"]
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / file_name
            size_bytes = 0
            if payload.merged_pdf_base64:
                raw_bytes = base64.b64decode(payload.merged_pdf_base64)
                out_path.write_bytes(raw_bytes)
                size_bytes = len(raw_bytes)
            else:
                pages = conn.execute(
                    "SELECT * FROM v2_upload_pages WHERE owner_id=? AND client_session_id=? ORDER BY page_index ASC",
                    (sess["owner_id"], payload.client_session_id),
                ).fetchall()
                if not pages:
                    raise HTTPException(status_code=400, detail="Chưa có trang bài làm nào được tải lên.")
                size_bytes = sum(int(p["size_bytes"]) for p in pages)
                out_path = Path(pages[0]["temp_path"]).parent

            receipt = _rand_code("BN-", 8)
            now = now_vn_iso()
            input_file_id = f"LOCAL_{sub_id}"
            conn.execute(
                """
                INSERT INTO v2_submissions(
                    submission_id, owner_id, batch_id, class_id, version_no, review_round,
                    input_file_id, file_name, storage_path, page_count, file_size_bytes,
                    receipt, client_session_id, state, submitted_at
                ) VALUES(?,?,?,?,?,0,?,?,?,?,?,?,?,'SUBMITTED',?)
                """,
                (
                    sub_id, sess["owner_id"], b["batch_id"], b["class_id"], ver_no,
                    input_file_id, file_name, str(out_path), payload.page_count, size_bytes,
                    receipt, payload.client_session_id, now,
                ),
            )
            _log_audit(conn, "STUDENT", sess["owner_id"], "SUBMIT_OK", sub_id, f"batch={b['batch_id']},file={file_name}")
            conn.commit()

        return {
            "ok": True,
            "duplicate_prevented": False,
            "submission": {
                "submission_id": sub_id,
                "owner_id": sess["owner_id"],
                "batch_id": b["batch_id"],
                "version_no": ver_no,
                "review_round": 0,
                "file_name": file_name,
                "input_file_id": input_file_id,
                "page_count": payload.page_count,
                "receipt": receipt,
                "submitted_at": now,
            },
        }

    # -------------------------------------------------------------------------
    # XEM KẾT QUẢ CÁ NHÂN & YÊU CẦU CHẤM LẠI (MỤC X, XI)
    # -------------------------------------------------------------------------
    @router.get("/student/results/{publication_id}")
    def student_view_result(
        publication_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        with db.connect() as conn:
            pub = conn.execute("SELECT * FROM v2_cong_bo WHERE publication_id=? AND state='PUBLISHED'", (publication_id,)).fetchone()
            if not pub:
                raise HTTPException(status_code=404, detail="Không tìm thấy kết quả đã công bố.")
            if pub["owner_id"] != sess["owner_id"]:
                _log_audit(conn, "STUDENT", sess["owner_id"], "CROSS_VIEW_BLOCKED", publication_id)
                raise HTTPException(status_code=403, detail="FORBIDDEN: Em không có quyền xem kết quả bài làm của học sinh khác.")
            b = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (pub["batch_id"],)).fetchone()
            sub = conn.execute("SELECT * FROM v2_submissions WHERE submission_id=?", (pub["submission_id"],)).fetchone()
        return {
            "ok": True,
            "result": {
                "publication_id": pub["publication_id"],
                "submission_id": pub["submission_id"],
                "batch_title": b["display_title"] if b else pub["batch_id"],
                "submitted_at": sub["submitted_at"] if sub else "",
                "published_at": pub["published_at"],
                "score": pub["score"],
                "max_score": pub["max_score"],
                "teacher_comment": pub["teacher_comment"],
                "chosen_file_id": pub["chosen_file_id"],
                "allow_download": bool(b["allow_download"]) if b else False,
                "preview_url": f"https://drive.google.com/file/d/{pub['chosen_file_id']}/preview" if pub["chosen_file_id"] else "",
            },
        }

    @router.post("/student/regrade-request")
    def student_regrade_request(
        payload: V2ReviewPayload,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        sess = _require_session(request, "STUDENT", authorization)
        if not payload.reason.strip():
            raise HTTPException(status_code=400, detail="Vui lòng nhập lý do yêu cầu chấm lại.")
        with db.connect() as conn:
            pub = conn.execute("SELECT * FROM v2_cong_bo WHERE publication_id=?", (payload.publication_id,)).fetchone()
            if not pub:
                raise HTTPException(status_code=404, detail="Không tìm thấy kết quả bài làm.")
            if pub["owner_id"] != sess["owner_id"]:
                raise HTTPException(status_code=403, detail="FORBIDDEN: Không thể yêu cầu chấm lại bài của người khác.")
            # Không cho phép gửi trùng khi yêu cầu trước đang xử lý
            dup = conn.execute(
                "SELECT request_id FROM v2_cham_lai WHERE submission_id=? AND status IN ('PENDING','IN_PROGRESS')",
                (pub["submission_id"],),
            ).fetchone()
            if dup:
                raise HTTPException(status_code=409, detail="Bài này đang có một yêu cầu chấm lại chờ xử lý.")
            sub = conn.execute("SELECT * FROM v2_submissions WHERE submission_id=?", (pub["submission_id"],)).fetchone()
            next_round = int(sub["review_round"]) + 1
            req_id = _rand_code("CL_", 8)
            now = now_vn_iso()
            conn.execute(
                """
                INSERT INTO v2_cham_lai(
                    request_id, publication_id, submission_id, batch_id, owner_id, review_round,
                    question, page, content, reason, old_score, new_score, status, teacher_reply, created_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?, '', 'PENDING', '', ?, ?)
                """,
                (
                    req_id, pub["publication_id"], sub["submission_id"], sub["batch_id"], sess["owner_id"],
                    next_round, payload.question.strip(), payload.page.strip(), payload.content.strip(),
                    payload.reason.strip(), str(pub["score"]), now, now,
                ),
            )
            conn.execute("UPDATE v2_submissions SET review_round=? WHERE submission_id=?", (next_round, sub["submission_id"]))
            _ensure_alert(
                conn, "REGRADE_REQUEST", req_id, "YEU_CAU_CHAM_LAI",
                f"Câu {payload.question or '—'} / Trang {payload.page or '—'}: {payload.reason}",
                batch_id=sub["batch_id"], submission_id=sub["submission_id"],
                version_no=sub["version_no"], review_round=next_round,
            )
            _log_audit(conn, "STUDENT", sess["owner_id"], "REGRADE_REQ", req_id, f"round={next_round}")
            conn.commit()
        return {"ok": True, "request_id": req_id, "review_round": next_round, "message": "Đã gửi yêu cầu chấm lại. Điểm cũ vẫn được giữ nguyên trong lúc chờ duyệt."}

    # -------------------------------------------------------------------------
    # AUTH & DASHBOARD GIÁO VIÊN (MỤC XIII)
    # -------------------------------------------------------------------------
    @router.post("/teacher/login")
    def teacher_login(payload: V2TeacherLoginPayload, response: Response) -> dict[str, Any]:
        ok = False
        if payload.password == settings.pilot_teacher_password:
            ok = True
        else:
            with db.connect() as conn:
                u = conn.execute("SELECT * FROM users WHERE username=?", (payload.username or settings.pilot_teacher_username,)).fetchone()
                if u and verify_password(payload.password, u["password_hash"]):
                    ok = True
        if not ok:
            raise HTTPException(status_code=401, detail="Mật khẩu giáo viên không đúng.")
        with db.connect() as conn:
            tok = _create_session(conn, "TEACHER", "TEACHER_ADMIN", display_name=settings.pilot_teacher_name, profile_type="TEACHER", days=3)
            _log_audit(conn, "TEACHER", "TEACHER_ADMIN", "LOGIN_OK")
            conn.commit()
        response.set_cookie(key=V2_TEACHER_COOKIE, value=tok, httponly=True, samesite="lax", max_age=3 * 86400)
        return {"ok": True, "token": tok, "teacher": {"display_name": settings.pilot_teacher_name}}

    @router.post("/teacher/logout")
    def teacher_logout(request: Request, response: Response, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        raw = request.cookies.get(V2_TEACHER_COOKIE) or (authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else "")
        if raw:
            with db.connect() as conn:
                conn.execute("UPDATE v2_sessions SET revoked=1 WHERE token_hash=?", (sha256_text(raw),))
                conn.commit()
        response.delete_cookie(V2_TEACHER_COOKIE)
        return {"ok": True}

    @router.get("/teacher/dashboard")
    def teacher_dashboard(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            classes = [dict(r) for r in conn.execute("SELECT * FROM v2_classes ORDER BY grade, class_id").fetchall()]
            students = [dict(r) for r in conn.execute("SELECT owner_id, class_id, grade, display_name, profile_type, status, must_change_pin, linked_to_owner_id, note_masked, created_at FROM v2_students ORDER BY class_id, display_name").fetchall()]
            batches = [dict(r) for r in conn.execute("SELECT * FROM v2_batches ORDER BY grade, class_id, category, term, round_no").fetchall()]
            subs = [dict(r) for r in conn.execute("SELECT * FROM v2_submissions ORDER BY submitted_at DESC").fetchall()]
            kqs = [dict(r) for r in conn.execute("SELECT * FROM v2_kq_nguon").fetchall()]
            pubs = [dict(r) for r in conn.execute("SELECT * FROM v2_cong_bo ORDER BY published_at DESC").fetchall()]
            alerts = [dict(r) for r in conn.execute("SELECT * FROM v2_can_xu_ly WHERE status='OPEN' ORDER BY updated_at DESC").fetchall()]
            reviews = [dict(r) for r in conn.execute("SELECT * FROM v2_cham_lai ORDER BY created_at DESC").fetchall()]
            last_sync_at = _get_config(conn, "last_catalog_sync_at", "")
            last_sync_src = _get_config(conn, "last_catalog_source", "chưa đồng bộ")
            last_sync_error = _get_config(conn, "last_sync_error", "")

        # Xây dựng ma trận bài nộp (gồm cả học sinh CHƯA NỘP ở đợt đang mở)
        stu_map = {s["owner_id"]: s for s in students}
        pub_map = {f"{p['submission_id']}|{p['version_no']}|{p['review_round']}": p for p in pubs if int(p["is_latest"]) == 1}
        kq_map: dict[str, dict[str, Any]] = {}
        for k in kqs:
            key = f"{k['submission_id']}|{k['version_no']}|{k['review_round']}"
            kq_map.setdefault(key, {})[k["source"].upper()] = k

        sub_rows = []
        submitted_pairs = set()
        for s in subs:
            submitted_pairs.add((s["batch_id"], s["owner_id"]))
            stu = stu_map.get(s["owner_id"], {})
            key = f"{s['submission_id']}|{s['version_no']}|{s['review_round']}"
            srcs = kq_map.get(key, {})
            pub = pub_map.get(key)
            gem = srcs.get("GEMINI")
            dot = srcs.get("DOT")
            has_mismatch = gem and dot and gem["score_num"] is not None and dot["score_num"] is not None and not _scores_equal(gem["score_num"], dot["score_num"])
            status_lbl = "Đã trả bài" if pub else ("Cần xem" if (has_mismatch or any(x["status"] != "FINAL" or int(x["needs_review"]) == 1 for x in srcs.values())) else ("Đang chấm" if srcs else "Đã nộp"))
            sub_rows.append({
                **s,
                "student_name": stu.get("display_name", s["owner_id"]),
                "gemini": gem,
                "dot": dot,
                "published": pub,
                "status_label": status_lbl,
            })

        # Đếm học sinh chưa nộp cho các đợt đang mở
        unsubmitted_rows = []
        for b in batches:
            if b["state"] != "OPEN":
                continue
            for st in students:
                if st["class_id"].upper() == b["class_id"].upper() and (b["batch_id"], st["owner_id"]) not in submitted_pairs:
                    unsubmitted_rows.append({
                        "batch_id": b["batch_id"],
                        "class_id": b["class_id"],
                        "owner_id": st["owner_id"],
                        "student_name": st["display_name"],
                        "status_label": "Chưa nộp",
                    })

        # Thống kê dung lượng theo năm học
        storage_by_year: dict[str, int] = {}
        batch_map = {b["batch_id"]: b for b in batches}
        for s in subs:
            yr = batch_map.get(s["batch_id"], {}).get("school_year", "Khác")
            storage_by_year[yr] = storage_by_year.get(yr, 0) + int(s["file_size_bytes"] or 0)

        return {
            "ok": True,
            "stats": {
                "total_classes": len(classes),
                "total_students": len(students),
                "open_batches": sum(1 for b in batches if b["state"] == "OPEN"),
                "submitted_count": len(subs),
                "unsubmitted_count": len(unsubmitted_rows),
                "pending_grading_count": sum(1 for r in sub_rows if r["status_label"] in ("Đã nộp", "Đang chấm")),
                "published_count": sum(1 for p in pubs if int(p["is_latest"]) == 1 and p["state"] == "PUBLISHED"),
                "mismatch_count": sum(1 for a in alerts if a["reason"] in ("LECH_DIEM_2_NGUON", "KET_QUA_LOI_HOAC_CAN_XEM")),
                "regrade_pending_count": sum(1 for r in reviews if r["status"] in ("PENDING", "IN_PROGRESS")),
                "last_sync_at": last_sync_at,
                "last_sync_source": last_sync_src,
                "last_sync_error": last_sync_error,
            },
            "storage_by_year_mb": {k: round(v / (1024 * 1024), 2) for k, v in storage_by_year.items()},
            "classes": classes,
            "students": students,
            "batches": batches,
            "submissions": sub_rows,
            "unsubmitted": unsubmitted_rows[:200],
            "alerts": alerts,
            "reviews": reviews,
            "config": {
                "root_folder_id": ROOT_FOLDER_ID,
                "catalog_spreadsheet_id": CATALOG_SPREADSHEET_ID,
                "catalog_tab": CATALOG_TAB,
            },
        }

    @router.post("/teacher/sync-catalog")
    def teacher_sync_catalog(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            gas_ov = _get_config(conn, "gas_backend_url", "")
            csv_ov = _get_config(conn, "catalog_csv_url", "")
        try:
            records, src = fetch_catalog_from_google_sheets(
                settings, gas_url_override=gas_ov, csv_url_override=csv_ov
            )
        except Exception as exc:
            err_msg = str(exc)
            with db.connect() as conn:
                _set_config(conn, "last_sync_error", err_msg[:600])
                conn.commit()
            cache.clear()
            raise HTTPException(
                status_code=503,
                detail=f"Chưa đọc được Google Sheet trực tiếp ({CATALOG_SPREADSHEET_ID}): {err_msg}",
            )
        with db.connect() as conn:
            res = _sync_catalog_records_into_db(conn, records, src)
            _set_config(conn, "last_sync_error", "")
            conn.commit()
        cache.clear()
        return {"ok": True, **res}

    @router.post("/teacher/sync-config")
    def teacher_sync_config(
        payload: V2SyncConfigPayload,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            if payload.gas_backend_url is not None:
                _set_config(conn, "gas_backend_url", payload.gas_backend_url.strip())
            if payload.catalog_csv_url is not None:
                _set_config(conn, "catalog_csv_url", payload.catalog_csv_url.strip())
            conn.commit()
        cache.clear()
        return teacher_sync_catalog(request, authorization)

    @router.post("/teacher/import-catalog-csv")
    async def teacher_import_catalog_csv(
        request: Request,
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        text = (await file.read()).decode("utf-8", errors="replace")
        records = parse_catalog_csv(text)
        if not records:
            raise HTTPException(status_code=400, detail="Không tìm thấy dòng thư mục hợp lệ trong tệp CSV (cần cột B..L chứa FOLDER_ID).")
        with db.connect() as conn:
            res = _sync_catalog_records_into_db(conn, records, f"csv:{file.filename}")
            _set_config(conn, "last_sync_error", "")
            conn.commit()
        cache.clear()
        return {"ok": True, **res}

    @router.post("/teacher/import-catalog-rows")
    def teacher_import_catalog_rows(
        rows: list[list[Any]],
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Đồng bộ trực tiếp mảng dòng B..L (dùng cho Dot/Apps Script đẩy vào API khi có khóa)."""
        _require_session(request, "TEACHER", authorization)
        records = parse_sheet_rows_to_records(rows)
        with db.connect() as conn:
            res = _sync_catalog_records_into_db(conn, records, "api_rows_push")
            _set_config(conn, "last_sync_error", "")
            conn.commit()
        cache.clear()
        return {"ok": True, **res}

    @router.post("/teacher/check-exam-files")
    def teacher_check_exam_files(
        request: Request,
        class_id: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        """Kiểm tra tệp đề PDF độc lập với danh mục thư mục (khi GV thêm PDF vào thư mục cũ)."""
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            q = "SELECT * FROM v2_batches" + (" WHERE UPPER(class_id)=?" if class_id else "")
            batches = conn.execute(q, (class_id.upper(),) if class_id else ()).fetchall()
        checked = 0
        updated = 0
        # Nếu có Drive credentials thật thì quét trực tiếp từng thư mục của lớp
        try:
            import os
            from google.oauth2 import service_account
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            scopes = ["https://www.googleapis.com/auth/drive.readonly"]
            creds = None
            sa_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
            if sa_json:
                creds = service_account.Credentials.from_service_account_info(json.loads(sa_json), scopes=scopes)
            elif settings.google_service_account_file.exists():
                creds = service_account.Credentials.from_service_account_file(str(settings.google_service_account_file), scopes=scopes)
            elif settings.google_oauth_token_file.exists():
                creds = Credentials.from_authorized_user_file(str(settings.google_oauth_token_file), scopes=scopes)
            if creds is None:
                raise RuntimeError("Chưa cấu hình Google Drive credentials trên Vercel.")

            drv = build("drive", "v3", credentials=creds, cache_discovery=False)
            with db.connect() as conn:
                for b in batches:
                    checked += 1
                    resp = drv.files().list(
                        q=f"'{b['folder_id']}' in parents and trashed=false and mimeType='application/pdf'",
                        fields="files(id,name,version,modifiedTime)",
                        pageSize=20,
                    ).execute()
                    files = resp.get("files", [])
                    # Bỏ qua đáp án / hướng dẫn chấm; phát hiện tệp gộp
                    valid_exams = []
                    for f in files:
                        nk = norm_key(f["name"])
                        if any(k in nk for k in ("dap an", "loi giai", "huong dan cham")):
                            if "de" in nk and ("dap an" in nk or "loi giai" in nk):
                                conn.execute("UPDATE v2_batches SET has_combined_answer=1, exam_release_confirmed=0, exam_file_id=?, exam_file_name=?, updated_at=? WHERE batch_id=?", (f["id"], f["name"], now_vn_iso(), b["batch_id"]))
                                _ensure_alert(conn, "COMBINED_EXAM_ANSWER", b["batch_id"], "TEP_GOP_DE_VA_DAP_AN", f["name"], batch_id=b["batch_id"])
                            continue
                        valid_exams.append(f)
                    if valid_exams:
                        latest = sorted(valid_exams, key=lambda x: x.get("modifiedTime", ""), reverse=True)[0]
                        rev = str(latest.get("version") or latest.get("modifiedTime") or "")
                        if latest["id"] != b["exam_file_id"] or rev != b["exam_file_revision"]:
                            conn.execute(
                                "UPDATE v2_batches SET exam_file_id=?, exam_file_name=?, exam_file_revision=?, updated_at=? WHERE batch_id=?",
                                (latest["id"], latest["name"], rev, now_vn_iso(), b["batch_id"]),
                            )
                            updated += 1
                conn.commit()
            return {"ok": True, "checked_folders": checked, "updated_exams": updated}
        except Exception as exc:
            return {"ok": False, "checked_folders": len(batches), "updated_exams": 0, "detail": f"Chưa quét được tệp PDF trên Drive: {exc}"}

    @router.patch("/teacher/batches/{batch_id}")
    def teacher_update_batch(batch_id: str, payload: V2BatchUpdatePayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM v2_batches WHERE batch_id=?", (batch_id,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt kiểm tra.")
            updates = {}
            if payload.state is not None:
                if payload.state not in ("DRAFT", "UPCOMING", "OPEN", "CLOSED", "ARCHIVED"):
                    raise HTTPException(status_code=400, detail="Trạng thái không hợp lệ.")
                updates["state"] = payload.state
            if payload.display_title is not None:
                updates["display_title"] = payload.display_title.strip()
            if payload.open_at is not None:
                updates["open_at"] = payload.open_at
            if payload.due_at is not None:
                updates["due_at"] = payload.due_at
            if payload.allow_resubmit is not None:
                updates["allow_resubmit"] = 1 if payload.allow_resubmit else 0
            if payload.allow_download is not None:
                updates["allow_download"] = 1 if payload.allow_download else 0
            if payload.require_teacher_publish is not None:
                updates["require_teacher_publish"] = 1 if payload.require_teacher_publish else 0
            if payload.exam_release_confirmed is not None:
                updates["exam_release_confirmed"] = 1 if payload.exam_release_confirmed else 0
            if payload.exam_file_id is not None:
                updates["exam_file_id"] = extract_drive_id_from_url(payload.exam_file_id) or payload.exam_file_id.strip()
            if payload.exam_file_name is not None:
                updates["exam_file_name"] = payload.exam_file_name.strip()
            if updates:
                updates["updated_at"] = now_vn_iso()
                sets = ", ".join(f"{k}=?" for k in updates)
                conn.execute(f"UPDATE v2_batches SET {sets} WHERE batch_id=?", (*updates.values(), batch_id))
                conn.commit()
        return {"ok": True}

    @router.get("/teacher/preview-student/{class_id}")
    def teacher_preview_student(class_id: str, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            data = _build_student_home_data(conn, class_id, None)
        return {"ok": True, "preview_mode": True, **data}

    @router.post("/teacher/ai-result")
    def teacher_submit_ai_result(payload: V2AiResultPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        src = payload.source.strip().upper()
        s_raw = "" if payload.score is None else str(payload.score).strip()
        s_num = _parse_score(s_raw)
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO v2_kq_nguon(
                    submission_id, student_id, batch_id, version_no, review_round, source,
                    score_raw, score_num, max_score, result_file_id, graded_at, status,
                    needs_review, raw_ref, imported_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'MANUAL_OR_BRIDGE',?)
                ON CONFLICT(submission_id, batch_id, version_no, review_round, source) DO UPDATE SET
                    score_raw=excluded.score_raw, score_num=excluded.score_num, max_score=excluded.max_score,
                    result_file_id=excluded.result_file_id, status=excluded.status,
                    needs_review=excluded.needs_review, imported_at=excluded.imported_at
                """,
                (
                    payload.submission_id.strip(), payload.student_id.strip(), payload.batch_id.strip(),
                    payload.version_no, payload.review_round, src, s_raw, s_num, payload.max_score,
                    extract_drive_id_from_url(payload.result_file_id) or payload.result_file_id.strip(),
                    payload.graded_at or now_vn_iso(), payload.status.strip().upper(),
                    1 if payload.needs_review else 0, now_vn_iso(),
                ),
            )
            rec = _reconcile_v2(conn)
            conn.commit()
        return {"ok": True, "reconcile": rec}

    @router.post("/teacher/publish-decision")
    def teacher_publish_decision(payload: V2PublishDecisionPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        score = _parse_score(payload.score)
        if score is None:
            raise HTTPException(status_code=400, detail="Điểm không hợp lệ.")
        with db.connect() as conn:
            sub = conn.execute("SELECT * FROM v2_submissions WHERE submission_id=?", (payload.submission_id,)).fetchone()
            if not sub:
                raise HTTPException(status_code=404, detail="Không tìm thấy bài nộp.")
            pub_id = _rand_code("PUB_", 8)
            now = now_vn_iso()
            conn.execute("UPDATE v2_cong_bo SET is_latest=0 WHERE submission_id=?", (sub["submission_id"],))
            conn.execute(
                """
                INSERT INTO v2_cong_bo(
                    publication_id, submission_id, owner_id, batch_id, version_no, review_round,
                    score, max_score, chosen_file_id, chosen_source, teacher_comment, published_at,
                    published_by, state, is_latest
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'PUBLISHED',1)
                """,
                (
                    pub_id, sub["submission_id"], sub["owner_id"], sub["batch_id"],
                    payload.version_no, payload.review_round, score, payload.max_score,
                    extract_drive_id_from_url(payload.chosen_file_id) or payload.chosen_file_id,
                    payload.chosen_source, payload.teacher_comment, now, "TEACHER_APPROVED",
                ),
            )
            conn.execute(
                "UPDATE v2_can_xu_ly SET status='RESOLVED', resolution_note=?, updated_at=? WHERE submission_id=? AND status='OPEN'",
                (payload.resolution_note, now, sub["submission_id"]),
            )
            # Cập nhật lịch sử điểm mới cho yêu cầu chấm lại nếu có
            conn.execute(
                "UPDATE v2_cham_lai SET new_score=?, status='DONE', updated_at=? WHERE submission_id=? AND status IN ('PENDING','IN_PROGRESS')",
                (str(score), now, sub["submission_id"]),
            )
            conn.commit()
        return {"ok": True, "publication_id": pub_id}

    @router.post("/teacher/confirm-folder-slot")
    def teacher_confirm_folder_slot(payload: V2ConfirmFolderPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            try:
                cmap = json.loads(_get_config(conn, "confirmed_folder_slots_json", "{}"))
            except Exception:
                cmap = {}
            cmap[payload.slot_key] = payload.folder_id
            _set_config(conn, "confirmed_folder_slots_json", json.dumps(cmap))
            conn.execute("UPDATE v2_can_xu_ly SET status='RESOLVED', resolution_note=?, updated_at=? WHERE alert_type='AMBIGUOUS_FOLDER' AND target_id=?", (f"Chọn {payload.folder_id}", now_vn_iso(), payload.slot_key))
            conn.commit()
        cache.clear()
        return {"ok": True}

    @router.post("/teacher/confirm-folder-move")
    def teacher_confirm_folder_move(payload: V2ConfirmMovePayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            al = conn.execute("SELECT * FROM v2_can_xu_ly WHERE alert_id=?", (payload.alert_id,)).fetchone()
            if not al:
                raise HTTPException(status_code=404, detail="Không tìm thấy cảnh báo.")
            if payload.accept_move:
                pl = json.loads(al["payload_json"] or "{}")
                conn.execute(
                    "UPDATE v2_batches SET class_id=?, grade=?, moved_warning_pending=0, updated_at=? WHERE batch_id=?",
                    (pl.get("new_class", ""), pl.get("new_grade", ""), now_vn_iso(), al["batch_id"]),
                )
            else:
                conn.execute("UPDATE v2_batches SET moved_warning_pending=0, updated_at=? WHERE batch_id=?", (now_vn_iso(), al["batch_id"]))
            conn.execute("UPDATE v2_can_xu_ly SET status='RESOLVED', updated_at=? WHERE alert_id=?", (now_vn_iso(), payload.alert_id))
            conn.commit()
        cache.clear()
        return {"ok": True}

    @router.post("/teacher/link-temp-student")
    def teacher_link_temp_student(payload: V2LinkTempPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            tmp = conn.execute("SELECT * FROM v2_students WHERE owner_id=? AND profile_type='TEMP'", (payload.temp_owner_id,)).fetchone()
            off = conn.execute("SELECT * FROM v2_students WHERE owner_id=? AND profile_type='OFFICIAL'", (payload.official_owner_id,)).fetchone()
            if not tmp or not off:
                raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ tạm hoặc chính thức.")
            # Chuyển toàn bộ bài nộp, công bố và chấm lại sang hồ sơ chính thức
            conn.execute("UPDATE v2_submissions SET owner_id=? WHERE owner_id=?", (off["owner_id"], tmp["owner_id"]))
            conn.execute("UPDATE v2_cong_bo SET owner_id=? WHERE owner_id=?", (off["owner_id"], tmp["owner_id"]))
            conn.execute("UPDATE v2_cham_lai SET owner_id=? WHERE owner_id=?", (off["owner_id"], tmp["owner_id"]))
            conn.execute("UPDATE v2_students SET linked_to_owner_id=?, status='LINKED', updated_at=? WHERE owner_id=?", (off["owner_id"], now_vn_iso(), tmp["owner_id"]))
            conn.commit()
        return {"ok": True}

    def _upsert_student_row(
        conn: sqlite3.Connection,
        cls_id: str,
        name: str,
        phone_or_pin: str,
        note: str = "",
    ) -> str:
        """Thêm 1 học sinh (nhận SĐT 9–12 số hoặc PIN 4–8 số, giữ số 0 đầu), chống trùng (lớp + tên + PIN)."""
        clean_cls = cls_id.strip().upper().replace("LỚP", "").replace("LOP", "").strip()
        clean_name = name.strip()
        if not clean_cls or not clean_name:
            return "invalid"
        digits = re.sub(r"\D", "", str(phone_or_pin or ""))
        if 9 <= len(digits) <= 12:
            pin4 = digits[-4:]
            valid_pin = True
            note_tag = "OK_SDT"
        elif 4 <= len(digits) <= 8:
            pin4 = digits
            valid_pin = True
            note_tag = "PIN_GV_CAP"
        else:
            pin4 = ""
            valid_pin = False
            note_tag = "CAN_KIEM_TRA_SDT"

        nname = norm_key(clean_name)
        existing = conn.execute(
            "SELECT owner_id, pin_hash, pin_salt FROM v2_students WHERE UPPER(class_id)=? AND normalized_name=? AND profile_type='OFFICIAL'",
            (clean_cls, nname),
        ).fetchall()
        for ex in existing:
            if not valid_pin and not ex["pin_hash"]:
                return "duplicate"
            if valid_pin and ex["pin_hash"] and _hash_pin(pin4, ex["pin_salt"], pepper) == ex["pin_hash"]:
                return "duplicate"

        oid = _rand_code("HS", 6)
        salt = secrets.token_hex(12)
        g_match = re.match(r"^(10|11|12|[6-9])", clean_cls)
        grade = g_match.group(1) if g_match else ""
        now = now_vn_iso()
        conn.execute(
            """
            INSERT INTO v2_students(
                owner_id, class_id, grade, display_name, normalized_name, profile_type, status,
                pin_hash, pin_salt, must_change_pin, note_masked, created_at, updated_at
            ) VALUES(?,?,?,?,?,'OFFICIAL',?,?,?,?,?,?,?)
            """,
            (
                oid, clean_cls, grade, clean_name, nname,
                "ACTIVE" if valid_pin else "PENDING_PHONE",
                _hash_pin(pin4, salt, pepper) if valid_pin else "", salt if valid_pin else "",
                1 if valid_pin else 0,
                f"{note_tag}" + (f" | {note.strip()[:40]}" if note.strip() else ""),
                now, now,
            ),
        )
        conn.execute(
            """
            INSERT INTO v2_classes(class_id, grade, has_roster, allow_self_register, updated_at)
            VALUES(?,?,1,0,?)
            ON CONFLICT(class_id) DO UPDATE SET has_roster=1, allow_self_register=0, updated_at=excluded.updated_at
            """,
            (clean_cls, grade, now),
        )
        return "inserted" if valid_pin else "inserted_review"

    @router.post("/teacher/students")
    def teacher_add_student(
        payload: V2AddStudentPayload,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        if not payload.class_id.strip() or not payload.display_name.strip():
            raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ lớp và họ tên học sinh.")
        with db.connect() as conn:
            res = _upsert_student_row(conn, payload.class_id, payload.display_name, payload.phone_or_pin, payload.note)
            conn.commit()
        if res == "duplicate":
            raise HTTPException(status_code=409, detail="Học sinh này (cùng lớp, họ tên và mã PIN) đã tồn tại trong danh sách.")
        cache.clear()
        return {"ok": True, "status": res, "message": "Đã thêm học sinh vào danh sách lớp." if res == "inserted" else "Đã thêm học sinh (cần kiểm tra lại SĐT/PIN)."}

    def _cell_str(x: Any) -> str:
        if x is None:
            return ""
        if isinstance(x, float) and x.is_integer():
            return str(int(x))
        return str(x).strip()

    def _extract_roster_rows(raw_grid: list[list[Any]], prefer_tat_ca: bool = False) -> list[tuple[str, str, str, str]]:
        """Tự động dò cột Lớp / Họ tên / SĐT (hoặc PIN) / Ghi chú cho mọi tệp Excel/CSV."""
        if not raw_grid:
            return []
        if prefer_tat_ca:
            out = []
            for r in raw_grid[3:]:
                vals = [_cell_str(r[i]) if i < len(r) else "" for i in range(1, 5)]
                if any(vals):
                    out.append((vals[0], vals[1], vals[2], vals[3]))
            return out

        header_idx = 0
        col_cls, col_name, col_phone, col_note = 0, 1, 2, 3
        found_hdr = False
        for idx, r in enumerate(raw_grid[:10]):
            keys = [norm_key(_cell_str(c)) for c in r]
            c_idx = next((i for i, k in enumerate(keys) if k in ("lop", "class", "class_id", "ten lop")), -1)
            n_idx = next((i for i, k in enumerate(keys) if any(w in k for w in ("ho ten", "ho va ten", "display_name", "ten hs", "hoc sinh"))), -1)
            p_idx = next((i for i, k in enumerate(keys) if any(w in k for w in ("dien thoai", "sdt", "phone", "pin", "phu huynh"))), -1)
            if c_idx != -1 and n_idx != -1:
                header_idx = idx + 1
                col_cls, col_name = c_idx, n_idx
                col_phone = p_idx if p_idx != -1 else (max(c_idx, n_idx) + 1)
                note_idx = next((i for i, k in enumerate(keys) if any(w in k for w in ("ghi chu", "note"))), -1)
                col_note = note_idx if note_idx != -1 else (col_phone + 1)
                found_hdr = True
                break

        if not found_hdr:
            header_idx = 1
        out = []
        for r in raw_grid[header_idx:]:
            c = _cell_str(r[col_cls]) if col_cls < len(r) else ""
            n = _cell_str(r[col_name]) if col_name < len(r) else ""
            p = _cell_str(r[col_phone]) if col_phone < len(r) else ""
            nt = _cell_str(r[col_note]) if col_note < len(r) else ""
            if c or n:
                out.append((c, n, p, nt))
        return out

    @router.post("/teacher/import-roster-csv")
    @router.post("/teacher/import-roster")
    async def teacher_import_roster_csv(
        request: Request,
        file: UploadFile = File(...),
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        raw_bytes = await file.read()
        fname = (file.filename or "").lower()
        parsed_rows: list[tuple[str, str, str, str]] = []

        if fname.endswith((".xlsx", ".xlsm")):
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
            tat_ca_name = next((s for s in wb.sheetnames if norm_key(s).replace("_", " ").strip() == "tat ca"), None)
            if tat_ca_name:
                ws = wb[tat_ca_name]
                grid = [list(r) for r in ws.iter_rows(min_row=1, max_col=8, values_only=True)]
                parsed_rows = _extract_roster_rows(grid, prefer_tat_ca=True)
            else:
                ws = wb.active
                grid = [list(r) for r in ws.iter_rows(min_row=1, max_col=10, values_only=True)]
                parsed_rows = _extract_roster_rows(grid, prefer_tat_ca=False)
            wb.close()
        else:
            text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
            grid = list(csv.reader(io.StringIO(text)))
            if len(grid) < 2:
                raise HTTPException(status_code=400, detail="Tệp danh sách chưa có dữ liệu.")
            parsed_rows = _extract_roster_rows(grid, prefer_tat_ca=False)

        if not parsed_rows:
            raise HTTPException(status_code=400, detail="Không tìm thấy dòng học sinh hợp lệ trong tệp.")

        inserted = 0
        skipped_dup = 0
        needs_review = 0
        with db.connect() as conn:
            for cls_id, name, phone, note in parsed_rows:
                status = _upsert_student_row(conn, cls_id, name, phone, note)
                if status == "inserted":
                    inserted += 1
                elif status == "inserted_review":
                    inserted += 1
                    needs_review += 1
                elif status == "duplicate":
                    skipped_dup += 1
            conn.commit()
        cache.clear()
        return {"ok": True, "inserted": inserted, "skipped_duplicate": skipped_dup, "needs_review": needs_review}

    @router.patch("/teacher/classes/{class_id}")
    def teacher_update_class(class_id: str, payload: V2ClassConfigPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        cid = class_id.strip().upper()
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM v2_classes WHERE class_id=?", (cid,)).fetchone()
            if not row:
                g_m = re.match(r"^(10|11|12|[6-9])", cid)
                conn.execute("INSERT INTO v2_classes(class_id, grade, has_roster, allow_self_register, updated_at) VALUES(?,?,?,?,?)", (cid, g_m.group(1) if g_m else "", int(payload.has_roster or 0), int(payload.allow_self_register if payload.allow_self_register is not None else 1), now_vn_iso()))
            else:
                hr = int(payload.has_roster) if payload.has_roster is not None else row["has_roster"]
                asr = int(payload.allow_self_register) if payload.allow_self_register is not None else row["allow_self_register"]
                conn.execute("UPDATE v2_classes SET has_roster=?, allow_self_register=?, updated_at=? WHERE class_id=?", (hr, asr, now_vn_iso(), cid))
            conn.commit()
        cache.clear()
        return {"ok": True}

    @router.post("/teacher/regrade-requests/{request_id}/reply")
    def teacher_reply_regrade(request_id: str, payload: V2ReplyReviewPayload, request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_session(request, "TEACHER", authorization)
        with db.connect() as conn:
            rv = conn.execute("SELECT * FROM v2_cham_lai WHERE request_id=?", (request_id,)).fetchone()
            if not rv:
                raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu chấm lại.")
            conn.execute(
                "UPDATE v2_cham_lai SET status=?, teacher_reply=?, new_score=COALESCE(NULLIF(?, ''), new_score), updated_at=? WHERE request_id=?",
                (payload.status, payload.teacher_reply, "" if payload.new_score is None else str(payload.new_score), now_vn_iso(), request_id),
            )
            conn.execute("UPDATE v2_can_xu_ly SET status='RESOLVED', updated_at=? WHERE alert_type='REGRADE_REQUEST' AND target_id=?", (now_vn_iso(), request_id))
            conn.commit()
        return {"ok": True}

    return router
