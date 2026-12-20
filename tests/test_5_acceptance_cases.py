from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Settings
from scripts.generate_pilot_seed_data import generate_all_seed_files


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture()
def isolated_env(tmp_path: Path):
    """Môi trường kiểm thử độc lập 100%, không đụng tới bất kỳ dữ liệu thật hay web cũ nào."""
    seed_files = generate_all_seed_files()
    settings = Settings(
        app_env="test_pilot",
        secret_key="test-secret-anphuc-isolated",
        database_path=tmp_path / "data" / "pilot_test.sqlite3",
        uploads_dir=tmp_path / "uploads",
        local_drive_root=tmp_path / "storage_pilot",
        google_drive_root_folder_id="1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q",
        pilot_root_folder_name="Studio_BTVN_Pilot",
        pilot_only_guard=True,
        drive_mode="local_sandbox",
        google_service_account_file=tmp_path / "secrets" / "sa.json",
        google_oauth_client_secrets_file=tmp_path / "secrets" / "oauth_client.json",
        google_oauth_token_file=tmp_path / "secrets" / "oauth_token.json",
        instant_trigger_on_submit=True,
        instant_webhook_url="",
        instant_webhook_secret="",
        instant_ai_grading_enabled=False,  # Bản đầu 0 gọi AI đúng Mục 5 Đặc tả
        instant_ai_provider="none",
        gemini_grader_account_hint="lehoangngocducnt@gmail.com",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        openai_api_key="",
        openai_model="gpt-4o-mini",
        ai_daily_token_budget=150000,
        ai_max_tokens_per_submission=8000,
        pilot_teacher_username="gv_anphuc_pilot",
        pilot_teacher_password="AnPhuc@Pilot2026",
        pilot_teacher_name="Thầy Giáo An Phúc (Pilot)",
    )
    app = create_app(settings)
    return app, settings, seed_files


def _login_teacher(client: TestClient) -> None:
    r = client.post(
        "/api/auth/teacher/login",
        json={"username": "gv_anphuc_pilot", "password": "AnPhuc@Pilot2026"},
    )
    assert r.status_code == 200, r.text


# ============================================================================
# CA NGHIỆM THU 1:
# Word chứa hai chương, mỗi chương đều có "Bài 1" + công thức/hình + bài tập con + mục mơ hồ.
# Phải phân đúng 2 mục khác nhau, giữ nguyên công thức/hình trong bản gốc; mục mơ hồ không tự tạo folder.
# ============================================================================
def test_ca_1_word_hai_chuong_cung_co_bai_1_va_muc_mo_ho(isolated_env):
    app, settings, seed = isolated_env
    teacher_client = TestClient(app)
    _login_teacher(teacher_client)

    docx_path: Path = seed["two_chapters_docx"]
    orig_sha256 = _sha256_file(docx_path)

    with docx_path.open("rb") as f:
        resp = teacher_client.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": (docx_path.name, f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # 1. Trước khi bấm Duyệt và tạo bài: CHƯA tạo bất kỳ thư mục bài nào trong Studio_BTVN_Pilot
    assert body["folder_created"] is False
    pilot_dir = settings.local_drive_root / "Studio_BTVN_Pilot"
    assert not pilot_dir.exists()

    # 2. Phát hiện đúng công thức toán & hình vẽ và giữ nguyên 100% byte tệp gốc
    assert body["document"]["has_math_or_drawings"] == 1
    dl_orig = teacher_client.get(f"/api/teacher/documents/{body['document']['id']}/original")
    assert dl_orig.status_code == 200
    assert hashlib.sha256(dl_orig.content).hexdigest() == orig_sha256

    # 3. Tách đúng 3 dòng bài học (KHÔNG tách nhầm 'Bài 1. Tính...' hay 'Bài 2. Viết tập hợp...' trong thân đề!)
    suggestions = body["suggestions"]
    assert len(suggestions) == 3, suggestions

    row_ch1, row_ch2, row_ambiguous = suggestions[0], suggestions[1], suggestions[2]
    assert row_ch1["match_status"] == "DA_KHOP_DANH_MUC"
    assert row_ch2["match_status"] == "DA_KHOP_DANH_MUC"
    assert row_ch1["catalog_id"] is not None and row_ch2["catalog_id"] is not None
    # "Bài 1" ở Chương 1 và "Bài 1" ở Chương 2 phải là HAI mục danh mục hoàn toàn khác nhau!
    assert row_ch1["catalog_id"] != row_ch2["catalog_id"]
    assert "Chương I." in row_ch1["catalog_chapter_title"]
    assert "Chương II." in row_ch2["catalog_chapter_title"]

    # 4. Mục thứ 3 mơ hồ phải ở trạng thái CAN_PHAN_LOAI và KHÔNG có catalog_id
    assert row_ambiguous["match_status"] == "CAN_PHAN_LOAI"
    assert row_ambiguous["catalog_id"] is None

    # Thử ép duyệt mục mơ hồ khi chưa phân loại tay -> Máy chủ BẮT BUỘC CHẶN, không tạo folder!
    bad_approve = teacher_client.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": body["document"]["id"],
            "items": [
                {
                    "suggestion_id": row_ambiguous["id"],
                    "display_title": "Phiếu mơ hồ",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-25T21:00:00+07:00",
                    "expected_pages": 2,
                }
            ],
        },
    )
    assert bad_approve.status_code == 400
    assert not pilot_dir.exists()

    # 5. Duyệt 2 dòng hợp lệ (Chương 1/Bài 1 và Chương 2/Bài 1) -> tạo đúng 2 cây thư mục riêng biệt đủ 01..05
    ok_approve = teacher_client.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": body["document"]["id"],
            "items": [
                {
                    "suggestion_id": row_ch1["id"],
                    "display_title": "BTVN Chương 1 - Bài 1 Tập hợp",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-25T21:00:00+07:00",
                    "expected_pages": 2,
                    "allow_unlisted_student": True,
                    "allow_student_view_source_doc": True,
                },
                {
                    "suggestion_id": row_ch2["id"],
                    "display_title": "BTVN Chương 2 - Bài 1 Chia hết",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-25T21:00:00+07:00",
                    "expected_pages": 2,
                    "allow_unlisted_student": True,
                    "allow_student_view_source_doc": True,
                },
            ],
        },
    )
    assert ok_approve.status_code == 200, ok_approve.text
    created_batches = ok_approve.json()["created_batches"]
    assert len(created_batches) == 2
    b1_code = created_batches[0]["batch_code"]
    b2_code = created_batches[1]["batch_code"]
    assert (pilot_dir / "Toan" / "Khoi_6" / "Chuong_01" / "Bai_01" / b1_code / "02_Bai_lam_goc").is_dir()
    assert (pilot_dir / "Toan" / "Khoi_6" / "Chuong_02" / "Bai_01" / b2_code / "03_Bai_da_cham").is_dir()

    # Đổi tên hiển thị đợt 1 -> KHÔNG sinh thư mục mới trên Drive
    folders_before = list((pilot_dir / "Toan" / "Khoi_6" / "Chuong_01" / "Bai_01").iterdir())
    rename_r = teacher_client.patch(
        f"/api/teacher/batches/{b1_code}",
        json={"display_title": "Tên Hiển Thị Mới - Tập Hợp 6A1"},
    )
    assert rename_r.status_code == 200
    folders_after = list((pilot_dir / "Toan" / "Khoi_6" / "Chuong_01" / "Bai_01").iterdir())
    assert folders_before == folders_after

    # Nhập lại cùng tệp Word -> Phải phát hiện trùng và liệt kê 2 đợt đã tạo để giáo viên chọn dùng lại
    with docx_path.open("rb") as f:
        dup_resp = teacher_client.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": (docx_path.name, f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["duplicate_detected"] is True
    assert len(dup_resp.json()["existing_batches_from_same_file"]) == 2

    # Kiểm tra PDF scan thiếu chữ -> bắt buộc gắn CAN_PHAN_LOAI
    with seed["scan_pdf"].open("rb") as sf:
        scan_resp = teacher_client.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": ("scan.pdf", sf, "application/pdf")},
        )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["suggestions"][0]["match_status"] == "CAN_PHAN_LOAI"

    # Kiểm tra đính kèm tệp Đáp án (DAP_AN_HDC) -> Học sinh tuyệt đối không xem được!
    ans_r = teacher_client.post(
        f"/api/teacher/batches/{b1_code}/files",
        data={"file_role": "DAP_AN_HDC", "student_visible": "true"},
        files={"file": ("dap_an_bi_mat.txt", b"Dap an: 1B 2A", "text/plain")},
    )
    assert ans_r.status_code == 200
    ans_file_id = ans_r.json()["file"]["id"]
    assert ans_r.json()["file"]["student_visible"] == 0

    anon_student = TestClient(app)
    forbid_ans = anon_student.get(f"/api/student/batches/{b1_code}/files/{ans_file_id}")
    assert forbid_ans.status_code == 403


# ============================================================================
# CA NGHIỆM THU 2:
# Tải trang trước xong rồi mất mạng khi tải trang sau -> Chưa có biên nhận.
# Thử lại thành công + nhấn gửi 2 lần liên tiếp -> Chỉ có 1 bài hoàn tất, đúng thứ tự trang.
# ============================================================================
def test_ca_2_rot_mang_giua_chung_thu_lai_va_chong_nop_trung(isolated_env):
    app, settings, seed = isolated_env
    teacher = TestClient(app)
    _login_teacher(teacher)

    # Nhập danh sách lớp & tạo 1 đợt bài 2 trang
    with seed["roster_csv"].open("rb") as rf:
        assert teacher.post("/api/teacher/students/import", files={"file": ("roster.csv", rf, "text/csv")}).status_code == 200

    with seed["two_chapters_docx"].open("rb") as df:
        up = teacher.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": ("de.docx", df, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        ).json()

    batch = teacher.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": up["document"]["id"],
            "items": [
                {
                    "suggestion_id": up["suggestions"][0]["id"],
                    "display_title": "Đề kiểm tra Ca 2",
                    "assignment_type": "KT_ANH",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-28T20:00:00+07:00",
                    "expected_pages": 2,
                }
            ],
        },
    ).json()["created_batches"][0]
    batch_code = batch["batch_code"]

    stu = TestClient(app)
    assert stu.post("/api/auth/student/login", json={"login_code": "nam6a1_01", "pin": "111222"}).status_code == 200

    attempt_token = "attempt-ca2-network-drop-0001"
    init1 = stu.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": attempt_token},
    ).json()
    ver_id = init1["submission_version_id"]
    assert init1["receipt_code"] is None

    # Tải Trang 1 thành công
    with seed["page_1"].open("rb") as p1:
        r_p1 = stu.post(
            f"/api/student/submissions/{ver_id}/pages/1",
            data={"rotation_deg": "0"},
            files={"file": ("p1.jpg", p1, "image/jpeg")},
        )
    assert r_p1.status_code == 200
    assert r_p1.json()["submitted"] is False

    # Giả lập rớt mạng / gián đoạn kết nối lưu trữ khi đang tải Trang 2
    app.state.drive.simulate_failure = True
    with seed["page_2"].open("rb") as p2:
        r_p2_fail = stu.post(
            f"/api/student/submissions/{ver_id}/pages/2",
            data={"rotation_deg": "0"},
            files={"file": ("p2.jpg", p2, "image/jpeg")},
        )
    assert r_p2_fail.status_code == 502

    # Kiểm tra lúc này CHƯA CÓ BIÊN NHẬN và bài chưa nằm trong danh sách đã nộp hoàn tất
    my_list_mid = stu.get("/api/student/my-submissions").json()["submissions"]
    assert len(my_list_mid) == 0

    # Có mạng trở lại -> học sinh mở lại trang / bấm Thử lại với cùng attempt_token
    app.state.drive.simulate_failure = False
    resumed = stu.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": attempt_token},
    ).json()
    assert resumed["resumed"] is True
    assert resumed["submission_version_id"] == ver_id
    assert len(resumed["uploaded_pages"]) == 1
    assert resumed["uploaded_pages"][0]["page_no"] == 1

    # Thử lại tải Trang 2 thành công
    with seed["page_2"].open("rb") as p2:
        r_p2_ok = stu.post(
            f"/api/student/submissions/{ver_id}/pages/2",
            data={"rotation_deg": "0"},
            files={"file": ("p2.jpg", p2, "image/jpeg")},
        )
    assert r_p2_ok.status_code == 200

    # Nhấn nút Gửi 2 lần liên tiếp (double-submit) -> Chỉ sinh 1 bài duy nhất, trả cùng biên nhận!
    fin1 = stu.post(
        f"/api/student/submissions/{ver_id}/finalize",
        json={"idempotency_key": attempt_token},
    )
    fin2 = stu.post(
        f"/api/student/submissions/{ver_id}/finalize",
        json={"idempotency_key": attempt_token},
    )
    assert fin1.status_code == 200 and fin2.status_code == 200
    assert fin1.json()["receipt_code"].startswith("BN-")
    assert fin1.json()["receipt_code"] == fin2.json()["receipt_code"]
    assert fin2.json()["idempotent_replay"] is True
    # Xác nhận cờ kích hoạt chấm tức thì (_READY_TO_GRADE) đã được tạo ngay lập tức!
    assert fin1.json()["instant_trigger"]["ready_signal_file_id"].startswith("fil_")

    # Xác nhận chỉ có ĐÚNG 1 bài hoàn tất và thứ tự trang chuẩn [1, 2]
    dash = teacher.get(f"/api/teacher/dashboard?batch_code={batch_code}").json()
    assert dash["metrics"]["submitted_count"] == 1
    sub_code = fin1.json()["submission_code"]
    sub_detail = teacher.get(f"/api/teacher/submissions/{sub_code}").json()
    assert len(sub_detail["versions"]) == 1
    page_nums = [p["page_no"] for p in sub_detail["versions"][0]["pages"]]
    assert page_nums == [1, 2]


# ============================================================================
# CA NGHIỆM THU 3:
# Hai học sinh giả lập trùng tên ("Nguyễn Hoàng Nam"); hai bài phải tách riêng.
# Chép link, đổi mã bài hoặc dùng mã biên nhận của bạn khác đều KHÔNG xem được điểm/tệp!
# ============================================================================
def test_ca_3_hai_hoc_sinh_trung_ten_va_chong_xem_cheo_bai(isolated_env):
    app, _, seed = isolated_env
    teacher = TestClient(app)
    _login_teacher(teacher)

    with seed["roster_csv"].open("rb") as rf:
        teacher.post("/api/teacher/students/import", files={"file": ("roster.csv", rf, "text/csv")})
    with seed["two_chapters_docx"].open("rb") as df:
        up = teacher.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": ("de.docx", df, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        ).json()
    batch_code = teacher.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": up["document"]["id"],
            "items": [
                {
                    "suggestion_id": up["suggestions"][0]["id"],
                    "display_title": "Đề Ca 3 Bảo Mật",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-28T20:00:00+07:00",
                    "expected_pages": 1,
                    "allow_unlisted_student": True,
                }
            ],
        },
    ).json()["created_batches"][0]["batch_code"]

    # Học sinh 1: Nguyễn Hoàng Nam (HS6A1_01)
    stu1 = TestClient(app)
    stu1.post("/api/auth/student/login", json={"login_code": "nam6a1_01", "pin": "111222"})
    in1 = stu1.post("/api/student/submissions/init", json={"batch_code": batch_code, "client_attempt_token": "tok-nam-01-aaaa"}).json()
    with seed["page_1"].open("rb") as f:
        stu1.post(f"/api/student/submissions/{in1['submission_version_id']}/pages/1", files={"file": ("p1.jpg", f, "image/jpeg")})
    fin1 = stu1.post(f"/api/student/submissions/{in1['submission_version_id']}/finalize", json={"idempotency_key": "k1"}).json()

    # Học sinh 2: Cũng tên Nguyễn Hoàng Nam (HS6A1_02)
    stu2 = TestClient(app)
    stu2.post("/api/auth/student/login", json={"login_code": "nam6a1_02", "pin": "333444"})
    in2 = stu2.post("/api/student/submissions/init", json={"batch_code": batch_code, "client_attempt_token": "tok-nam-02-bbbb"}).json()
    with seed["page_2"].open("rb") as f:
        stu2.post(f"/api/student/submissions/{in2['submission_version_id']}/pages/1", files={"file": ("p2.jpg", f, "image/jpeg")})
    fin2 = stu2.post(f"/api/student/submissions/{in2['submission_version_id']}/finalize", json={"idempotency_key": "k2"}).json()

    # Hai bài phải có 2 mã bài hoàn toàn tách riêng!
    sub1_code = fin1["submission_code"]
    sub2_code = fin2["submission_code"]
    assert sub1_code != sub2_code

    # Cả hai khách vãng lai không đăng nhập cùng gõ tên "Lê Minh Quân" trên 2 điện thoại khác nhau cũng KHÔNG được tự ghép!
    guest_a = TestClient(app)
    ga_init = guest_a.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": "guest-a-1111", "claimed_full_name": "Lê Minh Quân", "claimed_class_name": "6A1"},
    ).json()
    guest_b = TestClient(app)
    gb_init = guest_b.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": "guest-b-2222", "claimed_full_name": "Lê Minh Quân", "claimed_class_name": "6A1"},
    ).json()
    assert ga_init["submission_code"] != gb_init["submission_code"]
    assert ga_init["identity_status"] == "CHO_XAC_MINH_DANH_TINH"

    # Giáo viên chấm & công bố bài của Nam 1 (9.5 điểm)
    teacher.post(
        f"/api/teacher/submissions/{sub1_code}/versions/1/grade",
        json={
            "total_score": 9.5,
            "teacher_comment": "Bài giải rất tốt!",
            "annotations": [
                {"page_no": 1, "kind": "mcq_choice", "x": 0.3, "y": 0.2, "w": 0.05, "h": 0.04, "is_correct": True, "student_selected": True, "crossed_out": False},
                {"page_no": 1, "kind": "essay_step", "x": 0.4, "y": 0.4, "is_correct": True, "comment": "Đặt nhân tử chung đúng", "points": 2.0},
            ],
            "generate_annotated_pdf": True,
        },
    )
    assert teacher.post(f"/api/teacher/submissions/{sub1_code}/publish").status_code == 200

    # Nam 2 (dù trùng họ tên 100% là "Nguyễn Hoàng Nam") cố mở mã bài hoặc PDF của Nam 1 -> BỊ CHẶN 403!
    assert stu2.get(f"/api/student/my-submissions/{sub1_code}").status_code == 403
    assert stu2.get(f"/api/student/my-submissions/{sub1_code}/graded-pdf").status_code == 403

    # Dùng Mã biên nhận (BN-...) của Nam 1 để mở điểm hoặc tải PDF -> BỊ CHẶN 403!
    anon = TestClient(app)
    receipt1 = fin1["receipt_code"]
    assert anon.get(f"/api/student/my-submissions/{sub1_code}?view_token={receipt1}").status_code == 403
    assert anon.get(f"/api/student/my-submissions/{sub1_code}/graded-pdf?view_token={receipt1}").status_code == 403

    # Nam 1 dùng chính tài khoản của mình -> Mở được điểm 9.5 và tải được PDF đã chấm!
    ok_view = stu1.get(f"/api/student/my-submissions/{sub1_code}")
    assert ok_view.status_code == 200
    assert ok_view.json()["official_score"] == 9.5
    ok_pdf = stu1.get(f"/api/student/my-submissions/{sub1_code}/graded-pdf")
    assert ok_pdf.status_code == 200
    assert ok_pdf.content.startswith(b"%PDF")

    # Giáo viên cấp mã xem riêng (XEM-...) cho Nam 1 -> mở trên thiết bị chưa đăng nhập thành công, nhưng không mở được bài Nam 2
    tok_res = teacher.post(f"/api/teacher/submissions/{sub1_code}/issue-private-view-token").json()
    priv_tok = tok_res["private_view_token"]
    assert anon.get(f"/api/student/my-submissions/{sub1_code}", headers={"X-Private-View-Token": priv_tok}).status_code == 200
    assert anon.get(f"/api/student/my-submissions/{sub2_code}", headers={"X-Private-View-Token": priv_tok}).status_code == 403


# ============================================================================
# CA NGHIỆM THU 4 (+ ĐỢT 2 ĐỐI SOÁT & XUẤT EXCEL):
# Bài lần 2 nộp trước khi điểm lần 1 về -> Điểm cũ không xuất hiện dưới lần 2.
# Chưa công bố thì học sinh không thấy điểm nháp. Xuất Excel để trống điểm chưa chốt (không ghi 0).
# ============================================================================
def test_ca_4_nop_lan_2_truoc_khi_diem_lan_1_ve_va_kiem_soat_cong_bo_excel(isolated_env):
    app, _, seed = isolated_env
    teacher = TestClient(app)
    _login_teacher(teacher)

    with seed["roster_csv"].open("rb") as rf:
        teacher.post("/api/teacher/students/import", files={"file": ("roster.csv", rf, "text/csv")})
    with seed["two_chapters_docx"].open("rb") as df:
        up = teacher.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": ("de.docx", df, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        ).json()

    rubric = {
        "questions": [
            {"id": "C1", "label": "Câu 1 TN", "type": "MCQ", "correct_answer": "B", "max_points": 1.0},
            {
                "id": "C2",
                "label": "Câu 2 Đ/S",
                "type": "TRUE_FALSE",
                "sub_answers": {"a": "D", "b": "S", "c": "D", "d": "D"},
                "scoring_rule": "gdpt2018_non_uniform",
                "max_points": 1.0,
            },
            {"id": "C3", "label": "Câu 3 Ngắn", "type": "SHORT_ANSWER", "correct_answer": "0,5", "max_points": 1.0},
        ]
    }
    batch_code = teacher.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": up["document"]["id"],
            "items": [
                {
                    "suggestion_id": up["suggestions"][0]["id"],
                    "display_title": "Đề Ca 4 Phiên bản & Công bố",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-28T20:00:00+07:00",
                    "expected_pages": 1,
                    "allow_resubmit": True,
                    "grading_mode": "HYBRID",
                    "rubric": rubric,
                }
            ],
        },
    ).json()["created_batches"][0]["batch_code"]

    stu = TestClient(app)
    stu.post("/api/auth/student/login", json={"login_code": "nguyen6a1_04", "pin": "777888"})

    # Nộp Lần 1
    v1 = stu.post("/api/student/submissions/init", json={"batch_code": batch_code, "client_attempt_token": "ca4-v1-token"}).json()
    with seed["page_1"].open("rb") as f:
        stu.post(f"/api/student/submissions/{v1['submission_version_id']}/pages/1", files={"file": ("p1.jpg", f, "image/jpeg")})
    fin_v1 = stu.post(f"/api/student/submissions/{v1['submission_version_id']}/finalize", json={"idempotency_key": "fin-v1"}).json()
    sub_code = fin_v1["submission_code"]
    assert fin_v1["version_no"] == 1

    # Nộp lại Lần 2 TRƯỚC KHI điểm Lần 1 về (kèm đáp số tương đương '1/2' cho Câu 3 để kiểm tra không tự cho 0!)
    v2 = stu.post("/api/student/submissions/init", json={"batch_code": batch_code, "client_attempt_token": "ca4-v2-token"}).json()
    with seed["page_2"].open("rb") as f:
        stu.post(f"/api/student/submissions/{v2['submission_version_id']}/pages/1", files={"file": ("p2.jpg", f, "image/jpeg")})
    fin_v2 = stu.post(
        f"/api/student/submissions/{v2['submission_version_id']}/finalize",
        json={
            "idempotency_key": "fin-v2",
            "direct_answers": {
                "C1": "B",  # 1.0đ
                "C2": {"a": "D", "b": "S", "c": "D", "d": "S"},  # Đúng 3/4 ý -> thang không cộng đều = 0.5đ!
                "C3": "1/2",  # Dạng phân số tương đương '0,5' chưa khai báo -> Phải vào Cần xem lại, KHÔNG tự trừ 0!
            },
        },
    ).json()
    assert fin_v2["version_no"] == 2

    # Bây giờ kết quả chấm của Lần 1 về muộn (cả gọi API chấm trực tiếp lẫn nhập gói đối soát ngoài)!
    stale_manual = teacher.post(
        f"/api/teacher/submissions/{sub_code}/versions/1/grade",
        json={"total_score": 4.0, "teacher_comment": "Điểm cũ của Lần 1"},
    )
    assert stale_manual.status_code == 409

    late_external_packet = json.dumps(
        [
            {
                "batch_code": batch_code,
                "submission_code": sub_code,
                "version_no": 1,  # Lần 1 cũ về muộn!
                "rubric_version": 1,
                "total_score": 4.0,
                "teacher_comment": "Gói điểm ngoài Lần 1 về muộn",
            }
        ]
    ).encode("utf-8")
    ext_res = teacher.post(
        f"/api/teacher/batches/{batch_code}/import-external-grades",
        files={"file": ("late_v1.json", late_external_packet, "application/json")},
    ).json()
    assert ext_res["accepted_to_reconciled"] == 0
    assert ext_res["sent_to_review_queue"] == 1
    assert ext_res["outcomes"][0]["reason_code"] == "STALE_VERSION_LATE_ARRIVAL"

    # Kiểm tra Lần 2 không hề bị dính điểm 4.0 của Lần 1, đồng thời Câu 2 tính đúng 0.5đ (3 ý đúng) và Câu 3 vào CAN_XEM_LAI (score=None)
    sub_det = teacher.get(f"/api/teacher/submissions/{sub_code}").json()
    ver2_obj = next(v for v in sub_det["versions"] if v["version_no"] == 2)
    assert ver2_obj["is_selected_for_grading"] == 1
    qs2 = ver2_obj["grade_record"]["question_scores"]
    assert qs2["C2"]["score"] == 0.5
    assert qs2["C3"]["status"] == "CAN_XEM_LAI"
    assert qs2["C3"]["score"] is None

    # Giáo viên chấm nháp Lần 2 = 8.5 điểm nhưng CHƯA bấm Công bố
    assert (
        teacher.post(
            f"/api/teacher/submissions/{sub_code}/versions/2/grade",
            json={"total_score": 8.5, "teacher_comment": "Nháp Lần 2 đạt 8.5", "review_flag": False},
        ).status_code
        == 200
    )

    # Học sinh vào xem trước khi công bố -> KHÔNG ĐƯỢC THẤY ĐIỂM NHÁP 8.5!
    stu_before_pub = stu.get(f"/api/student/my-submissions/{sub_code}").json()
    assert stu_before_pub["is_published"] is False
    assert stu_before_pub["official_score"] is None
    assert stu.get(f"/api/student/my-submissions/{sub_code}/graded-pdf").status_code == 403

    # Xuất Excel lúc này: cả học sinh chưa nộp (Trần Minh Châu) lẫn bài đang chấm nháp (8.5 nháp) đều phải để Ô ĐIỂM TRỐNG, KHÔNG xuất thành 0!
    excel_resp = teacher.get(f"/api/teacher/export-excel?batch_code={batch_code}")
    assert excel_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(excel_resp.content))
    ws = wb.active
    for row in ws.iter_rows(min_row=3, values_only=True):
        score_cell = row[10]  # Cột K: Điểm chính thức
        reason_cell = row[11]
        assert score_cell is None or score_cell == "", f"Điểm chưa chốt bị xuất sai thành {score_cell}!"
        assert reason_cell

    # Giáo viên bấm Công bố Lần 2 -> Học sinh thấy đúng 8.5!
    assert teacher.post(f"/api/teacher/submissions/{sub_code}/publish").status_code == 200
    stu_after_pub = stu.get(f"/api/student/my-submissions/{sub_code}").json()
    assert stu_after_pub["is_published"] is True
    assert stu_after_pub["official_score"] == 8.5

    # Giáo viên chỉnh sửa bài đã công bố lên 9.0 -> Lưu lịch sử, học sinh vẫn thấy 8.5 cho tới khi bấm Công bố lại!
    edit_r = teacher.post(
        f"/api/teacher/submissions/{sub_code}/versions/2/grade",
        json={"total_score": 9.0, "teacher_comment": "Cộng bổ sung 0.5đ câu 3", "edit_note": "Phúc khảo câu 3"},
    ).json()
    assert edit_r["requires_republish"] is True
    assert stu.get(f"/api/student/my-submissions/{sub_code}").json()["official_score"] == 8.5

    assert teacher.post(f"/api/teacher/submissions/{sub_code}/publish").status_code == 200
    assert stu.get(f"/api/student/my-submissions/{sub_code}").json()["official_score"] == 9.0


# ============================================================================
# CA NGHIỆM THU 5:
# Giả lập chụp trên iPhone & Android (xoay ảnh + cảnh báo ảnh mờ); thử Drive lỗi và mở lại thử lại.
# Không báo thành công giả, không tạo folder trùng, không thay đổi dữ liệu ngoài dự án.
# ============================================================================
def test_ca_5_iphone_android_drive_loi_khong_bao_thanh_cong_gia_va_toan_ven_kho_cu(isolated_env):
    app, settings, seed = isolated_env
    teacher = TestClient(app)
    _login_teacher(teacher)

    # Chụp dấu vết thời gian sửa của thư mục mẫu ngoài dự án để chứng minh không phát sinh thay đổi
    workspace_parent = Path(r"d:\19_Web_Cham_De_KT")
    mau_cham_mtime_before = (workspace_parent / "Mau cham" / "Giay bai lam.pdf").stat().st_mtime
    mau_de_mtime_before = (workspace_parent / "Mau de" / "Da_T9_CKI_De 01.docx").stat().st_mtime

    with seed["roster_csv"].open("rb") as rf:
        teacher.post("/api/teacher/students/import", files={"file": ("roster.csv", rf, "text/csv")})
    with seed["two_chapters_docx"].open("rb") as df:
        up = teacher.post(
            "/api/teacher/documents/upload",
            data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
            files={"file": ("de.docx", df, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        ).json()

    # 1. Bật giả lập lỗi Google Drive TRƯỚC KHI tạo đợt -> Đợt phải ở trạng thái CHUA_SAN_SANG (không báo sẵn sàng giả!)
    teacher.patch("/api/teacher/system-config", json={"simulate_drive_failure": True})
    created = teacher.post(
        "/api/teacher/documents/approve-and-create-batches",
        json={
            "document_id": up["document"]["id"],
            "items": [
                {
                    "suggestion_id": up["suggestions"][0]["id"],
                    "display_title": "Đề Ca 5 Kiểm Thử Lỗi Drive",
                    "assignment_type": "BTVN",
                    "class_name": "6A1",
                    "due_at_iso": "2026-12-29T21:00:00+07:00",
                    "expected_pages": 2,
                    "require_two_sided": True,
                    "allow_blank_back_confirm": True,
                }
            ],
        },
    ).json()["created_batches"][0]
    batch_code = created["batch_code"]
    assert created["drive_status"] == "LOI_DRIVE"
    assert created["status"] == "CHUA_SAN_SANG"

    # Học sinh vào lúc Drive chưa sẵn sàng -> Không cho nộp giả!
    iphone_headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
    }
    android_headers = {
        "User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
    }

    stu_iphone = TestClient(app, headers=iphone_headers)
    stu_iphone.post("/api/auth/student/login", json={"login_code": "nam6a1_01", "pin": "111222"})
    blocked_init = stu_iphone.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": "iphone-ca5-001"},
    )
    assert blocked_init.status_code == 400

    # 2. Drive hồi phục -> Giáo viên bấm Thử lại tạo thư mục 2 lần liên tiếp -> Chỉ tạo ĐÚNG 1 folder mã đợt, không tạo folder trùng!
    teacher.patch("/api/teacher/system-config", json={"simulate_drive_failure": False})
    retry1 = teacher.post(f"/api/teacher/batches/{batch_code}/retry-drive").json()
    retry2 = teacher.post(f"/api/teacher/batches/{batch_code}/retry-drive").json()
    assert retry1["ok"] is True and retry2["ok"] is True
    lesson_dir = settings.local_drive_root / "Studio_BTVN_Pilot" / "Toan" / "Khoi_6" / "Chuong_01" / "Bai_01"
    batch_dirs = [p for p in lesson_dir.iterdir() if p.is_dir()]
    assert len(batch_dirs) == 1 and batch_dirs[0].name == batch_code

    # 3. Chụp từ iPhone (xoay 90 độ + ảnh mờ cảnh báo) rồi Drive đột ngột lỗi đúng lúc bấm Hoàn tất (finalize) -> Không cấp biên nhận giả!
    in_ios = stu_iphone.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": "iphone-ca5-002"},
    ).json()
    vid_ios = in_ios["submission_version_id"]

    with seed["blurry"].open("rb") as bf:
        p1_ios = stu_iphone.post(
            f"/api/student/submissions/{vid_ios}/pages/1",
            data={"rotation_deg": "90"},
            files={"file": ("IMG_0001.JPG", bf, "image/jpeg")},
        ).json()
    assert p1_ios["page"]["is_blurry"] is True
    assert len(p1_ios["page"]["warnings"]) >= 1

    # Bật lỗi Drive ngay trước bước finalize
    teacher.patch("/api/teacher/system-config", json={"simulate_drive_failure": True})
    fin_fail = stu_iphone.post(
        f"/api/student/submissions/{vid_ios}/finalize",
        json={"idempotency_key": "ios-fin-key", "blank_back_confirmed": True},
    )
    assert fin_fail.status_code == 502  # Trung thực báo lỗi 502, không báo Đã nộp giả!

    # Khôi phục Drive & nộp lại từ phiên đang mở + thử thêm thiết bị Android
    teacher.patch("/api/teacher/system-config", json={"simulate_drive_failure": False})
    fin_ios_ok = stu_iphone.post(
        f"/api/student/submissions/{vid_ios}/finalize",
        json={"idempotency_key": "ios-fin-key", "blank_back_confirmed": True},
    )
    assert fin_ios_ok.status_code == 200
    assert fin_ios_ok.json()["receipt_code"].startswith("BN-")

    stu_android = TestClient(app, headers=android_headers)
    stu_android.post("/api/auth/student/login", json={"login_code": "nam6a1_02", "pin": "333444"})
    in_and = stu_android.post(
        "/api/student/submissions/init",
        json={"batch_code": batch_code, "client_attempt_token": "android-ca5-001"},
    ).json()
    with seed["page_1"].open("rb") as af:
        stu_android.post(
            f"/api/student/submissions/{in_and['submission_version_id']}/pages/1",
            data={"rotation_deg": "0"},
            files={"file": ("PXL_20261219.jpg", af, "image/jpeg")},
        )
    fin_and_ok = stu_android.post(
        f"/api/student/submissions/{in_and['submission_version_id']}/finalize",
        json={"idempotency_key": "and-fin-key", "blank_back_confirmed": True},
    )
    assert fin_and_ok.status_code == 200

    # 4. Xác nhận các tệp mẫu ngoài dự án hoàn toàn không bị chạm tới
    assert (workspace_parent / "Mau cham" / "Giay bai lam.pdf").stat().st_mtime == mau_cham_mtime_before
    assert (workspace_parent / "Mau de" / "Da_T9_CKI_De 01.docx").stat().st_mtime == mau_de_mtime_before
