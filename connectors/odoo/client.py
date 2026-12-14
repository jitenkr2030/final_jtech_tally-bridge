"""
JTech Tally Bridge - Odoo Connector

ENVIRONMENT VARIABLES:
- ODOO_URL: Odoo server URL
- ODOO_DB: Database name
- ODOO_USERNAME: Login username
- ODOO_PASSWORD: Login password

SETUP:
1. Ensure Odoo is running with XML-RPC enabled
2. Set env vars

API: XML-RPC (jsonrpc)

Tier: Enterprise (odoo_connector)
"""

import os, json, requests
from typing import List, Dict
from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector
from config.logging_config import get_logger
log = get_logger(__name__)

@register_connector
class OdooConnector(AccountingConnector):
    _type_code = "odoo"

    @property
    def name(self): return "Odoo"
    @property
    def connector_type(self): return "odoo"

    def is_configured(self) -> bool:
        return bool(os.environ.get("ODOO_URL") and os.environ.get("ODOO_DB"))

    def get_config_status(self) -> Dict:
        return {"name": self.name, "configured": self.is_configured(),
                "url": os.environ.get("ODOO_URL",""), "db": os.environ.get("ODOO_DB",""),
                "setup": "Set ODOO_URL, ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD"}

    _uid = None

    def _authenticate(self):
        url = os.environ["ODOO_URL"]
        db = os.environ["ODOO_DB"]
        data = {"jsonrpc": "2.0", "method": "call", "params": {
            "db": db, "login": os.environ["ODOO_USERNAME"],
            "password": os.environ["ODOO_PASSWORD"]}}
        r = requests.post(f"{url}/web/session/authenticate", json=data, timeout=30)
        self._uid = r.json().get("result", {}).get("uid")

    def _execute(self, model, method, args=None, kwargs=None):
        if not self._uid: self._authenticate()
        url = os.environ["ODOO_URL"]
        data = {"jsonrpc": "2.0", "method": "call", "params": {
            "model": model, "method": method,
            "args": args or [], "kwargs": kwargs or {}}}
        r = requests.post(f"{url}/web/dataset/call_kw", json=data, timeout=60)
        return r.json().get("result")

    def test_connection(self) -> Dict:
        if not self.is_configured(): return {"connected": False, "error": "Not configured"}
        try: self._authenticate(); return {"connected": bool(self._uid)}
        except Exception as exc: return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        companies = self._execute("res.company", "search_read", [[]], {"fields": ["name","currency_id"]})
        return [CompanyInfo(name=c["name"], currency=c.get("currency_id",["INR"])[1] if isinstance(c.get("currency_id"),list) else "INR") for c in companies]

    def read_ledgers(self, company_id) -> List[LedgerInfo]:
        ledgers = self._execute("account.account", "search_read", [[]], {"fields": ["name","code","user_type_id","balance"]})
        return [LedgerInfo(name=f"{l['code']} - {l['name']}", closing_balance=float(l.get("balance",0))) for l in ledgers]

    def read_groups(self, company_id) -> List[Dict]:
        return self._execute("account.group", "search_read", [[]], {"fields": ["name","code"]}) or []

    def read_vouchers(self, company_id, date_from, date_to, voucher_type=None) -> List[VoucherInfo]:
        domain = [("date",">=",f"{date_from[:4]}-{date_from[4:6]}-{date_from[6:8]}"),("date","<=",f"{date_to[:4]}-{date_to[4:6]}-{date_to[6:8]}")]
        moves = self._execute("account.move", "search_read", [domain], {"fields": ["name","date","amount","ref"]})
        return [VoucherInfo(voucher_type="Journal", voucher_number=m.get("name",""), voucher_date=m.get("date","").replace("-",""),
                narration=m.get("ref",""), amount=float(m.get("amount",0))) for m in moves]

    def write_voucher(self, company_id, voucher) -> Dict:
        vals = {"name": voucher.voucher_number, "date": f"{voucher.voucher_date[:4]}-{voucher.voucher_date[4:6]}-{voucher.voucher_date[6:8]}",
                "ref": voucher.narration, "type": "general"}
        result = self._execute("account.move", "create", [vals])
        return {"success": bool(result), "id": result}

    def read_stock_items(self, company_id) -> List[Dict]:
        return self._execute("product.product", "search_read", [[]], {"fields": ["name","qty_available"]}) or []

    def read_voucher_types(self, company_id) -> List[Dict]:
        return [{"name":"Sales"},{"name":"Purchase"},{"name":"Receipt"},{"name":"Payment"},{"name":"Journal"}]
