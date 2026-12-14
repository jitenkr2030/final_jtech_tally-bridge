"""
JTech Tally Bridge - Godown transfer reports

Analyzes Stock Journal vouchers to report stock transfers
between godowns.

Identifies:
- Inward transfers (received at a godown)
- Outward transfers (dispatched from a godown)
- Net movement per godown
- Top transferred items

Tier: Pro
Feature flag: godown_transfer_reports
"""

from datetime import date, datetime
from typing import Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


TRANSFER_VOUCHER_TYPES = ("Stock Journal", "Stock Journal Transfer",
                          "Physical Stock", "Transfer")


def generate_godown_transfers(date_from=None, date_to=None) -> dict:
    """
    Generate godown transfer report for the date range.
    """

    company_id = get_current_company_id()

    if not (date_from and date_to):
        today = date.today()
        if today.month >= 4:
            date_from = date_from or date(today.year, 4, 1)
            date_to = date_to or date(today.year + 1, 3, 31)
        else:
            date_from = date_from or date(today.year - 1, 4, 1)
            date_to = date_to or date(today.year, 3, 31)

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    placeholders = ",".join(["?"] * len(TRANSFER_VOUCHER_TYPES))

    with get_connection() as conn:
        transfers = [dict(r) for r in conn.execute(
            f"""
            SELECT v.id, v.voucher_type, v.voucher_number, v.voucher_date,
                   v.narration,
                   via.stock_item, via.godown, via.qty, via.amount
            FROM vouchers v
            JOIN voucher_inventory_allocations via ON via.voucher_id = v.id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type IN ({placeholders})
            ORDER BY v.voucher_date, v.voucher_number
            """,
            [company_id, df_str, dt_str, *TRANSFER_VOUCHER_TYPES],
        ).fetchall()]

    # In Tally Stock Journal, source godown has negative qty and
    # destination has positive qty. Same stock_item appears twice.
    by_godown = {}
    by_item = {}
    by_pair = {}  # (from_godown, to_godown, item)

    # Group lines by voucher to pair in/out
    by_voucher = {}
    for t in transfers:
        v_id = t["id"]
        by_voucher.setdefault(v_id, []).append(t)

    for v_id, lines in by_voucher.items():
        out_lines = [l for l in lines if (l["qty"] or 0) < 0]
        in_lines = [l for l in lines if (l["qty"] or 0) > 0]

        # For each in-line, find matching out-line by stock_item
        for in_line in in_lines:
            item = in_line["stock_item"]
            to_godown = in_line.get("godown") or "(unspecified)"
            qty_in = abs(in_line["qty"] or 0)

            # Find matching out line
            matching_out = next((l for l in out_lines if l["stock_item"] == item), None)
            from_godown = (matching_out.get("godown") if matching_out else None) or "(unspecified)"
            qty_out = abs(matching_out["qty"]) if matching_out else 0

            # Net movement
            qty_transferred = min(qty_in, qty_out) if matching_out else qty_in

            # Aggregate by godown
            for godown, sign, qty in [
                (from_godown, -1, qty_transferred),
                (to_godown, +1, qty_transferred),
            ]:
                if godown not in by_godown:
                    by_godown[godown] = {
                        "godown": godown,
                        "in_qty": 0.0, "out_qty": 0.0,
                        "in_value": 0.0, "out_value": 0.0,
                        "voucher_count": 0,
                        "voucher_ids": set(),
                    }
                if sign > 0:
                    by_godown[godown]["in_qty"] += qty
                    by_godown[godown]["in_value"] += abs(in_line["amount"] or 0)
                else:
                    by_godown[godown]["out_qty"] += qty
                    by_godown[godown]["out_value"] += abs(matching_out["amount"] or 0) if matching_out else 0
                by_godown[godown]["voucher_ids"].add(v_id)

            # By item
            if item not in by_item:
                by_item[item] = {
                    "item": item,
                    "qty_transferred": 0.0,
                    "transfer_count": 0,
                }
            by_item[item]["qty_transferred"] += qty_transferred
            by_item[item]["transfer_count"] += 1

            # By pair
            pair_key = (from_godown, to_godown, item)
            if pair_key not in by_pair:
                by_pair[pair_key] = {
                    "from_godown": from_godown,
                    "to_godown": to_godown,
                    "item": item,
                    "qty": 0.0,
                    "count": 0,
                }
            by_pair[pair_key]["qty"] += qty_transferred
            by_pair[pair_key]["count"] += 1

    # Finalize
    godowns_list = []
    for g_name, data in sorted(by_godown.items()):
        godowns_list.append({
            "godown": g_name,
            "in_qty": round(data["in_qty"], 3),
            "out_qty": round(data["out_qty"], 3),
            "net_qty": round(data["in_qty"] - data["out_qty"], 3),
            "in_value": round(data["in_value"], 2),
            "out_value": round(data["out_value"], 2),
            "voucher_count": len(data["voucher_ids"]),
        })

    items_list = sorted(
        [{"item": v["item"], "qty": round(v["qty_transferred"], 3),
          "count": v["transfer_count"]} for v in by_item.values()],
        key=lambda x: -x["qty"],
    )

    pairs_list = sorted(
        [{"from": v["from_godown"], "to": v["to_godown"],
          "item": v["item"], "qty": round(v["qty"], 3),
          "count": v["count"]} for v in by_pair.values()],
        key=lambda x: -x["qty"],
    )

    result = {
        "company_id": company_id,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "summary": {
            "total_transfers": len(by_voucher),
            "total_qty_moved": round(sum(v["qty_transferred"] for v in by_item.values()), 3),
            "godowns_involved": len(by_godown),
            "items_transferred": len(by_item),
        },
        "by_godown": godowns_list,
        "by_item": items_list[:20],
        "by_pair": pairs_list[:20],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="godown_transfers",
        result=result,
        params={"from": date_from.isoformat(), "to": date_to.isoformat()},
    )
    return result
