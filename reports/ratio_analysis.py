"""
JTech Tally Bridge - Financial ratio analysis

Calculates key financial ratios from balance sheet + P&L data:

Liquidity ratios:
- Current ratio = Current Assets / Current Liabilities
- Quick ratio = (Current Assets - Inventory) / Current Liabilities

Leverage ratios:
- Debt-Equity ratio = Total Liabilities / Equity
- Debt ratio = Total Liabilities / Total Assets

Profitability ratios:
- Gross margin = Gross Profit / Revenue
- Net margin = Net Profit / Revenue
- Return on Equity = Net Profit / Equity

Activity ratios:
- Inventory turnover = COGS / Average Inventory
- Debtor days = (Sundry Debtors / Revenue) * 365
- Creditor days = (Sundry Creditors / Purchases) * 365

Tier: Pro
Feature flag: ratio_analysis
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.repositories.voucher_repo import save_report_snapshot
from reports.balance_sheet import generate_balance_sheet
from reports.profit_loss import generate_profit_loss
from reports.common import classify_group
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def _safe_divide(numerator, denominator):
    if denominator in (0, None) or numerator is None:
        return None
    return numerator / denominator


def generate_ratio_analysis(as_on=None, period_from=None, period_to=None) -> dict:
    """
    Generate financial ratio analysis.

    Args:
        as_on: balance sheet date (default today)
        period_from: P&L start (default FY start)
        period_to: P&L end (default as_on)
    """

    company_id = get_current_company_id()

    today = date.today()
    if as_on is None:
        as_on = today
    if period_to is None:
        period_to = as_on
    if period_from is None:
        if period_to.month >= 4:
            period_from = date(period_to.year, 4, 1)
        else:
            period_from = date(period_to.year - 1, 4, 1)

    # Get balance sheet + P&L
    bs = generate_balance_sheet(as_on)
    pl = generate_profit_loss(period_from, period_to)

    assets_total = bs["assets_total"]
    liabilities_total = bs["liabilities_total"]
    equity_total = bs["equity_total"]
    revenue = pl["income_total"]
    expenses = pl["expense_total"]
    net_profit = pl["net_profit"]

    # Get inventory value (Stock-in-Hand group)
    inventory_value = 0.0
    debtors_value = 0.0
    creditors_value = 0.0

    with get_connection() as conn:
        inv = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ? AND parent_group = 'Stock-in-Hand'
            """,
            (company_id,),
        ).fetchone()
        inventory_value = inv["total"] or 0 if inv else 0

        debtors = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ? AND parent_group = 'Sundry Debtors'
            """,
            (company_id,),
        ).fetchone()
        debtors_value = debtors["total"] or 0 if debtors else 0

        creditors = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ? AND parent_group = 'Sundry Creditors'
            """,
            (company_id,),
        ).fetchone()
        creditors_value = creditors["total"] or 0 if creditors else 0

        purchases = conn.execute(
            """
            SELECT SUM(ABS(vla.amount)) AS total
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group = 'Purchase Accounts'
            """,
            (company_id,
             period_from.strftime("%Y%m%d"),
             period_to.strftime("%Y%m%d")),
        ).fetchone()
        purchases_total = purchases["total"] or 0 if purchases else 0

    # Calculate ratios
    current_ratio = _safe_divide(assets_total, liabilities_total)
    quick_ratio = _safe_divide(
        assets_total - inventory_value, liabilities_total
    )

    debt_equity = _safe_divide(liabilities_total, equity_total) if equity_total else None
    debt_ratio = _safe_divide(liabilities_total, assets_total)

    gross_margin = _safe_divide(revenue - purchases_total, revenue)
    net_margin = _safe_divide(net_profit, revenue)
    return_on_equity = _safe_divide(net_profit, equity_total)

    inventory_turnover = _safe_divide(purchases_total, inventory_value)
    debtor_days = _safe_divide(debtors_value * 365, revenue)
    creditor_days = _safe_divide(creditors_value * 365, purchases_total)

    def _round(v):
        if v is None:
            return None
        return round(v, 3)

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "period_from": period_from.isoformat(),
        "period_to": period_to.isoformat(),
        "source_data": {
            "total_assets": assets_total,
            "total_liabilities": liabilities_total,
            "total_equity": equity_total,
            "revenue": revenue,
            "expenses": expenses,
            "net_profit": net_profit,
            "inventory_value": round(inventory_value, 2),
            "debtors_value": round(debtors_value, 2),
            "creditors_value": round(creditors_value, 2),
            "purchases_total": round(purchases_total, 2),
        },
        "liquidity_ratios": {
            "current_ratio": _round(current_ratio),
            "quick_ratio": _round(quick_ratio),
            "interpretation": (
                "Current ratio > 2 healthy, 1-2 adequate, < 1 risky. "
                "Quick ratio > 1 ideal."
            ),
        },
        "leverage_ratios": {
            "debt_equity": _round(debt_equity),
            "debt_ratio": _round(debt_ratio),
            "interpretation": (
                "Debt-Equity < 1 conservative, 1-2 normal, > 2 highly leveraged."
            ),
        },
        "profitability_ratios": {
            "gross_margin_pct": _round(gross_margin * 100) if gross_margin else None,
            "net_margin_pct": _round(net_margin * 100) if net_margin else None,
            "return_on_equity_pct": _round(return_on_equity * 100) if return_on_equity else None,
            "interpretation": (
                "Net margin varies by industry. ROE > 15% generally good."
            ),
        },
        "activity_ratios": {
            "inventory_turnover": _round(inventory_turnover),
            "debtor_days": _round(debtor_days),
            "creditor_days": _round(creditor_days),
            "interpretation": (
                "Debtor days lower is better. Creditor days higher is better "
                "(but don't damage supplier relations)."
            ),
        },
        "notes": [
            "Ratios calculated from stored balance sheet + P&L data.",
            "Negative balances (Cr assets, Dr liabilities) indicate sign convention issues.",
            "For accurate ratios, ensure opening balances and period vouchers are imported.",
        ],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="ratio_analysis",
        result=result,
        params={
            "as_on": as_on.isoformat(),
            "period_from": period_from.isoformat(),
            "period_to": period_to.isoformat(),
        },
    )
    return result
