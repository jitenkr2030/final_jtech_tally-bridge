"""
JTech Tally Bridge - Multi-branch reports

Branch-wise P&L and Balance Sheet.

Each voucher is tagged with a branch name. Reports aggregate by
branch and produce:
- Per-branch P&L
- Comparison across branches
- Inter-branch elimination (TODO)

Tier: Business (multi_branch_reports feature)

Note: Requires `branch` column on vouchers table. Auto-migrated.
"""

from datetime import date, datetime
from typing import List

from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from reports.common import classify_group
from config.logging_config import get_logger

log = get_logger(__name__)


def ensure_branch_column():
    """Add branch column to vouchers table."""

    with get_connection() as conn:
        if not _column_exists(conn, "vouchers", "branch"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN branch TEXT"
            )
            log.info("Added branch column to vouchers")


def set_voucher_branch(voucher_id: int, branch: str):
    """Tag a voucher with a branch."""

    ensure_branch_column()
    with get_connection() as conn:
        conn.execute(
            "UPDATE vouchers SET branch = ? WHERE id = ?",
            (branch, voucher_id),
        )


def generate_branch_pl(branch: str = None,
                       date_from: date = None,
                       date_to: date = None) -> dict:
    """
    Generate P&L for a single branch (or all branches).

    Args:
        branch: specific branch name. If None, generates per-branch breakdown.
    """

    ensure_branch_column()
    company_id = get_current_company_id()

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

    branch_filter = "AND branch = ?" if branch else ""
    params = [company_id, df_str, dt_str]
    if branch:
        params.append(branch)

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            f"""
            SELECT v.branch AS branch,
                   vla.ledger AS ledger,
                   l.parent_group AS parent_group,
                   SUM(vla.amount) AS amount
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            LEFT JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                          AND l.company_id = v.company_id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              {branch_filter}
            GROUP BY v.branch, vla.ledger
            """,
            params,
        ).fetchall()]

    # Aggregate by branch
    by_branch = {}
    for r in rows:
        b = r["branch"] or "(unspecified)"
        classification = classify_group(r["parent_group"])

        if b not in by_branch:
            by_branch[b] = {
                "branch": b,
                "income": 0.0,
                "expenses": 0.0,
                "income_ledgers": {},
                "expense_ledgers": {},
            }

        amount = r["amount"] or 0

        if classification == "revenue":
            income_amount = -amount if amount < 0 else amount
            by_branch[b]["income"] += income_amount
            by_branch[b]["income_ledgers"][r["ledger"]] = (
                by_branch[b]["income_ledgers"].get(r["ledger"], 0) + income_amount
            )
        elif classification == "expense":
            expense_amount = amount if amount > 0 else -amount
            by_branch[b]["expenses"] += expense_amount
            by_branch[b]["expense_ledgers"][r["ledger"]] = (
                by_branch[b]["expense_ledgers"].get(r["ledger"], 0) + expense_amount
            )

    branches_list = []
    for b_name, data in sorted(by_branch.items()):
        net_profit = data["income"] - data["expenses"]
        branches_list.append({
            "branch": b_name,
            "income": round(data["income"], 2),
            "expenses": round(data["expenses"], 2),
            "net_profit": round(net_profit, 2),
            "margin_pct": round(
                (net_profit / data["income"] * 100) if data["income"] else 0, 2
            ),
            "income_ledgers": [
                {"ledger": k, "amount": round(v, 2)}
                for k, v in sorted(data["income_ledgers"].items())
            ],
            "expense_ledgers": [
                {"ledger": k, "amount": round(v, 2)}
                for k, v in sorted(data["expense_ledgers"].items())
            ],
        })

    result = {
        "company_id": company_id,
        "filter_branch": branch,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "total_branches": len(by_branch),
        "branches": branches_list,
        "totals": {
            "total_income": round(sum(b["income"] for b in branches_list), 2),
            "total_expenses": round(sum(b["expenses"] for b in branches_list), 2),
            "total_net_profit": round(sum(b["net_profit"] for b in branches_list), 2),
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="branch_pl",
        result=result,
        params={
            "branch": branch,
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
        },
    )
    return result
