"""
JTech Tally Bridge - HR / Payroll integrations

Modules:
  - keka        - Keka HR & Payroll
  - zoho_people - Zoho People Plus
  - greythr     - GreytHR

All fetch payroll data → Tally salary vouchers.
Tier-gated: integration_keka, integration_zoho_people, integration_greythr
"""

import os
import json
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# KEKA HR
# ============================================================================

class KekaHR:
    """
    Keka HR & Payroll API client.

    Setup:
      1. Register at https://www.keka.com
      2. Get API key (Settings > API & Integrations)
      3. Set env: KEKA_API_KEY, KEKA_DOMAIN (company subdomain)
    """

    BASE_URL = "https://{domain}.keka.com/api/v1"

    def __init__(self):
        self.api_key = os.environ.get("KEKA_API_KEY")
        self.domain = os.environ.get("KEKA_DOMAIN", "api")

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.domain)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "domain": self.domain,
            "setup_instructions": (
                "1. Register at https://www.keka.com\n"
                "2. Settings > API & Integrations > Generate key\n"
                "3. Set env: KEKA_API_KEY, KEKA_DOMAIN (company subdomain)"
            ),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"}

    def _base_url(self) -> str:
        return self.BASE_URL.format(domain=self.domain)

    def list_employees(self) -> List[dict]:
        if not self.configured:
            return []
        url = f"{self._base_url()}/employees"
        try:
            r = requests.get(url, headers=self._headers(), timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Keka list_employees failed: %s", exc)
            return []

    def get_payroll(self, pay_period: str = None) -> List[dict]:
        """Fetch payroll for a given pay period (YYYY-MM)."""

        if not self.configured:
            return []
        period = pay_period or date.today().strftime("%Y-%m")
        url = f"{self._base_url()}/payroll/runs"
        params = {"period": period}
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Keka get_payroll failed: %s", exc)
            return []

    def sync_to_tally(self, pay_period: str = None,
                      write_to_tally: bool = False) -> Dict:
        """Sync Keka payroll to Tally salary payment vouchers."""

        payroll = self.get_payroll(pay_period)
        if not payroll:
            return {"synced": 0, "message": "No Keka payroll data"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for p in payroll:
            emp_name = p.get("employee_name", "")
            emp_id = p.get("employee_id", "")
            net_pay = float(p.get("net_pay", 0) or 0)
            vdate = (p.get("pay_date") or date.today().strftime("%Y-%m-%d"))[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"SAL-{pay_period}-{emp_id}",
                voucher_date=vdate,
                party_name=emp_name[:50],
                amount=net_pay,
                bank_ledger="Salary Payable",
                narration=f"Salary {pay_period} - {emp_name} via Keka",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_payroll": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# ZOHO PEOPLE PLUS
# ============================================================================

class ZohoPeople:
    """
    Zoho People Plus (Payroll) API client.

    Setup:
      1. Register at https://peopleplus.zoho.in
      2. Get OAuth client_id, client_secret, refresh_token
      3. Set env:
         ZOHO_PEOPLE_CLIENT_ID, ZOHO_PEOPLE_CLIENT_SECRET,
         ZOHO_PEOPLE_REFRESH_TOKEN, ZOHO_PEOPLE_DC=in
    """

    DC_BASE = {
        "in": "https://peopleplus.zoho.in",
        "com": "https://peopleplus.zoho.com",
    }

    def __init__(self):
        self.client_id = os.environ.get("ZOHO_PEOPLE_CLIENT_ID")
        self.client_secret = os.environ.get("ZOHO_PEOPLE_CLIENT_SECRET")
        self.refresh_token = os.environ.get("ZOHO_PEOPLE_REFRESH_TOKEN")
        self.dc = os.environ.get("ZOHO_PEOPLE_DC", "in")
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
                "1. Register at https://peopleplus.zoho.in\n"
                "2. Get OAuth credentials\n"
                "3. Set env: ZOHO_PEOPLE_CLIENT_ID, ZOHO_PEOPLE_CLIENT_SECRET, "
                "ZOHO_PEOPLE_REFRESH_TOKEN, ZOHO_PEOPLE_DC=in"
            ),
        }

    def _refresh_access_token(self) -> str:
        if self._access_token and self._token_expiry:
            if datetime.utcnow() < self._token_expiry:
                return self._access_token

        accounts_url = "https://accounts.zoho.in" if self.dc == "in" else "https://accounts.zoho.com"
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
            d = r.json()
            self._access_token = d["access_token"]
            self._token_expiry = datetime.utcnow() + timedelta(seconds=d.get("expires_in", 3600) - 60)
            return self._access_token
        except requests.RequestException as exc:
            raise RuntimeError(f"Zoho People auth failed: {exc}") from exc

    def _headers(self) -> dict:
        return {"Authorization": f"Zoho-oauthtoken {self._refresh_access_token()}"}

    def _base_url(self) -> str:
        return self.DC_BASE.get(self.dc, self.DC_BASE["in"])

    def get_payroll(self, pay_period: str = None) -> List[dict]:
        if not self.configured:
            return []
        period = pay_period or date.today().strftime("%Y-%m")
        url = f"{self._base_url()}/payroll/v1/runs"
        params = {"period": period}
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Zoho People get_payroll failed: %s", exc)
            return []

    def sync_to_tally(self, pay_period: str = None,
                      write_to_tally: bool = False) -> Dict:
        payroll = self.get_payroll(pay_period)
        if not payroll:
            return {"synced": 0, "message": "No Zoho People payroll"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for p in payroll:
            emp_name = p.get("employee_name", "")
            emp_id = p.get("employee_id", "")
            net_pay = float(p.get("net_pay", 0) or 0)
            vdate = (p.get("pay_date") or date.today().strftime("%Y-%m-%d"))[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"SAL-{pay_period}-{emp_id}",
                voucher_date=vdate,
                party_name=emp_name[:50],
                amount=net_pay,
                bank_ledger="Salary Payable",
                narration=f"Salary {pay_period} - {emp_name} via Zoho People",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_payroll": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# GREYTHR
# ============================================================================

class GreytHR:
    """
    GreytHR API client.

    Setup:
      1. Register at https://www.greythr.com
      2. Get API key (Settings > API > Generate)
      3. Set env: GREYTHR_API_KEY, GREYTHR_SUBDOMAIN
    """

    BASE_URL = "https://{subdomain}.greythr.com/api/v1"

    def __init__(self):
        self.api_key = os.environ.get("GREYTHR_API_KEY")
        self.subdomain = os.environ.get("GREYTHR_SUBDOMAIN", "api")

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.subdomain)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "subdomain": self.subdomain,
            "setup_instructions": (
                "1. Register at https://www.greythr.com\n"
                "2. Settings > API > Generate API key\n"
                "3. Set env: GREYTHR_API_KEY, GREYTHR_SUBDOMAIN"
            ),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"}

    def _base_url(self) -> str:
        return self.BASE_URL.format(subdomain=self.subdomain)

    def get_payroll(self, pay_period: str = None) -> List[dict]:
        if not self.configured:
            return []
        period = pay_period or date.today().strftime("%Y-%m")
        url = f"{self._base_url()}/payroll/runs"
        params = {"period": period}
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("GreytHR get_payroll failed: %s", exc)
            return []

    def sync_to_tally(self, pay_period: str = None,
                      write_to_tally: bool = False) -> Dict:
        payroll = self.get_payroll(pay_period)
        if not payroll:
            return {"synced": 0, "message": "No GreytHR payroll"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for p in payroll:
            emp_name = p.get("employee_name", "")
            emp_id = p.get("employee_id", "")
            net_pay = float(p.get("net_pay", 0) or 0)
            vdate = (p.get("pay_date") or date.today().strftime("%Y-%m-%d"))[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"SAL-{pay_period}-{emp_id}",
                voucher_date=vdate,
                party_name=emp_name[:50],
                amount=net_pay,
                bank_ledger="Salary Payable",
                narration=f"Salary {pay_period} - {emp_name} via GreytHR",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_payroll": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# Registry
# ============================================================================

HR_CLIENTS = {
    "keka": KekaHR,
    "zoho_people": ZohoPeople,
    "greythr": GreytHR,
}


def get_hr_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in HR_CLIENTS.items()
    }
