"""
JTech Tally Bridge - Purchase Analysis Report

Tracks purchases for a financial year broken down by:
- Month
- Supplier (party)
- Item (stock_item)
- Price trends over time

Generates multiple views:
1. Monthly summary (month-wise totals)
2. Supplier-wise summary (top suppliers)
3. Item-wise summary (most purchased items)
4. Item × Supplier matrix (who supplied what)
5. Price trend (rate over time per item)

Includes both Purchase vouchers AND Debit Notes (purchase returns)
as negative quantities.

Tier: Pro (requires vouchers_read_unlimited for full FY)
Feature flag: report_purchase_analysis (added to Pro tier)
"""

from datetime import date, datetime, timedelta
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


PURCHASE_VOUCHER_TYPES = ("Purchase",)
PURCHASE_RETURN_TYPES = ("Debit Note",)


def _fy_range(financial_year: str):
    """
    Parse FY string like '2025-26' or '2025-2026' to (start_date, end_date).
    Indian FY: April 1 to March 31.
    """

    try:
        if "-" in financial_year:
            parts = financial_year.split("-")
            start_year = int(parts[0])
        else:
            start_year = int(financial_year[:4])
    except (ValueError, IndexError):
        # Default to current FY
        today = date.today()
        if today.month >= 4:
            return date(today.year, 4, 1), date(today.year + 1, 3, 31)
        return date(today.year - 1, 4, 1), date(today.year, 3, 31)

    return date(start_year, 4, 1), date(start_year + 1, 3, 31)


def _current_fy():
    today = date.today()
    if today.month >= 4:
        return f"{today.year}-{str(today.year + 1)[-2:]}"
    return f"{today.year - 1}-{str(today.year)[-2:]}"


def _month_label(yyyymm: str) -> str:
    """Convert '202511' to 'Nov 2025'."""

    if not yyyymm or len(yyyymm) < 6:
        return yyyymm or ""
    try:
        y = int(yyyymm[:4])
        m = int(yyyymm[4:6])
        return date(y, m, 1).strftime("%b %Y")
    except (ValueError, IndexError):
        return yyyymm


def generate_purchase_analysis(financial_year: str = None,
                               supplier: str = None,
                               item: str = None):
    """
    Generate purchase analysis for the FY.

    Args:
        financial_year: e.g. '2025-26'. Defaults to current FY.
        supplier: optional filter by supplier name
        item: optional filter by stock item name

    Returns:
        dict with monthly, supplier, item breakdowns + matrix + price trends
    """

    company_id = get_current_company_id()
    fy = financial_year or _current_fy()
    fy_start, fy_end = _fy_range(fy)

    df_str = fy_start.strftime("%Y%m%d")
    dt_str = fy_end.strftime("%Y%m%d")

    log.info(
        "Generating purchase analysis: company=%s FY=%s (%s to %s)",
        company_id, fy, df_str, dt_str,
    )

    all_purchase_types = PURCHASE_VOUCHER_TYPES + PURCHASE_RETURN_TYPES
    placeholders = ",".join(["?"] * len(all_purchase_types))

    # Build filter conditions
    conditions = [
        f"v.company_id = ?",
        f"v.voucher_date >= ?",
        f"v.voucher_date <= ?",
        f"v.voucher_type IN ({placeholders})",
    ]
    params = [company_id, df_str, dt_str, *all_purchase_types]

    if supplier:
        conditions.append("v.party LIKE ?")
        params.append(f"%{supplier}%")
    if item:
        conditions.append("via.stock_item LIKE ?")
        params.append(f"%{item}%")

    where_clause = " AND ".join(conditions)

    with get_connection() as conn:
        # 1. All inventory allocations for purchases in FY
        rows = [dict(r) for r in conn.execute(
            f"""
            SELECT v.id AS voucher_id,
                   v.voucher_type AS voucher_type,
                   v.voucher_number AS voucher_number,
                   v.voucher_date AS voucher_date,
                   v.party AS supplier,
                   v.amount AS voucher_amount,
                   via.stock_item AS stock_item,
                   via.qty AS qty,
                   via.rate AS rate,
                   via.amount AS line_amount,
                   via.hsn_code AS hsn_code
            FROM vouchers v
            JOIN voucher_inventory_allocations via ON via.voucher_id = v.id
            WHERE {where_clause}
            ORDER BY v.voucher_date, v.voucher_number
            """,
            params,
        ).fetchall()]

        # 2. Vouchers without inventory allocations (services, etc.)
        non_inventory_rows = [dict(r) for r in conn.execute(
            f"""
            SELECT v.id AS voucher_id,
                   v.voucher_type AS voucher_type,
                   v.voucher_number AS voucher_number,
                   v.voucher_date AS voucher_date,
                   v.party AS supplier,
                   v.amount AS voucher_amount
            FROM vouchers v
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type IN ({placeholders})
              AND v.id NOT IN (
                  SELECT DISTINCT voucher_id FROM voucher_inventory_allocations
              )
            ORDER BY v.voucher_date, v.voucher_number
            """,
            [company_id, df_str, dt_str, *all_purchase_types],
        ).fetchall()]

    # Process inventory rows
    # Returns reduce the totals
    for r in rows:
        r["is_return"] = r["voucher_type"] in PURCHASE_RETURN_TYPES
        # For returns, qty and amount are typically negative already in Tally
        # but we make sure returns subtract
        if r["is_return"]:
            if r["qty"] and r["qty"] > 0:
                r["qty"] = -r["qty"]
            if r["line_amount"] and r["line_amount"] > 0:
                r["line_amount"] = -r["line_amount"]

    # 3. Build aggregations
    # (a) Monthly summary
    monthly = {}
    # (b) Supplier-wise
    by_supplier = {}
    # (c) Item-wise
    by_item = {}
    # (d) Item × Supplier matrix
    item_supplier = {}
    # (e) Price trends (item → list of (month, avg_rate))
    price_trends = {}

    total_purchase_value = 0.0
    total_return_value = 0.0
    total_qty = 0.0

    for r in rows:
        vdate = str(r["voucher_date"] or "")
        month_key = vdate[:6] if len(vdate) >= 6 else "unknown"
        month_label = _month_label(month_key)

        supplier_name = r["supplier"] or "(unknown supplier)"
        item_name = r["stock_item"] or "(unknown item)"
        qty = r["qty"] or 0
        rate = r["rate"]
        line_amount = r["line_amount"] or 0
        is_return = r["is_return"]

        # Monthly aggregation
        if month_label not in monthly:
            monthly[month_label] = {
                "month": month_label,
                "purchase_value": 0.0,
                "return_value": 0.0,
                "net_value": 0.0,
                "voucher_count": 0,
                "voucher_ids": set(),
            }
        if is_return:
            monthly[month_label]["return_value"] += abs(line_amount)
        else:
            monthly[month_label]["purchase_value"] += abs(line_amount)
        monthly[month_label]["voucher_ids"].add(r["voucher_id"])

        # Supplier aggregation
        if supplier_name not in by_supplier:
            by_supplier[supplier_name] = {
                "supplier": supplier_name,
                "total_value": 0.0,
                "voucher_count": 0,
                "voucher_ids": set(),
                "items_supplied": set(),
            }
        by_supplier[supplier_name]["total_value"] += abs(line_amount)
        by_supplier[supplier_name]["voucher_ids"].add(r["voucher_id"])
        by_supplier[supplier_name]["items_supplied"].add(item_name)

        # Item aggregation
        if item_name not in by_item:
            by_item[item_name] = {
                "item": item_name,
                "total_qty": 0.0,
                "total_value": 0.0,
                "avg_rate": None,
                "supplier_count": 0,
                "suppliers": set(),
                "hsn_code": r.get("hsn_code"),
            }
        by_item[item_name]["total_qty"] += qty
        by_item[item_name]["total_value"] += abs(line_amount)
        by_item[item_name]["suppliers"].add(supplier_name)

        # Item × Supplier matrix
        key = (item_name, supplier_name)
        if key not in item_supplier:
            item_supplier[key] = {
                "item": item_name,
                "supplier": supplier_name,
                "qty": 0.0,
                "value": 0.0,
                "voucher_count": 0,
                "voucher_ids": set(),
            }
        item_supplier[key]["qty"] += qty
        item_supplier[key]["value"] += abs(line_amount)
        item_supplier[key]["voucher_ids"].add(r["voucher_id"])

        # Price trend
        if rate is not None and qty and qty > 0 and not is_return:
            if item_name not in price_trends:
                price_trends[item_name] = {}
            if month_label not in price_trends[item_name]:
                price_trends[item_name][month_label] = {"rates": [], "qtys": []}
            price_trends[item_name][month_label]["rates"].append(rate)
            price_trends[item_name][month_label]["qtys"].append(qty)

        # Totals
        if is_return:
            total_return_value += abs(line_amount)
        else:
            total_purchase_value += abs(line_amount)
        total_qty += qty

    # 4. Finalize structures (convert sets to counts/lists)
    monthly_list = []
    for m_label, data in sorted(monthly.items()):
        monthly_list.append({
            "month": m_label,
            "purchase_value": round(data["purchase_value"], 2),
            "return_value": round(data["return_value"], 2),
            "net_value": round(data["purchase_value"] - data["return_value"], 2),
            "voucher_count": len(data["voucher_ids"]),
        })

    suppliers_list = []
    for s_name, data in sorted(by_supplier.items(),
                                key=lambda x: -x[1]["total_value"]):
        suppliers_list.append({
            "supplier": s_name,
            "total_value": round(data["total_value"], 2),
            "voucher_count": len(data["voucher_ids"]),
            "items_supplied_count": len(data["items_supplied"]),
        })

    items_list = []
    for i_name, data in sorted(by_item.items(),
                                key=lambda x: -x[1]["total_value"]):
        avg_rate = (
            data["total_value"] / data["total_qty"]
            if data["total_qty"] and data["total_qty"] > 0
            else None
        )
        items_list.append({
            "item": i_name,
            "total_qty": round(data["total_qty"], 3),
            "total_value": round(data["total_value"], 2),
            "avg_rate": round(avg_rate, 2) if avg_rate else None,
            "supplier_count": len(data["suppliers"]),
            "hsn_code": data["hsn_code"],
        })

    matrix_list = []
    for (i_name, s_name), data in sorted(
        item_supplier.items(),
        key=lambda x: -x[1]["value"]
    ):
        matrix_list.append({
            "item": i_name,
            "supplier": s_name,
            "qty": round(data["qty"], 3),
            "value": round(data["value"], 2),
            "voucher_count": len(data["voucher_ids"]),
        })

    # Price trends finalization
    price_trend_list = []
    for i_name, month_data in sorted(price_trends.items()):
        trend_points = []
        for m_label, info in sorted(month_data.items()):
            # Quantity-weighted average rate per month
            total_qty = sum(info["qtys"])
            if total_qty > 0:
                weighted_rate = sum(
                    r * q for r, q in zip(info["rates"], info["qtys"])
                ) / total_qty
                trend_points.append({
                    "month": m_label,
                    "avg_rate": round(weighted_rate, 2),
                    "qty": round(total_qty, 3),
                })
        if trend_points:
            # Price change from first to last month
            first = trend_points[0]["avg_rate"]
            last = trend_points[-1]["avg_rate"]
            change_pct = (
                ((last - first) / first) * 100 if first else None
            )
            price_trend_list.append({
                "item": i_name,
                "trend": trend_points,
                "first_rate": first,
                "last_rate": last,
                "change_pct": round(change_pct, 2) if change_pct is not None else None,
                "trend_direction": (
                    "increasing" if last > first
                    else "decreasing" if last < first
                    else "stable"
                ),
            })

    result = {
        "company_id": company_id,
        "financial_year": fy,
        "fy_start": fy_start.isoformat(),
        "fy_end": fy_end.isoformat(),
        "filters": {
            "supplier": supplier,
            "item": item,
        },
        "summary": {
            "total_purchase_value": round(total_purchase_value, 2),
            "total_return_value": round(total_return_value, 2),
            "net_purchase_value": round(total_purchase_value - total_return_value, 2),
            "total_qty": round(total_qty, 3),
            "unique_suppliers": len(by_supplier),
            "unique_items": len(by_item),
            "total_vouchers": len(set(r["voucher_id"] for r in rows)),
            "non_inventory_vouchers": len(non_inventory_rows),
        },
        "monthly_breakdown": monthly_list,
        "supplier_breakdown": suppliers_list,
        "item_breakdown": items_list,
        "item_supplier_matrix": matrix_list,
        "price_trends": price_trend_list,
        "non_inventory_purchases": [
            {
                "voucher_number": r["voucher_number"],
                "voucher_date": r["voucher_date"],
                "supplier": r["supplier"],
                "amount": r["voucher_amount"],
            }
            for r in non_inventory_rows
        ],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="purchase_analysis",
        result=result,
        params={
            "financial_year": fy,
            "supplier": supplier,
            "item": item,
        },
    )
    return result
