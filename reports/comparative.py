"""
JTech Tally Bridge - Comparative statements

Generates side-by-side comparisons:
- Trial balance for two dates
- P&L for two periods (year-over-year or quarter-over-quarter)
- Balance sheet for two dates

Tier: Business
Feature flag: comparative_reports
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.repositories.voucher_repo import save_report_snapshot
from reports.trial_balance import generate_trial_balance
from reports.profit_loss import generate_profit_loss
from reports.balance_sheet import generate_balance_sheet
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_comparative_pl(period1_from, period1_to, period2_from, period2_to):
    """Compare P&L for two periods."""

    company_id = get_current_company_id()
    pl1 = generate_profit_loss(period1_from, period1_to)
    pl2 = generate_profit_loss(period2_from, period2_to)

    # Build side-by-side income comparison
    income_by_ledger = {}
    for r in pl1["income"]:
        income_by_ledger.setdefault(r["ledger"], {})["p1"] = r["amount"]
    for r in pl2["income"]:
        income_by_ledger.setdefault(r["ledger"], {})["p2"] = r["amount"]

    expenses_by_ledger = {}
    for r in pl1["expenses"]:
        expenses_by_ledger.setdefault(r["ledger"], {})["p1"] = r["amount"]
    for r in pl2["expenses"]:
        expenses_by_ledger.setdefault(r["ledger"], {})["p2"] = r["amount"]

    def _compare(d):
        p1 = d.get("p1", 0)
        p2 = d.get("p2", 0)
        change = p2 - p1
        pct = ((change / abs(p1)) * 100) if p1 else None
        return {
            "period1": round(p1, 2),
            "period2": round(p2, 2),
            "change": round(change, 2),
            "change_pct": round(pct, 2) if pct is not None else None,
        }

    result = {
        "company_id": company_id,
        "type": "comparative_pl",
        "period1": {"from": period1_from.isoformat(), "to": period1_to.isoformat()},
        "period2": {"from": period2_from.isoformat(), "to": period2_to.isoformat()},
        "income": [
            {"ledger": k, **_compare(v)}
            for k, v in sorted(income_by_ledger.items())
        ],
        "expenses": [
            {"ledger": k, **_compare(v)}
            for k, v in sorted(expenses_by_ledger.items())
        ],
        "totals": {
            "income": _compare({"p1": pl1["income_total"], "p2": pl2["income_total"]}),
            "expenses": _compare({"p1": pl1["expense_total"], "p2": pl2["expense_total"]}),
            "net_profit": _compare({"p1": pl1["net_profit"], "p2": pl2["net_profit"]}),
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="comparative_pl",
        result=result,
        params={
            "p1_from": period1_from.isoformat(), "p1_to": period1_to.isoformat(),
            "p2_from": period2_from.isoformat(), "p2_to": period2_to.isoformat(),
        },
    )
    return result


def generate_comparative_balance_sheet(as_on_1, as_on_2):
    """Compare balance sheet at two dates."""

    company_id = get_current_company_id()
    bs1 = generate_balance_sheet(as_on_1)
    bs2 = generate_balance_sheet(as_on_2)

    def _compare_assets(list1, list2):
        by_ledger = {}
        for r in list1:
            by_ledger.setdefault(r["ledger"], {})["p1"] = r["amount"]
        for r in list2:
            by_ledger.setdefault(r["ledger"], {})["p2"] = r["amount"]
        result = []
        for k, v in sorted(by_ledger.items()):
            p1 = v.get("p1", 0)
            p2 = v.get("p2", 0)
            result.append({
                "ledger": k,
                "period1": round(p1, 2),
                "period2": round(p2, 2),
                "change": round(p2 - p1, 2),
                "change_pct": (
                    round(((p2 - p1) / abs(p1)) * 100, 2) if p1 else None
                ),
            })
        return result

    result = {
        "company_id": company_id,
        "type": "comparative_balance_sheet",
        "period1_as_on": as_on_1.isoformat(),
        "period2_as_on": as_on_2.isoformat(),
        "assets": _compare_assets(bs1["assets"], bs2["assets"]),
        "liabilities": _compare_assets(bs1["liabilities"], bs2["liabilities"]),
        "equity": _compare_assets(bs1["equity"], bs2["equity"]),
        "totals": {
            "assets": {
                "period1": bs1["assets_total"],
                "period2": bs2["assets_total"],
                "change": round(bs2["assets_total"] - bs1["assets_total"], 2),
            },
            "liabilities": {
                "period1": bs1["liabilities_total"],
                "period2": bs2["liabilities_total"],
                "change": round(bs2["liabilities_total"] - bs1["liabilities_total"], 2),
            },
            "equity": {
                "period1": bs1["equity_total"],
                "period2": bs2["equity_total"],
                "change": round(bs2["equity_total"] - bs1["equity_total"], 2),
            },
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="comparative_bs",
        result=result,
        params={
            "as_on_1": as_on_1.isoformat(), "as_on_2": as_on_2.isoformat(),
        },
    )
    return result
