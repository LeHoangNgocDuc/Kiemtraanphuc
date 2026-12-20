from __future__ import annotations

import io
import textwrap
from pathlib import Path
from typing import Any

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont


COLOR_CORRECT_GREEN = (21, 128, 61)   # Xanh lá đậm rõ nét
COLOR_WRONG_RED = (220, 38, 38)       # Đỏ chấm bài truyền thống
COLOR_MARGIN_BG = (255, 255, 255)     # Lề trắng mở rộng
COLOR_MARGIN_BORDER = (203, 213, 225)
COLOR_TEXT_DARK = (15, 23, 42)


def _load_vn_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/timesbd.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/times.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_graded_pdf(
    pages: list[dict[str, Any]],
    annotations: list[dict[str, Any]],
    summary_header: dict[str, Any],
    question_scores: dict[str, Any],
    teacher_comment: str = "",
) -> bytes:
    """
    Sinh bản PDF đã chấm riêng biệt (lưu vào 03_Bai_da_cham), giữ nguyên 100% ảnh gốc ở 02_Bai_lam_goc.
    Quy tắc đóng dấu đúng Đặc tả Mục 4:
    1. Trắc nghiệm nhiều lựa chọn & Đúng/Sai (kind in ['mcq_choice', 'tf_choice']):
       - Chỉ khoanh VIỀN RỖNG (không tô kín!) ngay tại ô học sinh đã chọn:
         màu XANH LÁ nếu đúng (is_correct=True), màu ĐỎ nếu sai (is_correct=False).
       - Tuyệt đối BỎ QUA nếu ô đó đã bị học sinh gạch bỏ (crossed_out=True) hoặc học sinh không chọn (student_selected=False).
    2. Tự luận (kind == 'essay_step'):
       - Đánh dấu đỏ cạnh bước làm tương ứng (✓ / ✗ + ký hiệu chỉ mục [1], [2]...).
       - Mọi lời giải thích dài, điểm thành phần và nhận xét được đặt ở LỀ TRẮNG MỞ RỘNG bên phải
         của trang, KHÔNG ĐÈ CHE chữ viết, công thức hay hình vẽ của học sinh!
    3. Ghép đủ tất cả các trang theo đúng thứ tự page_no thành 1 tệp PDF hoàn chỉnh.
    """
    sorted_pages = sorted(pages, key=lambda p: int(p["page_no"]))
    pdf_doc = fitz.open()

    for idx, page_info in enumerate(sorted_pages):
        page_no = int(page_info["page_no"])
        img_path = Path(page_info["local_path"])
        base_img = Image.open(img_path).convert("RGB")
        orig_w, orig_h = base_img.size

        page_anns = [a for a in (annotations or []) if int(a.get("page_no", 1)) == page_no]
        margin_notes: list[str] = []

        # Trang đầu tiên hiển thị khung tổng kết điểm & nhận xét ở lề trắng bên phải để không đè lên bài làm gốc
        if idx == 0:
            title_line = f"ĐỢT: {summary_header.get('batch_code', '')}"
            stu_line = f"HS: {summary_header.get('student_name', '')} ({summary_header.get('class_name', '')})"
            ver_line = f"Phiên bản chấm: Lần {summary_header.get('version_no', 1)}"
            score_val = summary_header.get("total_score")
            score_line = (
                f"TỔNG ĐIỂM: {score_val} đ"
                if score_val is not None
                else "TỔNG ĐIỂM: (Chưa chốt / Cần xem lại)"
            )
            margin_notes.extend([title_line, stu_line, ver_line, score_line, "-" * 32])
            for qid, qd in (question_scores or {}).items():
                lbl = qd.get("label") or qid
                sc = qd.get("score")
                mx = qd.get("max_points", "")
                st = qd.get("status", "")
                if st == "THIEU_TRANG_HOAC_MO":
                    margin_notes.append(f"• {lbl}: [Thiếu/Mờ ảnh - không tự cho 0]")
                elif st == "BO_TRONG_RO_RANG":
                    margin_notes.append(f"• {lbl}: 0/{mx} đ (Bỏ trống rõ ràng)")
                elif sc is None:
                    margin_notes.append(f"• {lbl}: [Cần xem lại]")
                else:
                    margin_notes.append(f"• {lbl}: {sc}/{mx} đ")
            if teacher_comment.strip():
                margin_notes.append("-" * 32)
                margin_notes.append("NHẬN XÉT GIÁO VIÊN:")
                margin_notes.append(teacher_comment.strip())

        step_badge_counter = 0
        valid_visual_anns: list[tuple[dict[str, Any], int | None]] = []
        for ann in page_anns:
            kind = str(ann.get("kind", "essay_step")).lower()
            if kind in ("mcq_choice", "tf_choice"):
                # Quy tắc cứng: không khoanh ô đã gạch bỏ hoặc ô học sinh không chọn!
                if ann.get("crossed_out") is True:
                    continue
                if ann.get("student_selected", True) is False:
                    continue
                valid_visual_anns.append((ann, None))
            else:
                note_txt = str(ann.get("comment") or ann.get("label") or "").strip()
                pts_txt = f" ({ann['points']}đ)" if ann.get("points") is not None else ""
                badge_no = None
                if note_txt or pts_txt:
                    step_badge_counter += 1
                    badge_no = step_badge_counter
                    margin_notes.append(f"[{badge_no}] {note_txt}{pts_txt}".strip())
                valid_visual_anns.append((ann, badge_no))

        # Mở rộng lề trắng bên phải nếu có ghi chú/nhận xét để TUYỆT ĐỐI không che bài làm gốc
        need_margin = len(margin_notes) > 0
        margin_w = max(360, int(orig_w * 0.34)) if need_margin else 0
        canvas_w = orig_w + margin_w
        canvas_h = max(orig_h, 900 if need_margin else orig_h)

        canvas = Image.new("RGB", (canvas_w, canvas_h), COLOR_MARGIN_BG)
        canvas.paste(base_img, (0, 0))
        draw = ImageDraw.Draw(canvas)

        stroke_w = max(3, int(min(orig_w, orig_h) * 0.0045))
        font_badge = _load_vn_font(max(16, int(orig_w * 0.02)), bold=True)
        font_margin_title = _load_vn_font(20, bold=True)
        font_margin_body = _load_vn_font(17, bold=False)

        # Vẽ dấu chấm trên vùng ảnh (viền rỗng không tô kín cho TN/Đ-S; dấu đỏ cạnh bước cho Tự luận)
        for ann, badge_no in valid_visual_anns:
            kind = str(ann.get("kind", "essay_step")).lower()
            # Tọa độ chuẩn hóa [0..1] theo kích thước ảnh gốc
            nx = float(ann.get("x", 0.5))
            ny = float(ann.get("y", 0.5))
            nw = float(ann.get("w", 0.045))
            nh = float(ann.get("h", 0.035))

            cx = int(nx * orig_w)
            cy = int(ny * orig_h)
            rx = max(14, int((nw * orig_w) / 2))
            ry = max(14, int((nh * orig_h) / 2))

            if kind in ("mcq_choice", "tf_choice"):
                is_correct = bool(ann.get("is_correct", False))
                outline_color = COLOR_CORRECT_GREEN if is_correct else COLOR_WRONG_RED
                bbox = [
                    max(2, cx - rx),
                    max(2, cy - ry),
                    min(orig_w - 2, cx + rx),
                    min(orig_h - 2, cy + ry),
                ]
                # Khoanh viền rỗng (fill=None), KHÔNG tô kín đè lên nét tô của học sinh!
                draw.ellipse(bbox, outline=outline_color, fill=None, width=stroke_w + 1)
            else:
                # Tự luận: đánh dấu đỏ nhỏ gọn cạnh bước làm + số tham chiếu sang lề trắng bên phải
                mark_symbol = "✓" if ann.get("is_correct", False) else "✗"
                tag_text = f"{mark_symbol}" + (f"[{badge_no}]" if badge_no else "")
                tx = min(max(4, cx), max(4, orig_w - 75))
                ty = min(max(4, cy - 12), max(4, orig_h - 28))
                draw.text(
                    (tx, ty),
                    tag_text,
                    fill=COLOR_WRONG_RED,
                    font=font_badge,
                    stroke_width=2,
                    stroke_fill=(255, 255, 255),
                )

        # Vẽ lề trắng giải thích bên phải
        if need_margin:
            draw.line([(orig_w, 0), (orig_w, canvas_h)], fill=COLOR_MARGIN_BORDER, width=3)
            pad_x = orig_w + 18
            cur_y = 20
            draw.text(
                (pad_x, cur_y),
                f"LỀ CHẤM & GIẢI THÍCH (Trang {page_no}/{len(sorted_pages)})",
                fill=COLOR_WRONG_RED,
                font=font_margin_title,
            )
            cur_y += 34

            max_chars = max(26, int((margin_w - 36) / 9.2))
            for raw_note in margin_notes:
                if raw_note.startswith("---"):
                    draw.line(
                        [(pad_x, cur_y + 6), (canvas_w - 18, cur_y + 6)],
                        fill=COLOR_MARGIN_BORDER,
                        width=1,
                    )
                    cur_y += 16
                    continue
                for sub_line in raw_note.splitlines():
                    wrapped = textwrap.wrap(sub_line, width=max_chars) or [""]
                    for wline in wrapped:
                        is_emphasis = wline.startswith(("TỔNG ĐIỂM", "NHẬN XÉT", "["))
                        draw.text(
                            (pad_x, cur_y),
                            wline,
                            fill=COLOR_WRONG_RED if wline.startswith("[") else COLOR_TEXT_DARK,
                            font=font_margin_title if wline.startswith("TỔNG ĐIỂM") else font_margin_body,
                        )
                        cur_y += 24 if not is_emphasis else 26
                cur_y += 4

        img_bytes_io = io.BytesIO()
        canvas.save(img_bytes_io, format="JPEG", quality=90)
        img_bytes = img_bytes_io.getvalue()

        # Quy đổi kích thước trang PDF chuẩn điểm (72 dpi, giữ đúng tỷ lệ lề mở rộng)
        pt_w = 595.0 * (canvas_w / max(orig_w, 1))
        pt_h = pt_w * (canvas_h / max(canvas_w, 1))
        pdf_page = pdf_doc.new_page(width=pt_w, height=pt_h)
        pdf_page.insert_image(fitz.Rect(0, 0, pt_w, pt_h), stream=img_bytes)

    pdf_bytes = pdf_doc.tobytes(garbage=3, deflate=True)
    pdf_doc.close()
    return pdf_bytes
