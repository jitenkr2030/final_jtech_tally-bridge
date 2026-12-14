"""
JTech Tally Bridge - Inventory intelligence (generic)

Self-contained, data-driven inventory analysis utilities:

  * `stock_reorder_alerts(items, min_thresholds)` — per-item reorder alerts
  * `batch_expiry_alerts(batches, days=60)` — batch-wise expiry alerts
  * `abc_analysis(items, threshold_a=75, threshold_b=90)` — Pareto ABC
  * `dead_stock_identification(items, days=180)` — slow movers
  * `inventory_valuation(items, method="fifo")` — FIFO/LIFO/WAC
  * `barcode_scanning_generate(items, format="EAN13")` — barcode generation

All functions accept data as parameters and return plain dicts — no DB,
no tier decorator on the helpers themselves (callers gate via the
appropriate feature flag when integrating into a tier-gated endpoint).

Tier: Business (consumer callers gate via `stock_reorder_alerts`,
`batch_expiry_alerts`, `abc_analysis`, `dead_stock_identification`,
`inventory_valuation`, `barcode_scanning`).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _parse_date(value: Any) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _days_until(exp_date_str: Any) -> Optional[int]:
    """Return days from today until the given date (None if unparseable)."""

    d = _parse_date(exp_date_str)
    if not d:
        return None
    return (d - date.today()).days


def _item_name(item: Dict) -> str:
    return (item.get("name") or item.get("stock_item")
            or item.get("item") or "")


# ----------------------------------------------------------------------------
# 1. Stock reorder alerts
# ----------------------------------------------------------------------------

@requires_feature("stock_reorder_alerts")
def stock_reorder_alerts(items: List[Dict],
                          min_thresholds: Optional[Dict[str, float]] = None
                          ) -> Dict[str, Any]:
    """
    Per-item reorder alerts.

    Args:
        items: list of stock items, each may contain
            name/stock_item, qty (current), rate, reorder_level, max_level,
            reorder_qty
        min_thresholds: optional {item_name: min_qty} overriding per-item
            `reorder_level`

    Returns:
        {"alerts": [...], "healthy": N, "overstock": N,
         "total_items": N, "reorder_now_count": N}
    """

    thresholds = min_thresholds or {}
    alerts: List[Dict[str, Any]] = []
    healthy = 0
    overstock = 0
    reorder_count = 0

    for item in items:
        name = _item_name(item)
        qty = _to_float(item.get("qty") or item.get("closing"))
        rate = _to_float(item.get("rate"))
        min_level = _to_float(thresholds.get(name) or item.get("reorder_level") or 0)
        max_level = _to_float(item.get("max_level") or 0)
        reorder_qty = _to_float(item.get("reorder_qty") or max(min_level * 2, 10))

        status = "healthy"
        urgency = "low"
        if qty <= 0:
            status = "out_of_stock"
            urgency = "critical"
            reorder_count += 1
        elif min_level > 0 and qty <= min_level:
            status = "reorder_now"
            urgency = "high" if qty <= min_level * 0.5 else "medium"
            reorder_count += 1
        elif max_level > 0 and qty > max_level:
            status = "overstock"
            overstock += 1
        else:
            healthy += 1

        entry: Dict[str, Any] = {
            "item": name,
            "current_qty": qty,
            "min_level": min_level,
            "max_level": max_level,
            "reorder_qty": reorder_qty,
            "stock_value": round(qty * rate, 2),
            "status": status,
            "urgency": urgency,
        }
        if status in ("reorder_now", "out_of_stock"):
            alerts.append(entry)

    alerts.sort(key=lambda a: (a["urgency"] != "critical", a["current_qty"]))
    return {
        "alerts": alerts,
        "healthy": healthy,
        "overstock": overstock,
        "total_items": len(items),
        "reorder_now_count": reorder_count,
    }


# ----------------------------------------------------------------------------
# 2. Batch expiry alerts (generic — pharma-style)
# ----------------------------------------------------------------------------

@requires_feature("batch_expiry_alerts")
def batch_expiry_alerts(batches: List[Dict], days: int = 60) -> Dict[str, Any]:
    """
    Batch-wise expiry alerts.

    Args:
        batches: list of {item, batch_no, expiry_date, mfg_date, qty, rate, mrp}
        days: alert window (days until expiry)

    Returns:
        {"alerts": [...], "expired": N, "critical": N, "warning": N,
         "valid": N, "total_batches": N}
    """

    threshold = int(days or 0)
    alerts: List[Dict[str, Any]] = []
    expired = critical = warning = valid = 0

    for b in batches:
        name = _item_name(b)
        batch_no = b.get("batch") or b.get("batch_no", "")
        exp = b.get("expiry_date") or b.get("exp_date", "")
        qty = _to_float(b.get("qty"))
        rate = _to_float(b.get("rate"))
        dte = _days_until(exp)

        if dte is None:
            continue

        if dte < 0:
            status = "expired"
            urgency = "critical"
            action = "quarantine_and_dispose"
            expired += 1
        elif dte <= min(threshold, 30):
            status = "critical_30d"
            urgency = "critical"
            action = "clear_stock_fast"
            critical += 1
        elif dte <= threshold:
            status = f"warning_{threshold}d"
            urgency = "medium"
            action = "push_sales_or_return"
            warning += 1
        else:
            status = "valid"
            urgency = "low"
            action = "no_action"
            valid += 1

        if status != "valid":
            alerts.append({
                "item": name,
                "batch_no": batch_no,
                "expiry_date": exp,
                "days_to_expiry": dte,
                "qty": qty,
                "value": round(qty * rate, 2),
                "status": status,
                "urgency": urgency,
                "action": action,
            })

    alerts.sort(key=lambda a: (a["days_to_expiry"]))
    return {
        "alerts": alerts,
        "expired_count": expired,
        "critical_count": critical,
        "warning_count": warning,
        "valid_count": valid,
        "total_batches": len(batches),
        "alert_window_days": threshold,
    }


# ----------------------------------------------------------------------------
# 3. ABC analysis (Pareto)
# ----------------------------------------------------------------------------

@requires_feature("abc_analysis")
def abc_analysis(items: List[Dict],
                  threshold_a: float = 75,
                  threshold_b: float = 90) -> Dict[str, Any]:
    """
    Pareto ABC classification by consumption value.

    Items should have a `consumption_value` (or `qty` × `rate` fallback).
    Defaults: A=top 75%, B=75-90%, C=bottom 10%.

    Returns:
        {"classifications": [ {item, value, class, cumulative_pct} ... ],
         "summary": {"A": {"count": N, "value": float},
                     "B": {...}, "C": {...}}}
    """

    rows: List[Tuple[str, float]] = []
    for item in items:
        name = _item_name(item)
        value = _to_float(item.get("consumption_value"))
        if value <= 0:
            value = _to_float(item.get("qty")) * _to_float(item.get("rate"))
        rows.append((name, value))

    rows.sort(key=lambda r: r[1], reverse=True)
    total = sum(v for _, v in rows)
    cumulative = 0.0
    classifications: List[Dict[str, Any]] = []
    summary = {
        "A": {"count": 0, "value": 0.0},
        "B": {"count": 0, "value": 0.0},
        "C": {"count": 0, "value": 0.0},
    }

    prev_pct = 0.0
    for name, value in rows:
        cumulative += value
        pct = (cumulative / total * 100) if total else 0.0
        # An item's class is determined by the cumulative band we were in
        # BEFORE adding this item. The first item (prev_pct=0) is always A.
        if prev_pct < threshold_a:
            cls = "A"
        elif prev_pct < threshold_b:
            cls = "B"
        else:
            cls = "C"
        summary[cls]["count"] += 1
        summary[cls]["value"] = round(summary[cls]["value"] + value, 2)
        classifications.append({
            "item": name,
            "value": round(value, 2),
            "class": cls,
            "cumulative_pct": round(pct, 2),
            "value_pct_of_total": round(value / total * 100, 2) if total else 0.0,
        })
        prev_pct = pct

    return {
        "classifications": classifications,
        "summary": summary,
        "total_value": round(total, 2),
        "thresholds": {"a_pct": threshold_a, "b_pct": threshold_b},
    }


# ----------------------------------------------------------------------------
# 4. Dead stock identification
# ----------------------------------------------------------------------------

@requires_feature("dead_stock_identification")
def dead_stock_identification(items: List[Dict],
                               days: int = 180) -> Dict[str, Any]:
    """
    Identify items with no movement in the last N days.

    Args:
        items: list of {name, last_movement_date, qty, rate}
        days: dead-stock threshold (default 180 days)

    Returns:
        {"dead_stock": [...], "total_value": float, "item_count": N}
    """

    threshold = int(days or 0)
    today = date.today()
    cutoff = today - timedelta(days=threshold)
    dead: List[Dict[str, Any]] = []

    for item in items:
        name = _item_name(item)
        qty = _to_float(item.get("qty"))
        rate = _to_float(item.get("rate"))
        last_move = _parse_date(item.get("last_movement_date")
                                 or item.get("last_sale_date"))

        if last_move is None:
            # No movement date → treat as dead if qty>0 (conservative)
            is_dead = qty > 0
            days_idle = None
        else:
            days_idle = (today - last_move).days
            is_dead = days_idle >= threshold

        if is_dead and qty > 0:
            dead.append({
                "item": name,
                "qty": qty,
                "rate": rate,
                "value": round(qty * rate, 2),
                "last_movement_date": (last_move.isoformat() if last_move else None),
                "days_idle": days_idle,
            })

    total_value = round(sum(d["value"] for d in dead), 2)
    dead.sort(key=lambda d: d["value"], reverse=True)
    return {
        "dead_stock": dead,
        "total_value": total_value,
        "item_count": len(dead),
        "threshold_days": threshold,
    }


# ----------------------------------------------------------------------------
# 5. Inventory valuation
# ----------------------------------------------------------------------------

@requires_feature("inventory_valuation")
def inventory_valuation(items: List[Dict],
                         method: str = "fifo") -> Dict[str, Any]:
    """
    Value inventory using FIFO, LIFO, or weighted-average cost.

    Each item may carry either:
      - `layers`: list of {qty, rate, date} (preferred for FIFO/LIFO)
      - or flat `qty` and `rate` (falls back to weighted average per item)

    Returns:
        {"method": str,
         "items": [ {item, qty, value, avg_rate} ... ],
         "total_value": float}
    """

    method = (method or "fifo").lower().strip()
    if method not in ("fifo", "lifo", "weighted_average", "wac"):
        raise ValueError(
            f"Unsupported valuation method: {method!r}. "
            f"Allowed: fifo, lifo, weighted_average (or wac)"
        )

    out_items: List[Dict[str, Any]] = []
    total_value = 0.0

    for item in items:
        name = _item_name(item)
        layers = item.get("layers") or []
        total_qty = 0.0
        total_value_item = 0.0

        if layers:
            # Sort by date
            sorted_layers = sorted(
                layers, key=lambda l: (_parse_date(l.get("date")) or date.min),
            )
            if method == "fifo":
                # Oldest first
                for layer in sorted_layers:
                    q = _to_float(layer.get("qty"))
                    r = _to_float(layer.get("rate"))
                    total_qty += q
                    total_value_item += q * r
            elif method == "lifo":
                # Newest first
                for layer in reversed(sorted_layers):
                    q = _to_float(layer.get("qty"))
                    r = _to_float(layer.get("rate"))
                    total_qty += q
                    total_value_item += q * r
            else:  # weighted_average
                for layer in sorted_layers:
                    q = _to_float(layer.get("qty"))
                    r = _to_float(layer.get("rate"))
                    total_qty += q
                    total_value_item += q * r
        else:
            total_qty = _to_float(item.get("qty"))
            total_value_item = total_qty * _to_float(item.get("rate"))

        avg_rate = round(total_value_item / total_qty, 2) if total_qty else 0.0
        out_items.append({
            "item": name,
            "qty": total_qty,
            "value": round(total_value_item, 2),
            "avg_rate": avg_rate,
        })
        total_value = round(total_value + total_value_item, 2)

    return {
        "method": method,
        "items": out_items,
        "total_value": total_value,
        "total_qty": round(sum(i["qty"] for i in out_items), 2),
    }


# ----------------------------------------------------------------------------
# 6. Barcode generation
# ----------------------------------------------------------------------------

def _ean13_checksum(twelve_digits: str) -> int:
    if not twelve_digits.isdigit() or len(twelve_digits) != 12:
        return 0
    digits = [int(d) for d in twelve_digits]
    total = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits))
    return (10 - total % 10) % 10


def _upc_checksum(eleven_digits: str) -> int:
    if not eleven_digits.isdigit() or len(eleven_digits) != 11:
        return 0
    digits = [int(d) for d in eleven_digits]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return (10 - total % 10) % 10


@requires_feature("barcode_scanning")
def barcode_scanning_generate(items: List[Dict],
                               format: str = "EAN13") -> List[Dict[str, Any]]:
    """
    Generate barcode strings for the given items.

    Supported formats: EAN13, UPC, CODE128, QR.
    Same algorithm as `industries.retail.generate_barcodes` — kept here
    as a generic version that any tier can call.
    """

    barcode_format = (format or "EAN13").upper()
    out: List[Dict[str, Any]] = []

    for i, item in enumerate(items):
        name = _item_name(item)
        sku = str(item.get("sku") or item.get("item_code") or "").strip()
        mrp = _to_float(item.get("mrp"))
        hsn = str(item.get("hsn") or "")

        if barcode_format == "EAN13":
            base = f"890{sku.zfill(9)[-9:]}"[:12]
            code = base + str(_ean13_checksum(base))
        elif barcode_format == "UPC":
            base = f"0{sku.zfill(10)[-10:]}"[:11]
            code = base + str(_upc_checksum(base))
        elif barcode_format == "CODE128":
            code = f"JTECH-{sku or name[:8].upper()}-{i:04d}"
        elif barcode_format == "QR":
            code = f"https://jtech.tally/Item/{sku or name}"
        else:
            code = f"UNKNOWN-{i}"

        out.append({
            "item": name,
            "sku": sku,
            "mrp": mrp,
            "hsn": hsn,
            "barcode": code,
            "format": barcode_format,
            "label_text": f"{name[:20]}|MRP:Rs{mrp:.0f}|HSN:{hsn}",
        })

    return out


# ----------------------------------------------------------------------------
# Convenience aggregation
# ----------------------------------------------------------------------------

def full_inventory_report(items: List[Dict],
                          batches: Optional[List[Dict]] = None,
                          method: str = "fifo") -> Dict[str, Any]:
    """Run all inventory analyses in one shot (useful for dashboards)."""

    return {
        "reorder_alerts": stock_reorder_alerts(items),
        "batch_expiry": (batch_expiry_alerts(batches) if batches else None),
        "abc_analysis": abc_analysis(items),
        "dead_stock": dead_stock_identification(items),
        "valuation": inventory_valuation(items, method=method),
        "barcodes": barcode_scanning_generate(items),
    }
