"""
JTech Tally Bridge - Cash Flow Statement

Generates a cash flow statement using the indirect method:
    Net profit (from P&L)
    + non-cash adjustments (depreciation, etc.)
    + working capital changes (debtors, creditors, inventory)
    = Cash from operating activities
    +/- investing activities (fixed asset purchase/sale)
    +/- financing activities (capital, loans)
    = Net change in cash

Cash ledgers = ledgers under Cash-in-Hand or Bank Accounts groups.

Tier: Business
Feature flag: cash_flow_statement
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from reports.common import classify_group
from reports.profit_loss import generate_profit_loss
from config.logging_config import get_logger

log = get_logger(__name__)


CASH_GROUPS = ("Cash-in-Hand", "Bank Accounts")
NON_CASH_GROUPS = ("Fixed Assets", "Depreciation", "Loans & Advances (Asset)")


def generate_cash_flow(date_from=None, date_to=None):
    """Generate cash flow statement (indirect method)."""

    company_id = get_current_company_id()

    if not (date_from and date_to):
        today = date.today()
        if today.month >= 4:
            date_from = date_from or date(today.year, 4, 1)
            date_to = date_to or date(today.year + 1, 3, 31)
        else:
            date_from = date_from or date(today.year - 1, 4, 1)
            date_to = date_to or date(today.year, 3, 31)

    # 1. Net profit from P&L
    pl = generate_profit_loss(date_from, date_to)
    net_profit = pl["net_profit"]

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    # 2. Movements in non-cash ledgers
    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            """
            SELECT vla.ledger AS ledger,
                   l.parent_group AS parent_group,
                   SUM(vla.amount) AS net_movement
            FROM voucher_ledger_allocations vla
            JOIN vouchers v ON v.id = vla.voucher_id
            LEFT JOIN ledgers l
              ON l.company_id = v.company_id
             AND l.name = vla.ledger COLLATE NOCASE
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
            GROUP BY vla.ledger
            """,
            (company_id, df_str, dt_str),
        ).fetchall()]

        # Opening + closing for cash ledgers
        cash_rows = conn.execute(
            f"""
            SELECT opening_balance_amount, closing_balance_amount
            FROM ledgers
            WHERE company_id = ? AND parent_group IN ({",".join(["?"] * len(CASH_GROUPS))})
            """,
            [company_id] + list(CASH_GROUPS),
        ).fetchall()

    # 3. Classify movements
    working_capital_changes = {}
    investing_activities = {}
    financing_activities = {}

    for row in rows:
        group = row["parent_group"]
        movement = row["net_movement"] or 0

        if group in CASH_GROUPS:
            continue  # cash ledgers - net change computed separately

        classification = classify_group(group)

        if classification == "asset":
            if group in NON_CASH_GROUPS:
                investing_activities[row["ledger"]] = -movement  # asset increase = cash outflow
            else:
                # Current assets (debtors, stock) - working capital
                working_capital_changes[row["ledger"]] = -movement
        elif classification == "liability":
            working_capital_changes[row["ledger"]] = movement  # liability increase = cash inflow
        elif classification == "equity":
            financing_activities[row["ledger"]] = movement

    # 4. Cash movement
    cash_opening = sum((r["opening_balance_amount"] or 0) for r in cash_rows)
    cash_closing = sum((r["closing_balance_amount"] or 0) for r in cash_rows)
    net_cash_change = cash_closing - cash_opening

    # 5. Build statement
    result = {
        "company_id": company_id,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "method": "indirect",
        "operating_activities": {
            "net_profit": round(net_profit, 2),
            "working_capital_changes": [
                {"ledger": k, "amount": round(v, 2)}
                for k, v in sorted(working_capital_changes.items())
            ],
            "total_working_capital": round(sum(working_capital_changes.values()), 2),
            "subtotal": round(
                net_profit + sum(working_capital_changes.values()), 2
            ),
        },
        "investing_activities": [
            {"ledger": k, "amount": round(v, 2)}
            for k, v in sorted(investing_activities.items())
        ],
        "investing_total": round(sum(investing_activities.values()), 2),
        "financing_activities": [
            {"ledger": k, "amount": round(v, 2)}
            for k, v in sorted(financing_activities.items())
        ],
        "financing_total": round(sum(financing_activities.values()), 2),
        "net_cash_change_calculated": round(
            net_profit + sum(working_capital_changes.values())
            + sum(investing_activities.values())
            + sum(financing_activities.values()), 2
        ),
        "net_cash_change_actual": round(net_cash_change, 2),
        "cash_opening": round(cash_opening, 2),
        "cash_closing": round(cash_closing, 2),
        "note": (
            "Indirect method. Depreciation adjustment requires a Depreciation "
            "ledger/group in your Tally data. Investing activities limited to "
            "Fixed Assets group movements."
        ),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="cash_flow",
        result=result,
        params={"from": date_from.isoformat(), "to": date_to.isoformat()},
    )
    return result
