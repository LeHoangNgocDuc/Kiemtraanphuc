from __future__ import annotations

import csv
import io
from docx.oxml import parse_xml
import zipfile
from pathlib import Path

import cv2
import docx
import numpy as np
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = PROJECT_ROOT / "seed_data"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def create_mock_roster_csv(out_path: Path) -> None:
    """
    Tạo danh sách lớp giả lập 100% (không chép dữ liệu học sinh thật),
    cố ý có 2 học sinh trùng hoàn toàn họ tên 'Nguyễn Hoàng Nam' để kiểm thử Ca nghiệm thu 3,
    và học sinh 'Trần Minh Châu' để kiểm thử thống kê Chưa nộp & xuất Excel để trống điểm.
    """
    rows = [
        ["student_code", "full_name", "grade", "class_name", "login_code", "pin"],
        ["HS6A1_01", "Nguyễn Hoàng Nam", "6", "6A1", "nam6a1_01", "111222"],
        ["HS6A1_02", "Nguyễn Hoàng Nam", "6", "6A1", "nam6a1_02", "333444"],
        ["HS6A1_03", "Trần Minh Châu", "6", "6A1", "chau6a1_03", "555666"],
        ["HS6A1_04", "Lê Thảo Nguyên", "6", "6A1", "nguyen6a1_04", "777888"],
    ]
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(rows)


def create_two_chapters_same_lesson_name_docx(out_path: Path) -> None:
    """
    Tạo tệp Word (.docx) kiểm thử Ca nghiệm thu 1:
    - Chứa 2 Chương, mỗi Chương đều có 'Bài 1'.
    - Bên trong thân bài tập có dòng 'Bài 1. Tính hợp lý (2,0 điểm)...' (phải hiểu là số thứ tự bài tập, không tách nhầm thành bài học!).
    - Nhúng thật thẻ công thức toán học OMML (<m:oMath>) và hình vẽ minh họa trong tệp gốc.
    - Cuối tài liệu có 1 mục tiêu đề mơ hồ ('Chương IX. Chuyên đề mở rộng' chưa có trong danh mục) để kiểm tra gắn Cần phân loại và không tự tạo folder.
    """
    doc = docx.Document()
    doc.add_heading("Chương I. Tập hợp các số tự nhiên", level=1)
    doc.add_heading("Bài 1. Tập hợp", level=2)
    doc.add_paragraph("PHIẾU BÀI TẬP SỐ 01 - TẬP HỢP")
    p_math = doc.add_paragraph("Cho tập hợp A các số tự nhiên x thỏa mãn công thức gốc: ")

    # Nhúng thẻ công thức OMML chuẩn của Word (<m:oMath>) vào đoạn văn để kiểm chứng giữ nguyên công thức gốc
    omml_xml = (
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<m:r><m:t>2x + 3 = 11</m:t></m:r>"
        "</m:oMath>"
    )
    p_math._p.append(parse_xml(omml_xml))

    # Nhúng thêm 1 hình vẽ minh họa nhỏ vào Word
    diag = Image.new("RGB", (220, 90), (240, 249, 255))
    d_draw = ImageDraw.Draw(diag)
    d_draw.ellipse([20, 15, 195, 75], outline=(15, 118, 110), width=3)
    d_draw.text((55, 36), "Bieu do Ven A", fill=(15, 23, 42))
    img_buf = io.BytesIO()
    diag.save(img_buf, format="PNG")
    img_buf.seek(0)
    doc.add_picture(img_buf)

    # Dòng 'Bài 1. Tính...' trong phần Bài tập -> Bộ phân tích KHÔNG ĐƯỢC nhầm là Bài học mới!
    doc.add_paragraph("PHẦN II. BÀI TẬP TỰ LUẬN")
    doc.add_paragraph("Bài 1. Tính giá trị biểu thức sau (2,0 điểm): 15 . 8 + 15 . 2")
    doc.add_paragraph("Bài 2. Viết tập hợp các chữ cái trong từ AN PHÚC (1,5 điểm).")

    # Chương 2 cũng có "Bài 1" -> Phải phân sang mục khác hẳn với Bài 1 của Chương 1!
    doc.add_heading("Chương II. Tính chia hết trong tập hợp các số tự nhiên", level=1)
    doc.add_heading("Bài 1. Quan hệ chia hết và tính chất", level=2)
    doc.add_paragraph("PHIẾU BÀI TẬP SỐ 02 - QUAN HỆ CHIA HẾT")
    doc.add_paragraph("Bài 1. Tìm số tự nhiên x (2,0 điểm) biết 24 chia hết cho x.")

    # Mục thứ 3 cố ý mơ hồ (chương ngoài danh mục / thiếu tên bài) -> Phải ra CAN_PHAN_LOAI
    doc.add_heading("Chương VIII. Chuyên đề nâng cao chưa khai báo", level=1)
    doc.add_heading("Bài 1", level=2)
    doc.add_paragraph("Nội dung phiếu chuyên đề mở rộng cần giáo viên phân loại tay.")

    doc.save(str(out_path))


def create_simulated_scan_pdf(out_path: Path) -> None:
    """Tạo PDF scan thuần ảnh (không có lớp text) để kiểm thử gắn Cần phân loại và xem bản gốc."""
    img = Image.new("RGB", (800, 500), (252, 252, 250))
    draw = ImageDraw.Draw(img)
    fnt = _load_font(24)
    draw.text((50, 60), "DE SCAN ANH THIEU LOP CHU - AN PHUC PILOT", fill=(30, 41, 59), font=fnt)
    draw.rectangle([50, 120, 740, 420], outline=(100, 116, 139), width=2)
    draw.text((80, 180), "Hinh ve tam giac ABC vuong tai A, duong cao AH...", fill=(51, 65, 85), font=fnt)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    pdf = fitz.open()
    page = pdf.new_page(width=595, height=420)
    page.insert_image(fitz.Rect(0, 0, 595, 420), stream=buf.getvalue())
    pdf.save(str(out_path))
    pdf.close()


def create_mock_student_handwriting_images(seed_dir: Path) -> dict[str, Path]:
    """Tạo bộ ảnh giả lập bài làm học sinh (Trang 1 nét, Trang 2 nét, và 1 ảnh bị mờ rung tay)."""
    f_title = _load_font(28)
    f_body = _load_font(22)

    paths: dict[str, Path] = {}
    for page_idx in (1, 2):
        canvas = Image.new("RGB", (900, 1200), (255, 255, 252))
        draw = ImageDraw.Draw(canvas)
        # Vẽ dòng kẻ vở học sinh để có độ sắc nét tự nhiên
        for y in range(140, 1140, 46):
            draw.line([(50, y), (850, y)], fill=(219, 234, 254), width=1)
        draw.rectangle([45, 40, 855, 1150], outline=(71, 85, 105), width=2)
        draw.text((70, 60), f"BAI LAM GIA LAP - TRANG {page_idx}/2", fill=(15, 23, 42), font=f_title)
        if page_idx == 1:
            draw.text((70, 150), "Phan A. Trac nghiem: 1.B   2. a)D  b)S  c)D  d)D", fill=(15, 23, 42), font=f_body)
            draw.text((70, 242), "Phan B. Tu luan - Bai 1:", fill=(15, 23, 42), font=f_body)
            draw.text((90, 288), "Ta co: 15 . 8 + 15 . 2 = 15 . (8 + 2)", fill=(29, 78, 216), font=f_body)
            draw.text((90, 334), "                       = 15 . 10 = 150.", fill=(29, 78, 216), font=f_body)
        else:
            draw.text((70, 150), "Bai 2 (Tiep trang 2):", fill=(15, 23, 42), font=f_body)
            draw.text((90, 196), "Tap hop chu cai: A = {A; N; P; H; U; C}", fill=(29, 78, 216), font=f_body)
            draw.text((90, 288), "Ket luan: Tap A gom 6 phan tu.", fill=(29, 78, 216), font=f_body)

        p_out = seed_dir / f"anh_bai_lam_trang_{page_idx}_ro_net.jpg"
        canvas.save(str(p_out), format="JPEG", quality=92)
        paths[f"page_{page_idx}"] = p_out

    # Tạo thêm 1 ảnh bị làm mờ mạnh bằng GaussianBlur để kiểm thử cảnh báo ảnh mờ
    sharp_np = cv2.imread(str(paths["page_1"]))
    blurred_np = cv2.GaussianBlur(sharp_np, (35, 35), 12)
    blur_path = seed_dir / "anh_bai_lam_mo_rung_tay.jpg"
    cv2.imwrite(str(blur_path), blurred_np)
    paths["blurry"] = blur_path
    return paths


def generate_all_seed_files() -> dict[str, Path]:
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    roster_p = SEED_DIR / "danh_sach_lop_6A1_gia_lap.csv"
    docx_p = SEED_DIR / "De_Toan_6_Hai_Chuong_Cung_Co_Bai_1.docx"
    scan_p = SEED_DIR / "De_Scan_Thieu_Chu_Gia_Lap.pdf"

    create_mock_roster_csv(roster_p)
    create_two_chapters_same_lesson_name_docx(docx_p)
    create_simulated_scan_pdf(scan_p)
    imgs = create_mock_student_handwriting_images(SEED_DIR)

    # Kiểm tra chắc chắn file docx có giữ nguyên thẻ m:oMath
    with zipfile.ZipFile(docx_p, "r") as zf:
        assert b"oMath" in zf.read("word/document.xml")

    return {
        "roster_csv": roster_p,
        "two_chapters_docx": docx_p,
        "scan_pdf": scan_p,
        **imgs,
    }


if __name__ == "__main__":
    created = generate_all_seed_files()
    for k, v in created.items():
        print(f"[SEED OK] {k}: {v}")
