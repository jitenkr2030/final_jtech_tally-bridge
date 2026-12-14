"""
JTech Tally Bridge - Google Drive backup integration

Uploads SQLite DB backups (and any other file) to Google Drive,
and supports listing, downloading and deleting previously uploaded
backups.  Uses OAuth 2.0 refresh-token flow with the Drive v3 REST API
(no google-api-python-client dependency required).

ENVIRONMENT VARIABLES NEEDED:
- GDRIVE_CLIENT_ID     : OAuth client ID from Google Cloud console
- GDRIVE_CLIENT_SECRET : OAuth client secret
- GDRIVE_REFRESH_TOKEN : Long-lived refresh token (offline access)
- GDRIVE_FOLDER_ID     : (optional) Drive folder to upload into

SETUP:
1. https://console.cloud.google.com  ->  create OAuth 2.0 client
2. Enable Google Drive API
3. Configure consent screen + add scope drive.file
4. Run one-time offline flow to obtain GDRIVE_REFRESH_TOKEN
5. Set env: GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET,
   GDRIVE_REFRESH_TOKEN, (optional) GDRIVE_FOLDER_ID

API: https://www.googleapis.com/drive/v3/files

Tier: Business (google_drive_backup)
"""

import os
import json
import mimetypes
from pathlib import Path
from typing import List, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class GoogleDriveBackup:
    """
    Google Drive backup client (OAuth refresh-token flow + Drive v3 REST).

    Usage:
        client = GoogleDriveBackup()
        if client.configured:
            client.upload_file("/tmp/backup.sqlite3")
            client.list_backups()
    """

    TOKEN_URL = "https://oauth2.googleapis.com/token"
    FILES_URL = "https://www.googleapis.com/drive/v3/files"
    UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"

    def __init__(self):
        self.client_id = os.environ.get("GDRIVE_CLIENT_ID", "")
        self.client_secret = os.environ.get("GDRIVE_CLIENT_SECRET", "")
        self.refresh_token = os.environ.get("GDRIVE_REFRESH_TOKEN", "")
        self.folder_id = os.environ.get("GDRIVE_FOLDER_ID", "") or None
        self._access_token: Optional[str] = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.refresh_token
        )

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_client_id": bool(self.client_id),
            "has_client_secret": bool(self.client_secret),
            "has_refresh_token": bool(self.refresh_token),
            "has_folder_id": bool(self.folder_id),
            "folder_id": self.folder_id,
            "setup_instructions": (
                "1. https://console.cloud.google.com  ->  create OAuth 2.0 client  \n"
                "2. Enable Google Drive API  \n"
                "3. Configure consent screen + scope drive.file  \n"
                "4. Run one-time offline flow to obtain refresh token  \n"
                "5. Set env: GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET, "
                "GDRIVE_REFRESH_TOKEN, (optional) GDRIVE_FOLDER_ID"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_access_token(self) -> str:
        """Refresh OAuth access token using the refresh token."""

        if self._access_token:
            return self._access_token
        if not self.configured:
            raise RuntimeError("Google Drive not configured")

        body = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": self.refresh_token,
            "grant_type": "refresh_token",
        }
        try:
            r = requests.post(self.TOKEN_URL, data=body, timeout=30)
            r.raise_for_status()
            token = r.json()["access_token"]
            self._access_token = token
            return token
        except (requests.RequestException, KeyError) as exc:
            log.error("Google Drive token refresh failed: %s", exc)
            raise RuntimeError(f"Google Drive auth failed: {exc}") from exc

    def _headers(self) -> dict:
        token = self._get_access_token()
        return {
            "Authorization": f"Bearer {token}",
        }

    # ------------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------------

    def upload_file(
        self,
        local_path: str,
        gdrive_name: Optional[str] = None,
        mime_type: Optional[str] = None,
    ) -> dict:
        """
        Upload a file using multipart upload.

        Returns the Drive file metadata (id, name, webViewLink, ...).
        """

        if not self.configured:
            return {
                "error": "Google Drive not configured",
                "configured": False,
                "setup": self.get_config_status()["setup_instructions"],
            }

        p = Path(local_path)
        if not p.exists():
            return {"error": f"File not found: {local_path}"}

        gdrive_name = gdrive_name or p.name
        mime_type = mime_type or mimetypes.guess_type(str(p))[0] or "application/octet-stream"

        metadata: dict = {"name": gdrive_name}
        if self.folder_id:
            metadata["parents"] = [self.folder_id]

        # Multipart upload: metadata JSON + raw file bytes
        boundary = "jtech_boundary_" + os.urandom(8).hex()
        body_lines = []
        body_lines.append(f"--{boundary}")
        body_lines.append("Content-Type: application/json; charset=UTF-8")
        body_lines.append("")
        body_lines.append(json.dumps(metadata))
        body_lines.append(f"--{boundary}")
        body_lines.append(f"Content-Type: {mime_type}")
        body_lines.append("")
        body_parts = "\r\n".join(body_lines).encode("utf-8")
        body_parts += b"\r\n"

        with p.open("rb") as fh:
            file_bytes = fh.read()
        closing = f"\r\n--{boundary}--\r\n".encode("utf-8")
        full_body = body_parts + file_bytes + closing

        headers = self._headers()
        headers["Content-Type"] = f"multipart/related; boundary={boundary}"

        params = {"uploadType": "multipart", "fields": "id,name,webViewLink,size"}
        try:
            r = requests.post(
                self.UPLOAD_URL,
                headers=headers,
                params=params,
                data=full_body,
                timeout=300,
            )
            r.raise_for_status()
            data = r.json()
            log.info(
                "Google Drive upload: %s -> id=%s size=%s",
                gdrive_name, data.get("id"), data.get("size"),
            )
            return {
                "success": True,
                "file_id": data.get("id"),
                "name": data.get("name"),
                "web_view_link": data.get("webViewLink"),
                "size": data.get("size"),
            }
        except requests.RequestException as exc:
            log.error("Google Drive upload failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def list_backups(self, folder_id: Optional[str] = None) -> List[dict]:
        """List files (optionally within a specific folder)."""

        if not self.configured:
            return []

        parent = folder_id or self.folder_id
        q = ""
        if parent:
            q = f"'{parent}' in parents and trashed=false"

        params = {
            "q": q,
            "fields": "files(id,name,mimeType,size,modifiedTime,webViewLink)",
            "pageSize": 100,
            "orderBy": "modifiedTime desc",
        }
        try:
            r = requests.get(
                self.FILES_URL,
                headers=self._headers(),
                params=params,
                timeout=60,
            )
            r.raise_for_status()
            return r.json().get("files", []) or []
        except requests.RequestException as exc:
            log.error("Google Drive list_backups failed: %s", exc)
            return []

    def download_file(self, file_id: str, local_path: str) -> dict:
        """Download a Drive file by id to local_path."""

        if not self.configured:
            return {"error": "Google Drive not configured"}

        url = f"{self.FILES_URL}/{file_id}"
        params = {"alt": "media"}
        try:
            r = requests.get(url, headers=self._headers(),
                             params=params, stream=True, timeout=300)
            r.raise_for_status()
            with open(local_path, "wb") as fh:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        fh.write(chunk)
            log.info("Google Drive download: %s -> %s", file_id, local_path)
            return {
                "success": True,
                "file_id": file_id,
                "local_path": local_path,
                "size_bytes": Path(local_path).stat().st_size,
            }
        except requests.RequestException as exc:
            log.error("Google Drive download failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def delete_file(self, file_id: str) -> dict:
        """Delete (trash) a Drive file by id."""

        if not self.configured:
            return {"error": "Google Drive not configured"}

        url = f"{self.FILES_URL}/{file_id}"
        try:
            r = requests.delete(url, headers=self._headers(), timeout=30)
            if r.status_code == 204:
                log.info("Google Drive delete: %s", file_id)
                return {"success": True, "file_id": file_id}
            r.raise_for_status()
            return {"success": True, "file_id": file_id}
        except requests.RequestException as exc:
            log.error("Google Drive delete failed: %s", exc)
            return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return GoogleDriveBackup().configured


def get_config_status() -> dict:
    return GoogleDriveBackup().get_config_status()


def backup_database(local_path) -> dict:
    """Back-compat thin wrapper: upload a backup file to Google Drive."""

    return GoogleDriveBackup().upload_file(str(local_path))
