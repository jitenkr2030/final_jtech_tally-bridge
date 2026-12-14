"""
JTech Tally Bridge - Item price list

Generates a price list from stock items master with standard
sales rates, MRP, and GST rates. Useful for:
- Customer quotations
- Sales team reference
- Catalogue preparation

Tier: Pro
Feature flag: item_price_list
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_price_list(category: str = None,
                        include_gst: bool = True) -> dict:
    """
    Generate item price list.

    Args:
        category: optional filter by parent stock group
        include_gst: include GST-inclusive prices
    """

    company_id = get_current_company_id()

    conditions = ["company_id = ?"]
    params = [company_id]

    if category:
        conditions.append("parent LIKE ?")
        params.append(f"%{category}%")

    where_clause = " AND ".join(conditions)

    with get_connection() as conn:
        items = [dict(r) for r in conn.execute(
            f"""
            SELECT name, parent, uom, hsn_code, gst_rate,
                   opening_rate, closing_qty, closing_value
            FROM stock_items
            WHERE {where_clause}
            ORDER BY parent, name
            """,
            params,
        ).fetchall()]

    # Calculate rate per item (from closing_value/closing_qty if available)
    rows = []
    for item in items:
        qty = item.get("closing_qty") or 0
        value = item.get("closing_value") or 0
        rate = (value / qty) if qty and qty > 0 else (item.get("opening_rate") or 0)
        gst_rate = item.get("gst_rate") or 0

        price_excl_gst = rate
        price_incl_gst = rate * (1 + gst_rate / 100) if gst_rate else rate

        rows.append({
            "item": item["name"],
            "category": item.get("parent"),
            "uom": item.get("uom"),
            "hsn_code": item.get("hsn_code"),
            "gst_rate": gst_rate,
            "rate_excl_gst": round(price_excl_gst, 2),
            "rate_incl_gst": round(price_incl_gst, 2) if include_gst else None,
            "stock_qty": round(qty, 3),
            "stock_value": round(value, 2),
        })

    result = {
        "company_id": company_id,
        "as_on": datetime.utcnow().date().isoformat(),
        "filter_category": category,
        "include_gst": include_gst,
        "total_items": len(rows),
        "items": rows,
        "summary": {
            "total_stock_value": round(sum(r["stock_value"] for r in rows), 2),
            "categories": len(set(r["category"] for r in rows if r["category"])),
        },
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="price_list",
        result=result,
        params={"category": category, "include_gst": include_gst},
    )
    return result
