"""
JTech Tally Bridge - Stock Ageing Report

Analyzes how long stock items have been sitting in inventory.
Useful for identifying dead stock and slow-moving items.

Buckets: 0-30, 31-60, 61-90, 91-180, 180+ days
Based on the last inward voucher date for each stock item.

Tier: Pro
Feature flag: stock_ageing
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


BUCKETS = [
    ("0-30 days", 0, 30),
    ("31-60 days", 31, 60),
    ("61-90 days", 61, 90),
    ("91-180 days", 91, 180),
    ("180+ days", 181, 99999),
]


def _bucket_for(age_days):
    for label, lo, hi in BUCKETS:
        if lo <= age_days <= hi:
            return label
    return "180+ days"


def generate_stock_ageing(as_on=None):
    """
    Generate stock ageing report.

    For each stock item with closing_qty > 0, find the last inward
    voucher date (Purchase / Sales Return / Stock Journal inbound)
    and bucket by age.
    """

    company_id = get_current_company_id()
    as_on = as_on or date.today()
    as_on_int = int(as_on.strftime("%Y%m%d"))

    with get_connection() as conn:
        # All stock items with non-zero closing
        items = [dict(r) for r in conn.execute(
            """
            SELECT name, parent, uom, closing_qty, closing_value
            FROM stock_items
            WHERE company_id = ? AND closing_qty > 0
            ORDER BY name
            """,
            (company_id,),
        ).fetchall()]

        if items:
            # Last inward date per stock item
            placeholders = ",".join(["?"] * len(items))
            last_inward = conn.execute(
                f"""
                SELECT via.stock_item AS stock_item,
                       MAX(v.voucher_date) AS last_date
                FROM voucher_inventory_allocations via
                JOIN vouchers v ON v.id = via.voucher_id
                WHERE v.company_id = ?
                  AND v.voucher_date <= ?
                  AND via.qty > 0
                  AND via.stock_item IN ({placeholders})
                GROUP BY via.stock_item
                """,
                [company_id, as_on_int] + [i["name"] for i in items],
            ).fetchall()
            last_inward_map = {r["stock_item"]: r["last_date"] for r in last_inward}
        else:
            last_inward_map = {}

    rows = []
    bucket_totals = {b[0]: {"qty": 0.0, "value": 0.0} for b in BUCKETS}

    for item in items:
        last_date_str = last_inward_map.get(item["name"])
        if last_date_str:
            try:
                last_date = datetime.strptime(
                    str(last_date_str), "%Y%m%d"
                ).date()
                age_days = (as_on - last_date).days
                bucket = _bucket_for(max(age_days, 0))
                last_inward_display = last_date.isoformat()
            except ValueError:
                bucket = "180+ days"
                last_inward_display = str(last_date_str)
        else:
            # No inward voucher found - use opening balance date
            bucket = "180+ days"
            last_inward_display = "opening"

        qty = item["closing_qty"] or 0
        value = item["closing_value"] or 0

        rows.append({
            "stock_item": item["name"],
            "parent": item["parent"],
            "uom": item["uom"],
            "qty": qty,
            "value": value,
            "last_inward": last_inward_display,
            "age_bucket": bucket,
        })

        bucket_totals[bucket]["qty"] += qty
        bucket_totals[bucket]["value"] += value

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "buckets": [b[0] for b in BUCKETS],
        "rows": rows,
        "bucket_totals": {
            k: {"qty": round(v["qty"], 3), "value": round(v["value"], 2)}
            for k, v in bucket_totals.items()
        },
        "grand_total_qty": round(sum(r["qty"] for r in rows), 3),
        "grand_total_value": round(sum(r["value"] for r in rows), 2),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="stock_ageing",
        result=result,
        params={"as_on": as_on.isoformat()},
    )
    return result
