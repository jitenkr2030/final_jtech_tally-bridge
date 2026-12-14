"""
JTech Tally Bridge - Retail industry vertical

Retail & POS features:
  - POS sync (transactions pushed from POS to Tally)
  - Barcode generation and printing
  - Stock reorder alerts (min/max levels)
  - Daily sales summary (day-end Z-report)
  - Scheme pricing (buy-X-get-Y, % off)
  - Customer loyalty points tracking

Tier: Business (industry_retail feature flag)
Market: 5L+ retailers in India
"""

from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Default reorder thresholds
DEFAULT_MIN_STOCK = 10
DEFAULT_MAX_STOCK = 100
DEFAULT_REORDER_QTY = 50


@requires_feature("industry_retail")
def sync_pos_transactions(pos_transactions: List[dict],
                          write_to_tally: bool = False,
                          confirm_write: bool = True) -> Dict:
    """
    Sync POS transactions to Tally as Sales vouchers.

    Each POS transaction should have:
      - invoice_no, timestamp, customer (optional), total_amount
      - line_items: [{sku, qty, rate, amount, discount}]
      - payment_mode: cash/card/upi/credit
      - cashier_id (optional)
    """

    if not pos_transactions:
        return {"synced": 0, "message": "No POS transactions to sync"}

    from core.tally_writer import build_sales_voucher

    vouchers = []
    skipped = []
    for txn in pos_transactions:
        inv = txn.get("invoice_no") or txn.get("bill_no", "")
        if not inv:
            skipped.append({"reason": "missing invoice_no", "txn": txn})
            continue

        # Convert POS timestamp to YYYYMMDD
        ts = txn.get("timestamp") or txn.get("date", "")
        vdate = _parse_pos_date(ts)

        total = float(txn.get("total_amount", 0) or 0)
        customer = txn.get("customer", "Walk-in Customer")
        payment = txn.get("payment_mode", "cash").lower()

        line_items = txn.get("line_items") or []
        inv_items = []
        for li in line_items:
            qty = float(li.get("qty", 0) or 0)
            rate = float(li.get("rate", 0) or 0)
            amt = float(li.get("amount", qty * rate) or 0)
            inv_items.append({
                "stock_item": li.get("sku") or li.get("item", ""),
                "qty": qty,
                "rate": rate,
                "amount": amt,
            })

        narration = f"POS sale {inv} via {payment.upper()}"
        if txn.get("cashier_id"):
            narration += f" cashier={txn['cashier_id']}"

        voucher = build_sales_voucher(
            voucher_number=f"POS-{inv}",
            voucher_date=vdate,
            customer_name=customer[:50] if customer else "Walk-in Customer",
            amount=total,
            sales_ledger=f"POS {payment.title()} Sales",
            narration=narration,
            inventory_items=inv_items,
        )
        vouchers.append(voucher)

    if not write_to_tally:
        return {
            "found": len(vouchers),
            "skipped": len(skipped),
            "total_value": sum(v["amount"] for v in vouchers),
            "dry_run": True,
            "skipped_details": skipped[:10],
        }

    from core.tally_writer import create_vouchers_batch
    result = create_vouchers_batch(
        vouchers, dry_run=False, confirm=confirm_write,
    )
    return {
        "found": len(vouchers),
        "skipped": len(skipped),
        "tally_write_result": result,
    }


def _parse_pos_date(ts: str) -> str:
    """Parse various POS date formats to YYYYMMDD."""

    if not ts:
        return date.today().strftime("%Y%m%d")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d"):
        try:
            d = datetime.strptime(ts[:19] if "T" in ts or " " in ts else ts, fmt)
            return d.strftime("%Y%m%d")
        except ValueError:
            continue
    return date.today().strftime("%Y%m%d")


@requires_feature("industry_retail")
def generate_barcodes(items: List[dict],
                      barcode_format: str = "EAN13") -> List[Dict]:
    """
    Generate barcode numbers for stock items.

    Supported formats:
      - EAN13: 13-digit European Article Number (India retail default)
      - UPC:   12-digit UPC-A
      - CODE128: alphanumeric, variable length
      - QR:    QR code (for invoice/Product URL)
    """

    barcodes = []
    for i, item in enumerate(items):
        name = item.get("name") or item.get("stock_item", "")
        sku = item.get("sku") or item.get("item_code", "")
        mrp = float(item.get("mrp", 0) or 0)
        hsn = item.get("hsn", "")

        if barcode_format == "EAN13":
            # Generate 13-digit barcode: 890 (India prefix) + 9 digits + checksum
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

        barcodes.append({
            "item": name,
            "sku": sku,
            "mrp": mrp,
            "hsn": hsn,
            "barcode": code,
            "format": barcode_format,
            "label_text": f"{name[:20]}|MRP:Rs{mrp:.0f}|HSN:{hsn}",
        })

    return barcodes


def _ean13_checksum(twelve_digits: str) -> int:
    """Compute EAN-13 checksum digit."""

    if not twelve_digits.isdigit() or len(twelve_digits) != 12:
        return 0
    digits = [int(d) for d in twelve_digits]
    total = sum(d * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits))
    return (10 - total % 10) % 10


def _upc_checksum(eleven_digits: str) -> int:
    """Compute UPC-A checksum digit."""

    if not eleven_digits.isdigit() or len(eleven_digits) != 11:
        return 0
    digits = [int(d) for d in eleven_digits]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return (10 - total % 10) % 10


@requires_feature("industry_retail")
def stock_reorder_alerts(stock_items: List[dict],
                         reorder_rules: Dict[str, dict] = None) -> Dict:
    """
    Generate reorder alerts based on min/max stock levels.

    Per-item overrides via `reorder_rules[item_name] = {"min": X, "max": Y, "reorder_qty": Z}`.
    """

    rules = reorder_rules or {}
    alerts = []
    healthy = 0
    overstock = 0

    for item in stock_items:
        name = item.get("name") or item.get("stock_item", "")
        qty = float(item.get("qty", 0) or item.get("closing", 0) or 0)
        rate = float(item.get("rate", 0) or 0)

        rule = rules.get(name, {})
        min_stock = float(rule.get("min", DEFAULT_MIN_STOCK))
        max_stock = float(rule.get("max", DEFAULT_MAX_STOCK))
        reorder_qty = float(rule.get("reorder_qty", DEFAULT_REORDER_QTY))

        if qty <= min_stock:
            alerts.append({
                "item": name,
                "current_qty": qty,
                "min_level": min_stock,
                "max_level": max_stock,
                "reorder_qty": reorder_qty,
                "stock_value": qty * rate,
                "status": "reorder_now",
                "urgency": "high" if qty == 0 else "medium",
                "action": f"Place PO for {reorder_qty} units (current {qty})",
            })
        elif qty > max_stock:
            overstock += 1
            alerts.append({
                "item": name,
                "current_qty": qty,
                "min_level": min_stock,
                "max_level": max_stock,
                "reorder_qty": 0,
                "stock_value": qty * rate,
                "status": "overstock",
                "urgency": "low",
                "action": "Hold purchases - overstock",
            })
        else:
            healthy += 1

    return {
        "total_items": len(stock_items),
        "healthy": healthy,
        "reorder_required": sum(1 for a in alerts if a["status"] == "reorder_now"),
        "overstock": overstock,
        "alerts": sorted(alerts, key=lambda x: x["current_qty"]),
        "estimated_reorder_value": sum(
            a["reorder_qty"] * 100 for a in alerts  # rough estimate
            if a["status"] == "reorder_now"
        ),
    }


@requires_feature("industry_retail")
def daily_sales_summary(vouchers: List[dict],
                        report_date: Optional[str] = None) -> Dict:
    """
    Generate daily sales summary (Z-report) for retail.

    Output:
      - Total sales (cash/card/upi/credit split)
      - Item-wise qty sold
      - GST collected (5%/12%/18%/28%)
      - Discount given
      - Refunds/returns
      - Footfall (invoice count)
    """

    target_date = report_date or date.today().isoformat()
    target_vouchers = [
        v for v in vouchers
        if (v.get("date") or "").startswith(target_date[:10].replace("-", ""))
    ]

    summary = {
        "report_date": target_date,
        "total_invoices": len(target_vouchers),
        "total_sales": 0.0,
        "cash_sales": 0.0,
        "card_sales": 0.0,
        "upi_sales": 0.0,
        "credit_sales": 0.0,
        "total_discount": 0.0,
        "total_gst": 0.0,
        "gst_breakup": {"5": 0.0, "12": 0.0, "18": 0.0, "28": 0.0, "0": 0.0},
        "item_sales": {},
        "hourly_sales": {},  # hour -> sales
        "avg_bill_value": 0.0,
        "footfall": len(target_vouchers),
    }

    for v in target_vouchers:
        amount = float(v.get("amount", 0) or 0)
        summary["total_sales"] += amount

        # Payment mode detection from narration or ledger
        narration = (v.get("narration") or "").lower()
        if "cash" in narration:
            summary["cash_sales"] += amount
        elif "card" in narration:
            summary["card_sales"] += amount
        elif "upi" in narration:
            summary["upi_sales"] += amount
        elif "credit" in narration:
            summary["credit_sales"] += amount
        else:
            summary["cash_sales"] += amount  # default

        # Discount
        discount = float(v.get("discount", 0) or 0)
        summary["total_discount"] += discount

        # GST
        gst = float(v.get("gst_amount", 0) or 0)
        summary["total_gst"] += gst
        gst_rate = str(int(float(v.get("gst_rate", 0) or 0)))
        if gst_rate in summary["gst_breakup"]:
            summary["gst_breakup"][gst_rate] += gst

        # Item-wise
        for li in v.get("line_items") or v.get("inventory_entries") or []:
            iname = li.get("stock_item") or li.get("item", "Unknown")
            qty = float(li.get("qty", 0) or 0)
            rate = float(li.get("rate", 0) or 0)
            amt = float(li.get("amount", qty * rate) or 0)
            entry = summary["item_sales"].setdefault(iname, {
                "qty": 0.0, "amount": 0.0, "bills": 0,
            })
            entry["qty"] += qty
            entry["amount"] += amt
            entry["bills"] += 1

        # Hourly sales (if timestamp available)
        ts = v.get("timestamp") or v.get("time", "")
        try:
            hour = int(ts[11:13])
            summary["hourly_sales"][hour] = summary["hourly_sales"].get(hour, 0) + amount
        except (ValueError, IndexError):
            pass

    if summary["total_invoices"] > 0:
        summary["avg_bill_value"] = summary["total_sales"] / summary["total_invoices"]

    # Top items
    summary["top_items"] = sorted(
        [{"item": k, **v} for k, v in summary["item_sales"].items()],
        key=lambda x: x["amount"],
        reverse=True,
    )[:10]

    return summary


@requires_feature("industry_retail")
def apply_scheme_pricing(items: List[dict],
                         scheme: str = "none") -> List[dict]:
    """
    Apply retail schemes:
      - buy1get1: Buy 1 Get 1 Free
      - buy2get1: Buy 2 Get 1 Free
      - pct_10: 10% off
      - pct_20: 20% off
      - flat_50: ₹50 off per item above ₹500
    """

    updated = []
    for item in items:
        new_item = dict(item)
        qty = float(item.get("qty", 1) or 1)
        rate = float(item.get("rate", 0) or 0)
        amt = qty * rate

        if scheme == "buy1get1":
            free_qty = int(qty)
            new_item["billed_qty"] = qty
            new_item["free_qty"] = free_qty
            new_item["scheme"] = "Buy 1 Get 1 Free"
            new_item["scheme_discount"] = free_qty * rate
            new_item["net_amount"] = amt  # customer pays for original qty
        elif scheme == "buy2get1":
            free_qty = int(qty // 2)
            new_item["billed_qty"] = qty - free_qty
            new_item["free_qty"] = free_qty
            new_item["scheme"] = "Buy 2 Get 1 Free"
            new_item["scheme_discount"] = free_qty * rate
            new_item["net_amount"] = (qty - free_qty) * rate
        elif scheme == "pct_10":
            disc = amt * 0.10
            new_item["scheme"] = "10% Off"
            new_item["scheme_discount"] = disc
            new_item["net_amount"] = amt - disc
        elif scheme == "pct_20":
            disc = amt * 0.20
            new_item["scheme"] = "20% Off"
            new_item["scheme_discount"] = disc
            new_item["net_amount"] = amt - disc
        elif scheme == "flat_50":
            disc = 50.0 if amt > 500 else 0.0
            new_item["scheme"] = "Flat ₹50 off"
            new_item["scheme_discount"] = disc
            new_item["net_amount"] = amt - disc
        else:
            new_item["scheme"] = "None"
            new_item["scheme_discount"] = 0.0
            new_item["net_amount"] = amt

        updated.append(new_item)
    return updated


@requires_feature("industry_retail")
def loyalty_points_summary(customer_ledgers: List[dict]) -> Dict:
    """
    Track customer loyalty points.

    Rule: 1 point per ₹100 spent. 1 point = ₹1 redeemable.
    """

    customers = []
    for c in customer_ledgers:
        name = c.get("name", "")
        total_sales = float(c.get("total_sales", 0) or 0)
        points_earned = int(total_sales // 100)
        points_redeemed = int(c.get("points_redeemed", 0) or 0)
        balance = points_earned - points_redeemed
        value_inr = float(balance)  # 1 pt = ₹1
        customers.append({
            "customer": name,
            "total_sales": total_sales,
            "points_earned": points_earned,
            "points_redeemed": points_redeemed,
            "points_balance": balance,
            "redeemable_value_inr": value_inr,
            "tier": _loyalty_tier(total_sales),
        })

    return {
        "total_customers": len(customers),
        "total_points_outstanding": sum(c["points_balance"] for c in customers),
        "total_redeemable_value": sum(c["redeemable_value_inr"] for c in customers),
        "customers": sorted(customers, key=lambda x: x["total_sales"], reverse=True),
    }


def _loyalty_tier(total_sales: float) -> str:
    if total_sales >= 100000:
        return "Platinum"
    if total_sales >= 50000:
        return "Gold"
    if total_sales >= 10000:
        return "Silver"
    return "Bronze"
