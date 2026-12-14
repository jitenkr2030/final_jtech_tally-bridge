"""
JTech Tally Bridge - Financial statements (ICAI / Schedule III)

Generates financial statements in formats required by:
- ICAI (Institute of Chartered Accountants of India) for
  Non-Corporate Entities (NCE)
- Schedule III of Companies Act, 2013 for Corporate Entities

Both formats produce:
- Balance Sheet (vertical format)
- Profit & Loss Statement (vertical format)

Output is structured JSON suitable for further formatting into
PDF/Excel using the official ICAI / Schedule III templates.

Tier: Business (financial_statements_icai / schedule_iii features)
"""

from datetime import date, datetime
from typing import Optional

from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from reports.balance_sheet import generate_balance_sheet
from reports.profit_loss import generate_profit_loss
from config.logging_config import get_logger

log = get_logger(__name__)


# Schedule III Balance Sheet structure (Companies Act, 2013)
SCHEDULE_III_BS_STRUCTURE = {
    "EQUITY AND LIABILITIES": {
        "shareholders_funds": [
            "share_capital",
            "reserves_and_surplus",
            "money_received_against_share_warrants",
        ],
        "share_application_money_pending_allotment": [],
        "non_current_liabilities": [
            "long_term_borrowings",
            "deferred_tax_liabilities",
            "other_long_term_liabilities",
            "long_term_provisions",
        ],
        "current_liabilities": [
            "short_term_borrowings",
            "trade_payables",
            "other_current_liabilities",
            "short_term_provisions",
        ],
    },
    "ASSETS": {
        "non_current_assets": [
            "property_plant_and_equipment",
            "intangible_assets",
            "non_current_investments",
            "deferred_tax_assets",
            "long_term_loans_and_advances",
            "other_non_current_assets",
        ],
        "current_assets": [
            "current_investments",
            "inventories",
            "trade_receivables",
            "cash_and_bank_balances",
            "short_term_loans_and_advances",
            "other_current_assets",
        ],
    },
}


# ICAI P&L structure for NCE
ICAI_PL_STRUCTURE = {
    "revenue": [
        "sales",
        "other_operating_income",
        "non_operating_income",
    ],
    "expenses": [
        "cost_of_goods_sold",
        "employee_benefit_expenses",
        "finance_costs",
        "depreciation_and_amortization",
        "other_expenses",
    ],
}


def _classify_ledger_for_schedule_iii(parent_group: str) -> str:
    """Map Tally parent group to Schedule III category."""

    mapping = {
        # Equity
        "Capital Account": "shareholders_funds",
        "Reserves & Surplus": "reserves_and_surplus",

        # Non-current liabilities
        "Loans (Liability)": "long_term_borrowings",
        "Secured Loans": "long_term_borrowings",
        "Unsecured Loans": "long_term_borrowings",

        # Current liabilities
        "Sundry Creditors": "trade_payables",
        "Duties & Taxes": "other_current_liabilities",
        "Provisions": "short_term_provisions",
        "Current Liabilities": "other_current_liabilities",
        "Bank OD A/C": "short_term_borrowings",

        # Non-current assets
        "Fixed Assets": "property_plant_and_equipment",
        "Investments": "non_current_investments",

        # Current assets
        "Stock-in-Hand": "inventories",
        "Sundry Debtors": "trade_receivables",
        "Cash-in-Hand": "cash_and_bank_balances",
        "Bank Accounts": "cash_and_bank_balances",
        "Bank OCC A/C": "cash_and_bank_balances",
        "Loans & Advances (Asset)": "short_term_loans_and_advances",
        "Misc. Expenses (Asset)": "other_current_assets",
    }
    return mapping.get(parent_group, "other")


def generate_schedule_iii_balance_sheet(as_on: date = None,
                                          entity_type: str = "corporate") -> dict:
    """
    Generate Balance Sheet in Schedule III format.

    Args:
        as_on: balance sheet date
        entity_type: 'corporate' (Schedule III Division I) or 'nce'
                     (Non-Corporate Entity, ICAI format)
    """

    company_id = get_current_company_id()
    as_on = as_on or date.today()

    bs = generate_balance_sheet(as_on)

    # Categorize assets + liabilities per Schedule III
    from storage.database import get_connection
    with get_connection() as conn:
        ledgers = [dict(r) for r in conn.execute(
            """
            SELECT name, parent_group, closing_balance_amount
            FROM ledgers WHERE company_id = ?
            """,
            (company_id,),
        ).fetchall()]

    by_category = {}
    for l in ledgers:
        cat = _classify_ledger_for_schedule_iii(l.get("parent_group"))
        if cat == "other":
            continue
        amount = abs(l.get("closing_balance_amount") or 0)
        by_category.setdefault(cat, {"amount": 0.0, "ledgers": []})
        by_category[cat]["amount"] += amount
        by_category[cat]["ledgers"].append({
            "name": l["name"],
            "amount": round(amount, 2),
        })

    # Build Schedule III structure
    schedule = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "format": "schedule_iii_division_1" if entity_type == "corporate" else "icai_nce",
        "entity_type": entity_type,
        "equity_and_liabilities": {
            "shareholders_funds": {
                "share_capital": by_category.get("shareholders_funds", {}).get("amount", 0),
                "reserves_and_surplus": by_category.get("reserves_and_surplus", {}).get("amount", 0),
            },
            "non_current_liabilities": {
                "long_term_borrowings": by_category.get("long_term_borrowings", {}).get("amount", 0),
            },
            "current_liabilities": {
                "trade_payables": by_category.get("trade_payables", {}).get("amount", 0),
                "other_current_liabilities": by_category.get("other_current_liabilities", {}).get("amount", 0),
                "short_term_provisions": by_category.get("short_term_provisions", {}).get("amount", 0),
                "short_term_borrowings": by_category.get("short_term_borrowings", {}).get("amount", 0),
            },
        },
        "assets": {
            "non_current_assets": {
                "property_plant_and_equipment": by_category.get("property_plant_and_equipment", {}).get("amount", 0),
                "non_current_investments": by_category.get("non_current_investments", {}).get("amount", 0),
            },
            "current_assets": {
                "inventories": by_category.get("inventories", {}).get("amount", 0),
                "trade_receivables": by_category.get("trade_receivables", {}).get("amount", 0),
                "cash_and_bank_balances": by_category.get("cash_and_bank_balances", {}).get("amount", 0),
                "short_term_loans_and_advances": by_category.get("short_term_loans_and_advances", {}).get("amount", 0),
            },
        },
        "totals": {
            "equity_and_liabilities_total": round(
                sum([
                    by_category.get("shareholders_funds", {}).get("amount", 0),
                    by_category.get("reserves_and_surplus", {}).get("amount", 0),
                    by_category.get("long_term_borrowings", {}).get("amount", 0),
                    by_category.get("trade_payables", {}).get("amount", 0),
                    by_category.get("other_current_liabilities", {}).get("amount", 0),
                    by_category.get("short_term_provisions", {}).get("amount", 0),
                    by_category.get("short_term_borrowings", {}).get("amount", 0),
                ]), 2
            ),
            "assets_total": round(
                sum([
                    by_category.get("property_plant_and_equipment", {}).get("amount", 0),
                    by_category.get("non_current_investments", {}).get("amount", 0),
                    by_category.get("inventories", {}).get("amount", 0),
                    by_category.get("trade_receivables", {}).get("amount", 0),
                    by_category.get("cash_and_bank_balances", {}).get("amount", 0),
                    by_category.get("short_term_loans_and_advances", {}).get("amount", 0),
                ]), 2
            ),
        },
        "ledger_breakdown": by_category,
    }

    schedule["difference"] = round(
        schedule["totals"]["assets_total"] -
        schedule["totals"]["equity_and_liabilities_total"], 2
    )

    save_report_snapshot(
        company_id=company_id,
        report_type="schedule_iii_balance_sheet",
        result=schedule,
        params={"as_on": as_on.isoformat(), "entity_type": entity_type},
    )
    return schedule


def generate_icai_financial_statements(date_from: date = None,
                                        date_to: date = None,
                                        entity_type: str = "nce") -> dict:
    """
    Generate ICAI-format financial statements (P&L + Balance Sheet).

    Args:
        entity_type: 'nce' (Non-Corporate Entity) or 'corporate'
    """

    company_id = get_current_company_id()

    if not (date_from and date_to):
        today = date.today()
        if today.month >= 4:
            date_from = date_from or date(today.year, 4, 1)
            date_to = date_to or date(today.year + 1, 3, 31)
        else:
            date_from = date_from or date(today.year - 1, 4, 1)
            date_to = date_to or date(today.year, 3, 31)

    pl = generate_profit_loss(date_from, date_to)
    bs = generate_schedule_iii_balance_sheet(date_to, entity_type=entity_type)

    result = {
        "company_id": company_id,
        "format": "icai_nce" if entity_type == "nce" else "schedule_iii_corporate",
        "entity_type": entity_type,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "profit_and_loss": {
            "revenue": {
                "sales": pl["income_total"],
                "other_operating_income": 0,
                "non_operating_income": 0,
            },
            "expenses": {
                "cost_of_goods_sold": 0,  # TODO: extract from purchase ledgers
                "employee_benefit_expenses": 0,  # TODO: classify by ledger
                "finance_costs": 0,
                "depreciation_and_amortization": 0,
                "other_expenses": pl["expense_total"],
            },
            "net_profit": pl["net_profit"],
        },
        "balance_sheet": bs,
        "notes": [
            "Generated from Tally data via JTech Tally Bridge.",
            "Cost of goods sold, employee benefit expenses, and depreciation "
            "classification require ledger-level mapping to ICAI categories. "
            "Currently aggregated as 'other_expenses'.",
            "For audit-ready statements, configure ledger → ICAI category mapping.",
        ],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="icai_financial_statements",
        result=result,
        params={
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
            "entity_type": entity_type,
        },
    )
    return result
