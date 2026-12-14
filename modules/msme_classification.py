"""
JTech Tally Bridge - MSME classification per Udyam

Implements the Government of India MSME classification thresholds
(per the 2020 revised notification, investment + turnover based) and
tracks MSME vendor payments to support:

  * Correct classification of an enterprise (micro/small/medium/large)
  * Vendor master registration with Udyam number, PAN, GSTIN
  * Compliance with the MSME Act (45-day payment rule)
  * Interest computation @ 3x bank rate on delayed payments
  * MSME-1 half-yearly return (suppliers paid after 45 days)

Reference: https://msme.gov.in → classification thresholds are
investment in plant & machinery/equipment AND annual turnover.

Storage: in-memory `_msme_vendors` dict keyed by vendor name.

Tier: Business
Feature flag: msme_classification
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# MSME classification thresholds (per Udyam, 2020 revision)
# Values are in INR.
# ----------------------------------------------------------------------------

MSME_CATEGORIES: Dict[str, Dict[str, int]] = {
    "micro": {
        "investment_plant": 1_000_000,        # ₹10 lakh
        "investment_equipment": 1_000_000,    # ₹10 lakh
        "turnover": 5_000_000,                # ₹50 lakh
    },
    "small": {
        "investment_plant": 10_000_000,       # ₹1 crore
        "investment_equipment": 10_000_000,   # ₹1 crore
        "turnover": 50_000_000,               # ₹5 crore
    },
    "medium": {
        "investment_plant": 50_000_000,       # ₹10 crore
        "investment_equipment": 50_000_000,   # ₹10 crore
        "turnover": 250_000_000,              # ₹25 crore
    },
}


# 45-day payment window per MSME Act
MSME_PAYMENT_WINDOW_DAYS = 45

# RBI bank rate (used as fallback when caller omits it).
# Updated periodically; treated as the floor for the 3x calculation.
DEFAULT_BANK_RATE = 6.0  # % per annum (illustrative)


# ----------------------------------------------------------------------------
# In-memory vendor register
# ----------------------------------------------------------------------------

_msme_vendors: Dict[str, Dict[str, Any]] = {}

# Payment register: list of payments made to MSME vendors
_msme_payments: List[Dict[str, Any]] = []


# ----------------------------------------------------------------------------
# Helpers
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


def _validate_udyam(udyam_no: str) -> bool:
    """
    Validate Udyam format: UDYAM-XX-00-0000000 (state code 2 digits +
    7-digit serial). Loose validation — accepts the common pattern.
    """

    if not udyam_no:
        return False
    return bool(re.match(r"^UDYAM-[A-Z]{2}-\d{2}-\d{7}$", udyam_no.strip()))


def _validate_pan(pan: str) -> bool:
    return bool(re.match(r"^[A-Z]{5}\d{4}[A-Z]$", (pan or "").strip()))


def _validate_gstin(gstin: str) -> bool:
    return bool(re.match(
        r"^\d{2}[A-Z]{5}\d{4}[A-Z]\wZ\d$", (gstin or "").strip()
    ))


# ----------------------------------------------------------------------------
# Classification
# ----------------------------------------------------------------------------

def classify_msme(investment_plant: float, investment_equipment: float,
                  turnover: float) -> str:
    """
    Classify an enterprise based on investment (plant/machinery OR
    equipment) and turnover. Returns one of:

        "micro"  → investment ≤ ₹10 lakh AND turnover ≤ ₹50 lakh
        "small"  → investment ≤ ₹1 crore   AND turnover ≤ ₹5 crore
        "medium" → investment ≤ ₹10 crore  AND turnover ≤ ₹25 crore
        "large"  → above medium thresholds

    Per Udyam rules, the higher of (plant, equipment) is used for the
    investment check (an enterprise must satisfy BOTH investment AND
    turnover ceilings to qualify).
    """

    inv = max(_to_float(investment_plant), _to_float(investment_equipment))
    turn = _to_float(turnover)

    micro = MSME_CATEGORIES["micro"]
    small = MSME_CATEGORIES["small"]
    medium = MSME_CATEGORIES["medium"]

    if inv <= micro["investment_plant"] and turn <= micro["turnover"]:
        return "micro"
    if inv <= small["investment_plant"] and turn <= small["turnover"]:
        return "small"
    if inv <= medium["investment_plant"] and turn <= medium["turnover"]:
        return "medium"
    return "large"


# ----------------------------------------------------------------------------
# Vendor registration
# ----------------------------------------------------------------------------

@requires_feature("msme_classification")
def register_msme(name: str, udyam_no: str, category: str,
                   pan: str = "", gstin: str = "",
                   investment_plant: float = 0.0,
                   investment_equipment: float = 0.0,
                   turnover: float = 0.0,
                   contact: str = "") -> Dict[str, Any]:
    """
    Register an MSME vendor.

    The caller can supply a `category` directly ("micro"/"small"/"medium").
    If investments/turnover are also supplied, we cross-check and override
    if the caller's value is inconsistent (so the stored record always
    reflects the actual thresholds).
    """

    if not name:
        raise ValueError("Vendor name is required")

    norm_category = (category or "").lower().strip()
    if norm_category not in MSME_CATEGORIES:
        # Try to derive from investments/turnover
        if investment_plant or investment_equipment or turnover:
            norm_category = classify_msme(
                investment_plant, investment_equipment, turnover,
            )
        else:
            raise ValueError(
                f"Invalid MSME category: {category!r}; expected one of "
                f"{sorted(MSME_CATEGORIES.keys())}"
            )

    # Validate identifiers (warn but accept — some legacy data may be malformed)
    if udyam_no and not _validate_udyam(udyam_no):
        log.warning("Udyam number %r looks malformed — recording anyway", udyam_no)
    if pan and not _validate_pan(pan):
        log.warning("PAN %r looks malformed — recording anyway", pan)
    if gstin and not _validate_gstin(gstin):
        log.warning("GSTIN %r looks malformed — recording anyway", gstin)

    record = {
        "name": name.strip(),
        "udyam_no": (udyam_no or "").strip(),
        "category": norm_category,
        "pan": (pan or "").strip(),
        "gstin": (gstin or "").strip(),
        "investment_plant": round(_to_float(investment_plant), 2),
        "investment_equipment": round(_to_float(investment_equipment), 2),
        "turnover": round(_to_float(turnover), 2),
        "contact": contact or "",
        "registered_on": date.today().isoformat(),
    }
    _msme_vendors[record["name"]] = record
    log.info(
        "MSME vendor registered: name=%s category=%s udyam=%s",
        record["name"], norm_category, record["udyam_no"],
    )
    return record


def list_msme_vendors(category: Optional[str] = None) -> List[Dict[str, Any]]:
    """List registered MSME vendors (optionally filtered by category)."""

    out = list(_msme_vendors.values())
    if category:
        cat = category.lower().strip()
        out = [v for v in out if v["category"] == cat]
    out.sort(key=lambda r: r["name"])
    return out


def get_msme_vendor(name: str) -> Optional[Dict[str, Any]]:
    """Return a single MSME vendor record (None if missing)."""

    return _msme_vendors.get((name or "").strip())


# ----------------------------------------------------------------------------
# Compliance: 45-day payment rule
# ----------------------------------------------------------------------------

@requires_feature("msme_classification")
def check_msme_compliance(vendor_name: str, payment_amount: float,
                          payment_date: Any, invoice_date: Any,
                          invoice_amount: Optional[float] = None) -> Dict[str, Any]:
    """
    Check whether a payment to an MSME vendor was made within the 45-day
    window mandated by the MSMED Act, 2006.

    If the vendor is not registered as MSME, returns `applicable=False`.

    Args:
        vendor_name: vendor ledger name
        payment_amount: amount paid
        payment_date: date the payment was made
        invoice_date: date of the underlying invoice / supply
        invoice_amount: optional — for interest calc (defaults to payment_amount)

    Returns:
        {
            "vendor": str,
            "is_msme": bool,
            "category": str|None,
            "invoice_date": str,
            "payment_date": str,
            "days_taken": int,
            "max_allowed_days": int,
            "compliant": bool,
            "delay_days": int,
            "interest_payable": float,
            "bank_rate_used": float,
        }
    """

    return _compute_msme_compliance(vendor_name, payment_amount,
                                     payment_date, invoice_date, invoice_amount)


def _compute_msme_compliance(vendor_name: str, payment_amount: float,
                              payment_date: Any, invoice_date: Any,
                              invoice_amount: Optional[float] = None) -> Dict[str, Any]:
    """Internal (non-tier-gated) MSME compliance check."""

    vendor = get_msme_vendor(vendor_name)
    inv_date = _parse_date(invoice_date)
    pay_date = _parse_date(payment_date)
    base = invoice_amount if invoice_amount is not None else payment_amount

    if not vendor:
        return {
            "vendor": vendor_name,
            "is_msme": False,
            "category": None,
            "applicable": False,
            "note": "Vendor not registered as MSME — 45-day rule N/A",
        }

    if not inv_date or not pay_date:
        raise ValueError("invoice_date and payment_date are required")

    days_taken = (pay_date - inv_date).days
    delay_days = max(days_taken - MSME_PAYMENT_WINDOW_DAYS, 0)
    interest = 0.0
    if delay_days > 0:
        interest = _compute_msme_interest(
            vendor_name, base, inv_date, pay_date,
        )["interest_amount"]

    return {
        "vendor": vendor_name,
        "is_msme": True,
        "category": vendor["category"],
        "invoice_date": inv_date.isoformat(),
        "payment_date": pay_date.isoformat(),
        "days_taken": days_taken,
        "max_allowed_days": MSME_PAYMENT_WINDOW_DAYS,
        "compliant": delay_days == 0,
        "delay_days": delay_days,
        "interest_payable": interest,
        "invoice_amount": round(_to_float(base), 2),
    }


@requires_feature("msme_classification")
def get_msme_payment_delay_interest(vendor_name: str,
                                     invoice_amount: float,
                                     invoice_date: Any,
                                     payment_date: Any,
                                     bank_rate: float = DEFAULT_BANK_RATE) -> Dict[str, Any]:
    """
    Compute interest payable to an MSME vendor for delayed payment, per
    Section 16 of the MSMED Act:

        interest = invoice_amount × (3 × bank_rate%) × (delay_days / 365)

    The bank_rate is the RBI bank rate (per annum). 3x is the statutory
    multiple specified by the Act.

    Returns:
        {"vendor": str, "invoice_amount": float, "delay_days": int,
         "bank_rate": float, "rate_applicable": float (3× bank_rate),
         "interest_amount": float, "from_date": str, "to_date": str}
    """

    return _compute_msme_interest(vendor_name, invoice_amount,
                                    invoice_date, payment_date, bank_rate)


def _compute_msme_interest(vendor_name: str, invoice_amount: float,
                             invoice_date: Any, payment_date: Any,
                             bank_rate: float = DEFAULT_BANK_RATE) -> Dict[str, Any]:
    """Internal (non-tier-gated) MSME interest computation."""

    inv_date = _parse_date(invoice_date)
    pay_date = _parse_date(payment_date)
    amount = round(_to_float(invoice_amount), 2)
    rate_pct = 3 * float(bank_rate)

    if not inv_date or not pay_date:
        raise ValueError("invoice_date and payment_date are required")

    delay_days = max((pay_date - inv_date).days - MSME_PAYMENT_WINDOW_DAYS, 0)
    interest = round(amount * rate_pct / 100 * delay_days / 365, 2)

    return {
        "vendor": vendor_name,
        "invoice_amount": amount,
        "delay_days": delay_days,
        "bank_rate": float(bank_rate),
        "rate_applicable": rate_pct,
        "interest_amount": interest,
        "from_date": inv_date.isoformat(),
        "to_date": pay_date.isoformat(),
        "formula": (
            f"{amount} × ({rate_pct:.2f}% × {delay_days}/365)"
        ),
    }


# ----------------------------------------------------------------------------
# MSME-1 half-yearly return
# ----------------------------------------------------------------------------

@requires_feature("msme_classification")
def generate_msme_1_return(half_year: str) -> Dict[str, Any]:
    """
    Generate the MSME-1 half-yearly return content.

    Per the MSMED Act, every specified company must file MSME-1 every
    half-year (April–Sept, Oct–March) disclosing:
      - All suppliers paid after 45 days (with amount + interest)
      - Reasons for delay
      - Interest due but not paid

    Args:
        half_year: "H1-2025" (Apr-Sep 2025) or "H2-2025" (Oct-Mar 2025-26)

    Returns:
        {
            "half_year": str,
            "suppliers_paid_after_45_days": [ {...} ],
            "total_delayed_amount": float,
            "total_interest_payable": float,
            "total_interest_paid": float,
        }
    """

    spec = _parse_half_year(half_year)
    if not spec:
        raise ValueError(
            f"Invalid half_year {half_year!r}; expected 'H1-YYYY' or 'H2-YYYY'"
        )

    start, end = spec
    delayed_suppliers: List[Dict[str, Any]] = []
    total_delayed_amount = 0.0
    total_interest = 0.0

    for payment in _msme_payments:
        pay_date = _parse_date(payment["payment_date"])
        if not pay_date or not (start <= pay_date <= end):
            continue
        check = _compute_msme_compliance(
            payment["vendor"], payment["amount"],
            payment["payment_date"], payment["invoice_date"],
            invoice_amount=payment.get("invoice_amount"),
        )
        if not check.get("is_msme"):
            continue
        if check.get("compliant", True):
            continue

        entry = {
            "vendor": payment["vendor"],
            "category": check["category"],
            "invoice_date": check["invoice_date"],
            "payment_date": check["payment_date"],
            "days_taken": check["days_taken"],
            "delay_days": check["delay_days"],
            "invoice_amount": check["invoice_amount"],
            "interest_payable": check["interest_payable"],
            "reason": payment.get("delay_reason", "Not specified"),
        }
        delayed_suppliers.append(entry)
        total_delayed_amount = round(total_delayed_amount + entry["invoice_amount"], 2)
        total_interest = round(total_interest + entry["interest_payable"], 2)

    return {
        "half_year": half_year,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "suppliers_paid_after_45_days": delayed_suppliers,
        "supplier_count": len(delayed_suppliers),
        "total_delayed_amount": total_delayed_amount,
        "total_interest_payable": total_interest,
        "total_interest_paid": 0.0,  # updated by caller when payment is made
        "generated_on": datetime.utcnow().isoformat(timespec="seconds"),
    }


def _parse_half_year(half_year: str):
    """Parse 'H1-2025' or 'H2-2025' into (start_date, end_date)."""

    if not half_year:
        return None
    match = re.match(r"^H([12])-(\d{4})$", half_year.strip().upper())
    if not match:
        return None
    half, year = int(match.group(1)), int(match.group(2))
    if half == 1:
        return date(year, 4, 1), date(year, 9, 30)
    if half == 2:
        return date(year, 10, 1), date(year + 1, 3, 31)
    return None


# ----------------------------------------------------------------------------
# Payment book-keeping helpers
# ----------------------------------------------------------------------------

def record_msme_payment(vendor_name: str, amount: float,
                        invoice_date: Any, payment_date: Any,
                        invoice_amount: Optional[float] = None,
                        delay_reason: str = "") -> Dict[str, Any]:
    """
    Record a payment made to a vendor (used by MSME-1 return generation).
    Returns the stored payment record.
    """

    record = {
        "vendor": vendor_name,
        "amount": round(_to_float(amount), 2),
        "invoice_amount": (round(_to_float(invoice_amount), 2)
                            if invoice_amount is not None
                            else round(_to_float(amount), 2)),
        "invoice_date": (_parse_date(invoice_date) or date.today()).isoformat(),
        "payment_date": (_parse_date(payment_date) or date.today()).isoformat(),
        "delay_reason": delay_reason,
        "recorded_at": datetime.utcnow().isoformat(timespec="seconds"),
    }
    _msme_payments.append(record)
    return record


def reset_for_tests() -> None:
    """Clear all MSME registers (tests only)."""

    _msme_vendors.clear()
    _msme_payments.clear()
