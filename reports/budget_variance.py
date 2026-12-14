"""
JTech Tally Bridge - Budget vs Actual report

Compares monthly budget amounts (per ledger) against actual
voucher movements for the same period.

Budgets are stored in a new `budgets` table. Users create budgets
via the CLI or dashboard.

Tier: Business
Feature flag: budget_variance
"""

from datetime import date, datetime, timedelta
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


def _ensure_budgets_table():
    """Create budgets table if not exists."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                financial_year TEXT NOT NULL,
                ledger TEXT NOT NULL,
                month INTEGER NOT NULL,
                amount REAL NOT NULL,
                UNIQUE(company_id, financial_year, ledger, month),
                FOREIGN KEY(company_id) REFERENCES companies(id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_budgets_company_fy
            ON budgets(company_id, financial_year)
        """)


def set_budget(company_id, financial_year, ledger, month, amount):
    """Create or update a budget entry."""

    _ensure_budgets_table()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO budgets (company_id, financial_year, ledger, month, amount)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(company_id, financial_year, ledger, month)
            DO UPDATE SET amount = excluded.amount
            """,
            (company_id, financial_year, ledger, month, amount),
        )
    log.info(
        "Budget set: company=%s fy=%s ledger=%s month=%d amount=%s",
        company_id, financial_year, ledger, month, amount,
    )


def list_budgets(company_id, financial_year):
    _ensure_budgets_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT ledger, month, amount
            FROM budgets
            WHERE company_id = ? AND financial_year = ?
            ORDER BY ledger, month
            """,
            (company_id, financial_year),
        ).fetchall()
    return [dict(r) for r in rows]


def generate_budget_variance(financial_year=None, month=None):
    """
    Generate budget vs actual report.

    Args:
        financial_year: e.g. "2024-25" (default: current FY)
        month: 1-12 (default: current month)
    """

    company_id = get_current_company_id()
    _ensure_budgets_table()

    today = date.today()
    if today.month >= 4:
        current_fy = f"{today.year}-{str(today.year + 1)[-2:]}"
    else:
        current_fy = f"{today.year - 1}-{str(today.year)[-2:]}"

    financial_year = financial_year or current_fy
    month = month or today.month

    # Parse FY to get the actual date range
    try:
        fy_start_year = int(financial_year[:4])
    except ValueError:
        fy_start_year = today.year

    # Month date range
    if month >= 4:
        year = fy_start_year
    else:
        year = fy_start_year + 1

    from datetime import date as _date
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    month_start = _date(year, month, 1)
    month_end = _date(year, month, last_day)

    df_str = month_start.strftime("%Y%m%d")
    dt_str = month_end.strftime("%Y%m%d")

    # Get budgets
    with get_connection() as conn:
        budgets = [dict(r) for r in conn.execute(
            """
            SELECT ledger, amount
            FROM budgets
            WHERE company_id = ? AND financial_year = ? AND month = ?
            """,
            (company_id, financial_year, month),
        ).fetchall()]

        # Actual movements
        actuals = [dict(r) for r in conn.execute(
            """
            SELECT vla.ledger AS ledger,
                   SUM(ABS(vla.amount)) AS actual_amount
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
            GROUP BY vla.ledger
            """,
            (company_id, df_str, dt_str),
        ).fetchall()]

    actual_map = {a["ledger"]: a["actual_amount"] for a in actuals}
    budget_map = {b["ledger"]: b["amount"] for b in budgets}

    all_ledgers = sorted(set(list(actual_map.keys()) + list(budget_map.keys())))

    rows = []
    for ledger in all_ledgers:
        budget = budget_map.get(ledger, 0)
        actual = actual_map.get(ledger, 0)
        variance = actual - budget
        variance_pct = (variance / budget * 100) if budget else None
        rows.append({
            "ledger": ledger,
            "budget": round(budget, 2),
            "actual": round(actual, 2),
            "variance": round(variance, 2),
            "variance_pct": round(variance_pct, 2) if variance_pct is not None else None,
            "favourable": variance < 0 if budget > 0 else None,
        })

    # Sort by absolute variance descending
    rows.sort(key=lambda r: -abs(r["variance"]))

    result = {
        "company_id": company_id,
        "financial_year": financial_year,
        "month": month,
        "month_label": month_start.strftime("%B %Y"),
        "rows": rows,
        "totals": {
            "budget": round(sum(r["budget"] for r in rows), 2),
            "actual": round(sum(r["actual"] for r in rows), 2),
            "variance": round(sum(r["variance"] for r in rows), 2),
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="budget_variance",
        result=result,
        params={
            "financial_year": financial_year,
            "month": month,
        },
    )
    return result
