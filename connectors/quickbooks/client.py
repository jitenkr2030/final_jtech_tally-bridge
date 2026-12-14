"""
JTech Tally Bridge - QuickBooks Online Connector

ENVIRONMENT VARIABLES:
- QB_CLIENT_ID: Intuit app client ID
- QB_CLIENT_SECRET: Intuit app client secret
- QB_REFRESH_TOKEN: OAuth refresh token
- QB_REALM_ID: Company realm ID
- QB_ENVIRONMENT: 'production' or 'sandbox'

SETUP:
1. Register app at https://developer.intuit.com
2. Get client_id, client_secret
3. OAuth flow → get refresh_token + realm_id
4. Set env vars

API: https://quickbooks.api.intuit.com/v3/company/

Tier: Enterprise (quickbooks_connector)
"""

import os, requests
from datetime import datetime, timedelta
from typing import List, Dict
from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector
from config.logging_config import get_logger
log = get_logger(__name__)

@register_connector
class QuickBooksConnector(AccountingConnector):
    _type_code = "quickbooks"

    @property
    def name(self): return "QuickBooks Online"
    @property
    def connector_type(self): return "quickbooks"

    def _base_url(self):
        env = os.environ.get("QB_ENVIRONMENT", "sandbox")
        if env == "production":
            return "https://quickbooks.api.intuit.com/v3/company"
        return "https://sandbox-quickbooks.api.intuit.com/v3/company"

    def is_configured(self) -> bool:
        return bool(os.environ.get("QB_CLIENT_ID") and os.environ.get("QB_REFRESH_TOKEN") and os.environ.get("QB_REALM_ID"))

    def get_config_status(self) -> Dict:
        return {"name": self.name, "configured": self.is_configured(),
                "environment": os.environ.get("QB_ENVIRONMENT","sandbox"),
                "realm_id": os.environ.get("QB_REALM_ID",""),
                "setup": "Register at https://developer.intuit.com"}

    _token = None
    _expiry = None

    def _get_token(self):
        if self._token and self._expiry and datetime.utcnow() < self._expiry:
            return self._token
        r = requests.post("https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer", data={
            "grant_type": "refresh_token", "refresh_token": os.environ["QB_REFRESH_TOKEN"]},
            auth=(os.environ["QB_CLIENT_ID"], os.environ["QB_CLIENT_SECRET"]), timeout=30)
        data = r.json()
        self._token = data["access_token"]
        self._expiry = datetime.utcnow() + timedelta(seconds=data.get("expires_in",3600)-60)
        return self._token

    def _api_get(self, endpoint):
        url = f"{self._base_url()}/{os.environ['QB_REALM_ID']}/{endpoint}"
        headers = {"Authorization": f"Bearer {self._get_token()}", "Accept": "application/json"}
        r = requests.get(url, headers=headers, timeout=30)
        return r.json()

    def test_connection(self) -> Dict:
        if not self.is_configured(): return {"connected": False, "error": "Not configured"}
        try:
            data = self._api_get("companyinfo/1")
            return {"connected": True, "name": data.get("CompanyInfo",{}).get("CompanyName","?")}
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        return [CompanyInfo(name="QuickBooks Company", currency="USD")]

    def read_ledgers(self, company_id) -> List[LedgerInfo]:
        data = self._api_get("query?query=select * from Account")
        return [LedgerInfo(name=a.get("Name",""), parent_group=a.get("AccountType",""),
                closing_balance=float(a.get("CurrentBalance",0))) for a in data.get("QueryResponse",{}).get("Account",[])]

    def read_groups(self, company_id) -> List[Dict]:
        return []

    def read_vouchers(self, company_id, date_from, date_to, voucher_type=None) -> List[VoucherInfo]:
        table = "Invoice" if voucher_type == "Sales" else "Bill" if voucher_type == "Purchase" else "Invoice"
        q = f"select * from {table} where TxnDate >= '{date_from[:4]}-{date_from[4:6]}-{date_from[6:8]}' and TxnDate <= '{date_to[:4]}-{date_to[4:6]}-{date_to[6:8]}'"
        data = self._api_get(f"query?query={q}")
        return [VoucherInfo(voucher_type="Sales" if table=="Invoice" else "Purchase",
                voucher_number=i.get("DocNumber",""), voucher_date=i.get("TxnDate","").replace("-",""),
                amount=float(i.get("TotalAmt",0))) for i in data.get("QueryResponse",{}).get(table,[])]

    def write_voucher(self, company_id, voucher) -> Dict:
        return {"success": False, "error": "QuickBooks write requires proper line item format"}

    def read_stock_items(self, company_id) -> List[Dict]:
        data = self._api_get("query?query=select * from Item where Active=true")
        return data.get("QueryResponse",{}).get("Item",[])

    def read_voucher_types(self, company_id) -> List[Dict]:
        return [{"name":"Invoice"},{"name":"Bill"},{"name":"Payment"},{"name":"JournalEntry"}]
