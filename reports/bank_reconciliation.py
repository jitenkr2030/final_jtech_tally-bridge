"""
JTech Tally Bridge - Bank Reconciliation (full BRS)

Identifies bank ledger entries and their clearance status by parsing the
BANKALLOCATIONS block stored alongside each voucher (in the `source_xml`
column of the `vouchers` table).

Each BANKALLOCATIONS entry from TallyPrime carries:
  - BANKALLOCATIONS.ALLLEDGERENTRIES.LIST.BANKIDCHEQUENO     (cheque no / UTR)
  - ...TRANSACTIONDATE                                     (txn date YYYYMMDD)
  - ...CLEARANCEPERIOD                                     (clearance date YYYYMMDD)
  - ...VALUEDATE                                           (value date YYYYMMDD)
  - ...AMOUNT                                              (signed amount)

If the BANKALLOCATIONS block is missing for a voucher, the entry's
clearance_status falls back to "UNKNOWN" with a note.

Public API:
  - generate_bank_reconciliation(as_on=None) → full BRS report
  - extract_bank_allocations(voucher_xml)    → parse a single voucher XML
"""

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from core.company_context import get_current_company_id
from core.xml_parser import parse_xml, local_name, get_field, get_all_fields
from core.xml_sanitizer import sanitize_xml
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Bank ledger lookup
# ----------------------------------------------------------------------------

def _find_bank_ledgers(company_id) -> List[str]:
    """Return ledger names belonging to a bank group (or named like a bank)."""

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT name FROM ledgers
            WHERE company_id = ?
              AND (parent_group = 'Bank Accounts'
                   OR parent_group LIKE '%Bank%'
                   OR name LIKE '%Bank%')
            """,
            (company_id,),
        ).fetchall()
    return [r["name"] for r in rows]


# ----------------------------------------------------------------------------
# BANKALLOCATIONS extraction
# ----------------------------------------------------------------------------

def _clean_date(raw: Optional[str]) -> Optional[str]:
    """Normalise Tally date (YYYYMMDD) for display (YYYY-MM-DD or None)."""

    if not raw:
        return None
    s = str(raw).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s


def extract_bank_allocations(voucher_xml: str) -> List[Dict[str, Any]]:
    """
    Parse the BANKALLOCATIONS block from a single Tally voucher XML.

    Returns a list of allocation dicts:
        {
            "cheque_number": str|None,
            "transaction_date": str|None,    (YYYY-MM-DD)
            "clearance_date": str|None,      (YYYY-MM-DD)
            "value_date": str|None,          (YYYY-MM-DD)
            "amount": float,                 (signed)
            "status": "CLEARED"|"UNCLEARED"  (based on clearance_date presence)
        }

    Returns an empty list if the XML is None, unparseable, or has no
    BANKALLOCATIONS block.
    """

    if not voucher_xml:
        return []

    try:
        raw_bytes = (voucher_xml.encode("utf-8")
                     if isinstance(voucher_xml, str) else voucher_xml)
        clean, _ = sanitize_xml(raw_bytes)
        root = parse_xml(clean)
    except Exception as exc:
        log.debug("Failed to parse voucher XML for BANKALLOCATIONS: %s", exc)
        return []

    # Locate the BANKALLOCATIONS container. Tally wraps each bank entry inside
    # <BANKALLOCATIONS.LIST> (or <BANKALLOCATIONS.LIST> under
    # <LEDGERENTRIES.LIST>). We pick up every list-like descendant.
    allocations: List[Dict[str, Any]] = []

    for el in root.iter():
        if local_name(el.tag) != "BANKALLOCATIONS.LIST":
            continue

        cheque_no = get_field(el, "BANKIDCHEQUENO") or get_field(el, "CHEQUENO")
        txn_date = get_field(el, "TRANSACTIONDATE")
        clearance_date = get_field(el, "CLEARANCEPERIOD") or get_field(el, "CLEARANCEDATE")
        value_date = get_field(el, "VALUEDATE")
        amount_raw = get_field(el, "AMOUNT")

        try:
            amount = float(amount_raw or 0)
        except (TypeError, ValueError):
            amount = 0.0

        status = "CLEARED" if clearance_date else "UNCLEARED"
        allocations.append({
            "cheque_number": cheque_no,
            "transaction_date": _clean_date(txn_date),
            "clearance_date": _clean_date(clearance_date),
            "value_date": _clean_date(value_date),
            "amount": amount,
            "status": status,
        })

    return allocations


# ----------------------------------------------------------------------------
# Reconciliation report
# ----------------------------------------------------------------------------

def generate_bank_reconciliation(as_on: Optional[date] = None) -> Dict[str, Any]:
    """
    Produce a full Bank Reconciliation Statement (BRS) as of `as_on`.

    For every bank ledger entry, attempts to extract clearance status from
    the voucher's stored `source_xml` (BANKALLOCATIONS block).

    Output summary:
        - entries: per-voucher rows with clearance_status, cheque_number,
          clearance_date, value_date
        - reconciled_balance: sum of CLEARED entries only
        - uncleared_deposits: sum of uncleared credits
        - uncleared_payments: sum of uncleared debits
        - balance_as_per_books: closing + uncleared_deposits - uncleared_payments

    The function signature is unchanged from the previous version so
    existing callers (services/report_service, web API views) keep working.
    """

    company_id = get_current_company_id()
    banks = _find_bank_ledgers(company_id)

    if not banks:
        log.warning("No bank ledgers found for company %s", company_id)

    placeholders = ",".join(["?"] * len(banks)) if banks else "''"
    sql = f"""
        SELECT v.id, v.voucher_date, v.voucher_type, v.voucher_number,
               vla.ledger, vla.amount, v.narration, v.source_xml
        FROM voucher_ledger_allocations vla
        JOIN vouchers v ON v.id = vla.voucher_id
        WHERE v.company_id = ?
          AND vla.ledger IN ({placeholders})
        ORDER BY v.voucher_date
    """
    params: List[Any] = [company_id] + banks

    if as_on:
        sql = sql.replace(
            "ORDER BY",
            f"AND v.voucher_date <= ? ORDER BY",
        )
        params.append(as_on.strftime("%Y%m%d"))

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    entries: List[Dict[str, Any]] = []
    reconciled_balance = 0.0
    uncleared_deposits = 0.0
    uncleared_payments = 0.0
    closing_balance = 0.0
    parsed_count = 0
    unknown_count = 0

    for r in rows:
        amount = float(r["amount"] or 0)
        closing_balance = round(closing_balance + amount, 2)

        allocations = extract_bank_allocations(r["source_xml"] or "")

        entry = {
            "voucher_id": r["id"],
            "voucher_date": r["voucher_date"],
            "voucher_type": r["voucher_type"],
            "voucher_number": r["voucher_number"],
            "ledger": r["ledger"],
            "amount": amount,
            "narration": r["narration"],
            "cheque_number": None,
            "transaction_date": None,
            "clearance_date": None,
            "value_date": None,
            "clearance_status": "UNKNOWN",
            "has_bank_allocations": False,
        }

        if allocations:
            # Prefer the allocation whose amount matches this row's amount;
            # otherwise fall back to the first one.
            chosen = next(
                (a for a in allocations
                 if abs(float(a.get("amount") or 0) - amount) < 0.05),
                allocations[0],
            )
            entry.update({
                "cheque_number": chosen.get("cheque_number"),
                "transaction_date": chosen.get("transaction_date"),
                "clearance_date": chosen.get("clearance_date"),
                "value_date": chosen.get("value_date"),
                "clearance_status": chosen.get("status", "UNKNOWN"),
                "has_bank_allocations": True,
            })
            parsed_count += 1
        else:
            unknown_count += 1

        entries.append(entry)

        # Reconciliation math
        status = entry["clearance_status"]
        if status == "CLEARED":
            reconciled_balance = round(reconciled_balance + amount, 2)
        elif status == "UNCLEARED":
            if amount > 0:
                uncleared_deposits = round(uncleared_deposits + amount, 2)
            else:
                uncleared_payments = round(uncleared_payments + abs(amount), 2)

    # Bank balance as per books:
    #   closing balance (ledger running total) + uncleared deposits
    #                                          − uncleared payments
    balance_as_per_books = round(
        closing_balance + uncleared_deposits - uncleared_payments, 2,
    )

    note = (
        f"Extracted BANKALLOCATIONS from {parsed_count} vouchers. "
        f"{unknown_count} entries lack BANKALLOCATIONS and are flagged UNKNOWN."
        if parsed_count or unknown_count
        else "No bank ledger entries found for the given as_on date."
    )

    result = {
        "company_id": company_id,
        "as_on": str(as_on or ""),
        "bank_ledgers": banks,
        "entries": entries,
        "total_entries": len(entries),
        "parsed_count": parsed_count,
        "unknown_count": unknown_count,
        # Reconciliation summary
        "closing_balance": closing_balance,
        "reconciled_balance": reconciled_balance,
        "uncleared_deposits": uncleared_deposits,
        "uncleared_payments": uncleared_payments,
        "balance_as_per_books": balance_as_per_books,
        "note": note,
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="bank_reconciliation",
        result=result,
        params={"as_on": str(as_on)},
    )
    return result
