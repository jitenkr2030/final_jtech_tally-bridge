"""
JTech Tally Bridge - Metabase dashboard setup

Programmatically registers the JTech SQLite DB in a Metabase
instance and exposes helpers to create dashboards, add cards, and
list/export saved questions.

ENVIRONMENT VARIABLES NEEDED:
- METABASE_URL      : e.g. https://metabase.example.com (no trailing /)
- METABASE_USERNAME : (optional if using API key)
- METABASE_PASSWORD : (optional if using API key)
- METABASE_API_KEY  : (optional, takes precedence over user/pass)

SETUP:
1. Self-host Metabase (Docker) or use Metabase Cloud
2. Create an admin user
3. Either generate an API key (Admin > Settings > Authentication > API keys)
   OR provide username + password for session-based auth
4. Set env: METABASE_URL + (METABASE_API_KEY OR METABASE_USERNAME+PASSWORD)

API docs: https://www.metabase.com/docs/latest/api/

Tier: Business (metabase_dashboards)
"""

import os
from typing import List, Optional

import requests

from config.settings import DATABASE_PATH
from config.logging_config import get_logger

log = get_logger(__name__)


class MetabaseSetup:
    """
    Metabase REST API client.

    Usage:
        mb = MetabaseSetup()
        if mb.configured:
            mb.setup_jtech_database()
            dash = mb.create_dashboard("JTech Sales Dashboard")
    """

    def __init__(self):
        self.url = (os.environ.get("METABASE_URL", "") or "").rstrip("/")
        self.username = os.environ.get("METABASE_USERNAME", "")
        self.password = os.environ.get("METABASE_PASSWORD", "")
        self.api_key = os.environ.get("METABASE_API_KEY", "")
        self._session_token: Optional[str] = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(
            self.url
            and (self.api_key or (self.username and self.password))
        )

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_url": bool(self.url),
            "has_api_key": bool(self.api_key),
            "has_username": bool(self.username),
            "has_password": bool(self.password),
            "metabase_url": self.url or None,
            "setup_instructions": (
                "1. Self-host Metabase (Docker) or use Metabase Cloud  \n"
                "2. Create admin user  \n"
                "3. Generate API key (Admin > Settings > Authentication > API keys)  \n"
                "4. Set env: METABASE_URL + (METABASE_API_KEY OR "
                "METABASE_USERNAME + METABASE_PASSWORD)"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_session_token(self) -> str:
        """
        Obtain a Metabase session token via POST /api/session.

        If an API key is configured, no session token is needed - the
        caller uses the API key directly.
        """

        if self.api_key:
            # API key doesn't need a session token; return a sentinel
            return self.api_key

        if self._session_token:
            return self._session_token
        if not (self.username and self.password):
            raise RuntimeError("Metabase credentials incomplete")

        body = {"username": self.username, "password": self.password}
        try:
            r = requests.post(
                f"{self.url}/api/session",
                json=body,
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            r.raise_for_status()
            token = r.json().get("id")
            self._session_token = token
            return token
        except requests.RequestException as exc:
            log.error("Metabase session login failed: %s", exc)
            raise RuntimeError(f"Metabase auth failed: {exc}") from exc

    def _headers(self) -> dict:
        if self.api_key:
            return {
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
            }
        token = self._get_session_token()
        return {
            "Content-Type": "application/json",
            "X-Metabase-Session": token,
        }

    # ------------------------------------------------------------------
    # Database setup
    # ------------------------------------------------------------------

    def setup_jtech_database(self, db_path: Optional[str] = None) -> dict:
        """
        Register the JTech SQLite DB with Metabase.

        POST /api/database with engine=sqlite, db=path.
        """

        if not self.configured:
            return {
                "error": "Metabase not configured",
                "configured": False,
                "setup": self.get_config_status()["setup_instructions"],
            }

        path = db_path or str(DATABASE_PATH)
        body = {
            "engine": "sqlite",
            "name": "JTech Tally Bridge",
            "details": {
                "db": path,
            },
            "is_full_sync": True,
            "is_on_demand": False,
            "auto_run_queries": "incremental",
        }
        try:
            r = requests.post(
                f"{self.url}/api/database",
                json=body,
                headers=self._headers(),
                timeout=60,
            )
            if r.status_code in (200, 201):
                log.info("Metabase JTech DB registered: %s", path)
                return {
                    "success": True,
                    "database_id": r.json().get("id"),
                    "name": r.json().get("name"),
                    "engine": "sqlite",
                    "db_path": path,
                }
            # If 400 - "name already exists" - try to find existing
            if r.status_code == 400:
                existing = self.list_databases()
                for db in existing:
                    if db.get("name") == "JTech Tally Bridge":
                        log.info("Metabase JTech DB already registered (id=%s)", db.get("id"))
                        return {
                            "success": True,
                            "already_existed": True,
                            "database_id": db.get("id"),
                            "name": db.get("name"),
                            "engine": db.get("engine"),
                            "db_path": path,
                        }
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Metabase setup_jtech_database failed: %s", exc)
            return {"success": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Generic operations
    # ------------------------------------------------------------------

    def list_databases(self) -> List[dict]:
        """GET /api/database -> list of databases."""

        if not self.configured:
            return []
        try:
            r = requests.get(
                f"{self.url}/api/database",
                headers=self._headers(),
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                return data
            return data.get("data", [])
        except requests.RequestException as exc:
            log.error("Metabase list_databases failed: %s", exc)
            return []

    def create_dashboard(self, name: str, description: str = "") -> dict:
        """POST /api/dashboard -> create a new dashboard."""

        if not self.configured:
            return {"error": "Metabase not configured"}
        body = {"name": name, "description": description}
        try:
            r = requests.post(
                f"{self.url}/api/dashboard",
                json=body,
                headers=self._headers(),
                timeout=30,
            )
            if r.status_code in (200, 201):
                data = r.json()
                log.info("Metabase dashboard created: id=%s name=%s", data.get("id"), name)
                return {"success": True, "dashboard_id": data.get("id"), "name": name}
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Metabase create_dashboard failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def add_card_to_dashboard(self, dashboard_id: int, card_id: int) -> dict:
        """POST /api/dashboard/{id}/dashcards -> add a card to a dashboard."""

        if not self.configured:
            return {"error": "Metabase not configured"}
        body = {"cardId": card_id}
        try:
            r = requests.post(
                f"{self.url}/api/dashboard/{dashboard_id}/dashcards",
                json=body,
                headers=self._headers(),
                timeout=30,
            )
            if r.status_code in (200, 201):
                return {"success": True, "dashboard_id": dashboard_id, "card_id": card_id}
            r.raise_for_status()
            return {"success": False, "error": r.text}
        except requests.RequestException as exc:
            log.error("Metabase add_card_to_dashboard failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def list_dashboards(self) -> List[dict]:
        """GET /api/dashboard -> list of dashboards."""

        if not self.configured:
            return []
        try:
            r = requests.get(
                f"{self.url}/api/dashboard",
                headers=self._headers(),
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                return data
            return data.get("data", [])
        except requests.RequestException as exc:
            log.error("Metabase list_dashboards failed: %s", exc)
            return []

    def export_questions_to_json(self) -> List[dict]:
        """GET /api/card -> list of saved questions."""

        if not self.configured:
            return []
        try:
            r = requests.get(
                f"{self.url}/api/card",
                headers=self._headers(),
                timeout=60,
            )
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                return data
            return data.get("data", [])
        except requests.RequestException as exc:
            log.error("Metabase export_questions_to_json failed: %s", exc)
            return []


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return MetabaseSetup().configured


def get_config_status() -> dict:
    return MetabaseSetup().get_config_status()


def setup_metabase() -> dict:
    """Back-compat wrapper: return connection details + attempt setup."""

    mb = MetabaseSetup()
    base = {
        "database_path": str(DATABASE_PATH),
        "database_type": "sqlite",
        "configured": mb.configured,
        "instructions": mb.get_config_status()["setup_instructions"],
    }
    if mb.configured:
        result = mb.setup_jtech_database()
        base.update(result)
    return base
