"""
JTech Tally Bridge - SAP Business One Connector

ENVIRONMENT VARIABLES:
- SAP_SERVER: SAP B1 server URL
- SAP_COMPANY: Company DB name
- SAP_USERNAME: SAP username
- SAP_PASSWORD: SAP password

SETUP:
1. Enable Service Layer in SAP B1
2. Get server URL, company DB, credentials
3. Set env vars

API: https://<server>:50000/b1s/v1/

Tier: Enterprise (sap_b1_connector)
"""

import os, requests
from typing import List, Dict
from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector
from config.logging_config import get_logger
log = get_logger(__name__)

@register_connector
class SAPB1Connector(AccountingConnector):
    _type_code = "sap_b1"

    @property
    def name(self): return "SAP Business One"
    @property
    def connector_type(self): return "sap_b1"

    def is_configured(self) -> bool:
        return bool(os.environ.get("SAP_SERVER") and os.environ.get("SAP_USERNAME"))

    def get_config_status(self) -> Dict:
        return {"name": self.name, "configured": self.is_configured(),
                "server": os.environ.get("SAP_SERVER",""),
                "company": os.environ.get("SAP_COMPANY",""),
                "setup": "Enable Service Layer in SAP B1 Administration"}

    _session = None

    def _login(self):
        url = f"{os.environ['SAP_SERVER']}/b1s/v1/Login"
        body = {"CompanyDB": os.environ["SAP_COMPANY"],
                "UserName": os.environ["SAP_USERNAME"],
                "Password": os.environ["SAP_PASSWORD"]}
        r = requests.post(url, json=body, timeout=30, verify=False)
        self._session = requests.Session()
        self._session.cookies.update(r.cookies)

    def _get(self, endpoint):
        if not self._session: self._login()
        url = f"{os.environ['SAP_SERVER']}/b1s/v1/{endpoint}"
        r = self._session.get(url, timeout=30, verify=False)
        return r.json()

    def test_connection(self) -> Dict:
        if not self.is_configured(): return {"connected": False, "error": "Not configured"}
        try: self._login(); return {"connected": True}
        except Exception as exc: return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        return [CompanyInfo(name=os.environ.get("SAP_COMPANY","SAP Company"))]

    def read_ledgers(self, company_id) -> List[LedgerInfo]:
        data = self._get("ChartOfAccounts?$select=Code,Name,AccountType,Balance")
        return [LedgerInfo(name=a.get("Name",""), parent_group=a.get("AccountType",""),
                closing_balance=float(a.get("Balance",0))) for a in data.get("value",[])]

    def read_groups(self, company_id) -> List[Dict]:
        data = self._get("AccountGroups?$select=Code,Name")
        return data.get("value",[])

    def read_vouchers(self, company_id, date_from, date_to, voucher_type=None) -> List[VoucherInfo]:
        f = f"DocDate ge '{date_from[:4]}-{date_from[4:6]}-{date_from[6:8]}' and DocDate le '{date_to[:4]}-{date_to[4:6]}-{date_to[6:8]}'"
        data = self._get(f"JournalEntries?$filter={f}&$select=ReferenceNumber,DocDate,Memo,TransactionType")
        return [VoucherInfo(voucher_type="Journal", voucher_number=v.get("ReferenceNumber",""),
                voucher_date=v.get("DocDate","").replace("-",""), narration=v.get("Memo",""))
                for v in data.get("value",[])]

    def write_voucher(self, company_id, voucher) -> Dict:
        if not self._session: self._login()
        url = f"{os.environ['SAP_SERVER']}/b1s/v1/JournalEntries"
        body = {"ReferenceNumber": voucher.voucher_number, "DocDate": voucher.voucher_date[:4]+"-"+voucher.voucher_date[4:6]+"-"+voucher.voucher_date[6:8],
                "Memo": voucher.narration, "JournalEntries_Lines": []}
        for a in voucher.ledger_allocations:
            body["JournalEntries_Lines"].append({"AccountCode": a.get("ledger",""), "Debit": a.get("amount",0) if a.get("amount",0)>0 else 0,
                                                  "Credit": abs(a.get("amount",0)) if a.get("amount",0)<0 else 0})
        r = self._session.post(url, json=body, timeout=30, verify=False)
        return {"success": r.status_code == 201}

    def read_stock_items(self, company_id) -> List[Dict]:
        data = self._get("Items?$select=ItemCode,ItemName,QuantityOnStock")
        return data.get("value",[])

    def read_voucher_types(self, company_id) -> List[Dict]:
        return [{"name":"Invoice"},{"name":"PurchaseInvoice"},{"name":"Payment"},{"name":"Journal"}]
