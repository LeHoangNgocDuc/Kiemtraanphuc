"""
Nạp dữ liệu giả lập khởi đầu vào CSDL bản thử (backend/data/anphuc_btvn_pilot.sqlite3)
để giáo viên mở link web thử có sẵn ngay danh sách lớp giả lập 6A1 và 1 đợt bài mẫu trong Studio_BTVN_Pilot.
Tuyệt đối không dùng bất kỳ dữ liệu học sinh thật nào.
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from backend.app import create_app
from scripts.generate_pilot_seed_data import generate_all_seed_files


def main() -> None:
    seed = generate_all_seed_files()
    app = create_app()
    client = TestClient(app)

    r_login = client.post(
        "/api/auth/teacher/login",
        json={"username": "gv_anphuc_pilot", "password": "AnPhuc@Pilot2026"},
    )
    r_login.raise_for_status()

    with seed["roster_csv"].open("rb") as rf:
        client.post("/api/teacher/students/import", files={"file": ("roster.csv", rf, "text/csv")}).raise_for_status()

    existing_batches = client.get("/api/teacher/batches").json()["batches"]
    if not existing_batches:
        with seed["two_chapters_docx"].open("rb") as df:
            up = client.post(
                "/api/teacher/documents/upload",
                data={"subject": "Toán", "grade": "6", "book_source": "Kết nối tri thức"},
                files={"file": (seed["two_chapters_docx"].name, df, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).json()

        rubric = {
            "questions": [
                {"id": "C1", "label": "Câu 1 (Trắc nghiệm)", "type": "MCQ", "correct_answer": "B", "max_points": 1.0},
                {
                    "id": "C2",
                    "label": "Câu 2 (Đúng/Sai - không cộng đều)",
                    "type": "TRUE_FALSE",
                    "sub_answers": {"a": "D", "b": "S", "c": "D", "d": "D"},
                    "scoring_rule": "gdpt2018_non_uniform",
                    "max_points": 1.0,
                },
                {"id": "C3", "label": "Câu 3 (Đáp số ngắn)", "type": "SHORT_ANSWER", "correct_answer": "0,5", "max_points": 1.0},
                {"id": "TL1", "label": "Bài Tự luận (chấm trên ảnh)", "type": "ESSAY", "max_points": 7.0},
            ]
        }
        created = client.post(
            "/api/teacher/documents/approve-and-create-batches",
            json={
                "document_id": up["document"]["id"],
                "items": [
                    {
                        "suggestion_id": up["suggestions"][0]["id"],
                        "display_title": "[PILOT] BTVN Toán 6 - Chương 1 Bài 1 Tập hợp",
                        "assignment_type": "BTVN",
                        "class_name": "6A1",
                        "due_at_iso": "2026-12-30T21:00:00+07:00",
                        "expected_pages": 2,
                        "require_two_sided": True,
                        "allow_blank_back_confirm": True,
                        "allow_resubmit": True,
                        "allow_late": True,
                        "allow_unlisted_student": True,
                        "allow_student_view_source_doc": True,
                        "grading_mode": "HYBRID",
                        "rubric": rubric,
                    }
                ],
            },
        ).json()
        print("Đã tạo đợt bài thử nghiệm mẫu:", created["created_batches"][0]["batch_code"])
    else:
        print("Đợt bài thử nghiệm đã sẵn có:", existing_batches[0]["batch_code"])


if __name__ == "__main__":
    main()
