"""
JTech Tally Bridge - Construction industry vertical

Construction & infrastructure features:
  - Project-wise cost tracking
  - Bill of Quantities (BOQ)
  - Contractor / sub-contractor management
  - Running Account (RA) bills
  - Retention money tracking (5-10% withheld)
  - TDS 194C / 194J deduction on contractor payments
  - Project profitability analysis

Tier: Business (industry_construction feature flag)
Market: 50K+ contractors in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_construction")
def create_project(project_id: str, project_name: str,
                   client: str, contract_value: float,
                   start_date: str, end_date: str,
                   retention_pct: float = 5.0,
                   tds_section: str = "194C") -> Dict:
    """
    Create a new construction project record.

    retention_pct: typically 5% (residential) or 10% (infrastructure)
    tds_section: 194C (contractor) or 194J (professional service)
    """

    return {
        "project_id": project_id,
        "project_name": project_name,
        "client": client,
        "contract_value": contract_value,
        "start_date": start_date,
        "expected_end_date": end_date,
        "retention_pct": retention_pct,
        "retention_amount": round(contract_value * retention_pct / 100, 2),
        "tds_section": tds_section,
        "tds_rate": _tds_rate(tds_section),
        "status": "active",
        "created_at": date.today().isoformat(),
    }


def _tds_rate(section: str) -> float:
    rates = {
        "194C": 1.0,    # Contractor (individual) - 1%; (others) - 2%
        "194C_company": 2.0,
        "194J": 10.0,   # Professional services
        "194J_technical": 2.0,
        "194H": 5.0,    # Commission
        "194I": 10.0,   # Rent (building)
        "194I_machine": 2.0,
    }
    return rates.get(section, 1.0)


@requires_feature("industry_construction")
def bill_of_quantities(project_id: str, boq_items: List[Dict]) -> Dict:
    """
    Generate Bill of Quantities (BOQ) for a project.

    boq_items: [{
        "sno": 1, "description": "Excavation work",
        "unit": "cum", "qty": 100, "rate": 250,
        "category": "civil"|"electrical"|"plumbing"|"finishing"
    }]
    """

    by_category = {}
    total = 0.0
    boq_lines = []

    for item in boq_items:
        sno = item.get("sno", len(boq_lines) + 1)
        desc = item.get("description", "")
        unit = item.get("unit", "nos")
        qty = float(item.get("qty", 0) or 0)
        rate = float(item.get("rate", 0) or 0)
        amount = qty * rate
        category = item.get("category", "civil")

        line = {
            "sno": sno,
            "description": desc,
            "unit": unit,
            "qty": qty,
            "rate": rate,
            "amount": round(amount, 2),
            "category": category,
        }
        boq_lines.append(line)
        by_category.setdefault(category, 0.0)
        by_category[category] += amount
        total += amount

    return {
        "project_id": project_id,
        "boq_items": boq_lines,
        "category_totals": {k: round(v, 2) for k, v in by_category.items()},
        "total_boq_value": round(total, 2),
        "item_count": len(boq_lines),
        "generated_at": date.today().isoformat(),
    }


@requires_feature("industry_construction")
def contractor_management(contractors: List[Dict]) -> Dict:
    """
    Manage contractor/sub-contractor records with TDS tracking.

    Each contractor:
      - contractor_id, name, pan, gstin (if registered)
      - work_category: civil/electrical/plumbing
      - total_billed, tds_deducted, amount_paid, balance_payable
    """

    summary = {
        "total_contractors": len(contractors),
        "total_work_value": 0.0,
        "total_tds_deducted": 0.0,
        "total_paid": 0.0,
        "total_balance": 0.0,
        "contractors": [],
    }

    for c in contractors:
        name = c.get("name", "")
        pan = c.get("pan", "")
        gstin = c.get("gstin", "")
        work_cat = c.get("work_category", "civil")
        total_billed = float(c.get("total_billed", 0) or 0)
        tds_deducted = float(c.get("tds_deducted", 0) or 0)
        amount_paid = float(c.get("amount_paid", 0) or 0)
        balance = total_billed - tds_deducted - amount_paid

        summary["total_work_value"] += total_billed
        summary["total_tds_deducted"] += tds_deducted
        summary["total_paid"] += amount_paid
        summary["total_balance"] += balance

        # Compliance checks
        issues = []
        if not pan:
            issues.append("PAN missing - TDS at higher rate (20%)")
        if not gstin and total_billed > 50000:
            issues.append("GSTIN not provided - verify RCM applicability")

        summary["contractors"].append({
            "contractor_id": c.get("contractor_id", ""),
            "name": name,
            "pan": pan,
            "gstin": gstin,
            "work_category": work_cat,
            "total_billed": round(total_billed, 2),
            "tds_deducted": round(tds_deducted, 2),
            "amount_paid": round(amount_paid, 2),
            "balance_payable": round(balance, 2),
            "compliance_issues": issues,
        })

    summary["total_work_value"] = round(summary["total_work_value"], 2)
    summary["total_tds_deducted"] = round(summary["total_tds_deducted"], 2)
    summary["total_paid"] = round(summary["total_paid"], 2)
    summary["total_balance"] = round(summary["total_balance"], 2)

    return summary


@requires_feature("industry_construction")
def ra_bill(project_id: str, contractor: str,
            work_done_qty: List[Dict],
            previous_paid: float = 0.0,
            retention_pct: float = 5.0,
            tds_section: str = "194C") -> Dict:
    """
    Generate Running Account (RA) bill for contractor payment.

    work_done_qty: [{description, qty, rate}]
    previous_paid: cumulative amount paid in previous RAs
    """

    current_gross = sum(
        float(w.get("qty", 0) * w.get("rate", 0))
        for w in work_done_qty
    )
    cumulative_gross = previous_paid + current_gross
    retention = current_gross * retention_pct / 100
    tds_rate = _tds_rate(tds_section)
    tds_amount = current_gross * tds_rate / 100
    net_payable = current_gross - retention - tds_amount

    return {
        "project_id": project_id,
        "contractor": contractor,
        "bill_date": date.today().isoformat(),
        "current_work_details": work_done_qty,
        "current_gross": round(current_gross, 2),
        "previous_paid": round(previous_paid, 2),
        "cumulative_gross": round(cumulative_gross, 2),
        "deductions": {
            "retention_pct": retention_pct,
            "retention_amount": round(retention, 2),
            "tds_section": tds_section,
            "tds_rate_pct": tds_rate,
            "tds_amount": round(tds_amount, 2),
            "total_deductions": round(retention + tds_amount, 2),
        },
        "net_payable": round(net_payable, 2),
        "notes": [
            f"Retention @{retention_pct}% withheld - release at project completion + defect period",
            f"TDS u/s {tds_section} @{tds_rate}% deducted",
            "Payable after client approval of work quality",
        ],
    }


@requires_feature("industry_construction")
def retention_tracker(projects: List[Dict]) -> Dict:
    """
    Track retention money withheld across projects.

    Retention is typically released in 2 stages:
      - 50% at practical completion
      - 50% after defect liability period (usually 6-12 months)
    """

    summary = {
        "total_projects": len(projects),
        "total_retention_withheld": 0.0,
        "total_retention_released": 0.0,
        "total_retention_pending": 0.0,
        "projects": [],
    }

    for p in projects:
        pid = p.get("project_id", "")
        name = p.get("project_name", "")
        contract_value = float(p.get("contract_value", 0) or 0)
        retention_pct = float(p.get("retention_pct", 5) or 5)
        total_retention = contract_value * retention_pct / 100
        released = float(p.get("retention_released", 0) or 0)
        pending = total_retention - released
        status = p.get("status", "active")
        completion_date = p.get("completion_date", "")

        # Check defect liability period
        defect_end = p.get("defect_liability_end", "")
        release_eligible = "no"
        if completion_date and status == "completed":
            try:
                cd = datetime.strptime(completion_date[:10], "%Y-%m-%d").date()
                if date.today() > cd + _months_delta(12):
                    release_eligible = "full"
                elif date.today() > cd:
                    release_eligible = "half"
            except ValueError:
                pass

        summary["total_retention_withheld"] += total_retention
        summary["total_retention_released"] += released
        summary["total_retention_pending"] += pending

        summary["projects"].append({
            "project_id": pid,
            "project_name": name,
            "contract_value": round(contract_value, 2),
            "retention_pct": retention_pct,
            "total_retention": round(total_retention, 2),
            "retention_released": round(released, 2),
            "retention_pending": round(pending, 2),
            "status": status,
            "completion_date": completion_date,
            "defect_liability_end": defect_end,
            "release_eligible": release_eligible,
        })

    summary["total_retention_withheld"] = round(summary["total_retention_withheld"], 2)
    summary["total_retention_released"] = round(summary["total_retention_released"], 2)
    summary["total_retention_pending"] = round(summary["total_retention_pending"], 2)

    return summary


def _months_delta(months):
    from datetime import timedelta
    return timedelta(days=30 * months)


@requires_feature("industry_construction")
def project_profitability(projects: List[Dict]) -> Dict:
    """
    Compute project-wise profitability.

    Each project:
      - project_id, project_name, contract_value
      - material_cost, labour_cost, subcontract_cost, overhead_cost
    """

    results = []
    total_revenue = 0.0
    total_cost = 0.0
    total_profit = 0.0
    profitable = 0
    loss_making = 0

    for p in projects:
        revenue = float(p.get("contract_value", 0) or 0)
        material = float(p.get("material_cost", 0) or 0)
        labour = float(p.get("labour_cost", 0) or 0)
        subcontract = float(p.get("subcontract_cost", 0) or 0)
        overhead = float(p.get("overhead_cost", 0) or 0)
        total_cost_p = material + labour + subcontract + overhead
        profit = revenue - total_cost_p
        margin_pct = (profit / revenue * 100) if revenue else 0

        if profit > 0:
            profitable += 1
        elif profit < 0:
            loss_making += 1

        total_revenue += revenue
        total_cost += total_cost_p
        total_profit += profit

        results.append({
            "project_id": p.get("project_id", ""),
            "project_name": p.get("project_name", ""),
            "revenue": round(revenue, 2),
            "cost_breakup": {
                "material": round(material, 2),
                "labour": round(labour, 2),
                "subcontract": round(subcontract, 2),
                "overhead": round(overhead, 2),
                "total": round(total_cost_p, 2),
            },
            "profit": round(profit, 2),
            "margin_pct": round(margin_pct, 2),
            "status": "profitable" if profit > 0 else "loss" if profit < 0 else "breakeven",
        })

    return {
        "total_projects": len(results),
        "profitable": profitable,
        "loss_making": loss_making,
        "total_revenue": round(total_revenue, 2),
        "total_cost": round(total_cost, 2),
        "total_profit": round(total_profit, 2),
        "overall_margin_pct": round(total_profit / total_revenue * 100, 2) if total_revenue else 0,
        "projects": sorted(results, key=lambda x: x["profit"], reverse=True),
    }
