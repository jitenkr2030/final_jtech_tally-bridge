"""
JTech Tally Bridge - GST Reconciliation Dashboard

Visual dashboard showing GSTR-2B vs purchase register reconciliation.
The KILLER FEATURE for Indian businesses.

Displays:
- Match rate gauge
- ITC at risk
- Mismatch breakdown
- Supplier-wise summary
- Action items

Tier: Business (gst_reconciliation_dashboard)
"""

from datetime import date, datetime
from typing import Dict

from core.company_context import get_current_company_id
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_dashboard(recon_result: Dict = None,
                       gstr2b_file: str = None) -> Dict:
    """
    Generate GST reconciliation dashboard.

    Args:
        recon_result: pre-computed reconciliation result
        gstr2b_file: path to 2B JSON (will trigger reconciliation)

    Returns: dashboard-ready data
    """

    if not recon_result:
        from compliance.gstr2b_recon import reconcile
        recon_result = reconcile(gstr2b_file=gstr2b_file)

    if recon_result.get("error"):
        return recon_result

    summary = recon_result["summary"]
    itc = recon_result["itc_summary"]

    # Supplier-wise breakdown
    supplier_summary = {}
    all_entries = (
        recon_result.get("matched", []) +
        recon_result.get("mismatched", []) +
        recon_result.get("missing_in_books", []) +
        recon_result.get("missing_in_2b", [])
    )

    for entry in all_entries:
        gstin = entry.get("supplier_gstin", "Unknown")
        if gstin not in supplier_summary:
            supplier_summary[gstin] = {
                "gstin": gstin,
                "matched": 0, "mismatched": 0,
                "missing_in_books": 0, "missing_in_2b": 0,
                "itc_available": 0, "itc_at_risk": 0,
            }
        status = entry.get("status", "")
        if status in supplier_summary[gstin]:
            supplier_summary[gstin][status] += 1
        if entry.get("itc_total"):
            if status in ("matched", "mismatched"):
                supplier_summary[gstin]["itc_available"] += entry["itc_total"]
            elif status == "missing_in_books":
                supplier_summary[gstin]["itc_available"] += entry.get("itc_total", 0)
            elif status == "missing_in_2b":
                supplier_summary[gstin]["itc_at_risk"] += entry.get("amount", 0) * 0.18

    suppliers = sorted(
        supplier_summary.values(),
        key=lambda x: x["itc_at_risk"],
        reverse=True
    )

    dashboard = {
        "company_id": get_current_company_id(),
        "title": "GST Reconciliation Dashboard",
        "filing_period": recon_result.get("filing_period"),
        "reconciliation_date": recon_result.get("reconciliation_date"),
        "kpi_cards": {
            "match_rate": summary["match_rate"],
            "total_2b_invoices": summary["total_2b_invoices"],
            "matched": summary["matched"],
            "mismatched": summary["mismatched"],
            "missing_in_books": summary["missing_in_books"],
            "missing_in_2b": summary["missing_in_2b"],
            "itc_available": itc["itc_total_available"],
            "itc_at_risk": itc["itc_at_risk"],
            "itc_matched": itc["itc_matched"],
        },
        "charts": {
            "match_breakdown": {
                "matched": summary["matched"],
                "mismatched": summary["mismatched"],
                "missing_in_books": summary["missing_in_books"],
                "missing_in_2b": summary["missing_in_2b"],
            },
            "itc_breakdown": {
                "claimed": itc["itc_matched"],
                "disputed": itc["itc_mismatched"],
                "not_recorded": itc["itc_missing_in_books"],
                "at_risk": itc["itc_at_risk"],
            },
        },
        "supplier_summary": suppliers[:20],
        "action_items": recon_result.get("recommendations", []),
        "detail_links": {
            "matched": f"View {summary['matched']} matched invoices",
            "mismatched": f"View {summary['mismatched']} mismatched invoices",
            "missing_in_books": f"View {summary['missing_in_books']} invoices not in books",
            "missing_in_2b": f"View {summary['missing_in_2b']} invoices not in 2B",
        },
    }

    save_report_snapshot(
        company_id=get_current_company_id(),
        report_type="gst_recon_dashboard",
        result=dashboard,
        params={"filing_period": recon_result.get("filing_period")},
    )

    return dashboard
