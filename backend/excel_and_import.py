from __future__ import annotations

import csv
import io
import json
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from .config import now_vn_iso
from .database import DatabaseManager
from .drive_adapter import BaseDriveAdapter, DriveAdapterError
from .security import hash_password


def parse_roster_file(filename: str, raw_bytes: bytes) -> list[dict[str, str]]:
    """
    Nhập danh sách học sinh tối thiểu từ Excel (.xlsx) hoặc CSV (.csv).
    Các cột hỗ trợ: student_code (Mã HS), full_name (Họ và tên), grade (Khối),
    class_name (Lớp), login_code (Tài khoản đăng nhập), pin (Mật khẩu/PIN khởi tạo).
    Hai học sinh trùng họ tên vẫn tách biệt hoàn toàn nhờ student_code riêng.
    """
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else "csv"
    rows_raw: list[dict[str, Any]] = []

    if ext in ("xlsx", "xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            return []
        headers = [str(c or "").strip().lower() for c in all_rows[0]]
        for r in all_rows[1:]:
            if not any(r):
                continue
            rows_raw.append({headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))})
    else:
        text = ""
        for enc in ("utf-8-sig", "utf-8", "cp1258", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            rows_raw.append({str(k or "").strip().lower(): v for k, v in r.items()})

    alias_map = {
        "student_code": ("student_code", "ma_hs", "mã hs", "mahs", "ma hoc sinh", "mã học sinh"),
        "full_name": ("full_name", "ho_ten", "họ và tên", "ho va ten", "họ tên", "ten"),
        "grade": ("grade", "khoi", "khối"),
        "class_name": ("class_name", "lop", "lớp"),
        "login_code": ("login_code", "tai_khoan", "tài khoản", "username"),
        "pin": ("pin", "mat_khau", "mật khẩu", "password"),
    }

    def _pick(d: dict[str, Any], key: str) -> str:
        for alias in alias_map[key]:
            if alias in d and d[alias] is not None and str(d[alias]).strip() != "":
                return str(d[alias]).strip()
        return ""

    parsed: list[dict[str, str]] = []
    for idx, r in enumerate(rows_raw, start=1):
        code = _pick(r, "student_code")
        name = _pick(r, "full_name")
        grade = _pick(r, "grade")
        cls = _pick(r, "class_name")
        if not name or not cls:
            continue
        if not grade:
            digits = "".join(ch for ch in cls if ch.isdigit())
            grade = digits[:2] if digits.startswith("1") and len(digits) >= 2 else (digits[:1] or "6")
        if not code:
            code = f"HS_{cls}_{idx:03d}"
        login_code = _pick(r, "login_code") or code.lower()
        pin = _pick(r, "pin") or "123456"
        parsed.append(
            {
                "student_code": code,
                "full_name": name,
                "grade": grade,
                "class_name": cls,
                "login_code": login_code,
                "pin": pin,
            }
        )
    return parsed


def import_students_into_db(db: DatabaseManager, rows: list[dict[str, str]]) -> dict[str, int]:
    now = now_vn_iso()
    inserted = 0
    updated = 0
    with db.connect() as conn:
        for r in rows:
            existing = conn.execute(
                "SELECT id FROM students WHERE student_code = ?",
                (r["student_code"],),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE students
                    SET full_name = ?, grade = ?, class_name = ?, login_code = ?, pin_hash = ?, is_active = 1
                    WHERE id = ?
                    """,
                    (
                        r["full_name"],
                        r["grade"],
                        r["class_name"],
                        r["login_code"],
                        hash_password(r["pin"]),
                        existing["id"],
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO students (
                        student_code, full_name, grade, class_name, login_code, pin_hash, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        r["student_code"],
                        r["full_name"],
                        r["grade"],
                        r["class_name"],
                        r["login_code"],
                        hash_password(r["pin"]),
                        now,
                    ),
                )
                inserted += 1
    return {"inserted": inserted, "updated": updated, "total": len(rows)}


def reconcile_external_grades(
    *,
    db: DatabaseManager,
    drive: BaseDriveAdapter,
    expected_batch_code: str,
    records: list[dict[str, Any]],
    actor_name: str,
) -> dict[str, Any]:
    """
    Nhập bảng điểm / gói đối soát ngoài theo đúng bộ 3 khóa bắt buộc:
      batch_code + submission_code + version_no (+ đối chiếu rubric_version).
    Quy tắc cứng Đặc tả Mục 4:
    - KHÔNG ghép theo tên file, họ tên học sinh hay thứ tự tải lên.
    - Thiếu mã, lệch mã đợt, lệch phiên bản nộp (ví dụ điểm lần 1 về muộn sau khi học sinh đã nộp lần 2),
      lệch phiên bản hướng dẫn chấm, trùng dòng trong cùng gói nhập, hoặc tổng điểm câu không khớp tổng điểm
      -> ĐƯA VÀO CẦN XEM LẠI (05_Can_xem_lai), tuyệt đối không ghi đè thành điểm chính thức!
    """
    now = now_vn_iso()
    seen_keys: set[tuple[str, str, int]] = set()
    accepted_count = 0
    review_count = 0
    outcomes: list[dict[str, Any]] = []

    with db.connect() as conn:
        batch = conn.execute(
            "SELECT * FROM batches WHERE batch_code = ?",
            (expected_batch_code,),
        ).fetchone()
        if not batch:
            raise ValueError(f"Không tồn tại mã đợt: {expected_batch_code}")

        current_rubric_ver = int(batch["rubric_version"])
        tree = json.loads(batch["drive_folder_tree_json"] or "{}")
        review_folder_id = (tree.get("subfolders") or {}).get("05_Can_xem_lai") or ""

        def _push_to_review(
            sub_id: int | None,
            ver_id: int | None,
            reason_code: str,
            detail: str,
            raw_rec: dict[str, Any],
        ) -> None:
            nonlocal review_count
            review_count += 1
            drv_id = ""
            if review_folder_id:
                fname = f"DOI_SOAT_LOI_{expected_batch_code}_{reason_code}_{review_count}.json"
                try:
                    up = drive.upload_bytes(
                        parent_id=review_folder_id,
                        filename=fname,
                        content=json.dumps(
                            {"reason_code": reason_code, "detail": detail, "record": raw_rec, "time": now},
                            ensure_ascii=False,
                            indent=2,
                        ).encode("utf-8"),
                        mime_type="application/json",
                        overwrite_name=False,
                    )
                    drv_id = up.file_id
                except DriveAdapterError:
                    drv_id = ""

            conn.execute(
                """
                INSERT INTO review_queue (
                    batch_id, submission_id, submission_version_id, source,
                    reason_code, detail, payload_json, drive_file_id, resolved, created_at
                ) VALUES (?, ?, ?, 'EXTERNAL_IMPORT', ?, ?, ?, ?, 0, ?)
                """,
                (
                    batch["id"],
                    sub_id,
                    ver_id,
                    reason_code,
                    detail,
                    json.dumps(raw_rec, ensure_ascii=False),
                    drv_id,
                    now,
                ),
            )
            outcomes.append({"status": "CAN_XEM_LAI", "reason_code": reason_code, "detail": detail})

        # Đếm trước các khóa trùng trong cùng đợt nhập để gắn cờ toàn bộ bản trùng
        key_counts: dict[tuple[str, str, int], int] = {}
        for rec in records:
            b_c = str(rec.get("batch_code") or "").strip()
            s_c = str(rec.get("submission_code") or "").strip()
            try:
                v_n = int(rec.get("version_no"))
            except (TypeError, ValueError):
                v_n = -1
            if b_c and s_c and v_n > 0:
                k = (b_c, s_c, v_n)
                key_counts[k] = key_counts.get(k, 0) + 1

        for idx, rec in enumerate(records, start=1):
            b_code = str(rec.get("batch_code") or "").strip()
            s_code = str(rec.get("submission_code") or "").strip()
            ver_raw = rec.get("version_no")

            if not b_code or not s_code or ver_raw is None or str(ver_raw).strip() == "":
                _push_to_review(
                    None,
                    None,
                    "MISSING_KEYS",
                    f"Dòng {idx}: Thiếu một trong ba khóa bắt buộc (batch_code, submission_code, version_no). Không ghép theo họ tên/thứ tự.",
                    rec,
                )
                continue

            if b_code != expected_batch_code:
                _push_to_review(
                    None,
                    None,
                    "BATCH_MISMATCH",
                    f"Dòng {idx}: Mã đợt '{b_code}' không khớp với đợt đang nhập '{expected_batch_code}'.",
                    rec,
                )
                continue

            try:
                ver_no = int(ver_raw)
            except (TypeError, ValueError):
                _push_to_review(
                    None,
                    None,
                    "INVALID_VERSION_NO",
                    f"Dòng {idx}: Phiên bản nộp '{ver_raw}' không hợp lệ.",
                    rec,
                )
                continue

            triple = (b_code, s_code, ver_no)
            if key_counts.get(triple, 0) > 1 or triple in seen_keys:
                seen_keys.add(triple)
                _push_to_review(
                    None,
                    None,
                    "DUPLICATE_IMPORT_RECORD",
                    f"Dòng {idx}: Trùng lặp bản ghi cho ({b_code}, {s_code}, Lần {ver_no}) trong tệp nhập.",
                    rec,
                )
                continue
            seen_keys.add(triple)

            sub = conn.execute(
                "SELECT * FROM submissions WHERE batch_id = ? AND submission_code = ?",
                (batch["id"], s_code),
            ).fetchone()
            if not sub:
                _push_to_review(
                    None,
                    None,
                    "SUBMISSION_NOT_FOUND",
                    f"Dòng {idx}: Không tìm thấy mã bài '{s_code}' thuộc đợt '{expected_batch_code}'.",
                    rec,
                )
                continue

            ver = conn.execute(
                """
                SELECT * FROM submission_versions
                WHERE submission_id = ? AND version_no = ? AND upload_state = 'HOAN_TAT'
                """,
                (sub["id"], ver_no),
            ).fetchone()
            if not ver:
                _push_to_review(
                    sub["id"],
                    None,
                    "VERSION_NOT_SUBMITTED",
                    f"Dòng {idx}: Mã bài '{s_code}' không có phiên bản hoàn tất Lần {ver_no}.",
                    rec,
                )
                continue

            # Quy tắc Ca nghiệm thu 4: Bản chấm của lần cũ về muộn KHÔNG được thay bản mới!
            if int(ver["is_selected_for_grading"]) != 1 or int(sub["active_version_no"]) != ver_no:
                _push_to_review(
                    sub["id"],
                    ver["id"],
                    "STALE_VERSION_LATE_ARRIVAL",
                    (
                        f"Dòng {idx}: Kết quả chấm của Lần {ver_no} về muộn trong khi học sinh đã có "
                        f"phiên bản mới hơn đang được chọn chấm (Lần {sub['active_version_no']}). Chặn ghi đè!"
                    ),
                    rec,
                )
                continue

            # Kiểm tra phiên bản hướng dẫn chấm (rubric_version)
            rec_rubric_ver = rec.get("rubric_version")
            if rec_rubric_ver is not None and str(rec_rubric_ver).strip() != "":
                if int(rec_rubric_ver) != current_rubric_ver:
                    _push_to_review(
                        sub["id"],
                        ver["id"],
                        "RUBRIC_VERSION_MISMATCH",
                        (
                            f"Dòng {idx}: Bản chấm dùng hướng dẫn chấm v{rec_rubric_ver}, "
                            f"lệch với hướng dẫn chấm đang áp dụng v{current_rubric_ver}."
                        ),
                        rec,
                    )
                    continue

            # Kiểm tra tổng điểm các câu thành phần so với total_score
            q_scores = rec.get("question_scores") or {}
            if isinstance(q_scores, str):
                try:
                    q_scores = json.loads(q_scores)
                except Exception:
                    q_scores = {}

            raw_total = rec.get("total_score")
            if raw_total is None or str(raw_total).strip() == "":
                _push_to_review(
                    sub["id"],
                    ver["id"],
                    "MISSING_TOTAL_SCORE",
                    f"Dòng {idx}: Thiếu cột tổng điểm đối soát cho ({s_code}, Lần {ver_no}).",
                    rec,
                )
                continue

            total_val = float(raw_total)
            if isinstance(q_scores, dict) and len(q_scores) > 0:
                component_vals: list[float] = []
                incomplete_component = False
                for _, qv in q_scores.items():
                    sc = qv.get("score") if isinstance(qv, dict) else qv
                    if sc is None or str(sc).strip() == "":
                        incomplete_component = True
                    else:
                        component_vals.append(float(sc))
                if incomplete_component:
                    _push_to_review(
                        sub["id"],
                        ver["id"],
                        "INCOMPLETE_COMPONENT_SCORE",
                        f"Dòng {idx}: Có câu thành phần chưa chốt điểm nhưng lại ghi tổng điểm {total_val}.",
                        rec,
                    )
                    continue
                sum_comp = round(sum(component_vals), 4)
                if abs(sum_comp - total_val) > 0.011:
                    _push_to_review(
                        sub["id"],
                        ver["id"],
                        "TOTAL_SCORE_MISMATCH",
                        f"Dòng {idx}: Tổng các câu ({sum_comp}) KHÔNG khớp cột tổng điểm ({total_val}) — chuyển Cần xem lại.",
                        rec,
                    )
                    continue

            # Không tự động đè bài đã công bố nếu chưa qua quy trình sửa sau công bố
            if ver["grading_status"] == "DA_CONG_BO":
                _push_to_review(
                    sub["id"],
                    ver["id"],
                    "ALREADY_PUBLISHED",
                    f"Dòng {idx}: Bài ({s_code}, Lần {ver_no}) đã công bố — không tự ghi đè từ file nhập hàng loạt.",
                    rec,
                )
                continue

            comment = str(rec.get("teacher_comment") or "").strip()
            conn.execute(
                """
                INSERT INTO grade_records (
                    submission_version_id, rubric_version_applied, question_scores_json,
                    annotations_json, total_score, teacher_comment,
                    source_type, graded_by, graded_at
                ) VALUES (?, ?, ?, '[]', ?, ?, 'EXTERNAL_IMPORT', ?, ?)
                ON CONFLICT(submission_version_id) DO UPDATE SET
                    rubric_version_applied = excluded.rubric_version_applied,
                    question_scores_json = excluded.question_scores_json,
                    total_score = excluded.total_score,
                    teacher_comment = excluded.teacher_comment,
                    review_flag = 0,
                    review_reason = '',
                    source_type = 'EXTERNAL_IMPORT',
                    graded_by = excluded.graded_by,
                    graded_at = excluded.graded_at
                """,
                (
                    ver["id"],
                    current_rubric_ver,
                    json.dumps(q_scores, ensure_ascii=False),
                    round(total_val, 2),
                    comment,
                    actor_name,
                    now,
                ),
            )
            conn.execute(
                "UPDATE submission_versions SET grading_status = 'DA_DOI_SOAT' WHERE id = ?",
                (ver["id"],),
            )
            accepted_count += 1
            outcomes.append(
                {
                    "status": "DA_DOI_SOAT",
                    "submission_code": s_code,
                    "version_no": ver_no,
                    "total_score": round(total_val, 2),
                }
            )

    return {
        "batch_code": expected_batch_code,
        "accepted_to_reconciled": accepted_count,
        "sent_to_review_queue": review_count,
        "outcomes": outcomes,
    }


def export_gradebook_excel(rows: list[dict[str, Any]], filter_title: str = "") -> bytes:
    """
    Xuất bảng điểm Excel (.xlsx) theo bộ lọc hiện hành của giáo viên.
    QUY TẮC CỨNG ĐẶC TẢ MỤC 4:
    - Bài chưa nộp, điểm chưa chốt, đang chấm nháp, thiếu ảnh hoặc chờ xem lại -> ĐỂ Ô ĐIỂM TRỐNG (''),
      tuyệt đối KHÔNG xuất thành 0! Ghi rõ cột Lý do để giáo viên theo dõi.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bang_diem_An_Phuc"

    title_font = Font(name="Arial", size=13, bold=True, color="1E293B")
    header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")

    ws.merge_cells("A1:L1")
    ws["A1"] = f"BẢNG TỔNG HỢP NỘP BÀI & CHẤM BÀI AN PHÚC {f'({filter_title})' if filter_title else ''}"
    ws["A1"].font = title_font

    headers = [
        "STT",
        "Mã đợt",
        "Khối",
        "Lớp",
        "Mã HS",
        "Họ và tên",
        "Mã bài nộp",
        "Phiên bản chấm",
        "Trạng thái bài",
        "Xác minh danh tính",
        "Điểm chính thức",
        "Lý do chưa chốt / Ghi chú",
    ]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for idx, item in enumerate(rows, start=1):
        st = item.get("grading_status") or "CHUA_NOP"
        final_score_cell: Any = ""
        reason = item.get("reason") or ""

        # Chỉ xuất con số điểm khi đã chốt đối soát hoặc đã công bố VÀ không bị thiếu trang/cần xem lại
        if (
            st in ("DA_DOI_SOAT", "DA_CONG_BO")
            and item.get("total_score") is not None
            and not item.get("has_missing_or_unreadable_pages")
            and not item.get("review_flag")
            and item.get("identity_status") == "DA_XAC_MINH"
        ):
            final_score_cell = float(item["total_score"])
        else:
            final_score_cell = ""
            if not reason:
                reason_map = {
                    "CHUA_NOP": "Chưa nộp bài",
                    "CHUA_NOP_XONG": "Đang tải ảnh dở - chưa hoàn tất nộp",
                    "DA_NOP_DU": "Đã nộp đủ - chờ chấm",
                    "DANG_CHAM": "Đang chấm",
                    "DA_CHAM_NHAP": "Điểm nháp - chưa chốt công bố",
                    "CAN_XEM_LAI": "Cần giáo viên xem lại",
                    "CO_BAN_SUA_CHO_CONG_BO_LAI": "Có bản chỉnh sửa chờ công bố lại",
                }
                reason = reason_map.get(st, "Chưa chốt điểm")
                if item.get("identity_status") == "CHO_XAC_MINH_DANH_TINH":
                    reason = f"{reason} (Chờ xác minh danh tính)"

        ws.append(
            [
                idx,
                item.get("batch_code", ""),
                item.get("grade", ""),
                item.get("class_name", ""),
                item.get("student_code", ""),
                item.get("full_name", ""),
                item.get("submission_code", ""),
                f"Lần {item['version_no']}" if item.get("version_no") else "",
                st,
                item.get("identity_status", ""),
                final_score_cell,
                reason,
            ]
        )

    widths = [6, 22, 8, 10, 14, 26, 20, 15, 22, 22, 16, 38]
    for i, w in enumerate(widths, start=1):
        col_letter = openpyxl.utils.get_column_letter(i)
        ws.column_dimensions[col_letter].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
