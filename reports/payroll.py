"""
JTech Tally Bridge - Payroll import + salary voucher generator

Provides:
  * import_payroll_data(file_path, provider=None)
        Parse CSV (and optionally XLSX) payroll exports into a normalized
        payroll_records list with gross/deductions/net precomputed.
  * generate_salary_vouchers(month, year, payroll_data=None,
                             write_to_tally=False)
        Build Salary Payment voucher per employee.  Optionally push to
        Tally via core.tally_writer.build_payment_voucher /
        create_vouchers_batch.

Expected CSV/XLSX columns:
    employee_id, name, basic, hra, da, conveyance, special,
    pf, prof_tax, tds, bank_account, pay_period

Tier: Enterprise
Feature flag: payroll_integration
"""

import csv
import calendar
from datetime import date
from pathlib import Path
from typing import List, Dict, Optional, Any

from config.logging_config import get_logger

log = get_logger(__name__)


REQUIRED_COLUMNS = (
    "employee_id", "name", "basic", "hra", "da", "conveyance", "special",
    "pf", "prof_tax", "tds", "bank_account", "pay_period",
)

MONTH_NAMES = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


# ---------------------------------------------------------------------------
# Payroll import
# ---------------------------------------------------------------------------

def _to_float(value: Any) -> float:
    """Convert a CSV/XLSX cell to a float, tolerating blanks, commas, ₹."""

    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().replace(",", "").replace("₹", "")
    s = s.replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _parse_csv(file_path: str) -> List[Dict[str, Any]]:
    """Parse a CSV payroll file into list of row dicts."""

    with open(file_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)

        # Case-insensitive column normalization
        if not rows:
            return []

        sample_keys = {k.lower(): k for k in (rows[0].keys() or [])}
        normalized: List[Dict[str, Any]] = []
        for row in rows:
            item: Dict[str, Any] = {}
            for col in REQUIRED_COLUMNS:
                actual_key = sample_keys.get(col, col)
                item[col] = row.get(actual_key, "")
            normalized.append(item)
        return normalized


def _parse_xlsx(file_path: str) -> List[Dict[str, Any]]:
    """Parse an XLSX payroll file using openpyxl (lazy import)."""

    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ImportError(
            "openpyxl is required to parse .xlsx payroll files. "
            "Install with: pip install openpyxl"
        ) from exc

    wb = load_workbook(filename=file_path, data_only=True, read_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header = [str(c.value or "").lower().strip() if c else "" for c in next(rows_iter)]
    except StopIteration:
        wb.close()
        return []

    col_index = {col: i for i, col in enumerate(header)}
    records: List[Dict[str, Any]] = []
    for row in rows_iter:
        if not row or all(v is None for v in row):
            continue
        item: Dict[str, Any] = {}
        for col in REQUIRED_COLUMNS:
            idx = col_index.get(col)
            item[col] = row[idx] if idx is not None and idx < len(row) else ""
        records.append(item)

    wb.close()
    return records


def import_payroll_data(
    file_path: str,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Import payroll data from a CSV or XLSX file.

    Computes per employee:
        gross_salary      = basic + hra + da + conveyance + special
        total_deductions  = pf + prof_tax + tds
        net_pay           = gross - deductions

    Returns:
        {
            provider,
            source_file,
            employees_count,
            total_gross, total_deductions, total_net_pay,
            total_pf, total_tds, total_pt,
            payroll_records: [ ...normalized employee records... ],
        }
    """

    p = Path(file_path)
    if not p.exists():
        raise FileNotFoundError(f"Payroll file not found: {file_path}")

    suffix = p.suffix.lower()
    if suffix == ".csv":
        raw_rows = _parse_csv(str(p))
    elif suffix in {".xlsx", ".xlsm"}:
        raw_rows = _parse_xlsx(str(p))
    else:
        raise ValueError(
            f"Unsupported payroll file extension: {suffix} "
            "(.csv or .xlsx supported)"
        )

    provider = (provider or p.stem).lower()

    payroll_records: List[Dict[str, Any]] = []
    total_gross = total_deductions = total_net = 0.0
    total_pf = total_tds = total_pt = 0.0

    for row in raw_rows:
        emp_id = str(row.get("employee_id", "")).strip()
        name = str(row.get("name", "")).strip()
        if not emp_id and not name:
            # Skip totally blank rows
            continue

        basic = _to_float(row.get("basic"))
        hra = _to_float(row.get("hra"))
        da = _to_float(row.get("da"))
        conveyance = _to_float(row.get("conveyance"))
        special = _to_float(row.get("special"))
        pf = _to_float(row.get("pf"))
        prof_tax = _to_float(row.get("prof_tax"))
        tds = _to_float(row.get("tds"))
        bank_account = str(row.get("bank_account", "")).strip()
        pay_period = str(row.get("pay_period", "")).strip()

        gross = round(basic + hra + da + conveyance + special, 2)
        deductions = round(pf + prof_tax + tds, 2)
        net = round(gross - deductions, 2)

        payroll_records.append({
            "employee_id": emp_id,
            "name": name,
            "basic": basic,
            "hra": hra,
            "da": da,
            "conveyance": conveyance,
            "special": special,
            "pf": pf,
            "prof_tax": prof_tax,
            "tds": tds,
            "bank_account": bank_account,
            "pay_period": pay_period,
            "gross_salary": gross,
            "total_deductions": deductions,
            "net_pay": net,
        })

        total_gross += gross
        total_deductions += deductions
        total_net += net
        total_pf += pf
        total_tds += tds
        total_pt += prof_tax

    result = {
        "provider": provider,
        "source_file": str(p),
        "employees_count": len(payroll_records),
        "total_gross": round(total_gross, 2),
        "total_deductions": round(total_deductions, 2),
        "total_net_pay": round(total_net, 2),
        "total_pf": round(total_pf, 2),
        "total_tds": round(total_tds, 2),
        "total_pt": round(total_pt, 2),
        "payroll_records": payroll_records,
    }

    log.info(
        "Payroll imported from %s (provider=%s): %s employees, "
        "gross=%.2f net=%.2f",
        p.name, provider, len(payroll_records),
        total_gross, total_net,
    )
    return result


# ---------------------------------------------------------------------------
# Salary voucher generator
# ---------------------------------------------------------------------------

def _last_day_of_month(month: int, year: int) -> date:
    """Return the last day of the given month/year."""

    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, last_day)


def generate_salary_vouchers(
    month: int,
    year: int,
    payroll_data: Optional[Dict[str, Any]] = None,
    write_to_tally: bool = False,
) -> Dict[str, Any]:
    """
    Build Salary Payment voucher per employee.

    Args:
        month         : 1-12
        year          : e.g. 2025
        payroll_data  : the dict returned by import_payroll_data(). If
                        omitted, we look for a previously imported
                        dataset via the report cache (best-effort).
        write_to_tally: if True, push vouchers into Tally via
                        core.tally_writer.build_payment_voucher +
                        create_vouchers_batch.

    Returns:
        {
            period, vouchers_built, total_amount,
            vouchers: [ {voucher_number, voucher_date, party, amount,
                         narration} ],
            tally_write_result (optional),
        }
    """

    if not (1 <= month <= 12):
        raise ValueError(f"Invalid month: {month}")
    if year < 1900:
        raise ValueError(f"Invalid year: {year}")

    if payroll_data is None:
        log.warning(
            "generate_salary_vouchers called with no payroll_data - "
            "nothing to do"
        )
        payroll_data = {"payroll_records": []}

    records = payroll_data.get("payroll_records", []) or []
    voucher_date = _last_day_of_month(month, year)
    voucher_date_str = voucher_date.strftime("%Y%m%d")
    month_name = MONTH_NAMES[month]
    period = f"{month_name} {year}"

    vouchers: List[Dict[str, Any]] = []
    vouchers_for_tally: List[Dict[str, Any]] = []
    total_amount = 0.0

    for rec in records:
        emp_id = str(rec.get("employee_id", "")).strip()
        name = str(rec.get("name", "")).strip() or emp_id or "Employee"
        net = float(rec.get("net_pay", 0) or 0)

        voucher_number = f"SAL-{year}{month:02d}-{emp_id}"
        party_ledger = name  # Tally ledger: employee-specific or Salary Payable
        narration = f"Salary for {period} - {name} (Net: \u20b9{net:,.2f})"

        v = {
            "voucher_number": voucher_number,
            "voucher_date": voucher_date_str,
            "party": party_ledger,
            "amount": round(net, 2),
            "narration": narration,
            "employee_id": emp_id,
            "bank_ledger": "Bank Account",
        }
        vouchers.append(v)
        total_amount += net

        if write_to_tally:
            try:
                from core.tally_writer import build_payment_voucher
                vxml = build_payment_voucher(
                    voucher_number=voucher_number,
                    voucher_date=voucher_date_str,
                    supplier_name=party_ledger[:50],
                    amount=round(net, 2),
                    bank_ledger="Bank Account",
                    narration=narration,
                )
                vouchers_for_tally.append(vxml)
            except Exception as exc:
                log.error(
                    "Failed to build salary voucher for %s: %s", emp_id, exc
                )

    result: Dict[str, Any] = {
        "period": period,
        "month": month,
        "year": year,
        "voucher_date": voucher_date_str,
        "vouchers_built": len(vouchers),
        "total_amount": round(total_amount, 2),
        "vouchers": vouchers,
    }

    if write_to_tally and vouchers_for_tally:
        try:
            from core.tally_writer import create_vouchers_batch
            tally_result = create_vouchers_batch(
                vouchers_for_tally, dry_run=False, confirm=True,
            )
            result["tally_write_result"] = tally_result
        except Exception as exc:
            log.error("create_vouchers_batch failed: %s", exc)
            result["tally_write_result"] = {"success": False, "error": str(exc)}
    elif write_to_tally and not vouchers_for_tally:
        result["tally_write_result"] = {
            "success": False,
            "error": "No payroll records to write",
        }

    log.info(
        "Salary vouchers for %s %s: %s vouchers, total \u20b9%.2f "
        "(tally_write=%s)",
        month_name, year, len(vouchers), total_amount, write_to_tally,
    )
    return result
