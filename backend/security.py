from __future__ import annotations

import hashlib
import hmac
import secrets
import unicodedata
import re


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, hex_digest = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        expected = hash_password(password, salt_hex)
        return hmac.compare_digest(expected, stored_hash)
    except ValueError:
        return False


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def generate_receipt_code(batch_code: str, version_no: int) -> str:
    """Mã biên nhận chỉ chứng nhận đã nộp đủ ảnh, TUYỆT ĐỐI không dùng để mở điểm."""
    suffix = secrets.token_hex(4).upper()
    short_batch = re.sub(r"[^A-Z0-9]", "", batch_code.upper())[-6:]
    return f"BN-{short_batch}-L{version_no}-{suffix}"


def generate_private_view_token() -> str:
    """Mã xem bài riêng do giáo viên cấp sau khi xác minh danh tính (entropy cao)."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
    return "XEM-" + "-".join(groups)


def slugify_vn(text: str) -> str:
    """Chuyển chuỗi tiếng Việt có dấu sang không dấu, chỉ gồm chữ cái, số và gạch dưới."""
    s = text.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s or "Muc"
