from __future__ import annotations

import csv
import io
import json
import mimetypes
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Any

import openpyxl
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auto_grader import grade_objective_answers
from .config import PROJECT_ROOT, Settings, load_settings, now_vn, now_vn_iso, parse_vn_datetime
from .database import DatabaseManager
from .document_analyzer import analyze_uploaded_document
from .drive_adapter import (
     BaseDriveAdapter,
    DriveAdapterError,
    LocalSandboxDriveAdapter,
    build_drive_adapter,
)
from .excel_and_import import (
    export_gradebook_excel,
    import_students_into_db,
    parse_roster_file,
    reconcile_external_grades,
)
from .image_inspector import inspect_and_prepare_page_image
from .instant_trigger import dispatch_instant_submission_triggers
from .pdf_annotator import render_graded_pdf
from .security import (
    generate_private_view_token,
    generate_receipt_code,
    generate_session_token,
     sha256_bytes,
    sha256_text,
    slugify_vn,
    verify_password,
)

TEACHER_COOKIE = "anphuc_pilot_teacher_sid"
STUDENT_COOKIE = "anphuc_pilot_student_sid"
GUEST_CLAIM_COOKIE = "anphuc_pilot_guest_claim"


class LoginPayload(BaseModel):
    username: str
    password: str


class StudentLoginPayload(BaseModel):
    login_code: str
    pin: str


class CatalogCreatePayload(BaseModel):
    subject: str = "Toán"
    grade: str
    book_source: str = "Kết nối tri thức"
    chapter_no: int
    chapter_title: str
    lesson_no: int
    lesson_title: str


class SuggestionUpdatePayload(BaseModel):
    detected_chapter: str | None = None
    detected_lesson: str | None = None
    detected_sheet_title: str | None = None
    location_label: str | None = None
    catalog_id: int | None = None


class ApproveRowItem(BaseModel):
    suggestion_id: int
    display_title: str
    assignment_type: str = Field(default="BTVN", pattern="^(BTVN|KT_ANH)$")
    class_name: str
    due_at_iso: str
    expected_pages: int = Field(default=2, ge=1, le=30)
    require_two_sided: bool = False
    allow_blank_back_confirm: bool = False
    allow_resubmit: bool = True
    allow_late: bool = True
    allow_unlisted_student: bool = False
    public_list_enabled: bool = True
    grading_mode: str = Field(default="HYBRID", pattern="^(AUTO_KEY|MANUAL_PHOTO|HYBRID)$")
    allow_student_view_source_doc: bool = True
    rubric: dict[str, Any] = Field(default_factory=dict)


class ApproveBatchPayload(BaseModel):
    document_id: int
    items: list[ApproveRowItem]


class BatchUpdatePayload(BaseModel):
    display_title: str | None = None
    due_at_iso: str | None = None
    expected_pages: int | None = None
    require_two_sided: bool | None = None
    allow_blank_back_confirm: bool | None = None
    allow_resubmit: bool | None = None
    allow_late: bool | None = None
    allow_unlisted_student: bool | None = None
    public_list_enabled: bool | None = None
    status: str | None = None
    rubric: dict[str, Any] | None = None


class InitSubmissionPayload(BaseModel):
    batch_code: str
    client_attempt_token: str
    claimed_full_name: str = ""
    claimed_class_name: str = ""


class ReorderPagesPayload(BaseModel):
    ordered_page_numbers: list[int]


class FinalizeSubmissionPayload(BaseModel):
    idempotency_key: str
    blank_back_confirmed: bool = False
    missing_page_note: str = ""
    direct_answers: dict[str, Any] = Field(default_factory=dict)


class ManualGradePayload(BaseModel):
    question_scores: dict[str, Any] = Field(default_factory=dict)
    annotations: list[dict[str, Any]] = Field(default_factory=list)
    total_score: float | None = None
    has_missing_or_unreadable_pages: bool = False
    incomplete_reason: str = ""
    review_flag: bool = False
    review_reason: str = ""
    teacher_comment: str = ""
    generate_annotated_pdf: bool = True
    mark_reconciled: bool = False
    edit_note: str = ""


class VerifyIdentityPayload(BaseModel):
    student_id: int | None = None
    confirm_unlisted_verified: bool = False


class RuntimeConfigUpdatePayload(BaseModel):
    google_drive_root_folder_id: str | None = None
    instant_trigger_on_submit: bool | None = None
    instant_webhook_url: str | None = None
    instant_ai_grading_enabled: bool | None = None
    instant_ai_provider: str | None = None
    gemini_grader_account_hint: str | None = None
    ai_daily_token_budget: int | None = None
    simulate_drive_failure: bool | None = None


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or load_settings()
    db = DatabaseManager(settings.database_path)
    db.initialize(settings)
    drive: BaseDriveAdapter = build_drive_adapter(settings)

    app = FastAPI(
        title="Web Nộp Bài & Trả Bài An Phúc (Pilot)",
        version="1.0.0-pilot",
        description="Hệ thống độc lập giao bài, nộp ảnh, chấm bài và công bố có kiểm soát cho An Phúc Education.",
    )
    app.state.settings = settings
    app.state.db = db
    app.state.drive = drive

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _get_runtime_cfg() -> dict[str, Any]:
        with db.connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM system_runtime_config").fetchall()
        out: dict[str, Any] = {}
        for r in rows:
            try:
                out[r["key"]] = json.loads(r["value_json"])
            except Exception:
                out[r["key"]] = r["value_json"]
        return out

    def _get_actor_from_cookie(request: Request, cookie_name: str, expected_type: str) -> dict[str, Any] | None:
        raw_token = request.cookies.get(cookie_name)
        if not raw_token:
            return None
        th = sha256_text(raw_token)
        now_s = now_vn_iso()
        with db.connect() as conn:
            sess = conn.execute(
                """
                SELECT actor_type, actor_id, expires_at
                FROM sessions
                WHERE token_hash = ? AND actor_type = ?
                """,
                (th, expected_type),
            ).fetchone()
            if not sess or sess["expires_at"] < now_s:
                return None
            if expected_type == "TEACHER":
                u = conn.execute(
                    "SELECT id, username, role, full_name FROM users WHERE id = ?",
                    (sess["actor_id"],),
                ).fetchone()
                return dict(u) if u else None
            stu = conn.execute(
                "SELECT id, student_code, full_name, grade, class_name, login_code FROM students WHERE id = ? AND is_active = 1",
                (sess["actor_id"],),
            ).fetchone()
            return dict(stu) if stu else None

    def require_teacher(request: Request) -> dict[str, Any]:
        teacher = _get_actor_from_cookie(request, TEACHER_COOKIE, "TEACHER")
        if not teacher:
            raise HTTPException(status_code=401, detail="Yêu cầu đăng nhập tài khoản Giáo viên.")
        return teacher

    def optional_student(request: Request) -> dict[str, Any] | None:
        return _get_actor_from_cookie(request, STUDENT_COOKIE, "STUDENT")

    def _provision_batch_drive_folders(batch_id: int) -> dict[str, Any]:
        """Tạo/đồng bộ cây thư mục Drive chuẩn cho đợt bài (idempotent retry, không tạo trùng)."""
        cfg = _get_runtime_cfg()
        root_folder_id = str(cfg.get("google_drive_root_folder_id") or settings.google_drive_root_folder_id)
        pilot_name = str(cfg.get("pilot_root_folder_name") or settings.pilot_root_folder_name)
        if settings.pilot_only_guard and not pilot_name.startswith("Studio_BTVN_Pilot"):
            raise HTTPException(
                status_code=400,
                detail="Khóa an toàn PILOT_ONLY_GUARD đang bật: thư mục gốc bắt buộc là Studio_BTVN_Pilot.",
            )

        with db.connect() as conn:
            b = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
            b_dict = dict(b)
            existing_tree = json.loads(b_dict.get("drive_folder_tree_json") or "{}")
            b_files = [
                dict(f)
                for f in conn.execute("SELECT * FROM batch_files WHERE batch_id = ?", (batch_id,)).fetchall()
            ]

        grade_folder = f"Khoi_{slugify_vn(b_dict['grade'])}"
        try:
            tree = drive.ensure_batch_folder_tree(
                pilot_root_name=pilot_name,
                subject_slug=b_dict["subject_slug"],
                grade_code=grade_folder,
                chapter_code=b_dict["chapter_code"],
                lesson_code=b_dict["lesson_code"],
                batch_code=b_dict["batch_code"],
                root_parent_id=root_folder_id,
                existing_tree=existing_tree,
            )
            de_dap_an_folder = tree["subfolders"]["01_De_va_Dap_an"]

            # Tải các tệp đề/đáp án chưa có drive_file_id lên 01_De_va_Dap_an
            with db.connect() as conn:
                for bf in b_files:
                    if not bf["drive_file_id"]:
                        p = Path(bf["local_path"])
                        if p.exists():
                            up = drive.upload_bytes(
                                parent_id=de_dap_an_folder,
                                filename=f"{bf['file_role']}_{bf['filename']}",
                                content=p.read_bytes(),
                                mime_type=bf["mime_type"],
                                overwrite_name=True,
                            )
                            conn.execute(
                                "UPDATE batch_files SET drive_file_id = ? WHERE id = ?",
                                (up.file_id, bf["id"]),
                            )

                new_status = "DANG_MO" if b_dict["status"] != "DA_DONG" else "DA_DONG"
                conn.execute(
                    """
                    UPDATE batches
                    SET drive_status = 'SAN_SANG',
                        drive_error = '',
                        drive_folder_tree_json = ?,
                        status = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (json.dumps(tree, ensure_ascii=False), new_status, now_vn_iso(), batch_id),
                )
            return {"ok": True, "drive_status": "SAN_SANG", "status": new_status, "tree": tree}
        except DriveAdapterError as exc:
            # Lưu lại phần cây thư mục đã tạo được (nếu có) và đặt trạng thái CHUA_SAN_SANG
            with db.connect() as conn:
                conn.execute(
                    """
                    UPDATE batches
                    SET drive_status = 'LOI_DRIVE',
                        drive_error = ?,
                        status = 'CHUA_SAN_SANG',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (str(exc), now_vn_iso(), batch_id),
                )
            return {
                "ok": False,
                "drive_status": "LOI_DRIVE",
                "status": "CHUA_SAN_SANG",
                "error": str(exc),
            }

    # ========================================================================
    # 1. HỆ THỐNG & XÁC THỰC PHIÊN (HttpOnly Cookie - không lưu token ở localStorage)
    # ========================================================================
    @app.get("/api/health")
    def api_health(request: Request) -> dict[str, Any]:
        teacher = _get_actor_from_cookie(request, TEACHER_COOKIE, "TEACHER")
        student = _get_actor_from_cookie(request, STUDENT_COOKIE, "STUDENT")
        cfg = _get_runtime_cfg()
        return {
            "ok": True,
            "app": "Web Nộp Bài & Trả Bài An Phúc (Pilot)",
            "server_time_vn": now_vn_iso(),
            "timezone": "Asia/Ho_Chi_Minh",
            "drive_mode": drive.mode_name,
            "pilot_root_folder": cfg.get("pilot_root_folder_name", settings.pilot_root_folder_name),
            "target_google_drive_folder_id": cfg.get(
                "google_drive_root_folder_id", settings.google_drive_root_folder_id
            ),
            "teacher": teacher,
            "student": student,
        }

    @app.post("/api/auth/teacher/login")
    def teacher_login(payload: LoginPayload, response: Response) -> dict[str, Any]:
        with db.connect() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE username = ?",
                (payload.username.strip(),),
            ).fetchone()
            if not user or not verify_password(payload.password, user["password_hash"]):
                raise HTTPException(status_code=401, detail="Sai tài khoản hoặc mật khẩu Giáo viên.")
            raw_tok = generate_session_token()
            exp = (now_vn() + timedelta(days=3)).isoformat(timespec="seconds")
            conn.execute(
                """
                INSERT INTO sessions (token_hash, actor_type, actor_id, expires_at, created_at)
                VALUES (?, 'TEACHER', ?, ?, ?)
                """,
                (sha256_text(raw_tok), user["id"], exp, now_vn_iso()),
            )
        response.set_cookie(
            key=TEACHER_COOKIE,
            value=raw_tok,
            httponly=True,
            samesite="lax",
            max_age=3 * 86400,
            path="/",
        )
        return {
            "ok": True,
            "teacher": {
                "id": user["id"],
                "username": user["username"],
                "full_name": user["full_name"],
                "role": user["role"],
            },
        }

    @app.post("/api/auth/teacher/logout")
    def teacher_logout(request: Request, response: Response) -> dict[str, Any]:
        tok = request.cookies.get(TEACHER_COOKIE)
        if tok:
            with db.connect() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (sha256_text(tok),))
        response.delete_cookie(TEACHER_COOKIE, path="/")
        return {"ok": True}

    @app.post("/api/auth/student/login")
    def student_login(payload: StudentLoginPayload, response: Response) -> dict[str, Any]:
        with db.connect() as conn:
            stu = conn.execute(
                "SELECT * FROM students WHERE LOWER(login_code) = LOWER(?) AND is_active = 1",
                (payload.login_code.strip(),),
            ).fetchone()
            if not stu or not verify_password(payload.pin, stu["pin_hash"]):
                raise HTTPException(status_code=401, detail="Sai mã đăng nhập hoặc mã PIN học sinh.")
            raw_tok = generate_session_token()
            exp = (now_vn() + timedelta(days=7)).isoformat(timespec="seconds")
            conn.execute(
                """
                INSERT INTO sessions (token_hash, actor_type, actor_id, expires_at, created_at)
                VALUES (?, 'STUDENT', ?, ?, ?)
                """,
                (sha256_text(raw_tok), stu["id"], exp, now_vn_iso()),
            )
        response.set_cookie(
            key=STUDENT_COOKIE,
            value=raw_tok,
            httponly=True,
            samesite="lax",
            max_age=7 * 86400,
            path="/",
        )
        return {
            "ok": True,
            "student": {
                "id": stu["id"],
                "student_code": stu["student_code"],
                "full_name": stu["full_name"],
                "grade": stu["grade"],
                "class_name": stu["class_name"],
                "login_code": stu["login_code"],
            },
        }

    @app.post("/api/auth/student/logout")
    def student_logout(request: Request, response: Response) -> dict[str, Any]:
        tok = request.cookies.get(STUDENT_COOKIE)
        if tok:
            with db.connect() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (sha256_text(tok),))
        response.delete_cookie(STUDENT_COOKIE, path="/")
        return {"ok": True}

    # ========================================================================
    # 2. CẤU HÌNH DRIVE & CỔNG KÍCH HOẠT CHẤM TỨC THÌ (GIÁO VIÊN)
    # ========================================================================
    @app.get("/api/teacher/system-config")
    def get_system_config(_: dict[str, Any] = Depends(require_teacher)) -> dict[str, Any]:
        cfg = _get_runtime_cfg()
        drive_health: dict[str, Any]
        try:
            drive_health = drive.check_health()
        except DriveAdapterError as exc:
            drive_health = {"ok": False, "mode": drive.mode_name, "error": str(exc)}

        today_prefix = now_vn().strftime("%Y-%m-%d")
        with db.connect() as conn:
            tok_row = conn.execute(
                "SELECT COALESCE(SUM(total_tokens), 0) AS used FROM instant_trigger_jobs WHERE created_at LIKE ?",
                (f"{today_prefix}%",),
            ).fetchone()
            recent_jobs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM instant_trigger_jobs ORDER BY id DESC LIMIT 20"
                ).fetchall()
            ]

        return {
            "config": cfg,
            "drive_health": drive_health,
            "simulate_drive_failure": getattr(drive, "simulate_failure", False),
            "tokens_used_today": int(tok_row["used"]) if tok_row else 0,
            "recent_trigger_jobs": recent_jobs,
        }

    @app.patch("/api/teacher/system-config")
    def update_system_config(
        payload: RuntimeConfigUpdatePayload,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        updates = payload.model_dump(exclude_none=True)
        if "simulate_drive_failure" in updates:
            sim_flag = bool(updates.pop("simulate_drive_failure"))
            if isinstance(drive, LocalSandboxDriveAdapter):
                drive.simulate_failure = sim_flag

        now = now_vn_iso()
        with db.connect() as conn:
            for k, v in updates.items():
                conn.execute(
                    """
                    INSERT INTO system_runtime_config (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                    """,
                    (k, json.dumps(v, ensure_ascii=False), now),
                )
        return {"ok": True, "config": _get_runtime_cfg(), "simulate_drive_failure": getattr(drive, "simulate_failure", False)}

    # ========================================================================
    # 3. DANH MỤC CHƯƠNG/BÀI & QUẢN LÝ DANH SÁCH LỚP (GIÁO VIÊN)
    # ========================================================================
    @app.get("/api/teacher/catalog")
    def list_catalog(
        subject: str | None = None,
        grade: str | None = None,
        book_source: str | None = None,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        clauses = ["1=1"]
        params: list[Any] = []
        if subject:
            clauses.append("subject_slug = ?")
            params.append(slugify_vn(subject))
        if grade:
            clauses.append("grade = ?")
            params.append(grade.strip())
        if book_source:
            clauses.append("book_source = ?")
            params.append(book_source.strip())
        with db.connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT * FROM curriculum_catalog
                    WHERE {' AND '.join(clauses)}
                    ORDER BY grade, chapter_no, lesson_no
                    """,
                    params,
                ).fetchall()
            ]
        return {"items": rows}

    @app.post("/api/teacher/catalog")
    def add_catalog_item(
        payload: CatalogCreatePayload,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        sub_slug = slugify_vn(payload.subject)
        ch_code = f"Chuong_{payload.chapter_no:02d}"
        les_code = f"Bai_{payload.lesson_no:02d}"
        now = now_vn_iso()
        with db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO curriculum_catalog (
                    subject, subject_slug, grade, book_source,
                    chapter_no, chapter_code, chapter_title,
                    lesson_no, lesson_code, lesson_title, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(subject_slug, grade, book_source, chapter_code, lesson_code)
                DO UPDATE SET chapter_title = excluded.chapter_title, lesson_title = excluded.lesson_title
                RETURNING *
                """,
                (
                    payload.subject.strip(),
                    sub_slug,
                    payload.grade.strip(),
                    payload.book_source.strip(),
                    payload.chapter_no,
                    ch_code,
                    payload.chapter_title.strip(),
                    payload.lesson_no,
                    les_code,
                    payload.lesson_title.strip(),
                    now,
                ),
            )
            item = dict(cur.fetchone())
        return {"ok": True, "item": item}

    @app.get("/api/teacher/students")
    def list_students(
        grade: str | None = None,
        class_name: str | None = None,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        clauses = ["is_active = 1"]
        params: list[Any] = []
        if grade:
            clauses.append("grade = ?")
            params.append(grade)
        if class_name:
            clauses.append("class_name = ?")
            params.append(class_name)
        with db.connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT id, student_code, full_name, grade, class_name, login_code, created_at
                    FROM students
                    WHERE {' AND '.join(clauses)}
                    ORDER BY grade, class_name, full_name, student_code
                    """,
                    params,
                ).fetchall()
            ]
        return {"students": rows}

    @app.post("/api/teacher/students/import")
    async def import_students(
        file: UploadFile = File(...),
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        raw = await file.read()
        parsed = parse_roster_file(file.filename or "roster.csv", raw)
        if not parsed:
            raise HTTPException(
                status_code=400,
                detail="Không đọc được dòng học sinh hợp lệ nào. Cần tối thiểu cột Họ tên (full_name) và Lớp (class_name).",
            )
        stats = import_students_into_db(db, parsed)
        return {"ok": True, **stats}

    # ========================================================================
    # 4. TẢI TÀI LIỆU, PHÂN TÍCH CHƯƠNG/BÀI & DUYỆT TẠO ĐỢT (MỤC 2 ĐẶC TẢ)
    # ========================================================================
    @app.post("/api/teacher/documents/upload")
    async def upload_and_analyze_document(
        subject: str = Form("Toán"),
        grade: str = Form("6"),
        book_source: str = Form("Kết nối tri thức"),
        force_new_analysis: bool = Form(False),
        file: UploadFile = File(...),
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        orig_name = file.filename or "tai_lieu.docx"
        ext = Path(orig_name).suffix.lower()
        if ext not in (".docx", ".pdf", ".txt"):
            raise HTTPException(
                status_code=400,
                detail="Chỉ chấp nhận tệp Word (.docx), PDF (.pdf) hoặc Văn bản (.txt).",
            )
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Tệp tải lên đang rỗng.")

        file_hash = sha256_bytes(raw_bytes)
        sub_slug = slugify_vn(subject)

        with db.connect() as conn:
            # Kiểm tra nhập lại cùng tệp (SHA-256)
            prior_docs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM uploaded_documents
                    WHERE sha256_hash = ?
                    ORDER BY id DESC
                    """,
                    (file_hash,),
                ).fetchall()
            ]
            prior_batches = [
                dict(b)
                for b in conn.execute(
                    """
                    SELECT b.id, b.batch_code, b.display_title, b.grade, b.class_name,
                           b.chapter_title, b.lesson_title, b.status, b.created_at
                    FROM batches b
                    JOIN uploaded_documents d ON b.source_document_id = d.id
                    WHERE d.sha256_hash = ?
                    ORDER BY b.id DESC
                    """,
                    (file_hash,),
                ).fetchall()
            ]

            if prior_docs and not force_new_analysis:
                latest_doc = prior_docs[0]
                existing_suggestions = [
                    dict(s)
                    for s in conn.execute(
                        """
                        SELECT s.*, c.chapter_title AS catalog_chapter_title, c.lesson_title AS catalog_lesson_title
                        FROM document_suggestions s
                        LEFT JOIN curriculum_catalog c ON s.catalog_id = c.id
                        WHERE s.document_id = ?
                        ORDER BY s.row_order
                        """,
                        (latest_doc["id"],),
                    ).fetchall()
                ]
                return {
                    "ok": True,
                    "duplicate_detected": True,
                    "message": (
                        "Tệp này đã từng được tải lên trước đó. Thầy có thể xem lại các mục/đợt đã tạo "
                        "để dùng lại, hoặc bấm 'Phân tích tạo đợt mới có chủ ý' (chưa tạo thư mục cho tới khi bấm Duyệt)."
                    ),
                    "document": latest_doc,
                    "suggestions": existing_suggestions,
                    "existing_batches_from_same_file": prior_batches,
                }

            catalog_rows = [
                dict(c)
                for c in conn.execute(
                    """
                    SELECT * FROM curriculum_catalog
                    WHERE subject_slug = ? AND grade = ? AND book_source = ?
                    ORDER BY chapter_no, lesson_no
                    """,
                    (sub_slug, grade.strip(), book_source.strip()),
                ).fetchall()
            ]

        raw_dir = settings.uploads_dir / "raw_documents"
        raw_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{now_vn().strftime('%Y%m%d_%H%M%S')}_{file_hash[:10]}_{Path(orig_name).name}"
        stored_path = raw_dir / stored_name
        # Giữ nguyên 100% tệp gốc không chỉnh sửa byte nào!
        stored_path.write_bytes(raw_bytes)

        suggestions, meta = analyze_uploaded_document(stored_path, orig_name, catalog_rows)
        mime = file.content_type or mimetypes.guess_type(orig_name)[0] or "application/octet-stream"
        now = now_vn_iso()

        with db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO uploaded_documents (
                    original_filename, mime_type, file_ext, sha256_hash, storage_path,
                    file_size, subject, subject_slug, grade, book_source,
                    has_math_or_drawings, is_scan_or_low_text, analysis_summary_json,
                    uploaded_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    orig_name,
                    mime,
                    ext,
                    file_hash,
                    str(stored_path),
                    len(raw_bytes),
                    subject.strip(),
                    sub_slug,
                    grade.strip(),
                    book_source.strip(),
                    1 if meta.get("has_math_or_drawings") else 0,
                    1 if meta.get("is_scan_or_low_text") else 0,
                    json.dumps(meta, ensure_ascii=False),
                    teacher["id"],
                    now,
                ),
            )
            doc_id = int(cur.lastrowid)

            for s in suggestions:
                conn.execute(
                    """
                    INSERT INTO document_suggestions (
                        document_id, row_order, detected_chapter, detected_lesson,
                        detected_sheet_title, location_label, page_start, page_end,
                        match_status, match_note, catalog_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        s["row_order"],
                        s["detected_chapter"],
                        s["detected_lesson"],
                        s["detected_sheet_title"],
                        s["location_label"],
                        s["page_start"],
                        s["page_end"],
                        s["match_status"],
                        s["match_note"],
                        s["catalog_id"],
                        now,
                        now,
                    ),
                )

            doc_row = dict(
                conn.execute("SELECT * FROM uploaded_documents WHERE id = ?", (doc_id,)).fetchone()
            )
            saved_suggestions = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT s.*, c.chapter_title AS catalog_chapter_title, c.lesson_title AS catalog_lesson_title
                    FROM document_suggestions s
                    LEFT JOIN curriculum_catalog c ON s.catalog_id = c.id
                    WHERE s.document_id = ?
                    ORDER BY s.row_order
                    """,
                    (doc_id,),
                ).fetchall()
            ]

        return {
            "ok": True,
            "duplicate_detected": len(prior_docs) > 0,
            "document": doc_row,
            "analysis_meta": meta,
            "suggestions": saved_suggestions,
            "existing_batches_from_same_file": prior_batches,
            "folder_created": False,  # Trước khi bấm Duyệt và tạo bài: CHƯA tạo thư mục!
        }

    @app.get("/api/teacher/documents/{doc_id}/original")
    def view_original_uploaded_document(
        doc_id: int,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> FileResponse:
        with db.connect() as conn:
            doc = conn.execute("SELECT * FROM uploaded_documents WHERE id = ?", (doc_id,)).fetchone()
            if not doc:
                raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
        path = Path(doc["storage_path"])
        if not path.exists():
            raise HTTPException(status_code=404, detail="Tệp gốc không tồn tại trên đĩa.")
        return FileResponse(
            path=str(path),
            media_type=doc["mime_type"],
            filename=doc["original_filename"],
            content_disposition_type="inline",
        )

    @app.patch("/api/teacher/suggestions/{suggestion_id}")
    def update_suggestion_row(
        suggestion_id: int,
        payload: SuggestionUpdatePayload,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        now = now_vn_iso()
        with db.connect() as conn:
            sug = conn.execute(
                "SELECT * FROM document_suggestions WHERE id = ?",
                (suggestion_id,),
            ).fetchone()
            if not sug:
                raise HTTPException(status_code=404, detail="Không tìm thấy dòng gợi ý.")

            new_ch = payload.detected_chapter if payload.detected_chapter is not None else sug["detected_chapter"]
            new_les = payload.detected_lesson if payload.detected_lesson is not None else sug["detected_lesson"]
            new_sheet = (
                payload.detected_sheet_title
                if payload.detected_sheet_title is not None
                else sug["detected_sheet_title"]
            )
            new_loc = payload.location_label if payload.location_label is not None else sug["location_label"]
            new_cat_id = payload.catalog_id if payload.catalog_id is not None else sug["catalog_id"]
            new_status = sug["match_status"]
            new_note = sug["match_note"]

            if payload.catalog_id is not None:
                cat = conn.execute(
                    "SELECT * FROM curriculum_catalog WHERE id = ?",
                    (payload.catalog_id,),
                ).fetchone()
                if not cat:
                    raise HTTPException(status_code=400, detail="Mục chương/bài đã chọn không tồn tại.")
                new_cat_id = int(cat["id"])
                new_status = "DA_CHON_TAY"
                new_note = f"Giáo viên đã phân loại tay: {cat['chapter_title']} → {cat['lesson_title']}"
                if not new_ch:
                    new_ch = cat["chapter_title"]
                if not new_les:
                    new_les = cat["lesson_title"]

            conn.execute(
                """
                UPDATE document_suggestions
                SET detected_chapter = ?, detected_lesson = ?, detected_sheet_title = ?,
                    location_label = ?, catalog_id = ?, match_status = ?, match_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_ch,
                    new_les,
                    new_sheet,
                    new_loc,
                    new_cat_id,
                    new_status,
                    new_note,
                    now,
                    suggestion_id,
                ),
            )
            updated = dict(
                conn.execute(
                    """
                    SELECT s.*, c.chapter_title AS catalog_chapter_title, c.lesson_title AS catalog_lesson_title
                    FROM document_suggestions s
                    LEFT JOIN curriculum_catalog c ON s.catalog_id = c.id
                    WHERE s.id = ?
                    """,
                    (suggestion_id,),
                ).fetchone()
            )
        return {"ok": True, "suggestion": updated}

    @app.post("/api/teacher/documents/approve-and-create-batches")
    def approve_and_create_batches(
        payload: ApproveBatchPayload,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Chỉ khi Giáo viên bấm 'Duyệt và tạo bài' mới sinh mã đợt và tạo cây thư mục trên Drive.
        Mọi dòng còn đang CAN_PHAN_LOAI (chưa có catalog_id) đều bị chặn không tự tạo folder!
        """
        if not payload.items:
            raise HTTPException(status_code=400, detail="Vui lòng chọn ít nhất 1 dòng để duyệt tạo bài.")

        with db.connect() as conn:
            doc = conn.execute(
                "SELECT * FROM uploaded_documents WHERE id = ?",
                (payload.document_id,),
            ).fetchone()
            if not doc:
                raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu nguồn.")
            doc_dict = dict(doc)

            # Kiểm tra toàn bộ dòng được chọn đã được phân loại Chương/Bài rõ ràng chưa
            validated_pairs: list[tuple[ApproveRowItem, dict[str, Any], dict[str, Any]]] = []
            for item in payload.items:
                sug = conn.execute(
                    "SELECT * FROM document_suggestions WHERE id = ? AND document_id = ?",
                    (item.suggestion_id, payload.document_id),
                ).fetchone()
                if not sug:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Dòng gợi ý #{item.suggestion_id} không thuộc tài liệu này.",
                    )
                if not sug["catalog_id"]:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Dòng '{sug['detected_sheet_title'] or sug['detected_lesson']}' đang ở trạng thái "
                            "CẦN PHÂN LOẠI (chưa gán Chương/Bài đã duyệt). Hệ thống không tự tạo folder cho mục mơ hồ!"
                        ),
                    )
                cat = conn.execute(
                    "SELECT * FROM curriculum_catalog WHERE id = ?",
                    (sug["catalog_id"],),
                ).fetchone()
                if not cat:
                    raise HTTPException(status_code=400, detail="Danh mục chương/bài không hợp lệ.")
                validated_pairs.append((item, dict(sug), dict(cat)))

        created_batches: list[dict[str, Any]] = []
        now = now_vn_iso()

        for item, sug, cat in validated_pairs:
            due_dt = parse_vn_datetime(item.due_at_iso)
            short_rand = secrets.token_hex(2).upper()
            date_tag = now_vn().strftime("%y%m%d")
            ch_short = f"C{int(cat['chapter_no']):02d}"
            les_short = f"B{int(cat['lesson_no']):02d}"
            batch_code = f"DOT_{date_tag}_{cat['subject_slug'][:4]}{cat['grade']}_{ch_short}{les_short}_{short_rand}"
            blank_back_ok = bool(item.require_two_sided and item.allow_blank_back_confirm)

            with db.connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO batches (
                        batch_code, display_title, assignment_type,
                        subject, subject_slug, grade, class_name, book_source,
                        catalog_id, chapter_code, chapter_title, lesson_code, lesson_title,
                        due_at_iso, expected_pages, require_two_sided, allow_blank_back_confirm,
                        allow_resubmit, allow_late, allow_unlisted_student, public_list_enabled,
                        grading_mode, rubric_json, rubric_version,
                        drive_status, drive_error, drive_folder_tree_json, status,
                        source_document_id, source_suggestion_id, created_by, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'CHUA_SAN_SANG', '', '{}', 'CHUA_SAN_SANG', ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_code,
                        item.display_title.strip(),
                        item.assignment_type,
                        cat["subject"],
                        cat["subject_slug"],
                        cat["grade"],
                        item.class_name.strip(),
                        cat["book_source"],
                        cat["id"],
                        cat["chapter_code"],
                        cat["chapter_title"],
                        cat["lesson_code"],
                        cat["lesson_title"],
                        due_dt.isoformat(timespec="seconds"),
                        item.expected_pages,
                        1 if item.require_two_sided else 0,
                        1 if blank_back_ok else 0,
                        1 if item.allow_resubmit else 0,
                        1 if item.allow_late else 0,
                        1 if item.allow_unlisted_student else 0,
                        1 if item.public_list_enabled else 0,
                        item.grading_mode,
                        json.dumps(item.rubric or {}, ensure_ascii=False),
                        doc_dict["id"],
                        sug["id"],
                        teacher["id"],
                        now,
                        now,
                    ),
                )
                batch_id = int(cur.lastrowid)

                # Gắn tệp đề gốc vào batch_files với cờ student_visible theo đúng lựa chọn của giáo viên
                conn.execute(
                    """
                    INSERT INTO batch_files (
                        batch_id, file_role, filename, mime_type, local_path,
                        drive_file_id, student_visible, sha256_hash, created_at
                    ) VALUES (?, 'DE_BAI', ?, ?, ?, '', ?, ?, ?)
                    """,
                    (
                        batch_id,
                        doc_dict["original_filename"],
                        doc_dict["mime_type"],
                        doc_dict["storage_path"],
                        1 if item.allow_student_view_source_doc else 0,
                        doc_dict["sha256_hash"],
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE document_suggestions SET approved_batch_id = ?, updated_at = ? WHERE id = ?",
                    (batch_id, now, sug["id"]),
                )

            # Khởi tạo cây thư mục Drive cho đợt bài vừa duyệt
            provision_res = _provision_batch_drive_folders(batch_id)
            with db.connect() as conn:
                b_row = dict(conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone())
                b_row["provision_result"] = provision_res
            created_batches.append(b_row)

        return {"ok": True, "created_batches": created_batches}

    @app.post("/api/teacher/batches/{batch_code}/retry-drive")
    def retry_batch_drive_folders(
        batch_code: str,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        with db.connect() as conn:
            b = conn.execute("SELECT id FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
        res = _provision_batch_drive_folders(int(b["id"]))
        return res

    @app.patch("/api/teacher/batches/{batch_code}")
    def update_batch_settings(
        batch_code: str,
        payload: BatchUpdatePayload,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Đổi tên hiển thị (display_title) hoặc hạn nộp KHÔNG bao giờ tạo thư mục Drive mới!
        Nếu cập nhật thang điểm/đáp án (rubric), tự động tăng rubric_version để đối soát chặt.
        """
        now = now_vn_iso()
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")

            new_title = payload.display_title.strip() if payload.display_title is not None else b["display_title"]
            new_due = (
                parse_vn_datetime(payload.due_at_iso).isoformat(timespec="seconds")
                if payload.due_at_iso is not None
                else b["due_at_iso"]
            )
            new_pages = payload.expected_pages if payload.expected_pages is not None else b["expected_pages"]
            new_two = (
                (1 if payload.require_two_sided else 0)
                if payload.require_two_sided is not None
                else b["require_two_sided"]
            )
            new_blank = (
                (1 if (new_two and payload.allow_blank_back_confirm) else 0)
                if payload.allow_blank_back_confirm is not None
                else (b["allow_blank_back_confirm"] if new_two else 0)
            )
            new_resub = (
                (1 if payload.allow_resubmit else 0)
                if payload.allow_resubmit is not None
                else b["allow_resubmit"]
            )
            new_late = (
                (1 if payload.allow_late else 0) if payload.allow_late is not None else b["allow_late"]
            )
            new_unlisted = (
                (1 if payload.allow_unlisted_student else 0)
                if payload.allow_unlisted_student is not None
                else b["allow_unlisted_student"]
            )
            new_pub_list = (
                (1 if payload.public_list_enabled else 0)
                if payload.public_list_enabled is not None
                else b["public_list_enabled"]
            )
            new_status = b["status"]
            if payload.status in ("DANG_MO", "DA_DONG"):
                if payload.status == "DANG_MO" and b["drive_status"] != "SAN_SANG":
                    raise HTTPException(
                        status_code=400,
                        detail="Thư mục Drive chưa sẵn sàng — hãy bấm 'Thử lại tạo thư mục' trước khi mở nhận bài.",
                    )
                new_status = payload.status

            new_rubric_json = b["rubric_json"]
            new_rubric_ver = int(b["rubric_version"])
            if payload.rubric is not None:
                candidate_json = json.dumps(payload.rubric, ensure_ascii=False)
                if candidate_json != b["rubric_json"]:
                    new_rubric_json = candidate_json
                    new_rubric_ver += 1

            conn.execute(
                """
                UPDATE batches
                SET display_title = ?, due_at_iso = ?, expected_pages = ?,
                    require_two_sided = ?, allow_blank_back_confirm = ?,
                    allow_resubmit = ?, allow_late = ?, allow_unlisted_student = ?,
                    public_list_enabled = ?, status = ?,
                    rubric_json = ?, rubric_version = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_title,
                    new_due,
                    new_pages,
                    new_two,
                    new_blank,
                    new_resub,
                    new_late,
                    new_unlisted,
                    new_pub_list,
                    new_status,
                    new_rubric_json,
                    new_rubric_ver,
                    now,
                    b["id"],
                ),
            )
            updated = dict(conn.execute("SELECT * FROM batches WHERE id = ?", (b["id"],)).fetchone())
        return {"ok": True, "batch": updated}

    @app.post("/api/teacher/batches/{batch_code}/files")
    async def attach_batch_file(
        batch_code: str,
        file_role: str = Form("DAP_AN_HDC"),
        student_visible: bool = Form(False),
        file: UploadFile = File(...),
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Đính kèm tệp Đề bổ sung / Phiếu trả lời / Hướng dẫn chấm vào 01_De_va_Dap_an.
        Quy tắc cứng: Nếu file_role == 'DAP_AN_HDC', hệ thống cưỡng bức student_visible = 0!
        """
        if file_role not in ("DE_BAI", "DAP_AN_HDC", "PHIEU_TRA_LOI"):
            raise HTTPException(status_code=400, detail="Loại tệp không hợp lệ.")
        safe_visible = 0 if file_role == "DAP_AN_HDC" else (1 if student_visible else 0)
        raw = await file.read()
        if not raw:
            raise HTTPException(status_code=400, detail="Tệp rỗng.")
        fname = file.filename or "tai_lieu_kem.pdf"
        mime = file.content_type or mimetypes.guess_type(fname)[0] or "application/octet-stream"
        fhash = sha256_bytes(raw)

        with db.connect() as conn:
            b = conn.execute("SELECT * FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
            b_dict = dict(b)

        b_dir = settings.uploads_dir / "batch_files" / batch_code
        b_dir.mkdir(parents=True, exist_ok=True)
        local_p = b_dir / f"{file_role}_{fhash[:8]}_{Path(fname).name}"
        local_p.write_bytes(raw)

        drv_id = ""
        tree = json.loads(b_dict.get("drive_folder_tree_json") or "{}")
        de_folder = (tree.get("subfolders") or {}).get("01_De_va_Dap_an")
        if de_folder and b_dict["drive_status"] == "SAN_SANG":
            try:
                up = drive.upload_bytes(
                    parent_id=de_folder,
                    filename=f"{file_role}_{Path(fname).name}",
                    content=raw,
                    mime_type=mime,
                    overwrite_name=True,
                )
                drv_id = up.file_id
            except DriveAdapterError as exc:
                raise HTTPException(status_code=502, detail=f"Lỗi ghi tệp lên Drive: {exc}") from exc

        with db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO batch_files (
                    batch_id, file_role, filename, mime_type, local_path,
                    drive_file_id, student_visible, sha256_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b_dict["id"],
                    file_role,
                    fname,
                    mime,
                    str(local_p),
                    drv_id,
                    safe_visible,
                    fhash,
                    now_vn_iso(),
                ),
            )
            created_file = dict(
                conn.execute("SELECT * FROM batch_files WHERE id = ?", (cur.lastrowid,)).fetchone()
            )
        return {"ok": True, "file": created_file}

    @app.patch("/api/teacher/batches/{batch_code}/files/{file_id}/visibility")
    def toggle_batch_file_visibility(
        batch_code: str,
        file_id: int,
        student_visible: bool = Query(...),
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        with db.connect() as conn:
            b = conn.execute("SELECT id FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
            bf = conn.execute(
                "SELECT * FROM batch_files WHERE id = ? AND batch_id = ?",
                (file_id, b["id"]),
            ).fetchone()
            if not bf:
                raise HTTPException(status_code=404, detail="Không tìm thấy tệp.")
            if bf["file_role"] == "DAP_AN_HDC" and student_visible:
                raise HTTPException(
                    status_code=400,
                    detail="Không được cấp quyền cho học sinh xem tệp Đáp án / Hướng dẫn chấm!",
                )
            conn.execute(
                "UPDATE batch_files SET student_visible = ? WHERE id = ?",
                (1 if student_visible else 0, file_id),
            )
        return {"ok": True, "student_visible": student_visible}

    @app.get("/api/teacher/batches")
    def list_teacher_batches(
        grade: str | None = None,
        class_name: str | None = None,
        chapter_code: str | None = None,
        lesson_code: str | None = None,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        clauses = ["1=1"]
        params: list[Any] = []
        if grade:
            clauses.append("b.grade = ?")
            params.append(grade)
        if class_name:
            clauses.append("b.class_name = ?")
            params.append(class_name)
        if chapter_code:
            clauses.append("b.chapter_code = ?")
            params.append(chapter_code)
        if lesson_code:
            clauses.append("b.lesson_code = ?")
            params.append(lesson_code)

        with db.connect() as conn:
            batches = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT b.*
                    FROM batches b
                    WHERE {' AND '.join(clauses)}
                    ORDER BY b.id DESC
                    """,
                    params,
                ).fetchall()
            ]
            for b in batches:
                b["rubric"] = json.loads(b["rubric_json"] or "{}")
                b["drive_tree"] = json.loads(b["drive_folder_tree_json"] or "{}")
                b["files"] = [
                    dict(f)
                    for f in conn.execute(
                        "SELECT id, file_role, filename, mime_type, drive_file_id, student_visible, created_at FROM batch_files WHERE batch_id = ?",
                        (b["id"],),
                    ).fetchall()
                ]
        return {"batches": batches}

    # ========================================================================
    # 5. KHU VỰC HỌC SINH: CHỌN ĐỀ, XEM ĐỀ ĐƯỢC DUYỆT, TẢI TỪNG TRANG & NỘP BÀI (MỤC 3 ĐẶC TẢ)
    # ========================================================================
    def _sanitize_batch_for_student(conn: Any, b: dict[str, Any]) -> dict[str, Any]:
        """Tuyệt đối không lộ đáp án (correct_answer), folder ID nội bộ hay danh sách lớp cho học sinh!"""
        visible_files = [
            dict(f)
            for f in conn.execute(
                """
                SELECT id, file_role, filename, mime_type
                FROM batch_files
                WHERE batch_id = ? AND student_visible = 1 AND file_role != 'DAP_AN_HDC'
                ORDER BY id
                """,
                (b["id"],),
            ).fetchall()
        ]
        raw_rubric = json.loads(b.get("rubric_json") or "{}")
        public_questions: list[dict[str, Any]] = []
        for q in raw_rubric.get("questions") or []:
            qtype = str(q.get("type", "MCQ")).upper()
            if qtype in ("MCQ", "TRUE_FALSE", "SHORT_ANSWER"):
                item_pub: dict[str, Any] = {
                    "id": q.get("id"),
                    "label": q.get("label") or q.get("id"),
                    "type": qtype,
                    "max_points": q.get("max_points"),
                }
                if qtype == "TRUE_FALSE":
                    item_pub["sub_codes"] = list((q.get("sub_answers") or {"a": "", "b": "", "c": "", "d": ""}).keys())
                public_questions.append(item_pub)

        due_dt = parse_vn_datetime(b["due_at_iso"])
        is_past_due = now_vn() > due_dt
        return {
            "batch_code": b["batch_code"],
            "display_title": b["display_title"],
            "assignment_type": b["assignment_type"],
            "subject": b["subject"],
            "grade": b["grade"],
            "class_name": b["class_name"],
            "chapter_title": b["chapter_title"],
            "lesson_title": b["lesson_title"],
            "due_at_iso": b["due_at_iso"],
            "is_past_due": is_past_due,
            "expected_pages": b["expected_pages"],
            "require_two_sided": bool(b["require_two_sided"]),
            "allow_blank_back_confirm": bool(b["require_two_sided"] and b["allow_blank_back_confirm"]),
            "allow_resubmit": bool(b["allow_resubmit"]),
            "allow_late": bool(b["allow_late"]),
            "allow_unlisted_student": bool(b["allow_unlisted_student"]),
            "grading_mode": b["grading_mode"],
            "drive_ready": b["drive_status"] == "SAN_SANG" and b["status"] == "DANG_MO",
            "status": b["status"],
            "visible_files": visible_files,
            "objective_questions": public_questions,
        }

    @app.get("/api/student/open-batches")
    def list_open_batches_for_student(
        request: Request,
        grade: str | None = None,
    ) -> dict[str, Any]:
        """
        Trang chung: chọn Khối -> Đề đang mở; KHÔNG liệt kê đề ngoài quyền hay đề chưa sẵn sàng Drive!
        """
        student = optional_student(request)
        with db.connect() as conn:
            if student:
                rows = conn.execute(
                    """
                    SELECT * FROM batches
                    WHERE status = 'DANG_MO' AND drive_status = 'SAN_SANG'
                      AND grade = ? AND (class_name = ? OR class_name = 'Tất cả')
                    ORDER BY due_at_iso ASC, id DESC
                    """,
                    (student["grade"], student["class_name"]),
                ).fetchall()
            else:
                if not grade:
                    return {"batches": [], "require_grade_filter": True}
                rows = conn.execute(
                    """
                    SELECT * FROM batches
                    WHERE status = 'DANG_MO' AND drive_status = 'SAN_SANG'
                      AND public_list_enabled = 1
                      AND grade = ?
                      AND allow_unlisted_student = 1
                    ORDER BY due_at_iso ASC, id DESC
                    """,
                    (grade.strip(),),
                ).fetchall()
            items = [_sanitize_batch_for_student(conn, dict(r)) for r in rows]
        return {"batches": items}

    @app.get("/api/student/batches/{batch_code}")
    def get_batch_by_direct_link(batch_code: str, request: Request) -> dict[str, Any]:
        """Link riêng mở đúng đợt: kiểm tra quyền lớp nếu học sinh đã đăng nhập, không lộ danh sách lớp."""
        student = optional_student(request)
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài này.")
            b_dict = dict(b)
            if student:
                if b_dict["class_name"] not in (student["class_name"], "Tất cả"):
                    raise HTTPException(
                        status_code=403,
                        detail=f"Đề này dành cho lớp {b_dict['class_name']}, tài khoản của em thuộc lớp {student['class_name']}.",
                    )
            return {"batch": _sanitize_batch_for_student(conn, b_dict)}

    @app.get("/api/student/batches/{batch_code}/files/{file_id}")
    def download_student_approved_exam_file(
        batch_code: str,
        file_id: int,
        request: Request,
    ) -> FileResponse:
        """
        Kiểm tra quyền nghiêm ngặt trên máy chủ mỗi khi học sinh xem/tải tệp đề:
        Chỉ cho xem tệp đề được giáo viên duyệt (student_visible=1 và KHÔNG PHẢI đáp án DAP_AN_HDC).
        """
        student = optional_student(request)
        with db.connect() as conn:
            b = conn.execute("SELECT * FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b or b["status"] == "CHUA_SAN_SANG":
                raise HTTPException(status_code=403, detail="Đợt bài chưa mở cho học sinh.")
            if student and b["class_name"] not in (student["class_name"], "Tất cả"):
                raise HTTPException(status_code=403, detail="Em không thuộc lớp được giao đề này.")
            if not student and not b["allow_unlisted_student"]:
                raise HTTPException(status_code=401, detail="Vui lòng đăng nhập tài khoản học sinh để xem tệp đề.")

            bf = conn.execute(
                """
                SELECT * FROM batch_files
                WHERE id = ? AND batch_id = ?
                """,
                (file_id, b["id"]),
            ).fetchone()
            if not bf or int(bf["student_visible"]) != 1 or bf["file_role"] == "DAP_AN_HDC":
                raise HTTPException(
                    status_code=403,
                    detail="Tệp này không được cấp quyền cho học sinh xem (đáp án/hướng dẫn chấm hoặc chưa duyệt).",
                )
        p = Path(bf["local_path"])
        if not p.exists():
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp gốc trên máy chủ.")
        return FileResponse(
            path=str(p),
            media_type=bf["mime_type"],
            filename=bf["filename"],
            content_disposition_type="inline",
        )

    def _assert_submission_upload_owner(
        request: Request,
        sub_row: dict[str, Any],
    ) -> None:
        student = optional_student(request)
        if sub_row["student_id"] is not None:
            if not student or int(student["id"]) != int(sub_row["student_id"]):
                raise HTTPException(status_code=403, detail="Phiên nộp bài thuộc tài khoản học sinh khác.")
        else:
            guest_cookie = request.cookies.get(GUEST_CLAIM_COOKIE)
            if not guest_cookie or sha256_text(guest_cookie) != sub_row["guest_claim_token_hash"]:
                raise HTTPException(status_code=403, detail="Không khớp phiên nộp bài của thiết bị hiện tại.")

    @app.post("/api/student/submissions/init")
    def init_or_resume_submission_attempt(
        payload: InitSubmissionPayload,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        """
        Khởi tạo hoặc khôi phục phiên tải ảnh (hỗ trợ mất mạng thử lại cùng client_attempt_token).
        - Nếu học sinh đã đăng nhập: lấy đúng Họ tên/Lớp từ CSDL, identity_status = DA_XAC_MINH.
        - Nếu chưa đăng nhập: chỉ cho phép khi giáo viên bật allow_unlisted_student;
          tạo bài riêng biệt ở trạng thái CHO_XAC_MINH_DANH_TINH, KHÔNG tự ghép 2 người trùng tên!
        """
        attempt_tok = payload.client_attempt_token.strip()
        if len(attempt_tok) < 8:
            raise HTTPException(status_code=400, detail="Thiếu mã phiên tải client_attempt_token hợp lệ.")

        student = optional_student(request)
        now_dt = now_vn()
        now_s = now_dt.isoformat(timespec="seconds")

        with db.connect() as conn:
            b = conn.execute(
                "SELECT * FROM batches WHERE batch_code = ?",
                (payload.batch_code.strip(),),
            ).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
            if b["drive_status"] != "SAN_SANG" or b["status"] != "DANG_MO":
                raise HTTPException(
                    status_code=400,
                    detail="Đợt bài hiện CHƯA SẴN SÀNG NHẬN BÀI (thư mục lưu trữ chưa mở hoặc đợt đã đóng).",
                )

            due_dt = parse_vn_datetime(b["due_at_iso"])
            if now_dt > due_dt and not b["allow_late"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"Đã quá hạn nộp bài ({b['due_at_iso']} giờ Việt Nam) và đề không nhận bài nộp muộn.",
                )

            # 1) Kiểm tra nếu client_attempt_token đã tồn tại -> Resume đúng phiên đó (chịu lỗi mất mạng!)
            existing_ver = conn.execute(
                """
                SELECT sv.*, s.submission_code, s.batch_id, s.student_id, s.guest_claim_token_hash,
                       s.claimed_full_name, s.claimed_class_name, s.identity_status
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                WHERE sv.client_attempt_token = ?
                """,
                (attempt_tok,),
            ).fetchone()
            if existing_ver:
                ev = dict(existing_ver)
                _assert_submission_upload_owner(request, ev)
                uploaded_pages = [
                    dict(p)
                    for p in conn.execute(
                        """
                        SELECT page_no, original_filename, width, height, blur_score,
                               rotation_deg, is_blurry, is_duplicate, drive_file_id, uploaded_at
                        FROM submission_pages
                        WHERE submission_version_id = ?
                        ORDER BY page_no
                        """,
                        (ev["id"],),
                    ).fetchall()
                ]
                return {
                    "ok": True,
                    "resumed": True,
                    "submission_code": ev["submission_code"],
                    "submission_version_id": ev["id"],
                    "version_no": ev["version_no"],
                    "upload_state": ev["upload_state"],
                    "receipt_code": ev["receipt_code"],
                    "identity_status": ev["identity_status"],
                    "student_name": ev["claimed_full_name"],
                    "class_name": ev["claimed_class_name"],
                    "uploaded_pages": uploaded_pages,
                }

            # 2) Xác định danh tính học sinh cho luồng bài nộp
            guest_raw_cookie = request.cookies.get(GUEST_CLAIM_COOKIE)
            if student:
                if b["class_name"] not in (student["class_name"], "Tất cả"):
                    raise HTTPException(
                        status_code=403,
                        detail=f"Đề này giao cho lớp {b['class_name']}, không khớp lớp {student['class_name']} của em.",
                    )
                sub_row = conn.execute(
                    "SELECT * FROM submissions WHERE batch_id = ? AND student_id = ?",
                    (b["id"], student["id"]),
                ).fetchone()
                full_name = student["full_name"]
                cls_name = student["class_name"]
                id_status = "DA_XAC_MINH"
                stu_id = int(student["id"])
                guest_hash = None
            else:
                if not b["allow_unlisted_student"]:
                    raise HTTPException(
                        status_code=401,
                        detail="Đề này yêu cầu đăng nhập tài khoản học sinh để nộp bài.",
                    )
                full_name = payload.claimed_full_name.strip()
                cls_name = payload.claimed_class_name.strip()
                if len(full_name) < 2 or len(cls_name) < 1:
                    raise HTTPException(
                        status_code=400,
                        detail="Vui lòng nhập đầy đủ Họ và tên và Lớp trước khi tải ảnh bài làm.",
                    )
                if not guest_raw_cookie:
                    guest_raw_cookie = generate_session_token()
                    response.set_cookie(
                        key=GUEST_CLAIM_COOKIE,
                        value=guest_raw_cookie,
                        httponly=True,
                        samesite="lax",
                        max_age=30 * 86400,
                        path="/",
                    )
                guest_hash = sha256_text(guest_raw_cookie)
                # Chỉ tìm lại bài của CHÍNH thiết bị khách này (cùng guest_claim_token_hash VÀ cùng tên),
                # TUYỆT ĐỐI không tự ghép với người khác trùng họ tên từ máy khác!
                sub_row = conn.execute(
                    """
                    SELECT * FROM submissions
                    WHERE batch_id = ? AND student_id IS NULL
                      AND guest_claim_token_hash = ?
                      AND LOWER(claimed_full_name) = LOWER(?)
                    """,
                    (b["id"], guest_hash, full_name),
                ).fetchone()
                id_status = "CHO_XAC_MINH_DANH_TINH"
                stu_id = None

            if sub_row:
                sub_id = int(sub_row["id"])
                sub_code = sub_row["submission_code"]
                completed_cnt = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM submission_versions WHERE submission_id = ? AND upload_state = 'HOAN_TAT'",
                    (sub_id,),
                ).fetchone()["cnt"]
                if completed_cnt > 0 and not b["allow_resubmit"]:
                    raise HTTPException(
                        status_code=400,
                        detail="Em đã nộp bài đợt này và giáo viên không mở chế độ nộp lại.",
                    )
                max_ver_row = conn.execute(
                    "SELECT COALESCE(MAX(version_no), 0) AS mv FROM submission_versions WHERE submission_id = ?",
                    (sub_id,),
                ).fetchone()
                next_ver = int(max_ver_row["mv"]) + 1
            else:
                sub_code = f"BAI_{b['batch_code'][-8:]}_{secrets.token_hex(3).upper()}"
                cur_s = conn.execute(
                    """
                    INSERT INTO submissions (
                        submission_code, batch_id, student_id, guest_claim_token_hash,
                        claimed_full_name, claimed_class_name, identity_status,
                        active_version_no, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        sub_code,
                        b["id"],
                        stu_id,
                        guest_hash,
                        full_name,
                        cls_name,
                        id_status,
                        now_s,
                        now_s,
                    ),
                )
                sub_id = int(cur_s.lastrowid)
                next_ver = 1

            cur_v = conn.execute(
                """
                INSERT INTO submission_versions (
                    submission_id, version_no, client_attempt_token,
                    upload_state, grading_status, is_selected_for_grading,
                    is_late, expected_pages_snapshot, uploaded_pages_count, created_at
                ) VALUES (?, ?, ?, 'DANG_TAI_ANH', 'CHUA_NOP_XONG', 0, ?, ?, 0, ?)
                """,
                (
                    sub_id,
                    next_ver,
                    attempt_tok,
                    1 if now_dt > due_dt else 0,
                    b["expected_pages"],
                    now_s,
                ),
            )
            ver_id = int(cur_v.lastrowid)

        return {
            "ok": True,
            "resumed": False,
            "submission_code": sub_code,
            "submission_version_id": ver_id,
            "version_no": next_ver,
            "upload_state": "DANG_TAI_ANH",
            "receipt_code": None,  # Chưa hoàn tất nộp đủ trang -> CHƯA CÓ BIÊN NHẬN!
            "identity_status": id_status,
            "student_name": full_name,
            "class_name": cls_name,
            "uploaded_pages": [],
        }

    @app.post("/api/student/submissions/{version_id}/pages/{page_no}")
    async def upload_single_submission_page(
        version_id: int,
        page_no: int,
        request: Request,
        rotation_deg: int = Form(0),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        """
        Tải từng trang bài làm, kiểm tra ảnh mờ/lặp, ghi trực tiếp vào 02_Bai_lam_goc trên Drive.
        Tải xong 1 ảnh CHƯA có nghĩa đã nộp cả bài (chưa cấp biên nhận).
        """
        if page_no < 1 or page_no > 40:
            raise HTTPException(status_code=400, detail="Số thứ tự trang không hợp lệ (1..40).")

        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Tệp ảnh trang trống.")

        with db.connect() as conn:
            ver = conn.execute(
                """
                SELECT sv.*, s.submission_code, s.batch_id, s.student_id, s.guest_claim_token_hash,
                       b.batch_code, b.drive_status, b.drive_folder_tree_json, b.status
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                JOIN batches b ON s.batch_id = b.id
                WHERE sv.id = ?
                """,
                (version_id,),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên nộp bài.")
            ver_dict = dict(ver)
            _assert_submission_upload_owner(request, ver_dict)

            if ver_dict["upload_state"] == "HOAN_TAT":
                raise HTTPException(
                    status_code=400,
                    detail="Lần nộp này đã chốt biên nhận. Nếu muốn sửa, hãy bắt đầu Lần nộp lại mới.",
                )
            if ver_dict["drive_status"] != "SAN_SANG":
                raise HTTPException(status_code=503, detail="Kho Drive của đợt chưa sẵn sàng nhận ảnh.")

            existing_pages = [
                dict(p)
                for p in conn.execute(
                    "SELECT page_no, sha256_hash, dhash FROM submission_pages WHERE submission_version_id = ?",
                    (version_id,),
                ).fetchall()
            ]

        try:
            inspected, is_dup = inspect_and_prepare_page_image(
                raw_bytes=raw_bytes,
                rotation_deg=rotation_deg,
                existing_pages=existing_pages,
                current_page_no=page_no,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        tree = json.loads(ver_dict["drive_folder_tree_json"] or "{}")
        raw_folder_id = (tree.get("subfolders") or {}).get("02_Bai_lam_goc")
        if not raw_folder_id:
            raise HTTPException(status_code=503, detail="Thiếu ID thư mục 02_Bai_lam_goc trên Drive.")

        # Đặt tên tệp gắn chặt Mã bài + Phiên bản nộp + Số trang để không bao giờ trộn ảnh hai lần nộp!
        drive_filename = f"{ver_dict['submission_code']}_Lan{ver_dict['version_no']:02d}_Trang{page_no:02d}.jpg"
        try:
            drv_res = drive.upload_bytes(
                parent_id=raw_folder_id,
                filename=drive_filename,
                content=inspected.normalized_bytes,
                mime_type="image/jpeg",
                overwrite_name=True,
            )
        except DriveAdapterError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Lỗi lưu Trang {page_no} lên Drive (vui lòng bấm Thử lại): {exc}",
            ) from exc

        page_dir = (
            settings.uploads_dir
            / "submissions"
            / ver_dict["batch_code"]
            / ver_dict["submission_code"]
            / f"v{ver_dict['version_no']}"
        )
        page_dir.mkdir(parents=True, exist_ok=True)
        local_img_path = page_dir / drive_filename
        local_img_path.write_bytes(inspected.normalized_bytes)

        now_s = now_vn_iso()
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO submission_pages (
                    submission_version_id, page_no, original_filename, mime_type,
                    local_path, drive_file_id, sha256_hash, dhash,
                    width, height, blur_score, rotation_deg,
                    is_blurry, is_duplicate, uploaded_at
                ) VALUES (?, ?, ?, 'image/jpeg', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(submission_version_id, page_no) DO UPDATE SET
                    original_filename = excluded.original_filename,
                    local_path = excluded.local_path,
                    drive_file_id = excluded.drive_file_id,
                    sha256_hash = excluded.sha256_hash,
                    dhash = excluded.dhash,
                    width = excluded.width,
                    height = excluded.height,
                    blur_score = excluded.blur_score,
                    rotation_deg = excluded.rotation_deg,
                    is_blurry = excluded.is_blurry,
                    is_duplicate = excluded.is_duplicate,
                    uploaded_at = excluded.uploaded_at
                """,
                (
                    version_id,
                    page_no,
                    file.filename or f"trang_{page_no}.jpg",
                    str(local_img_path),
                    drv_res.file_id,
                    inspected.sha256_hash,
                    inspected.dhash,
                    inspected.width,
                    inspected.height,
                    inspected.blur_score,
                    rotation_deg % 360,
                    1 if inspected.is_blurry else 0,
                    1 if is_dup else 0,
                    now_s,
                ),
            )
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM submission_pages WHERE submission_version_id = ?",
                (version_id,),
            ).fetchone()["c"]
            conn.execute(
                "UPDATE submission_versions SET uploaded_pages_count = ? WHERE id = ?",
                (cnt, version_id),
            )

        return {
            "ok": True,
            "submitted": False,  # Chưa chốt cả bài -> chưa cấp biên nhận!
            "page": {
                "page_no": page_no,
                "drive_file_id": drv_res.file_id,
                "width": inspected.width,
                "height": inspected.height,
                "blur_score": inspected.blur_score,
                "is_blurry": inspected.is_blurry,
                "is_duplicate": is_dup,
                "warnings": inspected.warnings,
            },
            "uploaded_pages_count": cnt,
        }

    @app.delete("/api/student/submissions/{version_id}/pages/{page_no}")
    def delete_draft_submission_page(
        version_id: int,
        page_no: int,
        request: Request,
    ) -> dict[str, Any]:
        with db.connect() as conn:
            ver = conn.execute(
                """
                SELECT sv.*, s.student_id, s.guest_claim_token_hash
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                WHERE sv.id = ?
                """,
                (version_id,),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên nộp.")
            _assert_submission_upload_owner(request, dict(ver))
            if ver["upload_state"] == "HOAN_TAT":
                raise HTTPException(status_code=400, detail="Không thể xóa trang của lần nộp đã chốt.")

            conn.execute(
                "DELETE FROM submission_pages WHERE submission_version_id = ? AND page_no = ?",
                (version_id, page_no),
            )
            # Đánh lại số thứ tự trang liên tiếp 1..N sau khi xóa
            remaining = conn.execute(
                "SELECT id FROM submission_pages WHERE submission_version_id = ? ORDER BY page_no",
                (version_id,),
            ).fetchall()
            for idx, r in enumerate(remaining, start=1):
                conn.execute("UPDATE submission_pages SET page_no = ? WHERE id = ?", (idx + 1000, r["id"]))
            for idx, r in enumerate(remaining, start=1):
                conn.execute("UPDATE submission_pages SET page_no = ? WHERE id = ?", (idx, r["id"]))
            conn.execute(
                "UPDATE submission_versions SET uploaded_pages_count = ? WHERE id = ?",
                (len(remaining), version_id),
            )
        return {"ok": True, "uploaded_pages_count": len(remaining)}

    @app.put("/api/student/submissions/{version_id}/reorder")
    def reorder_draft_submission_pages(
        version_id: int,
        payload: ReorderPagesPayload,
        request: Request,
    ) -> dict[str, Any]:
        with db.connect() as conn:
            ver = conn.execute(
                """
                SELECT sv.*, s.student_id, s.guest_claim_token_hash
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                WHERE sv.id = ?
                """,
                (version_id,),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên nộp.")
            _assert_submission_upload_owner(request, dict(ver))
            if ver["upload_state"] == "HOAN_TAT":
                raise HTTPException(status_code=400, detail="Lần nộp đã chốt không thể đổi thứ tự trang.")

            pages = [
                dict(p)
                for p in conn.execute(
                    "SELECT id, page_no FROM submission_pages WHERE submission_version_id = ? ORDER BY page_no",
                    (version_id,),
                ).fetchall()
            ]
            current_nums = [int(p["page_no"]) for p in pages]
            if sorted(payload.ordered_page_numbers) != sorted(current_nums):
                raise HTTPException(status_code=400, detail="Danh sách số trang sắp xếp không khớp các trang hiện có.")

            by_old = {int(p["page_no"]): int(p["id"]) for p in pages}
            for new_idx, old_no in enumerate(payload.ordered_page_numbers, start=1):
                conn.execute(
                    "UPDATE submission_pages SET page_no = ? WHERE id = ?",
                    (new_idx + 1000, by_old[old_no]),
                )
            for new_idx, old_no in enumerate(payload.ordered_page_numbers, start=1):
                conn.execute(
                    "UPDATE submission_pages SET page_no = ? WHERE id = ?",
                    (new_idx, by_old[old_no]),
                )
        return {"ok": True}

    @app.post("/api/student/submissions/{version_id}/finalize")
    def finalize_submission_version(
        version_id: int,
        payload: FinalizeSubmissionPayload,
        request: Request,
    ) -> dict[str, Any]:
        """
        Chốt nộp bài an toàn:
        - Idempotent: Nhấn gửi 2 lần liên tiếp hoặc F5 tải lại trang trả về đúng biên nhận cũ, KHÔNG sinh bài trùng!
        - Chỉ báo Đã nộp và cấp biên nhận khi máy chủ xác nhận đã lưu đủ ảnh và ghi được manifest danh sách file lên Drive.
        - Nộp lại nâng active_version_no và chuyển is_selected_for_grading sang phiên bản mới, giữ nguyên phiên bản cũ.
        """
        with db.connect() as conn:
            ver = conn.execute(
                """
                SELECT sv.*, s.id AS sub_id, s.submission_code, s.student_id, s.guest_claim_token_hash,
                       s.claimed_full_name, s.claimed_class_name, s.identity_status,
                       b.id AS b_id, b.batch_code, b.display_title, b.expected_pages,
                       b.require_two_sided, b.allow_blank_back_confirm, b.allow_late,
                       b.due_at_iso, b.rubric_json, b.rubric_version, b.grading_mode,
                       b.drive_status, b.drive_folder_tree_json
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                JOIN batches b ON s.batch_id = b.id
                WHERE sv.id = ?
                """,
                (version_id,),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên nộp bài.")
            vd = dict(ver)
            _assert_submission_upload_owner(request, vd)

            # Chống nhấn gửi 2 lần / F5: nếu đã hoàn tất thì trả ngay biên nhận hiện có!
            if vd["upload_state"] == "HOAN_TAT" and vd["receipt_code"]:
                return {
                    "ok": True,
                    "idempotent_replay": True,
                    "status": "DA_NOP",
                    "submission_code": vd["submission_code"],
                    "version_no": vd["version_no"],
                    "receipt_code": vd["receipt_code"],
                    "submitted_at": vd["submitted_at"],
                    "identity_status": vd["identity_status"],
                    "notice": "Mã biên nhận chỉ xác nhận đã nộp đủ ảnh, không phải mã mở điểm.",
                }

            pages = [
                dict(p)
                for p in conn.execute(
                    "SELECT * FROM submission_pages WHERE submission_version_id = ? ORDER BY page_no",
                    (version_id,),
                ).fetchall()
            ]

        if not pages:
            raise HTTPException(status_code=400, detail="Chưa có trang ảnh nào được tải lên máy chủ.")

        # Đảm bảo số trang liên tục 1..N và mọi trang đều đã có drive_file_id thật
        expected_seq = list(range(1, len(pages) + 1))
        actual_seq = [int(p["page_no"]) for p in pages]
        if actual_seq != expected_seq:
            raise HTTPException(
                status_code=400,
                detail=f"Thứ tự trang chưa liên tục ({actual_seq}). Vui lòng tải lại trang còn thiếu trước khi hoàn tất.",
            )
        if any(not p.get("drive_file_id") for p in pages):
            raise HTTPException(
                status_code=502,
                detail="Có trang ảnh chưa đồng bộ được ID tệp trên Drive. Vui lòng thử lại.",
            )

        exp_pages = int(vd["expected_pages"])
        if payload.blank_back_confirmed:
            if not (vd["require_two_sided"] and vd["allow_blank_back_confirm"]):
                raise HTTPException(
                    status_code=400,
                    detail="Giáo viên không bật tùy chọn xác nhận mặt sau để trống cho đề này.",
                )

        effective_covered = len(pages) + (1 if payload.blank_back_confirmed else 0)
        warnings_list: list[str] = []
        if effective_covered < exp_pages:
            if not payload.missing_page_note.strip():
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Đề dự kiến {exp_pages} trang nhưng mới tải {len(pages)} trang. "
                        "Hãy chụp thêm đủ trang, hoặc ghi rõ lý do nộp ít trang hơn dự kiến."
                    ),
                )
            warnings_list.append(f"Ít hơn dự kiến ({len(pages)}/{exp_pages} trang): {payload.missing_page_note.strip()}")

        for p in pages:
            if p["is_blurry"]:
                warnings_list.append(f"Trang {p['page_no']} có cảnh báo ảnh mờ (độ nét {p['blur_score']}).")
            if p["is_duplicate"]:
                warnings_list.append(f"Trang {p['page_no']} có cảnh báo gần trùng với trang khác.")

        now_dt = now_vn()
        now_s = now_dt.isoformat(timespec="seconds")
        due_dt = parse_vn_datetime(vd["due_at_iso"])
        is_late = now_dt > due_dt
        if is_late and not vd["allow_late"]:
            raise HTTPException(status_code=400, detail="Đã quá hạn nộp bài và đề không cho phép nộp muộn.")

        tree = json.loads(vd["drive_folder_tree_json"] or "{}")
        raw_folder_id = (tree.get("subfolders") or {}).get("02_Bai_lam_goc")
        if not raw_folder_id:
            raise HTTPException(status_code=503, detail="Kho Drive chưa sẵn sàng.")

        receipt_code = generate_receipt_code(vd["batch_code"], int(vd["version_no"]))
        manifest_data = {
            "batch_code": vd["batch_code"],
            "submission_code": vd["submission_code"],
            "version_no": int(vd["version_no"]),
            "receipt_code": receipt_code,
            "student_claimed_name": vd["claimed_full_name"],
            "student_claimed_class": vd["claimed_class_name"],
            "identity_status": vd["identity_status"],
            "submitted_at_vn": now_s,
            "is_late": is_late,
            "page_count": len(pages),
            "expected_pages": exp_pages,
            "blank_back_confirmed": payload.blank_back_confirmed,
            "missing_page_note": payload.missing_page_note.strip(),
            "quality_warnings": warnings_list,
            "direct_answers": payload.direct_answers,
            "drive_pages": [
                {
                    "page_no": int(p["page_no"]),
                    "drive_file_id": p["drive_file_id"],
                    "sha256_hash": p["sha256_hash"],
                }
                for p in pages
            ],
        }

        # Ghi tệp manifest danh sách file lên Drive TRƯỚC KHI báo Đã nộp và cấp biên nhận!
        manifest_name = f"MANIFEST_{vd['submission_code']}_Lan{vd['version_no']:02d}.json"
        try:
            manifest_up = drive.upload_bytes(
                parent_id=raw_folder_id,
                filename=manifest_name,
                content=json.dumps(manifest_data, ensure_ascii=False, indent=2).encode("utf-8"),
                mime_type="application/json",
                overwrite_name=True,
            )
        except DriveAdapterError as exc:
            # Không báo thành công giả khi Drive lỗi!
            raise HTTPException(
                status_code=502,
                detail=f"Không ghi được biên bản danh sách ảnh lên Google Drive — bài CHƯA hoàn tất nộp, vui lòng bấm Thử lại: {exc}",
            ) from exc

        # Chấm tự động bằng code ngay lập tức (0s, 0 token) nếu đề có câu hỏi khách quan & học sinh nhập đáp án trực tiếp
        rubric = json.loads(vd["rubric_json"] or "{}")
        initial_grading_status = "DA_NOP_DU"
        auto_grade_result: dict[str, Any] | None = None
        if payload.direct_answers and (rubric.get("questions") or []):
            auto_grade_result = grade_objective_answers(rubric, payload.direct_answers)
            if auto_grade_result["needs_review"]:
                initial_grading_status = "CAN_XEM_LAI"
            elif vd["grading_mode"] == "AUTO_KEY" and auto_grade_result["complete"]:
                initial_grading_status = "DA_CHAM_NHAP"

        with db.connect() as conn:
            # Bỏ chọn phiên bản cũ, đánh dấu phiên bản mới là phiên bản được chọn để chấm (không trộn ảnh 2 lần!)
            conn.execute(
                "UPDATE submission_versions SET is_selected_for_grading = 0 WHERE submission_id = ?",
                (vd["sub_id"],),
            )
            conn.execute(
                """
                UPDATE submission_versions
                SET finalize_idempotency_key = ?,
                    upload_state = 'HOAN_TAT',
                    grading_status = ?,
                    is_selected_for_grading = 1,
                    is_late = ?,
                    uploaded_pages_count = ?,
                    blank_back_confirmed = ?,
                    missing_page_note = ?,
                    quality_warnings_json = ?,
                    direct_answers_json = ?,
                    receipt_code = ?,
                    manifest_drive_file_id = ?,
                    submitted_at = ?
                WHERE id = ?
                """,
                (
                    payload.idempotency_key,
                    initial_grading_status,
                    1 if is_late else 0,
                    len(pages),
                    1 if payload.blank_back_confirmed else 0,
                    payload.missing_page_note.strip(),
                    json.dumps(warnings_list, ensure_ascii=False),
                    json.dumps(payload.direct_answers, ensure_ascii=False),
                    receipt_code,
                    manifest_up.file_id,
                    now_s,
                    version_id,
                ),
            )
            conn.execute(
                "UPDATE submissions SET active_version_no = ?, updated_at = ? WHERE id = ?",
                (vd["version_no"], now_s, vd["sub_id"]),
            )

            if auto_grade_result is not None:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO grade_records (
                        submission_version_id, rubric_version_applied,
                        question_scores_json, annotations_json, total_score,
                        review_flag, review_reason, teacher_comment,
                        source_type, graded_by, graded_at
                    ) VALUES (?, ?, ?, '[]', ?, ?, ?, ?, 'CODE_AUTO', 'SYSTEM_CODE_KEY', ?)
                    """,
                    (
                        version_id,
                        int(vd["rubric_version"]),
                        json.dumps(auto_grade_result["question_scores"], ensure_ascii=False),
                        auto_grade_result["computed_score"],
                        1 if auto_grade_result["needs_review"] else 0,
                        "; ".join(it["detail"] for it in auto_grade_result["review_items"]),
                        "Đã đối chiếu tự động bằng khóa đáp án (Bản nháp chờ giáo viên duyệt công bố).",
                        now_s,
                    ),
                )
                for rev_it in auto_grade_result["review_items"]:
                    conn.execute(
                        """
                        INSERT INTO review_queue (
                            batch_id, submission_id, submission_version_id, source,
                            reason_code, detail, payload_json, resolved, created_at
                        ) VALUES (?, ?, ?, 'AUTO_GRADE_EQUIV', ?, ?, ?, 0, ?)
                        """,
                        (
                            vd["b_id"],
                            vd["sub_id"],
                            version_id,
                            rev_it["reason_code"],
                            rev_it["detail"],
                            json.dumps(rev_it, ensure_ascii=False),
                            now_s,
                        ),
                    )

            batch_full = dict(conn.execute("SELECT * FROM batches WHERE id = ?", (vd["b_id"],)).fetchone())
            sub_full = dict(conn.execute("SELECT * FROM submissions WHERE id = ?", (vd["sub_id"],)).fetchone())
            ver_full = dict(conn.execute("SELECT * FROM submission_versions WHERE id = ?", (version_id,)).fetchone())

        # Kích hoạt cổng tín hiệu chấm tức thì ngay khi bài đã nộp đủ (không phải chờ lịch 17h00!)
        trig_summary = dispatch_instant_submission_triggers(
            db=db,
            drive=drive,
            settings=settings,
            runtime_cfg=_get_runtime_cfg(),
            batch_row=batch_full,
            submission_row=sub_full,
            version_row=ver_full,
            pages=pages,
        )
        with db.connect() as conn:
            conn.execute(
                """
                UPDATE submission_versions
                SET ready_trigger_drive_file_id = ?, instant_trigger_status = ?
                WHERE id = ?
                """,
                (
                    trig_summary.get("ready_signal_file_id", ""),
                    json.dumps(trig_summary, ensure_ascii=False),
                    version_id,
                ),
            )

        return {
            "ok": True,
            "idempotent_replay": False,
            "status": "DA_NOP",
            "submission_code": vd["submission_code"],
            "version_no": vd["version_no"],
            "page_count": len(pages),
            "is_late": is_late,
            "receipt_code": receipt_code,
            "submitted_at": now_s,
            "identity_status": vd["identity_status"],
            "quality_warnings": warnings_list,
            "instant_trigger": trig_summary,
            "notice": "Mã biên nhận chỉ xác nhận đã nộp đủ ảnh, không phải mã mở điểm.",
        }

    # ========================================================================
    # 6. GIÁO VIÊN XEM BÀI, XÁC MINH DANH TÍNH, CHẤM BÀI, ĐỐI SOÁT & CÔNG BỐ (MỤC 4 ĐẶC TẢ)
    # ========================================================================
    @app.get("/api/teacher/dashboard")
    def teacher_dashboard(
        grade: str | None = None,
        class_name: str | None = None,
        chapter_code: str | None = None,
        lesson_code: str | None = None,
        batch_code: str | None = None,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        clauses = ["1=1"]
        params: list[Any] = []
        if grade:
            clauses.append("b.grade = ?")
            params.append(grade)
        if class_name:
            clauses.append("b.class_name = ?")
            params.append(class_name)
        if chapter_code:
            clauses.append("b.chapter_code = ?")
            params.append(chapter_code)
        if lesson_code:
            clauses.append("b.lesson_code = ?")
            params.append(lesson_code)
        if batch_code:
            clauses.append("b.batch_code = ?")
            params.append(batch_code)

        with db.connect() as conn:
            batches = [
                dict(r)
                for r in conn.execute(
                    f"SELECT b.* FROM batches b WHERE {' AND '.join(clauses)} ORDER BY b.id DESC",
                    params,
                ).fetchall()
            ]
            batch_ids = [int(b["id"]) for b in batches]
            if not batch_ids:
                return {
                    "metrics": {
                        "submitted_count": 0,
                        "not_submitted_count": 0,
                        "late_count": 0,
                        "missing_pages_count": 0,
                        "pending_identity_count": 0,
                        "needs_review_count": 0,
                        "draft_graded_count": 0,
                        "published_count": 0,
                    },
                    "rows": [],
                    "review_queue": [],
                }

            placeholders = ",".join("?" for _ in batch_ids)
            active_subs = [
                dict(r)
                for r in conn.execute(
                    f"""
                    SELECT s.id AS submission_id, s.submission_code, s.batch_id, s.student_id,
                           s.claimed_full_name, s.claimed_class_name, s.identity_status,
                           s.private_access_token_hint, s.active_version_no,
                           st.student_code,
                           b.batch_code, b.display_title, b.grade, b.class_name AS batch_class_name,
                           b.expected_pages, b.chapter_code, b.lesson_code,
                           sv.id AS version_id, sv.version_no, sv.grading_status, sv.is_late,
                           sv.uploaded_pages_count, sv.blank_back_confirmed, sv.missing_page_note,
                           sv.quality_warnings_json, sv.submitted_at, sv.receipt_code,
                           gr.total_score, gr.has_missing_or_unreadable_pages, gr.incomplete_reason,
                           gr.review_flag, gr.review_reason, gr.published_at, gr.source_type
                    FROM submissions s
                    JOIN batches b ON s.batch_id = b.id
                    JOIN submission_versions sv ON sv.submission_id = s.id AND sv.is_selected_for_grading = 1
                    LEFT JOIN students st ON s.student_id = st.id
                    LEFT JOIN grade_records gr ON gr.submission_version_id = sv.id
                    WHERE s.batch_id IN ({placeholders}) AND sv.upload_state = 'HOAN_TAT'
                    ORDER BY b.id DESC, s.claimed_full_name ASC, s.id ASC
                    """,
                    batch_ids,
                ).fetchall()
            ]

            # Đối chiếu danh sách lớp để tìm học sinh CHƯA NỘP cho từng đợt
            not_submitted_rows: list[dict[str, Any]] = []
            for b in batches:
                submitted_student_ids = {
                    int(r["student_id"])
                    for r in active_subs
                    if int(r["batch_id"]) == int(b["id"]) and r["student_id"] is not None
                }
                if b["class_name"] == "Tất cả":
                    roster = conn.execute(
                        "SELECT * FROM students WHERE grade = ? AND is_active = 1 ORDER BY class_name, full_name",
                        (b["grade"],),
                    ).fetchall()
                else:
                    roster = conn.execute(
                        "SELECT * FROM students WHERE grade = ? AND class_name = ? AND is_active = 1 ORDER BY full_name",
                        (b["grade"], b["class_name"]),
                    ).fetchall()
                for stu in roster:
                    if int(stu["id"]) not in submitted_student_ids:
                        not_submitted_rows.append(
                            {
                                "row_type": "NOT_SUBMITTED",
                                "batch_code": b["batch_code"],
                                "display_title": b["display_title"],
                                "grade": stu["grade"],
                                "class_name": stu["class_name"],
                                "student_id": stu["id"],
                                "student_code": stu["student_code"],
                                "full_name": stu["full_name"],
                                "submission_code": "",
                                "version_no": None,
                                "grading_status": "CHUA_NOP",
                                "identity_status": "DA_XAC_MINH",
                                "total_score": None,
                                "reason": "Chưa nộp bài",
                            }
                        )

            review_items = [
                dict(rq)
                for rq in conn.execute(
                    f"""
                    SELECT rq.*, b.batch_code
                    FROM review_queue rq
                    JOIN batches b ON rq.batch_id = b.id
                    WHERE rq.batch_id IN ({placeholders}) AND rq.resolved = 0
                    ORDER BY rq.id DESC
                    """,
                    batch_ids,
                ).fetchall()
            ]

        submitted_count = len(active_subs)
        late_count = sum(1 for r in active_subs if int(r["is_late"]) == 1)
        missing_pages_count = sum(
            1
            for r in active_subs
            if (int(r["uploaded_pages_count"]) + int(r["blank_back_confirmed"])) < int(r["expected_pages"])
            or bool(r.get("has_missing_or_unreadable_pages"))
        )
        pending_identity_count = sum(
            1 for r in active_subs if r["identity_status"] == "CHO_XAC_MINH_DANH_TINH"
        )
        needs_review_count = (
            sum(
                1
                for r in active_subs
                if r["grading_status"] == "CAN_XEM_LAI" or bool(r.get("review_flag"))
            )
            + len(review_items)
        )
        draft_graded_count = sum(
            1
            for r in active_subs
            if r["grading_status"] in ("DA_CHAM_NHAP", "DA_DOI_SOAT", "CO_BAN_SUA_CHO_CONG_BO_LAI")
        )
        published_count = sum(1 for r in active_subs if r["grading_status"] == "DA_CONG_BO")

        combined_rows: list[dict[str, Any]] = []
        for r in active_subs:
            combined_rows.append(
                {
                    "row_type": "SUBMITTED",
                    "submission_id": r["submission_id"],
                    "submission_code": r["submission_code"],
                    "version_id": r["version_id"],
                    "version_no": r["version_no"],
                    "batch_code": r["batch_code"],
                    "display_title": r["display_title"],
                    "grade": r["grade"],
                    "class_name": r["claimed_class_name"],
                    "student_id": r["student_id"],
                    "student_code": r["student_code"] or "(Chưa gắn mã HS)",
                    "full_name": r["claimed_full_name"],
                    "identity_status": r["identity_status"],
                    "private_access_token_hint": r["private_access_token_hint"],
                    "grading_status": r["grading_status"],
                    "is_late": bool(r["is_late"]),
                    "uploaded_pages_count": r["uploaded_pages_count"],
                    "expected_pages": r["expected_pages"],
                    "missing_page_note": r["missing_page_note"],
                    "quality_warnings": json.loads(r["quality_warnings_json"] or "[]"),
                    "submitted_at": r["submitted_at"],
                    "total_score": r["total_score"],
                    "has_missing_or_unreadable_pages": bool(r["has_missing_or_unreadable_pages"]),
                    "incomplete_reason": r["incomplete_reason"] or "",
                    "review_flag": bool(r["review_flag"]),
                    "review_reason": r["review_reason"] or "",
                    "source_type": r["source_type"] or "",
                    "published_at": r["published_at"],
                    "reason": r["incomplete_reason"] or r["review_reason"] or r["missing_page_note"] or "",
                }
            )
        combined_rows.extend(not_submitted_rows)

        return {
            "metrics": {
                "submitted_count": submitted_count,
                "not_submitted_count": len(not_submitted_rows),
                "late_count": late_count,
                "missing_pages_count": missing_pages_count,
                "pending_identity_count": pending_identity_count,
                "needs_review_count": needs_review_count,
                "draft_graded_count": draft_graded_count,
                "published_count": published_count,
            },
            "rows": combined_rows,
            "review_queue": review_items,
        }

    @app.get("/api/teacher/export-excel")
    def export_filtered_excel(
        grade: str | None = None,
        class_name: str | None = None,
        chapter_code: str | None = None,
        lesson_code: str | None = None,
        batch_code: str | None = None,
        save_to_drive: bool = False,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> StreamingResponse:
        dash = teacher_dashboard(
            grade=grade,
            class_name=class_name,
            chapter_code=chapter_code,
            lesson_code=lesson_code,
            batch_code=batch_code,
            _=teacher,
        )
        title_parts = [p for p in (batch_code, grade and f"Khoi_{grade}", class_name) if p]
        filter_label = "_".join(title_parts) or "Tat_ca"
        xlsx_bytes = export_gradebook_excel(dash["rows"], filter_title=filter_label)
        fname = f"Bang_diem_An_Phuc_{filter_label}_{now_vn().strftime('%Y%m%d_%H%M')}.xlsx"

        if save_to_drive and batch_code:
            with db.connect() as conn:
                b = conn.execute("SELECT drive_folder_tree_json FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
                if b:
                    tree = json.loads(b["drive_folder_tree_json"] or "{}")
                    excel_folder = (tree.get("subfolders") or {}).get("04_Bang_diem_Excel")
                    if excel_folder:
                        try:
                            drive.upload_bytes(
                                parent_id=excel_folder,
                                filename=fname,
                                content=xlsx_bytes,
                                mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                overwrite_name=True,
                            )
                        except DriveAdapterError:
                            pass

        return StreamingResponse(
            io.BytesIO(xlsx_bytes),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @app.get("/api/teacher/submissions/{submission_code}")
    def get_submission_detail_for_grading(
        submission_code: str,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Trả về đầy đủ tất cả các lần nộp (Lần 1, Lần 2...) tách biệt rõ ràng thời gian và ảnh từng lần,
        chỉ rõ phiên bản nào đang được chọn để chấm (is_selected_for_grading=1).
        """
        with db.connect() as conn:
            sub = conn.execute(
                """
                SELECT s.*, st.student_code, b.batch_code, b.display_title, b.rubric_json,
                       b.rubric_version, b.expected_pages, b.grade, b.class_name AS batch_class_name
                FROM submissions s
                JOIN batches b ON s.batch_id = b.id
                LEFT JOIN students st ON s.student_id = st.id
                WHERE s.submission_code = ?
                """,
                (submission_code,),
            ).fetchone()
            if not sub:
                raise HTTPException(status_code=404, detail="Không tìm thấy bài nộp.")
            sub_dict = dict(sub)
            sub_dict["rubric"] = json.loads(sub_dict["rubric_json"] or "{}")

            versions = [
                dict(v)
                for v in conn.execute(
                    """
                    SELECT * FROM submission_versions
                    WHERE submission_id = ? AND upload_state = 'HOAN_TAT'
                    ORDER BY version_no DESC
                    """,
                    (sub_dict["id"],),
                ).fetchall()
            ]
            for v in versions:
                v["quality_warnings"] = json.loads(v["quality_warnings_json"] or "[]")
                v["direct_answers"] = json.loads(v["direct_answers_json"] or "{}")
                v["pages"] = [
                    dict(p)
                    for p in conn.execute(
                        """
                        SELECT id, page_no, original_filename, width, height, blur_score,
                               rotation_deg, is_blurry, is_duplicate, drive_file_id, uploaded_at
                        FROM submission_pages
                        WHERE submission_version_id = ?
                        ORDER BY page_no
                        """,
                        (v["id"],),
                    ).fetchall()
                ]
                gr = conn.execute(
                    "SELECT * FROM grade_records WHERE submission_version_id = ?",
                    (v["id"],),
                ).fetchone()
                if gr:
                    gd = dict(gr)
                    gd["question_scores"] = json.loads(gd["question_scores_json"] or "{}")
                    gd["annotations"] = json.loads(gd["annotations_json"] or "[]")
                    v["grade_record"] = gd
                else:
                    v["grade_record"] = None
                v["publication_history"] = [
                    dict(h)
                    for h in conn.execute(
                        "SELECT * FROM publication_history WHERE submission_version_id = ? ORDER BY id DESC",
                        (v["id"],),
                    ).fetchall()
                ]

        return {"submission": sub_dict, "versions": versions}

    @app.get("/api/teacher/submissions/{submission_code}/versions/{version_no}/pages/{page_no}/image")
    def get_submission_page_image_for_teacher(
        submission_code: str,
        version_no: int,
        page_no: int,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> FileResponse:
        with db.connect() as conn:
            row = conn.execute(
                """
                SELECT sp.local_path, sp.mime_type
                FROM submission_pages sp
                JOIN submission_versions sv ON sp.submission_version_id = sv.id
                JOIN submissions s ON sv.submission_id = s.id
                WHERE s.submission_code = ? AND sv.version_no = ? AND sp.page_no = ?
                """,
                (submission_code, version_no, page_no),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Không tìm thấy ảnh trang bài làm.")
        return FileResponse(path=row["local_path"], media_type=row["mime_type"])

    @app.post("/api/teacher/submissions/{submission_code}/verify-identity")
    def verify_student_identity_and_optionally_link_roster(
        submission_code: str,
        payload: VerifyIdentityPayload,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Giáo viên xác minh danh tính người nộp (gắn vào đúng Mã HS trong danh sách lớp hoặc xác nhận học sinh mới)
        và có thể cấp mã xem riêng an toàn.
        """
        now_s = now_vn_iso()
        with db.connect() as conn:
            sub = conn.execute(
                "SELECT * FROM submissions WHERE submission_code = ?",
                (submission_code,),
            ).fetchone()
            if not sub:
                raise HTTPException(status_code=404, detail="Không tìm thấy bài nộp.")

            if payload.student_id is not None:
                stu = conn.execute(
                    "SELECT * FROM students WHERE id = ? AND is_active = 1",
                    (payload.student_id,),
                ).fetchone()
                if not stu:
                    raise HTTPException(status_code=400, detail="Không tìm thấy học sinh trong danh sách lớp.")
                conflict = conn.execute(
                    "SELECT id FROM submissions WHERE batch_id = ? AND student_id = ? AND id != ?",
                    (sub["batch_id"], stu["id"], sub["id"]),
                ).fetchone()
                if conflict:
                    raise HTTPException(
                        status_code=400,
                        detail="Học sinh này đã có một hồ sơ bài nộp riêng khác trong cùng đợt — không tự động gộp đè!",
                    )
                conn.execute(
                    """
                    UPDATE submissions
                    SET student_id = ?, claimed_full_name = ?, claimed_class_name = ?,
                        identity_status = 'DA_XAC_MINH', verified_by = ?, verified_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        stu["id"],
                        stu["full_name"],
                        stu["class_name"],
                        teacher["id"],
                        now_s,
                        now_s,
                        sub["id"],
                    ),
                )
            elif payload.confirm_unlisted_verified:
                conn.execute(
                    """
                    UPDATE submissions
                    SET identity_status = 'DA_XAC_MINH', verified_by = ?, verified_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (teacher["id"], now_s, now_s, sub["id"]),
                )
            else:
                raise HTTPException(status_code=400, detail="Hãy chọn học sinh khớp danh sách lớp hoặc tích xác nhận danh tính.")
        return {"ok": True, "identity_status": "DA_XAC_MINH"}

    @app.post("/api/teacher/submissions/{submission_code}/issue-private-view-token")
    def issue_private_view_token(
        submission_code: str,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Cấp mã xem bài riêng (entropy cao) CHỈ SAU KHI giáo viên đã xác minh danh tính người nộp.
        """
        with db.connect() as conn:
            sub = conn.execute(
                "SELECT * FROM submissions WHERE submission_code = ?",
                (submission_code,),
            ).fetchone()
            if not sub:
                raise HTTPException(status_code=404, detail="Không tìm thấy bài nộp.")
            if sub["identity_status"] != "DA_XAC_MINH":
                raise HTTPException(
                    status_code=400,
                    detail="Phải xác minh danh tính học sinh trước khi cấp mã xem điểm & bài chấm riêng!",
                )
            raw_token = generate_private_view_token()
            hint = f"{raw_token[:8]}...{raw_token[-4:]}"
            conn.execute(
                """
                UPDATE submissions
                SET private_access_token_hash = ?, private_access_token_hint = ?,
                    private_token_issued_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (sha256_text(raw_token), hint, now_vn_iso(), now_vn_iso(), sub["id"]),
            )
        return {
            "ok": True,
            "submission_code": submission_code,
            "private_view_token": raw_token,
            "hint": hint,
            "note": "Gửi riêng mã này cho đúng học sinh đã xác minh. Máy chủ chỉ lưu bản băm SHA-256.",
        }

    @app.post("/api/teacher/submissions/{submission_code}/versions/{version_no}/grade")
    def save_teacher_draft_grade(
        submission_code: str,
        version_no: int,
        payload: ManualGradePayload,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Giáo viên chấm bài nháp / đối soát trên một phiên bản cụ thể:
        - Câu bỏ trống rõ ràng (BO_TRONG_RO_RANG -> 0đ) và trang thiếu/không đọc được (THIEU_TRANG_HOAC_MO -> điểm trống, KHÔNG tự cho 0) tách bạch rõ.
        - Tự động kết xuất PDF đã chấm riêng (mở rộng lề trắng, khoanh viền rỗng xanh/đỏ, giữ nguyên ảnh gốc) vào 03_Bai_da_cham.
        - Nếu chấm vào phiên bản cũ (không còn là is_selected_for_grading=1), chặn nâng lên công bố và tuyệt đối không ảnh hưởng phiên bản mới!
        - Nếu sửa bài ĐÃ CÔNG BỐ: bảo toàn bản công bố cũ, ghi lịch sử chỉnh sửa và chuyển sang CO_BAN_SUA_CHO_CONG_BO_LAI.
        """
        now_s = now_vn_iso()
        with db.connect() as conn:
            row = conn.execute(
                """
                SELECT sv.*, s.id AS sub_id, s.submission_code, s.claimed_full_name, s.claimed_class_name,
                       s.active_version_no,
                       b.id AS b_id, b.batch_code, b.rubric_version, b.drive_folder_tree_json
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                JOIN batches b ON s.batch_id = b.id
                WHERE s.submission_code = ? AND sv.version_no = ? AND sv.upload_state = 'HOAN_TAT'
                """,
                (submission_code, version_no),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản bài nộp.")
            vd = dict(row)

            # Bảo vệ Ca nghiệm thu 4: Nếu học sinh đã nộp phiên bản mới hơn, không cho phép ghi điểm chính thức lên phiên bản cũ làm đè bản mới!
            if int(vd["is_selected_for_grading"]) != 1:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Phiên bản Lần {version_no} đã cũ (học sinh đã nộp Lần {vd['active_version_no']}). "
                        "Bản chấm của lần cũ không được phép thay thế hay xuất hiện dưới lần nộp mới!"
                    ),
                )

            pages = [
                dict(p)
                for p in conn.execute(
                    "SELECT * FROM submission_pages WHERE submission_version_id = ? ORDER BY page_no",
                    (vd["id"],),
                ).fetchall()
            ]
            old_gr = conn.execute(
                "SELECT * FROM grade_records WHERE submission_version_id = ?",
                (vd["id"],),
            ).fetchone()
            old_gr_dict = dict(old_gr) if old_gr else None

        # Kiểm tra câu thiếu ảnh / không đọc được -> KHÔNG tự cho 0!
        has_missing_unreadable = payload.has_missing_or_unreadable_pages
        for _, qinfo in (payload.question_scores or {}).items():
            if isinstance(qinfo, dict) and qinfo.get("status") == "THIEU_TRANG_HOAC_MO":
                has_missing_unreadable = True
                if qinfo.get("score") == 0 and not qinfo.get("explicit_zero_for_blank"):
                    qinfo["score"] = None

        effective_total: float | None = payload.total_score
        if has_missing_unreadable or payload.review_flag:
            # Khi thiếu trang / mờ không đọc được -> không tự quy thành 0 điểm chốt!
            if has_missing_unreadable and effective_total == 0.0:
                effective_total = None

        graded_pdf_local = old_gr_dict["graded_pdf_local_path"] if old_gr_dict else ""
        graded_pdf_drive = old_gr_dict["graded_pdf_drive_file_id"] if old_gr_dict else ""

        tree = json.loads(vd["drive_folder_tree_json"] or "{}")
        graded_folder_id = (tree.get("subfolders") or {}).get("03_Bai_da_cham") or ""

        if payload.generate_annotated_pdf and pages:
            pdf_bytes = render_graded_pdf(
                pages=pages,
                annotations=payload.annotations,
                summary_header={
                    "batch_code": vd["batch_code"],
                    "student_name": vd["claimed_full_name"],
                    "class_name": vd["claimed_class_name"],
                    "version_no": version_no,
                    "total_score": effective_total,
                },
                question_scores=payload.question_scores,
                teacher_comment=payload.teacher_comment,
            )
            pdf_dir = settings.uploads_dir / "graded_pdfs" / vd["batch_code"]
            pdf_dir.mkdir(parents=True, exist_ok=True)
            pdf_name = f"BAI_DA_CHAM_{submission_code}_Lan{version_no:02d}.pdf"
            local_pdf_p = pdf_dir / pdf_name
            local_pdf_p.write_bytes(pdf_bytes)
            graded_pdf_local = str(local_pdf_p)

            if graded_folder_id:
                try:
                    up_pdf = drive.upload_bytes(
                        parent_id=graded_folder_id,
                        filename=pdf_name,
                        content=pdf_bytes,
                        mime_type="application/pdf",
                        overwrite_name=True,
                    )
                    graded_pdf_drive = up_pdf.file_id
                except DriveAdapterError as exc:
                    raise HTTPException(status_code=502, detail=f"Lỗi lưu PDF đã chấm lên Drive: {exc}") from exc

        was_published = vd["grading_status"] in ("DA_CONG_BO", "CO_BAN_SUA_CHO_CONG_BO_LAI") and bool(
            old_gr_dict and old_gr_dict.get("published_at")
        )
        if was_published:
            next_status = "CO_BAN_SUA_CHO_CONG_BO_LAI"
        elif payload.review_flag or has_missing_unreadable:
            next_status = "CAN_XEM_LAI"
        elif payload.mark_reconciled:
            next_status = "DA_DOI_SOAT"
        else:
            next_status = "DA_CHAM_NHAP"

        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO grade_records (
                    submission_version_id, rubric_version_applied,
                    question_scores_json, annotations_json, total_score,
                    has_missing_or_unreadable_pages, incomplete_reason,
                    review_flag, review_reason, teacher_comment,
                    graded_pdf_local_path, graded_pdf_drive_file_id,
                    source_type, graded_by, graded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'TEACHER_MANUAL', ?, ?)
                ON CONFLICT(submission_version_id) DO UPDATE SET
                    rubric_version_applied = excluded.rubric_version_applied,
                    question_scores_json = excluded.question_scores_json,
                    annotations_json = excluded.annotations_json,
                    total_score = excluded.total_score,
                    has_missing_or_unreadable_pages = excluded.has_missing_or_unreadable_pages,
                    incomplete_reason = excluded.incomplete_reason,
                    review_flag = excluded.review_flag,
                    review_reason = excluded.review_reason,
                    teacher_comment = excluded.teacher_comment,
                    graded_pdf_local_path = excluded.graded_pdf_local_path,
                    graded_pdf_drive_file_id = excluded.graded_pdf_drive_file_id,
                    source_type = 'TEACHER_MANUAL',
                    graded_by = excluded.graded_by,
                    graded_at = excluded.graded_at
                """,
                (
                    vd["id"],
                    int(vd["rubric_version"]),
                    json.dumps(payload.question_scores, ensure_ascii=False),
                    json.dumps(payload.annotations, ensure_ascii=False),
                    effective_total,
                    1 if has_missing_unreadable else 0,
                    payload.incomplete_reason.strip(),
                    1 if payload.review_flag else 0,
                    payload.review_reason.strip(),
                    payload.teacher_comment.strip(),
                    graded_pdf_local,
                    graded_pdf_drive,
                    teacher["full_name"],
                    now_s,
                ),
            )
            conn.execute(
                "UPDATE submission_versions SET grading_status = ? WHERE id = ?",
                (next_status, vd["id"]),
            )

            if was_published and old_gr_dict:
                conn.execute(
                    """
                    INSERT INTO publication_history (
                        submission_version_id, action,
                        old_score, new_score, old_comment, new_comment,
                        old_pdf_drive_id, new_pdf_drive_id, note, actor_name, created_at
                    ) VALUES (?, 'EDIT_AFTER_PUBLISH', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vd["id"],
                        old_gr_dict.get("published_score_snapshot"),
                        effective_total,
                        old_gr_dict.get("published_comment_snapshot") or "",
                        payload.teacher_comment.strip(),
                        old_gr_dict.get("published_pdf_drive_id_snapshot") or "",
                        graded_pdf_drive,
                        payload.edit_note.strip() or "Giáo viên chỉnh sửa bản chấm (chờ công bố lại)",
                        teacher["full_name"],
                        now_s,
                    ),
                )

        return {
            "ok": True,
            "grading_status": next_status,
            "total_score": effective_total,
            "graded_pdf_drive_file_id": graded_pdf_drive,
            "requires_republish": was_published,
        }

    @app.post("/api/teacher/submissions/{submission_code}/versions/{version_no}/attach-graded-pdf")
    async def attach_external_graded_pdf(
        submission_code: str,
        version_no: int,
        file: UploadFile = File(...),
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        raw = await file.read()
        if not raw or not (file.filename or "").lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Vui lòng tải lên tệp PDF hợp lệ.")

        now_s = now_vn_iso()
        with db.connect() as conn:
            row = conn.execute(
                """
                SELECT sv.*, b.batch_code, b.rubric_version, b.drive_folder_tree_json
                FROM submission_versions sv
                JOIN submissions s ON sv.submission_id = s.id
                JOIN batches b ON s.batch_id = b.id
                WHERE s.submission_code = ? AND sv.version_no = ?
                """,
                (submission_code, version_no),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản bài nộp.")
            if int(row["is_selected_for_grading"]) != 1:
                raise HTTPException(status_code=409, detail="Không đính kèm PDF chấm mới vào phiên bản nộp đã cũ.")

        pdf_dir = settings.uploads_dir / "graded_pdfs" / row["batch_code"]
        pdf_dir.mkdir(parents=True, exist_ok=True)
        pdf_name = f"BAI_DA_CHAM_DINH_KEM_{submission_code}_Lan{version_no:02d}.pdf"
        local_p = pdf_dir / pdf_name
        local_p.write_bytes(raw)

        drv_id = ""
        tree = json.loads(row["drive_folder_tree_json"] or "{}")
        graded_folder = (tree.get("subfolders") or {}).get("03_Bai_da_cham")
        if graded_folder:
            up = drive.upload_bytes(
                parent_id=graded_folder,
                filename=pdf_name,
                content=raw,
                mime_type="application/pdf",
                overwrite_name=True,
            )
            drv_id = up.file_id

        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO grade_records (
                    submission_version_id, rubric_version_applied,
                    graded_pdf_local_path, graded_pdf_drive_file_id,
                    source_type, graded_by, graded_at
                ) VALUES (?, ?, ?, ?, 'TEACHER_MANUAL', ?, ?)
                ON CONFLICT(submission_version_id) DO UPDATE SET
                    graded_pdf_local_path = excluded.graded_pdf_local_path,
                    graded_pdf_drive_file_id = excluded.graded_pdf_drive_file_id,
                    graded_by = excluded.graded_by,
                    graded_at = excluded.graded_at
                """,
                (row["id"], row["rubric_version"], str(local_p), drv_id, teacher["full_name"], now_s),
            )
        return {"ok": True, "graded_pdf_drive_file_id": drv_id}

    @app.get("/api/teacher/submissions/{submission_code}/versions/{version_no}/graded-pdf")
    def preview_graded_pdf_for_teacher(
        submission_code: str,
        version_no: int,
        _: dict[str, Any] = Depends(require_teacher),
    ) -> FileResponse:
        with db.connect() as conn:
            row = conn.execute(
                """
                SELECT gr.graded_pdf_local_path
                FROM grade_records gr
                JOIN submission_versions sv ON gr.submission_version_id = sv.id
                JOIN submissions s ON sv.submission_id = s.id
                WHERE s.submission_code = ? AND sv.version_no = ?
                """,
                (submission_code, version_no),
            ).fetchone()
            if not row or not row["graded_pdf_local_path"] or not Path(row["graded_pdf_local_path"]).exists():
                raise HTTPException(status_code=404, detail="Chưa có tệp PDF đã chấm cho phiên bản này.")
        return FileResponse(
            path=row["graded_pdf_local_path"],
            media_type="application/pdf",
            filename=f"{submission_code}_Lan{version_no}.pdf",
            content_disposition_type="inline",
        )

    def _publish_single_version_in_tx(
        conn: Any,
        sub_row: dict[str, Any],
        ver_row: dict[str, Any],
        gr_row: dict[str, Any],
        actor_name: str,
    ) -> None:
        if sub_row["identity_status"] != "DA_XAC_MINH":
            raise HTTPException(
                status_code=400,
                detail=f"Bài {sub_row['submission_code']} chưa xác minh danh tính người nộp ('Đã nộp đủ' không đồng nghĩa 'đã xác minh').",
            )
        if int(ver_row["is_selected_for_grading"]) != 1:
            raise HTTPException(status_code=409, detail="Không được công bố phiên bản nộp cũ!")
        if gr_row["total_score"] is None or int(gr_row["review_flag"]) == 1 or int(gr_row["has_missing_or_unreadable_pages"]) == 1:
            raise HTTPException(
                status_code=400,
                detail=f"Bài {sub_row['submission_code']} chưa chốt điểm hoặc còn vướng Cần xem lại / Thiếu ảnh.",
            )

        now_s = now_vn_iso()
        is_republish = ver_row["grading_status"] == "CO_BAN_SUA_CHO_CONG_BO_LAI" or bool(gr_row.get("published_at"))
        action = "REPUBLISH" if is_republish else "PUBLISH"

        conn.execute(
            """
            INSERT INTO publication_history (
                submission_version_id, action,
                old_score, new_score, old_comment, new_comment,
                old_pdf_drive_id, new_pdf_drive_id, note, actor_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ver_row["id"],
                action,
                gr_row.get("published_score_snapshot"),
                gr_row["total_score"],
                gr_row.get("published_comment_snapshot") or "",
                gr_row["teacher_comment"] or "",
                gr_row.get("published_pdf_drive_id_snapshot") or "",
                gr_row["graded_pdf_drive_file_id"] or "",
                "Công bố lại bản chỉnh sửa" if is_republish else "Công bố điểm chính thức",
                actor_name,
                now_s,
            ),
        )
        conn.execute(
            """
            UPDATE grade_records
            SET published_score_snapshot = total_score,
                published_comment_snapshot = teacher_comment,
                published_pdf_path_snapshot = graded_pdf_local_path,
                published_pdf_drive_id_snapshot = graded_pdf_drive_file_id,
                published_at = ?,
                published_by = ?
            WHERE id = ?
            """,
            (now_s, actor_name, gr_row["id"]),
        )
        conn.execute(
            "UPDATE submission_versions SET grading_status = 'DA_CONG_BO' WHERE id = ?",
            (ver_row["id"],),
        )

    @app.post("/api/teacher/submissions/{submission_code}/publish")
    def publish_single_submission(
        submission_code: str,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        with db.connect() as conn:
            sub = conn.execute("SELECT * FROM submissions WHERE submission_code = ?", (submission_code,)).fetchone()
            if not sub:
                raise HTTPException(status_code=404, detail="Không tìm thấy bài nộp.")
            ver = conn.execute(
                "SELECT * FROM submission_versions WHERE submission_id = ? AND is_selected_for_grading = 1",
                (sub["id"],),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=400, detail="Không có phiên bản đang chọn chấm.")
            gr = conn.execute(
                "SELECT * FROM grade_records WHERE submission_version_id = ?",
                (ver["id"],),
            ).fetchone()
            if not gr:
                raise HTTPException(status_code=400, detail="Bài chưa được chấm nháp.")
            _publish_single_version_in_tx(conn, dict(sub), dict(ver), dict(gr), teacher["full_name"])
        return {"ok": True, "submission_code": submission_code, "grading_status": "DA_CONG_BO"}

    @app.post("/api/teacher/batches/{batch_code}/publish-approved")
    def publish_all_approved_in_batch(
        batch_code: str,
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """Công bố hàng loạt các bài đã duyệt/đối soát, đã xác minh danh tính và đủ điểm trong đợt."""
        published: list[str] = []
        skipped: list[dict[str, str]] = []
        with db.connect() as conn:
            b = conn.execute("SELECT id FROM batches WHERE batch_code = ?", (batch_code,)).fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Không tìm thấy đợt bài.")
            candidates = conn.execute(
                """
                SELECT s.*, sv.id AS ver_id
                FROM submissions s
                JOIN submission_versions sv ON sv.submission_id = s.id AND sv.is_selected_for_grading = 1
                WHERE s.batch_id = ? AND sv.grading_status IN ('DA_CHAM_NHAP', 'DA_DOI_SOAT', 'CO_BAN_SUA_CHO_CONG_BO_LAI')
                """,
                (b["id"],),
            ).fetchall()

            for c in candidates:
                ver = conn.execute("SELECT * FROM submission_versions WHERE id = ?", (c["ver_id"],)).fetchone()
                gr = conn.execute("SELECT * FROM grade_records WHERE submission_version_id = ?", (c["ver_id"],)).fetchone()
                if not gr:
                    continue
                try:
                    _publish_single_version_in_tx(conn, dict(c), dict(ver), dict(gr), teacher["full_name"])
                    published.append(c["submission_code"])
                except HTTPException as exc:
                    skipped.append({"submission_code": c["submission_code"], "reason": str(exc.detail)})

        return {"ok": True, "published_count": len(published), "published": published, "skipped": skipped}

    @app.post("/api/teacher/batches/{batch_code}/import-external-grades")
    async def import_external_gradebook_or_json(
        batch_code: str,
        file: UploadFile = File(...),
        teacher: dict[str, Any] = Depends(require_teacher),
    ) -> dict[str, Any]:
        """
        Đợt 2: Nhập bảng điểm / gói đối soát ngoài bằng Excel (.xlsx), CSV (.csv) hoặc JSON (.json)
        bắt buộc khớp bộ 3 khóa batch_code + submission_code + version_no (+ rubric_version).
        """
        raw = await file.read()
        fname = (file.filename or "").lower()
        records: list[dict[str, Any]] = []

        if fname.endswith(".json"):
            parsed = json.loads(raw.decode("utf-8-sig"))
            records = parsed if isinstance(parsed, list) else (parsed.get("records") or [])
        elif fname.endswith((".xlsx", ".xlsm")):
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if rows:
                hdr = [str(h or "").strip() for h in rows[0]]
                for r in rows[1:]:
                    if any(r):
                        records.append({hdr[i]: (r[i] if i < len(r) else None) for i in range(len(hdr))})
        else:
            txt = raw.decode("utf-8-sig", errors="replace")
            for r in csv.DictReader(io.StringIO(txt)):
                records.append(dict(r))

        res = reconcile_external_grades(
            db=db,
            drive=drive,
            expected_batch_code=batch_code,
            records=records,
            actor_name=teacher["full_name"],
        )
        return {"ok": True, **res}

    # ========================================================================
    # 7. HỌC SINH XEM 'BÀI CỦA EM' (KIỂM TRA QUYỀN NGHIÊM NGẶT TRÊN MÁY CHỦ - CA NGHIỆM THU 3 & 4)
    # ========================================================================
    def _authorize_student_view_submission(
        conn: Any,
        request: Request,
        submission_code: str,
        private_view_token: str | None,
    ) -> dict[str, Any]:
        # Chặn tuyệt đối nếu ai đó truyền Mã biên nhận (BN-...) để mở điểm!
        if private_view_token and private_view_token.strip().upper().startswith("BN-"):
            raise HTTPException(
                status_code=403,
                detail="Mã biên nhận (BN-...) chỉ dùng để chứng nhận đã nộp bài, KHÔNG có quyền xem điểm hay mở tệp bài làm!",
            )

        sub = conn.execute(
            """
            SELECT s.*, b.batch_code, b.display_title, b.subject, b.grade, b.chapter_title, b.lesson_title
            FROM submissions s
            JOIN batches b ON s.batch_id = b.id
            WHERE s.submission_code = ?
            """,
            (submission_code.strip(),),
        ).fetchone()
        if not sub:
            raise HTTPException(status_code=403, detail="Không có quyền truy cập hoặc mã bài không hợp lệ.")
        sd = dict(sub)

        if sd["identity_status"] != "DA_XAC_MINH":
            raise HTTPException(
                status_code=403,
                detail="Bài nộp đang chờ giáo viên xác minh danh tính — chưa cấp quyền mở kết quả.",
            )

        student = optional_student(request)
        if student and sd["student_id"] is not None and int(student["id"]) == int(sd["student_id"]):
            return sd

        if private_view_token and sd["private_access_token_hash"]:
            if sha256_text(private_view_token.strip()) == sd["private_access_token_hash"]:
                return sd

        raise HTTPException(
            status_code=403,
            detail="Từ chối truy cập: Em chỉ được xem bài của chính tài khoản đã xác minh hoặc bằng mã xem riêng do giáo viên cấp.",
        )

    @app.get("/api/student/my-submissions")
    def list_authenticated_student_submissions(request: Request) -> dict[str, Any]:
        student = optional_student(request)
        if not student:
            raise HTTPException(status_code=401, detail="Hãy đăng nhập tài khoản học sinh hoặc dùng mã xem bài riêng.")

        with db.connect() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT s.submission_code, s.identity_status, s.active_version_no,
                           b.batch_code, b.display_title, b.subject, b.grade, b.due_at_iso,
                           sv.version_no, sv.grading_status, sv.submitted_at, sv.uploaded_pages_count,
                           gr.published_score_snapshot, gr.published_comment_snapshot, gr.published_at
                    FROM submissions s
                    JOIN batches b ON s.batch_id = b.id
                    JOIN submission_versions sv ON sv.submission_id = s.id AND sv.is_selected_for_grading = 1
                    LEFT JOIN grade_records gr ON gr.submission_version_id = sv.id
                    WHERE s.student_id = ? AND sv.upload_state = 'HOAN_TAT'
                    ORDER BY sv.submitted_at DESC
                    """,
                    (student["id"],),
                ).fetchall()
            ]

        items: list[dict[str, Any]] = []
        for r in rows:
            is_pub = r["grading_status"] in ("DA_CONG_BO", "CO_BAN_SUA_CHO_CONG_BO_LAI") and bool(r["published_at"])
            items.append(
                {
                    "submission_code": r["submission_code"],
                    "batch_code": r["batch_code"],
                    "display_title": r["display_title"],
                    "subject": r["subject"],
                    "grade": r["grade"],
                    "version_no": r["version_no"],
                    "submitted_at": r["submitted_at"],
                    "uploaded_pages_count": r["uploaded_pages_count"],
                    "is_published": is_pub,
                    "student_facing_status": "Đã công bố kết quả" if is_pub else "Đã nộp — Đang chờ thầy/cô chấm & công bố",
                    # TUYỆT ĐỐI KHÔNG RÒ RỈ ĐIỂM NHÁP KHI CHƯA CÔNG BỐ!
                    "official_score": r["published_score_snapshot"] if is_pub else None,
                    "teacher_comment": r["published_comment_snapshot"] if is_pub else None,
                    "published_at": r["published_at"] if is_pub else None,
                }
            )
        return {"submissions": items}

    @app.get("/api/student/my-submissions/{submission_code}")
    def view_single_student_submission(
        submission_code: str,
        request: Request,
        x_private_view_token: str | None = Header(default=None),
        view_token: str | None = Query(default=None),
    ) -> dict[str, Any]:
        tok = x_private_view_token or view_token
        with db.connect() as conn:
            sd = _authorize_student_view_submission(conn, request, submission_code, tok)
            ver = conn.execute(
                """
                SELECT * FROM submission_versions
                WHERE submission_id = ? AND is_selected_for_grading = 1 AND upload_state = 'HOAN_TAT'
                """,
                (sd["id"],),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Chưa có phiên bản bài nộp hoàn tất.")
            gr = conn.execute(
                "SELECT * FROM grade_records WHERE submission_version_id = ?",
                (ver["id"],),
            ).fetchone()

        is_pub = ver["grading_status"] in ("DA_CONG_BO", "CO_BAN_SUA_CHO_CONG_BO_LAI") and bool(
            gr and gr["published_at"]
        )
        return {
            "submission_code": sd["submission_code"],
            "batch_code": sd["batch_code"],
            "display_title": sd["display_title"],
            "student_name": sd["claimed_full_name"],
            "class_name": sd["claimed_class_name"],
            "version_no": ver["version_no"],
            "submitted_at": ver["submitted_at"],
            "is_published": is_pub,
            "student_facing_status": "Đã công bố kết quả" if is_pub else "Đã nộp — Chưa công bố điểm",
            "official_score": gr["published_score_snapshot"] if (is_pub and gr) else None,
            "teacher_comment": gr["published_comment_snapshot"] if (is_pub and gr) else None,
            "published_at": gr["published_at"] if (is_pub and gr) else None,
            "has_graded_pdf": bool(is_pub and gr and gr["published_pdf_path_snapshot"]),
        }

    @app.get("/api/student/my-submissions/{submission_code}/graded-pdf")
    def download_published_graded_pdf_for_student(
        submission_code: str,
        request: Request,
        x_private_view_token: str | None = Header(default=None),
        view_token: str | None = Query(default=None),
    ) -> FileResponse:
        """
        Kiểm tra quyền trên máy chủ MỖI KHI mở/tải tệp PDF bài đã chấm.
        Không dùng link Google Drive công khai, không chấp nhận mã biên nhận hay họ tên/lớp!
        """
        tok = x_private_view_token or view_token
        with db.connect() as conn:
            sd = _authorize_student_view_submission(conn, request, submission_code, tok)
            ver = conn.execute(
                "SELECT * FROM submission_versions WHERE submission_id = ? AND is_selected_for_grading = 1",
                (sd["id"],),
            ).fetchone()
            if not ver:
                raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản bài nộp.")
            gr = conn.execute(
                "SELECT * FROM grade_records WHERE submission_version_id = ?",
                (ver["id"],),
            ).fetchone()

        is_pub = ver["grading_status"] in ("DA_CONG_BO", "CO_BAN_SUA_CHO_CONG_BO_LAI") and bool(
            gr and gr["published_at"]
        )
        if not is_pub or not gr or not gr["published_pdf_path_snapshot"]:
            raise HTTPException(status_code=403, detail="Bài chấm chưa được công bố hoặc chưa có tệp PDF công bố.")

        pdf_p = Path(gr["published_pdf_path_snapshot"])
        if not pdf_p.exists():
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp PDF đã công bố trên máy chủ.")

        return FileResponse(
            path=str(pdf_p),
            media_type="application/pdf",
            filename=f"Bai_da_cham_{submission_code}_Lan{ver['version_no']}.pdf",
            content_disposition_type="inline",
        )

    # Gắn API V2.0 (Đọc CAY_THU_MUC, cây thư mục tự động, đăng nhập theo khối/lớp, đối chiếu AI, chấm lại)
    from .v2_routes import create_v2_router
    app.include_router(create_v2_router(db, settings))

    # Phục vụ giao diện React đã build (nếu có thư mục frontend/dist)
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint không tồn tại.")
            candidate = (dist_dir / full_path).resolve()
            if full_path and str(candidate).startswith(str(dist_dir.resolve())) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
