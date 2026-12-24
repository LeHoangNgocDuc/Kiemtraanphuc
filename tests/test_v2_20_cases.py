from __future__ import annotations

import base64
import io
import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Settings, load_settings


def _sample_catalog_rows() -> list[list[str]]:
    """
    Mảng dòng B..L tương ứng cấu trúc thực tế của CAY_THU_MUC:
    [Khối, Lớp, Tên thư mục, Link, Năm học, Cấp, Phân loại, Đường dẫn, FOLDER_ID, PARENT_ID, Trạng thái]
    """
    return [
        ["", "", "Nam 26_27", "", "Nam 26_27", "1", "Năm học", "Nam 26_27", "F_YEAR", "ROOT", "ACTIVE"],
        ["6", "6A", "Lớp 6A", "", "Nam 26_27", "2", "Lớp", "Nam 26_27/Lớp 6A", "F_6A", "F_YEAR", "ACTIVE"],
        ["6", "6A", "2. HKI", "", "Nam 26_27", "3", "Kỳ", "Nam 26_27/Lớp 6A/2. HKI", "F_6A_CKI", "F_6A", "ACTIVE"],
        ["6", "6A", "CKI_Toan 6A_L1", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 6A/2. HKI/CKI_Toan 6A_L1", "F_6A_L1", "F_6A_CKI", "ACTIVE"],
        ["6", "6A", "02_Bai_lam_goc", "", "Nam 26_27", "5", "Nội bộ", "Nam 26_27/Lớp 6A/2. HKI/CKI_Toan 6A_L1/02_Bai_lam_goc", "F_6A_L1_IN", "F_6A_L1", "ACTIVE"],
        ["6", "6A", "03_Bai_da_cham_Topo", "", "Nam 26_27", "5", "Nội bộ", "Nam 26_27/Lớp 6A/2. HKI/CKI_Toan 6A_L1/03_Bai_da_cham_Topo", "F_6A_L1_TOPO", "F_6A_L1", "ACTIVE"],
        ["6", "6B", "Lớp 6B", "", "Nam 26_27", "2", "Lớp", "Nam 26_27/Lớp 6B", "F_6B", "F_YEAR", "ACTIVE"],
        ["6", "6B", "2. HKI", "", "Nam 26_27", "3", "Kỳ", "Nam 26_27/Lớp 6B/2. HKI", "F_6B_CKI", "F_6B", "ACTIVE"],
        ["6", "6B", "CKI_Toan 6B_L1", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 6B/2. HKI/CKI_Toan 6B_L1", "F_6B_L1", "F_6B_CKI", "ACTIVE"],
        ["6", "6B", "CKI_6B_L2", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 6B/2. HKI/CKI_6B_L2", "F_6B_L2", "F_6B_CKI", "ACTIVE"],
        ["6", "6B", "01_De_va_Dap_an", "", "Nam 26_27", "5", "Nội bộ", "Nam 26_27/Lớp 6B/2. HKI/CKI_6B_L2/01_De_va_Dap_an", "F_6B_L2_DA", "F_6B_L2", "ACTIVE"],
        # Trường hợp lớp 9A: thư mục lồng nhau Lan 1 > CKI_Toan 9_Lan 1 -> chỉ 1 thẻ Lần 1
        ["9", "9A", "Lớp 9A", "", "Nam 26_27", "2", "Lớp", "Nam 26_27/Lớp 9A", "F_9A", "F_YEAR", "ACTIVE"],
        ["9", "9A", "2. HKI", "", "Nam 26_27", "3", "Kỳ", "Nam 26_27/Lớp 9A/2. HKI", "F_9A_CKI", "F_9A", "ACTIVE"],
        ["9", "9A", "Lan 1", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 9A/2. HKI/Lan 1", "F_9A_WRAP", "F_9A_CKI", "ACTIVE"],
        ["9", "9A", "CKI_Toan 9_Lan 1", "", "Nam 26_27", "5", "Đợt", "Nam 26_27/Lớp 9A/2. HKI/Lan 1/CKI_Toan 9_Lan 1", "F_9A_INNER", "F_9A_WRAP", "ACTIVE"],
    ]


@pytest.fixture()
def v2_client(tmp_path: Path):
    os.environ["DATABASE_PATH"] = str(tmp_path / "test_v2.sqlite3")
    os.environ["PILOT_TEACHER_PASSWORD"] = "TestGV@2026"
    settings = load_settings()
    settings.database_path = tmp_path / "test_v2.sqlite3"
    settings.uploads_dir = tmp_path / "uploads"
    settings.local_drive_root = tmp_path / "drive"
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    settings.local_drive_root.mkdir(parents=True, exist_ok=True)
    app = create_app(settings)
    client = TestClient(app)
    # Login teacher
    r = client.post("/api/v2/teacher/login", json={"password": settings.pilot_teacher_password})
    assert r.status_code == 200
    t_tok = r.json()["token"]
    # Import catalog rows
    res = client.post(
        "/api/v2/teacher/import-catalog-rows",
        json=_sample_catalog_rows(),
        headers={"Authorization": f"Bearer {t_tok}"},
    )
    assert res.status_code == 200
    # Import roster CSV (6B has duplicate name & leading-0 PIN, 6A has 1 student, 9A has NO roster)
    roster_csv = (
        "Lớp,Họ tên,SĐT,Ghi chú\n"
        "6B,Nguyễn Văn An,0901230123,\n"
        "6B,Nguyễn Văn An,0904564567,\n"
        "6A,Trần Minh Châu,0912340088,\n"
    )
    rr = client.post(
        "/api/v2/teacher/import-roster-csv",
        files={"file": ("roster.csv", roster_csv.encode("utf-8"), "text/csv")},
        headers={"Authorization": f"Bearer {t_tok}"},
    )
    assert rr.status_code == 200
    return client, {"Authorization": f"Bearer {t_tok}"}


def test_all_20_cases_and_5_step_smoke(v2_client):
    client, th = v2_client
    dash = client.get("/api/v2/teacher/dashboard", headers=th).json()

    # Case 18: Thư mục lồng nhau lớp 9A không hiển thị trùng Lần 1
    b_9a = [b for b in dash["batches"] if b["class_id"] == "9A"]
    assert len(b_9a) == 1 and b_9a[0]["round_no"] == 1 and b_9a[0]["wrapper_folder_id"] == "F_9A_WRAP"

    # Case 19: Hai lần kiểm tra lớp 6B phân biệt đúng từng lần
    b_6b = sorted([b for b in dash["batches"] if b["class_id"] == "6B"], key=lambda x: x["round_no"])
    assert len(b_6b) == 2
    assert b_6b[0]["display_title"] == "Cuối kỳ I – Lần 1"
    assert b_6b[1]["display_title"] == "Cuối kỳ I – Lần 2"

    # Case 1 + 5-step teacher smoke test: Thêm CKI_Toan 6B_L3
    rows_plus_l3 = _sample_catalog_rows() + [
        ["6", "6B", "CKI_Toan 6B_L3", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 6B/2. HKI/CKI_Toan 6B_L3", "F_6B_L3", "F_6B_CKI", "ACTIVE"],
    ]
    assert client.post("/api/v2/teacher/import-catalog-rows", json=rows_plus_l3, headers=th).status_code == 200
    dash2 = client.get("/api/v2/teacher/dashboard", headers=th).json()
    l3 = next(b for b in dash2["batches"] if b["folder_id"] == "F_6B_L3")
    assert l3["display_title"] == "Cuối kỳ I – Lần 3"
    # Mở đợt L1, L2, L3 cho 6B
    for b in [x for x in dash2["batches"] if x["class_id"] == "6B"]:
        assert client.patch(f"/api/v2/teacher/batches/{b['batch_id']}", json={"state": "OPEN"}, headers=th).status_code == 200

    # Case 2: Đổi tên thư mục -> giữ nguyên batch_id
    renamed = [list(r) for r in rows_plus_l3]
    for r in renamed:
        if r[8] == "F_6B_L3":
            r[2] = "CKI_Toan 6B_Lan 3_Moi"
    client.post("/api/v2/teacher/import-catalog-rows", json=renamed, headers=th)
    l3_after = next(b for b in client.get("/api/v2/teacher/dashboard", headers=th).json()["batches"] if b["folder_id"] == "F_6B_L3")
    assert l3_after["batch_id"] == l3["batch_id"] and l3_after["raw_folder_name"] == "CKI_Toan 6B_Lan 3_Moi"

    # Case 3: Thêm lớp mới 10A -> website tự bổ sung khối 10 & lớp 10A
    rows_new_cls = renamed + [["", "10A", "Lớp 10A", "", "Nam 26_27", "2", "Lớp", "Nam 26_27/Lớp 10A", "F_10A", "F_YEAR", "ACTIVE"]]
    client.post("/api/v2/teacher/import-catalog-rows", json=rows_new_cls, headers=th)
    grades = client.get("/api/v2/catalog/grades").json()["grades"]
    assert any(g["grade"] == "10" and "10A" in g["classes"] for g in grades)

    # Case 4: Thêm lần kiểm tra mới L4 -> tự bổ sung
    rows_l4 = rows_new_cls + [["6", "6B", "CKI_Toan 6B_L4", "", "Nam 26_27", "4", "Đợt", "Nam 26_27/Lớp 6B/2. HKI/CKI_Toan 6B_L4", "F_6B_L4", "F_6B_CKI", "ACTIVE"]]
    client.post("/api/v2/teacher/import-catalog-rows", json=rows_l4, headers=th)
    assert any(b["folder_id"] == "F_6B_L4" and b["round_no"] == 4 for b in client.get("/api/v2/teacher/dashboard", headers=th).json()["batches"])

    # Case 5: Cập nhật đề PDF mới vào thư mục cũ (kiểm tra quyền xem đề sau khi mở)
    assert client.patch(f"/api/v2/teacher/batches/{l3['batch_id']}", json={"exam_file_id": "EXAM_PDF_123456", "exam_file_name": "De_CKI_L3.pdf"}, headers=th).status_code == 200

    # Case 6 + Case 9: Đăng nhập đúng (PIN có số 0 đầu, phân biệt 2 học sinh trùng tên)
    an1_res = client.post("/api/v2/student/login", json={"class_id": "6B", "full_name": "  nguyen van an  ", "pin": "0123"})
    an2_res = client.post("/api/v2/student/login", json={"class_id": "6B", "full_name": "NGUYỄN VĂN AN", "pin": "4567"})
    assert an1_res.status_code == 200 and an2_res.status_code == 200
    assert an1_res.json()["session"]["owner_id"] != an2_res.json()["session"]["owner_id"]
    h_an1 = {"Authorization": f"Bearer {an1_res.json()['token']}"}
    h_an2 = {"Authorization": f"Bearer {an2_res.json()['token']}"}

    # Case 7: Đăng nhập sai mã
    assert client.post("/api/v2/student/login", json={"class_id": "6B", "full_name": "Nguyễn Văn An", "pin": "9999"}).status_code == 401

    # Verify 5-step smoke test: 6B sees Lần 3, 6A does NOT see 6B exams
    home_6b = client.get("/api/v2/student/home", headers=h_an1).json()
    assert any("Lần 3" in e["title"] for e in home_6b["open_exams"])
    assert client.get(f"/api/v2/student/exams/{l3['batch_id']}/preview-url", headers=h_an1).status_code == 200
    # Không lộ thư mục nội bộ 01_De_va_Dap_an / 02_Bai_lam_goc / 03_Bai_da_cham_Topo
    assert "01_De_va_Dap_an" not in str(home_6b) and "02_Bai_lam_goc" not in str(home_6b) and "Topo" not in str(home_6b)

    chau_res = client.post("/api/v2/student/login", json={"class_id": "6A", "full_name": "Trần Minh Châu", "pin": "0088"})
    assert chau_res.status_code == 200
    h_6a = {"Authorization": f"Bearer {chau_res.json()['token']}"}
    home_6a = client.get("/api/v2/student/home", headers=h_6a).json()
    assert all(e["class_id"] == "6A" for e in home_6a["open_exams"])
    assert client.get(f"/api/v2/student/exams/{l3['batch_id']}/preview-url", headers=h_6a).status_code == 403

    # Case 8: Lớp 9A chưa có danh sách -> cho tự đăng ký; lớp 6B đã có danh sách -> CHẶN
    tmp_9a = client.post("/api/v2/student/register-temp", json={"class_id": "9A", "full_name": "Lê Tạm 9A"})
    assert tmp_9a.status_code == 200 and tmp_9a.json()["recovery_code"].startswith("KP-")
    assert client.post("/api/v2/student/register-temp", json={"class_id": "6B", "full_name": "Giả Mạo"}).status_code == 403

    # Case 10 + 11: Tải tuần tự từng trang (resume)
    cs_id = "CS_MULTI_10"
    assert client.post("/api/v2/student/upload-page", data={"batch_id": b_6b[0]["batch_id"], "client_session_id": cs_id, "page_index": "1"}, files={"file": ("p1.jpg", b"page1bytes", "image/jpeg")}, headers=h_an1).status_code == 200
    # Gửi lại trang 1 (resume) -> reused=True
    re_p1 = client.post("/api/v2/student/upload-page", data={"batch_id": b_6b[0]["batch_id"], "client_session_id": cs_id, "page_index": "1"}, files={"file": ("p1.jpg", b"page1bytes", "image/jpeg")}, headers=h_an1)
    assert re_p1.status_code == 200 and re_p1.json()["reused"] is True
    assert client.post("/api/v2/student/upload-page", data={"batch_id": b_6b[0]["batch_id"], "client_session_id": cs_id, "page_index": "2"}, files={"file": ("p2.jpg", b"page2bytes", "image/jpeg")}, headers=h_an1).status_code == 200

    # Case 12: Bấm nộp liên tục -> chỉ tạo 1 bài nộp
    sub_a = client.post("/api/v2/student/finalize-submission", json={"batch_id": b_6b[0]["batch_id"], "client_session_id": cs_id, "page_count": 2}, headers=h_an1).json()
    sub_b = client.post("/api/v2/student/finalize-submission", json={"batch_id": b_6b[0]["batch_id"], "client_session_id": cs_id, "page_count": 2}, headers=h_an1).json()
    assert sub_a["submission"]["submission_id"] == sub_b["submission"]["submission_id"]
    assert sub_b["duplicate_prevented"] is True
    sub1_id = sub_a["submission"]["submission_id"]

    # Nộp bài cho An 2 (Case 14 + 20)
    fake_pdf = base64.b64encode(b"%PDF-1.4\n%%EOF").decode("ascii")
    sub2 = client.post("/api/v2/student/finalize-submission", json={"batch_id": b_6b[0]["batch_id"], "client_session_id": "CS_AN2", "page_count": 1, "merged_pdf_base64": fake_pdf}, headers=h_an2).json()
    sub2_id = sub2["submission"]["submission_id"]
    assert sub1_id != sub2_id

    # Case 15: Chỉ 1 AI có điểm -> tiếp tục chờ (Đang chấm)
    client.post("/api/v2/teacher/ai-result", json={"submission_id": sub1_id, "batch_id": b_6b[0]["batch_id"], "source": "GEMINI", "score": "8,0", "max_score": 10, "result_file_id": "RES_G1", "status": "FINAL"}, headers=th)
    st_after_1 = next(x for x in client.get("/api/v2/student/home", headers=h_an1).json()["results"] if x["submission"]["submission_id"] == sub1_id)
    assert st_after_1["result"] is None and "1/2" in st_after_1["status_label"]

    # Case 13: Hai AI trùng điểm (8,0 == 8.0) -> trả 1 bản kết quả
    client.post("/api/v2/teacher/ai-result", json={"submission_id": sub1_id, "batch_id": b_6b[0]["batch_id"], "source": "DOT", "score": "8.00", "max_score": 10, "result_file_id": "RES_D1", "status": "FINAL"}, headers=th)
    st_after_2 = next(x for x in client.get("/api/v2/student/home", headers=h_an1).json()["results"] if x["submission"]["submission_id"] == sub1_id)
    assert st_after_2["result"] is not None and float(st_after_2["result"]["score"]) == 8.0
    pub1_id = st_after_2["result"]["publication_id"]

    # Case 14: Hai AI lệch điểm -> báo giáo viên
    client.post("/api/v2/teacher/ai-result", json={"submission_id": sub2_id, "batch_id": b_6b[0]["batch_id"], "source": "GEMINI", "score": "8.0", "max_score": 10, "result_file_id": "RES_G2", "status": "FINAL"}, headers=th)
    client.post("/api/v2/teacher/ai-result", json={"submission_id": sub2_id, "batch_id": b_6b[0]["batch_id"], "source": "DOT", "score": "8.5", "max_score": 10, "result_file_id": "RES_D2", "status": "FINAL"}, headers=th)
    alerts_now = client.get("/api/v2/teacher/dashboard", headers=th).json()["alerts"]
    assert any(a["submission_id"] == sub2_id and a["reason"] == "LECH_DIEM_2_NGUON" for a in alerts_now)

    # Case 17: An 2 cố truy cập kết quả An 1 -> 403 Forbidden
    assert client.get(f"/api/v2/student/results/{pub1_id}", headers=h_an2).status_code == 403
    assert client.get(f"/api/v2/student/results/{pub1_id}", headers=h_an1).status_code == 200

    # Case 16: Yêu cầu chấm lại & chặn gửi trùng
    rv1 = client.post("/api/v2/student/regrade-request", json={"publication_id": pub1_id, "question": "3", "page": "2", "reason": "Thiếu điểm câu 3"}, headers=h_an1)
    assert rv1.status_code == 200
    assert client.post("/api/v2/student/regrade-request", json={"publication_id": pub1_id, "question": "3", "page": "2", "reason": "Gửi lại lần nữa"}, headers=h_an1).status_code == 409

    # Autocomplete tên có dấu / không dấu (không lộ SĐT/PIN/owner_id)
    assert client.get("/api/v2/student/suggest-names?class_id=6B&q=a").json()["names"] == []
    sug = client.get("/api/v2/student/suggest-names?class_id=6B&q=van an").json()
    assert sug["names"] == ["Nguyễn Văn An"]
    assert "0123" not in str(sug) and "owner_id" not in str(sug)

    # GV thêm nhanh 1 học sinh (PIN có số 0 đầu) & chống trùng
    add_r = client.post("/api/v2/teacher/students", json={"class_id": "6B", "display_name": "Phạm Ngọc Mai", "phone_or_pin": "0042", "note": "Học sinh mới"}, headers=th)
    assert add_r.status_code == 200
    assert client.post("/api/v2/teacher/students", json={"class_id": "6B", "display_name": "Phạm Ngọc Mai", "phone_or_pin": "0042"}, headers=th).status_code == 409
    assert client.get("/api/v2/student/suggest-names?class_id=6B&q=ngoc mai").json()["names"] == ["Phạm Ngọc Mai"]
    assert client.post("/api/v2/student/login", json={"class_id": "6B", "full_name": "Phạm Ngọc Mai", "pin": "0042"}).status_code == 200

    # GV nạp thêm bằng Excel (.xlsx) tab Tat_ca từ dòng 4 cột B..E (tự chống trùng)
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tat_ca"
    ws.append(["", "", "", "", ""])
    ws.append(["", "", "", "", ""])
    ws.append(["STT", "Lớp", "Họ tên", "SĐT", "Ghi chú"])
    ws.append([1, "6B", "Nguyễn Văn An", "0901230123", "Trùng cũ"])
    ws.append([2, "6B", "Đỗ Gia Bảo", "0987654321", "Mới từ Excel"])
    buf = io.BytesIO()
    wb.save(buf)
    imp_x = client.post(
        "/api/v2/teacher/import-roster",
        files={"file": ("ds_lop.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=th,
    )
    assert imp_x.status_code == 200
    assert imp_x.json()["inserted"] == 1 and imp_x.json()["skipped_duplicate"] == 1
    assert "Đỗ Gia Bảo" in client.get("/api/v2/student/suggest-names?class_id=6B&q=gia bao").json()["names"]

    # Smart Excel import (không có tab Tat_ca, có cột STT và SĐT kiểu float 901234567.0)
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.append(["STT", "Lớp", "Họ và tên", "SĐT phụ huynh", "Ghi chú"])
    ws2.append([1, "7A", "Hoàng Tuấn Kiệt", 901234567.0, "Float phone"])
    buf2 = io.BytesIO()
    wb2.save(buf2)
    imp_x2 = client.post(
        "/api/v2/teacher/import-roster",
        files={"file": ("lop7a.xlsx", buf2.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=th,
    )
    assert imp_x2.status_code == 200 and imp_x2.json()["inserted"] == 1 and imp_x2.json()["needs_review"] == 0
    assert client.post("/api/v2/student/login", json={"class_id": "7A", "full_name": "Hoàng Tuấn Kiệt", "pin": "4567"}).status_code == 200

    # Stateless signed token format check
    assert th["Authorization"].startswith("Bearer v2.")
