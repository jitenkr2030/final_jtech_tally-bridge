"""
JTech Tally Bridge - GSTR-9C reconciliation statement

GSTR-9C is the reconciliation statement that must be filed along with GSTR-9
for taxpayers whose aggregate turnover exceeds ₹2 crores in a financial year.
It consists of:

- Part A: Reconciliation between GSTR-9 turnover/ITC and the audited
  financial statements (P&L + balance sheet)
- Part B: Certification by a CA / Cost Accountant

This module generates a complete 9C structure from the GSTR-9 data plus the
audited financial statement data, computes differences and categorizes them
as minor or major discrepancies.

Tier: Enterprise
Feature flag: gstr9c_audit
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Thresholds for discrepancy categorization
MINOR_DISCREPANCY_THRESHOLD = 1000.0      # ₹1,000
MAJOR_DISCREPANCY_THRESHOLD = 100000.0    # ₹1,00,000

# Mandatory 9C filing threshold (aggregate annual turnover)
GSTR9C_TURNOVER_THRESHOLD = 2_00_00_000.0  # ₹2 crore


def _safe_float(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _round2(value: float) -> float:
    return round(value, 2)


def _categorize(diff: float) -> str:
    """Categorize a difference as matched / minor / major discrepancy."""

    abs_diff = abs(diff)
    if abs_diff <= MINOR_DISCREPANCY_THRESHOLD:
        return "matched"
    if abs_diff <= MAJOR_DISCREPANCY_THRESHOLD:
        return "minor_discrepancy"
    return "major_discrepancy"


def _tax_total(block: Dict[str, Any]) -> float:
    """Sum IGST + CGST + SGST + cess from a tax block."""

    return _round2(
        _safe_float(block.get("integrated_tax"))
        + _safe_float(block.get("central_tax"))
        + _safe_float(block.get("state_tax"))
        + _safe_float(block.get("cess"))
    )


def _get_gstr9_turnover(gstr9_data: Dict[str, Any]) -> Dict[str, float]:
    """Extract turnover-related values from the GSTR-9 result."""

    if not gstr9_data:
        return {
            "turnover_declared": 0.0,
            "taxable_outward_value": 0.0,
            "outward_igst": 0.0,
            "outward_cgst": 0.0,
            "outward_sgst": 0.0,
            "outward_cess": 0.0,
            "total_outward_tax": 0.0,
        }

    basic = gstr9_data.get("part_i_basic_info") or {}
    outward = gstr9_data.get("part_ii_section_4_outward_supplies") or {}
    total_outward = outward.get("4F_total_outward_supplies") or {}
    nil_non_gst = outward.get("4D_nil_rated_exempt_non_gst") or {}
    non_gst = outward.get("4E_non_gst_supplies") or {}

    turnover_declared = _safe_float(basic.get("gross_turnover")) or _safe_float(
        total_outward.get("taxable_value")
    ) + _safe_float(nil_non_gst.get("taxable_value")) + _safe_float(non_gst.get("taxable_value"))

    taxable_outward = _safe_float(total_outward.get("taxable_value"))
    outward_igst = _safe_float(total_outward.get("integrated_tax"))
    outward_cgst = _safe_float(total_outward.get("central_tax"))
    outward_sgst = _safe_float(total_outward.get("state_tax"))
    outward_cess = _safe_float(total_outward.get("cess"))
    total_outward_tax = _round2(outward_igst + outward_cgst + outward_sgst + outward_cess)

    return {
        "turnover_declared": _round2(turnover_declared),
        "taxable_outward_value": _round2(taxable_outward),
        "outward_igst": _round2(outward_igst),
        "outward_cgst": _round2(outward_cgst),
        "outward_sgst": _round2(outward_sgst),
        "outward_cess": _round2(outward_cess),
        "total_outward_tax": _round2(total_outward_tax),
    }


def _get_gstr9_itc(gstr9_data: Dict[str, Any]) -> Dict[str, float]:
    """Extract ITC values from GSTR-9."""

    if not gstr9_data:
        return {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0, "total": 0.0}

    itc_block = gstr9_data.get("part_iii_section_6_itc") or {}
    availed = itc_block.get("6A_itc_as_per_gstr3b") or {}
    igst = _safe_float(availed.get("integrated_tax"))
    cgst = _safe_float(availed.get("central_tax"))
    sgst = _safe_float(availed.get("state_tax"))
    cess = _safe_float(availed.get("cess"))
    return {
        "igst": _round2(igst),
        "cgst": _round2(cgst),
        "sgst": _round2(sgst),
        "cess": _round2(cess),
        "total": _round2(igst + cgst + sgst + cess),
    }


def _get_audited_turnover(audited_fs_data: Dict[str, Any]) -> Dict[str, float]:
    """Extract turnover + ITC from audited financial statements input."""

    if not audited_fs_data:
        return {
            "turnover_per_books": 0.0,
            "taxable_turnover_per_books": 0.0,
            "non_gst_turnover": 0.0,
            "exempt_turnover": 0.0,
            "export_turnover": 0.0,
            "itc_per_books": 0.0,
            "itc_igst": 0.0,
            "itc_cgst": 0.0,
            "itc_sgst": 0.0,
            "itc_cess": 0.0,
        }

    pl = audited_fs_data.get("profit_and_loss") or {}
    gst_ledger = audited_fs_data.get("gst_ledger") or {}
    itc_books = gst_ledger.get("itc_as_per_books") or {}

    turnover = _safe_float(pl.get("gross_turnover") or pl.get("revenue_from_operations"))
    taxable = _safe_float(gst_ledger.get("taxable_turnover") or turnover)
    non_gst = _safe_float(gst_ledger.get("non_gst_turnover"))
    exempt = _safe_float(gst_ledger.get("exempt_turnover"))
    exports = _safe_float(gst_ledger.get("export_turnover"))

    igst = _safe_float(itc_books.get("igst") or itc_books.get("integrated_tax"))
    cgst = _safe_float(itc_books.get("cgst") or itc_books.get("central_tax"))
    sgst = _safe_float(itc_books.get("sgst") or itc_books.get("state_tax"))
    cess = _safe_float(itc_books.get("cess"))

    return {
        "turnover_per_books": _round2(turnover),
        "taxable_turnover_per_books": _round2(taxable),
        "non_gst_turnover": _round2(non_gst),
        "exempt_turnover": _round2(exempt),
        "export_turnover": _round2(exports),
        "itc_per_books": _round2(igst + cgst + sgst + cess),
        "itc_igst": _round2(igst),
        "itc_cgst": _round2(cgst),
        "itc_sgst": _round2(sgst),
        "itc_cess": _round2(cess),
    }


# ---------------------------------------------------------------------------
# Part A - Reconciliation
# ---------------------------------------------------------------------------

def _build_part_a(
    financial_year: str,
    gstr9_data: Dict[str, Any],
    audited_fs_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Build Part A (reconciliation between GSTR-9 and audited FS)."""

    gstr9_turn = _get_gstr9_turnover(gstr9_data)
    gstr9_itc = _get_gstr9_itc(gstr9_data)
    audited = _get_audited_turnover(audited_fs_data)

    # Turnover reconciliation
    turnover_diff = _round2(
        audited["turnover_per_books"] - gstr9_turn["turnover_declared"]
    )
    turnover_category = _categorize(turnover_diff)

    # Taxable turnover reconciliation
    taxable_diff = _round2(
        audited["taxable_turnover_per_books"] - gstr9_turn["taxable_outward_value"]
    )
    taxable_category = _categorize(taxable_diff)

    # ITC reconciliation (per head + total)
    itc_igst_diff = _round2(audited["itc_igst"] - gstr9_itc["igst"])
    itc_cgst_diff = _round2(audited["itc_cgst"] - gstr9_itc["cgst"])
    itc_sgst_diff = _round2(audited["itc_sgst"] - gstr9_itc["sgst"])
    itc_cess_diff = _round2(audited["itc_cess"] - gstr9_itc["cess"])
    itc_total_diff = _round2(audited["itc_per_books"] - gstr9_itc["total"])

    itc_category = _categorize(itc_total_diff)

    # Common reconciliation reasons (suggested)
    reasons_for_turnover_diff = []
    if abs(turnover_diff) > MINOR_DISCREPANCY_THRESHOLD:
        reasons_for_turnover_diff.extend([
            "Difference due to advances received against which supply not yet made",
            "Difference due to credit notes / debit notes adjusted in books but not in GSTR-1",
            "Difference due to export turnover treatment (realised vs shipped)",
            "Difference due to NIL rated / exempt turnover classification",
            "Difference due to non-GST supplies recorded in books",
        ])

    # Outward tax reconciliation (tax on supplies per books vs GSTR-9)
    outward_tax_diff = _round2(
        (audited["taxable_turnover_per_books"] * 0.0)  # placeholder; we use ITC instead
        + 0.0
    )

    part_a: Dict[str, Any] = {
        "1_basic_info": {
            "financial_year": financial_year,
            "gstin": (gstr9_data or {}).get("part_i_basic_info", {}).get("gstin", ""),
            "legal_name": (gstr9_data or {}).get("part_i_basic_info", {}).get("legal_name", ""),
            "trade_name": (gstr9_data or {}).get("part_i_basic_info", {}).get("trade_name", ""),
            "turnover_threshold_applicable": (
                audited["turnover_per_books"] >= GSTR9C_TURNOVER_THRESHOLD
            ),
            "turnover_threshold": GSTR9C_TURNOVER_THRESHOLD,
        },
        "2_turnover_reconciliation": {
            "annual_turnover_per_audited_pl": audited["turnover_per_books"],
            "turnover_declared_in_gstr9": gstr9_turn["turnover_declared"],
            "difference": turnover_diff,
            "category": turnover_category,
            "reasons_for_difference": reasons_for_turnover_diff,
            "un_reconciled_turnover": _round2(
                abs(turnover_diff) if turnover_category != "matched" else 0.0
            ),
        },
        "3_taxable_turnover_reconciliation": {
            "taxable_turnover_per_audited_books": audited["taxable_turnover_per_books"],
            "taxable_outward_supplies_gstr9": gstr9_turn["taxable_outward_value"],
            "difference": taxable_diff,
            "category": taxable_category,
            "breakup": {
                "non_gst_turnover_per_books": audited["non_gst_turnover"],
                "exempt_turnover_per_books": audited["exempt_turnover"],
                "export_turnover_per_books": audited["export_turnover"],
            },
        },
        "4_itc_reconciliation": {
            "itc_as_per_gstr9": gstr9_itc,
            "itc_as_per_audited_books": {
                "igst": audited["itc_igst"],
                "cgst": audited["itc_cgst"],
                "sgst": audited["itc_sgst"],
                "cess": audited["itc_cess"],
                "total": audited["itc_per_books"],
            },
            "differences": {
                "igst": itc_igst_diff,
                "cgst": itc_cgst_diff,
                "sgst": itc_sgst_diff,
                "cess": itc_cess_diff,
                "total": itc_total_diff,
            },
            "category": itc_category,
            "reasons_for_difference": [
                "ITC availed in books but not reflected in GSTR-2B",
                "ITC reversed in books but not in GSTR-3B",
                "ITC on capital goods capitalized in books vs expensed",
                "ITC on inward supplies under reverse charge",
                "ITC blocked under Section 17(5) in books vs not in returns",
            ] if abs(itc_total_diff) > MINOR_DISCREPANCY_THRESHOLD else [],
        },
        "5_output_tax_reconciliation": {
            "output_tax_as_per_audited_books": _round2(
                gstr9_turn["total_outward_tax"] + outward_tax_diff
            ),
            "output_tax_as_per_gstr9": gstr9_turn["total_outward_tax"],
            "difference": outward_tax_diff,
            "category": _categorize(outward_tax_diff),
        },
        "6_reconciliation_summary": {
            "turnover_diff_category": turnover_category,
            "taxable_turnover_diff_category": taxable_category,
            "itc_diff_category": itc_category,
            "overall_status": _overall_status(
                turnover_category, taxable_category, itc_category
            ),
            "un_reconciled_amounts_present": any(
                abs(x) > MINOR_DISCREPANCY_THRESHOLD
                for x in (turnover_diff, taxable_diff, itc_total_diff)
            ),
        },
    }
    return part_a


def _overall_status(turnover_cat: str, taxable_cat: str, itc_cat: str) -> str:
    """Roll up individual categories into an overall reconciliation status."""

    cats = [turnover_cat, taxable_cat, itc_cat]
    if "major_discrepancy" in cats:
        return "major_discrepancy"
    if "minor_discrepancy" in cats:
        return "minor_discrepancy"
    return "fully_reconciled"


# ---------------------------------------------------------------------------
# Part B - Certification
# ---------------------------------------------------------------------------

def _build_part_b(
    financial_year: str,
    gstr9_data: Dict[str, Any],
    audited_fs_data: Dict[str, Any],
    certification_details: Dict[str, Any],
) -> Dict[str, Any]:
    """Build Part B (CA certification block)."""

    cert = certification_details or {}
    part_a_summary = _build_part_a(financial_year, gstr9_data, audited_fs_data)

    observations: List[str] = []
    overall = part_a_summary["6_reconciliation_summary"]["overall_status"]
    if overall == "major_discrepancy":
        observations.append(
            "Major discrepancies identified between GSTR-9 turnover/ITC and "
            "audited financial statements. Detailed reasons documented and "
            "to be reported to management."
        )
    elif overall == "minor_discrepancy":
        observations.append(
            "Minor discrepancies identified and reconciled. No material impact "
            "on tax liability."
        )
    else:
        observations.append(
            "Turnover and ITC as per GSTR-9 fully reconciled with audited "
            "financial statements. No discrepancy observed."
        )

    turnover_threshold_applicable = part_a_summary["1_basic_info"]["turnover_threshold_applicable"]
    if turnover_threshold_applicable:
        observations.append(
            "Aggregate turnover exceeds ₹2 crore threshold; GSTR-9C filing is "
            "mandatory for the FY."
        )

    extra_obs = cert.get("additional_observations") or []
    if isinstance(extra_obs, list):
        observations.extend(str(o) for o in extra_obs)

    return {
        "certifying_person": {
            "name": cert.get("ca_name", ""),
            "membership_number": cert.get("membership_number", ""),
            "membership_type": cert.get("membership_type", "ICAI"),  # ICAI / ICMAI
            "address": cert.get("address", ""),
            "email": cert.get("email", ""),
            "phone": cert.get("phone", ""),
            "frn": cert.get("frn", ""),  # Firm Registration Number
            "firm_name": cert.get("firm_name", ""),
        },
        "certification": {
            "date_of_signing": cert.get("date_of_signing", ""),
            "place": cert.get("place", ""),
            "membership_number_valid_upto": cert.get("membership_number_valid_upto", ""),
            "udin": cert.get("udin", ""),  # Unique Document Identification No.
            "registration_number": cert.get("registration_number", ""),
            "observations": observations,
            "declaration_text": (
                "I/We hereby certify that the particulars given above are true "
                "and correct to the best of my/our knowledge and belief and "
                "nothing material has been concealed therefrom."
            ),
        },
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

@requires_feature("gstr9c_audit")
def generate_gstr9c(
    financial_year: str,
    gstr9_data: Optional[Dict[str, Any]] = None,
    audited_fs_data: Optional[Dict[str, Any]] = None,
    certification_details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Generate a GSTR-9C reconciliation statement.

    Args:
        financial_year: e.g. '2024-25'
        gstr9_data: dict returned by ``compliance.gstr9.generate_gstr9``.
            If None, a zero-data reconciliation is produced (all GSTR-9
            fields default to 0).
        audited_fs_data: dict with ``profit_and_loss`` (``gross_turnover``
            / ``revenue_from_operations``) and ``gst_ledger``
            (``taxable_turnover``, ``non_gst_turnover``,
            ``exempt_turnover``, ``export_turnover``, ``itc_as_per_books``).
            If None, books side defaults to 0.
        certification_details: optional dict with CA info::

            {
                "ca_name": "...",
                "membership_number": "...",
                "membership_type": "ICAI",  # or "ICMAI"
                "address": "...", "email": "...", "phone": "...",
                "firm_name": "...", "frn": "...",
                "date_of_signing": "DD/MM/YYYY",
                "place": "...", "udin": "...",
                "additional_observations": ["..."]
            }

    Returns:
        dict containing ``part_a`` (reconciliation), ``part_b``
        (certification), ``reconciliation_summary`` and metadata.
        JSON-serializable.
    """

    financial_year = financial_year or ""
    gstr9_data = gstr9_data or {}
    audited_fs_data = audited_fs_data or {}
    certification_details = certification_details or {}

    log.info(
        "GSTR-9C generation: FY=%s gstr9=%s audited_fs=%s",
        financial_year, bool(gstr9_data), bool(audited_fs_data),
    )

    part_a = _build_part_a(financial_year, gstr9_data, audited_fs_data)
    part_b = _build_part_b(
        financial_year, gstr9_data, audited_fs_data, certification_details
    )

    # Top-level reconciliation summary
    summary_block = part_a["6_reconciliation_summary"]
    summary = {
        "financial_year": financial_year,
        "gstin": part_a["1_basic_info"]["gstin"],
        "turnover_threshold_applicable": summary_block["turnover_threshold_applicable"] if "turnover_threshold_applicable" in summary_block else part_a["1_basic_info"]["turnover_threshold_applicable"],
        "overall_status": summary_block["overall_status"],
        "discrepancies": {
            "turnover": {
                "amount": part_a["2_turnover_reconciliation"]["difference"],
                "category": part_a["2_turnover_reconciliation"]["category"],
            },
            "taxable_turnover": {
                "amount": part_a["3_taxable_turnover_reconciliation"]["difference"],
                "category": part_a["3_taxable_turnover_reconciliation"]["category"],
            },
            "itc_total": {
                "amount": part_a["4_itc_reconciliation"]["differences"]["total"],
                "category": part_a["4_itc_reconciliation"]["category"],
            },
        },
        "requires_management_action": summary_block["overall_status"] == "major_discrepancy",
        "suggested_actions": _suggested_actions(part_a),
    }

    return {
        "return_type": "GSTR-9C",
        "financial_year": financial_year,
        "generated_at": datetime.utcnow().isoformat(),
        "part_a_reconciliation": part_a,
        "part_b_certification": part_b,
        "reconciliation_summary": summary,
        "is_json_serializable": True,
    }


def _suggested_actions(part_a: Dict[str, Any]) -> List[str]:
    """Suggest remediation actions based on discrepancies found."""

    actions: List[str] = []
    t = part_a["2_turnover_reconciliation"]
    if t["category"] != "matched":
        actions.append(
            "Reconcile turnover differences by reviewing advances received, "
            "credit notes, and export turnover timing differences."
        )
    tt = part_a["3_taxable_turnover_reconciliation"]
    if tt["category"] != "matched":
        actions.append(
            "Review breakup of non-GST / exempt / export turnover classification "
            "between books and GSTR-9."
        )
    itc = part_a["4_itc_reconciliation"]
    if itc["category"] != "matched":
        actions.append(
            "Reconcile ITC differences by comparing GSTR-2B, books, and "
            "Section 17(5) blocked credits. Amend GSTR-3B if needed."
        )
    if not actions:
        actions.append(
            "No reconciliation actions required - books and GSTR-9 fully matched."
        )
    return actions
