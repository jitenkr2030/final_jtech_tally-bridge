"""
JTech Tally Bridge - Cost Centre-wise P&L

Generates a separate P&L for each cost centre by aggregating
voucher ledger allocations tagged with that cost centre.

NOTE: Requires the `cost_centre` column on voucher_ledger_allocations
to be populated. Currently the voucher reader does NOT extract cost
centre allocations (Tally puts them in a nested LEDGERENTRIES block
inside each cost centre). To enable this report fully:

1. Extend `_extract_ledger_allocations` in voucher_reader.py to also
   capture the enclosing COSTCENTRE name.
2. Add `cost_centre TEXT` column to voucher_ledger_allocations.
3. Save cost_centre alongside each allocation.

Tier: Business
Feature flag: cost_centre_pl
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from reports.common import classify_group
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_cost_centre_pl(date_from=None, date_to=None):
    """
    Generate P&L broken down by cost centre.

    Falls back gracefully if cost_centre column is not populated:
    all allocations get tagged with '(unassigned)'.
    """

    company_id = get_current_company_id()

    # Default to current FY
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

    has_cost_centre = _column_exists(
        get_connection(), "voucher_ledger_allocations", "cost_centre"
    )

    cc_column = "vla.cost_centre" if has_cost_centre else "NULL"

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            f"""
            SELECT {cc_column} AS cost_centre,
                   vla.ledger AS ledger,
                   l.parent_group AS parent_group,
                   vla.amount AS amount
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            LEFT JOIN ledgers l
              ON l.company_id = v.company_id
             AND l.name = vla.ledger COLLATE NOCASE
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
            """,
            (company_id, df_str, dt_str),
        ).fetchall()]

    # Group by cost_centre → classification → ledger
    by_cost_centre = {}
    for row in rows:
        cc = row["cost_centre"] or "(unassigned)"
        classification = classify_group(row["parent_group"])
        if classification not in ("revenue", "expense"):
            continue

        cc_data = by_cost_centre.setdefault(cc, {
            "income": {}, "expenses": {},
            "income_total": 0.0, "expense_total": 0.0,
        })

        amount = row["amount"] or 0
        if classification == "revenue":
            # Credit balance = income
            income_amount = -amount if amount < 0 else amount
            cc_data["income"][row["ledger"]] = (
                cc_data["income"].get(row["ledger"], 0) + income_amount
            )
            cc_data["income_total"] += income_amount
        elif classification == "expense":
            expense_amount = amount if amount > 0 else -amount
            cc_data["expenses"][row["ledger"]] = (
                cc_data["expenses"].get(row["ledger"], 0) + expense_amount
            )
            cc_data["expense_total"] += expense_amount

    # Build final output
    cost_centres = []
    grand_income = 0.0
    grand_expense = 0.0

    for cc, data in sorted(by_cost_centre.items()):
        net = data["income_total"] - data["expense_total"]
        cost_centres.append({
            "cost_centre": cc,
            "income": [
                {"ledger": k, "amount": round(v, 2)}
                for k, v in sorted(data["income"].items())
            ],
            "expenses": [
                {"ledger": k, "amount": round(v, 2)}
                for k, v in sorted(data["expenses"].items())
            ],
            "income_total": round(data["income_total"], 2),
            "expense_total": round(data["expense_total"], 2),
            "net_profit": round(net, 2),
        })
        grand_income += data["income_total"]
        grand_expense += data["expense_total"]

    result = {
        "company_id": company_id,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "cost_centres": cost_centres,
        "total_cost_centres": len(cost_centres),
        "grand_income": round(grand_income, 2),
        "grand_expense": round(grand_expense, 2),
        "grand_net_profit": round(grand_income - grand_expense, 2),
        "note": (
            "Cost centre breakdown requires voucher_ledger_allocations.cost_centre "
            "to be populated. If all allocations show '(unassigned)', extend "
            "voucher_reader.py to extract COSTCENTRE blocks."
        ),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="cost_centre_pl",
        result=result,
        params={"from": date_from.isoformat(), "to": date_to.isoformat()},
    )
    return result
