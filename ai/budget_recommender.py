"""
JTech Tally Bridge - Budget Recommendations

Suggests budget for next financial year based on historical data:
- Previous year actual spend per ledger
- Month-wise distribution pattern
- Growth trend adjustment
- Seasonal factors

Tier: Enterprise (ai_budget_recommendations)
"""

from datetime import date, timedelta
from collections import defaultdict
from statistics import mean
from typing import Dict, List

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def recommend_budget(financial_year: str = None) -> Dict:
    """
    Recommend budget for next FY based on historical data.

    Args:
        financial_year: e.g. "2025-26" (the FY to budget for)

    Returns:
        {
            "target_fy": str,
            "basis_fy": str,
            "recommendations": [
                {
                    "ledger": str,
                    "parent_group": str,
                    "previous_actual": float,
                    "recommended_budget": float,
                    "growth_factor": float,
                    "monthly_distribution": [...],
                    "confidence": str,
                }
            ],
            "total_recommended": float,
        }
    """

    company_id = get_current_company_id()

    # Determine target FY and basis FY
    today = date.today()
    if today.month >= 4:
        current_fy = f"{today.year}-{str(today.year + 1)[-2:]}"
    else:
        current_fy = f"{today.year - 1}-{str(today.year)[-2:]}"

    target_fy = financial_year or current_fy

    # Parse basis FY (previous year)
    try:
        basis_year = int(target_fy[:4]) - 1
        basis_fy = f"{basis_year}-{str(basis_year + 1)[-2:]}"
    except (ValueError, IndexError):
        basis_fy = current_fy

    # Calculate date range for basis FY
    basis_start = f"{basis_year}0401"
    basis_end = f"{basis_year + 1}0331"

    with get_connection() as conn:
        # Per-ledger actuals for basis FY
        ledger_actuals = [dict(r) for r in conn.execute(
            """SELECT vla.ledger AS ledger,
                      l.parent_group AS parent_group,
                      SUM(ABS(vla.amount)) AS total_amount,
                      COUNT(*) AS entry_count
               FROM voucher_ledger_allocations vla
               JOIN vouchers v ON v.id = vla.voucher_id
               LEFT JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                                 AND l.company_id = v.company_id
               WHERE v.company_id = ?
                 AND v.voucher_date >= ?
                 AND v.voucher_date <= ?
               GROUP BY vla.ledger, l.parent_group
               ORDER BY total_amount DESC""",
            (company_id, basis_start, basis_end),
        ).fetchall()]

        # Monthly distribution per ledger
        monthly_data = [dict(r) for r in conn.execute(
            """SELECT vla.ledger AS ledger,
                      substr(v.voucher_date, 1, 6) AS month,
                      SUM(ABS(vla.amount)) AS amount
               FROM voucher_ledger_allocations vla
               JOIN vouchers v ON v.id = vla.voucher_id
               WHERE v.company_id = ?
                 AND v.voucher_date >= ?
                 AND v.voucher_date <= ?
               GROUP BY vla.ledger, substr(v.voucher_date, 1, 6)
               ORDER BY vla.ledger, month""",
            (company_id, basis_start, basis_end),
        ).fetchall()]

        # Revenue trend (last 2 years)
        revenue_rows = [dict(r) for r in conn.execute(
            """SELECT substr(v.voucher_date, 1, 4) AS year,
                      SUM(ABS(v.amount)) AS revenue
               FROM vouchers v
               JOIN voucher_ledger_allocations vla ON vla.voucher_id = v.id
               JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                             AND l.company_id = v.company_id
               WHERE v.company_id = ?
                 AND l.parent_group = 'Sales Accounts'
               GROUP BY substr(v.voucher_date, 1, 4)
               ORDER BY year""",
            (company_id,),
        ).fetchall()]

    # Calculate growth trend
    growth_factor = _calculate_growth(revenue_rows)

    # Build recommendations
    monthly_by_ledger = defaultdict(dict)
    for m in monthly_data:
        monthly_by_ledger[m["ledger"]][m["month"]] = m["amount"]

    recommendations = []
    total_recommended = 0

    for actual in ledger_actuals[:50]:  # Top 50 ledgers
        ledger = actual["ledger"]
        previous_amount = actual["total_amount"]
        parent_group = actual.get("parent_group", "")

        # Adjust by growth factor (capped at ±30%)
        adjusted_growth = max(-0.3, min(0.3, growth_factor))
        recommended = previous_amount * (1 + adjusted_growth)

        # Confidence based on data volume
        entry_count = actual["entry_count"]
        if entry_count >= 20:
            confidence = "high"
        elif entry_count >= 5:
            confidence = "medium"
        else:
            confidence = "low"

        # Monthly distribution (12 months)
        months = monthly_by_ledger.get(ledger, {})
        monthly_dist = []
        for month_num in range(1, 13):
            month_key = f"{basis_year}{month_num:02d}" if month_num >= 4 else f"{basis_year + 1}{month_num:02d}"
            month_amount = months.get(month_key, 0)
            if previous_amount > 0:
                month_pct = (month_amount / previous_amount) if month_amount > 0 else 1/12
            else:
                month_pct = 1/12
            monthly_dist.append({
                "month": month_num,
                "percentage": round(month_pct * 100, 1),
                "recommended_amount": round(recommended * month_pct, 2),
            })

        recommendations.append({
            "ledger": ledger,
            "parent_group": parent_group,
            "previous_actual": round(previous_amount, 2),
            "recommended_budget": round(recommended, 2),
            "growth_factor": round(adjusted_growth * 100, 1),
            "entry_count": entry_count,
            "confidence": confidence,
            "monthly_distribution": monthly_dist,
        })

        total_recommended += recommended

    return {
        "target_fy": target_fy,
        "basis_fy": basis_fy,
        "growth_factor": round(growth_factor * 100, 1),
        "recommendations": recommendations,
        "total_recommended": round(total_recommended, 2),
        "total_ledgers": len(ledger_actuals),
        "shown": len(recommendations),
        "assumptions": {
            "basis": f"Previous FY ({basis_fy}) actuals",
            "growth_adjustment": f"{'+' if growth_factor > 0 else ''}{growth_factor*100:.1f}% based on revenue trend",
            "cap": "Growth capped at ±30%",
            "monthly": "Based on historical monthly distribution",
        },
        "message": (
            f"Budget recommendations for FY {target_fy} based on FY {basis_fy} actuals. "
            f"Growth adjustment: {'+' if growth_factor > 0 else ''}{growth_factor*100:.1f}%. "
            f"Total recommended: ₹{total_recommended:,.2f}."
        ),
    }


def _calculate_growth(revenue_rows: List[Dict]) -> float:
    """Calculate year-over-year revenue growth rate."""

    if len(revenue_rows) < 2:
        return 0.05  # Default 5% growth

    # Sort by year
    sorted_rows = sorted(revenue_rows, key=lambda x: x["year"])

    growth_rates = []
    for i in range(1, len(sorted_rows)):
        prev = sorted_rows[i-1]["revenue"]
        curr = sorted_rows[i]["revenue"]
        if prev > 0:
            growth_rates.append((curr - prev) / prev)

    if not growth_rates:
        return 0.05

    avg_growth = mean(growth_rates)
    # Cap at reasonable range
    return max(-0.5, min(1.0, avg_growth))
