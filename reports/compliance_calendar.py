"""
JTech Tally Bridge - Compliance Calendar

Lists upcoming statutory due dates for an Indian business:
- GST returns (GSTR-1, GSTR-3B monthly; GSTR-9 annual)
- TDS returns (24Q, 26Q, 27Q quarterly)
- Income tax advance tax (quarterly)
- ROC filings (annual)
- Statutory audit (annual)

Each entry includes due date, frequency, and a description.

Tier: Pro
Feature flag: compliance_calendar
"""

from datetime import date, datetime, timedelta
from typing import Optional

from core.company_context import get_current_company_id
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


# Static calendar of statutory due dates (Indian context)
# Each entry: (label, frequency, day-of-month, month, description)
# For monthly: day-of-month is the due date each month
# For quarterly: month is the end month of the quarter
# For annual: month is the due month
_COMPLIANCE_ITEMS = [
    # GST monthly
    {"label": "GSTR-1 (monthly)", "frequency": "monthly",
     "day": 11, "description": "Outward supplies return (monthly)"},
    {"label": "GSTR-3B (monthly)", "frequency": "monthly",
     "day": 20, "description": "Summary return + tax payment"},
    # GST annual
    {"label": "GSTR-9 (annual)", "frequency": "annual",
     "day": 31, "month": 12, "description": "Annual GST return"},
    {"label": "GSTR-9C (annual)", "frequency": "annual",
     "day": 31, "month": 12, "description": "GST reconciliation statement"},
    # TDS quarterly
    {"label": "TDS 24Q (Q1)", "frequency": "quarterly",
     "day": 31, "month": 7, "description": "TDS return - salary (Q1)"},
    {"label": "TDS 26Q (Q1)", "frequency": "quarterly",
     "day": 31, "month": 7, "description": "TDS return - non-salary (Q1)"},
    {"label": "TDS 24Q (Q2)", "frequency": "quarterly",
     "day": 31, "month": 10, "description": "TDS return - salary (Q2)"},
    {"label": "TDS 26Q (Q2)", "frequency": "quarterly",
     "day": 31, "month": 10, "description": "TDS return - non-salary (Q2)"},
    {"label": "TDS 24Q (Q3)", "frequency": "quarterly",
     "day": 31, "month": 1, "description": "TDS return - salary (Q3)"},
    {"label": "TDS 26Q (Q3)", "frequency": "quarterly",
     "day": 31, "month": 1, "description": "TDS return - non-salary (Q3)"},
    {"label": "TDS 24Q (Q4)", "frequency": "quarterly",
     "day": 31, "month": 5, "description": "TDS return - salary (Q4)"},
    {"label": "TDS 26Q (Q4)", "frequency": "quarterly",
     "day": 31, "month": 5, "description": "TDS return - non-salary (Q4)"},
    # Advance tax
    {"label": "Advance tax (Q1)", "frequency": "quarterly",
     "day": 15, "month": 6, "description": "15% of estimated tax"},
    {"label": "Advance tax (Q2)", "frequency": "quarterly",
     "day": 15, "month": 9, "description": "45% of estimated tax"},
    {"label": "Advance tax (Q3)", "frequency": "quarterly",
     "day": 15, "month": 12, "description": "75% of estimated tax"},
    {"label": "Advance tax (Q4)", "frequency": "quarterly",
     "day": 15, "month": 3, "description": "100% of estimated tax"},
    # ROC annual
    {"label": "ROC Annual Return (MGT-7)", "frequency": "annual",
     "day": 28, "month": 11, "description": "MCA annual return"},
    {"label": "ROC Financials (AOC-4)", "frequency": "annual",
     "day": 29, "month": 10, "description": "MCA financial statements"},
    # Statutory audit
    {"label": "Statutory Audit", "frequency": "annual",
     "day": 30, "month": 9, "description": "Companies Act statutory audit"},
]


def _next_due_date(item, from_date):
    """Calculate the next due date for a compliance item from `from_date`."""

    year = from_date.year

    if item["frequency"] == "monthly":
        # Due on `day` of current month; if past, next month
        candidate = date(year, from_date.month, item["day"])
        if candidate < from_date:
            if from_date.month == 12:
                candidate = date(year + 1, 1, item["day"])
            else:
                candidate = date(year, from_date.month + 1, item["day"])
        return candidate

    if item["frequency"] in ("quarterly", "annual"):
        candidate = date(year, item["month"], item["day"])
        if candidate < from_date:
            candidate = date(year + 1, item["month"], item["day"])
        return candidate

    return None


def generate_compliance_calendar(from_date=None, days_ahead=90):
    """
    Generate compliance calendar for next N days.

    Args:
        from_date: starting date (default today)
        days_ahead: how many days ahead to look (default 90)
    """

    company_id = get_current_company_id()
    from_date = from_date or date.today()
    horizon_end = from_date + timedelta(days=days_ahead)

    upcoming = []
    for item in _COMPLIANCE_ITEMS:
        next_due = _next_due_date(item, from_date)
        if next_due and next_due <= horizon_end:
            upcoming.append({
                "label": item["label"],
                "frequency": item["frequency"],
                "description": item["description"],
                "due_date": next_due.isoformat(),
                "days_until_due": (next_due - from_date).days,
                "urgency": (
                    "overdue" if (next_due - from_date).days < 0
                    else "critical" if (next_due - from_date).days <= 7
                    else "upcoming" if (next_due - from_date).days <= 30
                    else "future"
                ),
            })

    upcoming.sort(key=lambda x: x["due_date"])

    result = {
        "company_id": company_id,
        "from_date": from_date.isoformat(),
        "horizon_end": horizon_end.isoformat(),
        "days_ahead": days_ahead,
        "total_upcoming": len(upcoming),
        "items": upcoming,
        "summary": {
            "overdue": sum(1 for u in upcoming if u["urgency"] == "overdue"),
            "critical": sum(1 for u in upcoming if u["urgency"] == "critical"),
            "upcoming": sum(1 for u in upcoming if u["urgency"] == "upcoming"),
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="compliance_calendar",
        result=result,
        params={"from_date": from_date.isoformat(), "days_ahead": days_ahead},
    )
    return result
