"""
JTech Tally Bridge - Vendor Payment Prediction

Predicts when vendors are likely to be paid based on:
- Historical payment patterns (average days to pay)
- Vendor-specific payment history
- Day-of-month patterns (e.g., always paid on 15th or month-end)
- Outstanding amount correlation with payment delay

Tier: Enterprise (ai_vendor_payment_prediction)
"""

from datetime import date, timedelta
from collections import defaultdict
from statistics import mean, median
from typing import Dict, List

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def predict_vendor_payments() -> Dict:
    """
    Predict payment dates for outstanding vendor bills.

    Returns:
        {
            "predictions": [
                {
                    "supplier": str,
                    "outstanding_amount": float,
                    "predicted_payment_date": str,
                    "confidence": str (high/medium/low),
                    "avg_payment_days": int,
                    "historical_basis": int,
                    "pattern": str,
                }
            ],
            "summary": {...},
        }
    """

    company_id = get_current_company_id()

    with get_connection() as conn:
        # Outstanding creditors
        creditors = [dict(r) for r in conn.execute(
            """SELECT name, closing_balance_amount
               FROM ledgers
               WHERE company_id = ?
                 AND parent_group = 'Sundry Creditors'
                 AND ABS(closing_balance_amount) > 0
               ORDER BY ABS(closing_balance_amount) DESC""",
            (company_id,),
        ).fetchall()]

        # Historical payment patterns per supplier
        payments = [dict(r) for r in conn.execute(
            """SELECT v.party, v.voucher_date, v.amount, v.voucher_number
               FROM vouchers v
               WHERE v.company_id = ?
                 AND v.voucher_type = 'Payment'
               ORDER BY v.party, v.voucher_date""",
            (company_id,),
        ).fetchall()]

        # Purchase dates (to calculate days-to-pay)
        purchases = [dict(r) for r in conn.execute(
            """SELECT v.party, v.voucher_date, v.amount, v.voucher_number
               FROM vouchers v
               WHERE v.company_id = ?
                 AND v.voucher_type = 'Purchase'
               ORDER BY v.party, v.voucher_date""",
            (company_id,),
        ).fetchall()]

    # Build payment history per supplier
    payment_history = _build_payment_history(purchases, payments)

    predictions = []

    for creditor in creditors:
        supplier = creditor["name"]
        outstanding = abs(creditor["closing_balance_amount"] or 0)

        if outstanding <= 0:
            continue

        history = payment_history.get(supplier, [])

        if len(history) >= 3:
            avg_days = int(mean(history))
            med_days = int(median(history))
            confidence = "high"
            pattern = _detect_pattern(history)
        elif len(history) >= 1:
            avg_days = int(mean(history))
            med_days = avg_days
            confidence = "medium"
            pattern = "limited_history"
        else:
            avg_days = 30  # default
            med_days = 30
            confidence = "low"
            pattern = "no_history"

        # Predict payment date
        today = date.today()
        predicted_date = today + timedelta(days=avg_days)

        predictions.append({
            "supplier": supplier,
            "outstanding_amount": round(outstanding, 2),
            "predicted_payment_date": predicted_date.isoformat(),
            "predicted_days_from_now": avg_days,
            "confidence": confidence,
            "avg_payment_days": avg_days,
            "median_payment_days": med_days,
            "historical_basis": len(history),
            "pattern": pattern,
        })

    # Sort by predicted payment date
    predictions.sort(key=lambda x: x["predicted_days_from_now"])

    # Summary
    total_outstanding = sum(p["outstanding_amount"] for p in predictions)
    next_7_days = sum(1 for p in predictions if p["predicted_days_from_now"] <= 7)
    next_30_days = sum(1 for p in predictions if p["predicted_days_from_now"] <= 30)

    return {
        "as_on": today.isoformat(),
        "predictions": predictions[:50],  # Top 50
        "total_suppliers": len(predictions),
        "summary": {
            "total_outstanding": round(total_outstanding, 2),
            "due_in_7_days": next_7_days,
            "due_in_30_days": next_30_days,
            "avg_payment_cycle": int(mean([p["avg_payment_days"] for p in predictions])) if predictions else 0,
        },
        "message": (
            f"{len(predictions)} suppliers with outstanding ₹{total_outstanding:,.2f}. "
            f"{next_7_days} likely to pay within 7 days, {next_30_days} within 30 days."
        ),
    }


def _build_payment_history(purchases: List[Dict],
                            payments: List[Dict]) -> Dict[str, List[int]]:
    """
    Match purchases to payments and calculate days-to-pay.

    Returns: {supplier_name: [days_to_pay_1, days_to_pay_2, ...]}
    """

    # Group by party
    purchases_by_party = defaultdict(list)
    for p in purchases:
        if p.get("party"):
            purchases_by_party[p["party"]].append(p)

    payments_by_party = defaultdict(list)
    for p in payments:
        if p.get("party"):
            payments_by_party[p["party"]].append(p)

    history = {}

    for supplier in purchases_by_party:
        supplier_purchases = sorted(purchases_by_party[supplier],
                                     key=lambda x: x["voucher_date"])
        supplier_payments = sorted(payments_by_party.get(supplier, []),
                                    key=lambda x: x["voucher_date"])

        days_list = []

        for purchase in supplier_purchases:
            p_date = _parse_date(purchase["voucher_date"])
            if not p_date:
                continue

            # Find matching payment (closest date after purchase)
            for payment in supplier_payments:
                pay_date = _parse_date(payment["voucher_date"])
                if not pay_date:
                    continue

                if pay_date >= p_date:
                    days = (pay_date - p_date).days
                    if 0 < days <= 365:  # Reasonable range
                        days_list.append(days)
                        break  # Take first matching payment

        if days_list:
            history[supplier] = days_list

    return history


def _parse_date(date_str):
    """Parse YYYYMMDD string to date object."""

    if not date_str:
        return None
    s = str(date_str).strip()
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except (ValueError, IndexError):
        return None


def _detect_pattern(days_list: List[int]) -> str:
    """Detect payment pattern from historical data."""

    if not days_list:
        return "no_pattern"

    avg = mean(days_list)
    spread = max(days_list) - min(days_list) if len(days_list) > 1 else 0

    if spread <= 5:
        return f"consistent_{int(avg)}_days"
    elif avg <= 15:
        return "quick_payer"
    elif avg <= 30:
        return "monthly_payer"
    elif avg <= 60:
        return "slow_payer"
    else:
        return "very_slow_payer"
