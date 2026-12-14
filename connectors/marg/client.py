"""
JTech Tally Bridge - Marg ERP Connector

ENVIRONMENT VARIABLES:
- MARG_API_KEY: Marg API key
- MARG_COMPANY: Company code
- MARG_API_URL: API base URL

SETUP:
1. Enable API in Marg ERP > Utilities > API Configuration
2. Generate API key
3. Set env vars

Tier: Enterprise (marg_connector)
"""

import os, requests
from typing import List, Dict
from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector
from config.logging_config import get_logger
log = get_logger(__name__)


@register_connector
class MargConnector(AccountingConnector):
    _type_code = "marg"

    @property
    def name(self): return "Marg ERP"
    @property
    def connector_type(self): return "marg"

    def _api_url(self):
        return os.environ.get("MARG_API_URL", "http://localhost:8282/api")

    def is_configured(self) -> bool:
        return bool(os.environ.get("MARG_API_KEY"))

    def get_config_status(self) -> Dict:
        return {"name": self.name, "configured": self.is_configured(),
                "has_api_key": bool(os.environ.get("MARG_API_KEY")),
                "company": os.environ.get("MARG_COMPANY", ""),
                "setup": "Enable API in Marg > Utilities > API Configuration"}

    def _headers(self):
        return {"X-API-Key": os.environ.get("MARG_API_KEY",""), "Content-Type": "application/json"}

    def test_connection(self) -> Dict:
        if not self.is_configured(): return {"connected": False, "error": "Not configured"}
        try:
            r = requests.get(f"{self._api_url()}/ping", headers=self._headers(), timeout=10)
            return {"connected": r.status_code == 200}
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        r = requests.get(f"{self._api_url()}/companies", headers=self._headers(), timeout=30)
        return [CompanyInfo(name=c.get("name","")) for c in r.json().get("data",[])]

    def read_ledgers(self, company_id) -> List[LedgerInfo]:
        r = requests.get(f"{self._api_url()}/ledgers", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return [LedgerInfo(name=l.get("name",""), parent_group=l.get("group",""),
                opening_balance=float(l.get("opening",0)), closing_balance=float(l.get("closing",0)))
                for l in r.json().get("data",[])]

    def read_groups(self, company_id) -> List[Dict]:
        r = requests.get(f"{self._api_url()}/groups", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return r.json().get("data",[])

    def read_vouchers(self, company_id, date_from, date_to, voucher_type=None) -> List[VoucherInfo]:
        params = {"company": company_id, "from": date_from, "to": date_to}
        if voucher_type: params["type"] = voucher_type
        r = requests.get(f"{self._api_url()}/vouchers", headers=self._headers(), params=params, timeout=60)
        return [VoucherInfo(voucher_type=v.get("type",""), voucher_number=v.get("number",""),
                voucher_date=v.get("date","").replace("-",""), party=v.get("party",""),
                amount=float(v.get("amount",0))) for v in r.json().get("data",[])]

    def write_voucher(self, company_id, voucher) -> Dict:
        r = requests.post(f"{self._api_url()}/vouchers", headers=self._headers(),
                         json={"company": company_id, "type": voucher.voucher_type,
                               "number": voucher.voucher_number, "date": voucher.voucher_date,
                               "party": voucher.party, "amount": voucher.amount}, timeout=30)
        return {"success": r.status_code == 201, "result": r.json()}

    def read_stock_items(self, company_id) -> List[Dict]:
        r = requests.get(f"{self._api_url()}/items", headers=self._headers(),
                         params={"company": company_id}, timeout=30)
        return r.json().get("data",[])

    def read_voucher_types(self, company_id) -> List[Dict]:
        return [{"name":"Sale"},{"name":"Purchase"},{"name":"Receipt"},{"name":"Payment"},{"name":"Journal"}]
