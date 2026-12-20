"""
Tiện ích cấp quyền OAuth2 cho thư mục Google Drive thử nghiệm (1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q)
bằng tài khoản thử (ví dụ lehoangngocducnt@gmail.com) khi thầy muốn chuyển từ local_sandbox sang google_oauth.
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import load_settings


def main() -> None:
    settings = load_settings()
    client_secret = settings.google_oauth_client_secrets_file
    token_out = settings.google_oauth_token_file
    if not client_secret.exists():
        print(f"[HƯỚNG DẪN] Hãy tải file OAuth Desktop Client JSON từ Google Cloud Console và lưu vào:\n  {client_secret}")
        sys.exit(1)

    from google_auth_oauthlib.flow import InstalledAppFlow

    scopes = ["https://www.googleapis.com/auth/drive"]
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret), scopes)
    creds = flow.run_local_server(port=0)
    token_out.parent.mkdir(parents=True, exist_ok=True)
    token_out.write_text(creds.to_json(), encoding="utf-8")
    print(f"[THÀNH CÔNG] Đã lưu OAuth token tại: {token_out}")
    print("Bây giờ thầy có thể đổi DRIVE_MODE=google_oauth trong file .env và khởi động lại máy chủ!")


if __name__ == "__main__":
    main()
