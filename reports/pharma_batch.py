"""
JTech Tally Bridge - Pharma batch tracking

Pharma-specific extensions to batch_tracking:
- MRP-focused reporting
- Mfg date + expiry date both required
- Batch-wise sales analysis (which batches sold most)
- Near-expiry discount suggestions

Tier: Pro (pharma_batch_tracking feature)
"""

from datetime import date, datetime, timedelta

from reports.batch_tracking import (
    list_batches, get_expiry_alerts, get_expired_batches,
)
from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_pharma_batch_report(as_on: date = None) -> dict:
    """Generate pharma-specific batch report with MRP focus."""

    as_on = as_on or date.today()
    all_batches = list_batches(include_expired=True)
    pharma_batches = [b for b in all_batches if b.get("mrp")]

    # MRP analysis
    by_item = {}
    for b in pharma_batches:
        item = b["stock_item"]
        if item not in by_item:
            by_item[item] = {
                "item": item,
                "batches": [],
                "total_qty": 0,
                "total_mrp_value": 0.0,
                "min_mrp": None,
                "max_mrp": None,
                "earliest_expiry": None,
            }
        by_item[item]["batches"].append({
            "batch_number": b["batch_number"],
            "mfg_date": b["mfg_date"],
            "expiry_date": b["expiry_date"],
            "mrp": b["mrp"],
            "qty": b["qty"],
            "godown": b["godown"],
        })
        by_item[item]["total_qty"] += b["qty"] or 0
        by_item[item]["total_mrp_value"] += (b["qty"] or 0) * (b["mrp"] or 0)
        if by_item[item]["min_mrp"] is None or b["mrp"] < by_item[item]["min_mrp"]:
            by_item[item]["min_mrp"] = b["mrp"]
        if by_item[item]["max_mrp"] is None or b["mrp"] > by_item[item]["max_mrp"]:
            by_item[item]["max_mrp"] = b["mrp"]
        if b["expiry_date"]:
            if by_item[item]["earliest_expiry"] is None or \
               b["expiry_date"] < by_item[item]["earliest_expiry"]:
                by_item[item]["earliest_expiry"] = b["expiry_date"]

    # Near-expiry batches (3 months) — suggest discount
    near_expiry_threshold = as_on + timedelta(days=90)
    near_expiry = []
    for b in pharma_batches:
        if not b["expiry_date"]:
            continue
        try:
            exp_date = datetime.fromisoformat(b["expiry_date"]).date()
        except (ValueError, TypeError):
            continue
        if as_on <= exp_date <= near_expiry_threshold:
            days_left = (exp_date - as_on).days
            # Suggest progressive discount
            if days_left <= 30:
                suggested_discount = 30
            elif days_left <= 60:
                suggested_discount = 15
            else:
                suggested_discount = 5
            near_expiry.append({
                "stock_item": b["stock_item"],
                "batch_number": b["batch_number"],
                "expiry_date": b["expiry_date"],
                "days_left": days_left,
                "qty": b["qty"],
                "mrp": b["mrp"],
                "suggested_discount_pct": suggested_discount,
                "suggested_sale_price": round(
                    (b["mrp"] or 0) * (1 - suggested_discount / 100), 2
                ),
            })

    result = {
        "company_id": get_current_company_id(),
        "as_on": as_on.isoformat(),
        "pharma_specific": True,
        "summary": {
            "total_pharma_items": len(by_item),
            "total_batches": len(pharma_batches),
            "near_expiry_3_months": len(near_expiry),
            "total_mrp_value": round(
                sum(i["total_mrp_value"] for i in by_item.values()), 2
            ),
        },
        "by_item": sorted(by_item.values(), key=lambda x: -x["total_mrp_value"]),
        "near_expiry_with_discount_suggestions": near_expiry,
    }

    save_report_snapshot(
        company_id=get_current_company_id(),
        report_type="pharma_batch_report",
        result=result,
        params={"as_on": as_on.isoformat()},
    )
    return result
