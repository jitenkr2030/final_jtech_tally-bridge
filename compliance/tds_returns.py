"""
JTech Tally Bridge - TDS quarterly returns

Generates TRACES-compatible quarterly TDS return data for:
- 24Q (Salary TDS, with Form 16 / Annexure I & II)
- 26Q (Non-salary TDS)
- 27Q (TDS on payments to NRIs, with surcharge + cess)

The generated structure is JSON-serializable so the caller (typically the
Excel export pipeline) can write it directly into a TRACES .xls template.

Tier: Enterprise
Feature flag: tds_returns
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Reference tables
# ---------------------------------------------------------------------------

# Section -> {description, threshold (₹ annual), default rate (%)}
# Thresholds/rates reflect IT rules commonly used in FY 2024-25.
# They are defaults only - actual TDS deducted from deductee entries takes
# precedence over these defaults.
TDS_SECTIONS: Dict[str, Dict[str, Any]] = {
    "192": {"description": "Salary", "threshold": 0, "rate": 0.0, "return_form": "24Q"},
    "194C": {"description": "Payment to contractor", "threshold": 100000, "rate": 1.0, "return_form": "26Q"},
    "194H": {"description": "Commission / brokerage", "threshold": 15000, "rate": 5.0, "return_form": "26Q"},
    "194I": {"description": "Rent (land/building/plant/machinery)", "threshold": 240000, "rate": 10.0, "return_form": "26Q"},
    "194IA": {"description": "Sale of immovable property", "threshold": 5000000, "rate": 1.0, "return_form": "26Q"},
    "194J": {"description": "Professional / technical fees", "threshold": 30000, "rate": 10.0, "return_form": "26Q"},
    "194LB": {"description": "Income from infrastructure/real estate trust", "threshold": 100000, "rate": 10.0, "return_form": "26Q"},
    "194Q": {"description": "Purchase of goods", "threshold": 5000000, "rate": 0.1, "return_form": "26Q"},
    "194R": {"description": "Perquisite / benefit in business", "threshold": 20000, "rate": 10.0, "return_form": "26Q"},
    "194S": {"description": "Virtual digital asset transfer", "threshold": 10000, "rate": 1.0, "return_form": "26Q"},
    "195": {"description": "Payment to non-resident", "threshold": 0, "rate": 20.0, "return_form": "27Q"},
    "196D": {"description": "Income of foreign institutional investor", "threshold": 0, "rate": 20.0, "return_form": "27Q"},
}

# PAN format: 5 letters, 4 digits, 1 letter (e.g. ABCDE1234F)
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")

PAN_NOT_AVAILABLE_TOKENS = {
    "PAN_NOT_AVAILABLE",
    "PANINVALID",
    "PANNOTAVBL",
    "",
    None,
}

# Late-fee rules per return type
LATE_FEE_RULES: Dict[str, Dict[str, int]] = {
    "24Q": {"per_day": 200, "max": 5000},
    "26Q": {"per_day": 100, "max": 10000},
    "27Q": {"per_day": 100, "max": 10000},
}

# Due dates per quarter (income tax). Filing beyond the due date attracts
# late fee for each day of delay.
QUARTER_DUE_DATES: Dict[str, Dict[str, date]] = {
    # The exact due date depends on the FY (extension notifications). We use
    # standard statutory due dates by month/day.
    "Q1": {"month": 7, "day": 31},
    "Q2": {"month": 10, "day": 31},
    "Q3": {"month": 1, "day": 31},
    "Q4": {"month": 5, "day": 31},  # of next calendar year
}

VALID_RETURN_TYPES = {"24Q", "26Q", "27Q"}
VALID_QUARTERS = {"Q1", "Q2", "Q3", "Q4"}

# Higher TDS rate when deductee does not have a valid PAN
HIGHER_RATE_NO_PAN = 20.0

# Surcharge & cess applicable for 27Q (NRI payments) - default slabs.
SURCHARGE_RATE = 0.0  # caller / deductee may override; default 0%
CESS_RATE = 0.04  # Health & Education Cess @ 4%


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _quarter_date_range(financial_year: str, quarter: str) -> Dict[str, str]:
    """Return {from, to} YYYY-MM-DD date range for a quarter of the FY."""

    fy_match = re.match(r"^(\d{4})-(\d{2})$", financial_year or "")
    if not fy_match:
        # Allow plain "2024-25" or "2024"
        start_year_match = re.match(r"^(\d{4})", financial_year or "")
        if not start_year_match:
            return {"from": "", "to": ""}
        fy_start = int(start_year_match.group(1))
    else:
        fy_start = int(fy_match.group(1))

    ranges = {
        "Q1": (fy_start, 4, 1, fy_start, 6, 30),
        "Q2": (fy_start, 7, 1, fy_start, 9, 30),
        "Q3": (fy_start, 10, 1, fy_start, 12, 31),
        "Q4": (fy_start + 1, 1, 1, fy_start + 1, 3, 31),
    }
    if quarter not in ranges:
        return {"from": "", "to": ""}
    y1, m1, d1, y2, m2, d2 = ranges[quarter]
    return {
        "from": f"{y1:04d}-{m1:02d}-{d1:02d}",
        "to": f"{y2:04d}-{m2:02d}-{d2:02d}",
    }


def _due_date(financial_year: str, quarter: str) -> Optional[date]:
    """Return the statutory due date for filing the quarter's return."""

    fy_match = re.match(r"^(\d{4})", financial_year or "")
    if not fy_match:
        return None
    fy_start = int(fy_match.group(1))

    due = QUARTER_DUE_DATES.get(quarter)
    if not due:
        return None

    year = fy_start if quarter in {"Q1", "Q2", "Q3"} else fy_start + 1
    # Q3 (Oct-Dec) is due Jan 31 of next calendar year, which equals fy_start+1
    # because FY runs Apr-Mar. Q4 is due May 31 of fy_start+1.
    if quarter == "Q3":
        year = fy_start + 1
    elif quarter == "Q4":
        year = fy_start + 1
    try:
        return date(year, due["month"], due["day"])
    except ValueError:
        return None


def _compute_late_fee(return_type: str, days_late: int) -> int:
    """Compute late fee based on number of days late."""

    rules = LATE_FEE_RULES.get(return_type)
    if not rules or days_late <= 0:
        return 0
    return min(days_late * rules["per_day"], rules["max"])


def is_valid_pan(pan: Optional[str]) -> bool:
    """Return True if PAN matches the standard ABCDE1234F pattern."""

    if not pan:
        return False
    return bool(_PAN_RE.match(pan.upper()))


def _deductee_pan_status(pan: Optional[str]) -> str:
    """Classify PAN as VALID / INVALID / PAN_NOT_AVAILABLE."""

    if pan is None or str(pan).strip().upper() in PAN_NOT_AVAILABLE_TOKENS:
        return "PAN_NOT_AVAILABLE"
    return "VALID" if is_valid_pan(pan) else "INVALID"


def _safe_float(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _safe_int(value: Any) -> int:
    try:
        if value is None:
            return 0
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _format_challan_date(value: Any) -> str:
    """Normalize challan date to DD/MM/YYYY."""

    if not value:
        return ""
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, datetime):
        return value.date().strftime("%d/%m/%Y")
    s = str(value).strip()
    # accept YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY
    for in_fmt, out_fmt in (
        ("%Y-%m-%d", "%d/%m/%Y"),
        ("%d-%m-%Y", "%d/%m/%Y"),
        ("%d/%m/%Y", "%d/%m/%Y"),
        ("%Y%m%d", "%d/%m/%Y"),
    ):
        try:
            return datetime.strptime(s, in_fmt).strftime(out_fmt)
        except ValueError:
            continue
    return s


def _format_invoice_date(value: Any) -> str:
    """Normalize date for deductee detail row (DD/MM/YYYY)."""

    return _format_challan_date(value)


def _normalize_section(section: Any) -> str:
    if not section:
        return ""
    return str(section).strip().upper()


# ---------------------------------------------------------------------------
# Main return generator
# ---------------------------------------------------------------------------

@requires_feature("tds_returns")
def generate_quarterly_return(
    quarter: str,
    financial_year: str,
    return_type: str = "26Q",
    deductees_data: Optional[List[Dict[str, Any]]] = None,
    filing_date: Optional[Any] = None,
    deductor_details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Generate a TRACES-compatible TDS quarterly return.

    Args:
        quarter: 'Q1' / 'Q2' / 'Q3' / 'Q4'
        financial_year: e.g. '2024-25'
        return_type: '24Q' / '26Q' / '27Q'
        deductees_data: list of dicts each containing::
            - deductee_pan          (str, can be "PAN_NOT_AVAILABLE")
            - deductee_name         (str)
            - section               (str, e.g. '194C')
            - payment_amount        (float)
            - tds_deducted          (float)
            - tds_deposited         (float, optional - defaults to tds_deducted)
            - challan_bsr           (str, 7-digit)
            - challan_serial        (str)
            - challan_date          (str / date)
            - challan_amount        (float, optional)
            - invoice_number        (str, optional)
            - invoice_date          (str / date, optional)
            - surcharge             (float, optional, 27Q only)
            - cess                  (float, optional, 27Q only)
            - form16 fields (optional, 24Q only):
                gross_salary, perquisites, profits_in_lieu_of_salary,
                total_income, deduction_80c, tds_on_salary
        filing_date: actual date of filing (date / str / ISO datetime);
            if provided and beyond due date, late fee is calculated.
        deductor_details: dict of deductor info to embed in the return
            (tan, deductor_name, address, etc.).

    Returns:
        dict with keys: return_type, quarter, financial_year, deductor,
        deductee_details, challan_details, section_summary, quarter_totals,
        late_fee, annexure_i, annexure_ii, generated_at, errors, warnings.
        All values are JSON-serializable.
    """

    quarter = (quarter or "").upper().strip()
    return_type = (return_type or "").upper().strip()
    financial_year = financial_year or ""

    errors: List[str] = []
    warnings: List[str] = []

    if quarter not in VALID_QUARTERS:
        errors.append(f"Invalid quarter: {quarter!r}. Must be one of {sorted(VALID_QUARTERS)}.")
    if return_type not in VALID_RETURN_TYPES:
        errors.append(f"Invalid return_type: {return_type!r}. Must be one of {sorted(VALID_RETURN_TYPES)}.")
    if not financial_year:
        errors.append("financial_year is required (e.g. '2024-25').")

    deductees_data = list(deductees_data or [])

    if errors:
        return {
            "return_type": return_type,
            "quarter": quarter,
            "financial_year": financial_year,
            "errors": errors,
            "warnings": warnings,
            "generated_at": datetime.utcnow().isoformat(),
        }

    log.info(
        "Generating TDS return: %s %s %s deductees=%d",
        return_type, quarter, financial_year, len(deductees_data),
    )

    range_dates = _quarter_date_range(financial_year, quarter)
    due_date = _due_date(financial_year, quarter)

    # ----- Late fee calculation -----
    late_fee_amount = 0
    days_late = 0
    filing_dt: Optional[date] = None
    if filing_date is not None:
        if isinstance(filing_date, date):
            filing_dt = filing_date
        elif isinstance(filing_date, datetime):
            filing_dt = filing_date.date()
        else:
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
                try:
                    filing_dt = datetime.strptime(str(filing_date).strip(), fmt).date()
                    break
                except ValueError:
                    continue
        if filing_dt and due_date and filing_dt > due_date:
            days_late = (filing_dt - due_date).days
            late_fee_amount = _compute_late_fee(return_type, days_late)

    # ----- Build deductee rows -----
    deductee_details: List[Dict[str, Any]] = []
    challan_aggregation: Dict[str, Dict[str, Any]] = {}
    section_aggregation: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"total_payment": 0.0, "total_tds_deducted": 0.0,
                 "total_tds_deposited": 0.0, "count": 0}
    )
    total_payment = 0.0
    total_tds_deducted = 0.0
    total_tds_deposited = 0.0
    pan_invalid_count = 0
    pan_not_available_count = 0
    valid_pan_count = 0

    for idx, row in enumerate(deductees_data, start=1):
        if not isinstance(row, dict):
            warnings.append(f"Row #{idx} skipped: not a dict")
            continue

        pan_raw = row.get("deductee_pan")
        pan_status = _deductee_pan_status(pan_raw)
        pan_for_return = (str(pan_raw).strip().upper() if pan_raw else "") if pan_status == "VALID" else "PAN_NOT_AVAILABLE"

        if pan_status == "VALID":
            valid_pan_count += 1
        elif pan_status == "PAN_NOT_AVAILABLE":
            pan_not_available_count += 1
        else:
            pan_invalid_count += 1
            warnings.append(
                f"Row #{idx} deductee {row.get('deductee_name', '')!r}: "
                f"invalid PAN format {pan_raw!r} - treated as PAN_NOT_AVAILABLE."
            )

        section = _normalize_section(row.get("section"))
        if not section:
            warnings.append(f"Row #{idx}: missing TDS section - skipped.")
            continue

        payment_amount = _safe_float(row.get("payment_amount"))
        tds_deducted = _safe_float(row.get("tds_deducted"))
        tds_deposited = _safe_float(row.get("tds_deposited"))
        if tds_deposited == 0.0 and tds_deducted:
            tds_deposited = tds_deducted

        # Higher rate if PAN not available
        higher_rate_applied = False
        effective_rate = 0.0
        if payment_amount > 0:
            effective_rate = round((tds_deducted / payment_amount) * 100, 4)
        if pan_status != "VALID":
            higher_rate_applied = True
            warnings.append(
                f"Row #{idx} deductee {row.get('deductee_name', '')!r}: PAN not available - "
                f"statutory higher rate @ {HIGHER_RATE_NO_PAN}% applies."
            )

        # Surcharge / cess for 27Q
        surcharge = _safe_float(row.get("surcharge"))
        cess = _safe_float(row.get("cess"))
        if return_type == "27Q":
            if surcharge == 0.0 and cess == 0.0:
                # Default: 4% cess on (tds_deducted + surcharge). If surcharge
                # not provided, default 0%.
                cess = round((tds_deducted + surcharge) * CESS_RATE, 2)

        challan_bsr = str(row.get("challan_bsr") or "").strip()
        challan_serial = str(row.get("challan_serial") or "").strip()
        challan_date = _format_challan_date(row.get("challan_date"))
        challan_amount = _safe_float(row.get("challan_amount"))
        if challan_amount == 0.0:
            challan_amount = tds_deposited

        detail_row = {
            "sno": idx,
            "deductee_pan": pan_for_return,
            "pan_status": pan_status,
            "deductee_name": str(row.get("deductee_name") or "").strip(),
            "section": section,
            "payment_amount": round(payment_amount, 2),
            "tds_deducted": round(tds_deducted, 2),
            "tds_deposited": round(tds_deposited, 2),
            "rate_percent": effective_rate,
            "higher_rate_applied": higher_rate_applied,
            "challan_bsr": challan_bsr,
            "challan_serial": challan_serial,
            "challan_date": challan_date,
            "challan_amount": round(challan_amount, 2),
            "invoice_number": str(row.get("invoice_number") or "").strip(),
            "invoice_date": _format_invoice_date(row.get("invoice_date")),
            "surcharge": round(surcharge, 2) if return_type == "27Q" else 0.0,
            "cess": round(cess, 2) if return_type == "27Q" else 0.0,
            "mode_of_payment": str(row.get("mode_of_payment") or "").strip(),
        }

        # Validate against return_type / section
        expected_form = TDS_SECTIONS.get(section, {}).get("return_form")
        if expected_form and expected_form != return_type:
            warnings.append(
                f"Row #{idx} section {section} normally reported in {expected_form}, "
                f"but return_type is {return_type}."
            )

        deductee_details.append(detail_row)

        # ----- Challan aggregation -----
        challan_key = f"{challan_bsr}|{challan_serial}|{challan_date}"
        if challan_key not in challan_aggregation:
            challan_aggregation[challan_key] = {
                "challan_bsr": challan_bsr,
                "challan_serial": challan_serial,
                "challan_date": challan_date,
                "challan_amount": 0.0,
                "sum_tds_deposited": 0.0,
                "deductee_count": 0,
                "sections": set(),
            }
        ch = challan_aggregation[challan_key]
        ch["challan_amount"] += challan_amount
        ch["sum_tds_deposited"] += tds_deposited
        ch["deductee_count"] += 1
        ch["sections"].add(section)

        # ----- Section aggregation -----
        sec = section_aggregation[section]
        sec["total_payment"] += payment_amount
        sec["total_tds_deducted"] += tds_deducted
        sec["total_tds_deposited"] += tds_deposited
        sec["count"] += 1

        total_payment += payment_amount
        total_tds_deducted += tds_deducted
        total_tds_deposited += tds_deposited

    # ----- Finalize challan details -----
    challan_details: List[Dict[str, Any]] = []
    for ch in challan_aggregation.values():
        challan_details.append({
            "challan_bsr": ch["challan_bsr"],
            "challan_serial": ch["challan_serial"],
            "challan_date": ch["challan_date"],
            "challan_amount": round(ch["challan_amount"], 2),
            "sum_tds_deposited": round(ch["sum_tds_deposited"], 2),
            "deductee_count": ch["deductee_count"],
            "sections": sorted(ch["sections"]),
        })

    # ----- Section summary -----
    section_summary: List[Dict[str, Any]] = []
    for section in sorted(section_aggregation.keys()):
        sec = section_aggregation[section]
        payment = sec["total_payment"]
        deducted = sec["total_tds_deducted"]
        effective_rate = round((deducted / payment) * 100, 4) if payment else 0.0
        section_summary.append({
            "section": section,
            "description": TDS_SECTIONS.get(section, {}).get("description", ""),
            "deductee_count": sec["count"],
            "total_payment": round(payment, 2),
            "total_tds_deducted": round(deducted, 2),
            "total_tds_deposited": round(sec["total_tds_deposited"], 2),
            "effective_rate_percent": effective_rate,
        })

    # ----- Quarter totals -----
    quarter_totals = {
        "quarter": quarter,
        "financial_year": financial_year,
        "return_type": return_type,
        "total_deductees": len(deductee_details),
        "total_payment": round(total_payment, 2),
        "total_tds_deducted": round(total_tds_deducted, 2),
        "total_tds_deposited": round(total_tds_deposited, 2),
        "total_challans": len(challan_details),
        "total_sections": len(section_summary),
        "pan_valid_count": valid_pan_count,
        "pan_not_available_count": pan_not_available_count,
        "pan_invalid_count": pan_invalid_count,
        "tds_deposited_variance": round(total_tds_deducted - total_tds_deposited, 2),
        "from_date": range_dates["from"],
        "to_date": range_dates["to"],
        "due_date": due_date.isoformat() if due_date else "",
        "filing_date": filing_dt.isoformat() if filing_dt else "",
        "days_late": days_late,
    }

    # ----- Annexures for 24Q (salary) -----
    annexure_i: List[Dict[str, Any]] = []
    annexure_ii: List[Dict[str, Any]] = []
    if return_type == "24Q":
        annexure_i, annexure_ii = _build_annexures_24q(deductees_data, deductee_details)

    # ----- Deductor block -----
    deductor = {
        "tan": (deductor_details or {}).get("tan", ""),
        "deductor_name": (deductor_details or {}).get("deductor_name", ""),
        "deductor_type": (deductor_details or {}).get("deductor_type", ""),
        "address": (deductor_details or {}).get("address", ""),
        "state": (deductor_details or {}).get("state", ""),
        "pin_code": (deductor_details or {}).get("pin_code", ""),
        "email": (deductor_details or {}).get("email", ""),
        "mobile": (deductor_details or {}).get("mobile", ""),
        "pan": (deductor_details or {}).get("pan", ""),
        "ao_code": (deductor_details or {}).get("ao_code", ""),
    }

    result: Dict[str, Any] = {
        "return_type": return_type,
        "quarter": quarter,
        "financial_year": financial_year,
        "generated_at": datetime.utcnow().isoformat(),
        "deductor": deductor,
        "date_range": range_dates,
        "due_date": due_date.isoformat() if due_date else "",
        "filing_date": filing_dt.isoformat() if filing_dt else "",
        "late_fee": {
            "applicable": late_fee_amount > 0,
            "days_late": days_late,
            "per_day_rate": LATE_FEE_RULES.get(return_type, {}).get("per_day", 0),
            "maximum": LATE_FEE_RULES.get(return_type, {}).get("max", 0),
            "amount": late_fee_amount,
        },
        "deductee_details": deductee_details,
        "challan_details": challan_details,
        "section_summary": section_summary,
        "quarter_totals": quarter_totals,
        "annexure_i": annexure_i,
        "annexure_ii": annexure_ii,
        "pan_compliance": {
            "valid": valid_pan_count,
            "not_available": pan_not_available_count,
            "invalid": pan_invalid_count,
            "higher_rate_applicable_count": pan_not_available_count + pan_invalid_count,
        },
        "errors": errors,
        "warnings": warnings,
        "is_json_serializable": True,
    }

    return result


# ---------------------------------------------------------------------------
# 24Q annexures
# ---------------------------------------------------------------------------

def _build_annexures_24q(
    deductees_data: List[Dict[str, Any]],
    deductee_details: List[Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build Annexure I (salary summary) and Annexure II (employee TDS)."""

    annexure_i: List[Dict[str, Any]] = []
    annexure_ii: List[Dict[str, Any]] = []

    for raw, detail in zip(deductees_data, deductee_details):
        if not isinstance(raw, dict):
            continue
        if _normalize_section(raw.get("section")) != "192":
            continue

        gross_salary = _safe_float(raw.get("gross_salary"))
        perquisites = _safe_float(raw.get("perquisites"))
        profits_in_lieu = _safe_float(raw.get("profits_in_lieu_of_salary"))
        total_income = _safe_float(raw.get("total_income"))
        deduction_80c = _safe_float(raw.get("deduction_80c"))
        tds_on_salary = _safe_float(raw.get("tds_on_salary")) or _safe_float(raw.get("tds_deducted"))
        tax_on_total_income = _safe_float(raw.get("tax_on_total_income"))
        relief_89 = _safe_float(raw.get("relief_89"))
        pan = detail.get("deductee_pan", "")
        name = detail.get("deductee_name", "")

        annexure_i.append({
            "sno": detail["sno"],
            "employee_pan": pan,
            "employee_name": name,
            "gross_salary": round(gross_salary, 2),
            "perquisites": round(perquisites, 2),
            "profits_in_lieu_of_salary": round(profits_in_lieu, 2),
            "total_income": round(total_income, 2),
            "deduction_80c": round(deduction_80c, 2),
            "tax_on_total_income": round(tax_on_total_income, 2),
            "relief_under_section_89": round(relief_89, 2),
            "tds_deducted": round(tds_on_salary, 2),
            "pan_status": detail.get("pan_status", ""),
            "challan_bsr": detail.get("challan_bsr", ""),
            "challan_serial": detail.get("challan_serial", ""),
            "challan_date": detail.get("challan_date", ""),
        })

        # Annexure II captures quarterly salary + TDS breakdown for each employee
        quarterly_breakup = raw.get("quarterly_breakup") or {}
        annexure_ii.append({
            "sno": detail["sno"],
            "employee_pan": pan,
            "employee_name": name,
            "total_gross_salary": round(gross_salary, 2),
            "total_tds": round(tds_on_salary, 2),
            "q1_salary": _safe_float(quarterly_breakup.get("q1_salary")),
            "q1_tds": _safe_float(quarterly_breakup.get("q1_tds")),
            "q2_salary": _safe_float(quarterly_breakup.get("q2_salary")),
            "q2_tds": _safe_float(quarterly_breakup.get("q2_tds")),
            "q3_salary": _safe_float(quarterly_breakup.get("q3_salary")),
            "q3_tds": _safe_float(quarterly_breakup.get("q3_tds")),
            "q4_salary": _safe_float(quarterly_breakup.get("q4_salary")),
            "q4_tds": _safe_float(quarterly_breakup.get("q4_tds")),
        })

    return annexure_i, annexure_ii


# ---------------------------------------------------------------------------
# Validation helpers exposed for callers
# ---------------------------------------------------------------------------

def validate_deductees(deductees_data: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Pre-flight validation of deductee rows before generating a return.

    Returns a dict with ``valid_rows``, ``invalid_rows`` and ``errors``.
    Useful for the dashboard to show the user what's wrong before the
    consolidated return is generated.
    """

    valid_rows: List[Dict[str, Any]] = []
    invalid_rows: List[Dict[str, Any]] = []
    errors: List[str] = []

    for idx, row in enumerate(deductees_data or [], start=1):
        if not isinstance(row, dict):
            errors.append(f"Row #{idx}: not a dict")
            invalid_rows.append({"row": row, "error": "not a dict"})
            continue

        pan = row.get("deductee_pan")
        name = (row.get("deductee_name") or "").strip()
        section = _normalize_section(row.get("section"))
        payment = _safe_float(row.get("payment_amount"))
        tds = _safe_float(row.get("tds_deducted"))
        bsr = str(row.get("challan_bsr") or "").strip()
        serial = str(row.get("challan_serial") or "").strip()

        row_errors: List[str] = []
        if not name:
            row_errors.append("deductee_name missing")
        if not section:
            row_errors.append("section missing")
        if payment <= 0:
            row_errors.append("payment_amount must be > 0")
        if tds < 0:
            row_errors.append("tds_deducted cannot be negative")
        if pan and str(pan).strip().upper() not in PAN_NOT_AVAILABLE_TOKENS and not is_valid_pan(pan):
            row_errors.append(f"invalid PAN format: {pan!r}")
        if not bsr:
            row_errors.append("challan_bsr missing")
        if not serial:
            row_errors.append("challan_serial missing")

        if row_errors:
            errors.append(f"Row #{idx} ({name}): " + "; ".join(row_errors))
            invalid_rows.append({"row": row, "errors": row_errors})
        else:
            valid_rows.append(row)

    return {
        "valid_rows": valid_rows,
        "invalid_rows": invalid_rows,
        "errors": errors,
        "valid_count": len(valid_rows),
        "invalid_count": len(invalid_rows),
    }
