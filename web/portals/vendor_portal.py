"""
JTech Tally Bridge - Vendor portal (STUB)

Tier: Business
Feature flag: vendor_portal

IMPLEMENTATION STATUS: STUB
"""

from config.logging_config import get_logger

log = get_logger(__name__)


def get_vendor_statement(company_id: int, vendor_name: str) -> dict:
    return {"stub": True, "company_id": company_id, "vendor_name": vendor_name}


def submit_vendor_invoice(vendor_name: str, invoice_data: dict) -> dict:
    """Vendor uploads an invoice for approval."""
    return {"stub": True, "status": "pending_review"}
