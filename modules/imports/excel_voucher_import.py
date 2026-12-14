"""
JTech Tally Bridge - Excel bulk voucher import

Import vouchers from a standardized Excel template into the
bridge's voucher repository.

Excel template columns (header row):
- voucher_type    (Sales / Purchase / Receipt / Payment / Journal)
- voucher_number  (e.g. S-001, P-001, R-001)
- voucher_date    (YYYY-MM-DD or DD/MM/YYYY)
- party           (customer/supplier name)
- narration       (optional)
- amount          (total voucher amount)
- ledger_1        (first ledger name)
- ledger_1_amount (signed: + debit, - credit)
- ledger_2        (optional)
- ledger_2_amount (optional)
- ledger_3        (optional)
- ledger_3_amount (optional)

Each row becomes one voucher with multiple ledger allocations.

Tier: Pro
Feature flag: excel_bulk_import
"""

from datetime import datetime, date
from pathlib import Path
from typing import List, Optional

from openpyxl import load_workbook

from core.company_context import get_current_company_id
from core.balance_parser import parse_balance
from storage.repositories.voucher_repo import save_vouchers
from config.logging_config import get_logger

log = get_logger(__name__)


REQUIRED_COLUMNS = [
    "voucher_type", "voucher_number", "voucher_date", "amount",
]

OPTIONAL_LEDGER_PAIRS = 3  # ledger_1/amount, ledger_2/amount, ledger_3/amount


def _parse_date(value):
    """Parse various date formats to YYYYMMDD string."""

    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d",
                "%d-%b-%Y", "%d-%b-%y"):
        try:
            d = datetime.strptime(s, fmt)
            return d.strftime("%Y%m%d")
        except ValueError:
            continue
    return s  # fallback


def _parse_amount(value):
    """Parse amount value to float."""

    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return parse_balance(str(value))


def import_vouchers_from_excel(file_path: Path,
                               skip_invalid: bool = True,
                               dry_run: bool = False,
                               write_to_tally: bool = False,
                               confirm_tally_write: bool = True) -> dict:
    """
    Import vouchers from Excel file.

    Args:
        file_path: path to .xlsx file
        skip_invalid: skip rows with missing required fields
        dry_run: validate only, don't save to SQLite OR Tally
        write_to_tally: if True, creates vouchers in TallyPrime (not just SQLite)

    Returns:
        {
            "total_rows": N,
            "imported": N,
            "skipped": N,
            "errors": [...],
            "tally_write_results": {...} (if write_to_tally=True)
        }
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {file_path}")

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return {"total_rows": 0, "imported": 0, "skipped": 0, "errors": [],
                "vouchers": []}

    # Read header row
    headers = [str(h or "").strip().lower() if h else "" for h in rows[0]]

    # Validate required columns
    missing_cols = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing_cols:
        raise ValueError(
            f"Excel template missing required columns: {missing_cols}. "
            f"Required: {REQUIRED_COLUMNS}"
        )

    header_idx = {h: i for i, h in enumerate(headers)}

    vouchers = []
    errors = []
    skipped = 0

    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not any(row):
            continue

        try:
            voucher_type = str(row[header_idx["voucher_type"]] or "").strip()
            voucher_number = str(row[header_idx["voucher_number"]] or "").strip()
            voucher_date = _parse_date(row[header_idx["voucher_date"]])
            amount = _parse_amount(row[header_idx["amount"]])

            if not voucher_type or not voucher_number or not voucher_date:
                if skip_invalid:
                    skipped += 1
                    errors.append({
                        "row": row_idx,
                        "error": "Missing required field",
                        "voucher_number": voucher_number,
                    })
                    continue
                else:
                    raise ValueError(f"Row {row_idx}: missing required field")

            party = (str(row[header_idx.get("party", -1)] or "")
                     if "party" in header_idx else "")
            narration = (str(row[header_idx.get("narration", -1)] or "")
                         if "narration" in header_idx else "")

            # Build ledger allocations
            ledger_allocations = []
            for i in range(1, OPTIONAL_LEDGER_PAIRS + 1):
                ledger_key = f"ledger_{i}"
                amount_key = f"ledger_{i}_amount"

                if ledger_key not in header_idx:
                    continue

                ledger_name = str(row[header_idx[ledger_key]] or "").strip()
                if not ledger_name:
                    continue

                ledger_amount = _parse_amount(
                    row[header_idx[amount_key]] if amount_key in header_idx else None
                )

                ledger_allocations.append({
                    "ledger": ledger_name,
                    "amount": ledger_amount or 0,
                })

            voucher = {
                "voucher_type": voucher_type,
                "voucher_number": voucher_number,
                "voucher_date": voucher_date,
                "party": party or None,
                "narration": narration or None,
                "amount": amount,
                "ledger_allocations": ledger_allocations,
                "inventory_allocations": [],
            }
            vouchers.append(voucher)

        except Exception as exc:
            errors.append({"row": row_idx, "error": str(exc)})
            skipped += 1

    wb.close()

    # Save to DB or write to Tally
    imported_count = 0
    tally_results = None

    if not dry_run and vouchers:
        if write_to_tally:
            # Write directly to TallyPrime
            from core.feature_flags import check_feature
            check_feature("tally_writeback")
            from core.tally_writer import create_vouchers_batch
            tally_results = create_vouchers_batch(
                vouchers, dry_run=False, confirm=confirm_tally_write,
            )
            imported_count = tally_results.get("created", 0)
        else:
            # Save to bridge SQLite (existing behavior)
            company_id = get_current_company_id()
            imported_count = save_vouchers(company_id, vouchers)

    log.info(
        "Excel import: total_rows=%d imported=%d skipped=%d errors=%d",
        len(rows) - 1, imported_count, skipped, len(errors),
    )

    result = {
        "file": str(path),
        "total_rows": len(rows) - 1,
        "imported": imported_count,
        "skipped": skipped,
        "errors": errors[:20],
        "vouchers": vouchers if dry_run else None,
        "write_to_tally": write_to_tally,
    }
    if tally_results:
        result["tally_write_results"] = tally_results
    return result


def generate_template(output_path: Path = None) -> Path:
    """Generate an Excel template for bulk voucher import."""

    if output_path is None:
        from config.settings import BASE_DIR
        output_dir = BASE_DIR / "data" / "templates"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "voucher_import_template.xlsx"

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Vouchers"

    headers = [
        "voucher_type", "voucher_number", "voucher_date", "party",
        "narration", "amount",
        "ledger_1", "ledger_1_amount",
        "ledger_2", "ledger_2_amount",
        "ledger_3", "ledger_3_amount",
    ]

    # Header row with formatting
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2F6FEB", end_color="2F6FEB",
                              fill_type="solid")

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill

    # Sample row
    sample = [
        "Sales", "S-001", "2025-11-22", "Customer A",
        "Test invoice", 1180,
        "Customer A", -1180,
        "Sales", 1000,
        "CGST", 90,
    ]
    for col_idx, value in enumerate(sample, start=1):
        ws.cell(row=2, column=col_idx, value=value)

    # Column widths
    for col_idx, header in enumerate(headers, start=1):
        ws.column_dimensions[chr(64 + col_idx)].width = 18

    ws.column_dimensions["E"].width = 30

    wb.save(str(output_path))
    return output_path
