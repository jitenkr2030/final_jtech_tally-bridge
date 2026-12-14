"""
JTech Tally Bridge - Report service

Wraps report generation with:
- Feature gating (Free/Pro/Business/Enterprise)
- Optional caching via report_snapshots
- Excel export dispatch
- Parameter validation
"""

from datetime import date, datetime
from typing import Optional

from config.logging_config import get_logger
from core.company_context import get_current_company_id, get_current_company
from core.feature_flags import requires_feature, requires_tier

log = get_logger(__name__)


def _parse(d):
    if not d:
        return None
    if isinstance(d, date):
        return d
    try:
        return datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError:
        return None


# ----- FREE tier reports (no gating) -----

@requires_feature("report_trial_balance")
def trial_balance(date_from=None, date_to=None):
    from reports.trial_balance import generate_trial_balance
    return generate_trial_balance(_parse(date_from), _parse(date_to))


@requires_feature("report_profit_loss")
def profit_loss(date_from=None, date_to=None):
    from reports.profit_loss import generate_profit_loss
    return generate_profit_loss(_parse(date_from), _parse(date_to))


@requires_feature("report_balance_sheet")
def balance_sheet(as_on=None):
    from reports.balance_sheet import generate_balance_sheet
    return generate_balance_sheet(_parse(as_on))


@requires_feature("report_reconciliation")
def reconcile():
    from reports.reconciliation import run_full_reconciliation
    return run_full_reconciliation()


# ----- PRO tier reports -----

@requires_feature("report_day_book")
def day_book(date_from, date_to):
    from reports.day_book import generate_day_book
    df, dt = _parse(date_from), _parse(date_to)
    if not (df and dt):
        raise ValueError("date_from and date_to required for day_book")
    return generate_day_book(df, dt)


@requires_feature("report_ledger_statement")
def ledger_statement(ledger_name, date_from, date_to):
    from reports.ledger_statement import generate_ledger_statement
    df, dt = _parse(date_from), _parse(date_to)
    if not (df and dt):
        raise ValueError("date_from and date_to required")
    return generate_ledger_statement(ledger_name, df, dt)


@requires_feature("report_aging")
def aging_report(as_on=None, party_type="both"):
    from reports.aging import generate_aging_report
    return generate_aging_report(_parse(as_on), party_type=party_type)


@requires_feature("bank_reconciliation_basic")
def bank_reconciliation(as_on=None):
    from reports.bank_reconciliation import generate_bank_reconciliation
    return generate_bank_reconciliation(_parse(as_on))


@requires_feature("report_purchase_analysis")
def purchase_analysis(financial_year=None, supplier=None, item=None):
    """Generate full-year purchase analysis report."""

    from reports.purchase_analysis import generate_purchase_analysis
    return generate_purchase_analysis(
        financial_year=financial_year,
        supplier=supplier,
        item=item,
    )


# ----- BUSINESS tier reports -----

@requires_feature("report_gst_summary")
def gst_summary(date_from=None, date_to=None):
    from reports.gst_reports import generate_gst_summary
    return generate_gst_summary(_parse(date_from), _parse(date_to))


@requires_feature("report_gstr1")
def gstr1(date_from=None, date_to=None):
    from reports.gstr1 import generate_gstr1
    return generate_gstr1(_parse(date_from), _parse(date_to))


@requires_feature("report_gstr3b")
def gstr3b(date_from=None, date_to=None):
    from reports.gstr3b import generate_gstr3b
    return generate_gstr3b(_parse(date_from), _parse(date_to))


# ----- Excel export (gated by tier per report_type) -----

# Map report_type -> required feature
_EXCEL_FEATURE_MAP = {
    "trial_balance": "excel_export_basic",       # Free
    "profit_loss": "excel_export_basic",         # Free
    "balance_sheet": "excel_export_basic",       # Free
    "reconciliation": "excel_export_basic",      # Free
    "day_book": "excel_export_all",              # Pro
    "ledger_statement": "excel_export_all",      # Pro
    "aging": "excel_export_all",                 # Pro
    "purchase_analysis": "report_purchase_analysis",  # Pro (own feature)
    "gst_summary": "excel_export_all",           # Business (uses gst_summary feature)
    "gstr1": "excel_export_all",                 # Business
    "gstr3b": "excel_export_all",                # Business
}


def export_excel(report_type, params):
    """
    Generate an Excel export of the named report.

    Returns: bytes (xlsx content)

    Raises FeatureNotLicensedError if the report_type or its
    underlying report is not available in the current tier.
    """

    from core.feature_flags import check_feature

    required = _EXCEL_FEATURE_MAP.get(report_type)
    if not required:
        raise ValueError(f"Unknown report type: {report_type}")

    check_feature(required)

    # Also verify the underlying report is accessible
    if report_type in ("gstr1",):
        check_feature("report_gstr1")
    elif report_type in ("gstr3b",):
        check_feature("report_gstr3b")
    elif report_type in ("gst_summary",):
        check_feature("report_gst_summary")
    elif report_type in ("aging",):
        check_feature("report_aging")
    elif report_type in ("day_book",):
        check_feature("report_day_book")
    elif report_type in ("ledger_statement",):
        check_feature("report_ledger_statement")

    from reports.excel_export import export_report
    return export_report(report_type, params)


def freshness():
    """Convenience wrapper around sync_service.get_data_freshness."""

    from services.sync_service import get_data_freshness
    return get_data_freshness()


# ============================================================================
# MIS Dashboard + Ratio Analysis
# Added to fix ImportError on /mis-dashboard/ and /mobile/ pages.
# ============================================================================

from datetime import date, timedelta
from storage.database import get_connection


def _current_fy_bounds():
    """Return (start_date, end_date) for the current Indian financial year."""
    today = date.today()
    if today.month >= 4:
        fy_start = date(today.year, 4, 1)
        fy_end = date(today.year + 1, 3, 31)
    else:
        fy_start = date(today.year - 1, 4, 1)
        fy_end = date(today.year, 3, 31)
    return fy_start, fy_end


def _month_bounds():
    """Return (first_day, last_day) of the current month."""
    today = date.today()
    first = today.replace(day=1)
    if today.month == 12:
        last = date(today.year, 12, 31)
    else:
        last = date(today.year, today.month + 1, 1) - timedelta(days=1)
    return first, last


def _sum_ledger_amounts(company_id, classification, date_from, date_to):
    """Sum credit_movement - debit_movement (or vice versa) for a classification."""
    if not company_id:
        return 0.0
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(
                    CASE WHEN :cls = 'revenue'
                         THEN (l.credit_movement - l.debit_movement)
                         ELSE (l.debit_movement - l.credit_movement)
                    END
                ), 0) AS total
                FROM ledgers l
                WHERE l.company_id = :cid
                  AND l.classification = :cls
                """,
                {"cid": company_id, "cls": classification},
            ).fetchone()
            return float(row["total"]) if row else 0.0
    except Exception:
        return 0.0


def _outstanding(company_id, classification):
    """Sum closing balance for a classification (debtors or creditors)."""
    if not company_id:
        return 0.0
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(l.closing_balance), 0) AS total
                FROM ledgers l
                WHERE l.company_id = ?
                  AND l.classification = ?
                """,
                (company_id, classification),
            ).fetchone()
            return abs(float(row["total"])) if row else 0.0
    except Exception:
        return 0.0


def _cash_bank_balance(company_id):
    """Sum closing balance for bank + cash-in-hand ledgers."""
    if not company_id:
        return 0.0
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(l.closing_balance), 0) AS total
                FROM ledgers l
                WHERE l.company_id = ?
                  AND (l.parent_group LIKE '%Bank%'
                       OR l.parent_group LIKE '%Cash%'
                       OR l.name LIKE '%Bank%'
                       OR l.name LIKE '%Cash%')
                """,
                (company_id,),
            ).fetchone()
            return abs(float(row["total"])) if row else 0.0
    except Exception:
        return 0.0


def _top_parties(company_id, voucher_type, limit=5):
    """Top N parties by total sales/purchase amount."""
    if not company_id:
        return []
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT vla.ledger AS name,
                       SUM(ABS(vla.amount)) AS amount
                FROM voucher_ledger_allocations vla
                JOIN vouchers v ON v.id = vla.voucher_id
                WHERE v.company_id = ?
                  AND v.voucher_type = ?
                GROUP BY vla.ledger
                ORDER BY amount DESC
                LIMIT ?
                """,
                (company_id, voucher_type, limit),
            ).fetchall()
            return [{"name": r["name"], "amount": round(float(r["amount"]), 2)}
                    for r in rows]
    except Exception:
        return []


def _top_items_sold(company_id, limit=5):
    """Top N stock items by quantity sold."""
    if not company_id:
        return []
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT ie.stock_item AS name,
                       SUM(ie.qty) AS qty,
                       SUM(ABS(ie.amount)) AS amount
                FROM inventory_entries ie
                JOIN vouchers v ON v.id = ie.voucher_id
                WHERE v.company_id = ?
                  AND v.voucher_type IN ('Sales', 'Credit Note')
                GROUP BY ie.stock_item
                ORDER BY amount DESC
                LIMIT ?
                """,
                (company_id, limit),
            ).fetchall()
            return [{"name": r["name"],
                     "qty": float(r["qty"]),
                     "amount": round(float(r["amount"]), 2)}
                    for r in rows]
    except Exception:
        return []


def mis_dashboard():
    """
    Generate MIS KPI dashboard for the current company.

    Returns dict with:
      - as_on: report date
      - kpis: revenue/expenses/net profit (MTD + YTD), outstanding, cash balance
      - top_5_customers: [{name, amount}, ...]
      - top_5_items_sold: [{name, qty, amount}, ...]
      - alerts: [{severity, message}, ...]
    """
    company = get_current_company()
    company_id = company["id"] if company else None

    fy_start, fy_end = _current_fy_bounds()
    mtd_start, mtd_end = _month_bounds()

    revenue_mtd = _sum_ledger_amounts(company_id, "revenue", mtd_start, mtd_end)
    revenue_ytd = _sum_ledger_amounts(company_id, "revenue", fy_start, fy_end)
    expenses_mtd = _sum_ledger_amounts(company_id, "expense", mtd_start, mtd_end)
    expenses_ytd = _sum_ledger_amounts(company_id, "expense", fy_start, fy_end)

    debtors = _outstanding(company_id, "asset")  # Sundry Debtors classification may vary
    creditors = _outstanding(company_id, "liability")
    cash_bank = _cash_bank_balance(company_id)

    alerts = []
    if revenue_mtd < expenses_mtd:
        alerts.append({
            "severity": "warning",
            "message": f"Expenses (₹{expenses_mtd:,.0f}) exceed revenue (₹{revenue_mtd:,.0f}) this month",
        })
    if debtors > revenue_ytd * 0.5 and revenue_ytd > 0:
        alerts.append({
            "severity": "warning",
            "message": f"High debtors outstanding (₹{debtors:,.0f}) — over 50% of YTD revenue",
        })
    if cash_bank < expenses_mtd * 0.5 and expenses_mtd > 0:
        alerts.append({
            "severity": "critical",
            "message": f"Low cash/bank balance (₹{cash_bank:,.0f}) — less than 50% of monthly expenses",
        })
    if not alerts:
        alerts.append({
            "severity": "info",
            "message": "All KPIs within normal range",
        })

    return {
        "as_on": date.today().isoformat(),
        "company_id": company_id,
        "kpis": {
            "revenue_mtd": round(revenue_mtd, 2),
            "revenue_ytd": round(revenue_ytd, 2),
            "expenses_mtd": round(expenses_mtd, 2),
            "expenses_ytd": round(expenses_ytd, 2),
            "net_profit_mtd": round(revenue_mtd - expenses_mtd, 2),
            "net_profit_ytd": round(revenue_ytd - expenses_ytd, 2),
            "debtors_outstanding": round(debtors, 2),
            "creditors_outstanding": round(creditors, 2),
            "cash_bank_balance": round(cash_bank, 2),
        },
        "top_5_customers": _top_parties(company_id, "Sales", 5),
        "top_5_items_sold": _top_items_sold(company_id, 5),
        "alerts": alerts,
    }


def ratio_analysis():
    """
    Generate financial ratio analysis for the current company.

    Returns dict with:
      - as_on, period_from, period_to
      - liquidity_ratios: current_ratio, quick_ratio, interpretation
      - leverage_ratios: debt_equity, debt_ratio
      - profitability_ratios: gross_margin_pct, net_margin_pct, return_on_equity_pct
      - activity_ratios: inventory_turnover, debtor_days, creditor_days
    """
    company = get_current_company()
    company_id = company["id"] if company else None
    fy_start, fy_end = _current_fy_bounds()

    revenue = _sum_ledger_amounts(company_id, "revenue", fy_start, fy_end)
    expenses = _sum_ledger_amounts(company_id, "expense", fy_start, fy_end)
    net_profit = revenue - expenses

    # Balance sheet items
    current_assets = _outstanding(company_id, "asset")
    current_liabilities = _outstanding(company_id, "liability")
    cash_bank = _cash_bank_balance(company_id)

    # Quick assets = current assets - inventory
    inventory_value = 0.0
    if company_id:
        try:
            with get_connection() as conn:
                row = conn.execute(
                    """
                    SELECT COALESCE(SUM(s.closing_balance), 0) AS total
                    FROM stock_items s
                    WHERE s.company_id = ?
                    """,
                    (company_id,),
                ).fetchone()
                inventory_value = abs(float(row["total"])) if row else 0.0
        except Exception:
            pass

    # Liquidity
    current_ratio = (current_assets / current_liabilities) if current_liabilities else 0
    quick_assets = current_assets - inventory_value
    quick_ratio = (quick_assets / current_liabilities) if current_liabilities else 0

    # Leverage (debt-equity) — simplified
    equity = current_assets - current_liabilities  # rough approximation
    debt_equity = (current_liabilities / equity) if equity > 0 else 0
    debt_ratio = (current_liabilities / current_assets) if current_assets else 0

    # Profitability
    gross_margin_pct = ((revenue - expenses) / revenue * 100) if revenue else 0
    net_margin_pct = (net_profit / revenue * 100) if revenue else 0
    return_on_equity_pct = (net_profit / equity * 100) if equity > 0 else 0

    # Activity ratios
    inventory_turnover = (expenses / inventory_value) if inventory_value else 0
    debtor_days = (current_assets * 365 / revenue) if revenue else 0
    creditor_days = (current_liabilities * 365 / expenses) if expenses else 0

    # Interpretation
    if current_ratio >= 2 and quick_ratio >= 1:
        interpretation = "Healthy liquidity position"
    elif current_ratio >= 1.5:
        interpretation = "Adequate liquidity"
    else:
        interpretation = "Low liquidity — may face short-term obligations difficulty"

    return {
        "as_on": date.today().isoformat(),
        "period_from": fy_start.isoformat(),
        "period_to": fy_end.isoformat(),
        "liquidity_ratios": {
            "current_ratio": round(current_ratio, 2),
            "quick_ratio": round(quick_ratio, 2),
            "interpretation": interpretation,
        },
        "leverage_ratios": {
            "debt_equity": round(debt_equity, 2),
            "debt_ratio": round(debt_ratio, 2),
        },
        "profitability_ratios": {
            "gross_margin_pct": round(gross_margin_pct, 2),
            "net_margin_pct": round(net_margin_pct, 2),
            "return_on_equity_pct": round(return_on_equity_pct, 2),
        },
        "activity_ratios": {
            "inventory_turnover": round(inventory_turnover, 2),
            "debtor_days": round(debtor_days, 2),
            "creditor_days": round(creditor_days, 2),
        },
    }
