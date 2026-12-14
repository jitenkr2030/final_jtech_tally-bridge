"""TallyPrime connector — wraps existing core modules."""
from connectors.base import (AccountingConnector, CompanyInfo, LedgerInfo,
                             VoucherInfo, register_connector)
from config.logging_config import get_logger
from typing import List, Dict
import os

log = get_logger(__name__)


@register_connector
class TallyConnector(AccountingConnector):
    """TallyPrime connector — uses existing HTTP/XML API."""

    _type_code = "tally"

    @property
    def name(self): return "TallyPrime"
    @property
    def connector_type(self): return "tally"

    def is_configured(self) -> bool:
        return bool(os.environ.get("TALLY_HOST") or os.environ.get("TALLY_PROFILE"))

    def get_config_status(self) -> Dict:
        return {
            "name": self.name,
            "configured": self.is_configured(),
            "host": os.environ.get("TALLY_HOST", "auto"),
            "port": os.environ.get("TALLY_PORT", "9000"),
        }

    def test_connection(self) -> Dict:
        from core.connection_manager import test_connection
        try:
            return test_connection()
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    def discover_companies(self) -> List[CompanyInfo]:
        from modules.company_reader import read_companies
        result = read_companies()
        return [
            CompanyInfo(
                name=c["name"],
                reserved_name=c.get("reserved_name", ""),
                starting_from=c.get("starting_from", ""),
                books_from=c.get("books_from", ""),
            )
            for c in result["companies"]
        ]

    def read_ledgers(self, company_id: str) -> List[LedgerInfo]:
        from modules.ledger_reader import extract_ledgers
        from core.tally_request import send_company_request, parse_tally_response
        from modules.ledger_reader import _build_request
        from core.incremental_sync import master_altered_since
        response, company = send_company_request(_build_request(master_altered_since()))
        root, _ = parse_tally_response(response)
        ledgers = extract_ledgers(root)
        return [
            LedgerInfo(
                name=l["name"],
                parent_group=l.get("group", ""),
                opening_balance=l.get("opening_balance_amount", 0),
                closing_balance=l.get("closing_balance_amount", 0),
            )
            for l in ledgers
        ]

    def read_groups(self, company_id: str) -> List[Dict]:
        from modules.group_reader import extract_groups, _build_request
        from core.tally_request import send_company_request, parse_tally_response
        response, _ = send_company_request(_build_request(None))
        root, _ = parse_tally_response(response)
        return extract_groups(root)

    def read_vouchers(self, company_id: str, date_from: str,
                      date_to: str, voucher_type: str = None) -> List[VoucherInfo]:
        from datetime import date as _date
        from modules.transactions.voucher_reader import read_vouchers
        df = _date.fromisoformat(date_from) if isinstance(date_from, str) and "-" in date_from else _date.today()
        dt = _date.fromisoformat(date_to) if isinstance(date_to, str) and "-" in date_to else _date.today()
        vouchers = read_vouchers(df, dt, voucher_type=voucher_type, persist=False)
        return [
            VoucherInfo(
                voucher_type=v["voucher_type"],
                voucher_number=v.get("voucher_number", ""),
                voucher_date=v.get("voucher_date", ""),
                party=v.get("party", ""),
                narration=v.get("narration", ""),
                amount=v.get("amount", 0),
                party_gstin=v.get("party_gstin", ""),
                ledger_allocations=v.get("ledger_allocations", []),
                inventory_allocations=v.get("inventory_allocations", []),
            )
            for v in vouchers
        ]

    def write_voucher(self, company_id: str, voucher: VoucherInfo) -> Dict:
        from core.tally_writer import create_voucher
        v = {
            "voucher_type": voucher.voucher_type,
            "voucher_number": voucher.voucher_number,
            "voucher_date": voucher.voucher_date,
            "party": voucher.party,
            "narration": voucher.narration,
            "amount": voucher.amount,
            "ledger_allocations": voucher.ledger_allocations,
            "inventory_allocations": voucher.inventory_allocations,
        }
        return create_voucher(v, dry_run=False, confirm=True)

    def read_stock_items(self, company_id: str) -> List[Dict]:
        from modules.stock_item_reader import extract_stock_items, _build_request
        from core.tally_request import send_company_request, parse_tally_response
        response, _ = send_company_request(_build_request(None))
        root, _ = parse_tally_response(response)
        return extract_stock_items(root)

    def read_voucher_types(self, company_id: str) -> List[Dict]:
        from modules.voucher_type_reader import extract_voucher_types, _build_request
        from core.tally_request import send_company_request, parse_tally_response
        response, _ = send_company_request(_build_request(None))
        root, _ = parse_tally_response(response)
        return extract_voucher_types(root)
