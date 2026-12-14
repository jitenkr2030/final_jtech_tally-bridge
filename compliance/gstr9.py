"""
JTech Tally Bridge - GSTR-9 annual return generator

Builds a complete GSTR-9 annual return by aggregating monthly GSTR-1 and
GSTR-3B figures for the financial year. The output follows the official CBIC
GSTR-9 structure (Parts I-VI, Sections 4-13) and is JSON-serializable for
downstream Excel export or JSON upload to the GST portal.

Tier: Enterprise
Feature flag: gstr9_annual
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MONTHS_IN_FY: List[str] = [
    "April", "May", "June", "July", "August", "September",
    "October", "November", "December", "January", "February", "March",
]

DEFAULT_GST_RATES: List[float] = [0.0, 0.25, 3.0, 5.0, 12.0, 18.0, 28.0]


def _safe_float(value: Any) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _round2(value: float) -> float:
    return round(value, 2)


def _empty_outward_supplies() -> Dict[str, Any]:
    """Section 4 (annual outward supplies) empty template."""

    return {
        "4A_b2b_supplies": {"taxable_value": 0.0, "integrated_tax": 0.0,
                            "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0},
        "4B_b2c_large_supplies": {"taxable_value": 0.0, "integrated_tax": 0.0,
                                  "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0},
        "4C_exports": {"taxable_value": 0.0, "integrated_tax": 0.0,
                       "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0},
        "4D_nil_rated_exempt_non_gst": {"taxable_value": 0.0,
                                        "integrated_tax": 0.0,
                                        "central_tax": 0.0,
                                        "state_tax": 0.0,
                                        "cess": 0.0},
        "4E_non_gst_supplies": {"taxable_value": 0.0},
        "4F_total_outward_supplies": {"taxable_value": 0.0,
                                      "integrated_tax": 0.0,
                                      "central_tax": 0.0,
                                      "state_tax": 0.0,
                                      "cess": 0.0},
    }


def _empty_inward_supplies() -> Dict[str, Any]:
    """Section 5 (annual inward supplies) empty template."""

    return {
        "5A_itc_availed": {"taxable_value": 0.0, "integrated_tax": 0.0,
                           "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0},
        "5B_itc_reversed": {"integrated_tax": 0.0, "central_tax": 0.0,
                            "state_tax": 0.0, "cess": 0.0},
        "5C_total_inward_supplies": {"taxable_value": 0.0,
                                     "integrated_tax": 0.0,
                                     "central_tax": 0.0,
                                     "state_tax": 0.0,
                                     "cess": 0.0},
    }


def _empty_itc_details() -> Dict[str, Any]:
    """Section 6 (ITC details) empty template."""

    return {
        "6A_itc_as_per_gstr3b": {"integrated_tax": 0.0, "central_tax": 0.0,
                                 "state_tax": 0.0, "cess": 0.0},
        "6B_itc_availed": {"integrated_tax": 0.0, "central_tax": 0.0,
                           "state_tax": 0.0, "cess": 0.0},
        "6C_itc_reversed": {"integrated_tax": 0.0, "central_tax": 0.0,
                            "state_tax": 0.0, "cess": 0.0},
        "6D_itc_closing_balance": {"integrated_tax": 0.0, "central_tax": 0.0,
                                   "state_tax": 0.0, "cess": 0.0},
        "6D_breakup": {
            "inputs": {"integrated_tax": 0.0, "central_tax": 0.0,
                       "state_tax": 0.0, "cess": 0.0},
            "capital_goods": {"integrated_tax": 0.0, "central_tax": 0.0,
                              "state_tax": 0.0, "cess": 0.0},
            "input_services": {"integrated_tax": 0.0, "central_tax": 0.0,
                               "state_tax": 0.0, "cess": 0.0},
        },
    }


def _empty_tax_paid() -> Dict[str, Any]:
    """Section 7 (tax paid) empty template."""

    return {
        "7A_output_tax": {"integrated_tax": 0.0, "central_tax": 0.0,
                          "state_tax": 0.0, "cess": 0.0},
        "7B_tax_paid": {"integrated_tax": 0.0, "central_tax": 0.0,
                        "state_tax": 0.0, "cess": 0.0},
        "7C_late_fee_paid": {"integrated_tax": 0.0, "central_tax": 0.0,
                             "state_tax": 0.0, "cess": 0.0},
        "7_tax_short_paid": {"integrated_tax": 0.0, "central_tax": 0.0,
                             "state_tax": 0.0, "cess": 0.0},
    }


def _empty_other_sections() -> Dict[str, Any]:
    """Sections 8-13 empty templates."""

    return {
        "section_8_interest_late_fee": {
            "8A_interest_paid": 0.0,
            "8B_late_fee_paid": 0.0,
        },
        "section_9_refunds_claimed": {
            "9A_refund_claimed_from_cash_ledger": 0.0,
            "9B_refund_received": 0.0,
            "9C_refund_pending": 0.0,
        },
        "section_10_hsn_outward": {
            "10_hsn_summary": [],
            "10_total_taxable_value": 0.0,
            "10_total_tax": 0.0,
        },
        "section_11_hsn_inward": {
            "11_hsn_summary": [],
            "11_total_taxable_value": 0.0,
            "11_total_tax": 0.0,
        },
        "section_12_demand_refund_adjustments": {
            "12A_demand_created": 0.0,
            "12B_demand_reduced": 0.0,
            "12C_refund_adjusted": 0.0,
        },
        "section_13_other_adjustments": {
            "13A_itc_reclaimed": 0.0,
            "13B_refund_reversed": 0.0,
            "13C_other_adjustments": 0.0,
        },
    }


def _empty_template(financial_year: str, gstin: str = "") -> Dict[str, Any]:
    """Return an empty GSTR-9 template with all sections zeroed."""

    return {
        "part_i_basic_info": {
            "gstin": gstin,
            "legal_name": "",
            "trade_name": "",
            "financial_year": financial_year,
            "constitution": "",
            "category_of_taxpayer": "Regular",
            "gstin_of_e_commerce_operator": "",
            "return_type": "GSTR-9",
            "date_of_filing": "",
            "gross_turnover": 0.0,
        },
        "part_ii_section_4_outward_supplies": _empty_outward_supplies(),
        "part_ii_section_5_inward_supplies": _empty_inward_supplies(),
        "part_iii_section_6_itc": _empty_itc_details(),
        "part_iii_section_7_tax_paid": _empty_tax_paid(),
        "part_iv_section_8_interest_late_fee": {
            "8A_interest_paid": 0.0,
            "8B_late_fee_paid": 0.0,
        },
        "part_iv_section_9_refunds": {
            "9A_refund_claimed_from_cash_ledger": 0.0,
            "9B_refund_received": 0.0,
            "9C_refund_pending": 0.0,
        },
        "part_v_section_10_hsn_outward": {
            "10_hsn_summary": [],
            "10_total_taxable_value": 0.0,
            "10_total_tax": 0.0,
        },
        "part_v_section_11_hsn_inward": {
            "11_hsn_summary": [],
            "11_total_taxable_value": 0.0,
            "11_total_tax": 0.0,
        },
        "part_vi_section_12_demand_refund_adjustments": {
            "12A_demand_created": 0.0,
            "12B_demand_reduced": 0.0,
            "12C_refund_adjusted": 0.0,
        },
        "part_vi_section_13_other_adjustments": {
            "13A_itc_reclaimed": 0.0,
            "13B_refund_reversed": 0.0,
            "13C_other_adjustments": 0.0,
        },
        "monthly_breakup": [],
        "reconciliation_flags": {
            "gstr1_vs_gstr9_outward_diff": 0.0,
            "gstr1_vs_gstr9_itc_diff": 0.0,
            "gstr3b_vs_gstr9_tax_paid_diff": 0.0,
            "flags": [],
        },
        "generated_at": datetime.utcnow().isoformat(),
        "is_template": True,
    }


# ---------------------------------------------------------------------------
# Aggregation helpers
# ---------------------------------------------------------------------------

def _agg_tax_block(block: Dict[str, float], src: Dict[str, Any], keys: Dict[str, str]) -> None:
    """Accumulate tax components (taxable_value, igst, cgst, sgst, cess)."""

    block["taxable_value"] = _round2(block["taxable_value"] + _safe_float(src.get(keys["taxable_value"])))
    block["integrated_tax"] = _round2(block["integrated_tax"] + _safe_float(src.get(keys["integrated_tax"])))
    block["central_tax"] = _round2(block["central_tax"] + _safe_float(src.get(keys["central_tax"])))
    block["state_tax"] = _round2(block["state_tax"] + _safe_float(src.get(keys["state_tax"])))
    block["cess"] = _round2(block["cess"] + _safe_float(src.get(keys["cess"])))


def _agg_tax_only(block: Dict[str, float], src: Dict[str, Any], keys: Dict[str, str]) -> None:
    """Accumulate only tax (no taxable_value)."""

    block["integrated_tax"] = _round2(block["integrated_tax"] + _safe_float(src.get(keys["integrated_tax"])))
    block["central_tax"] = _round2(block["central_tax"] + _safe_float(src.get(keys["central_tax"])))
    block["state_tax"] = _round2(block["state_tax"] + _safe_float(src.get(keys["state_tax"])))
    block["cess"] = _round2(block["cess"] + _safe_float(src.get(keys["cess"])))


def _aggregate_outward(monthly: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Section 4 from monthly GSTR-1 + GSTR-3B figures."""

    outward = _empty_outward_supplies()
    gstr1_annual_outward = {"taxable_value": 0.0, "integrated_tax": 0.0,
                            "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0}

    for m in monthly:
        gstr1 = m.get("gstr1") or {}
        gstr3b = m.get("gstr3b") or {}

        # 4A: B2B (from GSTR-1 b2b)
        b2b = gstr1.get("b2b") or {}
        _agg_tax_block(outward["4A_b2b_supplies"], b2b, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

        # 4B: B2C Large (from GSTR-1 b2cl)
        b2cl = gstr1.get("b2cl") or {}
        _agg_tax_block(outward["4B_b2c_large_supplies"], b2cl, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

        # 4C: Exports (from GSTR-1 export)
        exp = gstr1.get("export") or {}
        _agg_tax_block(outward["4C_exports"], exp, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

        # 4D: NIL rated / exempt (from GSTR-1 nil or GSTR-3B nil_supplies)
        nil_block = gstr1.get("nil") or {}
        if not nil_block:
            nil_block = gstr3b.get("nil_rated_exempt_non_gst") or {}
        _agg_tax_block(outward["4D_nil_rated_exempt_non_gst"], nil_block, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

        # 4E: Non-GST supplies
        non_gst = gstr3b.get("non_gst_supplies") or {}
        outward["4E_non_gst_supplies"]["taxable_value"] = _round2(
            outward["4E_non_gst_supplies"]["taxable_value"]
            + _safe_float(non_gst.get("taxable_value"))
        )

        # Build GSTR-1 annual for delta
        _agg_tax_block(gstr1_annual_outward, gstr1.get("total_outward") or {}, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

    # 4F: Total outward supplies = 4A + 4B + 4C + 4D taxable_value only (tax not
    # levied on NIL rated, but we still report totals)
    total = outward["4F_total_outward_supplies"]
    for key in ("4A_b2b_supplies", "4B_b2c_large_supplies",
                "4C_exports", "4D_nil_rated_exempt_non_gst"):
        block = outward[key]
        total["taxable_value"] = _round2(total["taxable_value"] + block["taxable_value"])
        total["integrated_tax"] = _round2(total["integrated_tax"] + block["integrated_tax"])
        total["central_tax"] = _round2(total["central_tax"] + block["central_tax"])
        total["state_tax"] = _round2(total["state_tax"] + block["state_tax"])
        total["cess"] = _round2(total["cess"] + block["cess"])
    # Add non-GST taxable value to total (no tax components)
    total["taxable_value"] = _round2(total["taxable_value"] + outward["4E_non_gst_supplies"]["taxable_value"])

    outward["_gstr1_annual_total"] = gstr1_annual_outward
    return outward


def _aggregate_inward(monthly: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Section 5 from monthly GSTR-3B inward + GSTR-2B reversed."""

    inward = _empty_inward_supplies()

    for m in monthly:
        gstr3b = m.get("gstr3b") or {}
        itc_availed = gstr3b.get("inward_supplies_itc_availed") or {}
        _agg_tax_block(inward["5A_itc_availed"], itc_availed, {
            "taxable_value": "taxable_value",
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        reversed_block = gstr3b.get("itc_reversed") or {}
        _agg_tax_only(inward["5B_itc_reversed"], reversed_block, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

    total = inward["5C_total_inward_supplies"]
    total["taxable_value"] = _round2(inward["5A_itc_availed"]["taxable_value"])
    total["integrated_tax"] = _round2(inward["5A_itc_availed"]["integrated_tax"])
    total["central_tax"] = _round2(inward["5A_itc_availed"]["central_tax"])
    total["state_tax"] = _round2(inward["5A_itc_availed"]["state_tax"])
    total["cess"] = _round2(inward["5A_itc_availed"]["cess"])

    return inward


def _aggregate_itc(monthly: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Section 6 (ITC details) from GSTR-3B."""

    itc = _empty_itc_details()
    for m in monthly:
        gstr3b = m.get("gstr3b") or {}
        itc_avail_block = gstr3b.get("itc_availed") or {}
        _agg_tax_only(itc["6A_itc_as_per_gstr3b"], itc_avail_block, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        _agg_tax_only(itc["6B_itc_availed"], itc_avail_block, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        itc_rev_block = gstr3b.get("itc_reversed") or {}
        _agg_tax_only(itc["6C_itc_reversed"], itc_rev_block, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

        # Breakup (inputs / capital_goods / input_services)
        for cat in ("inputs", "capital_goods", "input_services"):
            src = gstr3b.get(f"itc_{cat}") or {}
            dst = itc["6D_breakup"][cat]
            _agg_tax_only(dst, src, {
                "integrated_tax": "igst",
                "central_tax": "cgst",
                "state_tax": "sgst",
                "cess": "cess",
            })

    # 6D = 6A + 6B - 6C (opening + availed - reversed). Without opening balance
    # from previous FY, closing = 6B - 6C (availed less reversed).
    closing = itc["6D_itc_closing_balance"]
    for tax in ("integrated_tax", "central_tax", "state_tax", "cess"):
        closing[tax] = _round2(itc["6B_itc_availed"][tax] - itc["6C_itc_reversed"][tax])
    return itc


def _aggregate_tax_paid(monthly: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Section 7 (tax paid) from GSTR-3B."""

    paid = _empty_tax_paid()
    gstr3b_annual_paid = {"integrated_tax": 0.0, "central_tax": 0.0,
                          "state_tax": 0.0, "cess": 0.0}
    for m in monthly:
        gstr3b = m.get("gstr3b") or {}
        output_tax = gstr3b.get("output_tax") or {}
        tax_paid = gstr3b.get("tax_paid") or {}
        late_fee = gstr3b.get("late_fee_paid") or {}
        _agg_tax_only(paid["7A_output_tax"], output_tax, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        _agg_tax_only(paid["7B_tax_paid"], tax_paid, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        _agg_tax_only(paid["7C_late_fee_paid"], late_fee, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })
        # Annual GSTR-3B total (for delta)
        _agg_tax_only(gstr3b_annual_paid, tax_paid, {
            "integrated_tax": "igst",
            "central_tax": "cgst",
            "state_tax": "sgst",
            "cess": "cess",
        })

    short = paid["7_tax_short_paid"]
    for tax in ("integrated_tax", "central_tax", "state_tax", "cess"):
        short[tax] = _round2(paid["7A_output_tax"][tax] - paid["7B_tax_paid"][tax])

    paid["_gstr3b_annual_paid"] = gstr3b_annual_paid
    return paid


def _aggregate_hsn(monthly: List[Dict[str, Any]], outward: bool) -> Dict[str, Any]:
    """Aggregate HSN summary across the FY (Section 10 / 11)."""

    key = "hsn_outward" if outward else "hsn_inward"
    hsn_map: Dict[str, Dict[str, Any]] = {}
    total_taxable = 0.0
    total_tax = 0.0

    for m in monthly:
        gstr1 = m.get("gstr1") or {}
        items = gstr1.get(key) or m.get(key) or []
        for row in items or []:
            hsn = str(row.get("hsn_code") or row.get("hsn") or "").strip()
            if not hsn:
                continue
            desc = str(row.get("description") or "").strip()
            uqc = str(row.get("uqc") or row.get("unit") or "OTH").strip()
            qty = _safe_float(row.get("quantity") or row.get("qty"))
            taxable = _safe_float(row.get("taxable_value"))
            igst = _safe_float(row.get("igst") or row.get("integrated_tax"))
            cgst = _safe_float(row.get("cgst") or row.get("central_tax"))
            sgst = _safe_float(row.get("sgst") or row.get("state_tax"))
            cess = _safe_float(row.get("cess"))
            tax = _round2(igst + cgst + sgst + cess)

            if hsn not in hsn_map:
                hsn_map[hsn] = {
                    "hsn_code": hsn,
                    "description": desc,
                    "uqc": uqc,
                    "total_quantity": 0.0,
                    "total_taxable_value": 0.0,
                    "integrated_tax": 0.0,
                    "central_tax": 0.0,
                    "state_tax": 0.0,
                    "cess": 0.0,
                    "total_tax": 0.0,
                }
            entry = hsn_map[hsn]
            entry["total_quantity"] = _round2(entry["total_quantity"] + qty)
            entry["total_taxable_value"] = _round2(entry["total_taxable_value"] + taxable)
            entry["integrated_tax"] = _round2(entry["integrated_tax"] + igst)
            entry["central_tax"] = _round2(entry["central_tax"] + cgst)
            entry["state_tax"] = _round2(entry["state_tax"] + sgst)
            entry["cess"] = _round2(entry["cess"] + cess)
            entry["total_tax"] = _round2(entry["total_tax"] + tax)
            total_taxable = _round2(total_taxable + taxable)
            total_tax = _round2(total_tax + tax)

    return {
        "hsn_summary": sorted(hsn_map.values(), key=lambda x: x["hsn_code"]),
        "total_taxable_value": total_taxable,
        "total_tax": total_tax,
    }


def _aggregate_other_sections(monthly: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate Sections 8-13."""

    out = _empty_other_sections()
    for m in monthly:
        gstr3b = m.get("gstr3b") or {}
        misc = m.get("misc") or {}
        out["section_8_interest_late_fee"]["8A_interest_paid"] = _round2(
            out["section_8_interest_late_fee"]["8A_interest_paid"]
            + _safe_float(gstr3b.get("interest_paid"))
        )
        out["section_8_interest_late_fee"]["8B_late_fee_paid"] = _round2(
            out["section_8_interest_late_fee"]["8B_late_fee_paid"]
            + _safe_float(gstr3b.get("late_fee_paid_amount"))
        )
        refunds = misc.get("refunds") or {}
        out["section_9_refunds_claimed"]["9A_refund_claimed_from_cash_ledger"] = _round2(
            out["section_9_refunds_claimed"]["9A_refund_claimed_from_cash_ledger"]
            + _safe_float(refunds.get("claimed_from_cash_ledger"))
        )
        out["section_9_refunds_claimed"]["9B_refund_received"] = _round2(
            out["section_9_refunds_claimed"]["9B_refund_received"]
            + _safe_float(refunds.get("received"))
        )
        out["section_9_refunds_claimed"]["9C_refund_pending"] = _round2(
            out["section_9_refunds_claimed"]["9C_refund_pending"]
            + _safe_float(refunds.get("pending"))
        )
        demand = misc.get("demand") or {}
        out["section_12_demand_refund_adjustments"]["12A_demand_created"] = _round2(
            out["section_12_demand_refund_adjustments"]["12A_demand_created"]
            + _safe_float(demand.get("created"))
        )
        out["section_12_demand_refund_adjustments"]["12B_demand_reduced"] = _round2(
            out["section_12_demand_refund_adjustments"]["12B_demand_reduced"]
            + _safe_float(demand.get("reduced"))
        )
        out["section_12_demand_refund_adjustments"]["12C_refund_adjusted"] = _round2(
            out["section_12_demand_refund_adjustments"]["12C_refund_adjusted"]
            + _safe_float(demand.get("refund_adjusted"))
        )
        other_adj = misc.get("other_adjustments") or {}
        out["section_13_other_adjustments"]["13A_itc_reclaimed"] = _round2(
            out["section_13_other_adjustments"]["13A_itc_reclaimed"]
            + _safe_float(other_adj.get("itc_reclaimed"))
        )
        out["section_13_other_adjustments"]["13B_refund_reversed"] = _round2(
            out["section_13_other_adjustments"]["13B_refund_reversed"]
            + _safe_float(other_adj.get("refund_reversed"))
        )
        out["section_13_other_adjustments"]["13C_other_adjustments"] = _round2(
            out["section_13_other_adjustments"]["13C_other_adjustments"]
            + _safe_float(other_adj.get("other"))
        )
    return out


def _compute_reconciliation_flags(
    outward: Dict[str, Any],
    itc: Dict[str, Any],
    tax_paid: Dict[str, Any],
    monthly: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute deltas between GSTR-1 annual vs GSTR-9 totals and GSTR-3B vs GSTR-9."""

    gstr1_total = outward.get("_gstr1_annual_total") or {
        "taxable_value": 0.0, "integrated_tax": 0.0,
        "central_tax": 0.0, "state_tax": 0.0, "cess": 0.0,
    }
    gstr9_total = outward["4F_total_outward_supplies"]

    outward_diff = {
        "taxable_value": _round2(gstr1_total["taxable_value"] - gstr9_total["taxable_value"]),
        "integrated_tax": _round2(gstr1_total["integrated_tax"] - gstr9_total["integrated_tax"]),
        "central_tax": _round2(gstr1_total["central_tax"] - gstr9_total["central_tax"]),
        "state_tax": _round2(gstr1_total["state_tax"] - gstr9_total["state_tax"]),
        "cess": _round2(gstr1_total["cess"] - gstr9_total["cess"]),
    }

    gstr3b_itc = {"integrated_tax": 0.0, "central_tax": 0.0,
                  "state_tax": 0.0, "cess": 0.0}
    gstr3b_paid = tax_paid.get("_gstr3b_annual_paid") or {
        "integrated_tax": 0.0, "central_tax": 0.0,
        "state_tax": 0.0, "cess": 0.0,
    }
    for m in monthly:
        g3b = (m.get("gstr3b") or {})
        avail = g3b.get("itc_availed") or {}
        gstr3b_itc["integrated_tax"] = _round2(
            gstr3b_itc["integrated_tax"] + _safe_float(avail.get("igst"))
        )
        gstr3b_itc["central_tax"] = _round2(
            gstr3b_itc["central_tax"] + _safe_float(avail.get("cgst"))
        )
        gstr3b_itc["state_tax"] = _round2(
            gstr3b_itc["state_tax"] + _safe_float(avail.get("sgst"))
        )
        gstr3b_itc["cess"] = _round2(
            gstr3b_itc["cess"] + _safe_float(avail.get("cess"))
        )

    itc_diff = {
        "integrated_tax": _round2(gstr3b_itc["integrated_tax"] - itc["6A_itc_as_per_gstr3b"]["integrated_tax"]),
        "central_tax": _round2(gstr3b_itc["central_tax"] - itc["6A_itc_as_per_gstr3b"]["central_tax"]),
        "state_tax": _round2(gstr3b_itc["state_tax"] - itc["6A_itc_as_per_gstr3b"]["state_tax"]),
        "cess": _round2(gstr3b_itc["cess"] - itc["6A_itc_as_per_gstr3b"]["cess"]),
    }

    tax_paid_diff = {
        "integrated_tax": _round2(gstr3b_paid["integrated_tax"] - tax_paid["7B_tax_paid"]["integrated_tax"]),
        "central_tax": _round2(gstr3b_paid["central_tax"] - tax_paid["7B_tax_paid"]["central_tax"]),
        "state_tax": _round2(gstr3b_paid["state_tax"] - tax_paid["7B_tax_paid"]["state_tax"]),
        "cess": _round2(gstr3b_paid["cess"] - tax_paid["7B_tax_paid"]["cess"]),
    }

    flags: List[str] = []
    if abs(outward_diff["taxable_value"]) > 1:
        flags.append(
            f"GSTR-1 vs GSTR-9 outward taxable value mismatch: "
            f"₹{outward_diff['taxable_value']:.2f}"
        )
    if abs(itc_diff["integrated_tax"] + itc_diff["central_tax"]
           + itc_diff["state_tax"] + itc_diff["cess"]) > 1:
        flags.append("GSTR-3B ITC vs GSTR-9 ITC mismatch detected")
    if abs(tax_paid_diff["integrated_tax"] + tax_paid_diff["central_tax"]
           + tax_paid_diff["state_tax"] + tax_paid_diff["cess"]) > 1:
        flags.append("GSTR-3B tax paid vs GSTR-9 tax paid mismatch detected")

    return {
        "gstr1_vs_gstr9_outward_diff": outward_diff,
        "gstr3b_vs_gstr9_itc_diff": itc_diff,
        "gstr3b_vs_gstr9_tax_paid_diff": tax_paid_diff,
        "flags": flags,
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

@requires_feature("gstr9_annual")
def generate_gstr9(
    financial_year: str,
    monthly_data: Optional[List[Dict[str, Any]]] = None,
    gstin: str = "",
    legal_name: str = "",
    trade_name: str = "",
    constitution: str = "",
    taxpayer_category: str = "Regular",
) -> Dict[str, Any]:
    """
    Generate GSTR-9 annual return for the financial year.

    Args:
        financial_year: e.g. '2024-25'
        monthly_data: list of 12 dicts (one per month Apr-Mar), each with
            ``month`` and sub-dicts ``gstr1`` and ``gstr3b``. Missing months
            are treated as zero.
        gstin: taxpayer GSTIN (15 chars).
        legal_name: legal name as per GST registration.
        trade_name: trade name as per GST registration.
        constitution: Constitution of taxpayer (e.g. 'Private Limited Company').
        taxpayer_category: 'Regular' / 'Composition' / 'Non-Resident Taxable
            Person' etc.

    Returns:
        dict containing all GSTR-9 sections (Parts I-VI, Sections 4-13),
        monthly_breakup, reconciliation_flags. JSON-serializable.
    """

    financial_year = financial_year or ""

    if monthly_data is None:
        log.info("GSTR-9 for FY %s - no monthly_data supplied, returning empty template.", financial_year)
        template = _empty_template(financial_year, gstin)
        template["part_i_basic_info"].update({
            "legal_name": legal_name,
            "trade_name": trade_name,
            "constitution": constitution,
            "category_of_taxpayer": taxpayer_category or "Regular",
        })
        return template

    monthly: List[Dict[str, Any]] = list(monthly_data)

    log.info(
        "GSTR-9 generation: FY=%s months=%d gstin=%s",
        financial_year, len(monthly), gstin,
    )

    # Pad / trim to 12 entries
    if len(monthly) < 12:
        for i in range(len(monthly), 12):
            monthly.append({
                "month": MONTHS_IN_FY[i],
                "gstr1": {},
                "gstr3b": {},
            })
    elif len(monthly) > 12:
        monthly = monthly[:12]

    # Stamp month names if missing
    for i, m in enumerate(monthly):
        m.setdefault("month", MONTHS_IN_FY[i])

    outward = _aggregate_outward(monthly)
    inward = _aggregate_inward(monthly)
    itc = _aggregate_itc(monthly)
    tax_paid = _aggregate_tax_paid(monthly)
    hsn_outward = _aggregate_hsn(monthly, outward=True)
    hsn_inward = _aggregate_hsn(monthly, outward=False)
    other = _aggregate_other_sections(monthly)

    recon_flags = _compute_reconciliation_flags(outward, itc, tax_paid, monthly)

    gross_turnover = _round2(
        outward["4F_total_outward_supplies"]["taxable_value"]
        + outward["4D_nil_rated_exempt_non_gst"]["taxable_value"]
        + outward["4E_non_gst_supplies"]["taxable_value"]
    )

    result = {
        "part_i_basic_info": {
            "gstin": gstin,
            "legal_name": legal_name,
            "trade_name": trade_name,
            "financial_year": financial_year,
            "constitution": constitution,
            "category_of_taxpayer": taxpayer_category or "Regular",
            "gstin_of_e_commerce_operator": "",
            "return_type": "GSTR-9",
            "date_of_filing": "",
            "gross_turnover": gross_turnover,
        },
        "part_ii_section_4_outward_supplies": outward,
        "part_ii_section_5_inward_supplies": inward,
        "part_iii_section_6_itc": itc,
        "part_iii_section_7_tax_paid": tax_paid,
        "part_iv_section_8_interest_late_fee": other["section_8_interest_late_fee"],
        "part_iv_section_9_refunds": other["section_9_refunds_claimed"],
        "part_v_section_10_hsn_outward": hsn_outward,
        "part_v_section_11_hsn_inward": hsn_inward,
        "part_vi_section_12_demand_refund_adjustments": other["section_12_demand_refund_adjustments"],
        "part_vi_section_13_other_adjustments": other["section_13_other_adjustments"],
        "monthly_breakup": _build_monthly_breakup(monthly),
        "reconciliation_flags": recon_flags,
        "generated_at": datetime.utcnow().isoformat(),
        "is_template": False,
    }

    # Strip internal-only "_gstr1_annual_total" / "_gstr3b_annual_paid" keys
    # before returning (kept above only for delta computation).
    result["part_ii_section_4_outward_supplies"].pop("_gstr1_annual_total", None)
    result["part_iii_section_7_tax_paid"].pop("_gstr3b_annual_paid", None)

    return result


def _build_monthly_breakup(monthly: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compact monthly summary embedded in the GSTR-9 output."""

    rows: List[Dict[str, Any]] = []
    for m in monthly:
        g1 = m.get("gstr1") or {}
        g3b = m.get("gstr3b") or {}
        g1_total = g1.get("total_outward") or {}
        g3b_paid = g3b.get("tax_paid") or {}
        rows.append({
            "month": m.get("month", ""),
            "gstr1_outward_taxable_value": _round2(_safe_float(g1_total.get("taxable_value"))),
            "gstr1_outward_igst": _round2(_safe_float(g1_total.get("igst"))),
            "gstr1_outward_cgst": _round2(_safe_float(g1_total.get("cgst"))),
            "gstr1_outward_sgst": _round2(_safe_float(g1_total.get("sgst"))),
            "gstr1_outward_cess": _round2(_safe_float(g1_total.get("cess"))),
            "gstr3b_tax_paid_igst": _round2(_safe_float(g3b_paid.get("igst"))),
            "gstr3b_tax_paid_cgst": _round2(_safe_float(g3b_paid.get("cgst"))),
            "gstr3b_tax_paid_sgst": _round2(_safe_float(g3b_paid.get("sgst"))),
            "gstr3b_tax_paid_cess": _round2(_safe_float(g3b_paid.get("cess"))),
        })
    return rows
