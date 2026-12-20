from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings, now_vn_iso


def _win_safe_path(p: Path) -> Path:
    s = str(p)
    if os.name == "nt" and len(s) >= 240 and not s.startswith("\\\\?\\"):
        return Path("\\\\?\\" + s)
    return p


BATCH_SUBFOLDERS = [
    "01_De_va_Dap_an",
    "02_Bai_lam_goc",
    "03_Bai_da_cham",
    "04_Bang_diem_Excel",
    "05_Can_xem_lai",
]


class DriveAdapterError(RuntimeError):
    """Lỗi giao tiếp với Drive (thật hoặc giả lập lỗi để kiểm thử)."""


@dataclass
class DriveUploadResult:
    file_id: str
    name: str
    parent_id: str
    size: int


class BaseDriveAdapter:
    mode_name: str = "base"

    def check_health(self) -> dict[str, Any]:
        raise NotImplementedError

    def find_or_create_folder(self, parent_id: str | None, folder_name: str) -> str:
        raise NotImplementedError

    def upload_bytes(
        self,
        parent_id: str,
        filename: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        overwrite_name: bool = True,
    ) -> DriveUploadResult:
        raise NotImplementedError

    def download_bytes(self, file_id: str) -> bytes:
        raise NotImplementedError

    def ensure_batch_folder_tree(
        self,
        pilot_root_name: str,
        subject_slug: str,
        grade_code: str,
        chapter_code: str,
        lesson_code: str,
        batch_code: str,
        root_parent_id: str | None = None,
        existing_tree: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Tạo cây thư mục chuẩn một cách idempotent (thử lại không bao giờ tạo trùng folder):
        [root_parent_id] / Studio_BTVN_Pilot / Toan / Khoi_6 / Chuong_03 / Bai_02 / Ma_dot / 01..05
        Lưu tiến độ từng bước để nếu lỗi giữa chừng vẫn bảo toàn các ID đã tạo.
        """
        tree: dict[str, Any] = dict(existing_tree or {})
        subfolders: dict[str, str] = dict(tree.get("subfolders") or {})
        tree["subfolders"] = subfolders
        tree["path_segments"] = [
            pilot_root_name,
            subject_slug,
            grade_code,
            chapter_code,
            lesson_code,
            batch_code,
        ]

        chain = [
            ("pilot_root_id", root_parent_id, pilot_root_name),
            ("subject_folder_id", None, subject_slug),
            ("grade_folder_id", None, grade_code),
            ("chapter_folder_id", None, chapter_code),
            ("lesson_folder_id", None, lesson_code),
            ("batch_folder_id", None, batch_code),
        ]

        prev_id = root_parent_id
        for key, explicit_parent, folder_name in chain:
            parent_to_use = explicit_parent if key == "pilot_root_id" else prev_id
            if not tree.get(key):
                tree[key] = self.find_or_create_folder(parent_to_use, folder_name)
            prev_id = tree[key]

        batch_folder_id = tree["batch_folder_id"]
        for sub in BATCH_SUBFOLDERS:
            if not subfolders.get(sub):
                subfolders[sub] = self.find_or_create_folder(batch_folder_id, sub)

        tree["ready"] = all(bool(subfolders.get(s)) for s in BATCH_SUBFOLDERS)
        tree["synced_at"] = now_vn_iso()
        tree["adapter_mode"] = self.mode_name
        return tree


class LocalSandboxDriveAdapter(BaseDriveAdapter):
    """
    Bộ mô phỏng Google Drive cục bộ dùng đúng cấu trúc cây thư mục Studio_BTVN_Pilot.
    Hỗ trợ bật cờ simulate_failure để kiểm thử Ca nghiệm thu 5 (Drive lỗi & thử lại không tạo trùng).
    """

    mode_name = "local_sandbox"

    def __init__(self, base_dir: Path, configured_google_folder_id: str = ""):
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.base_dir / "_drive_index.json"
        self.configured_google_folder_id = configured_google_folder_id
        self.simulate_failure: bool = False
        self.simulate_failure_reason: str = "Mô phỏng mất kết nối Google Drive API (Ca nghiệm thu 5)"
        self._ensure_index()

    def _ensure_index(self) -> None:
        if not self.index_path.exists():
            self.index_path.write_text(
                json.dumps({"items": {}}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _load_index(self) -> dict[str, Any]:
        self._ensure_index()
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def _save_index(self, data: dict[str, Any]) -> None:
        self.index_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _check_fault(self) -> None:
        if self.simulate_failure:
            raise DriveAdapterError(self.simulate_failure_reason)

    def _make_id(self, prefix: str, rel_path: str) -> str:
        digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:16]
        return f"{prefix}_{digest}"

    def _resolve_parent_dir(self, parent_id: str | None, idx: dict[str, Any]) -> Path:
        if not parent_id or parent_id == self.configured_google_folder_id:
            return self.base_dir
        item = idx["items"].get(parent_id)
        if not item or item.get("kind") != "folder":
            raise DriveAdapterError(f"Không tìm thấy thư mục cha trên Drive: {parent_id}")
        target = (self.base_dir / item["rel_path"]).resolve()
        if not str(target).startswith(str(self.base_dir)):
            raise DriveAdapterError("Phát hiện đường dẫn vượt ngoài kho thử nghiệm!")
        return target

    def check_health(self) -> dict[str, Any]:
        self._check_fault()
        return {
            "ok": True,
            "mode": self.mode_name,
            "sandbox_root": str(self.base_dir),
            "target_google_folder_id": self.configured_google_folder_id,
            "note": (
                "Đang chạy kho Drive thử cục bộ (Local Sandbox). Khi đặt file credential vào ./secrets/ "
                f"và chuyển DRIVE_MODE sang google_service_account hoặc google_oauth, tệp sẽ ghi trực tiếp lên Drive folder {self.configured_google_folder_id}."
            ),
        }

    def find_or_create_folder(self, parent_id: str | None, folder_name: str) -> str:
        self._check_fault()
        safe_name = folder_name.strip().replace("/", "_").replace("\\", "_")
        idx = self._load_index()
        parent_dir = self._resolve_parent_dir(parent_id, idx)
        folder_path = (parent_dir / safe_name).resolve()
        if not str(folder_path).startswith(str(self.base_dir)):
            raise DriveAdapterError("Từ chối tạo thư mục ngoài vùng Studio_BTVN_Pilot!")

        folder_path.mkdir(parents=True, exist_ok=True)
        rel_path = folder_path.relative_to(self.base_dir).as_posix()
        folder_id = self._make_id("fld", rel_path)
        idx["items"][folder_id] = {
            "id": folder_id,
            "kind": "folder",
            "name": safe_name,
            "parent_id": parent_id or "",
            "rel_path": rel_path,
        }
        self._save_index(idx)
        return folder_id

    def upload_bytes(
        self,
        parent_id: str,
        filename: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        overwrite_name: bool = True,
    ) -> DriveUploadResult:
        self._check_fault()
        safe_name = Path(filename).name.replace("/", "_").replace("\\", "_")
        idx = self._load_index()
        parent_dir = self._resolve_parent_dir(parent_id, idx)
        target_path = (parent_dir / safe_name).resolve()
        if not str(target_path).startswith(str(self.base_dir)):
            raise DriveAdapterError("Từ chối ghi tệp ngoài vùng Studio_BTVN_Pilot!")

        if not overwrite_name and target_path.exists():
            stem = target_path.stem
            suffix = target_path.suffix
            counter = 2
            while target_path.exists():
                target_path = parent_dir / f"{stem}_v{counter}{suffix}"
                counter += 1

        _win_safe_path(target_path).write_bytes(content)
        rel_path = target_path.relative_to(self.base_dir).as_posix()
        file_id = self._make_id("fil", rel_path)
        idx["items"][file_id] = {
            "id": file_id,
            "kind": "file",
            "name": target_path.name,
            "mime_type": mime_type,
            "parent_id": parent_id,
            "rel_path": rel_path,
            "size": len(content),
            "updated_at": now_vn_iso(),
        }
        self._save_index(idx)
        return DriveUploadResult(
            file_id=file_id,
            name=target_path.name,
            parent_id=parent_id,
            size=len(content),
        )

    def download_bytes(self, file_id: str) -> bytes:
        self._check_fault()
        idx = self._load_index()
        item = idx["items"].get(file_id)
        if not item or item.get("kind") != "file":
            raise DriveAdapterError(f"Không tìm thấy tệp trên Drive: {file_id}")
        target_path = (self.base_dir / item["rel_path"]).resolve()
        if not target_path.exists():
            raise DriveAdapterError(f"Tệp vật lý không tồn tại trên kho Drive: {file_id}")
        return target_path.read_bytes()


class GoogleDriveV3Adapter(BaseDriveAdapter):
    """
    Kết nối trực tiếp Google Drive API v3 thật (Service Account hoặc OAuth2 riêng của bản thử).
    Ghi vào đúng thư mục gốc thầy chỉ định (mặc định 1c0BHPgULiCm5R3AHcIv3K0KPxAqxHJ6Q).
    Tuyệt đối KHÔNG cấp quyền công khai (anyoneWithLink) cho bất kỳ folder hay tệp nào.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.mode_name = settings.drive_mode
        self._service = None

    def _get_service(self):
        if self._service is not None:
            return self._service
        try:
            from google.oauth2 import service_account
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise DriveAdapterError(f"Thiếu thư viện Google Drive API: {exc}") from exc

        scopes = ["https://www.googleapis.com/auth/drive"]
        creds = None

        if self.settings.drive_mode == "google_service_account":
            sa_file = self.settings.google_service_account_file
            if not sa_file.exists():
                raise DriveAdapterError(
                    f"Chưa tìm thấy file khóa Service Account tại {sa_file}. "
                    f"Hãy đặt JSON key vào đường dẫn này và chia sẻ thư mục Drive "
                    f"{self.settings.google_drive_root_folder_id} cho email Service Account với quyền Editor."
                )
            creds = service_account.Credentials.from_service_account_file(str(sa_file), scopes=scopes)
        elif self.settings.drive_mode == "google_oauth":
            token_file = self.settings.google_oauth_token_file
            if not token_file.exists():
                raise DriveAdapterError(
                    f"Chưa tìm thấy OAuth token tại {token_file}. "
                    "Hãy chạy script ủy quyền OAuth cho tài khoản Drive thử trước khi chuyển sang google_oauth."
                )
            creds = Credentials.from_authorized_user_file(str(token_file), scopes)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                token_file.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise DriveAdapterError(f"Chế độ DRIVE_MODE không hợp lệ: {self.settings.drive_mode}")

        self._service = build("drive", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def check_health(self) -> dict[str, Any]:
        service = self._get_service()
        root_id = self.settings.google_drive_root_folder_id
        try:
            meta = (
                service.files()
                .get(
                    fileId=root_id,
                    fields="id, name, mimeType, capabilities(canAddChildren)",
                    supportsAllDrives=True,
                )
                .execute()
            )
            return {
                "ok": True,
                "mode": self.mode_name,
                "target_google_folder_id": meta.get("id"),
                "target_folder_name": meta.get("name"),
                "can_add_children": meta.get("capabilities", {}).get("canAddChildren", False),
            }
        except Exception as exc:
            raise DriveAdapterError(
                f"Không truy cập được thư mục Google Drive {root_id}: {exc}"
            ) from exc

    def find_or_create_folder(self, parent_id: str | None, folder_name: str) -> str:
        service = self._get_service()
        effective_parent = parent_id or self.settings.google_drive_root_folder_id
        escaped_name = folder_name.replace("'", "\\'")
        query = (
            f"mimeType='application/vnd.google-apps.folder' "
            f"and name='{escaped_name}' "
            f"and '{effective_parent}' in parents "
            f"and trashed=false"
        )
        try:
            resp = (
                service.files()
                .list(
                    q=query,
                    spaces="drive",
                    fields="files(id, name)",
                    pageSize=5,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            files = resp.get("files", [])
            if files:
                return files[0]["id"]

            body = {
                "name": folder_name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [effective_parent],
            }
            created = (
                service.files()
                .create(body=body, fields="id", supportsAllDrives=True)
                .execute()
            )
            return created["id"]
        except Exception as exc:
            raise DriveAdapterError(f"Lỗi tạo/tìm thư mục '{folder_name}' trên Google Drive: {exc}") from exc

    def upload_bytes(
        self,
        parent_id: str,
        filename: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        overwrite_name: bool = True,
    ) -> DriveUploadResult:
        from googleapiclient.http import MediaIoBaseUpload

        service = self._get_service()
        escaped_name = filename.replace("'", "\\'")
        media = MediaIoBaseUpload(io.BytesIO(content), mimetype=mime_type, resumable=False)
        try:
            existing_id = None
            if overwrite_name:
                query = (
                    f"name='{escaped_name}' and '{parent_id}' in parents "
                    f"and mimeType!='application/vnd.google-apps.folder' and trashed=false"
                )
                resp = (
                    service.files()
                    .list(
                        q=query,
                        spaces="drive",
                        fields="files(id, name)",
                        pageSize=2,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                    )
                    .execute()
                )
                found = resp.get("files", [])
                if found:
                    existing_id = found[0]["id"]

            if existing_id:
                updated = (
                    service.files()
                    .update(
                        fileId=existing_id,
                        media_body=media,
                        fields="id, name",
                        supportsAllDrives=True,
                    )
                    .execute()
                )
                file_id = updated["id"]
            else:
                body = {"name": filename, "parents": [parent_id]}
                created = (
                    service.files()
                    .create(
                        body=body,
                        media_body=media,
                        fields="id, name",
                        supportsAllDrives=True,
                    )
                    .execute()
                )
                file_id = created["id"]

            return DriveUploadResult(
                file_id=file_id,
                name=filename,
                parent_id=parent_id,
                size=len(content),
            )
        except Exception as exc:
            raise DriveAdapterError(f"Lỗi tải tệp '{filename}' lên Google Drive: {exc}") from exc

    def download_bytes(self, file_id: str) -> bytes:
        from googleapiclient.http import MediaIoBaseDownload

        service = self._get_service()
        try:
            request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            return buf.getvalue()
        except Exception as exc:
            raise DriveAdapterError(f"Lỗi đọc tệp {file_id} từ Google Drive: {exc}") from exc


def build_drive_adapter(settings: Settings) -> BaseDriveAdapter:
    if settings.drive_mode in ("google_service_account", "google_oauth"):
        return GoogleDriveV3Adapter(settings)
    return LocalSandboxDriveAdapter(
        base_dir=settings.local_drive_root,
        configured_google_folder_id=settings.google_drive_root_folder_id,
    )
