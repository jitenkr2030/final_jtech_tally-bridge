"""
JTech Tally Bridge - Cloud storage integrations

Modules:
  - aws_s3    - Amazon S3 backup
  - onedrive  - Microsoft OneDrive for Business
  - dropbox   - Dropbox Business

Note: Google Drive already exists at integrations/google_drive/

All backup Tally company data / DB / reports to cloud.
Tier-gated: integration_aws_s3, integration_onedrive, integration_dropbox
"""

import os
import json
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, BinaryIO

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# AMAZON S3
# ============================================================================

class AWSS3Backup:
    """
    AWS S3 backup client (using boto3 if available).

    Setup:
      1. Create AWS account
      2. Create IAM user with S3 access policy
      3. Get Access Key ID, Secret Access Key
      4. Create S3 bucket
      5. Set env:
         AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION
         AWS_S3_BUCKET
    """

    def __init__(self):
        self.access_key = os.environ.get("AWS_ACCESS_KEY_ID")
        self.secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
        self.region = os.environ.get("AWS_REGION", "ap-south-1")
        self.bucket = os.environ.get("AWS_S3_BUCKET", "jtech-tally-backup")

    @property
    def configured(self) -> bool:
        return bool(self.access_key and self.secret_key and self.bucket)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "bucket": self.bucket,
            "region": self.region,
            "setup_instructions": (
                "1. Create AWS account at https://aws.amazon.com\n"
                "2. IAM > Create user with S3 access\n"
                "3. Create S3 bucket in ap-south-1 (Mumbai)\n"
                "4. Set env: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, "
                "AWS_REGION, AWS_S3_BUCKET"
            ),
        }

    def upload_file(self, local_path: str, s3_key: str = None) -> Dict:
        """Upload a file to S3."""

        if not self.configured:
            return {"error": "AWS S3 not configured"}

        try:
            import boto3
        except ImportError:
            return {"error": "boto3 not installed. Run: pip install boto3"}

        try:
            s3 = boto3.client(
                "s3",
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region,
            )
            key = s3_key or f"tally-backup/{date.today().isoformat()}/{os.path.basename(local_path)}"
            s3.upload_file(local_path, self.bucket, key)

            # Generate download URL (valid 7 days)
            url = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=7 * 24 * 3600,
            )

            return {
                "status": "uploaded",
                "bucket": self.bucket,
                "key": key,
                "size_mb": round(os.path.getsize(local_path) / 1024 / 1024, 2),
                "download_url": url,
                "uploaded_at": datetime.utcnow().isoformat(),
            }
        except Exception as exc:
            log.error("AWS S3 upload failed: %s", exc)
            return {"error": str(exc)}

    def list_backups(self, prefix: str = "tally-backup/") -> List[dict]:
        """List recent backups in S3 bucket."""

        if not self.configured:
            return []

        try:
            import boto3
            s3 = boto3.client(
                "s3",
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region,
            )
            r = s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix)
            return [
                {
                    "key": obj["Key"],
                    "size_mb": round(obj["Size"] / 1024 / 1024, 2),
                    "last_modified": obj["LastModified"].isoformat(),
                }
                for obj in r.get("Contents", [])
            ]
        except Exception as exc:
            log.error("AWS S3 list_backups failed: %s", exc)
            return []

    def download_file(self, s3_key: str, local_path: str) -> Dict:
        """Download a file from S3."""

        if not self.configured:
            return {"error": "AWS S3 not configured"}

        try:
            import boto3
            s3 = boto3.client(
                "s3",
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region,
            )
            s3.download_file(self.bucket, s3_key, local_path)
            return {"status": "downloaded", "local_path": local_path,
                    "size_mb": round(os.path.getsize(local_path) / 1024 / 1024, 2)}
        except Exception as exc:
            log.error("AWS S3 download failed: %s", exc)
            return {"error": str(exc)}


# ============================================================================
# MICROSOFT ONEDRIVE
# ============================================================================

class OneDriveBackup:
    """
    Microsoft OneDrive for Business backup client.

    Setup:
      1. Register app at https://entra.microsoft.com (Azure AD)
      2. Get client_id, client_secret, tenant_id
      3. Grant Files.ReadWrite.All permission
      4. Set env:
         ONEDRIVE_CLIENT_ID, ONEDRIVE_CLIENT_SECRET, ONEDRIVE_TENANT_ID
         ONEDRIVE_REFRESH_TOKEN (get via OAuth flow)
    """

    GRAPH_URL = "https://graph.microsoft.com/v1.0"

    def __init__(self):
        self.client_id = os.environ.get("ONEDRIVE_CLIENT_ID")
        self.client_secret = os.environ.get("ONEDRIVE_CLIENT_SECRET")
        self.tenant_id = os.environ.get("ONEDRIVE_TENANT_ID")
        self.refresh_token = os.environ.get("ONEDRIVE_REFRESH_TOKEN")
        self._access_token = None
        self._token_expiry = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.tenant_id
                    and self.refresh_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register app at https://entra.microsoft.com (Azure AD)\n"
                "2. Get client_id, client_secret, tenant_id\n"
                "3. Grant Files.ReadWrite.All\n"
                "4. Set env: ONEDRIVE_CLIENT_ID, ONEDRIVE_CLIENT_SECRET, "
                "ONEDRIVE_TENANT_ID, ONEDRIVE_REFRESH_TOKEN"
            ),
        }

    def _refresh_access_token(self) -> str:
        """Refresh Microsoft Graph access token."""

        if self._access_token and self._token_expiry:
            if datetime.utcnow() < self._token_expiry:
                return self._access_token

        url = f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "scope": "https://graph.microsoft.com/.default",
        }
        try:
            r = requests.post(url, data=data, timeout=30)
            r.raise_for_status()
            d = r.json()
            self._access_token = d["access_token"]
            self._token_expiry = datetime.utcnow() + timedelta(seconds=d.get("expires_in", 3600) - 60)
            return self._access_token
        except requests.RequestException as exc:
            raise RuntimeError(f"OneDrive auth failed: {exc}") from exc

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._refresh_access_token()}"}

    def upload_file(self, local_path: str, onedrive_path: str = None) -> Dict:
        """Upload file to OneDrive."""

        if not self.configured:
            return {"error": "OneDrive not configured"}

        path = onedrive_path or f"/JTechBackups/{date.today().isoformat()}/{os.path.basename(local_path)}"
        # Use small upload API (< 4MB); for larger, use session upload
        url = f"{self.GRAPH_URL}/me/drive/root:{path}:/content"
        try:
            with open(local_path, "rb") as f:
                r = requests.put(url, headers=self._headers(),
                                 data=f, timeout=120)
                r.raise_for_status()
            d = r.json()
            return {
                "status": "uploaded",
                "id": d.get("id", ""),
                "path": path,
                "size_mb": round(os.path.getsize(local_path) / 1024 / 1024, 2),
                "web_url": d.get("webUrl", ""),
            }
        except Exception as exc:
            log.error("OneDrive upload failed: %s", exc)
            return {"error": str(exc)}

    def list_backups(self, folder: str = "/JTechBackups") -> List[dict]:
        if not self.configured:
            return []
        url = f"{self.GRAPH_URL}/me/drive/root:{folder}:/children"
        try:
            r = requests.get(url, headers=self._headers(), timeout=60)
            r.raise_for_status()
            return [
                {
                    "name": f["name"],
                    "size_mb": round(f.get("size", 0) / 1024 / 1024, 2),
                    "last_modified": f.get("lastModifiedDateTime", ""),
                    "web_url": f.get("webUrl", ""),
                }
                for f in r.json().get("value", [])
            ]
        except Exception as exc:
            log.error("OneDrive list_backups failed: %s", exc)
            return []


# ============================================================================
# DROPBOX
# ============================================================================

class DropboxBackup:
    """
    Dropbox Business backup client.

    Setup:
      1. Register app at https://www.dropbox.com/developers/apps
      2. Get App key, App secret
      3. Generate refresh token via OAuth flow
      4. Set env:
         DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN
    """

    API_URL = "https://api.dropboxapi.com/2"
    CONTENT_URL = "https://content.dropboxapi.com/2"

    def __init__(self):
        self.app_key = os.environ.get("DROPBOX_APP_KEY")
        self.app_secret = os.environ.get("DROPBOX_APP_SECRET")
        self.refresh_token = os.environ.get("DROPBOX_REFRESH_TOKEN")
        self._access_token = None

    @property
    def configured(self) -> bool:
        return bool(self.app_key and self.app_secret and self.refresh_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register app at https://www.dropbox.com/developers/apps\n"
                "2. Get App key, App secret\n"
                "3. Generate refresh token via OAuth flow\n"
                "4. Set env: DROPBOX_APP_KEY, DROPBOX_APP_SECRET, "
                "DROPBOX_REFRESH_TOKEN"
            ),
        }

    def _refresh_access_token(self) -> str:
        if self._access_token:
            return self._access_token

        url = "https://api.dropboxapi.com/oauth2/token"
        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "client_id": self.app_key,
            "client_secret": self.app_secret,
        }
        try:
            r = requests.post(url, data=data, timeout=30)
            r.raise_for_status()
            self._access_token = r.json()["access_token"]
            return self._access_token
        except requests.RequestException as exc:
            raise RuntimeError(f"Dropbox auth failed: {exc}") from exc

    def upload_file(self, local_path: str, dropbox_path: str = None) -> Dict:
        if not self.configured:
            return {"error": "Dropbox not configured"}

        path = dropbox_path or f"/JTechBackups/{date.today().isoformat()}/{os.path.basename(local_path)}"
        url = f"{self.CONTENT_URL}/files/upload"
        headers = {
            "Authorization": f"Bearer {self._refresh_access_token()}",
            "Dropbox-API-Arg": json.dumps({"path": path, "mode": "overwrite"}),
            "Content-Type": "application/octet-stream",
        }
        try:
            with open(local_path, "rb") as f:
                r = requests.post(url, headers=headers, data=f, timeout=120)
                r.raise_for_status()
            d = r.json()
            return {
                "status": "uploaded",
                "path": path,
                "size_mb": round(os.path.getsize(local_path) / 1024 / 1024, 2),
                "id": d.get("id", ""),
            }
        except Exception as exc:
            log.error("Dropbox upload failed: %s", exc)
            return {"error": str(exc)}

    def list_backups(self, folder: str = "/JTechBackups") -> List[dict]:
        if not self.configured:
            return []
        url = f"{self.API_URL}/files/list_folder"
        headers = {
            "Authorization": f"Bearer {self._refresh_access_token()}",
            "Content-Type": "application/json",
        }
        body = {"path": folder, "recursive": True}
        try:
            r = requests.post(url, headers=headers, json=body, timeout=60)
            r.raise_for_status()
            return [
                {
                    "name": f["name"],
                    "size_mb": round(f.get("size", 0) / 1024 / 1024, 2),
                    "path": f.get("path_display", ""),
                    "modified": f.get("server_modified", ""),
                }
                for f in r.json().get("entries", [])
            ]
        except Exception as exc:
            log.error("Dropbox list_backups failed: %s", exc)
            return []


# ============================================================================
# Registry
# ============================================================================

CLOUD_CLIENTS = {
    "aws_s3": AWSS3Backup,
    "onedrive": OneDriveBackup,
    "dropbox": DropboxBackup,
}


def get_cloud_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in CLOUD_CLIENTS.items()
    }
