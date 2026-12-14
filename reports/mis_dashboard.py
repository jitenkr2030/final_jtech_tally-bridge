"""
JTech Tally Bridge - MIS Dashboard with KPIs

Real-time KPI snapshot for management:

- Revenue (MTD, YTD, last 3 months trend)
- Expenses (MTD, YTD)
- Net profit margin
- Outstanding debtors + creditors
- Cash & bank balance
- Top 5 customers (by revenue)
- Top 5 items sold (by value)
- Top 5 suppliers (by purchase value)
- Recent sync status
- Critical alerts (overdue invoices, low stock, etc.)

Tier: Pro
Feature flag: mis_dashboard
"""

from datetime import date, datetime, timedelta
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from storage.sync_runs import list_sync_runs
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_mis_dashboard(as_on=None) -> dict:
    """
    Generate MIS dashboard snapshot for the given date.
    """

    company_id = get_current_company_id()
    as_on = as_on or date.today()

    # Calculate period boundaries
    mtd_start = as_on.replace(day=1)
    if as_on.month >= 4:
        ytd_start = date(as_on.year, 4, 1)
    else:
        ytd_start = date(as_on.year - 1, 4, 1)

    last_3_months_start = as_on - timedelta(days=90)

    as_on_str = as_on.strftime("%Y%m%d")
    mtd_start_str = mtd_start.strftime("%Y%m%d")
    ytd_start_str = ytd_start.strftime("%Y%m%d")
    last_3m_str = last_3_months_start.strftime("%Y%m%d")

    with get_connection() as conn:
        # MTD + YTD revenue (Sales vouchers)
        revenue_mtd = conn.execute(
            """
            SELECT SUM(ABS(vla.amount)) AS total
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group = 'Sales Accounts'
            """,
            (company_id, mtd_start_str, as_on_str),
        ).fetchone()["total"] or 0

        revenue_ytd = conn.execute(
            """
            SELECT SUM(ABS(vla.amount)) AS total
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group = 'Sales Accounts'
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchone()["total"] or 0

        # Expenses
        expenses_mtd = conn.execute(
            """
            SELECT SUM(ABS(vla.amount)) AS total
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group IN ('Direct Expenses', 'Indirect Expenses',
                                     'Purch. Expenses', 'Selling Expenses')
            """,
            (company_id, mtd_start_str, as_on_str),
        ).fetchone()["total"] or 0

        expenses_ytd = conn.execute(
            """
            SELECT SUM(ABS(vla.amount)) AS total
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group IN ('Direct Expenses', 'Indirect Expenses',
                                     'Purch. Expenses', 'Selling Expenses')
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchone()["total"] or 0

        # Last 3 months revenue trend (monthly)
        trend = [dict(r) for r in conn.execute(
            """
            SELECT substr(v.voucher_date, 1, 6) AS month,
                   SUM(ABS(vla.amount)) AS revenue
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND l.parent_group = 'Sales Accounts'
            GROUP BY substr(v.voucher_date, 1, 6)
            ORDER BY month
            """,
            (company_id, last_3m_str, as_on_str),
        ).fetchall()]

        # Outstanding debtors + creditors
        debtors = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ? AND parent_group = 'Sundry Debtors'
            """,
            (company_id,),
        ).fetchone()["total"] or 0

        creditors = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ? AND parent_group = 'Sundry Creditors'
            """,
            (company_id,),
        ).fetchone()["total"] or 0

        cash_bank = conn.execute(
            """
            SELECT SUM(ABS(closing_balance_amount)) AS total
            FROM ledgers
            WHERE company_id = ?
              AND parent_group IN ('Cash-in-Hand', 'Bank Accounts')
            """,
            (company_id,),
        ).fetchone()["total"] or 0

        # Top 5 customers
        top_customers = [dict(r) for r in conn.execute(
            """
            SELECT vla.ledger AS customer,
                   SUM(ABS(vla.amount)) AS total_sales
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type = 'Sales'
              AND l.parent_group = 'Sundry Debtors'
            GROUP BY vla.ledger
            ORDER BY total_sales DESC
            LIMIT 5
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchall()]

        # Top 5 items sold
        top_items = [dict(r) for r in conn.execute(
            """
            SELECT via.stock_item AS item,
                   SUM(ABS(via.amount)) AS total_value,
                   SUM(ABS(via.qty)) AS total_qty
            FROM voucher_inventory_allocations via
            JOIN vouchers v ON v.id = via.voucher_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type = 'Sales'
            GROUP BY via.stock_item
            ORDER BY total_value DESC
            LIMIT 5
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchall()]

        # Top 5 suppliers
        top_suppliers = [dict(r) for r in conn.execute(
            """
            SELECT vla.ledger AS supplier,
                   SUM(ABS(vla.amount)) AS total_purchases
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type = 'Purchase'
              AND l.parent_group = 'Sundry Creditors'
            GROUP BY vla.ledger
            ORDER BY total_purchases DESC
            LIMIT 5
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchall()]

        # Voucher counts
        vch_counts = [dict(r) for r in conn.execute(
            """
            SELECT voucher_type,
                   COUNT(*) AS count,
                   SUM(ABS(amount)) AS total_value
            FROM vouchers
            WHERE company_id = ?
              AND voucher_date >= ?
              AND voucher_date <= ?
            GROUP BY voucher_type
            ORDER BY total_value DESC
            """,
            (company_id, ytd_start_str, as_on_str),
        ).fetchall()]

        # Low stock items (qty < 10)
        low_stock = [dict(r) for r in conn.execute(
            """
            SELECT name, closing_qty, uom
            FROM stock_items
            WHERE company_id = ?
              AND closing_qty < 10
              AND closing_qty > 0
            ORDER BY closing_qty ASC
            LIMIT 10
            """,
            (company_id,),
        ).fetchall()]

    # Net profit margin
    net_profit_mtd = revenue_mtd - expenses_mtd
    net_profit_ytd = revenue_ytd - expenses_ytd
    net_margin_mtd = (net_profit_mtd / revenue_mtd * 100) if revenue_mtd else None
    net_margin_ytd = (net_profit_ytd / revenue_ytd * 100) if revenue_ytd else None

    # Recent sync runs
    recent_syncs = list_sync_runs(company_id=company_id, limit=5)

    # Critical alerts
    alerts = []
    if low_stock:
        alerts.append({
            "level": "warning",
            "type": "low_stock",
            "message": f"{len(low_stock)} items running low on stock",
            "items": low_stock[:3],
        })
    if debtors > revenue_ytd * 0.5 and revenue_ytd > 0:
        alerts.append({
            "level": "warning",
            "type": "high_debtors",
            "message": f"Debtors ({debtors:.0f}) > 50% of YTD revenue ({revenue_ytd:.0f})",
        })
    failed_syncs = [r for r in recent_syncs if r["status"] == "failed"]
    if failed_syncs:
        alerts.append({
            "level": "critical",
            "type": "sync_failures",
            "message": f"{len(failed_syncs)} recent sync failures",
        })

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "generated_at": datetime.utcnow().isoformat(),
        "periods": {
            "mtd": {"start": mtd_start.isoformat(), "end": as_on.isoformat()},
            "ytd": {"start": ytd_start.isoformat(), "end": as_on.isoformat()},
            "trend_start": last_3_months_start.isoformat(),
        },
        "kpis": {
            "revenue_mtd": round(revenue_mtd, 2),
            "revenue_ytd": round(revenue_ytd, 2),
            "expenses_mtd": round(expenses_mtd, 2),
            "expenses_ytd": round(expenses_ytd, 2),
            "net_profit_mtd": round(net_profit_mtd, 2),
            "net_profit_ytd": round(net_profit_ytd, 2),
            "net_margin_mtd_pct": round(net_margin_mtd, 2) if net_margin_mtd else None,
            "net_margin_ytd_pct": round(net_margin_ytd, 2) if net_margin_ytd else None,
            "debtors_outstanding": round(debtors, 2),
            "creditors_outstanding": round(creditors, 2),
            "cash_bank_balance": round(cash_bank, 2),
        },
        "revenue_trend_3m": [
            {"month": t["month"], "revenue": round(t["revenue"], 2)}
            for t in trend
        ],
        "top_5_customers": [
            {"customer": r["customer"], "total_sales": round(r["total_sales"], 2)}
            for r in top_customers
        ],
        "top_5_items_sold": [
            {"item": r["item"],
             "qty": round(r["total_qty"], 3) if r["total_qty"] else 0,
             "value": round(r["total_value"], 2)}
            for r in top_items
        ],
        "top_5_suppliers": [
            {"supplier": r["supplier"],
             "total_purchases": round(r["total_purchases"], 2)}
            for r in top_suppliers
        ],
        "voucher_counts_ytd": [
            {"type": r["voucher_type"], "count": r["count"],
             "value": round(r["total_value"], 2) if r["total_value"] else 0}
            for r in vch_counts
        ],
        "alerts": alerts,
        "recent_sync_runs": [
            {"id": r["id"], "type": r["sync_type"], "status": r["status"],
             "started_at": r["started_at"], "records_read": r["records_read"]}
            for r in recent_syncs
        ],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="mis_dashboard",
        result=result,
        params={"as_on": as_on.isoformat()},
    )
    return result
