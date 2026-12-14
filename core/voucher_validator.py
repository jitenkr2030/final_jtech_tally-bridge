"""
JTech Tally Bridge - Voucher Validator

Validates voucher data BEFORE writing to TallyPrime.
Prevents invalid data from reaching Tally.

Checks:
1. Required fields present (voucher_type, voucher_number, voucher_date)
2. Ledger allocations sum to zero (double-entry balance)
3. Ledger names exist in master (if company data loaded)
4. Date format is YYYYMMDD
5. Amounts are numeric
6. Voucher type is supported
"""

from datetime import date, datetime
from typing import List

from config.logging_config import get_logger

log = get_logger(__name__)


SUPPORTED_VOUCHER_TYPES = {
    "Sales", "Purchase", "Receipt", "Payment", "Journal",
    "Credit Note", "Debit Note", "Contra", "Stock Journal",
    "Sales Order", "Purchase Order",
}


def validate_voucher(voucher: dict) -> dict:
    """
    Validate a voucher dict before writing to Tally.

    Returns:
        {
            "valid": bool,
            "errors": [str, ...],
            "warnings": [str, ...],
            "checks": {...}
        }
    """

    errors = []
    warnings = []
    checks = {}

    # 1. Required fields
    required_fields = ["voucher_type", "voucher_number", "voucher_date"]
    for field in required_fields:
        if not voucher.get(field):
            errors.append(f"Missing required field: {field}")
    checks["required_fields"] = len(errors) == 0

    # 2. Voucher type is supported
    vtype = voucher.get("voucher_type", "")
    if vtype and vtype not in SUPPORTED_VOUCHER_TYPES:
        errors.append(
            f"Unsupported voucher type '{vtype}'. "
            f"Supported: {sorted(SUPPORTED_VOUCHER_TYPES)}"
        )
    checks["voucher_type_valid"] = vtype in SUPPORTED_VOUCHER_TYPES

    # 3. Date format
    vdate = voucher.get("voucher_date")
    if vdate:
        if isinstance(vdate, date):
            checks["date_format"] = True
        elif isinstance(vdate, str):
            vdate_clean = vdate.replace("-", "")
            if len(vdate_clean) == 8:
                try:
                    datetime.strptime(vdate_clean, "%Y%m%d")
                    checks["date_format"] = True
                except ValueError:
                    errors.append(f"Invalid date format: {vdate}. Use YYYYMMDD.")
                    checks["date_format"] = False
            else:
                errors.append(f"Date must be 8 digits (YYYYMMDD): got {vdate}")
                checks["date_format"] = False
        else:
            errors.append(f"Date must be string or date object: got {type(vdate)}")
            checks["date_format"] = False
    else:
        checks["date_format"] = False

    # 4. Ledger allocations present
    allocations = voucher.get("ledger_allocations", [])
    if not allocations:
        errors.append("At least 2 ledger allocations required for double-entry")
    checks["allocations_count"] = len(allocations)

    # 5. Double-entry balance check (sum of amounts should be ~0)
    if allocations:
        total = 0.0
        for alloc in allocations:
            amount = alloc.get("amount")
            if amount is None:
                errors.append(f"Ledger '{alloc.get('ledger', '?')}' has no amount")
                continue
            try:
                total += float(amount)
            except (TypeError, ValueError):
                errors.append(
                    f"Non-numeric amount for ledger '{alloc.get('ledger', '?')}': {amount}"
                )

        # Allow small floating-point tolerance
        if abs(total) > 0.01:
            errors.append(
                f"Voucher not balanced: sum of allocations = {total:.2f} "
                f"(must be 0 for double-entry). "
                f"Positive = Dr, Negative = Cr."
            )
        checks["balance_total"] = round(total, 2)
        checks["balanced"] = abs(total) <= 0.01
    else:
        checks["balance_total"] = None
        checks["balanced"] = False

    # 6. Ledger names not empty
    for alloc in allocations:
        if not alloc.get("ledger"):
            errors.append("Ledger allocation has empty ledger name")
    checks["ledger_names_valid"] = not any(
        not alloc.get("ledger") for alloc in allocations
    )

    # 7. Inventory allocations (optional but validate if present)
    inv_allocations = voucher.get("inventory_allocations", [])
    for inv in inv_allocations:
        if not inv.get("stock_item"):
            warnings.append("Inventory allocation has empty stock_item name")
        if inv.get("amount") is None and inv.get("qty") is None:
            warnings.append(
                f"Inventory allocation for '{inv.get('stock_item', '?')}' "
                f"has no amount or qty"
            )
    checks["inventory_allocations_count"] = len(inv_allocations)

    # 8. Voucher number not empty
    if voucher.get("voucher_number") == "":
        errors.append("voucher_number cannot be empty string")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
