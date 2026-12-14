"""
JTech Tally Bridge - Year-end closing wizard

Helps close a financial year (FY) by:

  * Building a pre-closing checklist (vouchers posted, BRS, GST/TDS
    returns filed, depreciation, audit trail reviewed, etc.)
  * Generating the trading + P&L + net-profit transfer entries
  * Locking the FY so no further voucher changes can be made
  * Reporting progress on the checklist

Storage: in-memory `_fy_locks` set and `_checklist_progress` dict.

Tier: Business
Feature flag: year_end_closing_wizard
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# In-memory state
# ----------------------------------------------------------------------------

_fy_locks: set = set()                # set of FY strings that are locked
_fy_lock_info: Dict[str, Dict[str, Any]] = {}
_checklist_progress: Dict[str, Dict[str, bool]] = {}


# Canonical checklist (key → human-readable label)
CHECKLIST_ITEMS: Dict[str, str] = {
    "vouchers_posted": "All vouchers posted",
    "bank_reconciliation": "Bank reconciliation complete",
    "gst_gstr1_filed": "GSTR-1 filed for all months",
    "gst_gstr3b_filed": "GSTR-3B filed for all months",
    "tds_24q_filed": "TDS return 24Q filed",
    "tds_26q_filed": "TDS return 26Q filed",
    "tds_27q_filed": "TDS return 27Q filed",
    "depreciation_computed": "Depreciation computed",
    "closing_entries_prepared": "Closing entries prepared",
    "audit_trail_reviewed": "Audit trail reviewed",
}


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _normalise_fy(financial_year: str) -> str:
    """
    Normalise FY input to 'YYYY-YY' format.

    Accepted: '2024-25', '2024-25', '202425', 'FY2024-25', '24-25'.
    """

    if not financial_year:
        raise ValueError("financial_year is required")
    s = str(financial_year).strip().upper().replace("FY", "")
    s = s.replace("/", "-").replace(" ", "")
    if "-" in s:
        start, end = s.split("-", 1)
        if len(start) == 4 and len(end) == 2:
            return f"{start}-{end}"
        if len(start) == 2 and len(end) == 2:
            return f"20{start}-{end}"
    elif len(s) == 4 and s.isdigit():
        next_yy = str(int(s[2:]) + 1).zfill(2)
        return f"{s}-{next_yy}"
    elif len(s) == 6 and s.isdigit():
        return f"{s[:4]}-{s[4:]}"
    # Fall back to raw
    return s


def _fy_start_end(fy: str) -> tuple:
    """Return (start_date, end_date) for an Indian FY (Apr 1 → Mar 31)."""

    norm = _normalise_fy(fy)
    start_year = int(norm.split("-")[0])
    return date(start_year, 4, 1), date(start_year + 1, 3, 31)


# ----------------------------------------------------------------------------
# Checklist
# ----------------------------------------------------------------------------

@requires_feature("year_end_closing_wizard")
def prepare_closing_checklist(financial_year: str) -> Dict[str, Any]:
    """
    Build a pre-closing checklist for the financial year.

    Returns:
        {
            "financial_year": "2024-25",
            "period_start": "2024-04-01",
            "period_end": "2025-03-31",
            "items": [ {key, label, status}, ... ],
            "total_items": int,
            "completed": int,
            "pending": int,
        }
    """

    norm = _normalise_fy(financial_year)
    start, end = _fy_start_end(norm)
    progress = _checklist_progress.setdefault(norm, {})

    items = []
    for key, label in CHECKLIST_ITEMS.items():
        status = "done" if progress.get(key) else "pending"
        items.append({"key": key, "label": label, "status": status})

    completed = sum(1 for i in items if i["status"] == "done")
    return {
        "financial_year": norm,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "items": items,
        "total_items": len(items),
        "completed": completed,
        "pending": len(items) - completed,
    }


def mark_checklist_done(financial_year: str, item_key: str,
                         done: bool = True) -> bool:
    """Mark a single checklist item as done/not-done. Returns new state."""

    norm = _normalise_fy(financial_year)
    if item_key not in CHECKLIST_ITEMS:
        raise ValueError(
            f"Unknown checklist item: {item_key!r}. "
            f"Allowed: {sorted(CHECKLIST_ITEMS.keys())}"
        )
    progress = _checklist_progress.setdefault(norm, {})
    progress[item_key] = bool(done)
    return progress[item_key]


def get_closing_status(financial_year: str) -> Dict[str, Any]:
    """
    Get the progress on the FY closing checklist.

    Returns:
        {"financial_year": str,
         "is_locked": bool,
         "completion_pct": float,
         "completed": [...],
         "pending": [...]}
    """

    norm = _normalise_fy(financial_year)
    progress = _checklist_progress.get(norm, {})
    completed = [k for k in CHECKLIST_ITEMS if progress.get(k)]
    pending = [k for k in CHECKLIST_ITEMS if not progress.get(k)]
    pct = round(len(completed) / len(CHECKLIST_ITEMS) * 100, 1) if CHECKLIST_ITEMS else 0.0

    return {
        "financial_year": norm,
        "is_locked": norm in _fy_locks,
        "completion_pct": pct,
        "completed": completed,
        "pending": pending,
        "total_items": len(CHECKLIST_ITEMS),
        "completed_count": len(completed),
        "pending_count": len(pending),
    }


# ----------------------------------------------------------------------------
# Closing entries
# ----------------------------------------------------------------------------

@requires_feature("year_end_closing_wizard")
def generate_closing_entries(financial_year: str,
                              closing_date: Any,
                              opening_stock: float = 0.0,
                              closing_stock: float = 0.0,
                              purchases: float = 0.0,
                              direct_expenses: float = 0.0,
                              sales: float = 0.0,
                              indirect_expenses: float = 0.0,
                              indirect_incomes: float = 0.0,
                              capital_account: str = "Capital Account") -> Dict[str, Any]:
    """
    Generate year-end closing entries:

      1. Trading A/c:
           Dr Opening Stock + Purchases + Direct Expenses
           Cr Sales + Closing Stock
         Gross Profit = (Sales + Closing Stock) − (Opening Stock + Purchases + Direct Expenses)
      2. P&L A/c:
           Dr Indirect Expenses
           Cr Gross Profit + Indirect Incomes
         Net Profit = Gross Profit + Indirect Incomes − Indirect Expenses
      3. Transfer Net Profit to Capital Account / Reserves

    Returns:
        {
            "financial_year": str,
            "closing_date": str,
            "trading": {...},
            "profit_loss": {...},
            "net_profit_transfer": {...},
            "vouchers": [ ... ]  # ready for core.tally_writer.create_voucher
        }
    """

    norm = _normalise_fy(financial_year)
    cd = closing_date
    if isinstance(cd, str):
        # accept YYYY-MM-DD or YYYYMMDD
        try:
            cd = datetime.strptime(cd, "%Y-%m-%d").date()
        except ValueError:
            try:
                cd = datetime.strptime(cd, "%Y%m%d").date()
            except ValueError:
                cd = date.today()
    elif isinstance(cd, datetime):
        cd = cd.date()
    elif cd is None:
        cd = date.today()
    closing_str = cd.strftime("%Y%m%d")

    op = float(opening_stock or 0)
    cs = float(closing_stock or 0)
    pur = float(purchases or 0)
    dx = float(direct_expenses or 0)
    sales_amt = float(sales or 0)
    ix = float(indirect_expenses or 0)
    ii = float(indirect_incomes or 0)

    # Trading A/c
    trading_debits = round(op + pur + dx, 2)
    trading_credits = round(sales_amt + cs, 2)
    gross_profit = round(trading_credits - trading_debits, 2)

    # P&L A/c
    pl_debits = round(ix, 2)
    pl_credits = round(gross_profit + ii, 2)
    net_profit = round(pl_credits - pl_debits, 2)

    # Build vouchers (compatible with core.tally_writer shape)
    trading_voucher = {
        "voucher_type": "Journal",
        "voucher_number": f"CL-{norm}-TRD",
        "voucher_date": closing_str,
        "narration": f"Trading A/c closing entry for FY {norm}",
        "amount": trading_debits,
        "ledger_allocations": [
            {"ledger": "Opening Stock", "amount": op},
            {"ledger": "Purchases", "amount": pur},
            {"ledger": "Direct Expenses", "amount": dx},
            {"ledger": "Sales", "amount": -sales_amt},
            {"ledger": "Closing Stock", "amount": -cs},
        ],
        "inventory_allocations": [],
    }

    pl_voucher = {
        "voucher_type": "Journal",
        "voucher_number": f"CL-{norm}-PL",
        "voucher_date": closing_str,
        "narration": f"P&L A/c closing entry for FY {norm}",
        "amount": max(pl_debits, pl_credits),
        "ledger_allocations": [
            {"ledger": "Indirect Expenses", "amount": ix},
            {"ledger": "Gross Profit b/d", "amount": -gross_profit} if gross_profit > 0
            else {"ledger": "Gross Loss b/d", "amount": abs(gross_profit)},
            {"ledger": "Indirect Incomes", "amount": -ii},
        ],
        "inventory_allocations": [],
    }

    if net_profit >= 0:
        transfer_voucher = {
            "voucher_type": "Journal",
            "voucher_number": f"CL-{norm}-NP",
            "voucher_date": closing_str,
            "narration": f"Net profit transfer to {capital_account} for FY {norm}",
            "amount": abs(net_profit),
            "ledger_allocations": [
                {"ledger": "Net Profit", "amount": abs(net_profit)},
                {"ledger": capital_account, "amount": -abs(net_profit)},
            ],
            "inventory_allocations": [],
        }
    else:
        transfer_voucher = {
            "voucher_type": "Journal",
            "voucher_number": f"CL-{norm}-NL",
            "voucher_date": closing_str,
            "narration": f"Net loss transfer to {capital_account} for FY {norm}",
            "amount": abs(net_profit),
            "ledger_allocations": [
                {"ledger": capital_account, "amount": abs(net_profit)},
                {"ledger": "Net Loss", "amount": -abs(net_profit)},
            ],
            "inventory_allocations": [],
        }

    return {
        "financial_year": norm,
        "closing_date": cd.isoformat(),
        "trading": {
            "debits": trading_debits,
            "credits": trading_credits,
            "gross_profit": gross_profit,
            "breakup": {
                "opening_stock": op, "purchases": pur,
                "direct_expenses": dx, "sales": sales_amt,
                "closing_stock": cs,
            },
        },
        "profit_loss": {
            "debits": pl_debits,
            "credits": pl_credits,
            "net_profit": net_profit,
            "breakup": {
                "gross_profit_b/d": gross_profit,
                "indirect_incomes": ii,
                "indirect_expenses": ix,
            },
        },
        "net_profit_transfer": {
            "amount": abs(net_profit),
            "type": "profit" if net_profit >= 0 else "loss",
            "capital_account": capital_account,
        },
        "vouchers": [trading_voucher, pl_voucher, transfer_voucher],
    }


# ----------------------------------------------------------------------------
# FY locking
# ----------------------------------------------------------------------------

@requires_feature("year_end_closing_wizard")
def lock_financial_year(financial_year: str, locked_by: str) -> Dict[str, Any]:
    """
    Lock a financial year so no further voucher changes can be made.

    Returns the lock record. Raises RuntimeError if already locked.
    """

    norm = _normalise_fy(financial_year)
    if norm in _fy_locks:
        existing = _fy_lock_info[norm]
        raise RuntimeError(
            f"FY {norm} already locked by {existing['locked_by']} "
            f"on {existing['locked_at']}"
        )

    lock_record = {
        "financial_year": norm,
        "locked_by": locked_by or "system",
        "locked_at": datetime.utcnow().isoformat(timespec="seconds"),
    }
    _fy_locks.add(norm)
    _fy_lock_info[norm] = lock_record

    log.info("FY locked: %s by %s", norm, locked_by)
    return lock_record


def unlock_financial_year(financial_year: str, unlocked_by: str = "") -> bool:
    """Unlock a previously locked FY (admin override). Returns True if unlocked."""

    norm = _normalise_fy(financial_year)
    if norm not in _fy_locks:
        return False
    _fy_locks.discard(norm)
    info = _fy_lock_info.pop(norm, {})
    log.warning("FY unlocked: %s by %s (originally locked by %s)",
                norm, unlocked_by or "system", info.get("locked_by"))
    return True


def is_fy_locked(financial_year: str) -> bool:
    """Return True if the FY is currently locked."""

    return _normalise_fy(financial_year) in _fy_locks


def get_lock_info(financial_year: str) -> Optional[Dict[str, Any]]:
    """Return lock info for a FY (None if not locked)."""

    return _fy_lock_info.get(_normalise_fy(financial_year))


def reset_for_tests() -> None:
    """Clear all in-memory state (tests only)."""

    _fy_locks.clear()
    _fy_lock_info.clear()
    _checklist_progress.clear()
