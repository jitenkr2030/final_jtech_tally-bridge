"""
JTech Tally Bridge - Equalisation Levy calculator

Equalisation Levy (EL) is charged @ 2% on the consideration received by a
non-resident e-commerce operator / service provider for:

  - online advertisement
  - any provision for digital advertising space or facilities
  - any other specified digital service (post 1-Apr-2020 expansion)

Key rules:
  - Threshold: aggregate consideration > ₹1,00,000 in a FY triggers levy.
    If below threshold, no levy is payable (but transactions still need
    to be reported).
  - Rate: 2% on gross consideration (in INR equivalent).
  - Currency conversion at RBI reference rate on transaction date (or
    exchange_rate supplied per transaction).
  - Surcharge / cess: NOT applicable on Equalisation Levy.
  - Levy is NOT deductible as business expense u/s 40 (unless specifically
    allowed) - flagged for downstream accounting.

Tier: Enterprise
Feature flag: equalisation_levy
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EQUALISATION_LEVY_RATE = 0.02                # 2%
AGGREGATE_THRESHOLD_INR = 1_00_000.0         # ₹1,00,000 per FY
DEFAULT_FX_RATE = 83.0                       # fallback USD→INR rate

# Specified service categories (Sec 165 / 165A of Finance Act 2016)
SPECIFIED_SERVICE_CATEGORIES = {
    "online_advertising": "Online advertisement",
    "digital_advertising_space": "Provision for digital advertising space / facilities",
    "any_other_specified_digital_service": "Any other specified digital service (post Apr-2020)",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_float(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _round2(value: float) -> float:
    return round(value, 2)


def _parse_date(value: Any) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, datetime):
        return value.date()
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _classify_service(description: str) -> str:
    """Classify a free-text service description into one of the three buckets."""

    desc = (description or "").lower()
    if "advert" in desc and ("space" in desc or "facilit" in desc):
        return "digital_advertising_space"
    if "advert" in desc:
        return "online_advertising"
    # Anything else falls under the post-Apr-2020 expanded definition
    return "any_other_specified_digital_service"


def _normalize_country(country: Any) -> str:
    return str(country or "UNKNOWN").strip().upper()


def _normalize_vendor(vendor: Any) -> str:
    return str(vendor or "UNKNOWN").strip()


# ---------------------------------------------------------------------------
# Main calculator
# ---------------------------------------------------------------------------

@requires_feature("equalisation_levy")
def calculate_equalisation_levy(
    financial_year: str,
    transactions: Optional[List[Dict[str, Any]]] = None,
    rate: float = EQUALISATION_LEVY_RATE,
    threshold: float = AGGREGATE_THRESHOLD_INR,
    default_fx_rate: float = DEFAULT_FX_RATE,
) -> Dict[str, Any]:
    """
    Calculate Equalisation Levy for the financial year.

    Args:
        financial_year: e.g. '2024-25'
        transactions: list of dicts each containing::

            {
                "date": "2024-05-10",          # ISO or DD/MM/YYYY
                "vendor": "Google Ireland",
                "country": "Ireland",
                "service_description": "Online advertisement - Google Ads",
                "amount": 12000.0,             # in original currency
                "currency": "USD",
                "exchange_rate": 83.20,        # optional; falls back to default
            }

        rate: levy rate (default 2%).
        threshold: aggregate INR threshold below which levy is ₹0.
        default_fx_rate: FX rate used when transaction doesn't supply one.

    Returns:
        dict with keys::

            {
                "financial_year": "...",
                "rate": 0.02,
                "threshold": 100000.0,
                "threshold_breached": bool,
                "transactions_count": int,
                "total_amount_original_currency": float,
                "total_amount_usd": float,
                "total_amount_inr": float,
                "levy_payable": float,
                "levy_payable_before_threshold_check": float,
                "vendor_summary": [
                    {"vendor": "...", "country": "...",
                     "transactions_count": int, "taxable_amount_inr": float,
                     "levy_amount": float},
                    ...
                ],
                "country_summary": [
                    {"country": "...", "transactions_count": int,
                     "taxable_amount_inr": float, "levy_amount": float},
                    ...
                ],
                "category_summary": [
                    {"category": "...", "description": "...",
                     "transactions_count": int,
                     "taxable_amount_inr": float, "levy_amount": float},
                    ...
                ],
                "transactions": [...],          # processed rows
                "generated_at": "ISO timestamp"
            }
    """

    financial_year = financial_year or ""
    transactions = list(transactions or [])

    log.info(
        "Equalisation Levy calc: FY=%s transactions=%d rate=%.4f threshold=%.2f",
        financial_year, len(transactions), rate, threshold,
    )

    processed: List[Dict[str, Any]] = []
    total_original = 0.0
    total_usd = 0.0
    total_inr = 0.0

    vendor_acc: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"country": "", "transactions_count": 0,
                 "taxable_amount_inr": 0.0}
    )
    country_acc: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"transactions_count": 0, "taxable_amount_inr": 0.0}
    )
    category_acc: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"description": "", "transactions_count": 0,
                 "taxable_amount_inr": 0.0}
    )

    currency_totals: Dict[str, float] = defaultdict(float)

    for idx, raw in enumerate(transactions, start=1):
        if not isinstance(raw, dict):
            log.warning("Transaction #%d skipped: not a dict", idx)
            continue

        txn_date = _parse_date(raw.get("date"))
        vendor = _normalize_vendor(raw.get("vendor"))
        country = _normalize_country(raw.get("country"))
        description = str(raw.get("service_description") or "").strip()
        category = _classify_service(description)
        amount = _safe_float(raw.get("amount"))
        currency = str(raw.get("currency") or "INR").strip().upper()
        fx_rate = _safe_float(raw.get("exchange_rate"))
        if fx_rate <= 0:
            if currency == "INR":
                fx_rate = 1.0
            else:
                fx_rate = default_fx_rate

        amount_inr = amount * fx_rate if currency != "INR" else amount
        # USD-equivalent (for reporting): use fx_rate against USD if available;
        # else approximate using default_fx_rate against INR.
        if currency == "USD":
            amount_usd = amount
        elif currency == "INR":
            amount_usd = amount / default_fx_rate if default_fx_rate else 0.0
        else:
            # convert INR → USD using default rate
            amount_usd = amount_inr / default_fx_rate if default_fx_rate else 0.0

        processed.append({
            "sno": idx,
            "date": txn_date.isoformat() if txn_date else "",
            "vendor": vendor,
            "country": country,
            "service_description": description,
            "service_category": category,
            "amount_original": _round2(amount),
            "currency": currency,
            "exchange_rate": _round2(fx_rate),
            "amount_inr": _round2(amount_inr),
            "amount_usd": _round2(amount_usd),
            "levy_rate": rate,
        })

        total_original += amount
        total_usd += amount_usd
        total_inr += amount_inr
        currency_totals[currency] += amount

        # Vendor aggregation
        v = vendor_acc[vendor]
        if not v["country"]:
            v["country"] = country
        v["transactions_count"] += 1
        v["taxable_amount_inr"] = _round2(v["taxable_amount_inr"] + amount_inr)

        # Country aggregation
        c = country_acc[country]
        c["transactions_count"] += 1
        c["taxable_amount_inr"] = _round2(c["taxable_amount_inr"] + amount_inr)

        # Category aggregation
        cat = category_acc[category]
        cat["description"] = SPECIFIED_SERVICE_CATEGORIES.get(category, category)
        cat["transactions_count"] += 1
        cat["taxable_amount_inr"] = _round2(cat["taxable_amount_inr"] + amount_inr)

    # Threshold check
    threshold_breached = total_inr > threshold
    levy_payable_gross = _round2(total_inr * rate)
    levy_payable = levy_payable_gross if threshold_breached else 0.0

    # Build vendor summary
    vendor_summary: List[Dict[str, Any]] = []
    for vendor, acc in sorted(vendor_acc.items()):
        taxable = acc["taxable_amount_inr"]
        vendor_summary.append({
            "vendor": vendor,
            "country": acc["country"],
            "transactions_count": acc["transactions_count"],
            "taxable_amount_inr": taxable,
            "levy_amount": _round2(taxable * rate) if threshold_breached else 0.0,
        })

    # Build country summary
    country_summary: List[Dict[str, Any]] = []
    for country, acc in sorted(country_acc.items()):
        taxable = acc["taxable_amount_inr"]
        country_summary.append({
            "country": country,
            "transactions_count": acc["transactions_count"],
            "taxable_amount_inr": taxable,
            "levy_amount": _round2(taxable * rate) if threshold_breached else 0.0,
        })

    # Build category summary
    category_summary: List[Dict[str, Any]] = []
    for category, acc in sorted(category_acc.items()):
        taxable = acc["taxable_amount_inr"]
        category_summary.append({
            "category": category,
            "description": acc["description"],
            "transactions_count": acc["transactions_count"],
            "taxable_amount_inr": taxable,
            "levy_amount": _round2(taxable * rate) if threshold_breached else 0.0,
        })

    return {
        "financial_year": financial_year,
        "rate": rate,
        "threshold": threshold,
        "threshold_breached": threshold_breached,
        "transactions_count": len(processed),
        "total_amount_original_currency": _round2(total_original),
        "total_amount_usd": _round2(total_usd),
        "total_amount_inr": _round2(total_inr),
        "levy_payable": levy_payable,
        "levy_payable_before_threshold_check": levy_payable_gross,
        "currency_breakup": {k: _round2(v) for k, v in currency_totals.items()},
        "vendor_summary": vendor_summary,
        "country_summary": country_summary,
        "category_summary": category_summary,
        "transactions": processed,
        "notes": [
            "Equalisation Levy is not deductible as business expense u/s 40 of IT Act.",
            "Surcharge and cess are NOT applicable on Equalisation Levy.",
            "Levy is payable only when aggregate INR consideration exceeds threshold.",
        ],
        "generated_at": datetime.utcnow().isoformat(),
        "is_json_serializable": True,
    }


# ---------------------------------------------------------------------------
# Convenience helpers
# ---------------------------------------------------------------------------

def is_specified_service(description: str) -> bool:
    """Return True if the description maps to any specified service bucket."""

    return bool(_classify_service(description))


def get_threshold_status(financial_year: str, transactions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Quick helper to check whether the aggregate threshold has been breached."""

    result = calculate_equalisation_levy(financial_year, transactions)
    return {
        "financial_year": financial_year,
        "aggregate_inr": result["total_amount_inr"],
        "threshold": result["threshold"],
        "threshold_breached": result["threshold_breached"],
        "levy_payable": result["levy_payable"],
        "transactions_count": result["transactions_count"],
    }
