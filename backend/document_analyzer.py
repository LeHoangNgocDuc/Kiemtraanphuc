from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf as fitz


ROMAN_MAP = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
    "XI": 11,
    "XII": 12,
}

# Mẫu nhận diện tiêu đề Chương (ở đầu dòng)
CHAPTER_RE = re.compile(
    r"^\s*(?:CHƯƠNG|Chương|CHUONG|Chuong)\s+([IVXLCDM]+|\d+)\b\s*[:.\-–—]?\s*(.*)$"
)

# Mẫu nhận diện tiêu đề Bài học hoặc mục bài
LESSON_CANDIDATE_RE = re.compile(
    r"^\s*(?:BÀI|Bài|BAI|§)\s*(\d+)\b\s*[:.\-–—]?\s*(.*)$"
)

# Mẫu nhận diện tiêu đề Đề / Phiếu bài tập
SHEET_RE = re.compile(
    r"^\s*((?:ĐỀ|Đề|PHIẾU|Phiếu)\s+(?:KIỂM\s+TRA|BÀI\s+TẬP|ÔN\s+TẬP|SỐ|0?\d+)[^\n]{0,90})$"
)

# Các dấu hiệu khẳng định một dòng "Bài 1. ..." là BÀI TẬP CON trong thân đề chứ KHÔNG PHẢI tên bài học!
EXERCISE_BODY_CUE_RE = re.compile(
    r"(?:"
    r"\(\s*\d+(?:[.,]\d+)?\s*(?:đ|điểm)\s*\)"  # Ví dụ: Bài 1 (2,0 điểm)
    r"|^(?:Tính|Thực hiện phép tính|Tìm\s+x|Tìm\s+số|Giải\s+phương\s+trình|Giải\s+hệ|Giải\s+bất|Rút\s+gọn|Chứng\s+minh|Cho\s+tam\s+giác|Cho\s+biểu\s+thức|Cho\s+hàm\s+số|Cho\s+đường\s+tròn|Vẽ\s+đồ\s+thị|Thu\s+gọn|Phân\s+tích|So\s+sánh|Viết\s+tập\s+hợp|Liệt\s+kê|Điền\s+vào)\b"
    r")",
    re.IGNORECASE,
)

EXERCISE_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:PHẦN\s+[IVX\d]+|I+\.|[A-D]\.)?\s*(?:BÀI\s+TẬP|TỰ\s+LUẬN|TRẮC\s+NGHIỆM|LUYỆN\s+TẬP|BÀI\s+TẬP\s+VỀ\s+NHÀ)\b",
    re.IGNORECASE,
)


def _norm_compare(text: str) -> str:
    s = text.lower().replace("đ", "d")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_num(token: str) -> int | None:
    t = token.strip().upper()
    if t.isdigit():
        return int(t)
    return ROMAN_MAP.get(t)


@dataclass
class ExtractedBlock:
    text: str
    location_label: str
    page_no: int | None
    is_heading_style: bool = False


@dataclass
class SuggestionDraft:
    detected_chapter: str
    detected_lesson: str
    detected_sheet_title: str
    location_label: str
    page_start: int | None
    page_end: int | None
    chapter_no: int | None
    lesson_no: int | None
    force_ambiguous_reason: str = ""


def _extract_docx_blocks(file_path: Path) -> tuple[list[ExtractedBlock], dict[str, Any]]:
    """
    Đọc cấu trúc đoạn văn & Heading từ Word (.docx) mà KHÔNG chỉnh sửa tệp gốc.
    Đồng thời kiểm tra sự tồn tại của công thức toán (OMML / OLE MathType) và hình vẽ
    để nhắc giữ nguyên bản gốc cho học sinh xem, tuyệt đối không dựng lại công thức tự đoán.
    """
    ns = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
        "v": "urn:schemas-microsoft-com:vml",
        "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    }
    blocks: list[ExtractedBlock] = []
    math_count = 0
    drawing_count = 0

    with zipfile.ZipFile(file_path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)

        math_count += len(root.findall(".//m:oMath", ns))
        math_count += len(root.findall(".//w:object", ns))
        drawing_count += len(root.findall(".//w:drawing", ns))
        drawing_count += len(root.findall(".//v:imagedata", ns))

        paragraphs = root.findall(".//w:body/w:p", ns)
        if not paragraphs:
            paragraphs = root.findall(".//w:p", ns)

        para_idx = 0
        for p in paragraphs:
            para_idx += 1
            texts = [t.text or "" for t in p.findall(".//w:t", ns)]
            line = "".join(texts).strip()
            if not line:
                continue
            style_el = p.find("./w:pPr/w:pStyle", ns)
            style_val = ""
            if style_el is not None:
                style_val = style_el.attrib.get(f"{{{ns['w']}}}val", "")
            is_heading = bool(
                re.search(r"heading|title|tieude|chuong|bai", style_val, re.IGNORECASE)
            )
            blocks.append(
                ExtractedBlock(
                    text=line,
                    location_label=f"Đoạn {para_idx}",
                    page_no=None,
                    is_heading_style=is_heading,
                )
            )

    meta = {
        "format": "docx",
        "paragraph_count": len(blocks),
        "math_objects_detected": math_count,
        "drawings_detected": drawing_count,
        "has_math_or_drawings": (math_count + drawing_count) > 0,
        "is_scan_or_low_text": len(blocks) == 0,
    }
    return blocks, meta


def _extract_pdf_blocks(file_path: Path) -> tuple[list[ExtractedBlock], dict[str, Any]]:
    """
    Đọc từng trang PDF bằng PyMuPDF. Phát hiện PDF scan hoặc thiếu lớp chữ để gắn Cần phân loại.
    """
    blocks: list[ExtractedBlock] = []
    doc = fitz.open(str(file_path))
    page_count = len(doc)
    low_text_pages = 0
    image_count = 0
    total_chars = 0

    for idx in range(page_count):
        page = doc[idx]
        page_num = idx + 1
        imgs = page.get_images(full=True)
        image_count += len(imgs)
        raw_text = page.get_text("text") or ""
        clean_chars = re.sub(r"\s+", "", raw_text)
        total_chars += len(clean_chars)
        if len(clean_chars) < 35:
            low_text_pages += 1
        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            blocks.append(
                ExtractedBlock(
                    text=line,
                    location_label=f"Trang {page_num} (dòng {line_no})",
                    page_no=page_num,
                    is_heading_style=False,
                )
            )
    doc.close()

    is_scan = page_count == 0 or total_chars < 45 or (low_text_pages == page_count)
    meta = {
        "format": "pdf",
        "page_count": page_count,
        "total_chars": total_chars,
        "low_text_pages": low_text_pages,
        "embedded_images": image_count,
        "has_math_or_drawings": image_count > 0,
        "is_scan_or_low_text": is_scan,
    }
    return blocks, meta


def _extract_txt_blocks(file_path: Path) -> tuple[list[ExtractedBlock], dict[str, Any]]:
    raw = file_path.read_bytes()
    text = ""
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1258", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    blocks: list[ExtractedBlock] = []
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if line:
            blocks.append(
                ExtractedBlock(
                    text=line,
                    location_label=f"Dòng {idx}",
                    page_no=None,
                    is_heading_style=False,
                )
            )
    meta = {
        "format": "txt",
        "line_count": len(blocks),
        "has_math_or_drawings": False,
        "is_scan_or_low_text": len(blocks) == 0,
    }
    return blocks, meta


def _is_exercise_problem_line(full_line: str, remainder_after_number: str, in_exercise_zone: bool, is_heading_style: bool) -> bool:
    """
    Phân biệt 'Bài 1: Tập hợp' (tên bài học) với 'Bài 1. Tính giá trị biểu thức...' hoặc 'Bài 1 (2,0 điểm)' (số thứ tự bài tập).
    """
    rem = remainder_after_number.strip()
    if EXERCISE_BODY_CUE_RE.search(full_line) or EXERCISE_BODY_CUE_RE.search(rem):
        return True
    if not rem:
        return True
    # Nếu dòng quá dài (> 95 ký tự) hoặc chứa dấu chấm hỏi / dấu bằng toán học thì là đề bài tập
    if len(full_line) > 95 or "?" in full_line or "=" in rem:
        return True
    # Nếu đang nằm trong khu vực Bài tập / Tự luận / Đề kiểm tra và không mang style Heading bài học
    if in_exercise_zone and not is_heading_style:
        return True
    return False


def match_with_approved_catalog(
    draft: SuggestionDraft,
    catalog_rows: list[dict[str, Any]],
) -> tuple[str, str, int | None]:
    """
    Đối chiếu dòng gợi ý với danh mục Chương/Bài giáo viên đã thiết lập.
    Quy tắc cứng:
    - KHÔNG tự gán theo từ khóa giống nhau nếu thiếu ngữ cảnh chương hoặc mơ hồ.
    - 'Bài 1' ở Chương 1 và 'Bài 1' ở Chương 2 phải ra hai catalog_id riêng biệt.
    - Nếu chỉ có 'Bài 1' mà không rõ Chương (trong khi danh mục có >= 2 chương có Bài 1) -> CAN_PHAN_LOAI.
    """
    if draft.force_ambiguous_reason:
        return ("CAN_PHAN_LOAI", draft.force_ambiguous_reason, None)

    if not catalog_rows:
        return (
            "CAN_PHAN_LOAI",
            "Chưa có danh mục chương/bài đã duyệt cho môn/khối/bộ sách này — cần giáo viên chọn hoặc thêm danh mục.",
            None,
        )

    # Lọc theo Chương trước
    chapter_candidates = catalog_rows
    if draft.chapter_no is not None:
        chapter_candidates = [
            r for r in catalog_rows if int(r["chapter_no"]) == int(draft.chapter_no)
        ]
        if not chapter_candidates:
            return (
                "CAN_PHAN_LOAI",
                f"Không tìm thấy Chương {draft.chapter_no} trong danh mục đã duyệt — cần chọn tay.",
                None,
            )
    elif draft.detected_chapter:
        norm_ch = _norm_compare(draft.detected_chapter)
        chapter_candidates = [
            r for r in catalog_rows if norm_ch and norm_ch in _norm_compare(r["chapter_title"])
        ]
        if len( {r["chapter_code"] for r in chapter_candidates} ) != 1:
            return (
                "CAN_PHAN_LOAI",
                "Tiêu đề chương chưa khớp duy nhất với danh mục đã duyệt — cần giáo viên chọn tay.",
                None,
            )
    else:
        # Không phát hiện được tiêu đề Chương trong tài liệu!
        if draft.lesson_no is not None:
            same_lesson_no = [
                r for r in catalog_rows if int(r["lesson_no"]) == int(draft.lesson_no)
            ]
            if len(same_lesson_no) > 1:
                return (
                    "CAN_PHAN_LOAI",
                    f"Tài liệu thiếu tiêu đề Chương trong khi 'Bài {draft.lesson_no}' xuất hiện ở {len(same_lesson_no)} chương khác nhau — không tự gán, cần chọn tay.",
                    None,
                )
        return (
            "CAN_PHAN_LOAI",
            "Chưa xác định rõ Chương trong tài liệu — cần giáo viên xem bản gốc và phân loại tay.",
            None,
        )

    # Đã xác định duy nhất Chương -> đối chiếu Bài học bên trong Chương đó
    if draft.lesson_no is not None:
        lesson_matches = [
            r for r in chapter_candidates if int(r["lesson_no"]) == int(draft.lesson_no)
        ]
        if len(lesson_matches) == 1:
            matched = lesson_matches[0]
            # Kiểm tra thêm nếu tiêu đề bài trong tài liệu hoàn toàn mâu thuẫn với danh mục
            raw_lesson_tail = re.sub(r"^\s*(?:BÀI|Bài|BAI|§)\s*\d+\s*[:.\-–—]?\s*", "", draft.detected_lesson).strip()
            cat_lesson_tail = re.sub(r"^\s*(?:BÀI|Bài|BAI|§)\s*\d+\s*[:.\-–—]?\s*", "", matched["lesson_title"]).strip()
            if raw_lesson_tail and cat_lesson_tail:
                norm_raw = _norm_compare(raw_lesson_tail)
                norm_cat = _norm_compare(cat_lesson_tail)
                raw_tokens = set(norm_raw.split())
                cat_tokens = set(norm_cat.split())
                if raw_tokens and cat_tokens and not (raw_tokens & cat_tokens):
                    return (
                        "CAN_PHAN_LOAI",
                        f"Số bài trùng (Chương {draft.chapter_no} - Bài {draft.lesson_no}) nhưng tên bài '{raw_lesson_tail}' khác danh mục '{cat_lesson_tail}' — cần giáo viên xác nhận.",
                        None,
                    )
            return (
                "DA_KHOP_DANH_MUC",
                f"Khớp chính xác: {matched['chapter_title']} → {matched['lesson_title']}",
                int(matched["id"]),
            )
        return (
            "CAN_PHAN_LOAI",
            f"Chương {draft.chapter_no} chưa có Bài {draft.lesson_no} trong danh mục đã duyệt — cần chọn tay.",
            None,
        )

    return (
        "CAN_PHAN_LOAI",
        "Có tiêu đề chương nhưng chưa xác định rõ bài học cụ thể — cần giáo viên chọn tay.",
        None,
    )


def analyze_uploaded_document(
    file_path: Path,
    original_filename: str,
    catalog_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Phân tích tài liệu (.docx, .pdf, .txt) hoàn toàn bằng quy tắc cấu trúc (0 gọi AI),
    tách nhiều bài trong 1 file thành nhiều dòng gợi ý, giữ nguyên bản gốc.
    """
    ext = file_path.suffix.lower()
    if ext == ".docx":
        blocks, meta = _extract_docx_blocks(file_path)
    elif ext == ".pdf":
        blocks, meta = _extract_pdf_blocks(file_path)
    elif ext == ".txt":
        blocks, meta = _extract_txt_blocks(file_path)
    else:
        blocks = []
        meta = {
            "format": ext.lstrip("."),
            "has_math_or_drawings": True,
            "is_scan_or_low_text": True,
        }

    stem_title = Path(original_filename).stem
    drafts: list[SuggestionDraft] = []

    if meta.get("is_scan_or_low_text"):
        drafts.append(
            SuggestionDraft(
                detected_chapter="",
                detected_lesson="",
                detected_sheet_title=stem_title,
                location_label="Toàn bộ tệp (PDF scan / ảnh thiếu chữ)",
                page_start=1 if meta.get("page_count") else None,
                page_end=meta.get("page_count"),
                chapter_no=None,
                lesson_no=None,
                force_ambiguous_reason=(
                    "Tệp PDF scan hoặc thiếu lớp chữ rõ ràng. Hệ thống giữ nguyên bản gốc, "
                    "không tự đoán công thức/tiêu đề — mời giáo viên xem bản gốc và phân loại tay."
                ),
            )
        )
    else:
        current_chapter_text = ""
        current_chapter_no: int | None = None
        current_chapter_loc = ""
        current_lesson_draft: SuggestionDraft | None = None
        in_exercise_zone = False

        for blk in blocks:
            line = blk.text.strip()

            ch_match = CHAPTER_RE.match(line)
            if ch_match and len(line) <= 120:
                # Nếu chương trước có tiêu đề chương mà chưa có bài nào bên trong -> tạo dòng Cần phân loại
                if current_chapter_text and current_lesson_draft is None:
                    drafts.append(
                        SuggestionDraft(
                            detected_chapter=current_chapter_text,
                            detected_lesson="(Chưa rõ bài)",
                            detected_sheet_title=stem_title,
                            location_label=current_chapter_loc,
                            page_start=blk.page_no,
                            page_end=blk.page_no,
                            chapter_no=current_chapter_no,
                            lesson_no=None,
                            force_ambiguous_reason="Phát hiện tiêu đề Chương nhưng chưa rõ Bài học con.",
                        )
                    )
                ch_token, ch_rest = ch_match.group(1), ch_match.group(2).strip()
                current_chapter_no = _parse_num(ch_token)
                current_chapter_text = line if ch_rest else f"Chương {ch_token}"
                current_chapter_loc = blk.location_label
                current_lesson_draft = None
                in_exercise_zone = False
                continue

            if EXERCISE_SECTION_HEADING_RE.match(line):
                in_exercise_zone = True

            sheet_match = SHEET_RE.match(line)
            if sheet_match and len(line) <= 110:
                sheet_title = sheet_match.group(1).strip()
                in_exercise_zone = True
                if current_lesson_draft and current_lesson_draft.detected_sheet_title == stem_title:
                    current_lesson_draft.detected_sheet_title = sheet_title
                continue

            les_match = LESSON_CANDIDATE_RE.match(line)
            if les_match:
                les_num_str, les_tail = les_match.group(1), les_match.group(2)
                if _is_exercise_problem_line(line, les_tail, in_exercise_zone, blk.is_heading_style):
                    # Đây là "Bài 1. Tính...", "Bài 2 (1,5 điểm)" trong thân bài tập -> BỎ QUA, không tách nhầm thành Bài học!
                    continue

                les_no = int(les_num_str)
                in_exercise_zone = False
                ambiguous_reason = ""
                if not les_tail.strip() or len(les_tail.strip()) < 2:
                    ambiguous_reason = (
                        f"Tiêu đề '{line}' quá ngắn/mơ hồ (thiếu tên bài cụ thể) — cần giáo viên xem bản gốc và chọn tay."
                    )

                new_draft = SuggestionDraft(
                    detected_chapter=current_chapter_text,
                    detected_lesson=line,
                    detected_sheet_title=f"Phiếu {line}" if current_chapter_text else stem_title,
                    location_label=blk.location_label,
                    page_start=blk.page_no,
                    page_end=blk.page_no,
                    chapter_no=current_chapter_no,
                    lesson_no=les_no,
                    force_ambiguous_reason=ambiguous_reason,
                )
                drafts.append(new_draft)
                current_lesson_draft = new_draft

        # Nếu hết file mà có chương cuối chưa có bài hoặc không phát hiện bất kỳ chương/bài nào
        if current_chapter_text and current_lesson_draft is None:
            drafts.append(
                SuggestionDraft(
                    detected_chapter=current_chapter_text,
                    detected_lesson="(Chưa rõ bài)",
                    detected_sheet_title=stem_title,
                    location_label=current_chapter_loc,
                    page_start=1 if meta.get("page_count") else None,
                    page_end=meta.get("page_count"),
                    chapter_no=current_chapter_no,
                    lesson_no=None,
                    force_ambiguous_reason="Có tiêu đề Chương nhưng chưa rõ Bài học cụ thể — cần chọn tay.",
                )
            )
        elif not drafts:
            drafts.append(
                SuggestionDraft(
                    detected_chapter="",
                    detected_lesson="",
                    detected_sheet_title=stem_title,
                    location_label="Toàn bộ tài liệu (Đoạn 1)" if not meta.get("page_count") else f"Trang 1–{meta.get('page_count')}",
                    page_start=1 if meta.get("page_count") else None,
                    page_end=meta.get("page_count"),
                    chapter_no=None,
                    lesson_no=None,
                    force_ambiguous_reason=(
                        "Tài liệu là đề tổng hợp hoặc không ghi rõ tiêu đề Chương/Bài ở đầu mục — "
                        "mời giáo viên xem bản gốc và chọn Chương/Bài hoặc mục Đề kiểm tra."
                    ),
                )
            )

    results: list[dict[str, Any]] = []
    for idx, d in enumerate(drafts, start=1):
        status, note, cat_id = match_with_approved_catalog(d, catalog_rows)
        results.append(
            {
                "row_order": idx,
                "detected_chapter": d.detected_chapter,
                "detected_lesson": d.detected_lesson,
                "detected_sheet_title": d.detected_sheet_title,
                "location_label": d.location_label,
                "page_start": d.page_start,
                "page_end": d.page_end,
                "match_status": status,
                "match_note": note,
                "catalog_id": cat_id,
            }
        )

    return results, meta
