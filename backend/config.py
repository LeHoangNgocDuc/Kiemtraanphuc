from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

VN_TZ = ZoneInfo(os.getenv("APP_TIMEZONE", "Asia/Ho_Chi_Minh"))


def now_vn() -> datetime:
    """Trả về thời gian hiện tại chuẩn múi giờ Việt Nam (Asia/Ho_Chi_Minh)."""
    return datetime.now(VN_TZ)


def now_vn_iso() -> str:
    return now_vn().isoformat(timespec="seconds")


def parse_vn_datetime(value: str) -> datetime:
    """Chuẩn hóa chuỗi ngày giờ hạn nộp về múi giờ Việt Nam."""
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ)


@dataclass
class Settings:
    app_env: str
    secret_key: str
    database_path: Path
    uploads_dir: Path
    local_drive_root: Path
    google_drive_root_folder_id: str
    pilot_root_folder_name: str
    pilot_only_guard: bool
    drive_mode: str
    google_service_account_file: Path
    google_oauth_client_secrets_file: Path
    google_oauth_token_file: Path
    instant_trigger_on_submit: bool
    instant_webhook_url: str
    instant_webhook_secret: str
    instant_ai_grading_enabled: bool
    instant_ai_provider: str
    gemini_grader_account_hint: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    ai_daily_token_budget: int
    ai_max_tokens_per_submission: int
    pilot_teacher_username: str
    pilot_teacher_password: str
    pilot_teacher_name: str


def load_settings() -> Settings:
    def _resolve(rel_or_abs: str) -> Path:
        p = Path(rel_or_abs)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    is_vercel = bool(os.getenv("VERCEL"))
    if is_vercel:
        writable_root = Path("/tmp/anphuc_pilot")
        env_db = os.getenv("DATABASE_PATH")
        db_path = _resolve(env_db) if env_db else (writable_root / "anphuc_btvn_pilot.sqlite3")
        uploads_dir = writable_root / "uploads"
        local_drive_root = writable_root / "storage_pilot"
    else:
        db_path = _resolve(os.getenv("DATABASE_PATH", "./backend/data/anphuc_btvn_pilot.sqlite3"))
        uploads_dir = (PROJECT_ROOT / "uploads").resolve()
        local_drive_root = (PROJECT_ROOT / "storage_pilot").resolve()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    local_drive_root.mkdir(parents=True, exist_ok=True)

    return Settings(
        app_env=os.getenv("APP_ENV", "pilot"),
        secret_key=os.getenv("APP_SECRET_KEY", "anphuc-pilot-secret-key"),
        database_path=db_path,
        uploads_dir=uploads_dir,
        local_drive_root=local_drive_root,
        google_drive_root_folder_id=os.getenv(
            "GOOGLE_DRIVE_ROOT_FOLDER_ID", "1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q"
        ).strip(),
        pilot_root_folder_name=os.getenv("PILOT_ROOT_FOLDER_NAME", "Studio_BTVN_Pilot").strip(),
        pilot_only_guard=os.getenv("PILOT_ONLY_GUARD", "true").lower() in ("1", "true", "yes"),
        drive_mode=os.getenv("DRIVE_MODE", "local_sandbox").strip(),
        google_service_account_file=_resolve(
            os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "./secrets/service_account_pilot.json")
        ),
        google_oauth_client_secrets_file=_resolve(
            os.getenv("GOOGLE_OAUTH_CLIENT_SECRETS_FILE", "./secrets/oauth_client_secret_pilot.json")
        ),
        google_oauth_token_file=_resolve(
            os.getenv("GOOGLE_OAUTH_TOKEN_FILE", "./secrets/oauth_token_pilot.json")
        ),
        instant_trigger_on_submit=os.getenv("INSTANT_TRIGGER_ON_SUBMIT", "true").lower()
        in ("1", "true", "yes"),
        instant_webhook_url=os.getenv("INSTANT_WEBHOOK_URL", "").strip(),
        instant_webhook_secret=os.getenv("INSTANT_WEBHOOK_SECRET", "").strip(),
        instant_ai_grading_enabled=os.getenv("INSTANT_AI_GRADING_ENABLED", "false").lower()
        in ("1", "true", "yes"),
        instant_ai_provider=os.getenv("INSTANT_AI_PROVIDER", "none").strip().lower(),
        gemini_grader_account_hint=os.getenv(
            "GEMINI_GRADER_ACCOUNT_HINT", "lehoangngocducnt@gmail.com"
        ).strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        ai_daily_token_budget=int(os.getenv("AI_DAILY_TOKEN_BUDGET", "150000")),
        ai_max_tokens_per_submission=int(os.getenv("AI_MAX_TOKENS_PER_SUBMISSION", "8000")),
        pilot_teacher_username=os.getenv("PILOT_TEACHER_USERNAME", "gv_anphuc_pilot").strip(),
        pilot_teacher_password=os.getenv("PILOT_TEACHER_PASSWORD", "AnPhuc@Pilot2026"),
        pilot_teacher_name=os.getenv("PILOT_TEACHER_NAME", "Thầy Giáo An Phúc (Pilot)").strip(),
    )
