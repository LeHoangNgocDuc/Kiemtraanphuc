from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from .security import sha256_bytes


BLUR_LAPLACIAN_THRESHOLD = 45.0
MIN_IMAGE_DIMENSION = 420
DHASH_DUPLICATE_HAMMING_THRESHOLD = 4


@dataclass
class ImageInspectionResult:
    normalized_bytes: bytes
    mime_type: str
    width: int
    height: int
    sha256_hash: str
    dhash: str
    blur_score: float
    is_blurry: bool
    is_low_res: bool
    warnings: list[str]


def _compute_dhash_hex(pil_img: Image.Image, hash_size: int = 8) -> str:
    resized = np.asarray(
        pil_img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    )
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f"{bits:016x}"


def hamming_distance_hex(h1: str, h2: str) -> int:
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        x = int(h1, 16) ^ int(h2, 16)
        return x.bit_count()
    except ValueError:
        return 64


def inspect_and_prepare_page_image(
    raw_bytes: bytes,
    rotation_deg: int = 0,
    existing_pages: list[dict[str, Any]] | None = None,
    current_page_no: int | None = None,
) -> tuple[ImageInspectionResult, bool]:
    """
    Chuẩn hóa chiều EXIF, áp dụng góc xoay học sinh chọn (0/90/180/270),
    đo độ nét (Laplacian variance) và kiểm tra trùng ảnh với các trang khác trong cùng lần nộp.
    """
    try:
        pil_img = Image.open(io.BytesIO(raw_bytes))
        pil_img = ImageOps.exif_transpose(pil_img)
    except Exception as exc:
        raise ValueError(f"Tệp tải lên không phải là ảnh hợp lệ: {exc}") from exc

    if pil_img.mode not in ("RGB", "L"):
        pil_img = pil_img.convert("RGB")
    elif pil_img.mode == "L":
        pil_img = pil_img.convert("RGB")

    rot = rotation_deg % 360
    if rot == 90:
        pil_img = pil_img.transpose(Image.Transpose.ROTATE_270)
    elif rot == 180:
        pil_img = pil_img.transpose(Image.Transpose.ROTATE_180)
    elif rot == 270:
        pil_img = pil_img.transpose(Image.Transpose.ROTATE_90)

    width, height = pil_img.size
    out_buf = io.BytesIO()
    pil_img.save(out_buf, format="JPEG", quality=90, optimize=True)
    normalized_bytes = out_buf.getvalue()
    sha = sha256_bytes(normalized_bytes)

    gray = np.asarray(pil_img.convert("L"), dtype=np.float64)
    lap = (
        gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:]
        - 4.0 * gray[1:-1, 1:-1]
    )
    blur_score = float(lap.var()) if lap.size else 0.0
    dhash = _compute_dhash_hex(pil_img)

    is_low_res = min(width, height) < MIN_IMAGE_DIMENSION
    is_blurry = blur_score < BLUR_LAPLACIAN_THRESHOLD or is_low_res
    warnings: list[str] = []

    if is_low_res:
        warnings.append(
            f"Ảnh có độ phân giải thấp ({width}x{height}px) — chữ viết có thể khó đọc khi phóng to."
        )
    if blur_score < BLUR_LAPLACIAN_THRESHOLD:
        warnings.append(
            f"Ảnh có dấu hiệu bị mờ hoặc rung tay (độ nét {blur_score:.1f}) — em nên kiểm tra và chụp lại nếu chữ không rõ."
        )

    is_duplicate = False
    for other in existing_pages or []:
        if current_page_no is not None and int(other.get("page_no", -1)) == int(current_page_no):
            continue
        if other.get("sha256_hash") == sha or (
            other.get("dhash")
            and hamming_distance_hex(dhash, other["dhash"]) <= DHASH_DUPLICATE_HAMMING_THRESHOLD
        ):
            is_duplicate = True
            warnings.append(
                f"Ảnh này giống hệt hoặc gần trùng với Trang {other.get('page_no')} đã chọn — hãy kiểm tra tránh nộp lặp trang."
            )
            break

    return (
        ImageInspectionResult(
            normalized_bytes=normalized_bytes,
            mime_type="image/jpeg",
            width=width,
            height=height,
            sha256_hash=sha,
            dhash=dhash,
            blur_score=round(blur_score, 2),
            is_blurry=is_blurry,
            is_low_res=is_low_res,
            warnings=warnings,
        ),
        is_duplicate,
    )
