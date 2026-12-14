"""
JTech Tally Bridge - Real Estate industry vertical

Real estate & property development features:
  - RERA compliance (project registration, quarterly updates)
  - Customer installment tracking (CLP, DP, Flexi, Subvention)
  - Project-wise revenue recognition
  - Customer ledger (per-unit)
  - Construction stage billing
  - TDS 194IA on property sale (>₹50L)
  - GST on under-construction (5% residential, 12% commercial)
  - Stamp duty calculator

Tier: Business (industry_real_estate feature flag)
Market: Growing sector in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_real_estate")
def rera_compliance(projects: List[Dict]) -> Dict:
    """
    Track RERA registration and quarterly compliance.

    Each project needs:
      - rera_reg_no (format: State/Year/Number)
      - registration_validity
      - quarterly_progress_reports: due Jun, Sep, Dec, Mar
      - agent_reg_no (if selling through broker)
    """

    summary = {
        "total_projects": len(projects),
        "registered": 0,
        "pending_registration": 0,
        "expired": 0,
        "quarterly_reports_due": 0,
        "projects": [],
    }

    for p in projects:
        pid = p.get("project_id", "")
        name = p.get("project_name", "")
        rera_no = p.get("rera_reg_no", "")
        reg_validity = p.get("registration_validity", "")
        last_update = p.get("last_quarterly_update", "")

        status = "pending_registration"
        if rera_no:
            status = "registered"
            if reg_validity:
                try:
                    vd = datetime.strptime(reg_validity[:10], "%Y-%m-%d").date()
                    if date.today() > vd:
                        status = "expired"
                    elif (vd - date.today()).days <= 90:
                        status = "renewal_due"
                except ValueError:
                    pass

        # Quarterly update due (every 3 months from reg date)
        q_due = False
        if last_update:
            try:
                lu = datetime.strptime(last_update[:10], "%Y-%m-%d").date()
                if (date.today() - lu).days > 90:
                    q_due = True
            except ValueError:
                pass
        else:
            q_due = True  # never updated

        if status == "registered":
            summary["registered"] += 1
        elif status == "pending_registration":
            summary["pending_registration"] += 1
        elif status == "expired":
            summary["expired"] += 1
        if q_due:
            summary["quarterly_reports_due"] += 1

        summary["projects"].append({
            "project_id": pid,
            "project_name": name,
            "rera_reg_no": rera_no,
            "status": status,
            "registration_validity": reg_validity,
            "last_quarterly_update": last_update,
            "quarterly_update_due": q_due,
            "agent_reg_no": p.get("agent_reg_no", ""),
            "issues": _rera_issues(status, q_due),
        })

    return summary


def _rera_issues(status, q_due):
    issues = []
    if status == "pending_registration":
        issues.append("URGENT: RERA registration pending - cannot advertise/sell")
    elif status == "expired":
        issues.append("CRITICAL: RERA registration expired - all sales paused")
    elif status == "renewal_due":
        issues.append("Apply for RERA renewal immediately")
    if q_due:
        issues.append("File quarterly progress report with RERA authority")
    return issues


@requires_feature("industry_real_estate")
def installment_tracking(bookings: List[Dict],
                          plan_type: str = "CLP") -> Dict:
    """
    Track customer installment plans.

    Plan types:
      - CLP: Construction Linked Plan (payments linked to stages)
      - DP: Down Payment (95% upfront, 5% on possession)
      - Flexi: 30% booking, 70% CLP
      - Subvention: Bank pays builder, customer pays EMIs post-possession
      - PDP: Post-dated cheques
    """

    plans = []
    total_sale_value = 0.0
    total_received = 0.0
    total_pending = 0.0

    for b in bookings:
        customer = b.get("customer_name", "")
        unit_no = b.get("unit_no", "")
        project = b.get("project", "")
        sale_value = float(b.get("sale_value", 0) or 0)
        booking_amount = float(b.get("booking_amount", 0) or 0)
        received = float(b.get("total_received", booking_amount) or booking_amount)
        construction_stage = float(b.get("construction_stage_pct", 0) or 0)

        # Generate schedule based on plan
        schedule = _generate_installment_schedule(
            sale_value, booking_amount, plan_type, construction_stage,
        )

        pending = sum(s["amount"] - s["received"] for s in schedule if not s["paid"])
        overdue = sum(
            s["amount"] - s["received"] for s in schedule
            if not s["paid"] and _is_overdue(s["due_date"])
        )

        total_sale_value += sale_value
        total_received += received
        total_pending += pending

        plans.append({
            "customer": customer,
            "unit_no": unit_no,
            "project": project,
            "sale_value": round(sale_value, 2),
            "plan_type": plan_type,
            "construction_stage_pct": construction_stage,
            "received": round(received, 2),
            "pending": round(pending, 2),
            "overdue": round(overdue, 2),
            "schedule": schedule,
        })

    return {
        "plan_type": plan_type,
        "total_bookings": len(bookings),
        "total_sale_value": round(total_sale_value, 2),
        "total_received": round(total_received, 2),
        "total_pending": round(total_pending, 2),
        "collection_pct": round(total_received / total_sale_value * 100, 2) if total_sale_value else 0,
        "bookings": plans,
    }


def _generate_installment_schedule(sale_value, booking, plan_type, stage_pct):
    """Generate installment schedule based on plan."""

    schedule = []
    if plan_type == "DP":
        # Down payment: 95% now, 5% on possession
        schedule.append({"stage": "Booking (95%)", "amount": sale_value * 0.95,
                         "received": booking, "due_date": date.today().isoformat(),
                         "paid": booking >= sale_value * 0.95})
        schedule.append({"stage": "Possession (5%)", "amount": sale_value * 0.05,
                         "received": 0, "due_date": "", "paid": False})

    elif plan_type == "CLP":
        # Construction Linked: stages tied to construction progress
        stages = [
            ("Booking", 10), ("Excavation", 5), ("Foundation", 10),
            ("1st Floor Slab", 10), ("3rd Floor Slab", 10),
            ("Brick work", 10), ("Flooring", 10), ("Plastering", 10),
            ("Finishing", 10), ("Possession", 15),
        ]
        for stage_name, pct in stages:
            amount = sale_value * pct / 100
            stage_done = stage_pct >= (stages.index((stage_name, pct)) + 1) * 10
            schedule.append({
                "stage": stage_name, "amount": round(amount, 2),
                "received": amount if stage_done else 0,
                "due_date": "",  # tied to construction stage
                "paid": stage_done,
            })

    elif plan_type == "Flexi":
        # 30% booking, 65% CLP, 5% possession
        schedule.append({"stage": "Booking (30%)", "amount": sale_value * 0.30,
                         "received": booking, "due_date": date.today().isoformat(),
                         "paid": booking >= sale_value * 0.30})
        schedule.append({"stage": "Construction (65%)", "amount": sale_value * 0.65,
                         "received": 0, "due_date": "", "paid": False})
        schedule.append({"stage": "Possession (5%)", "amount": sale_value * 0.05,
                         "received": 0, "due_date": "", "paid": False})

    elif plan_type == "Subvention":
        # Bank pays full to builder, customer pays EMIs post-possession
        schedule.append({"stage": "Bank disbursement (100%)", "amount": sale_value,
                         "received": sale_value, "due_date": date.today().isoformat(),
                         "paid": True})

    return schedule


def _is_overdue(due_date_str):
    if not due_date_str:
        return False
    try:
        dd = datetime.strptime(due_date_str[:10], "%Y-%m-%d").date()
        return date.today() > dd
    except ValueError:
        return False


@requires_feature("industry_real_estate")
def construction_stage_billing(project_id: str, stages: List[Dict]) -> Dict:
    """
    Track construction stage-wise billing.

    stages: [{stage_name, completion_pct, expected_billing_pct,
              actual_billing_pct, amount}]
    """

    total_expected = 0.0
    total_actual = 0.0
    variance = 0.0
    stage_details = []

    for s in stages:
        stage_name = s.get("stage_name", "")
        completion = float(s.get("completion_pct", 0) or 0)
        expected_billing = float(s.get("expected_billing_pct", 0) or 0)
        actual_billing = float(s.get("actual_billing_pct", 0) or 0)
        amount = float(s.get("amount", 0) or 0)

        expected_amt = amount * expected_billing / 100
        actual_amt = amount * actual_billing / 100
        stage_variance = actual_amt - expected_amt

        # Check if billing is ahead/behind completion
        billing_vs_completion = actual_billing - completion

        total_expected += expected_amt
        total_actual += actual_amt
        variance += stage_variance

        stage_details.append({
            "stage_name": stage_name,
            "completion_pct": completion,
            "expected_billing_pct": expected_billing,
            "actual_billing_pct": actual_billing,
            "expected_amount": round(expected_amt, 2),
            "actual_amount": round(actual_amt, 2),
            "variance": round(stage_variance, 2),
            "billing_vs_completion": round(billing_vs_completion, 2),
            "status": (
                "ahead" if billing_vs_completion > 5 else
                "behind" if billing_vs_completion < -5 else
                "on_track"
            ),
        })

    return {
        "project_id": project_id,
        "stages": stage_details,
        "total_expected_billing": round(total_expected, 2),
        "total_actual_billing": round(total_actual, 2),
        "total_variance": round(variance, 2),
        "overall_completion_pct": (
            sum(s["completion_pct"] for s in stage_details) / len(stage_details)
            if stage_details else 0
        ),
    }


@requires_feature("industry_real_estate")
def tds_194ia_calculation(sale_value: float, transaction_date: str) -> Dict:
    """
    Calculate TDS u/s 194-IA on property sale.

    - 1% TDS on sale value if > ₹50,00,000
    - Applicable on residential, commercial, agricultural (within city limits)
    - Buyer is deductor, deductee is seller
    - Form 26QB to be filed within 30 days
    """

    threshold = 5000000
    rate = 0.01

    if sale_value <= threshold:
        return {
            "applicable": False,
            "message": "TDS 194-IA not applicable (sale value <= ₹50L)",
            "sale_value": sale_value,
            "tds_amount": 0,
        }

    tds = sale_value * rate

    return {
        "applicable": True,
        "sale_value": round(sale_value, 2),
        "tds_rate": "1%",
        "tds_amount": round(tds, 2),
        "section": "194-IA",
        "form": "26QB",
        "filing_due": "30 days from end of month of deduction",
        "transaction_date": transaction_date,
        "deductor": "Buyer",
        "deductee": "Seller",
        "notes": [
            "Buyer must deduct 1% TDS before paying seller",
            "File Form 26QB within 30 days",
            "Issue Form 16B (TDS certificate) to seller",
            "Quote TDS in sale deed",
        ],
    }


@requires_feature("industry_real_estate")
def gst_property_calculation(sale_value: float, property_type: str,
                              affordable: bool = False) -> Dict:
    """
    Calculate GST on under-construction property.

    Residential:
      - Affordable (<=₹45L, <=60sqm metro/90sqm non-metro): 1% (no ITC)
      - Non-affordable: 5% (no ITC)
    Commercial: 12% (with ITC)
    Ready-to-move (Occupancy Certificate issued): NO GST
    Land/plot sale: NO GST
    """

    property_type = property_type.lower()

    if property_type in ("plot", "land"):
        return {
            "applicable": False,
            "gst_rate": 0,
            "gst_amount": 0,
            "message": "Land/plot sale is NOT subject to GST",
        }

    if property_type == "ready_to_move":
        return {
            "applicable": False,
            "gst_rate": 0,
            "gst_amount": 0,
            "message": "Ready-to-move property (OC issued) is exempt from GST",
        }

    if property_type == "residential":
        rate = 1 if affordable else 5
    elif property_type == "commercial":
        rate = 12
    else:
        rate = 18  # default

    gst = sale_value * rate / (100 + rate)  # GST inclusive if quoted price

    return {
        "applicable": True,
        "property_type": property_type,
        "affordable": affordable,
        "gst_rate": rate,
        "gst_amount": round(gst, 2),
        "taxable_value": round(sale_value - gst, 2),
        "itc_available": property_type == "commercial",
        "notes": [
            f"GST @{rate}% on under-construction {property_type}",
            "No ITC for residential (affordable & non-affordable)" if property_type == "residential"
            else "ITC available for commercial",
        ],
    }


@requires_feature("industry_real_estate")
def stamp_duty_calculator(sale_value: float, state: str,
                          property_type: str = "residential",
                          gender: str = "male") -> Dict:
    """
    Calculate stamp duty & registration charges by state.

    Approx rates (2024):
      Maharashtra: 5% (women 4%), 1% reg
      Karnataka:   5% (women 4%), 1% reg
      Delhi:       4% (women 6%), 1% reg
      UP:          7% (women 6%), 1% reg
      Tamil Nadu:  7% (women 5%), 4% reg
      Gujarat:     4.9%, 1% reg
    """

    rates = {
        "maharashtra": {"male": 5, "female": 4, "reg": 1},
        "karnataka": {"male": 5, "female": 4, "reg": 1},
        "delhi": {"male": 4, "female": 6, "reg": 1},
        "uttar pradesh": {"male": 7, "female": 6, "reg": 1},
        "tamil nadu": {"male": 7, "female": 5, "reg": 4},
        "gujarat": {"male": 4.9, "female": 4.9, "reg": 1},
        "rajasthan": {"male": 6, "female": 4, "reg": 1},
        "haryana": {"male": 7, "female": 5, "reg": 1},
    }

    state_lower = state.lower()
    rate_data = rates.get(state_lower, {"male": 5, "female": 5, "reg": 1})
    gender_lower = (gender or "male").lower()
    stamp_rate = rate_data.get(gender_lower, rate_data["male"])
    reg_rate = rate_data["reg"]

    stamp_duty = sale_value * stamp_rate / 100
    reg_charge = sale_value * reg_rate / 100
    total = stamp_duty + reg_charge

    return {
        "state": state.title(),
        "property_value": round(sale_value, 2),
        "stamp_duty_rate_pct": stamp_rate,
        "stamp_duty_amount": round(stamp_duty, 2),
        "registration_rate_pct": reg_rate,
        "registration_amount": round(reg_charge, 2),
        "total_charges": round(total, 2),
        "gender_concession_applied": gender_lower == "female" and rate_data.get("female") != rate_data["male"],
        "notes": [
            f"Stamp duty {stamp_rate}% + Reg {reg_rate}% in {state.title()}",
            "Rates vary; verify current rates before payment",
        ],
    }
