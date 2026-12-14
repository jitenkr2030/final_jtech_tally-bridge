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
