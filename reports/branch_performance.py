"""
JTech Tally Bridge - Branch performance dashboard

Compares branch performance side-by-side.

For each branch, shows:
- Revenue
- Expenses
- Net profit
- Margin %
- Voucher count
- Top items sold
- Top customers

Also computes:
- Best performing branch
- Worst performing branch
- Branch with highest margin

Tier: Business (branch_performance_dashboard feature)
"""

from datetime import date
from typing import Optional

from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from reports.multi_branch import ensure_branch_column, generate_branch_pl
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_branch_performance_dashboard(date_from: date = None,
                                            date_to: date = None) -> dict:
    """Generate comparative branch performance dashboard."""

    ensure_branch_column()
    company_id = get_current_company_id()

    # Get branch P&L data
    branch_pl = generate_branch_pl(date_from=date_from, date_to=date_to)

    if not (date_from and date_to):
        today = date.today()
        if today.month >= 4:
            date_from = date_from or date(today.year, 4, 1)
            date_to = date_to or date(today.year + 1, 3, 31)
        else:
            date_from = date_from or date(today.year - 1, 4, 1)
            date_to = date_to or date(today.year, 3, 31)

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    # Get per-branch voucher counts + top items/customers
    with get_connection() as conn:
        # Voucher counts per branch
        vch_counts = [dict(r) for r in conn.execute(
            """
            SELECT branch, voucher_type, COUNT(*) AS count,
                   SUM(ABS(amount)) AS total_value
            FROM vouchers
            WHERE company_id = ?
              AND voucher_date >= ?
              AND voucher_date <= ?
              AND branch IS NOT NULL
            GROUP BY branch, voucher_type
            ORDER BY branch, total_value DESC
            """,
            (company_id, df_str, dt_str),
        ).fetchall()]

        # Top items per branch
        top_items_by_branch = {}
        rows = conn.execute(
            """
            SELECT v.branch AS branch,
                   via.stock_item AS item,
                   SUM(ABS(via.amount)) AS total_value,
                   SUM(ABS(via.qty)) AS total_qty
            FROM voucher_inventory_allocations via
            JOIN vouchers v ON v.id = via.voucher_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.branch IS NOT NULL
              AND v.voucher_type = 'Sales'
            GROUP BY v.branch, via.stock_item
            ORDER BY v.branch, total_value DESC
            """,
            (company_id, df_str, dt_str),
        ).fetchall()

        for r in rows:
            r = dict(r)
            br = r["branch"]
            if br not in top_items_by_branch:
                top_items_by_branch[br] = []
            if len(top_items_by_branch[br]) < 5:
                top_items_by_branch[br].append({
                    "item": r["item"],
                    "qty": round(r["total_qty"], 3) if r["total_qty"] else 0,
                    "value": round(r["total_value"], 2),
                })

        # Top customers per branch
        top_customers_by_branch = {}
        rows = conn.execute(
            """
            SELECT v.branch AS branch,
                   vla.ledger AS customer,
                   SUM(ABS(vla.amount)) AS total_sales
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.branch IS NOT NULL
              AND v.voucher_type = 'Sales'
              AND l.parent_group = 'Sundry Debtors'
            GROUP BY v.branch, vla.ledger
            ORDER BY v.branch, total_sales DESC
            """,
            (company_id, df_str, dt_str),
        ).fetchall()

        for r in rows:
            r = dict(r)
            br = r["branch"]
            if br not in top_customers_by_branch:
                top_customers_by_branch[br] = []
            if len(top_customers_by_branch[br]) < 5:
                top_customers_by_branch[br].append({
                    "customer": r["customer"],
                    "total_sales": round(r["total_sales"], 2),
                })

    # Group voucher counts by branch
    vch_by_branch = {}
    for r in vch_counts:
        br = r["branch"]
        if br not in vch_by_branch:
            vch_by_branch[br] = {
                "branch": br,
                "total_vouchers": 0,
                "total_value": 0.0,
                "by_type": {},
            }
        vch_by_branch[br]["total_vouchers"] += r["count"]
        vch_by_branch[br]["total_value"] += r["total_value"] or 0
        vch_by_branch[br]["by_type"][r["voucher_type"]] = {
            "count": r["count"],
            "value": round(r["total_value"] or 0, 2),
        }

    # Merge everything into branch records
    branches = []
    for b in branch_pl["branches"]:
        br_name = b["branch"]
        b["voucher_counts"] = vch_by_branch.get(br_name, {})
        b["top_items"] = top_items_by_branch.get(br_name, [])
        b["top_customers"] = top_customers_by_branch.get(br_name, [])
        branches.append(b)

    # Compute highlights
    if branches:
        best_revenue = max(branches, key=lambda x: x["income"])
        worst_revenue = min(branches, key=lambda x: x["income"])
        best_margin = max(branches, key=lambda x: x["margin_pct"])
        best_profit = max(branches, key=lambda x: x["net_profit"])
    else:
        best_revenue = worst_revenue = best_margin = best_profit = None

    result = {
        "company_id": company_id,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "total_branches": len(branches),
        "branches": branches,
        "highlights": {
            "best_revenue_branch": best_revenue["branch"] if best_revenue else None,
            "best_revenue_value": best_revenue["income"] if best_revenue else None,
            "worst_revenue_branch": worst_revenue["branch"] if worst_revenue else None,
            "worst_revenue_value": worst_revenue["income"] if worst_revenue else None,
            "best_margin_branch": best_margin["branch"] if best_margin else None,
            "best_margin_pct": best_margin["margin_pct"] if best_margin else None,
            "best_profit_branch": best_profit["branch"] if best_profit else None,
            "best_profit_value": best_profit["net_profit"] if best_profit else None,
        },
        "totals": branch_pl["totals"],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="branch_performance_dashboard",
        result=result,
        params={
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
        },
    )
    return result
