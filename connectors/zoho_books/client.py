"""
JTech Tally Bridge - Zoho Books Connector

Connects to Zoho Books API to read/write accounting data.

ENVIRONMENT VARIABLES:
- ZOHO_CLIENT_ID: Zoho API client ID
- ZOHO_CLIENT_SECRET: Zoho API client secret
- ZOHO_REFRESH_TOKEN: OAuth refresh token
- ZOHO_ORGANIZATION_ID: Zoho Books organization ID
- ZOHO_DC: Data center (com/in/eu) default: com

SETUP:
1. Go to https://api-console.zoho.com
2. Create a Self-Client or Server-based app
3. Get client_id, client_secret
4. Generate grant token → refresh token
5. Set env vars

API: https://www.zohoapis.com/books/v3/

Tier: Enterprise (zoho_books_connector)
"""

import os
import requests
from datetime import datetime, timedelta
from typing import List, Dict

from connectors.base import (
    AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo,
    register_connector,
)
from config.logging_config import get_logger

log = get_logger(__name__)

DC_URLS = {
    "com": "https://www.zohoapis.com",
    "in": "https://www.zohoapis.in",
    "eu": "https://www.zohoapis.eu",
}


@register_connector
class ZohoBooksConnector(AccountingConnector):
    """Zoho Books API connector."""

    _type_code = "zoho"

    @property
    def name(self): return "Zoho Books"
    @property
    def connector_type(self): return "zoho"

    def _get_base_url(self):
        dc = os.environ.get("ZOHO_DC", "com")
        return DC_URLS.get(dc, DC_URLS["com"])

    def is_configured(self) -> bool:
        return bool(
            os.environ.get("ZOHO_CLIENT_ID") and
            os.environ.get("ZOHO_CLIENT_SECRET") and
            os.environ.get("ZOHO_REFRESH_TOKEN") and
            os.environ.get("ZOHO_ORGANIZATION_ID")
        )

    def get_config_status(self) -> Dict:
        return {
            "name": self.name,
            "configured": self.is_configured(),
            "dc": os.environ.get("ZOHO_DC", "com"),
            "has_client_id": bool(os.environ.get("ZOHO_CLIENT_ID")),
            "has_refresh_token": bool(os.environ.get("ZOHO_REFRESH_TOKEN")),
            "has_org_id": bool(os.environ.get("ZOHO_ORGANIZATION_ID")),
            "setup": "Register at https://api-console.zoho.com",
        }

    _token = None
    _token_expiry = None

    def _get_token(self) -> str:
        """Get OAuth access token (refresh automatically)."""

        if self._token and self._token_expiry:
            if datetime.utcnow() < self._token_expiry:
                return self._token

        url = f"{self._get_base_url()}/oauth/v2/token"
        body = {
            "refresh_token": os.environ["ZOHO_REFRESH_TOKEN"],
            "client_id": os.environ["ZOHO_CLIENT_ID"],
            "client_secret": os.environ["ZOHO_CLIENT_SECRET"],
            "grant_type": "refresh_token",
        }
        r = requests.post(url, data=body, timeout=30)
        r.raise_for_status()
        data = r.json()
        self._token = data["access_token"]
        self._token_expiry = datetime.utcnow() + timedelta(seconds=data.get("expires_in", 3600) - 60)
        return self._token

    def _api_get(self, endpoint, params=None):
        url = f"{self._get_base_url()}/books/v3/{endpoint}"
        headers = {"Authorization": f"Zoho-oauthtoken {self._get_token()}"}
        p = {"organization_id": os.environ["ZOHO_ORGANIZATION_ID"]}
        if params:
            p.update(params)
        r = requests.get(url, headers=headers, params=p, timeout=30)
        r.raise_for_status()
        return r.json()

    def _api_post(self, endpoint, data):
        url = f"{self._get_base_url()}/books/v3/{endpoint}"
        headers = {"Authorization": f"Zoho-oauthtoken {self._get_token()}"}
        params = {"organization_id": os.environ["ZOHO_ORGANIZATION_ID"]}
        r = requests.post(url, headers=headers, params=params, json=data, timeout=30)
        r.raise_for_status()
        return r.json()

    def test_connection(self) -> Dict:
        if not self.is_configured():
            return {"connected": False, "error": "Not configured"}
        try:
            data = self._api_get("organizations")
            org = data.get("organizations", [{}])[0]
            return {"connected": True, "name": org.get("name", "?")}
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        data = self._api_get("organizations")
        return [
            CompanyInfo(
                name=o.get("name", ""),
                currency=o.get("currency_code", "INR"),
                gstin=o.get("gstin", ""),
                fiscal_year=o.get("fy_start", ""),
            )
            for o in data.get("organizations", [])
        ]

    def read_ledgers(self, company_id: str) -> List[LedgerInfo]:
        data = self._api_get("chartofaccounts")
        return [
            LedgerInfo(
                name=a.get("account_name", ""),
                parent_group=a.get("account_type", ""),
                opening_balance=float(a.get("opening_balance", 0)),
                closing_balance=float(a.get("balance", 0)),
            )
            for a in data.get("chartofaccounts", [])
        ]

    def read_groups(self, company_id: str) -> List[Dict]:
        data = self._api_get("chartofaccounts", {"filter": "group"})
        return data.get("chartofaccounts", [])

    def read_vouchers(self, company_id: str, date_from: str,
                      date_to: str, voucher_type: str = None) -> List[VoucherInfo]:
        endpoint = "invoices" if voucher_type == "Sales" else "bills" if voucher_type == "Purchase" else "invoices"
        params = {"date_start": date_from, "date_end": date_to}
        data = self._api_get(endpoint, params)
        items = data.get(endpoint, [])
        return [
            VoucherInfo(
                voucher_type="Sales" if endpoint == "invoices" else "Purchase",
                voucher_number=i.get("invoice_number", i.get("bill_number", "")),
                voucher_date=i.get("date", "").replace("-", ""),
                party=i.get("customer_name", i.get("vendor_name", "")),
                amount=float(i.get("total", 0)),
            )
            for i in items
        ]

    def write_voucher(self, company_id: str, voucher: VoucherInfo) -> Dict:
        if voucher.voucher_type == "Sales":
            data = {"customer_name": voucher.party, "date": voucher.voucher_date,
                    "line_items": [{"name": "Item", "rate": voucher.amount}]}
            result = self._api_post("invoices", data)
        else:
            data = {"vendor_name": voucher.party, "date": voucher.voucher_date,
                    "line_items": [{"name": "Item", "rate": voucher.amount}]}
            result = self._api_post("bills", data)
        return {"success": result.get("code") == 0, "result": result}

    def read_stock_items(self, company_id: str) -> List[Dict]:
        data = self._api_get("items")
        return data.get("items", [])

    def read_voucher_types(self, company_id: str) -> List[Dict]:
        return [{"name": "Invoice"}, {"name": "Bill"}, {"name": "Payment"},
                {"name": "Receipt"}, {"name": "Journal"}]
