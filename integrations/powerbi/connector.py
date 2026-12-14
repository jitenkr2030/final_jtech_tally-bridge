"""
JTech Tally Bridge - Power BI REST API connector

Pushes JTech data into Power BI streaming datasets and
supports exporting reports to PDF.

ENVIRONMENT VARIABLES NEEDED:
- PBI_CLIENT_ID     : Azure AD app (service principal) client ID
- PBI_CLIENT_SECRET : Azure AD app client secret
- PBI_TENANT_ID     : Azure AD tenant ID
- PBI_WORKSPACE_ID  : (optional) default = "My Workspace"

SETUP:
1. https://app.powerbi.com  ->  sign in as admin
2. Azure AD > App registrations > New registration
3. Grant Power BI Service API permissions (Dataset.ReadWrite.All,
   Report.ReadWrite.All, Workspace.ReadWrite.All)
4. Create client secret, note the value
5. Set env: PBI_CLIENT_ID, PBI_CLIENT_SECRET, PBI_TENANT_ID, (optional) PBI_WORKSPACE_ID
6. Add the service principal to the Power BI workspace as Member/Contributor

API: https://api.powerbi.com/v1.0/myorg/...
Auth: Azure AD client_credentials OAuth2 flow

Tier: Business (powerbi_connector)
"""

import os
from typing import List, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class PowerBIConnector:
    """
    Power BI REST API client (service-principal auth).

    Usage:
        pbi = PowerBIConnector()
        if pbi.configured:
            pbi.push_rows(dataset_id, "Vouchers", rows)
            pdf_bytes = pbi.export_report_to_pdf(report_id)
    """

    LOGIN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    API_BASE = "https://api.powerbi.com/v1.0/myorg"
    DEFAULT_SCOPE = "https://analysis.windows.net/powerbi/api/.default"

    def __init__(self):
        self.client_id = os.environ.get("PBI_CLIENT_ID", "")
        self.client_secret = os.environ.get("PBI_CLIENT_SECRET", "")
        self.tenant_id = os.environ.get("PBI_TENANT_ID", "")
        self.workspace_id = os.environ.get("PBI_WORKSPACE_ID", "") or None
        self._access_token: Optional[str] = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.tenant_id
        )

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_client_id": bool(self.client_id),
            "has_client_secret": bool(self.client_secret),
            "has_tenant_id": bool(self.tenant_id),
            "has_workspace_id": bool(self.workspace_id),
            "workspace_id": self.workspace_id,
            "setup_instructions": (
                "1. https://app.powerbi.com  (admin sign-in)  \n"
                "2. Azure AD > App registrations > New registration  \n"
                "3. Grant Power BI Service API perms "
                "(Dataset.ReadWrite.All, Report.ReadWrite.All, "
                "Workspace.ReadWrite.All)  \n"
                "4. Create client secret  \n"
                "5. Set env: PBI_CLIENT_ID, PBI_CLIENT_SECRET, PBI_TENANT_ID, "
                "(optional) PBI_WORKSPACE_ID  \n"
                "6. Add the service principal to the Power BI workspace "
                "as Member/Contributor"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_access_token(self) -> str:
        """
        Acquire an OAuth2 access token via the client_credentials grant.
        """

        if self._access_token:
            return self._access_token
        if not self.configured:
            raise RuntimeError("Power BI not configured")

        url = self.LOGIN_URL.format(tenant=self.tenant_id)
        body = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": self.DEFAULT_SCOPE,
            "grant_type": "client_credentials",
        }
        try:
            r = requests.post(url, data=body, timeout=30)
            r.raise_for_status()
            token = r.json()["access_token"]
            self._access_token = token
            return token
        except (requests.RequestException, KeyError) as exc:
            log.error("Power BI token acquisition failed: %s", exc)
            raise RuntimeError(f"Power BI auth failed: {exc}") from exc

    def _headers(self) -> dict:
        token = self._get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _api_url(self, path: str) -> str:
        """
        Build the proper API URL.

        If a workspace_id is set we use the workspace-scoped endpoint
        /myorg/groups/{workspace_id}/...
        otherwise the user-default /myorg/...
        """

        if self.workspace_id:
            # Inject /groups/{wid} after /myorg
            if path.startswith("/"):
                path = path[1:]
            return f"{self.API_BASE}/groups/{self.workspace_id}/{path}"
        return f"{self.API_BASE}{path}"

    # ------------------------------------------------------------------
    # Datasets
    # ------------------------------------------------------------------

    def list_datasets(self) -> List[dict]:
        """GET /myorg/datasets (or /myorg/groups/{wid}/datasets)."""

        if not self.configured:
            return []
        try:
            r = requests.get(
                self._api_url("/datasets"),
                headers=self._headers(),
                timeout=30,
            )
            r.raise_for_status()
            return r.json().get("value", []) or []
        except requests.RequestException as exc:
            log.error("Power BI list_datasets failed: %s", exc)
            return []

    def create_dataset(self, name: str, tables_schema: List[dict]) -> dict:
        """
        POST /myorg/datasets with the given name + tables schema.

        tables_schema example:
            [
                {
                    "name": "Vouchers",
                    "columns": [
                        {"name": "VoucherNumber", "dataType": "string"},
                        {"name": "Amount", "dataType": "double"},
                        {"name": "Date", "dataType": "DateTime"},
                    ],
                },
            ]
        """

        if not self.configured:
            return {"error": "Power BI not configured"}

        body = {
            "name": name,
            "defaultMode": "PushStreaming",
            "tables": tables_schema,
        }
        try:
            r = requests.post(
                self._api_url("/datasets"),
                json=body,
                headers=self._headers(),
                timeout=30,
            )
            if r.status_code in (200, 201):
                data = r.json()
                log.info("Power BI dataset created: id=%s name=%s", data.get("id"), name)
                return {
                    "success": True,
                    "dataset_id": data.get("id"),
                    "name": data.get("name"),
                }
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Power BI create_dataset failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def push_rows(self, dataset_id: str, table_name: str, rows: List[dict]) -> dict:
        """
        POST /myorg/datasets/{id}/tables/{table}/rows with row payload.
        """

        if not self.configured:
            return {"error": "Power BI not configured"}
        if not rows:
            return {"success": True, "rows_pushed": 0, "message": "No rows to push"}

        url = self._api_url(f"/datasets/{dataset_id}/tables/{table_name}/rows")
        body = {"rows": rows}
        try:
            r = requests.post(url, json=body, headers=self._headers(), timeout=60)
            if r.status_code in (200, 201):
                log.info("Power BI push_rows: %s rows into %s/%s",
                         len(rows), dataset_id, table_name)
                return {"success": True, "rows_pushed": len(rows)}
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Power BI push_rows failed: %s", exc)
            return {"success": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Reports
    # ------------------------------------------------------------------

    def list_reports(self) -> List[dict]:
        """GET /myorg/reports (or workspace-scoped)."""

        if not self.configured:
            return []
        try:
            r = requests.get(
                self._api_url("/reports"),
                headers=self._headers(),
                timeout=30,
            )
            r.raise_for_status()
            return r.json().get("value", []) or []
        except requests.RequestException as exc:
            log.error("Power BI list_reports failed: %s", exc)
            return []

    def export_report_to_pdf(self, report_id: str) -> dict:
        """
        POST /myorg/reports/{id}/Export?format=pdf

        Returns binary PDF content (the API responds synchronously with
        the file bytes).  The returned dict contains 'pdf_bytes' (bytes)
        and 'success'.
        """

        if not self.configured:
            return {"error": "Power BI not configured"}

        url = self._api_url(f"/reports/{report_id}/Export")
        params = {"format": "pdf"}
        try:
            r = requests.post(url, headers=self._headers(), params=params, timeout=180)
            if r.status_code == 200:
                content_type = r.headers.get("Content-Type", "")
                if "application/pdf" in content_type or r.content[:4] == b"%PDF":
                    return {
                        "success": True,
                        "pdf_bytes": r.content,
                        "size_bytes": len(r.content),
                        "report_id": report_id,
                    }
                # If JSON, the export is asynchronous - return job info
                return {
                    "success": False,
                    "asynchronous": True,
                    "response": r.json() if r.headers.get("Content-Type", "").startswith("application/json") else r.text,
                }
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Power BI export_report_to_pdf failed: %s", exc)
            return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return PowerBIConnector().configured


def get_config_status() -> dict:
    return PowerBIConnector().get_config_status()


def get_connection_string() -> dict:
    """Back-compat wrapper for the previous stub surface."""

    from config.settings import DATABASE_PATH
    pbi = PowerBIConnector()
    return {
        "database_path": str(DATABASE_PATH),
        "instructions": (
            "Use Power BI Desktop > Get Data > SQLite, OR use the "
            "PowerBIConnector REST client for streaming datasets."
        ),
        "powerbi_configured": pbi.configured,
        "powerbi_setup": pbi.get_config_status()["setup_instructions"],
        "stub": False,
    }
