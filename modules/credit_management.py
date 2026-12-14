"""
JTech Tally Bridge - Credit limit tracking + credit period alerts

Per-customer credit limits + ageing-style alerts on overdue invoices.

State:
  - `_credit_limits`: {customer_name: {limit_amount, period_days}}
  - `_customer_invoices`: list of {customer, invoice_number, invoice_date,
                                     due_date, amount, paid_amount, paid_date}

Storage: in-memory dicts. Production deployments can persist these tables
without changing the public API.

Tier: Business
Feature flag: credit_limit_tracking / credit_period_alerts
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# In-memory state
# ----------------------------------------------------------------------------

_credit_limits: Dict[str, Dict[str, Any]] = {}
_customer_invoices: List[Dict[str, Any]] = []
_flagged_sales: List[Dict[str, Any]] = []


# Sample seed data — useful for demos / sanity tests
_SAMPLE_LIMITS = {
    "Acme Traders": {"limit_amount": 500000, "period_days": 30},
    "Globex Corp": {"limit_amount": 1000000, "period_days": 45},
    "Initech": {"limit_amount": 250000, "period_days": 15},
}

_SAMPLE_INVOICES = [
    {"customer": "Acme Traders", "invoice_number": "INV-001",
     "invoice_date": "2025-04-01", "amount": 100000, "paid_amount": 0},
    {"customer": "Acme Traders", "invoice_number": "INV-002",
     "invoice_date": "2025-04-15", "amount": 75000, "paid_amount": 50000},
    {"customer": "Globex Corp", "invoice_number": "INV-003",
     "invoice_date": "2025-03-20", "amount": 600000, "paid_amount": 0},
]


# ----------------------------------------------------------------------------
# Date helpers
# ----------------------------------------------------------------------------

def _parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _seed_samples() -> None:
    """Seed sample data once (best-effort, ignores errors)."""

    if _credit_limits or _customer_invoices:
        return
    for name, cfg in _SAMPLE_LIMITS.items():
        _credit_limits[name] = {
            "customer": name,
            "limit_amount": float(cfg["limit_amount"]),
            "period_days": int(cfg["period_days"]),
            "set_on": date.today().isoformat(),
        }
    for inv in _SAMPLE_INVOICES:
        inv_date = _parse_date(inv["invoice_date"]) or date.today()
        period = _credit_limits.get(inv["customer"], {}).get("period_days", 30)
        record = {
            "customer": inv["customer"],
            "invoice_number": inv["invoice_number"],
            "invoice_date": inv_date.isoformat(),
            "due_date": (inv_date + timedelta(days=period)).isoformat(),
            "amount": float(inv["amount"]),
            "paid_amount": float(inv["paid_amount"]),
            "paid_date": None,
            "balance": float(inv["amount"]) - float(inv["paid_amount"]),
        }
        _customer_invoices.append(record)


_seed_samples()


# ----------------------------------------------------------------------------
# Credit limit CRUD
# ----------------------------------------------------------------------------

@requires_feature("credit_limit_tracking")
def set_credit_limit(customer_name: str, limit_amount: float,
                     period_days: int = 30) -> Dict[str, Any]:
    """
    Set or update a customer's credit limit and credit period.

    Args:
        customer_name: customer ledger name
        limit_amount: maximum outstanding allowed (INR)
        period_days: maximum days of credit allowed (default 30)

    Returns:
        The stored limit record.
    """

    if not customer_name:
        raise ValueError("customer_name is required")

    record = {
        "customer": customer_name.strip(),
        "limit_amount": round(_to_float(limit_amount), 2),
        "period_days": int(period_days or 30),
        "set_on": date.today().isoformat(),
    }
    _credit_limits[record["customer"]] = record
    log.info(
        "Credit limit set: customer=%s limit=%.2f period=%dd",
        record["customer"], record["limit_amount"], record["period_days"],
    )
    return record


def get_credit_limit(customer_name: str) -> Optional[Dict[str, Any]]:
    """Return the credit limit record for a customer (None if not set)."""

    return _credit_limits.get((customer_name or "").strip())


# ----------------------------------------------------------------------------
# Outstanding / availability
# ----------------------------------------------------------------------------

def get_customer_outstanding(customer_name: str,
                              as_on: Any = None) -> Dict[str, Any]:
    """
    Total unpaid invoice balance for a customer.

    Returns:
        {"customer": str, "outstanding": float,
         "unpaid_invoices": [ {invoice_number, invoice_date, due_date,
                               amount, paid_amount, balance, overdue_days}, ... ]}
    """

    cust = (customer_name or "").strip()
    on_date = _parse_date(as_on) or date.today()
    rows: List[Dict[str, Any]] = []
    outstanding = 0.0

    for inv in _customer_invoices:
        if inv["customer"] != cust:
            continue
        inv_date = _parse_date(inv["invoice_date"])
        if inv_date and inv_date > on_date:
            continue
        balance = round(inv["balance"], 2)
        if balance <= 0.005:
            continue
        due = _parse_date(inv["due_date"]) or inv_date
        overdue_days = max((on_date - due).days, 0) if due else 0
        rows.append({
            "invoice_number": inv["invoice_number"],
            "invoice_date": inv["invoice_date"],
            "due_date": inv["due_date"],
            "amount": inv["amount"],
            "paid_amount": inv["paid_amount"],
            "balance": balance,
            "overdue_days": overdue_days,
            "status": "overdue" if overdue_days > 0 else "within_period",
        })
        outstanding = round(outstanding + balance, 2)

    return {
        "customer": cust,
        "as_on": on_date.isoformat(),
        "outstanding": outstanding,
        "unpaid_invoice_count": len(rows),
        "unpaid_invoices": rows,
    }


@requires_feature("credit_limit_tracking")
def check_credit_available(customer_name: str,
                            new_invoice_amount: float) -> Dict[str, Any]:
    """
    Check whether a new sale would breach the customer's credit limit.

    Returns:
        {"customer": str,
         "limit_amount": float,
         "utilised": float,
         "available_limit": float,
         "would_exceed": bool,
         "utilization_pct": float}
    """

    return _compute_credit_available(customer_name, new_invoice_amount)


def _compute_credit_available(customer_name: str,
                               new_invoice_amount: float) -> Dict[str, Any]:
    """Internal (non-tier-gated) credit-availability computation."""

    cust = (customer_name or "").strip()
    limit_rec = _credit_limits.get(cust)
    limit_amount = limit_rec["limit_amount"] if limit_rec else 0.0

    outstanding_info = get_customer_outstanding(cust)
    utilised = outstanding_info["outstanding"]
    new_amount = _to_float(new_invoice_amount)
    projected = round(utilised + new_amount, 2)
    available = round(max(limit_amount - utilised, 0.0), 2)
    would_exceed = projected > limit_amount + 0.005
    utilization_pct = (
        round(projected / limit_amount * 100, 2) if limit_amount else 0.0
    )

    return {
        "customer": cust,
        "limit_amount": limit_amount,
        "utilised": utilised,
        "available_limit": available,
        "new_invoice_amount": new_amount,
        "projected_outstanding": projected,
        "would_exceed": would_exceed,
        "utilization_pct": utilization_pct,
        "limit_configured": bool(limit_rec),
    }


def get_credit_utilization_summary() -> List[Dict[str, Any]]:
    """Return utilization summary for every customer with a credit limit."""

    out: List[Dict[str, Any]] = []
    for cust in sorted(_credit_limits.keys()):
        limit = _credit_limits[cust]["limit_amount"]
        utilised = get_customer_outstanding(cust)["outstanding"]
        out.append({
            "customer": cust,
            "limit_amount": limit,
            "utilised": utilised,
            "available_limit": round(max(limit - utilised, 0.0), 2),
            "utilization_pct": (
                round(utilised / limit * 100, 2) if limit else 0.0
            ),
            "period_days": _credit_limits[cust]["period_days"],
        })
    return out


# ----------------------------------------------------------------------------
# Credit period alerts
# ----------------------------------------------------------------------------

@requires_feature("credit_period_alerts")
def get_credit_period_alerts(days_threshold: int = 7,
                              as_on: Any = None) -> List[Dict[str, Any]]:
    """
    List customers whose invoices are overdue by ≥ `days_threshold` days.

    Args:
        days_threshold: how many days past due date to start flagging.
        as_on: snapshot date (default today).

    Returns:
        List of {customer, invoice_number, due_date, overdue_days,
                 balance, severity} sorted by overdue_days descending.
    """

    on_date = _parse_date(as_on) or date.today()
    threshold = int(days_threshold or 0)
    alerts: List[Dict[str, Any]] = []

    for inv in _customer_invoices:
        if inv["balance"] <= 0.005:
            continue
        due = _parse_date(inv["due_date"])
        if not due:
            continue
        overdue_days = (on_date - due).days
        if overdue_days < threshold:
            continue
        severity = (
            "critical" if overdue_days >= 60 else
            "high" if overdue_days >= 30 else
            "medium" if overdue_days >= 15 else "low"
        )
        alerts.append({
            "customer": inv["customer"],
            "invoice_number": inv["invoice_number"],
            "invoice_date": inv["invoice_date"],
            "due_date": inv["due_date"],
            "overdue_days": overdue_days,
            "balance": inv["balance"],
            "severity": severity,
            "as_on": on_date.isoformat(),
        })

    alerts.sort(key=lambda a: a["overdue_days"], reverse=True)
    return alerts


# ----------------------------------------------------------------------------
# Over-limit flagging
# ----------------------------------------------------------------------------

@requires_feature("credit_limit_tracking")
def flag_overlimit_sale(customer_name: str, invoice_amount: float,
                         invoice_number: str = "",
                         invoice_date: Any = None) -> Dict[str, Any]:
    """
    Flag a sale that would exceed the credit limit for review.

    Returns the flag record. Does NOT block the sale (caller decides).
    """

    check = _compute_credit_available(customer_name, invoice_amount)
    if not check["would_exceed"]:
        return {**check, "flagged": False, "reason": "within_limit"}

    flag = {
        "customer": customer_name,
        "invoice_number": invoice_number,
        "invoice_amount": _to_float(invoice_amount),
        "invoice_date": (_parse_date(invoice_date) or date.today()).isoformat(),
        "limit_amount": check["limit_amount"],
        "utilised": check["utilised"],
        "projected_outstanding": check["projected_outstanding"],
        "over_by": round(check["projected_outstanding"] - check["limit_amount"], 2),
        "flagged_at": datetime.utcnow().isoformat(timespec="seconds"),
        "flagged": True,
        "reason": "exceeds_credit_limit",
    }
    _flagged_sales.append(flag)
    log.warning(
        "Over-limit sale flagged: customer=%s invoice=%s over_by=%.2f",
        customer_name, invoice_number, flag["over_by"],
    )
    return flag


# ----------------------------------------------------------------------------
# Invoice book-keeping helpers (so the alerts reflect real activity)
# ----------------------------------------------------------------------------

def add_invoice(customer_name: str, invoice_number: str,
                amount: float, invoice_date: Any,
                paid_amount: float = 0.0,
                paid_date: Any = None) -> Dict[str, Any]:
    """
    Register an invoice in the in-memory book so outstanding / alerts
    reflect it. Useful for tests and for live wiring against voucher reads.
    """

    cust = (customer_name or "").strip()
    inv_date = _parse_date(invoice_date) or date.today()
    period = _credit_limits.get(cust, {}).get("period_days", 30)
    due_date = inv_date + timedelta(days=period)
    paid_amt = _to_float(paid_amount)

    record = {
        "customer": cust,
        "invoice_number": invoice_number,
        "invoice_date": inv_date.isoformat(),
        "due_date": due_date.isoformat(),
        "amount": round(_to_float(amount), 2),
        "paid_amount": round(paid_amt, 2),
        "paid_date": _parse_date(paid_date).isoformat() if _parse_date(paid_date) else None,
        "balance": round(_to_float(amount) - paid_amt, 2),
    }
    _customer_invoices.append(record)
    return record


def record_payment(customer_name: str, invoice_number: str,
                   paid_amount: float, paid_date: Any = None) -> Optional[Dict[str, Any]]:
    """Record a payment against an invoice (updates balance)."""

    cust = (customer_name or "").strip()
    pd = _parse_date(paid_date) or date.today()
    for inv in _customer_invoices:
        if inv["customer"] != cust or inv["invoice_number"] != invoice_number:
            continue
        inv["paid_amount"] = round(inv["paid_amount"] + _to_float(paid_amount), 2)
        inv["balance"] = round(inv["amount"] - inv["paid_amount"], 2)
        inv["paid_date"] = pd.isoformat()
        return inv
    return None


def get_flagged_sales() -> List[Dict[str, Any]]:
    """Return all flagged over-limit sales (most recent first)."""

    return sorted(_flagged_sales, key=lambda r: r["flagged_at"], reverse=True)


def reset_for_tests() -> None:
    """Clear all in-memory state (for tests only)."""

    _credit_limits.clear()
    _customer_invoices.clear()
    _flagged_sales.clear()
