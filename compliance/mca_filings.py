"""
JTech Tally Bridge - MCA Filings

Prepares MCA (Ministry of Corporate Affairs) filings:
- AOC-4: Financial statements
- MGT-7: Annual return
- ADT-1: Auditor appointment

Tier: Enterprise (mca_filings)
"""

from datetime import date
from typing import Dict
from core.company_context import get_current_company_id
from core.feature_flags import requires_feature
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger
log = get_logger(__name__)


@requires_feature("mca_filings")
def prepare_aoc4(financial_year: str = None) -> Dict:
    """Prepare AOC-4 financial statement filing."""

    from reports.financial_statements import generate_icai_financial_statements
    today = date.today()
    if not financial_year:
        if today.month >= 4:
            financial_year = f"{today.year-1}-{str(today.year)[-2:]}"
        else:
            financial_year = f"{today.year-2}-{str(today.year-1)[-2:]}"

    fs = generate_icai_financial_statements(entity_type="corporate")

    aoc4 = {
        "company_id": get_current_company_id(),
        "filing_type": "AOC-4",
        "financial_year": financial_year,
        "balance_sheet_total": fs["balance_sheet"]["totals"]["assets_total"],
        "profit_after_tax": fs["profit_and_loss"]["net_profit"],
        "revenue": fs["profit_and_loss"]["revenue"]["sales"],
        "expenses": fs["profit_and_loss"]["expenses"]["other_expenses"],
        "status": "prepared",
        "next_step": "Upload on https://www.mca.gov.in → MCA21 portal → AOC-4",
        "note": "AOC-4 requires XBRL format for companies >= ₹100Cr turnover. Use MCA XBRL tool.",
    }

    save_report_snapshot(get_current_company_id(), "mca_aoc4", aoc4, {"fy": financial_year})
    return aoc4


@requires_feature("mca_filings")
def prepare_mgt7(financial_year: str = None) -> Dict:
    """Prepare MGT-7 annual return."""

    today = date.today()
    if not financial_year:
        if today.month >= 4:
            financial_year = f"{today.year-1}-{str(today.year)[-2:]}"
        else:
            financial_year = f"{today.year-2}-{str(today.year-1)[-2:]}"

    mgt7 = {
        "company_id": get_current_company_id(),
        "filing_type": "MGT-7",
        "financial_year": financial_year,
        "status": "prepared",
        "sections": {
            "company_info": "To be filled from company master",
            "shareholding_pattern": "To be filled from shareholders data",
            "directors": "To be filled from DIN records",
            "meetings_held": "To be filled from minutes register",
        },
        "next_step": "Upload on https://www.mca.gov.in → MCA21 portal → MGT-7",
    }

    save_report_snapshot(get_current_company_id(), "mca_mgt7", mgt7, {"fy": financial_year})
    return mgt7
