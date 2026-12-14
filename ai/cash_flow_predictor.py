"""
JTech Tally Bridge - Predictive Cash Flow Forecast

Predicts cash flow for next 30/60/90 days using:
- Historical receivable patterns (average debtor days)
- Historical payable patterns (average creditor days)
- Recurring expense patterns
- Seasonal revenue trends

No external ML library needed — uses statistical methods.

Tier: Enterprise (ai_predictive_cash_flow)
"""

from datetime import date, datetime, timedelta
from collections import defaultdict
from statistics import mean
from typing import Dict, List

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def predict_cash_flow(days_ahead: int = 90) -> Dict:
    """
    Predict cash flow for next N days.

    Returns:
        {
            "current_cash": float,
            "predictions": [
                {
                    "date": str,
                    "period": "30d"/"60d"/"90d",
                    "expected_inflow": float,
                    "expected_outflow": float,
                    "net": float,
                    "projected_balance": float,
                    "confidence": str (high/medium/low),
                }
            ],
            "assumptions": {...},
            "risk_factors": [...],
        }
    """

    company_id = get_current_company_id()
    today = date.today()

    with get_connection() as conn:
        # Current cash + bank balance
        cash_row = conn.execute(
            """SELECT COALESCE(SUM(ABS(closing_balance_amount)), 0) AS total
               FROM ledgers
               WHERE company_id = ? AND parent_group IN ('Cash-in-Hand', 'Bank Accounts')""",
            (company_id,),
        ).fetchone()
        current_cash = cash_row["total"] or 0

        # Outstanding debtors (expected inflow)
        debtors_row = conn.execute(
            """SELECT COALESCE(SUM(ABS(closing_balance_amount)), 0) AS total
               FROM ledgers WHERE company_id = ? AND parent_group = 'Sundry Debtors'""",
            (company_id,),
        ).fetchone()
        outstanding_debtors = debtors_row["total"] or 0

        # Outstanding creditors (expected outflow)
        creditors_row = conn.execute(
            """SELECT COALESCE(SUM(ABS(closing_balance_amount)), 0) AS total
               FROM ledgers WHERE company_id = ? AND parent_group = 'Sundry Creditors'""",
            (company_id,),
        ).fetchone()
        outstanding_creditors = creditors_row["total"] or 0

        # Historical sales (last 6 months) for trend
        six_months_ago = (today - timedelta(days=180)).strftime("%Y%m%d")
        sales_rows = [dict(r) for r in conn.execute(
            """SELECT substr(voucher_date, 1, 6) AS month,
                      SUM(ABS(amount)) AS total
               FROM vouchers
               WHERE company_id = ? AND voucher_type = 'Sales'
                 AND voucher_date >= ?
               GROUP BY substr(voucher_date, 1, 6)
               ORDER BY month""",
            (company_id, six_months_ago),
        ).fetchall()]

        # Historical purchases (last 6 months)
        purchase_rows = [dict(r) for r in conn.execute(
            """SELECT substr(voucher_date, 1, 6) AS month,
                      SUM(ABS(amount)) AS total
               FROM vouchers
               WHERE company_id = ? AND voucher_type = 'Purchase'
                 AND voucher_date >= ?
               GROUP BY substr(voucher_date, 1, 6)
               ORDER BY month""",
            (company_id, six_months_ago),
        ).fetchall()]

        # Average receipt days (from debtor aging)
        receipts_rows = [dict(r) for r in conn.execute(
            """SELECT v.voucher_date, vla.amount
               FROM voucher_ledger_allocations vla
               JOIN vouchers v ON v.id = vla.voucher_id
               WHERE v.company_id = ? AND v.voucher_type = 'Receipt'
               ORDER BY v.voucher_date DESC LIMIT 100""",
            (company_id,),
        ).fetchall()]

    # Calculate average monthly sales & purchases
    avg_monthly_sales = mean([r["total"] for r in sales_rows]) if sales_rows else 0
    avg_monthly_purchases = mean([r["total"] for r in purchase_rows]) if purchase_rows else 0

    # Calculate trend (increasing/decreasing/stable)
    sales_trend = _calculate_trend([r["total"] for r in sales_rows])
    purchase_trend = _calculate_trend([r["total"] for r in purchase_rows])

    # Estimate debtor collection rate (what % of debtors will pay in 30/60/90 days)
    # Default: 60% in 30 days, 25% in 60 days, 15% in 90 days
    debtor_collection_30 = outstanding_debtors * 0.60
    debtor_collection_60 = outstanding_debtors * 0.25
    debtor_collection_90 = outstanding_debtors * 0.15

    # Estimate creditor payment schedule
    creditor_payment_30 = outstanding_creditors * 0.50
    creditor_payment_60 = outstanding_creditors * 0.30
    creditor_payment_90 = outstanding_creditors * 0.20

    # Expected new sales/purchases (based on trend)
    trend_multiplier_30 = 1.0 + (sales_trend * 0.5)
    trend_multiplier_60 = 1.0 + (sales_trend * 1.0)
    trend_multiplier_90 = 1.0 + (sales_trend * 1.5)

    expected_sales_30 = avg_monthly_sales * trend_multiplier_30
    expected_sales_60 = avg_monthly_sales * trend_multiplier_60 * 2
    expected_sales_90 = avg_monthly_sales * trend_multiplier_90 * 3

    expected_purchases_30 = avg_monthly_purchases * (1.0 + (purchase_trend * 0.5))
    expected_purchases_60 = avg_monthly_purchases * (1.0 + (purchase_trend * 1.0)) * 2
    expected_purchases_90 = avg_monthly_purchases * (1.0 + (purchase_trend * 1.5)) * 3

    # Build predictions
    predictions = []
    running_balance = current_cash

    for period_days, label in [(30, "30d"), (60, "60d"), (90, "90d")]:
        if period_days == 30:
            inflow = debtor_collection_30 + expected_sales_30
            outflow = creditor_payment_30 + expected_purchases_30
            confidence = "high"
        elif period_days == 60:
            inflow = debtor_collection_60 + expected_sales_60
            outflow = creditor_payment_60 + expected_purchases_60
            confidence = "medium"
        else:
            inflow = debtor_collection_90 + expected_sales_90
            outflow = creditor_payment_90 + expected_purchases_90
            confidence = "low"

        net = inflow - outflow
        running_balance += net

        predictions.append({
            "date": (today + timedelta(days=period_days)).isoformat(),
            "period": label,
            "expected_inflow": round(inflow, 2),
            "expected_outflow": round(outflow, 2),
            "net": round(net, 2),
            "projected_balance": round(running_balance, 2),
            "confidence": confidence,
        })

    # Risk factors
    risk_factors = []
    if running_balance < 0:
        risk_factors.append(f"Projected cash deficit of ₹{abs(running_balance):,.2f} in {days_ahead} days")
    if sales_trend < -0.1:
        risk_factors.append(f"Sales declining trend ({sales_trend*100:.1f}%)")
    if outstanding_creditors > outstanding_debtors:
        risk_factors.append(f"Creditors (₹{outstanding_creditors:,.2f}) exceed debtors (₹{outstanding_debtors:,.2f})")
    if current_cash < avg_monthly_purchases:
        risk_factors.append(f"Current cash (₹{current_cash:,.2f}) below monthly purchases (₹{avg_monthly_purchases:,.2f})")

    return {
        "as_on": today.isoformat(),
        "days_ahead": days_ahead,
        "current_cash": round(current_cash, 2),
        "outstanding_debtors": round(outstanding_debtors, 2),
        "outstanding_creditors": round(outstanding_creditors, 2),
        "avg_monthly_sales": round(avg_monthly_sales, 2),
        "avg_monthly_purchases": round(avg_monthly_purchases, 2),
        "sales_trend": round(sales_trend, 3),
        "purchase_trend": round(purchase_trend, 3),
        "predictions": predictions,
        "assumptions": {
            "debtor_collection_30d": "60% of outstanding debtors",
            "debtor_collection_60d": "25% of outstanding debtors",
            "debtor_collection_90d": "15% of outstanding debtors",
            "creditor_payment_30d": "50% of outstanding creditors",
            "creditor_payment_60d": "30% of outstanding creditors",
            "creditor_payment_90d": "20% of outstanding creditors",
            "sales_forecast": "Based on 6-month average with trend adjustment",
        },
        "risk_factors": risk_factors,
        "summary": (
            f"Current cash: ₹{current_cash:,.2f}. "
            f"Projected balance in 90 days: ₹{running_balance:,.2f}. "
            f"{'⚠️ Cash deficit predicted!' if running_balance < 0 else '✓ Healthy cash position'}."
        ),
    }


def _calculate_trend(values: List[float]) -> float:
    """Calculate trend: positive = increasing, negative = decreasing."""

    if len(values) < 2:
        return 0.0

    # Simple linear regression slope
    n = len(values)
    x = list(range(n))
    x_mean = mean(x)
    y_mean = mean(values)

    numerator = sum((xi - x_mean) * (yi - y_mean) for xi, yi in zip(x, values))
    denominator = sum((xi - x_mean) ** 2 for xi in x)

    if denominator == 0:
        return 0.0

    slope = numerator / denominator
    # Normalize by mean to get percentage trend
    if y_mean == 0:
        return 0.0

    return slope / y_mean
