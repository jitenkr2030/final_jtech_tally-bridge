"""
JTech Tally Bridge - Multi-godown stock summary

Godown-wise stock position with qty + value per godown.

For each (godown, stock_item), reports:
- Opening qty
- Inward qty (purchases, transfers in, sales returns)
- Outward qty (sales, transfers out, purchase returns)
- Closing qty
- Closing value

Tier: Pro
Feature flag: godown_stock_summary
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_godown_stock_summary(as_on=None) -> dict:
    """
    Generate godown-wise stock position as on a date.

    Args:
        as_on: cutoff date (default today)
    """

    company_id = get_current_company_id()
    as_on = as_on or date.today()
    as_on_int = int(as_on.strftime("%Y%m%d"))

    with get_connection() as conn:
        # Closing stock per (godown, item) from voucher inventory
        movements = [dict(r) for r in conn.execute(
            """
            SELECT via.godown AS godown,
                   via.stock_item AS stock_item,
                   SUM(CASE WHEN via.qty > 0 THEN via.qty ELSE 0 END) AS qty_in,
                   SUM(CASE WHEN via.qty < 0 THEN -via.qty ELSE 0 END) AS qty_out,
                   SUM(ABS(via.amount)) AS total_value
            FROM voucher_inventory_allocations via
            JOIN vouchers v ON v.id = via.voucher_id
            WHERE v.company_id = ?
              AND v.voucher_date <= ?
            GROUP BY via.godown, via.stock_item
            ORDER BY via.godown, via.stock_item
            """,
            (company_id, as_on_int),
        ).fetchall()]

        # Stock item masters for context
        items_master = {r["name"]: dict(r) for r in conn.execute(
            """
            SELECT name, parent, uom, hsn_code
            FROM stock_items WHERE company_id = ?
            """,
            (company_id,),
        ).fetchall()}

        # Godown masters
        godowns = [dict(r) for r in conn.execute(
            "SELECT name, parent FROM godowns WHERE company_id = ? ORDER BY name",
            (company_id,),
        ).fetchall()]

    # Build per-godown summary
    by_godown = {}
    all_rows = []

    for m in movements:
        godown = m["godown"] or "(unspecified)"
        item_name = m["stock_item"]

        # Closing qty = qty_in - qty_out
        qty_in = m["qty_in"] or 0
        qty_out = m["qty_out"] or 0
        closing_qty = qty_in - qty_out

        master = items_master.get(item_name, {})

        row = {
            "godown": godown,
            "item": item_name,
            "parent": master.get("parent"),
            "uom": master.get("uom"),
            "hsn_code": master.get("hsn_code"),
            "qty_in": round(qty_in, 3),
            "qty_out": round(qty_out, 3),
            "closing_qty": round(closing_qty, 3),
            "total_value": round(m["total_value"] or 0, 2),
        }
        all_rows.append(row)

        if godown not in by_godown:
            by_godown[godown] = {
                "godown": godown,
                "items": 0,
                "total_qty": 0.0,
                "total_value": 0.0,
            }
        by_godown[godown]["items"] += 1
        by_godown[godown]["total_qty"] += closing_qty
        by_godown[godown]["total_value"] += m["total_value"] or 0

    godowns_summary = []
    for g_name, data in sorted(by_godown.items()):
        godowns_summary.append({
            "godown": g_name,
            "items": data["items"],
            "total_qty": round(data["total_qty"], 3),
            "total_value": round(data["total_value"], 2),
        })

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "summary": {
            "total_godowns": len(by_godown),
            "total_items": len(all_rows),
            "total_qty": round(sum(r["closing_qty"] for r in all_rows), 3),
            "total_value": round(sum(r["total_value"] for r in all_rows), 2),
        },
        "godowns": godowns_summary,
        "items_by_godown": all_rows,
        "registered_godowns": [g["name"] for g in godowns],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="godown_stock_summary",
        result=result,
        params={"as_on": as_on.isoformat()},
    )
    return result
