"""
JTech Tally Bridge - Fixed asset register + depreciation

Provides:
  * generate_fixed_asset_register(as_on=None, assets=None) ->
        grouped by asset_class with class-level and grand totals.
  * calculate_depreciation(financial_year, assets=None, method="slm") ->
        per-asset opening_wdv, dep_for_year, closing_wdv using either
        Straight Line Method (SLM) or Written Down Value (WDV),
        with Companies Act Schedule II rates or Income Tax Act WDV rates.

Tier: Enterprise
Feature flag: fixed_asset_register
"""

from datetime import date
from typing import List, Dict, Optional, Any

from config.logging_config import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Reference rate tables (percentages per year)
# ---------------------------------------------------------------------------

# Companies Act, Schedule II - WDV rates (useful life derived)
# These are the commonly used WDV approximation rates for Indian cos.
SCHEDULE_II_WDV_RATES = {
    "Building": 5.0,
    "Plant & Machinery": 15.0,
    "Furniture": 10.0,
    "IT Equipment": 40.0,
    "Vehicles": 15.0,
    "Intangibles": 25.0,
}

# Income Tax Act WDV rates (Block of assets)
INCOME_TAX_WDV_RATES = {
    "Building": 5.0,           # 5% (10% for residential/office > 10% if rented)
    "Plant & Machinery": 15.0,
    "Furniture": 10.0,
    "IT Equipment": 40.0,
    "Vehicles": 15.0,          # 15% (30% for commercial vehicles)
    "Intangibles": 25.0,
}

ASSET_CLASSES = [
    "Building",
    "Plant & Machinery",
    "Furniture",
    "IT Equipment",
    "Vehicles",
    "Intangibles",
]


# ---------------------------------------------------------------------------
# Asset register
# ---------------------------------------------------------------------------

def generate_fixed_asset_register(
    as_on: Optional[date] = None,
    assets: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Build a fixed-asset register grouped by asset_class.

    Each asset dict is expected to have:
        asset_id, asset_name, asset_class, gross_block, accum_dep,
        net_block, date_of_acquisition, location, custodian

    Returns:
        {
            as_on,
            assets_total: {gross_block, accum_dep, net_block},
            by_class: {
                "<class>": {
                    asset_count,
                    gross_block, accum_dep, net_block,
                    assets: [ ...asset rows... ],
                }, ...
            },
            assets: [ ...all assets flattened... ],
        }
    """

    as_on = as_on or date.today()

    if not assets:
        log.info("Fixed asset register: no assets provided")
        assets = []

    # Normalize & compute per-asset net_block where missing
    rows: List[Dict[str, Any]] = []
    for idx, a in enumerate(assets):
        asset_class = (a.get("asset_class") or "Unclassified").strip() or "Unclassified"
        gross = float(a.get("gross_block", 0) or 0)
        accum = float(a.get("accum_dep", 0) or 0)
        net = a.get("net_block")
        net = float(net) if net is not None else round(gross - accum, 2)

        rows.append({
            "asset_id": a.get("asset_id") or f"A-{idx + 1}",
            "asset_name": a.get("asset_name") or "",
            "asset_class": asset_class,
            "gross_block": round(gross, 2),
            "accum_dep": round(accum, 2),
            "net_block": round(net, 2),
            "date_of_acquisition": a.get("date_of_acquisition") or "",
            "location": a.get("location") or "",
            "custodian": a.get("custodian") or "",
        })

    # Group by class
    by_class: Dict[str, Dict[str, Any]] = {}
    for cls in ASSET_CLASSES:
        by_class[cls] = {
            "asset_count": 0,
            "gross_block": 0.0,
            "accum_dep": 0.0,
            "net_block": 0.0,
            "assets": [],
        }
    by_class["Unclassified"] = {
        "asset_count": 0,
        "gross_block": 0.0,
        "accum_dep": 0.0,
        "net_block": 0.0,
        "assets": [],
    }

    for row in rows:
        cls = row["asset_class"]
        bucket = by_class.setdefault(cls, {
            "asset_count": 0,
            "gross_block": 0.0,
            "accum_dep": 0.0,
            "net_block": 0.0,
            "assets": [],
        })
        bucket["assets"].append(row)
        bucket["asset_count"] += 1
        bucket["gross_block"] = round(bucket["gross_block"] + row["gross_block"], 2)
        bucket["accum_dep"] = round(bucket["accum_dep"] + row["accum_dep"], 2)
        bucket["net_block"] = round(bucket["net_block"] + row["net_block"], 2)

    # Grand totals
    grand = {
        "gross_block": round(sum(c["gross_block"] for c in by_class.values()), 2),
        "accum_dep": round(sum(c["accum_dep"] for c in by_class.values()), 2),
        "net_block": round(sum(c["net_block"] for c in by_class.values()), 2),
        "asset_count": sum(c["asset_count"] for c in by_class.values()),
    }

    log.info(
        "Fixed asset register built: assets=%s gross=%.2f net=%.2f",
        grand["asset_count"], grand["gross_block"], grand["net_block"],
    )

    return {
        "as_on": as_on.isoformat(),
        "assets_total": grand,
        "by_class": by_class,
        "assets": rows,
    }


# ---------------------------------------------------------------------------
# Depreciation
# ---------------------------------------------------------------------------

def calculate_depreciation(
    financial_year: str,
    assets: Optional[List[Dict[str, Any]]] = None,
    method: str = "slm",
) -> Dict[str, Any]:
    """
    Compute depreciation for the given financial year.

    Args:
        financial_year : e.g. "2024-25"
        assets         : list of asset dicts.  Expected keys (per asset):
                         asset_id, name, asset_class, cost, salvage_value,
                         useful_life_years, accumulated_dep,
                         date_acquisition, wdv_rate
        method         : "slm" (Straight Line) or "wdv" (Written Down Value).
                         For WDV the Companies Act Schedule II rates are
                         applied to opening WDV unless the asset dict
                         carries an explicit `wdv_rate`.  Pass
                         method="wdv_it" to use Income Tax Act rates.

    Returns:
        {
            method, financial_year,
            assets: [ {asset_id, name, asset_class, opening_wdv,
                       dep_for_year, closing_wdv, ...} ],
            total_dep_for_year, total_closing_wdv,
            by_class: { "<class>": {opening_wdv, dep_for_year, closing_wdv, count} }
        }
    """

    method = (method or "slm").lower().strip()
    if method not in {"slm", "wdv", "wcv", "wdv_it", "sl"}:
        log.warning("Unknown depreciation method '%s' - defaulting to slm", method)
        method = "slm"
    if method == "wcv":
        method = "wdv"
    if method == "sl":
        method = "slm"

    if not assets:
        log.info("Depreciation calc: no assets provided")
        assets = []

    rate_table = (
        INCOME_TAX_WDV_RATES if method == "wdv_it" else SCHEDULE_II_WDV_RATES
    )

    computed_assets: List[Dict[str, Any]] = []
    by_class: Dict[str, Dict[str, Any]] = {}

    for idx, a in enumerate(assets):
        asset_id = a.get("asset_id") or a.get("id") or f"A-{idx + 1}"
        name = a.get("name") or a.get("asset_name") or ""
        asset_class = (a.get("asset_class") or "Unclassified").strip()
        cost = float(a.get("cost", 0) or 0)
        salvage = float(a.get("salvage_value", 0) or 0)
        useful_life = float(a.get("useful_life_years", 0) or 0)
        accum_dep = float(a.get("accumulated_dep", 0) or 0)
        wdv_rate_provided = a.get("wdv_rate")
        date_acq = a.get("date_acquisition") or a.get("date_of_acquisition") or ""

        opening_wdv = max(0.0, cost - accum_dep)

        # Determine rate
        if method == "slm":
            if useful_life and useful_life > 0:
                dep_for_year = round((cost - salvage) / useful_life, 2)
            else:
                # Fallback: use Schedule II rate as straight-line proxy
                rate = rate_table.get(asset_class, 10.0)
                dep_for_year = round(opening_wdv * rate / 100.0, 2)
        else:
            # WDV
            if wdv_rate_provided is not None and float(wdv_rate_provided) > 0:
                rate = float(wdv_rate_provided)
            else:
                rate = rate_table.get(asset_class, 15.0)
            dep_for_year = round(opening_wdv * rate / 100.0, 2)

        # Don't depreciate below salvage value
        if opening_wdv - dep_for_year < salvage:
            dep_for_year = round(max(0.0, opening_wdv - salvage), 2)

        closing_wdv = round(opening_wdv - dep_for_year, 2)

        computed_assets.append({
            "asset_id": asset_id,
            "name": name,
            "asset_class": asset_class,
            "cost": round(cost, 2),
            "salvage_value": round(salvage, 2),
            "useful_life_years": useful_life,
            "accumulated_dep_opening": round(accum_dep, 2),
            "date_acquisition": date_acq,
            "opening_wdv": round(opening_wdv, 2),
            "dep_for_year": dep_for_year,
            "closing_wdv": closing_wdv,
            "accumulated_dep_closing": round(accum_dep + dep_for_year, 2),
            "method": method,
            "rate_applied_pct": (
                round(((cost - salvage) / useful_life / cost * 100), 2)
                if (method == "slm" and useful_life and cost)
                else (
                    float(wdv_rate_provided)
                    if (method != "slm" and wdv_rate_provided is not None)
                    else rate_table.get(asset_class, 0.0)
                )
            ),
        })

        bucket = by_class.setdefault(asset_class, {
            "count": 0,
            "opening_wdv": 0.0,
            "dep_for_year": 0.0,
            "closing_wdv": 0.0,
        })
        bucket["count"] += 1
        bucket["opening_wdv"] = round(bucket["opening_wdv"] + opening_wdv, 2)
        bucket["dep_for_year"] = round(bucket["dep_for_year"] + dep_for_year, 2)
        bucket["closing_wdv"] = round(bucket["closing_wdv"] + closing_wdv, 2)

    total_dep = round(sum(a["dep_for_year"] for a in computed_assets), 2)
    total_closing = round(sum(a["closing_wdv"] for a in computed_assets), 2)
    total_opening = round(sum(a["opening_wdv"] for a in computed_assets), 2)

    result = {
        "method": method,
        "financial_year": financial_year,
        "assets": computed_assets,
        "total_opening_wdv": total_opening,
        "total_dep_for_year": total_dep,
        "total_closing_wdv": total_closing,
        "by_class": by_class,
    }

    log.info(
        "Depreciation (%s) for FY %s: assets=%s dep=%.2f closing=%.2f",
        method, financial_year, len(computed_assets), total_dep, total_closing,
    )
    return result
