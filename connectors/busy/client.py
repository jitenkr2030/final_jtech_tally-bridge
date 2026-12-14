"""
JTech Tally Bridge - Busy Accounting Connector

ENVIRONMENT VARIABLES:
- BUSY_API_KEY: Busy API key
- BUSY_COMPANY: Company code in Busy
- BUSY_API_URL: API base URL

SETUP:
1. Enable API in Busy Accounting
2. Generate API key from Busy > Utilities > API Settings
3. Set env vars

Tier: Enterprise (busy_connector)
"""

import os, requests
from typing import List, Dict
from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector
from config.logging_config import get_logger
log = get_logger(__name__)


@register_connector
class BusyConnector(AccountingConnector):
    _type_code = "busy"

    @property
    def name(self): return "Busy Accounting"
    @property
    def connector_type(self): return "busy"

    def _api_url(self):
        return os.environ.get("BUSY_API_URL", "http://localhost:8484/api")

    def is_configured(self) -> bool:
        return bool(os.environ.get("BUSY_API_KEY"))

    def get_config_status(self) -> Dict:
        return {"name": self.name, "configured": self.is_configured(),
                "has_api_key": bool(os.environ.get("BUSY_API_KEY")),
                "company": os.environ.get("BUSY_COMPANY", ""),
                "setup": "Enable API in Busy > Utilities > API Settings"}

    def _headers(self):
        return {"Authorization": f"Bearer {os.environ.get('BUSY_API_KEY')}",
                "Content-Type": "application/json"}

    def test_connection(self) -> Dict:
        if not self.is_configured():
            return {"connected": False, "error": "Not configured"}
        try:
            r = requests.get(f"{self._api_url()}/status", headers=self._headers(), timeout=10)
            return {"connected": r.status_code == 200}
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        r = requests.get(f"{self._api_url()}/companies", headers=self._headers(), timeout=30)
        return [CompanyInfo(name=c.get("name",""), currency="INR") for c in r.json().get("companies",[])]

    def read_ledgers(self, company_id: str) -> List[LedgerInfo]:
        r = requests.get(f"{self._api_url()}/ledgers", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return [LedgerInfo(name=l.get("name",""), parent_group=l.get("group",""),
                opening_balance=float(l.get("opening",0)), closing_balance=float(l.get("closing",0)))
                for l in r.json().get("ledgers",[])]

    def read_groups(self, company_id: str) -> List[Dict]:
        r = requests.get(f"{self._api_url()}/groups", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return r.json().get("groups",[])

    def read_vouchers(self, company_id, date_from, date_to, voucher_type=None) -> List[VoucherInfo]:
        params = {"company": company_id, "from": date_from, "to": date_to}
        if voucher_type: params["type"] = voucher_type
        r = requests.get(f"{self._api_url()}/vouchers", headers=self._headers(),
                         params=params, timeout=60)
        return [VoucherInfo(voucher_type=v.get("type",""), voucher_number=v.get("number",""),
                voucher_date=v.get("date","").replace("-",""), party=v.get("party",""),
                amount=float(v.get("amount",0))) for v in r.json().get("vouchers",[])]

    def write_voucher(self, company_id, voucher) -> Dict:
        r = requests.post(f"{self._api_url()}/vouchers", headers=self._headers(),
                         json={"company": company_id, "type": voucher.voucher_type,
                               "number": voucher.voucher_number, "date": voucher.voucher_date,
                               "party": voucher.party, "amount": voucher.amount}, timeout=30)
        data = r.json()
        return {"success": data.get("success", False), "result": data}

    def read_stock_items(self, company_id) -> List[Dict]:
        r = requests.get(f"{self._api_url()}/stockitems", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return r.json().get("items",[])

    def read_voucher_types(self, company_id) -> List[Dict]:
        return [{"name":"Sales"},{"name":"Purchase"},{"name":"Receipt"},{"name":"Payment"},{"name":"Journal"}]
