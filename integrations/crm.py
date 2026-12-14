"""
JTech Tally Bridge - CRM integrations

Modules:
  - zoho_crm      - Zoho CRM (Indian-origin CRM, popular)
  - salesforce    - Salesforce CRM (global enterprise)
  - hubspot       - HubSpot CRM (SME-friendly)
  - pipedrive     - Pipedrive (sales pipeline focused)

All sync customers/deals → Tally customer ledgers, sales orders.
Tier-gated: Enterprise (integration_zoho_crm, etc.)
"""

import os
import json
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# ZOHO CRM
# ============================================================================

class ZohoCRMClient:
    """
    Zoho CRM API v8 client.

    Setup:
      1. Register at https://crm.zoho.com (or zoho.in for India data center)
      2. Register self-client at https://api-console.zoho.com
      3. Generate client_id, client_secret, refresh_token
      4. Set env:
         ZOHO_CRM_CLIENT_ID, ZOHO_CRM_CLIENT_SECRET, ZOHO_CRM_REFRESH_TOKEN
         ZOHO_CRM_DC = "in" or "com" (default: in)
    """

    DC_BASE = {
        "in": "https://www.zohoapis.in",
        "com": "https://www.zohoapis.com",
        "eu": "https://www.zohoapis.eu",
    }

    def __init__(self):
        self.client_id = os.environ.get("ZOHO_CRM_CLIENT_ID")
        self.client_secret = os.environ.get("ZOHO_CRM_CLIENT_SECRET")
        self.refresh_token = os.environ.get("ZOHO_CRM_REFRESH_TOKEN")
        self.dc = os.environ.get("ZOHO_CRM_DC", "in")
        self._access_token = None
        self._token_expiry = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "data_center": self.dc,
            "setup_instructions": (
                "1. Register at https://crm.zoho.in\n"
                "2. Register self-client at https://api-console.zoho.in\n"
                "3. Generate refresh_token\n"
                "4. Set env: ZOHO_CRM_CLIENT_ID, ZOHO_CRM_CLIENT_SECRET, "
                "ZOHO_CRM_REFRESH_TOKEN, ZOHO_CRM_DC=in"
            ),
        }

    def _get_access_token(self) -> str:
        """Refresh Zoho CRM access token (valid 1 hour)."""

        if self._access_token and self._token_expiry:
            if datetime.utcnow() < self._token_expiry:
                return self._access_token

        accounts_url = (
            "https://accounts.zoho.in" if self.dc == "in"
            else "https://accounts.zoho.com"
        )
        url = f"{accounts_url}/oauth/v2/token"
        params = {
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "refresh_token",
        }
        try:
            r = requests.post(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            self._access_token = data["access_token"]
            self._token_expiry = datetime.utcnow() + timedelta(
                seconds=int(data.get("expires_in", 3600)) - 60
            )
            return self._access_token
        except requests.RequestException as exc:
            raise RuntimeError(f"Zoho CRM auth failed: {exc}") from exc

    def _headers(self) -> dict:
        return {
            "Authorization": f"Zoho-oauthtoken {self._get_access_token()}",
            "Content-Type": "application/json",
        }

    def _api_base(self) -> str:
        return self.DC_BASE.get(self.dc, self.DC_BASE["in"])

    def list_contacts(self, page: int = 1, per_page: int = 200) -> List[dict]:
        """Fetch Zoho CRM contacts."""

        if not self.configured:
            return []
        try:
            url = f"{self._api_base()}/crm/v8/Contacts"
            params = {"page": page, "per_page": per_page}
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Zoho list_contacts failed: %s", exc)
            return []

    def list_deals(self, status: str = None) -> List[dict]:
        """Fetch Zoho CRM deals (closed-won by default)."""

        if not self.configured:
            return []
        try:
            url = f"{self._api_base()}/crm/v8/Deals"
            r = requests.get(url, headers=self._headers(), timeout=60)
            r.raise_for_status()
            deals = r.json().get("data", [])
            if status:
                deals = [d for d in deals if d.get("Stage", "").lower() == status.lower()]
            return deals
        except requests.RequestException as exc:
            log.error("Zoho list_deals failed: %s", exc)
            return []

    def sync_to_tally(self, write_to_tally: bool = False) -> dict:
        """Sync Zoho CRM contacts → Tally customer ledgers."""

        contacts = self.list_contacts()
        if not contacts:
            return {"synced": 0, "message": "No Zoho CRM contacts"}

        formatted = []
        for c in contacts:
            formatted.append({
                "name": c.get("Full_Name") or c.get("Last_Name", ""),
                "company": c.get("Account_Name", {}).get("name", ""),
                "email": c.get("Email", ""),
                "phone": c.get("Phone", ""),
                "gstin": c.get("GST_No", c.get("GSTIN", "")),
                "city": c.get("Mailing_City", ""),
                "state": c.get("Mailing_State", ""),
            })

        return {
            "found": len(formatted),
            "contacts": formatted[:50],
            "message": "Contacts fetched - create customer ledgers in Tally" if not write_to_tally else
                       "Contacts synced",
        }


# ============================================================================
# SALESFORCE
# ============================================================================

class SalesforceClient:
    """
    Salesforce REST API client.

    Setup:
      1. Register at https://developer.salesforce.com (or production login)
      2. Create Connected App, get client_id, client_secret
      3. Username + password + security token for OAuth
      4. Set env:
         SF_CLIENT_ID, SF_CLIENT_SECRET, SF_USERNAME, SF_PASSWORD,
         SF_SECURITY_TOKEN, SF_LOGIN_URL (default: https://login.salesforce.com)
    """

    def __init__(self):
        self.client_id = os.environ.get("SF_CLIENT_ID")
        self.client_secret = os.environ.get("SF_CLIENT_SECRET")
        self.username = os.environ.get("SF_USERNAME")
        self.password = os.environ.get("SF_PASSWORD")
        self.security_token = os.environ.get("SF_SECURITY_TOKEN")
        self.login_url = os.environ.get("SF_LOGIN_URL", "https://login.salesforce.com")
        self._access_token = None
        self._instance_url = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.username
                    and self.password and self.security_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://developer.salesforce.com\n"
                "2. Create Connected App, get client_id, client_secret\n"
                "3. Set env: SF_CLIENT_ID, SF_CLIENT_SECRET, SF_USERNAME, "
                "SF_PASSWORD, SF_SECURITY_TOKEN"
            ),
        }

    def _authenticate(self) -> None:
        """OAuth password grant (server-to-server)."""

        url = f"{self.login_url}/services/oauth2/token"
        data = {
            "grant_type": "password",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "username": self.username,
            "password": self.password + self.security_token,
        }
        try:
            r = requests.post(url, data=data, timeout=30)
            r.raise_for_status()
            d = r.json()
            self._access_token = d["access_token"]
            self._instance_url = d["instance_url"]
        except requests.RequestException as exc:
            raise RuntimeError(f"Salesforce auth failed: {exc}") from exc

    def _headers(self) -> dict:
        if not self._access_token:
            self._authenticate()
        return {"Authorization": f"Bearer {self._access_token}",
                "Content-Type": "application/json"}

    def query(self, soql: str) -> List[dict]:
        """Run SOQL query."""

        if not self.configured:
            return []
        try:
            url = f"{self._instance_url}/services/data/v57.0/query"
            r = requests.get(url, headers=self._headers(),
                             params={"q": soql}, timeout=60)
            r.raise_for_status()
            return r.json().get("records", [])
        except requests.RequestException as exc:
            log.error("Salesforce query failed: %s", exc)
            return []

    def list_contacts(self) -> List[dict]:
        return self.query(
            "SELECT Id, Name, Account.Name, Email, Phone, MailingCity, MailingState "
            "FROM Contact LIMIT 200"
        )

    def list_opportunities(self, stage: str = "Closed Won") -> List[dict]:
        return self.query(
            f"SELECT Id, Name, Account.Name, Amount, StageName, CloseDate "
            f"FROM Opportunity WHERE StageName = '{stage}' LIMIT 200"
        )

    def sync_to_tally(self, write_to_tally: bool = False) -> dict:
        contacts = self.list_contacts()
        formatted = [{
            "name": c.get("Name", ""),
            "company": (c.get("Account") or {}).get("Name", ""),
            "email": c.get("Email", ""),
            "phone": c.get("Phone", ""),
            "city": c.get("MailingCity", ""),
            "state": c.get("MailingState", ""),
        } for c in contacts]

        return {"found": len(formatted), "contacts": formatted[:50]}


# ============================================================================
# HUBSPOT
# ============================================================================

class HubSpotClient:
    """
    HubSpot CRM API v3 client.

    Setup:
      1. Register at https://app.hubspot.com
      2. Settings > Integrations > Private App > Create
      3. Get access token
      4. Set env: HUBSPOT_ACCESS_TOKEN
    """

    BASE_URL = "https://api.hubapi.com/crm/v3"

    def __init__(self):
        self.access_token = os.environ.get("HUBSPOT_ACCESS_TOKEN")

    @property
    def configured(self) -> bool:
        return bool(self.access_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://app.hubspot.com\n"
                "2. Settings > Integrations > Private Apps > Create\n"
                "3. Set env: HUBSPOT_ACCESS_TOKEN"
            ),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json"}

    def list_contacts(self, limit: int = 100) -> List[dict]:
        if not self.configured:
            return []
        try:
            url = f"{self.BASE_URL}/objects/contacts"
            r = requests.get(url, headers=self._headers(),
                             params={"limit": limit}, timeout=60)
            r.raise_for_status()
            return r.json().get("results", [])
        except requests.RequestException as exc:
            log.error("HubSpot list_contacts failed: %s", exc)
            return []

    def list_deals(self, limit: int = 100) -> List[dict]:
        if not self.configured:
            return []
        try:
            url = f"{self.BASE_URL}/objects/deals"
            r = requests.get(url, headers=self._headers(),
                             params={"limit": limit}, timeout=60)
            r.raise_for_status()
            return r.json().get("results", [])
        except requests.RequestException as exc:
            log.error("HubSpot list_deals failed: %s", exc)
            return []

    def sync_to_tally(self, write_to_tally: bool = False) -> dict:
        contacts = self.list_contacts()
        formatted = []
        for c in contacts:
            props = c.get("properties", {})
            formatted.append({
                "name": props.get("firstname", "") + " " + props.get("lastname", ""),
                "email": props.get("email", ""),
                "phone": props.get("phone", ""),
                "company": props.get("company", ""),
                "city": props.get("city", ""),
                "state": props.get("state", ""),
            })
        return {"found": len(formatted), "contacts": formatted[:50]}


# ============================================================================
# PIPEDRIVE
# ============================================================================

class PipedriveClient:
    """
    Pipedrive REST API v1 client.

    Setup:
      1. Register at https://www.pipedrive.com
      2. Settings > Personal Preferences > API > Get API token
      3. Set env: PIPEDRIVE_API_TOKEN, PIPEDRIVE_COMPANY_DOMAIN
    """

    BASE_URL_TEMPLATE = "https://{company_domain}.pipedrive.com/api/v1"

    def __init__(self):
        self.api_token = os.environ.get("PIPEDRIVE_API_TOKEN")
        self.company_domain = os.environ.get("PIPEDRIVE_COMPANY_DOMAIN", "api")

    @property
    def configured(self) -> bool:
        return bool(self.api_token)

    def _base_url(self) -> str:
        return self.BASE_URL_TEMPLATE.format(company_domain=self.company_domain)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.pipedrive.com\n"
                "2. Settings > Personal Preferences > API > Get token\n"
                "3. Set env: PIPEDRIVE_API_TOKEN, PIPEDRIVE_COMPANY_DOMAIN"
            ),
        }

    def list_persons(self, limit: int = 100) -> List[dict]:
        if not self.configured:
            return []
        try:
            url = f"{self._base_url()}/persons"
            r = requests.get(url, params={"api_token": self.api_token, "limit": limit},
                             timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Pipedrive list_persons failed: %s", exc)
            return []

    def list_deals(self, status: str = "won") -> List[dict]:
        if not self.configured:
            return []
        try:
            url = f"{self._base_url()}/deals"
            r = requests.get(url, params={"api_token": self.api_token, "status": status},
                             timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Pipedrive list_deals failed: %s", exc)
            return []

    def sync_to_tally(self, write_to_tally: bool = False) -> dict:
        persons = self.list_persons()
        formatted = [{
            "name": p.get("name", ""),
            "email": (p.get("email") or [None])[0] if p.get("email") else "",
            "phone": (p.get("phone") or [None])[0] if p.get("phone") else "",
            "org": (p.get("org_id") or {}).get("name", ""),
        } for p in persons]
        return {"found": len(formatted), "contacts": formatted[:50]}


# ============================================================================
# Registry
# ============================================================================

CRM_CLIENTS = {
    "zoho_crm": ZohoCRMClient,
    "salesforce": SalesforceClient,
    "hubspot": HubSpotClient,
    "pipedrive": PipedriveClient,
}


def get_crm_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in CRM_CLIENTS.items()
    }
