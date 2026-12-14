"""
JTech Tally Bridge - Bulk Excel import

Excel-driven onboarding of vouchers, ledgers, and stock items.

Functions:
  * `import_vouchers_from_excel(file_path, write_to_tally, dry_run)` — parse
    XLSX, group rows by voucher_number into multi-line vouchers, optionally
    write to TallyPrime.
  * `import_ledgers_from_excel(file_path)` — create ledgers in bulk.
  * `import_stock_items_from_excel(file_path)` — create stock items in bulk.
  * `download_template(voucher_type)` — return the column spec a UI can use
    to generate a blank XLSX template.

Excel column schemas are documented inline with each function.

Tier: Pro
Feature flag: bulk_excel_import / excel_bulk_import
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import load_workbook

from config.logging_config import get_logger
from core.balance_parser import parse_balance
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Column schemas
# ----------------------------------------------------------------------------

VOUCHER_COLUMNS = [
    "voucher_type", "voucher_number", "voucher_date", "party",
    "sales_ledger", "amount", "narration",
    "stock_item", "qty", "rate", "gst_rate", "gst_amount",
]

LEDGER_COLUMNS = [
    "name", "parent_group", "opening_balance",
    "gstin", "pan", "phone", "email",
]

STOCK_ITEM_COLUMNS = [
    "name", "group", "uom",
    "opening_qty", "opening_rate", "hsn", "gst_rate",
]


# ----------------------------------------------------------------------------
# Cell parsing helpers
# ----------------------------------------------------------------------------

_DATE_FORMATS = (
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d",
    "%d-%b-%Y", "%d-%b-%y", "%Y%m%d",
)


def _parse_date(value: Any) -> Optional[str]:
    """Parse various date inputs to a YYYYMMDD string (None on failure)."""

    if value is None or value == "":
        return None
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y%m%d")
    s = str(value).strip()
    if len(s) == 8 and s.isdigit():
        return s  # already YYYYMMDD
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    return s  # fallback: keep raw string


def _parse_amount(value: Any) -> Optional[float]:
    """Parse amount-like input to float (None if missing)."""

    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return parse_balance(str(value))
    except Exception:  # pragma: no cover - defensive
        return None


def _parse_string(value: Any) -> str:
    """Coerce a cell to a stripped string ('' for None)."""

    if value is None:
        return ""
    return str(value).strip()


def _read_header_indices(headers: List[str], required: List[str]) -> Dict[str, int]:
    """Map lowercased column names to their position index."""

    normalized = [(h or "").strip().lower() for h in headers]
    return {name: i for i, name in enumerate(normalized) if name}


# ----------------------------------------------------------------------------
# Voucher import
# ----------------------------------------------------------------------------

@requires_feature("bulk_excel_import")
def import_vouchers_from_excel(file_path: str,
                               write_to_tally: bool = False,
                               dry_run: bool = True) -> Dict[str, Any]:
    """
    Import vouchers from a standardized Excel template.

    Excel columns (header row, lower-cased):
        voucher_type, voucher_number, voucher_date, party, sales_ledger,
        amount, narration, stock_item, qty, rate, gst_rate, gst_amount

    Rows are grouped by `voucher_number`. Each group becomes ONE multi-line
    voucher (one inventory allocation per row sharing the same number).

    Args:
        file_path: path to .xlsx
        write_to_tally: if True and dry_run=False, push each voucher via
            `core.tally_writer.create_voucher()` (requires tally_writeback).
        dry_run: if True, validate + build vouchers only; do not write.

    Returns:
        {
            "total_rows": N,
            "vouchers_built": N,
            "total_amount": float,
            "errors": [ {row, voucher_number, error}, ... ],
            "vouchers": [ ... ] (always present),
            "write_result": {...} (only if write_to_tally=True and dry_run=False)
        }
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {file_path}")

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        wb.close()
        return {"total_rows": 0, "vouchers_built": 0, "total_amount": 0.0,
                "errors": [], "vouchers": []}

    headers = [_parse_string(h) for h in rows[0]]
    idx = _read_header_indices(headers, VOUCHER_COLUMNS)

    missing = [c for c in ("voucher_type", "voucher_number", "voucher_date") if c not in idx]
    if missing:
        wb.close()
        raise ValueError(f"Excel template missing required columns: {missing}")

    grouped: Dict[str, Dict[str, Any]] = {}
    errors: List[Dict[str, Any]] = []
    total_rows = 0

    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not any(cell for cell in row if cell not in (None, "")):
            continue
        total_rows += 1

        try:
            voucher_number = _parse_string(row[idx["voucher_number"]])
            if not voucher_number:
                errors.append({"row": row_idx, "voucher_number": "",
                               "error": "missing voucher_number"})
                continue

            voucher_type = _parse_string(row[idx["voucher_type"]]).capitalize()
            voucher_date = _parse_date(row[idx["voucher_date"]])
            if not voucher_date:
                errors.append({"row": row_idx, "voucher_number": voucher_number,
                               "error": "invalid voucher_date"})
                continue

            party = _parse_string(row[idx["party"]]) if "party" in idx else ""
            sales_ledger = (_parse_string(row[idx["sales_ledger"]])
                            if "sales_ledger" in idx else "Sales")
            narration = _parse_string(row[idx["narration"]]) if "narration" in idx else ""
            amount = _parse_amount(row[idx["amount"]]) if "amount" in idx else None

            stock_item = _parse_string(row[idx["stock_item"]]) if "stock_item" in idx else ""
            qty = _parse_amount(row[idx["qty"]]) if "qty" in idx else 0.0
            rate = _parse_amount(row[idx["rate"]]) if "rate" in idx else 0.0
            gst_rate = _parse_amount(row[idx["gst_rate"]]) if "gst_rate" in idx else None
            gst_amount = _parse_amount(row[idx["gst_amount"]]) if "gst_amount" in idx else None

            inventory_line: Optional[Dict[str, Any]] = None
            if stock_item:
                line_amount = round((qty or 0) * (rate or 0), 2)
                inventory_line = {
                    "stock_item": stock_item,
                    "qty": qty or 0,
                    "rate": rate or 0,
                    "amount": line_amount,
                    "gst_rate": gst_rate,
                    "gst_amount": gst_amount,
                }
                if amount is None:
                    amount = line_amount + (gst_amount or 0)

            bucket = grouped.get(voucher_number)
            if bucket is None:
                bucket = {
                    "voucher_type": voucher_type,
                    "voucher_number": voucher_number,
                    "voucher_date": voucher_date,
                    "party": party,
                    "sales_ledger": sales_ledger,
                    "narration": narration,
                    "amount": 0.0,
                    "inventory_allocations": [],
                    "_rows": [],
                }
                grouped[voucher_number] = bucket

            # First row wins the party / sales_ledger if not overridden later
            if not bucket["party"] and party:
                bucket["party"] = party
            if not bucket["sales_ledger"] and sales_ledger:
                bucket["sales_ledger"] = sales_ledger
            if not bucket["narration"] and narration:
                bucket["narration"] = narration

            if inventory_line:
                bucket["inventory_allocations"].append(inventory_line)

            if amount is not None:
                bucket["amount"] = round(bucket["amount"] + float(amount), 2)

            bucket["_rows"].append(row_idx)

        except Exception as exc:  # pragma: no cover - defensive
            errors.append({"row": row_idx, "voucher_number": "",
                           "error": f"unexpected: {exc}"})

    wb.close()

    vouchers: List[Dict[str, Any]] = []
    for v in grouped.values():
        rows_used = v.pop("_rows")
        # Single-bucket sanity: amount must equal sum of inventory + gst if items present
        if v["inventory_allocations"]:
            items_total = sum(i["amount"] for i in v["inventory_allocations"])
            gst_total = sum(i.get("gst_amount") or 0 for i in v["inventory_allocations"])
            if abs(v["amount"] - (items_total + gst_total)) > 0.05:
                errors.append({
                    "row": rows_used[0], "voucher_number": v["voucher_number"],
                    "error": (f"amount {v['amount']} does not match "
                              f"items+gst {round(items_total + gst_total, 2)}"),
                })
        vouchers.append(v)

    total_amount = round(sum(v["amount"] for v in vouchers), 2)

    result: Dict[str, Any] = {
        "file": str(path),
        "total_rows": total_rows,
        "vouchers_built": len(vouchers),
        "total_amount": total_amount,
        "errors": errors[:50],
        "vouchers": vouchers,
        "write_to_tally": write_to_tally,
        "dry_run": dry_run,
    }

    # Optionally write to Tally
    if not dry_run and write_to_tally and vouchers:
        try:
            from core.feature_flags import check_feature
            check_feature("tally_writeback")
            from core.tally_writer import create_vouchers_batch

            # Translate to tally_writer shape
            tally_vouchers = [_to_tally_voucher(v) for v in vouchers]
            result["write_result"] = create_vouchers_batch(
                tally_vouchers, dry_run=False, confirm=False,
            )
        except Exception as exc:
            result["write_result"] = {"success": False, "errors": [str(exc)]}
            log.error("Tally write-back failed during Excel import: %s", exc)

    log.info(
        "Excel voucher import: file=%s rows=%d vouchers=%d amount=%.2f errors=%d",
        path.name, total_rows, len(vouchers), total_amount, len(errors),
    )
    return result


def _to_tally_voucher(bucket: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a grouped bucket into the dict shape expected by
    core.tally_writer.create_voucher / build_*_voucher.
    """

    vtype = bucket["voucher_type"]
    if vtype == "Sales":
        from core.tally_writer import build_sales_voucher
        return build_sales_voucher(
            voucher_number=bucket["voucher_number"],
            voucher_date=bucket["voucher_date"],
            customer_name=bucket["party"] or "Cash Customer",
            amount=bucket["amount"],
            sales_ledger=bucket["sales_ledger"] or "Sales",
            narration=bucket["narration"],
            inventory_items=bucket["inventory_allocations"],
        )
    if vtype == "Purchase":
        from core.tally_writer import build_purchase_voucher
        return build_purchase_voucher(
            voucher_number=bucket["voucher_number"],
            voucher_date=bucket["voucher_date"],
            supplier_name=bucket["party"] or "Cash Supplier",
            amount=bucket["amount"],
            purchase_ledger=bucket["sales_ledger"] or "Purchases",
            narration=bucket["narration"],
            inventory_items=bucket["inventory_allocations"],
        )
    if vtype == "Receipt":
        from core.tally_writer import build_receipt_voucher
        return build_receipt_voucher(
            voucher_number=bucket["voucher_number"],
            voucher_date=bucket["voucher_date"],
            customer_name=bucket["party"] or "Cash Customer",
            amount=bucket["amount"], narration=bucket["narration"],
        )
    if vtype == "Payment":
        from core.tally_writer import build_payment_voucher
        return build_payment_voucher(
            voucher_number=bucket["voucher_number"],
            voucher_date=bucket["voucher_date"],
            supplier_name=bucket["party"] or "Cash Supplier",
            amount=bucket["amount"], narration=bucket["narration"],
        )
    if vtype == "Journal":
        from core.tally_writer import build_journal_voucher
        return build_journal_voucher(
            voucher_number=bucket["voucher_number"],
            voucher_date=bucket["voucher_date"],
            debit_ledger=bucket["party"] or "Suspense",
            credit_ledger=bucket["sales_ledger"] or "Suspense",
            amount=bucket["amount"], narration=bucket["narration"],
        )

    # Unknown — return a generic dict so caller can see what failed
    return {
        "voucher_type": vtype, "voucher_number": bucket["voucher_number"],
        "voucher_date": bucket["voucher_date"], "party": bucket["party"],
        "narration": bucket["narration"], "amount": bucket["amount"],
        "ledger_allocations": [], "inventory_allocations": bucket["inventory_allocations"],
    }


# ----------------------------------------------------------------------------
# Ledger import
# ----------------------------------------------------------------------------

@requires_feature("bulk_excel_import")
def import_ledgers_from_excel(file_path: str) -> Dict[str, Any]:
    """
    Import ledgers from a standardized Excel template.

    Columns: name, parent_group, opening_balance, gstin, pan, phone, email

    Returns:
        {"ledgers_imported": N, "errors": [...], "ledgers": [...]}
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {file_path}")

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        wb.close()
        return {"ledgers_imported": 0, "errors": [], "ledgers": []}

    headers = [_parse_string(h) for h in rows[0]]
    idx = _read_header_indices(headers, LEDGER_COLUMNS)

    if "name" not in idx:
        wb.close()
        raise ValueError("Ledger import Excel missing 'name' column")

    ledgers: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not any(cell for cell in row if cell not in (None, "")):
            continue
        try:
            name = _parse_string(row[idx["name"]])
            if not name:
                errors.append({"row": row_idx, "error": "missing name"})
                continue

            parent_group = (_parse_string(row[idx["parent_group"]])
                            if "parent_group" in idx else "Sundry Debtors")
            opening_balance = (_parse_amount(row[idx["opening_balance"]])
                               if "opening_balance" in idx else 0.0)
            gstin = _parse_string(row[idx["gstin"]]) if "gstin" in idx else ""
            pan = _parse_string(row[idx["pan"]]) if "pan" in idx else ""
            phone = _parse_string(row[idx["phone"]]) if "phone" in idx else ""
            email = _parse_string(row[idx["email"]]) if "email" in idx else ""

            # Basic GSTIN/PAN sanity check
            if gstin and not re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$",
                                       gstin):
                errors.append({"row": row_idx, "name": name,
                               "error": "invalid GSTIN format"})
            if pan and not re.match(r"^[A-Z]{5}[0-9]{4}[A-Z]$", pan):
                errors.append({"row": row_idx, "name": name,
                               "error": "invalid PAN format"})

            ledgers.append({
                "name": name, "parent_group": parent_group,
                "opening_balance": opening_balance or 0.0,
                "gstin": gstin, "pan": pan, "phone": phone, "email": email,
            })
        except Exception as exc:  # pragma: no cover
            errors.append({"row": row_idx, "error": str(exc)})

    wb.close()
    log.info(
        "Excel ledger import: file=%s imported=%d errors=%d",
        path.name, len(ledgers), len(errors),
    )
    return {"ledgers_imported": len(ledgers), "errors": errors[:50], "ledgers": ledgers}


# ----------------------------------------------------------------------------
# Stock item import
# ----------------------------------------------------------------------------

@requires_feature("bulk_excel_import")
def import_stock_items_from_excel(file_path: str) -> Dict[str, Any]:
    """
    Import stock items from a standardized Excel template.

    Columns: name, group, uom, opening_qty, opening_rate, hsn, gst_rate

    Returns:
        {"items_imported": N, "errors": [...], "items": [...]}
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {file_path}")

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        wb.close()
        return {"items_imported": 0, "errors": [], "items": []}

    headers = [_parse_string(h) for h in rows[0]]
    idx = _read_header_indices(headers, STOCK_ITEM_COLUMNS)

    if "name" not in idx:
        wb.close()
        raise ValueError("Stock item import Excel missing 'name' column")

    items: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not any(cell for cell in row if cell not in (None, "")):
            continue
        try:
            name = _parse_string(row[idx["name"]])
            if not name:
                errors.append({"row": row_idx, "error": "missing name"})
                continue
            group = _parse_string(row[idx["group"]]) if "group" in idx else "Stock-in-Trade"
            uom = _parse_string(row[idx["uom"]]) if "uom" in idx else "Nos"
            opening_qty = (_parse_amount(row[idx["opening_qty"]])
                           if "opening_qty" in idx else 0.0)
            opening_rate = (_parse_amount(row[idx["opening_rate"]])
                            if "opening_rate" in idx else 0.0)
            hsn = _parse_string(row[idx["hsn"]]) if "hsn" in idx else ""
            gst_rate = (_parse_amount(row[idx["gst_rate"]])
                        if "gst_rate" in idx else None)

            if hsn and not re.match(r"^[0-9]{4,8}$", hsn):
                errors.append({"row": row_idx, "name": name,
                               "error": "invalid HSN (expected 4-8 digits)"})

            items.append({
                "name": name, "group": group, "uom": uom,
                "opening_qty": opening_qty or 0.0,
                "opening_rate": opening_rate or 0.0,
                "opening_value": round((opening_qty or 0) * (opening_rate or 0), 2),
                "hsn": hsn, "gst_rate": gst_rate,
            })
        except Exception as exc:  # pragma: no cover
            errors.append({"row": row_idx, "error": str(exc)})

    wb.close()
    log.info(
        "Excel stock item import: file=%s imported=%d errors=%d",
        path.name, len(items), len(errors),
    )
    return {"items_imported": len(items), "errors": errors[:50], "items": items}


# ----------------------------------------------------------------------------
# Template column spec
# ----------------------------------------------------------------------------

def download_template(voucher_type: str = "sales") -> Dict[str, Any]:
    """
    Return the column names a UI should use to generate a blank XLSX
    template for the given voucher type.

    Returns:
        {
            "voucher_type": "sales",
            "columns": [...],
            "sample_row": [...],
            "notes": "...",
        }
    """

    vtype = (voucher_type or "sales").lower().strip()
    sales_extra = ["sales_ledger"]
    purchase_extra = ["sales_ledger"]  # treated as purchase ledger
    inventory_extra = ["stock_item", "qty", "rate", "gst_rate", "gst_amount"]

    base = ["voucher_type", "voucher_number", "voucher_date", "party", "amount", "narration"]

    if vtype == "sales":
        columns = base[:4] + sales_extra + base[4:] + inventory_extra
        sample = ["Sales", "S-001", "2025-04-01", "Acme Traders",
                  "Sales", 1180, "Sale of widgets",
                  "Widget A", 10, 100, 18, 180]
    elif vtype == "purchase":
        columns = base[:4] + purchase_extra + base[4:] + inventory_extra
        sample = ["Purchase", "P-001", "2025-04-02", "Supplier Co",
                  "Purchases", 5900, "Purchase of raw material",
                  "Steel Rod", 100, 50, 18, 900]
    elif vtype == "receipt":
        columns = base + ["bank_ledger"]
        sample = ["Receipt", "R-001", "2025-04-03", "Acme Traders",
                  1180, "Payment against S-001", "Bank A/C"]
    elif vtype == "payment":
        columns = base + ["bank_ledger"]
        sample = ["Payment", "PT-001", "2025-04-04", "Supplier Co",
                  5900, "Payment against P-001", "Bank A/C"]
    elif vtype == "journal":
        columns = ["voucher_type", "voucher_number", "voucher_date",
                   "debit_ledger", "credit_ledger", "amount", "narration"]
        sample = ["Journal", "J-001", "2025-04-05",
                  "Rent Expense", "Rent Payable", 25000, "April rent provision"]
    else:
        raise ValueError(
            f"Unknown voucher_type {voucher_type!r}; expected one of "
            "sales/purchase/receipt/payment/journal"
        )

    return {
        "voucher_type": vtype,
        "columns": columns,
        "sample_row": sample,
        "notes": (
            "Group rows by voucher_number to assemble multi-line vouchers. "
            "Dates accept YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, YYYYMMDD."
        ),
    }
