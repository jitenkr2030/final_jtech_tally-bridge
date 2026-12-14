"""
JTech Tally Bridge - Healthcare industry vertical

Hospitals/clinics/diagnostics features:
  - Patient billing (OPD/IPD)
  - Insurance claims (TPA) tracking
  - Pharmacy integration (linked to pharma vertical)
  - Doctor revenue share
  - Room charges and bed management
  - Diagnostic test billing
  - GST on healthcare (healthcare services are exempt; medicines/devices taxable)

Tier: Enterprise (industry_healthcare feature flag)
Market: 50K+ clinics/hospitals in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_healthcare")
def patient_billing(patient_visits: List[Dict]) -> Dict:
    """
    Generate patient-wise billing summary.

    Each visit:
      - patient_id, patient_name, visit_type: "opd"/"ipd"
      - doctor_name, department
      - consultation_fee, procedure_charges, lab_charges
      - pharmacy_charges, room_charges (IPD only)
      - admission_date, discharge_date (IPD)
      - insurance: {provider, policy_no, claim_amount, status}
    """

    summary = {
        "total_visits": len(patient_visits),
        "opd_visits": 0,
        "ipd_visits": 0,
        "total_revenue": 0.0,
        "by_department": {},
        "by_revenue_type": {
            "consultation": 0.0, "procedure": 0.0, "lab": 0.0,
            "pharmacy": 0.0, "room": 0.0, "other": 0.0,
        },
        "insurance_claims": {"total": 0.0, "approved": 0.0, "pending": 0.0, "rejected": 0.0},
        "patients": [],
    }

    for visit in patient_visits:
        patient_id = visit.get("patient_id", "")
        patient_name = visit.get("patient_name", "")
        visit_type = (visit.get("visit_type") or "opd").lower()
        dept = visit.get("department", "general")
        doctor = visit.get("doctor_name", "")

        consultation = float(visit.get("consultation_fee", 0) or 0)
        procedure = float(visit.get("procedure_charges", 0) or 0)
        lab = float(visit.get("lab_charges", 0) or 0)
        pharmacy = float(visit.get("pharmacy_charges", 0) or 0)
        room = float(visit.get("room_charges", 0) or 0)
        other = float(visit.get("other_charges", 0) or 0)
        total_bill = consultation + procedure + lab + pharmacy + room + other

        # Insurance
        insurance = visit.get("insurance") or {}
        claim_amount = float(insurance.get("claim_amount", 0) or 0)
        claim_status = (insurance.get("status") or "cash").lower()

        if visit_type == "ipd":
            summary["ipd_visits"] += 1
        else:
            summary["opd_visits"] += 1

        summary["total_revenue"] += total_bill
        summary["by_department"].setdefault(dept, 0.0)
        summary["by_department"][dept] += total_bill
        summary["by_revenue_type"]["consultation"] += consultation
        summary["by_revenue_type"]["procedure"] += procedure
        summary["by_revenue_type"]["lab"] += lab
        summary["by_revenue_type"]["pharmacy"] += pharmacy
        summary["by_revenue_type"]["room"] += room
        summary["by_revenue_type"]["other"] += other

        if claim_amount > 0:
            summary["insurance_claims"]["total"] += claim_amount
            if claim_status == "approved":
                summary["insurance_claims"]["approved"] += claim_amount
            elif claim_status == "pending":
                summary["insurance_claims"]["pending"] += claim_amount
            elif claim_status == "rejected":
                summary["insurance_claims"]["rejected"] += claim_amount

        summary["patients"].append({
            "patient_id": patient_id,
            "patient_name": patient_name,
            "visit_type": visit_type,
            "department": dept,
            "doctor": doctor,
            "bill_breakup": {
                "consultation": round(consultation, 2),
                "procedure": round(procedure, 2),
                "lab": round(lab, 2),
                "pharmacy": round(pharmacy, 2),
                "room": round(room, 2),
                "other": round(other, 2),
                "total": round(total_bill, 2),
            },
            "insurance": {
                "provider": insurance.get("provider", ""),
                "policy_no": insurance.get("policy_no", ""),
                "claim_amount": round(claim_amount, 2),
                "patient_share": round(total_bill - claim_amount, 2),
                "status": claim_status,
            },
            "admission_date": visit.get("admission_date", ""),
            "discharge_date": visit.get("discharge_date", ""),
        })

    summary["total_revenue"] = round(summary["total_revenue"], 2)
    summary["by_department"] = {k: round(v, 2) for k, v in summary["by_department"].items()}
    summary["by_revenue_type"] = {k: round(v, 2) for k, v in summary["by_revenue_type"].items()}
    summary["insurance_claims"] = {
        k: round(v, 2) for k, v in summary["insurance_claims"].items()
    }

    return summary


@requires_feature("industry_healthcare")
def insurance_claims_tracker(claims: List[Dict]) -> Dict:
    """
    Track TPA (Third Party Administrator) insurance claims.

    Workflow: claim_submitted → documents_submitted → query_raised
              → query_responded → approved/rejected → payment_received
    """

    summary = {
        "total_claims": len(claims),
        "total_claim_amount": 0.0,
        "by_status": {},
        "by_insurer": {},
        "avg_processing_days": 0,
        "claims": [],
    }

    total_processing_days = 0
    processed_claims = 0

    for c in claims:
        claim_no = c.get("claim_no", "")
        insurer = c.get("insurer", "")
        patient = c.get("patient_name", "")
        amount = float(c.get("claim_amount", 0) or 0)
        status = (c.get("status") or "submitted").lower()
        submitted = c.get("submitted_date", "")
        resolved = c.get("resolved_date", "")

        processing_days = None
        if submitted and resolved:
            try:
                sd = datetime.strptime(submitted[:10], "%Y-%m-%d").date()
                rd = datetime.strptime(resolved[:10], "%Y-%m-%d").date()
                processing_days = (rd - sd).days
                total_processing_days += processing_days
                processed_claims += 1
            except ValueError:
                pass

        summary["total_claim_amount"] += amount
        summary["by_status"].setdefault(status, 0)
        summary["by_status"][status] += 1
        summary["by_insurer"].setdefault(insurer, {"count": 0, "amount": 0.0})
        summary["by_insurer"][insurer]["count"] += 1
        summary["by_insurer"][insurer]["amount"] += amount

        summary["claims"].append({
            "claim_no": claim_no,
            "insurer": insurer,
            "patient": patient,
            "amount": round(amount, 2),
            "status": status,
            "submitted_date": submitted,
            "resolved_date": resolved,
            "processing_days": processing_days,
            "documents_pending": c.get("documents_pending", []),
            "queries": c.get("queries", []),
        })

    summary["total_claim_amount"] = round(summary["total_claim_amount"], 2)
    summary["avg_processing_days"] = (
        round(total_processing_days / processed_claims, 1) if processed_claims else 0
    )
    summary["by_insurer"] = {
        k: {"count": v["count"], "amount": round(v["amount"], 2)}
        for k, v in summary["by_insurer"].items()
    }

    return summary


@requires_feature("industry_healthcare")
def doctor_revenue_share(doctors: List[Dict],
                         visits: List[Dict],
                         share_config: Dict[str, float] = None) -> Dict:
    """
    Compute doctor-wise revenue share.

    share_config: {department: pct} e.g. {"cardiology": 30, "general": 20}
    Default: 20% of consultation + procedure revenue shared with doctor.
    """

    default_share = 0.20
    shares = share_config or {}

    # Aggregate revenue per doctor
    doctor_revenue = {}
    for v in visits:
        doctor = v.get("doctor_name", "")
        dept = v.get("department", "general")
        consultation = float(v.get("consultation_fee", 0) or 0)
        procedure = float(v.get("procedure_charges", 0) or 0)
        revenue = consultation + procedure

        if doctor not in doctor_revenue:
            doctor_revenue[doctor] = {
                "doctor_name": doctor,
                "department": dept,
                "patient_count": 0,
                "consultation_revenue": 0.0,
                "procedure_revenue": 0.0,
                "total_revenue": 0.0,
            }
        doctor_revenue[doctor]["patient_count"] += 1
        doctor_revenue[doctor]["consultation_revenue"] += consultation
        doctor_revenue[doctor]["procedure_revenue"] += procedure
        doctor_revenue[doctor]["total_revenue"] += revenue

    # Apply share
    results = []
    for doctor, data in doctor_revenue.items():
        dept = data["department"]
        share_pct = shares.get(dept, default_share)
        share_amount = data["total_revenue"] * share_pct

        results.append({
            "doctor_name": doctor,
            "department": dept,
            "patient_count": data["patient_count"],
            "consultation_revenue": round(data["consultation_revenue"], 2),
            "procedure_revenue": round(data["procedure_revenue"], 2),
            "total_revenue": round(data["total_revenue"], 2),
            "share_pct": share_pct * 100,
            "share_amount": round(share_amount, 2),
        })

    return {
        "total_doctors": len(results),
        "total_revenue": round(sum(r["total_revenue"] for r in results), 2),
        "total_share_payable": round(sum(r["share_amount"] for r in results), 2),
        "doctors": sorted(results, key=lambda x: x["share_amount"], reverse=True),
    }


@requires_feature("industry_healthcare")
def room_billing(admissions: List[Dict]) -> Dict:
    """
    Track IPD room charges and bed utilization.

    Each admission:
      - patient_id, patient_name, admission_date, discharge_date
      - room_type: general/semi_private/private/icu
      - days_stayed, daily_rate
    """

    room_rates = {"general": 1000, "semi_private": 2000, "private": 3500, "icu": 8000}

    summary = {
        "total_admissions": len(admissions),
        "by_room_type": {},
        "total_room_revenue": 0.0,
        "total_patient_days": 0,
        "avg_los": 0,
        "bed_occupancy": {},
        "admissions": [],
    }

    for a in admissions:
        patient = a.get("patient_name", "")
        admit_date = a.get("admission_date", "")
        discharge = a.get("discharge_date", "")
        room_type = a.get("room_type", "general")
        days = int(a.get("days_stayed", 1) or 1)
        daily_rate = float(a.get("daily_rate", room_rates.get(room_type, 1000)))

        room_charges = days * daily_rate

        summary["by_room_type"].setdefault(room_type, {
            "admissions": 0, "patient_days": 0, "revenue": 0.0,
        })
        summary["by_room_type"][room_type]["admissions"] += 1
        summary["by_room_type"][room_type]["patient_days"] += days
        summary["by_room_type"][room_type]["revenue"] += room_charges

        summary["total_room_revenue"] += room_charges
        summary["total_patient_days"] += days

        summary["admissions"].append({
            "patient": patient,
            "admission_date": admit_date,
            "discharge_date": discharge,
            "room_type": room_type,
            "days": days,
            "daily_rate": round(daily_rate, 2),
            "room_charges": round(room_charges, 2),
        })

    summary["total_room_revenue"] = round(summary["total_room_revenue"], 2)
    summary["avg_los"] = (
        round(summary["total_patient_days"] / len(admissions), 2) if admissions else 0
    )
    summary["by_room_type"] = {
        k: {kk: (round(vv, 2) if isinstance(vv, float) else vv)
            for kk, vv in v.items()}
        for k, v in summary["by_room_type"].items()
    }

    return summary


@requires_feature("industry_healthcare")
def pharmacy_integration_linkage(pharmacy_sales: List[Dict],
                                 patient_visits: List[Dict]) -> Dict:
    """
    Link pharmacy sales to patient visits for billing integration.

    Each pharmacy sale should reference patient_id to consolidate billing.
    """

    visit_map = {v.get("patient_id"): v for v in patient_visits}

    linked = 0
    unlinked = 0
    total_pharmacy_revenue = 0.0

    for sale in pharmacy_sales:
        amount = float(sale.get("amount", 0) or 0)
        patient_id = sale.get("patient_id")
        total_pharmacy_revenue += amount

        if patient_id and patient_id in visit_map:
            linked += 1
            sale["linked_visit"] = visit_map[patient_id]
        else:
            unlinked += 1

    return {
        "total_pharmacy_sales": len(pharmacy_sales),
        "linked_to_patient": linked,
        "unlinked_sales": unlinked,
        "linkage_pct": round(linked / len(pharmacy_sales) * 100, 2) if pharmacy_sales else 0,
        "total_pharmacy_revenue": round(total_pharmacy_revenue, 2),
        "message": (
            "All sales linked" if unlinked == 0 else
            f"{unlinked} sales not linked to patient visits - reconcile"
        ),
    }


@requires_feature("industry_healthcare")
def generate_healthcare_dashboard(patient_visits: List[Dict]) -> Dict:
    """Complete healthcare KPI dashboard."""

    billing = patient_billing.__wrapped__(patient_visits) if hasattr(patient_billing, "__wrapped__") else _billing_raw(patient_visits)

    return {
        "patient_summary": {
            "total_visits": billing["total_visits"],
            "opd": billing["opd_visits"],
            "ipd": billing["ipd_visits"],
            "total_revenue": billing["total_revenue"],
        },
        "revenue_breakup": billing["by_revenue_type"],
        "department_revenue": billing["by_department"],
        "insurance_summary": billing["insurance_claims"],
        "top_departments": sorted(
            [{"department": k, "revenue": v} for k, v in billing["by_department"].items()],
            key=lambda x: x["revenue"], reverse=True,
        )[:5],
        "alerts": _healthcare_alerts(billing),
    }


def _healthcare_alerts(billing):
    alerts = []
    if billing["insurance_claims"]["pending"] > billing["insurance_claims"]["approved"]:
        alerts.append({
            "severity": "high",
            "message": "Insurance pending claims exceed approved - follow up with TPA",
        })
    if billing["by_revenue_type"]["room"] > billing["by_revenue_type"]["consultation"] * 5:
        alerts.append({
            "severity": "medium",
            "message": "High room revenue vs consultation - check IPD occupancy",
        })
    if billing["by_revenue_type"]["pharmacy"] > billing["total_revenue"] * 0.5:
        alerts.append({
            "severity": "medium",
            "message": "Pharmacy revenue > 50% of total - review inventory margins",
        })
    return alerts


def _billing_raw(patient_visits):
    """Raw version without decorator."""
    summary = {
        "total_visits": len(patient_visits),
        "opd_visits": 0, "ipd_visits": 0, "total_revenue": 0.0,
        "by_department": {}, "by_revenue_type": {
            "consultation": 0.0, "procedure": 0.0, "lab": 0.0,
            "pharmacy": 0.0, "room": 0.0, "other": 0.0,
        },
        "insurance_claims": {"total": 0.0, "approved": 0.0, "pending": 0.0, "rejected": 0.0},
    }
    for visit in patient_visits:
        visit_type = (visit.get("visit_type") or "opd").lower()
        dept = visit.get("department", "general")
        consultation = float(visit.get("consultation_fee", 0) or 0)
        procedure = float(visit.get("procedure_charges", 0) or 0)
        lab = float(visit.get("lab_charges", 0) or 0)
        pharmacy = float(visit.get("pharmacy_charges", 0) or 0)
        room = float(visit.get("room_charges", 0) or 0)
        other = float(visit.get("other_charges", 0) or 0)
        total_bill = consultation + procedure + lab + pharmacy + room + other

        insurance = visit.get("insurance") or {}
        claim_amount = float(insurance.get("claim_amount", 0) or 0)
        claim_status = (insurance.get("status") or "cash").lower()

        if visit_type == "ipd":
            summary["ipd_visits"] += 1
        else:
            summary["opd_visits"] += 1
        summary["total_revenue"] += total_bill
        summary["by_department"].setdefault(dept, 0.0)
        summary["by_department"][dept] += total_bill
        summary["by_revenue_type"]["consultation"] += consultation
        summary["by_revenue_type"]["procedure"] += procedure
        summary["by_revenue_type"]["lab"] += lab
        summary["by_revenue_type"]["pharmacy"] += pharmacy
        summary["by_revenue_type"]["room"] += room
        summary["by_revenue_type"]["other"] += other
        if claim_amount > 0:
            summary["insurance_claims"]["total"] += claim_amount
            if claim_status == "approved":
                summary["insurance_claims"]["approved"] += claim_amount
            elif claim_status == "pending":
                summary["insurance_claims"]["pending"] += claim_amount
            elif claim_status == "rejected":
                summary["insurance_claims"]["rejected"] += claim_amount
    summary["total_revenue"] = round(summary["total_revenue"], 2)
    summary["by_department"] = {k: round(v, 2) for k, v in summary["by_department"].items()}
    summary["by_revenue_type"] = {k: round(v, 2) for k, v in summary["by_revenue_type"].items()}
    summary["insurance_claims"] = {k: round(v, 2) for k, v in summary["insurance_claims"].items()}
    return summary
