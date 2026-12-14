"""
JTech Tally Bridge - GSTR-2B JSON parser + reconciliation

GSTR-2B is the auto-drafted ITC statement from the GST portal. This module:

  1. Parses the official CBIC GSTR-2B JSON schema (blocks: ``b2b``,
     ``b2ba``, ``cdnr``, ``cdnra``, ``nil``, ``itcavl``, ``imprc``).
  2. Computes totals (invoices, taxable value, IGST / CGST / SGST / cess).
  3. Categorizes ITC as ``itc_available`` / ``itc_not_available`` /
     ``itc_reversed``.
  4. Reconciles the parsed 2B invoices against purchase vouchers in the
     bridge DB or an externally-supplied purchase list.

Reconciliation categories:
  - matched              : perfect match (GSTIN + invoice number + amount)
  - mismatched_amount    : GSTIN + invoice match but amount differs
  - missing_in_books     : in 2B but no matching purchase voucher
  - missing_in_2b        : in books but not in 2B (supplier didn't file or
                           filed with wrong GSTIN)

Tier: Business
Feature flag: report_gstr2b_recon
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

INVOICE_AMOUNT_TOLERANCE = 1.0     # ₹1 tolerance on invoice amount
INVOICE_DATE_TOLERANCE_DAYS = 2    # ±2 days tolerance on invoice date

# ITC availability codes per GSTR-2B schema
ITC_ELIGIBLE_CODES = {"Y", "YES", "I", "ITC"}      # eligible
ITC_INELIGIBLE_CODES = {"N", "NO", "ITC_ELIGIBLE_NO"}
ITC_REVERSED_CODES = {"R", "REVERSED"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_float(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _round2(value: float) -> float:
    return round(value, 2)


def _normalize_date(value: Any) -> str:
    """Normalize a GSTR-2B date (DD-MM-YYYY / YYYY-MM-DD / DD/MM/YYYY) into YYYYMMDD."""

    if not value:
        return ""
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    if isinstance(value, datetime):
        return value.date().strftime("%Y%m%d")
    s = str(value).strip()
    for in_fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, in_fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    return s


def _date_to_iso(value: Any) -> str:
    """Return ISO date string (YYYY-MM-DD) or empty string."""

    if not value:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, datetime):
        return value.date().isoformat()
    s = str(value).strip()
    for in_fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, in_fmt).date().isoformat()
        except ValueError:
            continue
    return s


def _classify_itc(elg_code: Any, flag: Any = None) -> str:
    """Classify ITC availability into 'available' / 'not_available' / 'reversed'."""

    code = str(elg_code or "").strip().upper()
    if code in ITC_ELIGIBLE_CODES:
        return "available"
    if code in ITC_REVERSED_CODES:
        return "reversed"
    if code in ITC_INELIGIBLE_CODES or code == "":
        return "not_available"
    # Some 2B files use the field 'itcavl' on the item row.
    flag_val = str(flag or "").strip().upper()
    if flag_val in ITC_ELIGIBLE_CODES:
        return "available"
    if flag_val in ITC_REVERSED_CODES:
        return "reversed"
    return "not_available"


def _parse_invoice_items(items: List[Dict[str, Any]]) -> Dict[str, float]:
    """Sum taxable value + taxes from a list of invoice items."""

    taxable = 0.0
    igst = 0.0
    cgst = 0.0
    sgst = 0.0
    cess = 0.0
    for item in items or []:
        det = item.get("itm_det") or item.get("det") or item
        taxable += _safe_float(det.get("txval") or det.get("taxable_value"))
        igst += _safe_float(det.get("iamt") or det.get("igst"))
        cgst += _safe_float(det.get("camt") or det.get("cgst"))
        sgst += _safe_float(det.get("samt") or det.get("sgst"))
        cess += _safe_float(det.get("csamt") or det.get("cess"))
    return {
        "taxable_value": _round2(taxable),
        "igst": _round2(igst),
        "cgst": _round2(cgst),
        "sgst": _round2(sgst),
        "cess": _round2(cess),
    }


def _build_invoice_row(
    supplier_gstin: str,
    invoice: Dict[str, Any],
    source_block: str,
    *,
    note_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Convert one raw 2B invoice into a normalized row."""

    inv_num = str(invoice.get("inum") or invoice.get("nt_num") or invoice.get("num") or "").strip()
    inv_date = invoice.get("idt") or invoice.get("nt_dt") or invoice.get("dt") or ""
    inv_value = _safe_float(invoice.get("val") or invoice.get("invoice_value"))
    pos = str(invoice.get("pos") or "").strip()
    rchrg = str(invoice.get("rchrg") or "N").strip().upper() == "Y"
    diff_percent = _safe_float(invoice.get("diff_percent") or invoice.get("diffpercnt"))
    itc_block = invoice.get("itc") or {}
    elg = itc_block.get("elg")
    itc_classification = _classify_itc(elg, itc_block.get("itcavl"))

    items = invoice.get("itms") or invoice.get("inv") or []
    tax_summary = _parse_invoice_items(items)

    # If items missing but top-level taxes provided, use those
    if not items:
        tax_summary["igst"] = _round2(_safe_float(invoice.get("iamt")) or tax_summary["igst"])
        tax_summary["cgst"] = _round2(_safe_float(invoice.get("camt")) or tax_summary["cgst"])
        tax_summary["sgst"] = _round2(_safe_float(invoice.get("samt")) or tax_summary["sgst"])
        tax_summary["cess"] = _round2(_safe_float(invoice.get("csamt")) or tax_summary["cess"])
        tax_summary["taxable_value"] = _round2(inv_value - (
            tax_summary["igst"] + tax_summary["cgst"] + tax_summary["sgst"]
            + tax_summary["cess"]
        ))

    total_tax = _round2(
        tax_summary["igst"] + tax_summary["cgst"]
        + tax_summary["sgst"] + tax_summary["cess"]
    )

    return {
        "supplier_gstin": str(supplier_gstin or "").strip(),
        "invoice_number": inv_num,
        "invoice_date": _normalize_date(inv_date),
        "invoice_date_iso": _date_to_iso(inv_date),
        "invoice_value": _round2(inv_value),
        "taxable_value": tax_summary["taxable_value"],
        "igst": tax_summary["igst"],
        "cgst": tax_summary["cgst"],
        "sgst": tax_summary["sgst"],
        "cess": tax_summary["cess"],
        "total_tax": total_tax,
        "place_of_supply": pos,
        "reverse_charge": rchrg,
        "diff_percent": _round2(diff_percent),
        "itc_classification": itc_classification,
        "itc_eligible": itc_classification == "available",
        "source_block": source_block,
        "note_type": note_type or "",
        "amended": source_block in {"b2ba", "cdnra"},
    }


# ---------------------------------------------------------------------------
# Block parsers
# ---------------------------------------------------------------------------

def _parse_b2b_block(block: List[Dict[str, Any]], source_block: str) -> List[Dict[str, Any]]:
    """Parse B2B (or B2BA) entries: each supplier has many invoices."""

    rows: List[Dict[str, Any]] = []
    for entry in block or []:
        supplier_gstin = entry.get("ctin") or entry.get("gstin") or ""
        for inv in entry.get("in") or entry.get("inv") or []:
            rows.append(_build_invoice_row(supplier_gstin, inv, source_block))
    return rows


def _parse_cdnr_block(block: List[Dict[str, Any]], source_block: str) -> List[Dict[str, Any]]:
    """Parse CDN (Credit/Debit Notes), original or amended."""

    rows: List[Dict[str, Any]] = []
    for entry in block or []:
        supplier_gstin = entry.get("ctin") or entry.get("gstin") or ""
        for nt in entry.get("nt") or []:
            note_type = str(nt.get("ntty") or "").strip().upper()  # C / D
            rows.append(
                _build_invoice_row(supplier_gstin, nt, source_block, note_type=note_type)
            )
    return rows


def _parse_nil_block(nil_data: Dict[str, Any]) -> Dict[str, Any]:
    """Parse NIL-rated / exempt / non-GST inward supplies block."""

    if not nil_data:
        return {
            "nil_rated_supplies": 0.0,
            "exempted_supplies": 0.0,
            "non_gst_supplies": 0.0,
            "composite_supplies": 0.0,
            "total_nil_supplies": 0.0,
        }
    inv_amt = nil_data.get("inv_amd") or {}
    return {
        "nil_rated_supplies": _safe_float(nil_data.get("nil_amt") or inv_amt.get("nil_amt")),
        "exempted_supplies": _safe_float(nil_data.get("expt_amt") or inv_amt.get("expt_amt")),
        "non_gst_supplies": _safe_float(nil_data.get("ngsp_amt") or inv_amt.get("ngsp_amt")),
        "composite_supplies": _safe_float(nil_data.get("comp_amt") or inv_amt.get("comp_amt")),
        "total_nil_supplies": _round2(
            _safe_float(nil_data.get("nil_amt") or inv_amt.get("nil_amt"))
            + _safe_float(nil_data.get("expt_amt") or inv_amt.get("expt_amt"))
            + _safe_float(nil_data.get("ngsp_amt") or inv_amt.get("ngsp_amt"))
        ),
    }


def _parse_imprc_block(block: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse import of goods from SEZ block (imprc)."""

    rows: List[Dict[str, Any]] = []
    for entry in block or []:
        # Each entry is itself an invoice row.
        port_code = entry.get("port_code") or ""
        invoice = {
            "inum": entry.get("inum") or entry.get("bill_no") or "",
            "idt": entry.get("idt") or entry.get("bill_date") or "",
            "val": entry.get("val") or entry.get("invoice_value") or 0,
            "pos": entry.get("pos") or "99",
            "itms": entry.get("itms") or [],
            "iamt": entry.get("iamt") or entry.get("igst"),
            "csamt": entry.get("csamt") or entry.get("cess"),
        }
        row = _build_invoice_row("(SEZ IMPORT)", invoice, "imprc")
        row["port_code"] = str(port_code)
        rows.append(row)
    return rows


def _parse_itcavl_block(itcavl: Dict[str, Any]) -> Dict[str, Any]:
    """Parse ITC availability summary block (itcavl)."""

    if not itcavl:
        return {
            "itc_available": {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0},
            "itc_not_available": {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0},
            "itc_reversed": {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0},
            "total_itc": {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0},
        }

    avail = itcavl.get("itc_avl") or {}
    not_avail = itcavl.get("itc_navl") or {}
    reversed_block = itcavl.get("itc_rev") or {}

    def _taxes(b: Dict[str, Any]) -> Dict[str, float]:
        return {
            "igst": _round2(_safe_float(b.get("iamt") or b.get("igst"))),
            "cgst": _round2(_safe_float(b.get("camt") or b.get("cgst"))),
            "sgst": _round2(_safe_float(b.get("samt") or b.get("sgst"))),
            "cess": _round2(_safe_float(b.get("csamt") or b.get("cess"))),
        }

    avail_t = _taxes(avail)
    navl_t = _taxes(not_avail)
    rev_t = _taxes(reversed_block)
    total = {
        "igst": _round2(avail_t["igst"] + navl_t["igst"] + rev_t["igst"]),
        "cgst": _round2(avail_t["cgst"] + navl_t["cgst"] + rev_t["cgst"]),
        "sgst": _round2(avail_t["sgst"] + navl_t["sgst"] + rev_t["sgst"]),
        "cess": _round2(avail_t["cess"] + navl_t["cess"] + rev_t["cess"]),
    }
    return {
        "itc_available": avail_t,
        "itc_not_available": navl_t,
        "itc_reversed": rev_t,
        "total_itc": total,
    }


# ---------------------------------------------------------------------------
# Public: JSON importer
# ---------------------------------------------------------------------------

@requires_feature("report_gstr2b_recon")
def import_gstr2b_json(file_path: Any) -> Dict[str, Any]:
    """
    Parse a GSTR-2B JSON file downloaded from the GST portal.

    Args:
        file_path: path to the GSTR-2B JSON file.

    Returns:
        dict with keys::

            {
                "gstin": "...",            # filer GSTIN
                "filing_period": "MMYYYY", # fp field
                "filing_period_iso": "...",
                "invoices": [...],         # normalized invoice rows
                "nil_supplies": {...},
                "itc_availability": {...},
                "totals": {
                    "total_invoices": int,
                    "total_taxable_value": float,
                    "total_igst": float, "total_cgst": float,
                    "total_sgst": float, "total_cess": float,
                    "total_tax": float,
                },
                "itc_totals": {...},
                "imported_at": "...",
                "source_file": "...",
                "block_counts": {...},
            }
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"GSTR-2B file not found: {file_path}")

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        raise ValueError("GSTR-2B JSON root must be an object/dict.")

    return parse_gstr2b_dict(data, source_file=str(file_path))


def parse_gstr2b_dict(data: Dict[str, Any], source_file: str = "") -> Dict[str, Any]:
    """Parse a GSTR-2B dict already loaded in memory."""

    gstin = str(data.get("gstin") or "").strip()
    fp = str(data.get("fp") or "").strip()  # MMYYYY

    filing_period_iso = ""
    if len(fp) == 6 and fp.isdigit():
        # GST portal 'fp' format is MMYYYY for 2B
        mm = fp[:2]
        yyyy = fp[2:]
        try:
            last_day = _month_last_day(int(yyyy), int(mm))
            filing_period_iso = f"{yyyy}-{mm}-{last_day:02d}"
        except (ValueError, IndexError):
            filing_period_iso = fp
    elif fp:
        filing_period_iso = fp

    b2b_rows = _parse_b2b_block(data.get("b2b") or [], "b2b")
    b2ba_rows = _parse_b2b_block(data.get("b2ba") or [], "b2ba")
    cdnr_rows = _parse_cdnr_block(data.get("cdnr") or [], "cdnr")
    cdnra_rows = _parse_cdnr_block(data.get("cdnra") or [], "cdnra")
    imprc_rows = _parse_imprc_block(data.get("imprc") or [])
    nil_supplies = _parse_nil_block(data.get("nil") or data.get("nil_supplies"))
    itc_availability = _parse_itcavl_block(data.get("itcavl") or {})

    invoices = b2b_rows + b2ba_rows + cdnr_rows + cdnra_rows + imprc_rows

    total_taxable = _round2(sum(r["taxable_value"] for r in invoices))
    total_igst = _round2(sum(r["igst"] for r in invoices))
    total_cgst = _round2(sum(r["cgst"] for r in invoices))
    total_sgst = _round2(sum(r["sgst"] for r in invoices))
    total_cess = _round2(sum(r["cess"] for r in invoices))
    total_tax = _round2(total_igst + total_cgst + total_sgst + total_cess)

    itc_totals = {
        "available": {
            "igst": _round2(sum(r["igst"] for r in invoices if r["itc_classification"] == "available")),
            "cgst": _round2(sum(r["cgst"] for r in invoices if r["itc_classification"] == "available")),
            "sgst": _round2(sum(r["sgst"] for r in invoices if r["itc_classification"] == "available")),
            "cess": _round2(sum(r["cess"] for r in invoices if r["itc_classification"] == "available")),
        },
        "not_available": {
            "igst": _round2(sum(r["igst"] for r in invoices if r["itc_classification"] == "not_available")),
            "cgst": _round2(sum(r["cgst"] for r in invoices if r["itc_classification"] == "not_available")),
            "sgst": _round2(sum(r["sgst"] for r in invoices if r["itc_classification"] == "not_available")),
            "cess": _round2(sum(r["cess"] for r in invoices if r["itc_classification"] == "not_available")),
        },
        "reversed": {
            "igst": _round2(sum(r["igst"] for r in invoices if r["itc_classification"] == "reversed")),
            "cgst": _round2(sum(r["cgst"] for r in invoices if r["itc_classification"] == "reversed")),
            "sgst": _round2(sum(r["sgst"] for r in invoices if r["itc_classification"] == "reversed")),
            "cess": _round2(sum(r["cess"] for r in invoices if r["itc_classification"] == "reversed")),
        },
    }

    result = {
        "gstin": gstin,
        "filing_period": fp,
        "filing_period_iso": filing_period_iso,
        "invoices": invoices,
        "nil_supplies": nil_supplies,
        "itc_availability": itc_availability,
        "totals": {
            "total_invoices": len(invoices),
            "total_taxable_value": total_taxable,
            "total_igst": total_igst,
            "total_cgst": total_cgst,
            "total_sgst": total_sgst,
            "total_cess": total_cess,
            "total_tax": total_tax,
        },
        "itc_totals": itc_totals,
        "imported_at": datetime.utcnow().isoformat(),
        "source_file": source_file,
        "block_counts": {
            "b2b": len(b2b_rows),
            "b2ba": len(b2ba_rows),
            "cdnr": len(cdnr_rows),
            "cdnra": len(cdnra_rows),
            "imprc": len(imprc_rows),
        },
    }

    log.info(
        "GSTR-2B parsed: gstin=%s fp=%s invoices=%d taxable=%.2f itc_total=%.2f",
        gstin, fp, len(invoices), total_taxable,
        total_tax,
    )
    return result


def _month_last_day(year: int, month: int) -> int:
    from calendar import monthrange
    return monthrange(year, month)[1]


# ---------------------------------------------------------------------------
# Public: Reconciliation against purchase vouchers
# ---------------------------------------------------------------------------

def _normalize_purchase(vch: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a purchase voucher (from bridge DB or external list)."""

    return {
        "voucher_id": vch.get("id") or vch.get("voucher_id"),
        "voucher_number": str(vch.get("voucher_number") or vch.get("invoice_number") or "").strip(),
        "voucher_date": _normalize_date(vch.get("voucher_date") or vch.get("invoice_date")),
        "voucher_date_iso": _date_to_iso(vch.get("voucher_date") or vch.get("invoice_date")),
        "party_gstin": str(vch.get("party_gstin") or vch.get("supplier_gstin") or "").strip(),
        "party_name": str(vch.get("party") or vch.get("party_name") or vch.get("supplier_name") or "").strip(),
        "amount": abs(_safe_float(vch.get("amount") or vch.get("invoice_value"))),
        "taxable_value": _safe_float(vch.get("taxable_value")),
        "igst": _safe_float(vch.get("igst")),
        "cgst": _safe_float(vch.get("cgst")),
        "sgst": _safe_float(vch.get("sgst")),
        "cess": _safe_float(vch.get("cess")),
        "total_tax": _safe_float(vch.get("total_tax")) or (
            _safe_float(vch.get("igst")) + _safe_float(vch.get("cgst"))
            + _safe_float(vch.get("sgst")) + _safe_float(vch.get("cess"))
        ),
        "_raw": vch,
    }


def _dates_within_tolerance(d1: str, d2: str, days: int = INVOICE_DATE_TOLERANCE_DAYS) -> bool:
    """Return True if two YYYYMMDD date strings are within ±days of each other."""

    if not d1 or not d2:
        # If either is missing, treat as match (only GSTIN + number matters)
        return True
    try:
        dd1 = datetime.strptime(d1, "%Y%m%d").date()
        dd2 = datetime.strptime(d2, "%Y%m%d").date()
    except ValueError:
        return True  # fall back to "match" if dates are unparseable
    return abs((dd1 - dd2).days) <= days


@requires_feature("report_gstr2b_recon")
def reconcile_with_purchases(
    gstr2b_data: Dict[str, Any],
    purchase_vouchers: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Reconcile parsed GSTR-2B data against the purchase register.

    Args:
        gstr2b_data: dict returned by :func:`import_gstr2b_json` /
            :func:`parse_gstr2b_dict`. Must contain an ``invoices`` list.
        purchase_vouchers: list of purchase voucher dicts (from bridge DB
            or external). Each must have at least ``party_gstin``,
            ``voucher_number``/``invoice_number``, ``voucher_date`` and
            ``amount``. If None, the function attempts to fetch from the
            bridge DB via :mod:`compliance.gstr2b_recon` (best effort).

    Returns:
        dict with::

            {
                "matched": [...],
                "mismatched_amount": [...],
                "missing_in_books": [...],
                "missing_in_2b": [...],
                "total_2b_invoices": int,
                "total_purchase_vouchers": int,
                "total_itc_claimed": float,    # ITC claimed in books (matched + mismatched)
                "total_itc_eligible": float,   # ITC eligible per 2B (matched + missing_in_books)
                "reconciliation_summary": {
                    "matched_count": int,
                    "mismatched_amount_count": int,
                    "missing_in_books_count": int,
                    "missing_in_2b_count": int,
                    "match_rate_percent": float,
                    "suggested_actions": [...],
                },
            }
    """

    if not isinstance(gstr2b_data, dict) or "invoices" not in gstr2b_data:
        raise ValueError(
            "gstr2b_data must be the dict returned by import_gstr2b_json()"
        )

    invoices_2b: List[Dict[str, Any]] = list(gstr2b_data["invoices"])

    if purchase_vouchers is None:
        purchase_vouchers = _try_fetch_purchase_register(gstr2b_data)

    purchases = [_normalize_purchase(v) for v in (purchase_vouchers or [])]

    # Build index by (lowercased gstin, lowercased invoice_number)
    index_books: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for v in purchases:
        gstin = v["party_gstin"].lower()
        num = v["voucher_number"].lower()
        if gstin and num:
            index_books[(gstin, num)].append(v)

    matched: List[Dict[str, Any]] = []
    mismatched_amount: List[Dict[str, Any]] = []
    missing_in_books: List[Dict[str, Any]] = []
    used_book_indices: set = set()

    for inv in invoices_2b:
        gstin_l = inv["supplier_gstin"].lower()
        num_l = inv["invoice_number"].lower()
        candidates = index_books.get((gstin_l, num_l), [])

        best_match: Optional[Dict[str, Any]] = None
        for idx, v in enumerate(candidates):
            if idx in used_book_indices:
                continue
            # Date tolerance check
            if _dates_within_tolerance(inv["invoice_date"], v["voucher_date"]):
                best_match = v
                break

        if best_match is None:
            missing_in_books.append({
                "supplier_gstin": inv["supplier_gstin"],
                "invoice_number": inv["invoice_number"],
                "invoice_date": inv["invoice_date"],
                "invoice_date_iso": inv["invoice_date_iso"],
                "amount_2b": inv["invoice_value"],
                "taxable_value_2b": inv["taxable_value"],
                "igst": inv["igst"],
                "cgst": inv["cgst"],
                "sgst": inv["sgst"],
                "cess": inv["cess"],
                "total_tax": inv["total_tax"],
                "itc_classification": inv["itc_classification"],
                "source_block": inv["source_block"],
                "suggested_action": (
                    "Vendor invoice not recorded in books - record or confirm "
                    "if not received"
                ),
            })
            continue

        # Mark the matched book index as used (per supplier+num bucket)
        # find its global index within `purchases`
        global_idx = next(
            (i for i, p in enumerate(purchases) if p is best_match), None
        )
        if global_idx is not None:
            used_book_indices.add(global_idx)

        amount_2b = inv["invoice_value"]
        amount_books = best_match["amount"]
        diff = _round2(abs(amount_books - amount_2b))

        if diff <= INVOICE_AMOUNT_TOLERANCE:
            matched.append({
                "supplier_gstin": inv["supplier_gstin"],
                "invoice_number": inv["invoice_number"],
                "invoice_date_2b": inv["invoice_date"],
                "invoice_date_2b_iso": inv["invoice_date_iso"],
                "invoice_date_books": best_match["voucher_date"],
                "invoice_date_books_iso": best_match["voucher_date_iso"],
                "amount_2b": amount_2b,
                "amount_books": amount_books,
                "difference": diff,
                "taxable_value_2b": inv["taxable_value"],
                "igst_2b": inv["igst"],
                "cgst_2b": inv["cgst"],
                "sgst_2b": inv["sgst"],
                "cess_2b": inv["cess"],
                "total_tax_2b": inv["total_tax"],
                "itc_classification": inv["itc_classification"],
                "itc_eligible": inv["itc_eligible"],
                "party_name": best_match["party_name"],
                "voucher_id": best_match["voucher_id"],
                "voucher_number_books": best_match["voucher_number"],
            })
        else:
            mismatched_amount.append({
                "supplier_gstin": inv["supplier_gstin"],
                "invoice_number": inv["invoice_number"],
                "invoice_date_2b": inv["invoice_date"],
                "invoice_date_2b_iso": inv["invoice_date_iso"],
                "invoice_date_books": best_match["voucher_date"],
                "amount_2b": amount_2b,
                "amount_books": amount_books,
                "difference": diff,
                "taxable_value_2b": inv["taxable_value"],
                "total_tax_2b": inv["total_tax"],
                "itc_classification": inv["itc_classification"],
                "party_name": best_match["party_name"],
                "voucher_id": best_match["voucher_id"],
                "suggested_action": (
                    "Invoice amount mismatch - verify and amend"
                ),
            })

    # Build a 2B index to find purchases that have no 2B match
    index_2b: set = set()
    for inv in invoices_2b:
        key = (inv["supplier_gstin"].lower(), inv["invoice_number"].lower())
        index_2b.add(key)

    missing_in_2b: List[Dict[str, Any]] = []
    for i, v in enumerate(purchases):
        if i in used_book_indices:
            continue
        gstin = v["party_gstin"].lower()
        num = v["voucher_number"].lower()
        if not gstin or not num:
            # No GSTIN/invoice number in books - cannot match - skip
            continue
        if (gstin, num) not in index_2b:
            missing_in_2b.append({
                "supplier_gstin": v["party_gstin"],
                "invoice_number": v["voucher_number"],
                "invoice_date": v["voucher_date"],
                "invoice_date_iso": v["voucher_date_iso"],
                "amount_books": v["amount"],
                "taxable_value_books": v["taxable_value"],
                "igst_books": v["igst"],
                "cgst_books": v["cgst"],
                "sgst_books": v["sgst"],
                "cess_books": v["cess"],
                "total_tax_books": v["total_tax"],
                "party_name": v["party_name"],
                "voucher_id": v["voucher_id"],
                "suggested_action": (
                    "Vendor has not filed GSTR-1 or filed with wrong GSTIN - "
                    "follow up"
                ),
            })

    total_2b = len(invoices_2b)
    total_books = len(purchases)
    matched_count = len(matched)
    mismatch_count = len(mismatched_amount)
    missing_books_count = len(missing_in_books)
    missing_2b_count = len(missing_in_2b)

    match_rate = (
        round(matched_count / max(total_2b, 1) * 100, 2)
        if total_2b else 0.0
    )

    # ITC totals
    total_itc_claimed = _round2(
        sum(m["total_tax_2b"] for m in matched)
        + sum(m["total_tax_2b"] for m in mismatched_amount)
    )
    total_itc_eligible = _round2(
        sum(m["total_tax_2b"] for m in matched)
        + sum(m["total_tax"] for m in missing_in_books)
    )

    suggested_actions: List[str] = []
    if missing_books_count:
        suggested_actions.append(
            f"{missing_books_count} invoices in GSTR-2B not found in books - "
            "record these purchase invoices or confirm they were not received."
        )
    if missing_2b_count:
        suggested_actions.append(
            f"{missing_2b_count} purchase invoices in books not reflected in "
            "GSTR-2B - vendor may not have filed GSTR-1 or filed with wrong "
            "GSTIN. Follow up to safeguard ITC."
        )
    if mismatch_count:
        suggested_actions.append(
            f"{mismatch_count} invoices have amount mismatches between 2B and "
            "books - verify and amend books or request supplier correction."
        )
    if not suggested_actions:
        suggested_actions.append(
            "All invoices matched - ITC reconciliation complete."
        )

    result = {
        "matched": matched,
        "mismatched_amount": mismatched_amount,
        "missing_in_books": missing_in_books,
        "missing_in_2b": missing_in_2b,
        "total_2b_invoices": total_2b,
        "total_purchase_vouchers": total_books,
        "total_itc_claimed": total_itc_claimed,
        "total_itc_eligible": total_itc_eligible,
        "itc_at_risk": _round2(
            sum(m["total_tax_books"] for m in missing_in_2b)
        ),
        "reconciliation_summary": {
            "matched_count": matched_count,
            "mismatched_amount_count": mismatch_count,
            "missing_in_books_count": missing_books_count,
            "missing_in_2b_count": missing_2b_count,
            "match_rate_percent": match_rate,
            "suggested_actions": suggested_actions,
        },
    }

    log.info(
        "GSTR-2B reconciliation: 2b=%d books=%d matched=%d mismatched=%d "
        "missing_in_books=%d missing_in_2b=%d match_rate=%.2f%%",
        total_2b, total_books, matched_count, mismatch_count,
        missing_books_count, missing_2b_count, match_rate,
    )

    return result


def _try_fetch_purchase_register(gstr2b_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Best-effort fetch of purchase vouchers from the bridge DB.

    Falls back to an empty list if DB / context is unavailable (e.g. when
    the module is used as a standalone library outside the bridge runtime).
    """

    try:
        from core.company_context import get_current_company_id  # noqa: WPS433
        from compliance.gstr2b_recon import _fetch_purchase_register  # noqa: WPS433
        from datetime import timedelta  # noqa: WPS433
    except Exception:  # pragma: no cover - defensive
        return []

    try:
        company_id = get_current_company_id()
        fp = gstr2b_data.get("filing_period", "")
        # fp format MMYYYY (6 digits)
        if len(fp) == 6 and fp.isdigit():
            mm = int(fp[:2])
            yyyy = int(fp[2:])
            from calendar import monthrange
            date_from = date(yyyy, mm, 1)
            date_to = date(yyyy, mm, monthrange(yyyy, mm)[1])
            return _fetch_purchase_register(company_id, date_from, date_to)
        return []
    except Exception as exc:  # pragma: no cover
        log.warning("Falling back to empty purchase register: %s", exc)
        return []
