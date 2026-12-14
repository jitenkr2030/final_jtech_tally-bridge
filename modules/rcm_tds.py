"""
JTech Tally Bridge - RCM (Reverse Charge Mechanism) + TCS tracking

Tracks two indirect-tax compliance obligations that fall on the recipient
of supply rather than (or in addition to) the supplier:

  * **RCM (GST Reverse Charge)** — recipient pays GST to government
    instead of supplier charging it. Common categories: GTA, advocates,
    import of services, sponsorship, lottery. ITC becomes available only
    AFTER cash payment to government.
  * **TCS (Income Tax TCS)** — seller collects TCS from buyer at the
    time of sale (sections 206C(1H), 206C(1F), etc.) and deposits with
    the income-tax department monthly.

Storage: in-memory dicts. No DB schema changes required.

Tier: Business
Feature flag: rcm_tracking / tcs_tracking
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Static config
# ----------------------------------------------------------------------------

RCM_CATEGORIES: Dict[str, str] = {
    "GTA": "Goods Transport Agency (5%)",
    "Advocate": "Legal services (18% under RCM)",
    "ImportOfServices": "Import of services",
    "Sponsorship": "Sponsorship (5%)",
    "Lottery": "Lottery (28%)",
}

TCS_SECTIONS: Dict[str, str] = {
    "206C(1H)": "Sale of goods (0.1%)",
    "206C(1F)": "Sale of motor vehicle (1%)",
    "206C-Others": "Other TCS",
}


# ----------------------------------------------------------------------------
# In-memory storage
# ----------------------------------------------------------------------------

# RCM invoice register keyed by a synthetic id
_rcm_invoices: Dict[int, Dict[str, Any]] = {}
_rcm_next_id: int = 1

# TCS collection register keyed by synthetic id
_tcs_collections: Dict[int, Dict[str, Any]] = {}
_tcs_next_id: int = 1

# RCM payment register keyed by tax_period (e.g. "042025")
_rcm_payments: Dict[str, Dict[str, Any]] = {}


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _parse_date(value: Any) -> Optional[date]:
    """Parse date-ish input to a date object."""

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


def _period_of(value: Any) -> str:
    """Return 'MMYYYY' tax period from a date or YYYYMMDD string."""

    d = _parse_date(value)
    if d:
        return d.strftime("%m%Y")
    s = str(value or "").strip()
    if len(s) == 8 and s.isdigit():
        return s[:2] + s[4:]
    if len(s) == 6 and s.isdigit():
        return s
    return ""


def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# RCM API
# ----------------------------------------------------------------------------

@requires_feature("rcm_tracking")
def record_rcm_invoice(voucher_id: str, supplier_gstin: str,
                        taxable_value: float, rcm_rate: float,
                        gst_amount: float,
                        category: str = "GTA",
                        invoice_date: Any = None) -> Dict[str, Any]:
    """
    Register an RCM invoice (liability raised by recipient).

    Args:
        voucher_id: voucher identifier that recorded the expense
        supplier_gstin: GSTIN of the supplier (for ITC match)
        taxable_value: net taxable value
        rcm_rate: GST rate % (e.g. 5.0, 18.0)
        gst_amount: GST payable under RCM (should equal taxable_value × rate)
        category: one of RCM_CATEGORIES
        invoice_date: date or YYYYMMDD string

    Returns:
        The stored RCM invoice record.
    """

    global _rcm_next_id

    cat = category if category in RCM_CATEGORIES else "GTA"
    inv_date = _parse_date(invoice_date) or date.today()

    # Recompute gst_amount if it doesn't reconcile with taxable_value × rate
    expected = round(_to_float(taxable_value) * _to_float(rcm_rate) / 100, 2)
    actual_gst = _to_float(gst_amount)
    if abs(actual_gst - expected) > 0.05:
        log.info(
            "RCM gst_amount %s != expected %s — using caller value",
            actual_gst, expected,
        )

    record = {
        "id": _rcm_next_id,
        "voucher_id": str(voucher_id),
        "supplier_gstin": supplier_gstin or "",
        "taxable_value": round(_to_float(taxable_value), 2),
        "rcm_rate": _to_float(rcm_rate),
        "gst_amount": round(actual_gst, 2),
        "category": cat,
        "category_label": RCM_CATEGORIES.get(cat, cat),
        "invoice_date": inv_date.isoformat(),
        "tax_period": inv_date.strftime("%m%Y"),
        "payment_status": "unpaid",
        "paid_date": None,
        "paid_amount": 0.0,
        "itc_eligible": False,
        "created_at": datetime.utcnow().isoformat(timespec="seconds"),
    }
    _rcm_invoices[_rcm_next_id] = record
    _rcm_next_id += 1

    log.info(
        "RCM invoice recorded: id=%s voucher=%s category=%s gst=%.2f",
        record["id"], record["voucher_id"], cat, record["gst_amount"],
    )
    return record


@requires_feature("rcm_tracking")
def pay_rcm_to_government(tax_period: str, payment_date: Any,
                           amount: float) -> Dict[str, Any]:
    """
    Mark RCM liability as paid to the government for the given tax period.

    Marks all unpaid RCM invoices of that period (up to `amount`) as paid
    and flips `itc_eligible` to True — those invoices now qualify for ITC.

    Args:
        tax_period: "MMYYYY" (e.g. "042025")
        payment_date: date or YYYYMMDD string
        amount: total cash paid

    Returns:
        Summary of the payment application.
    """

    period = (tax_period or "").strip()
    paid_date = _parse_date(payment_date) or date.today()
    paid_amount = round(_to_float(amount), 2)
    applied = 0.0
    marked: List[int] = []

    # FIFO by id
    for inv_id, inv in sorted(_rcm_invoices.items()):
        if inv["tax_period"] != period or inv["payment_status"] == "paid":
            continue
        if applied + inv["gst_amount"] > paid_amount + 0.05:
            continue
        inv["payment_status"] = "paid"
        inv["paid_date"] = paid_date.isoformat()
        inv["paid_amount"] = inv["gst_amount"]
        inv["itc_eligible"] = True
        applied = round(applied + inv["gst_amount"], 2)
        marked.append(inv_id)

    summary = {
        "tax_period": period,
        "paid_date": paid_date.isoformat(),
        "paid_amount": paid_amount,
        "applied_amount": applied,
        "shortfall": round(max(paid_amount - applied, 0.0), 2),
        "invoices_marked_paid": marked,
        "count_marked_paid": len(marked),
    }
    _rcm_payments[period] = summary
    log.info(
        "RCM payment for %s: paid=%.2f applied=%.2f invoices=%d",
        period, paid_amount, applied, len(marked),
    )
    return summary


def generate_rcm_register(from_date: Any, to_date: Any) -> Dict[str, Any]:
    """
    List all RCM invoices between two dates with payment status.

    Returns:
        {
            "from_date": str,
            "to_date": str,
            "invoices": [ {...}, ... ],
            "totals": {taxable_value, gst_amount, paid, unpaid},
        }
    """

    f = _parse_date(from_date)
    t = _parse_date(to_date)
    rows: List[Dict[str, Any]] = []
    totals = {"taxable_value": 0.0, "gst_amount": 0.0,
              "paid": 0.0, "unpaid": 0.0}

    for inv in sorted(_rcm_invoices.values(), key=lambda r: r["invoice_date"]):
        inv_date = _parse_date(inv["invoice_date"])
        if f and inv_date and inv_date < f:
            continue
        if t and inv_date and inv_date > t:
            continue
        rows.append(inv)
        totals["taxable_value"] = round(totals["taxable_value"] + inv["taxable_value"], 2)
        totals["gst_amount"] = round(totals["gst_amount"] + inv["gst_amount"], 2)
        if inv["payment_status"] == "paid":
            totals["paid"] = round(totals["paid"] + inv["gst_amount"], 2)
        else:
            totals["unpaid"] = round(totals["unpaid"] + inv["gst_amount"], 2)

    return {
        "from_date": str(f or from_date or ""),
        "to_date": str(t or to_date or ""),
        "invoices": rows,
        "totals": totals,
    }


def compute_rcm_itc(tax_period: str) -> Dict[str, Any]:
    """
    Total ITC available under RCM for the period (only eligible = paid).

    Returns:
        {"tax_period": str, "eligible_itc": float, "pending_itc": float,
         "invoice_count": int, "paid_count": int}
    """

    period = (tax_period or "").strip()
    eligible = 0.0
    pending = 0.0
    paid_count = 0
    count = 0

    for inv in _rcm_invoices.values():
        if inv["tax_period"] != period:
            continue
        count += 1
        if inv["itc_eligible"]:
            eligible = round(eligible + inv["gst_amount"], 2)
            paid_count += 1
        else:
            pending = round(pending + inv["gst_amount"], 2)

    return {
        "tax_period": period,
        "eligible_itc": eligible,
        "pending_itc": pending,
        "invoice_count": count,
        "paid_count": paid_count,
    }


# ----------------------------------------------------------------------------
# TCS API
# ----------------------------------------------------------------------------

@requires_feature("tcs_tracking")
def record_tcs_collection(customer_pan: str, section: str,
                           amount: float, tcs_rate: float,
                           tcs_amount: float,
                           invoice_date: Any = None) -> Dict[str, Any]:
    """
    Register a TCS collection event.

    Args:
        customer_pan: PAN of the buyer (5+4+1 format)
        section: one of TCS_SECTIONS
        amount: transaction value (sale amount)
        tcs_rate: TCS % (e.g. 0.1, 1.0)
        tcs_amount: TCS collected
        invoice_date: date or YYYYMMDD string

    Returns:
        The stored TCS collection record.
    """

    global _tcs_next_id

    sec = section if section in TCS_SECTIONS else "206C-Others"
    inv_date = _parse_date(invoice_date) or date.today()

    expected = round(_to_float(amount) * _to_float(tcs_rate) / 100, 2)
    if abs(_to_float(tcs_amount) - expected) > 0.05:
        log.info(
            "TCS amount %s != expected %s — using caller value",
            tcs_amount, expected,
        )

    record = {
        "id": _tcs_next_id,
        "customer_pan": customer_pan or "",
        "section": sec,
        "section_label": TCS_SECTIONS.get(sec, sec),
        "amount": round(_to_float(amount), 2),
        "tcs_rate": _to_float(tcs_rate),
        "tcs_amount": round(_to_float(tcs_amount), 2),
        "invoice_date": inv_date.isoformat(),
        "tax_period": inv_date.strftime("%m%Y"),
        "deposited": False,
        "deposited_date": None,
        "created_at": datetime.utcnow().isoformat(timespec="seconds"),
    }
    _tcs_collections[_tcs_next_id] = record
    _tcs_next_id += 1

    log.info(
        "TCS collection recorded: id=%s pan=%s section=%s tcs=%.2f",
        record["id"], record["customer_pan"], sec, record["tcs_amount"],
    )
    return record


def generate_tcs_summary(tax_period: str) -> Dict[str, Any]:
    """
    Aggregate TCS collected in the period, broken down by section.

    Returns:
        {"tax_period": str,
         "by_section": {section: {count, base_amount, tcs_amount}},
         "totals": {count, base_amount, tcs_amount, deposited}}
    """

    period = (tax_period or "").strip()
    by_section: Dict[str, Dict[str, float]] = {}
    totals = {"count": 0, "base_amount": 0.0, "tcs_amount": 0.0, "deposited": 0.0}

    for rec in _tcs_collections.values():
        if rec["tax_period"] != period:
            continue
        bucket = by_section.setdefault(rec["section"], {
            "count": 0, "base_amount": 0.0, "tcs_amount": 0.0,
            "section_label": rec["section_label"],
        })
        bucket["count"] += 1
        bucket["base_amount"] = round(bucket["base_amount"] + rec["amount"], 2)
        bucket["tcs_amount"] = round(bucket["tcs_amount"] + rec["tcs_amount"], 2)

        totals["count"] += 1
        totals["base_amount"] = round(totals["base_amount"] + rec["amount"], 2)
        totals["tcs_amount"] = round(totals["tcs_amount"] + rec["tcs_amount"], 2)
        if rec["deposited"]:
            totals["deposited"] = round(totals["deposited"] + rec["tcs_amount"], 2)

    return {
        "tax_period": period,
        "by_section": by_section,
        "totals": totals,
    }


def compute_tcs_payable(tax_period: str) -> Dict[str, Any]:
    """
    Total TCS yet to be deposited with the income-tax department.

    Returns:
        {"tax_period": str,
         "total_collected": float,
         "total_deposited": float,
         "payable": float,
         "undeposited_count": int}
    """

    period = (tax_period or "").strip()
    collected = 0.0
    deposited = 0.0
    undeposited_count = 0

    for rec in _tcs_collections.values():
        if rec["tax_period"] != period:
            continue
        collected = round(collected + rec["tcs_amount"], 2)
        if rec["deposited"]:
            deposited = round(deposited + rec["tcs_amount"], 2)
        else:
            undeposited_count += 1

    payable = round(collected - deposited, 2)
    return {
        "tax_period": period,
        "total_collected": collected,
        "total_deposited": deposited,
        "payable": payable,
        "undeposited_count": undeposited_count,
    }


# ----------------------------------------------------------------------------
# Bulk helpers (no tier gate — pure utility)
# ----------------------------------------------------------------------------

def mark_tcs_deposited(tax_period: str, deposit_date: Any) -> int:
    """Mark every TCS collection in the period as deposited. Returns count."""

    period = (tax_period or "").strip()
    deposit_date = (_parse_date(deposit_date) or date.today()).isoformat()
    count = 0
    for rec in _tcs_collections.values():
        if rec["tax_period"] != period:
            continue
        if not rec["deposited"]:
            rec["deposited"] = True
            rec["deposited_date"] = deposit_date
            count += 1
    log.info("Marked %d TCS records deposited for %s", count, period)
    return count


def reset_for_tests() -> None:
    """Clear all in-memory registers (for tests only)."""

    global _rcm_next_id, _tcs_next_id
    _rcm_invoices.clear()
    _tcs_collections.clear()
    _rcm_payments.clear()
    _rcm_next_id = 1
    _tcs_next_id = 1
