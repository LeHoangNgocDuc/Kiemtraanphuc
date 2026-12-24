from __future__ import annotations

import csv
import io
import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# =============================================================================
# HẰNG SỐ HỆ THỐNG AN PHÚC V2.0 (DÙNG ĐÚNG TÀI NGUYÊN ĐÃ CÓ, KHÔNG TẠO TRÙNG)
# =============================================================================
ROOT_FOLDER_ID = "1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q"
CATALOG_SPREADSHEET_ID = "1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk"
CATALOG_TAB = "CAY_THU_MUC"
CATALOG_HEADER_ROW = 5
CATALOG_DATA_START_ROW = 6
CATALOG_CACHE_TTL_SEC = 60.0

HIDDEN_FOLDER_EXACT = {
    "01_de_va_dap_an",
    "02_bai_lam_goc",
    "03_bai_da_cham",
    "03_bai_da_cham_topo",
    "03_bai_da_cham_ca_lop",
    "04_bang_diem_excel",
    "05_can_xem_lai",
}

HIDDEN_FOLDER_KEYWORDS = (
    "01_de_va_dap_an",
    "02_bai_lam_goc",
    "03_bai_da_cham",
    "04_bang_diem_excel",
    "05_can_xem_lai",
    "dap an",
    "huong dan cham",
    "loi giai",
    "noi bo",
    "bang diem",
    "can xem lai",
    "bai lam goc",
    "bai da cham",
    "xu ly noi bo",
)

OPERATIONAL_KEYWORDS = (
    "topo",
    "cham",
    "ai_",
    "_ai",
    "gemini",
    "dot_",
    "ket_qua",
    "ket qua",
    "bai_lam",
    "bai lam",
    "bang_diem",
    "bang diem",
    "excel",
    "dap_an",
    "dap an",
    "xem_lai",
    "xem lai",
    "ocr",
    "draft",
    "nhap",
    "temp",
    "tam",
)

TERM_LABELS = {
    "GKI": "Giữa kỳ I",
    "CKI": "Cuối kỳ I",
    "GKII": "Giữa kỳ II",
    "CKII": "Cuối kỳ II",
}

TERM_ORDER = {
    "GKI": 1,
    "CKI": 2,
    "GKII": 3,
    "CKII": 4,
    "TX": 5,
    "KHAC": 9,
}


def strip_accents(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text).lower()).strip()


def norm_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", norm_key(text)).strip("_")
    return s


def extract_grade(grade_col: str, class_col: str, folder_name: str = "") -> str:
    g = re.search(r"(6|7|8|9|10|11|12)", str(grade_col or ""))
    if g:
        return g.group(1)
    c = re.match(r"^\s*(?:lop\s*)?(10|11|12|[6-9])", norm_key(class_col))
    if c:
        return c.group(1)
    f = re.search(r"(?:lop|toan|khoi)\s*(10|11|12|[6-9])", norm_key(folder_name))
    if f:
        return f.group(1)
    return ""


def normalize_class_name(class_col: str, grade_col: str = "") -> str:
    raw = str(class_col or "").strip()
    if not raw:
        return ""
    cleaned = re.sub(r"^\s*(?:lớp|lop)\s+", "", raw, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+", "", cleaned).upper()
    if cleaned:
        return cleaned
    return extract_grade(grade_col, raw)


def display_school_year(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    m = re.search(r"(\d{2,4})\s*[_/\-–]\s*(\d{2,4})", s)
    if m:
        y1, y2 = m.group(1), m.group(2)
        if len(y1) == 2:
            y1 = "20" + y1
        if len(y2) == 2:
            y2 = "20" + y2
        return f"Năm học {y1}–{y2}"
    if re.search(r"20\d{2}", s):
        return s if "năm học" in s.lower() else f"Năm học {s}"
    return s


def detect_category(name: str, path: str = "", phan_loai: str = "") -> str:
    combined = norm_key(f"{phan_loai} {name} {path}")
    if "thuong xuyen" in combined or "ktx" in combined or "btvn" in combined:
        return "TX"
    if (
        "dinh ky" in combined
        or "gki" in combined
        or "gkii" in combined
        or "cki" in combined
        or "ckii" in combined
        or "hki" in combined
        or "hkii" in combined
        or "giua ky" in combined
        or "cuoi ky" in combined
        or "giua ki" in combined
        or "cuoi ki" in combined
    ):
        return "DK"
    return ""


def detect_term(name: str, path: str = "") -> str:
    # Kiểm tra tên thư mục trước để tránh kế thừa nhầm từ path
    for candidate in (name, path):
        nk = norm_key(candidate)
        if re.search(r"\b(?:1\.\s*)?gk\s*1\b|\bgki\b|giua\s*k[yi]\s*(?:i|1)\b", nk):
            return "GKI"
        if re.search(r"\b(?:3\.\s*)?gk\s*2\b|\bgkii\b|giua\s*k[yi]\s*(?:ii|2)\b", nk):
            return "GKII"
        if re.search(r"\b(?:4\.\s*)?ck\s*2\b|\bckii\b|\bhkii\b|cuoi\s*k[yi]\s*(?:ii|2)\b", nk):
            return "CKII"
        if re.search(r"\b(?:2\.\s*)?hk\s*1\b|\bhki\b|\bcki\b|\bck\s*1\b|cuoi\s*k[yi]\s*(?:i|1)\b", nk):
            return "CKI"
    return ""


def detect_round_no(name: str) -> int | None:
    """
    Nhận diện linh hoạt L1, L2, Lan 1, Lan_1, Lần 1, CKI_Toan 6B_L1, CKI_6B_L2, CKI_Toan 9_Lan 1.
    TUYỆT ĐỐI KHÔNG biến "Đề 01" / "De 01" thành "Lần 1".
    """
    s = str(name or "").strip()
    nk = norm_key(s)
    # Loại bỏ phần "de 01", "de_02", "ma de 01" trước khi tìm số lần
    cleaned = re.sub(r"(?:ma\s*)?\bde\s*[_\-]?\s*0*\d+[a-z]?\b", " ", nk)
    m = re.search(r"(?:^|[\s_\-\.])(?:lan|l)\s*[_\-]?\s*0*(\d+)(?:$|[\s_\-\._])", cleaned)
    if m:
        return int(m.group(1))
    return None


def detect_exam_code(name: str) -> str:
    nk = norm_key(name)
    m = re.search(r"(?:^|[\s_\-\.])de\s*[_\-]?\s*0*(\d+[a-z]?)(?:$|[\s_\-\.])", nk)
    if m:
        val = m.group(1).upper()
        if val.isdigit():
            return f"D{int(val):02d}"
        return f"D{val}"
    return ""


def is_hidden_folder(name: str, phan_loai: str = "", path: str = "") -> bool:
    n_slug = norm_slug(name)
    n_key = norm_key(name)
    p_key = norm_key(phan_loai)
    if n_slug in HIDDEN_FOLDER_EXACT:
        return True
    for kw in HIDDEN_FOLDER_KEYWORDS:
        if kw in n_key or kw in p_key:
            return True
    # Nếu đường dẫn chứa thư mục nội bộ ở cấp cha
    if path:
        for seg in re.split(r"[/\\>]+", path):
            seg_slug = norm_slug(seg)
            seg_key = norm_key(seg)
            if seg_slug in HIDDEN_FOLDER_EXACT:
                return True
            if any(kw in seg_key for kw in HIDDEN_FOLDER_KEYWORDS):
                return True
    return False


def is_operational_folder(name: str, phan_loai: str = "") -> bool:
    n_key = norm_key(name)
    p_key = norm_key(phan_loai)
    if is_hidden_folder(name, phan_loai):
        return True
    if any(k in p_key for k in ("noi bo", "xu ly", "ket qua", "bai lam", "he thong", "ai")):
        return True
    # Tránh nhầm thư mục bài kiểm tra chính như "CKI_Toan 6B_L1"
    if re.search(r"\b(?:cki|ckii|gki|gkii|hki|hkii)\b", n_key) and not any(
        kw in n_key for kw in ("topo", "cham", "bai_lam", "bai lam", "bang_diem", "bang diem", "dap_an", "dap an", "xem_lai", "xem lai")
    ):
        return False
    return any(kw in n_key for kw in OPERATIONAL_KEYWORDS)


def is_exam_folder_candidate(name: str, phan_loai: str = "", path: str = "") -> bool:
    if is_hidden_folder(name, phan_loai, path):
        return False
    if is_operational_folder(name, phan_loai):
        return False
    rno = detect_round_no(name)
    term = detect_term(name)
    # Thư mục cấp kỳ (như "2. HKI") không phải 1 đợt kiểm tra lá nếu không có số lần
    if rno is not None:
        return True
    if term and re.search(r"(?:^|[\s_\-])(?:de|kt|toan)\b", norm_key(name)):
        # Ví dụ "CKI_Toan 6B_De 01" không có chữ Lần
        if detect_exam_code(name):
            return True
    return False


def prettify_folder_name(raw_name: str, term: str = "", round_no: int | None = None, category: str = "") -> str:
    s = str(raw_name or "").strip()
    if not s:
        return ""
    nk = norm_key(s)
    # Năm học
    if re.match(r"^nam\s*\d{2,4}\s*[_/\-–]\s*\d{2,4}$", nk):
        return display_school_year(s)
    # Lớp
    m_cls = re.match(r"^(?:lop)\s*([0-9a-z]+)$", nk)
    if m_cls:
        return f"Lớp {m_cls.group(1).upper()}"
    # Loại kiểm tra
    if re.match(r"^(?:\d+\.\s*)?kiem tra thuong xuyen$", nk):
        return "Kiểm tra thường xuyên"
    if re.match(r"^(?:\d+\.\s*)?kiem tra dinh ky$", nk):
        return "Kiểm tra định kỳ"
    # Kỳ kiểm tra
    if re.match(r"^(?:\d+\.\s*)?(?:gki|gk\s*1|giua k[yi] (?:i|1))$", nk):
        return "Giữa kỳ I"
    if re.match(r"^(?:\d+\.\s*)?(?:hki|cki|ck\s*1|cuoi k[yi] (?:i|1))$", nk):
        return "Cuối kỳ I"
    if re.match(r"^(?:\d+\.\s*)?(?:gkii|gk\s*2|giua k[yi] (?:ii|2))$", nk):
        return "Giữa kỳ II"
    if re.match(r"^(?:\d+\.\s*)?(?:ckii|hkii|ck\s*2|cuoi k[yi] (?:ii|2))$", nk):
        return "Cuối kỳ II"
    # Thư mục dạng "Lan 1", "Lan_2", "L1"
    if round_no is not None and re.match(r"^(?:lan|l)\s*[_\-]?\s*0*\d+$", nk):
        return f"Lần {round_no}"
    # Thư mục đợt kiểm tra có kỳ + lần (VD: CKI_Toan 6B_L1, CKI_6B_L2, CKI_Toan 9_Lan 1)
    if term and term in TERM_LABELS and round_no is not None:
        return f"{TERM_LABELS[term]} – Lần {round_no}"
    if round_no is not None and category == "TX":
        return f"Kiểm tra thường xuyên – Lần {round_no}"
    # Bỏ tiền tố số thứ tự như "1. "
    return re.sub(r"^\s*\d+\.\s*", "", s).strip()


def extract_drive_id_from_url(url_or_id: str) -> str:
    s = str(url_or_id or "").strip()
    if not s:
        return ""
    if re.match(r"^[A-Za-z0-9_\-]{12,}$", s) and "/" not in s:
        return s
    for pat in (r"/folders/([A-Za-z0-9_\-]{12,})", r"/d/([A-Za-z0-9_\-]{12,})", r"[?&]id=([A-Za-z0-9_\-]{12,})"):
        m = re.search(pat, s)
        if m:
            return m.group(1)
    return ""


def parse_sheet_rows_to_records(values_b_to_l: list[list[Any]]) -> list[dict[str, str]]:
    """
    Chuyển đổi mảng dòng đọc từ cột B..L (từ dòng 6 trở đi) của CAY_THU_MUC
    thành danh sách bản ghi chuẩn hóa. Không cố định số dòng hay danh sách lớp.
    """
    records: list[dict[str, str]] = []
    for idx, row in enumerate(values_b_to_l):
        padded = [str(row[i]).strip() if i < len(row) and row[i] is not None else "" for i in range(11)]
        if not any(padded):
            continue
        folder_id = padded[8] or extract_drive_id_from_url(padded[3])
        if not folder_id:
            continue
        khoi_raw, lop_raw, name, link, nam_hoc, cap, phan_loai, duong_dan, _, parent_id, trang_thai = padded
        class_id = normalize_class_name(lop_raw, khoi_raw)
        grade = extract_grade(khoi_raw, class_id or lop_raw, name)
        records.append({
            "row_no": str(CATALOG_DATA_START_ROW + idx),
            "grade": grade,
            "class_id": class_id,
            "class_raw": lop_raw,
            "folder_name": name,
            "drive_url": link or f"https://drive.google.com/drive/folders/{folder_id}",
            "school_year_raw": nam_hoc,
            "school_year": display_school_year(nam_hoc),
            "level": cap,
            "phan_loai": phan_loai,
            "path": duong_dan,
            "folder_id": folder_id,
            "parent_id": parent_id,
            "status": trang_thai or "ACTIVE",
        })
    return records


def parse_catalog_csv(csv_text: str) -> list[dict[str, str]]:
    """Hỗ trợ nhập CSV đồng bộ (có thể gồm cột A..L hoặc B..L)."""
    reader = csv.reader(io.StringIO(csv_text.lstrip("\ufeff")))
    rows = list(reader)
    if not rows:
        return []
    # Tìm dòng tiêu đề chứa FOLDER_ID
    start_idx = 0
    col_offset = 0
    for i, r in enumerate(rows[:10]):
        joined = " ".join(norm_key(c) for c in r)
        if "folder_id" in joined or "ten thu muc" in joined:
            start_idx = i + 1
            # Nếu cột A là STT/mã trống thì B là Khối -> offset = 1
            for j, c in enumerate(r):
                if norm_key(c) in ("khoi", "grade"):
                    col_offset = j
                    break
            break
    sliced = [r[col_offset : col_offset + 11] for r in rows[start_idx:]]
    return parse_sheet_rows_to_records(sliced)


def build_catalog_analysis(records: list[dict[str, str]], confirmed_folder_map: dict[str, str] | None = None) -> dict[str, Any]:
    """
    Xây dựng cây thư mục linh hoạt theo FOLDER_ID / PARENT_ID:
    - Tự suy ra Khối (6–12) từ thông tin Lớp.
    - Chuyển đổi tên kỹ thuật sang tiếng Việt tự nhiên.
    - Sắp xếp Lần 1, 2, ..., 10 theo thứ tự số tự nhiên.
    - Xử lý trường hợp đặc biệt:
      * 6B: CKI_Toan 6B_L1, CKI_6B_L2, CKI_Toan 6B_L3 tách riêng đúng từng lần.
      * 9A: Lan 1 lồng CKI_Toan 9_Lan 1 -> gộp 1 thẻ Lần 1 duy nhất.
      * 6A, 7A, 11: bỏ qua thư mục nghiệp vụ/AI trùng; nếu vẫn mơ hồ -> trả vào ambiguous_alerts.
    - Lọc cứng mọi thư mục nội bộ / đáp án / bài làm học sinh khác (và mọi con cháu).
    """
    confirmed_folder_map = confirmed_folder_map or {}
    by_id: dict[str, dict[str, Any]] = {}
    children_map: dict[str, list[str]] = {}

    for rec in records:
        fid = rec["folder_id"]
        node = dict(rec)
        node["category"] = detect_category(node["folder_name"], node["path"], node["phan_loai"])
        node["term"] = detect_term(node["folder_name"], node["path"])
        node["round_no"] = detect_round_no(node["folder_name"])
        node["exam_code"] = detect_exam_code(node["folder_name"])
        node["is_hidden"] = is_hidden_folder(node["folder_name"], node["phan_loai"], node["path"])
        node["is_operational"] = is_operational_folder(node["folder_name"], node["phan_loai"])
        by_id[fid] = node
        pid = node["parent_id"] or "__ROOT__"
        children_map.setdefault(pid, []).append(fid)

    # Lan truyền cờ is_hidden và thuộc tính lớp/khối/năm/loại/kỳ từ cha xuống con
    visited: set[str] = set()

    def propagate(fid: str, parent_hidden: bool, p_grade: str, p_class: str, p_year: str, p_cat: str, p_term: str):
        if fid in visited:
            return
        visited.add(fid)
        node = by_id[fid]
        hidden = parent_hidden or node["is_hidden"]
        node["is_hidden"] = hidden
        if not node["grade"]:
            node["grade"] = p_grade
        if not node["class_id"]:
            node["class_id"] = p_class
        if not node["school_year"]:
            node["school_year"] = p_year
        if not node["category"]:
            node["category"] = p_cat or detect_category(node["folder_name"], node["path"], node["phan_loai"])
        # Ưu tiên kỳ trực tiếp ở node hiện tại
        own_term = detect_term(node["folder_name"])
        node["term"] = own_term or p_term or node["term"]
        node["display_name"] = prettify_folder_name(
            node["folder_name"], node["term"], node["round_no"], node["category"]
        )
        for child_id in children_map.get(fid, []):
            propagate(
                child_id,
                hidden,
                node["grade"],
                node["class_id"],
                node["school_year"],
                node["category"],
                node["term"],
            )

    root_ids = [
        fid for fid, n in by_id.items()
        if not n["parent_id"] or n["parent_id"] not in by_id
    ]
    for rid in root_ids:
        propagate(rid, False, "", "", "", "", "")
    for fid in by_id:
        if fid not in visited:
            propagate(fid, False, "", "", "", "", "")

    # Thu thập danh sách lớp & khối động
    grades_map: dict[str, set[str]] = {}
    for n in by_id.values():
        if n["is_hidden"] or not n["class_id"]:
            continue
        g = n["grade"] or extract_grade("", n["class_id"])
        if g:
            grades_map.setdefault(g, set()).add(n["class_id"])

    grades_list = [
        {
            "grade": g,
            "label": f"Khối {g}",
            "classes": sorted(cls_set, key=lambda x: (len(x), x)),
        }
        for g, cls_set in sorted(grades_map.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 99)
    ]

    # Nhận diện đợt kiểm tra (exam items), gộp thư mục lồng nhau như 9A (Lan 1 > CKI_Toan 9_Lan 1)
    exam_candidates: list[dict[str, Any]] = []
    for fid, n in by_id.items():
        if n["is_hidden"] or n["is_operational"] or not n["class_id"]:
            continue
        if not is_exam_folder_candidate(n["folder_name"], n["phan_loai"], n["path"]):
            continue
        exam_candidates.append(n)

    # Kiểm tra quan hệ cha-con giữa 2 ứng viên cùng (class_id, term, round_no) -> gộp thành 1 thẻ (Case 9A)
    collapsed_wrapper_ids: dict[str, str] = {}  # child_id -> wrapper_id
    wrapper_to_child: dict[str, str] = {}
    candidate_ids = {n["folder_id"] for n in exam_candidates}
    for n in exam_candidates:
        pid = n["parent_id"]
        if pid in candidate_ids:
            parent = by_id[pid]
            if (
                parent["class_id"] == n["class_id"]
                and parent["round_no"] is not None
                and n["round_no"] == parent["round_no"]
                and (not parent["term"] or not n["term"] or parent["term"] == n["term"])
            ):
                # Parent là wrapper (vd "Lan 1"), child là thư mục đợt thật ("CKI_Toan 9_Lan 1")
                collapsed_wrapper_ids[n["folder_id"]] = pid
                wrapper_to_child[pid] = n["folder_id"]

    # Xây dựng danh sách exam cuối cùng + phát hiện thư mục mơ hồ trùng đợt (Case 6A/7A/11)
    exams: list[dict[str, Any]] = []
    by_slot: dict[tuple[str, str, str, int], list[dict[str, Any]]] = {}

    for n in exam_candidates:
        fid = n["folder_id"]
        # Nếu là wrapper đã có child tương ứng thì bỏ qua (dùng child làm node chính, giữ wrapper_folder_id)
        if fid in wrapper_to_child:
            continue
        wrapper_id = collapsed_wrapper_ids.get(fid, "")
        term = n["term"] or (by_id[wrapper_id]["term"] if wrapper_id else "") or ("TX" if n["category"] == "TX" else "KHAC")
        cat = n["category"] or ("TX" if term == "TX" else "DK")
        round_no = n["round_no"] if n["round_no"] is not None else 1
        exam_code = n["exam_code"] or ""

        # Tìm các thư mục con nghiệp vụ (để giữ metadata nội bộ cho giáo viên, không lộ cho học sinh)
        child_ops = []
        for cid in children_map.get(fid, []):
            cn = by_id[cid]
            if cn["is_hidden"] or cn["is_operational"]:
                child_ops.append({"folder_id": cid, "name": cn["folder_name"]})

        # Tên hiển thị gọn, dễ hiểu
        term_vn = TERM_LABELS.get(term, "Kiểm tra thường xuyên" if cat == "TX" else "Kiểm tra")
        title = f"{term_vn} – Lần {round_no}"
        if exam_code and not re.search(r"lan\s*\d+", norm_key(n["folder_name"])):
            title = f"{title} ({exam_code.replace('D', 'Đề ')})"

        item = {
            "folder_id": fid,
            "wrapper_folder_id": wrapper_id,
            "parent_id": n["parent_id"],
            "grade": n["grade"],
            "class_id": n["class_id"],
            "school_year": n["school_year"] or "Năm học 2026–2027",
            "school_year_raw": n["school_year_raw"] or "Nam 26_27",
            "category": cat,
            "category_label": "Kiểm tra thường xuyên" if cat == "TX" else "Kiểm tra định kỳ",
            "term": term,
            "term_label": term_vn,
            "round_no": round_no,
            "exam_code": exam_code,
            "raw_folder_name": n["folder_name"],
            "display_title": title,
            "drive_url": n["drive_url"],
            "path": n["path"],
            "status": n["status"],
            "operational_children": child_ops,
            "is_ambiguous": False,
        }
        slot = (item["class_id"], item["category"], item["term"], int(item["round_no"]))
        by_slot.setdefault(slot, []).append(item)
        exams.append(item)

    ambiguous_alerts: list[dict[str, Any]] = []
    final_exams: list[dict[str, Any]] = []
    for slot, group in by_slot.items():
        if len(group) == 1:
            final_exams.append(group[0])
            continue
        # Kiểm tra xem giáo viên đã xác nhận chọn folder_id nào chưa
        chosen_id = confirmed_folder_map.get("|".join(map(str, slot)), "")
        if chosen_id and any(x["folder_id"] == chosen_id for x in group):
            picked = next(x for x in group if x["folder_id"] == chosen_id)
            final_exams.append(picked)
            continue
        # Nếu khác mã đề (Đề 01 vs Đề 02) thì cả hai hợp lệ, cùng thuộc 1 lần kiểm tra
        codes = {x["exam_code"] for x in group if x["exam_code"]}
        if len(codes) == len(group):
            final_exams.extend(group)
            continue
        # Còn lại là trùng / mơ hồ -> đánh dấu để giáo viên xác nhận bằng ID thư mục
        for x in group:
            x["is_ambiguous"] = True
        ambiguous_alerts.append({
            "slot_key": "|".join(map(str, slot)),
            "class_id": slot[0],
            "category": slot[1],
            "term": slot[2],
            "round_no": slot[3],
            "candidates": [
                {"folder_id": x["folder_id"], "raw_folder_name": x["raw_folder_name"], "path": x["path"], "drive_url": x["drive_url"]}
                for x in group
            ],
        })
        final_exams.append(group[0])  # giữ 1 bản đại diện ở trạng thái chờ GV xác nhận

    # Sắp xếp tự nhiên: khối -> lớp -> loại -> kỳ -> lần (số nguyên) -> mã đề
    final_exams.sort(
        key=lambda e: (
            int(e["grade"]) if str(e["grade"]).isdigit() else 99,
            e["class_id"],
            0 if e["category"] == "TX" else 1,
            TERM_ORDER.get(e["term"], 9),
            int(e["round_no"]),
            e["exam_code"],
            e["raw_folder_name"],
        )
    )

    hidden_count = sum(1 for n in by_id.values() if n["is_hidden"])
    return {
        "total_rows": len(by_id),
        "visible_rows": len(by_id) - hidden_count,
        "hidden_rows_filtered": hidden_count,
        "grades": grades_list,
        "classes": sorted({c for g in grades_list for c in g["classes"]}, key=lambda x: (len(x), x)),
        "exams": final_exams,
        "ambiguous_alerts": ambiguous_alerts,
        "collapsed_nested_pairs": [
            {"wrapper_id": wid, "child_id": cid} for wid, cid in wrapper_to_child.items()
        ],
    }


DEFAULT_GAS_BACKEND_URL = "https://script.google.com/macros/s/AKfycbxEnhgOoF2IKOE3mrMca9qNj3PkiELg5iI9xUDCk7tMvRhcBAnotkd4gGZQ-hIBtyyx/exec"


def fetch_catalog_from_google_sheets(
    settings: Any,
    spreadsheet_id: str = CATALOG_SPREADSHEET_ID,
    tab_name: str = CATALOG_TAB,
    start_row: int = CATALOG_DATA_START_ROW,
    gas_url_override: str = "",
    csv_url_override: str = "",
) -> tuple[list[dict[str, str]], str]:
    """
    Đọc trực tiếp Google Sheet CAY_THU_MUC (B..L từ dòng 6) theo 3 nguồn thật (0 đồng, không giả lập):
    1) Google Sheets API v4 (Service Account JSON / file / OAuth token)
    2) Google Apps Script JSON Bridge (gas_url_override hoặc GAS_BACKEND_URL)
    3) Google Sheets CSV Export (csv_url_override hoặc gviz/tq?tqx=out:csv) nếu bảng tính cho phép xem bằng liên kết
    """
    import os
    import urllib.parse
    import requests

    errors: list[str] = []

    # 1) Google Sheets API v4
    sa_json_env = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    has_sa_file = getattr(settings, "google_service_account_file", None) and settings.google_service_account_file.exists()
    has_oauth_file = getattr(settings, "google_oauth_token_file", None) and settings.google_oauth_token_file.exists()
    if sa_json_env or has_sa_file or has_oauth_file:
        try:
            from google.oauth2 import service_account
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
            if sa_json_env:
                creds = service_account.Credentials.from_service_account_info(json.loads(sa_json_env), scopes=scopes)
                source_mode = "google_sheets_sa_env"
            elif has_sa_file:
                creds = service_account.Credentials.from_service_account_file(str(settings.google_service_account_file), scopes=scopes)
                source_mode = "google_sheets_sa_file"
            else:
                creds = Credentials.from_authorized_user_file(str(settings.google_oauth_token_file), scopes=scopes)
                source_mode = "google_sheets_oauth"

            service = build("sheets", "v4", credentials=creds, cache_discovery=False)
            rng = f"'{tab_name}'!B{start_row}:L"
            resp = service.spreadsheets().values().get(spreadsheetId=spreadsheet_id, range=rng).execute()
            values = resp.get("values", [])
            records = parse_sheet_rows_to_records(values)
            if records:
                return records, source_mode
            errors.append(f"Sheets API đọc thành công nhưng tab {tab_name} chưa có dòng hợp lệ.")
        except Exception as exc:
            errors.append(f"Sheets API lỗi: {exc}")
    else:
        errors.append("Chưa đặt GOOGLE_SERVICE_ACCOUNT_JSON trên Vercel")

    # 2) Google Apps Script JSON Bridge (0 đồng, chạy dưới quyền tài khoản chủ sở hữu Sheet)
    gas_url = (gas_url_override or os.getenv("GAS_BACKEND_URL", DEFAULT_GAS_BACKEND_URL)).strip()
    if gas_url:
        try:
            r = requests.get(
                gas_url,
                params={"api": "1", "action": "catalog_rows"},
                timeout=12,
                allow_redirects=True,
            )
            ctype = (r.headers.get("content-type") or "").lower()
            if r.status_code == 200 and "json" in ctype:
                data = r.json()
                if data.get("ok") and isinstance(data.get("records"), list) and data["records"]:
                    normalized: list[dict[str, str]] = []
                    for i, rec in enumerate(data["records"]):
                        fid = str(rec.get("folder_id") or "").strip()
                        if not fid:
                            continue
                        cls_id = normalize_class_name(str(rec.get("class_id") or ""), str(rec.get("grade") or ""))
                        fname = str(rec.get("folder_name") or "").strip()
                        normalized.append({
                            "row_no": str(CATALOG_DATA_START_ROW + i),
                            "grade": extract_grade(str(rec.get("grade") or ""), cls_id, fname),
                            "class_id": cls_id,
                            "class_raw": str(rec.get("class_id") or ""),
                            "folder_name": fname,
                            "drive_url": str(rec.get("drive_url") or f"https://drive.google.com/drive/folders/{fid}"),
                            "school_year_raw": str(rec.get("school_year") or ""),
                            "school_year": display_school_year(str(rec.get("school_year") or "")),
                            "level": str(rec.get("level") or ""),
                            "phan_loai": str(rec.get("phan_loai") or ""),
                            "path": str(rec.get("path") or ""),
                            "folder_id": fid,
                            "parent_id": str(rec.get("parent_id") or ""),
                            "status": str(rec.get("status") or "ACTIVE"),
                        })
                    if normalized:
                        return normalized, "gas_json_bridge"
                errors.append(f"GAS Bridge chưa trả dữ liệu: {data.get('error') or 'cần chạy setupAnPhucSystem() & cấp quyền'}")
            else:
                errors.append(f"GAS Bridge trả HTTP {r.status_code} ({ctype or 'không phải JSON'}) — cần cấp quyền / deploy lại Apps Script")
        except Exception as exc:
            errors.append(f"GAS Bridge lỗi: {exc}")

    # 3) Google Sheets CSV Export (nếu bảng tính bật quyền xem qua liên kết hoặc thầy dán link CSV)
    tab_enc = urllib.parse.quote(tab_name)
    csv_urls = []
    if csv_url_override.strip():
        csv_urls.append(csv_url_override.strip())
    csv_urls.extend([
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?tqx=out:csv&sheet={tab_enc}",
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv",
    ])
    for url in csv_urls:
        try:
            r = requests.get(url, timeout=12, allow_redirects=True)
            text = r.text or ""
            is_html = "<html" in text[:400].lower() or "accounts.google.com" in str(r.url).lower()
            if r.status_code == 200 and not is_html and text.strip():
                recs = parse_catalog_csv(text)
                if recs:
                    return recs, "google_sheets_csv_export"
                errors.append("Tải được CSV nhưng không thấy cột FOLDER_ID hợp lệ")
            elif is_html or r.status_code in (401, 403):
                errors.append("Google Sheet đang ở chế độ riêng tư (cần quyền đọc)")
                break
        except Exception as exc:
            errors.append(f"CSV export lỗi: {exc}")

    raise RuntimeError(
        " | ".join(errors)
        + ". 2 cách mở tự động (0 đồng, ~10 giây): (1) Chia sẻ riêng bảng danh mục CAY_THU_MUC (chỉ có tên & ID thư mục, không chứa SĐT/học sinh) ở chế độ 'Bất kỳ ai có đường liên kết → Người xem' rồi bấm 'Làm mới danh mục', HOẶC (2) Mở Google Apps Script dưới đúng tài khoản sở hữu, bấm Run hàm setupAnPhucSystem() 1 lần và chọn Allow."
    )


class CatalogMemoryCache:
    """Bộ nhớ đệm dùng chung 60 giây để tránh cả lớp quét Google Sheet/Drive cùng lúc."""

    def __init__(self, ttl_sec: float = CATALOG_CACHE_TTL_SEC):
        self.ttl_sec = ttl_sec
        self._data: dict[str, Any] | None = None
        self._expires_at: float = 0.0

    def get(self) -> dict[str, Any] | None:
        if self._data is not None and time.monotonic() < self._expires_at:
            return self._data
        return None

    def set(self, value: dict[str, Any]) -> None:
        self._data = value
        self._expires_at = time.monotonic() + self.ttl_sec

    def clear(self) -> None:
        self._data = None
        self._expires_at = 0.0
