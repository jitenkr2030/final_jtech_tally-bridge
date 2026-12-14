"""
JTech Tally Bridge - Bank statement importer

Imports bank statement CSV/Excel files and auto-matches them
against outstanding vouchers for BRS.

Tier: Business
Feature flag: bank_statement_import

IMPLEMENTATION STATUS: STUB (parser logic present, matching TODO)
"""

from pathlib import Path
from typing import List, Dict
import csv
import io

from config.logging_config import get_logger

log = get_logger(__name__)


# Bank statement format signatures
BANK_FORMATS = {
    "hdfc": {"date_col": "Date", "desc_col": "Narration", "amount_col": "Amount"},
    "icici": {"date_col": "Transaction Date", "desc_col": "Description", "amount_col": "Amount"},
    "sbi": {"date_col": "Txn Date", "desc_col": "Description", "amount_col": "Amount"},
    "axis": {"date_col": "Date", "desc_col": "Description", "amount_col": "Amount"},
    "auto": None,  # try to detect
}


def detect_bank_format(header_row: List[str]) -> str:
    """Detect bank format from CSV header columns."""

    headers_lower = [h.lower().strip() for h in header_row]
    for bank, fmt in BANK_FORMATS.items():
        if bank == "auto":
            continue
        if fmt and fmt["date_col"].lower() in headers_lower:
            return bank
    return "unknown"


def import_bank_statement(file_path, bank_format="auto",
                          write_to_tally=False, confirm_tally_write=True,
                          bank_ledger="Bank A/C") -> Dict:
    """
    Import a bank statement CSV/Excel file.

    Args:
        file_path: path to CSV/Excel file
        bank_format: 'auto' or specific bank code
        write_to_tally: if True, create Receipt/Payment vouchers in Tally
        confirm_tally_write: ask confirmation before writing to Tally
        bank_ledger: Tally ledger name for the bank account

    Returns:
        {
            "file": str,
            "format": str,
            "lines": [...],
            "count": int,
            "tally_write_result": dict (if write_to_tally=True)
        }
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Bank statement not found: {file_path}")

    lines = []

    # CSV parsing (Excel parsing TODO - requires openpyxl)
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        rows = list(reader)

    if not rows:
        return {"lines": [], "count": 0, "error": "Empty file"}

    # Detect format if auto
    if bank_format == "auto":
        bank_format = detect_bank_format(rows[0])

    fmt = BANK_FORMATS.get(bank_format)
    if not fmt:
        return {
            "lines": [],
            "count": 0,
            "error": f"Unknown bank format. Headers: {rows[0]}",
            "detected_format": bank_format,
        }

    # Find column indices
    headers = rows[0]
    try:
        date_idx = headers.index(fmt["date_col"])
        desc_idx = headers.index(fmt["desc_col"])
        amount_idx = headers.index(fmt["amount_col"])
    except ValueError:
        return {"lines": [], "count": 0, "error": "Missing required columns"}

    for row in rows[1:]:
        if len(row) <= max(date_idx, desc_idx, amount_idx):
            continue
        try:
            amount = float(row[amount_idx].replace(",", "").replace("₹", ""))
        except ValueError:
            continue
        lines.append({
            "date": row[date_idx],
            "description": row[desc_idx],
            "amount": amount,
            "matched_voucher_id": None,
        })

    log.info(
        "Imported %d bank statement lines from %s (format=%s)",
        len(lines), file_path, bank_format,
    )

    result = {
        "file": str(file_path),
        "format": bank_format,
        "lines": lines,
        "count": len(lines),
        "auto_match_status": "TODO - implement fuzzy matching against outstanding vouchers",
    }

    # Write to Tally if requested
    if write_to_tally and lines:
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from core.tally_writer import (
            build_receipt_voucher, build_payment_voucher,
            create_vouchers_batch,
        )
        from datetime import datetime as _dt

        vouchers = []
        for i, line in enumerate(lines):
            amount = line["amount"]
            date_str = line["date"]
            # Parse date to YYYYMMDD
            try:
                d = _dt.strptime(date_str, "%d/%m/%Y")
                vdate = d.strftime("%Y%m%d")
            except ValueError:
                try:
                    d = _dt.strptime(date_str, "%Y-%m-%d")
                    vdate = d.strftime("%Y%m%d")
                except ValueError:
                    vdate = date_str.replace("-", "")

            if amount > 0:
                # Receipt (money in)
                v = build_receipt_voucher(
                    voucher_number=f"BNK-R-{i+1:04d}",
                    voucher_date=vdate,
                    customer_name=line.get("description", "Unknown")[:50],
                    amount=abs(amount),
                    bank_ledger=bank_ledger,
                    narration=line.get("description", ""),
                )
            else:
                # Payment (money out)
                v = build_payment_voucher(
                    voucher_number=f"BNK-P-{i+1:04d}",
                    voucher_date=vdate,
                    supplier_name=line.get("description", "Unknown")[:50],
                    amount=abs(amount),
                    bank_ledger=bank_ledger,
                    narration=line.get("description", ""),
                )
            vouchers.append(v)

        tally_result = create_vouchers_batch(
            vouchers, dry_run=False, confirm=confirm_tally_write,
        )
        result["tally_write_result"] = tally_result

    return result
