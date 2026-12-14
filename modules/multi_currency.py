"""
JTech Tally Bridge - Multi-currency support

Currency conversion, formatting, and forex gain/loss accounting on
settlement of foreign-currency invoices.

Design notes:
  - In-memory `FOREX_RATES` dict (per-currency → INR rate).
    Override via env var `JTB_FOREX_RATES` (JSON) or `update_rates()`.
  - `convert(amount, from, to)` chains through INR for cross conversion.
  - `get_forex_gain_loss()` compares invoice value (in invoice currency)
    converted at invoice date vs payment value converted at payment date.

Tier: Business
Feature flag: multi_currency
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

SUPPORTED_CURRENCIES: Dict[str, str] = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "AED": "د.إ",
    "SGD": "S$",
    "AUD": "A$",
    "CAD": "C$",
    "JPY": "¥",
    "CNY": "¥",
}

# Base rates (units of foreign currency → 1 INR equivalent is rate-inverse;
# here we store 1 unit of foreign currency = N INR).
# Values are indicative; production deployments should override via env or
# `update_rates()` (typically from an RBI reference rate feed).
FOREX_RATES: Dict[str, float] = {
    "INR": 1.0,
    "USD": 83.50,
    "EUR": 90.20,
    "GBP": 105.40,
    "AED": 22.75,
    "SGD": 62.10,
    "AUD": 54.85,
    "CAD": 60.95,
    "JPY": 0.55,
    "CNY": 11.60,
}


# ----------------------------------------------------------------------------
# Initialisation: pick up env override if present
# ----------------------------------------------------------------------------

def _load_env_rates() -> None:
    """Load FOREX_RATES from JTB_FOREX_RATES env var if set."""

    raw = os.getenv("JTB_FOREX_RATES")
    if not raw:
        return
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            for k, v in parsed.items():
                code = str(k).upper()
                if code not in SUPPORTED_CURRENCIES:
                    log.info("Adding custom currency %s (symbol=%s)", code, v.get("symbol", "?"))
                    SUPPORTED_CURRENCIES[code] = str(v.get("symbol", "?"))
                    FOREX_RATES[code] = float(v.get("rate", 0))
                else:
                    FOREX_RATES[code] = float(v)
            log.info("Loaded %d forex rates from JTB_FOREX_RATES env", len(parsed))
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning("Failed to parse JTB_FOREX_RATES env: %s", exc)


_load_env_rates()


# ----------------------------------------------------------------------------
# Date helpers
# ----------------------------------------------------------------------------

def _parse_date(value: Any) -> Optional[date]:
    """Parse date-ish input to a date object (None on failure)."""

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


def _currency_code(code: str) -> str:
    """Normalise currency code to upper-case string."""

    return (code or "INR").upper().strip()


# ----------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------

def _compute_rate(from_currency: str, to_currency: str,
                  on_date: Optional[Any] = None) -> float:
    """
    Internal (non-tier-gated) rate computation. Used by every other
    helper in this module so the tier check happens once at the public
    entry point instead of on every nested call.
    """

    src = _currency_code(from_currency)
    dst = _currency_code(to_currency)

    if src == dst:
        return 1.0

    src_rate = FOREX_RATES.get(src)
    dst_rate = FOREX_RATES.get(dst)

    if src_rate is None or dst_rate is None or dst_rate == 0:
        log.warning(
            "Missing forex rate for %s→%s (src=%s dst=%s); returning 1.0",
            src, dst, src_rate, dst_rate,
        )
        return 1.0

    if on_date is not None:
        log.debug("Historical rates not stored; using latest for %s→%s", src, dst)

    return src_rate / dst_rate


@requires_feature("multi_currency")
def get_rate(from_currency: str, to_currency: str,
             on_date: Optional[Any] = None) -> float:
    """
    Get exchange rate from one currency to another.

    The implementation stores rates in INR terms (1 unit of currency = N INR)
    and computes cross rates via:
        rate(from, to) = rate_to_inr(from) / rate_to_inr(to)

    Args:
        from_currency, to_currency: ISO 4217 codes (e.g. "USD", "INR")
        on_date: reserved for historical-rate lookup; not currently
            stored so the latest rate is returned regardless.

    Returns:
        Conversion rate as a float. Falls back to 1.0 if either currency
        is unknown (so callers don't crash on missing data).
    """

    return _compute_rate(from_currency, to_currency, on_date)


def update_rates(rates_dict: Dict[str, float]) -> Dict[str, float]:
    """
    Update the in-memory FOREX_RATES dict with the provided values.

    Args:
        rates_dict: {currency_code: rate_in_inr}

    Returns:
        The updated FOREX_RATES dict (live reference; mutate with care).
    """

    if not isinstance(rates_dict, dict):
        raise TypeError("rates_dict must be a dict of {currency_code: rate}")

    for code, rate in rates_dict.items():
        c = _currency_code(code)
        try:
            FOREX_RATES[c] = float(rate)
        except (TypeError, ValueError):
            log.warning("Skipped invalid forex rate %r for %s", rate, c)

    FOREX_RATES["INR"] = 1.0  # always anchor
    log.info("Forex rates updated: %d currencies", len(rates_dict))
    return FOREX_RATES


@requires_feature("multi_currency")
def convert(amount: float, from_currency: str, to_currency: str,
            on_date: Optional[Any] = None) -> float:
    """
    Convert an amount from one currency to another.

    Returns a float rounded to 2 decimal places.
    """

    rate = _compute_rate(from_currency, to_currency, on_date)
    try:
        value = float(amount or 0) * rate
    except (TypeError, ValueError):
        log.warning("Invalid amount %r for conversion", amount)
        return 0.0
    return round(value, 2)


def _convert_internal(amount: float, from_currency: str, to_currency: str,
                       on_date: Optional[Any] = None) -> float:
    """Internal conversion using `_compute_rate` (no tier check)."""

    rate = _compute_rate(from_currency, to_currency, on_date)
    try:
        value = float(amount or 0) * rate
    except (TypeError, ValueError):
        log.warning("Invalid amount %r for conversion", amount)
        return 0.0
    return round(value, 2)


def format_currency(amount: float, currency: str = "INR") -> str:
    """
    Format a numeric amount with the appropriate currency symbol and
    thousand separators.

    Examples:
        format_currency(1180.0, "INR") → "₹1,180.00"
        format_currency(99.5, "USD")   → "$99.50"
        format_currency(12000, "JPY")  → "¥12,000" (no decimals for JPY)
    """

    code = _currency_code(currency)
    symbol = SUPPORTED_CURRENCIES.get(code, code + " ")
    try:
        value = float(amount or 0)
    except (TypeError, ValueError):
        value = 0.0

    if code == "JPY":
        # JPY conventionally has no minor unit
        return f"{symbol}{int(round(value)):,}"
    return f"{symbol}{value:,.2f}"


@requires_feature("multi_currency")
def get_forex_gain_loss(invoice_amount: float, invoice_currency: str,
                        payment_amount: float, payment_currency: str,
                        invoice_date: Any, payment_date: Any) -> Dict[str, Any]:
    """
    Compute forex gain/loss on settlement of a foreign-currency invoice.

    The reference is the INR value of the invoice at the invoice date.
    The actual is the INR value of the payment at the payment date.
    Gain = actual − reference (positive = gain, negative = loss).

    Supports the same-currency case (no forex gain/loss) and the
    cross-currency case (where the payment is in a different currency).

    Returns:
        {
            "invoice_value_inr": float,
            "payment_value_inr": float,
            "gain_loss": float,            # positive = gain, negative = loss
            "type": "gain"|"loss"|"none",
            "invoice_currency": str,
            "payment_currency": str,
            "invoice_date": str,
            "payment_date": str,
        }
    """

    inv_value = _convert_internal(invoice_amount, invoice_currency, "INR", invoice_date)
    pay_value = _convert_internal(payment_amount, payment_currency, "INR", payment_date)

    gain_loss = round(pay_value - inv_value, 2)
    if abs(gain_loss) < 0.01:
        kind = "none"
    elif gain_loss > 0:
        kind = "gain"
    else:
        kind = "loss"

    return {
        "invoice_value_inr": inv_value,
        "payment_value_inr": pay_value,
        "gain_loss": gain_loss,
        "type": kind,
        "invoice_currency": _currency_code(invoice_currency),
        "payment_currency": _currency_code(payment_currency),
        "invoice_date": str(_parse_date(invoice_date) or invoice_date or ""),
        "payment_date": str(_parse_date(payment_date) or payment_date or ""),
    }


@requires_feature("multi_currency")
def record_forex_voucher(invoice_id: str, gain_loss: float,
                          settlement_date: Any) -> Dict[str, Any]:
    """
    Build a forex gain/loss journal voucher for an invoice settlement.

    Convention (Ind AS 21 / IAS 21):
      - Gain: Dr Bank (or receivable) / Cr Forex Gain
      - Loss: Dr Forex Loss / Cr Bank (or payable)

    The returned dict is compatible with `core.tally_writer.create_voucher()`.

    Args:
        invoice_id: invoice identifier (used in narration)
        gain_loss: signed INR amount (positive = gain, negative = loss)
        settlement_date: date or YYYYMMDD string
    """

    settled = _parse_date(settlement_date)
    voucher_date = (settled or date.today()).strftime("%Y%m%d")
    amount = abs(round(float(gain_loss or 0), 2))

    if amount < 0.01:
        return {
            "voucher_type": "Journal",
            "voucher_number": f"FX-{invoice_id}",
            "voucher_date": voucher_date,
            "narration": f"No forex gain/loss for invoice {invoice_id}",
            "amount": 0.0,
            "ledger_allocations": [],
            "inventory_allocations": [],
            "note": "no_forex_impact",
        }

    if gain_loss > 0:
        debit_ledger = "Bank A/C"
        credit_ledger = "Forex Gain"
        narration = (f"Forex gain on settlement of invoice {invoice_id} "
                     f"dated {voucher_date}")
    else:
        debit_ledger = "Forex Loss"
        credit_ledger = "Bank A/C"
        narration = (f"Forex loss on settlement of invoice {invoice_id} "
                     f"dated {voucher_date}")

    return {
        "voucher_type": "Journal",
        "voucher_number": f"FX-{invoice_id}",
        "voucher_date": voucher_date,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": debit_ledger, "amount": amount},
            {"ledger": credit_ledger, "amount": -amount},
        ],
        "inventory_allocations": [],
        "invoice_id": str(invoice_id),
        "gain_loss_type": "gain" if gain_loss > 0 else "loss",
    }


# ----------------------------------------------------------------------------
# Convenience helpers
# ----------------------------------------------------------------------------

def list_supported_currencies() -> Dict[str, Dict[str, Any]]:
    """Return code → {symbol, rate_to_inr} for every supported currency."""

    return {
        code: {
            "symbol": symbol,
            "rate_to_inr": FOREX_RATES.get(code, 1.0 if code == "INR" else None),
        }
        for code, symbol in SUPPORTED_CURRENCIES.items()
    }


def is_supported(currency: str) -> bool:
    """True if the currency code is in SUPPORTED_CURRENCIES."""

    return _currency_code(currency) in SUPPORTED_CURRENCIES
