"""
JTech Tally Bridge - Education industry vertical

Schools/colleges/coaching institutes features:
  - Fee management (term-wise, installments, concessions)
  - Scholarship tracking (govt/private scholarships offset)
  - Staff payroll (auto salary vouchers)
  - Student ledger (per-student receivable tracking)
  - Hostel & transport fees
  - Donations & corpus fund tracking
  - GST on commercial training (non-formal education is exempt)

Tier: Business (industry_education feature flag)
Market: 10K+ schools/colleges in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_education")
def fee_management(students: List[Dict],
                   fee_structure: Dict,
                   academic_year: str) -> Dict:
    """
    Generate fee receivables per student for an academic year.

    fee_structure: {
        "tuition": {"amount": 12000, "installments": 4, "due_months": ["04", "07", "10", "01"]},
        "hostel": {"amount": 30000, "installments": 2, "due_months": ["04", "10"]},
        "transport": {"amount": 8000, "installments": 2, "due_months": ["04", "10"]},
        "exam": {"amount": 1500, "installments": 1, "due_months": ["09"]},
        "library": {"amount": 500, "installments": 1, "due_months": ["04"]},
    }
    """

    student_records = []
    total_billing = 0.0
    total_concession = 0.0
    total_paid = 0.0
    total_outstanding = 0.0

    for s in students:
        sid = s.get("student_id", "")
        name = s.get("name", "")
        class_name = s.get("class", "")
        section = s.get("section", "")
        concession_pct = float(s.get("concession_pct", 0) or 0)
        scholarship = float(s.get("scholarship_amount", 0) or 0)

        # Build fee schedule
        schedule = []
        student_total = 0.0
        student_concession = 0.0
        student_paid = 0.0

        for fee_type, config in fee_structure.items():
            amount = float(config.get("amount", 0) or 0)
            installments = int(config.get("installments", 1) or 1)
            due_months = config.get("due_months", ["04"])

            per_installment = amount / installments
            concession_amount = per_installment * concession_pct / 100
            net_per_installment = per_installment - concession_amount

            for i in range(installments):
                month = due_months[i] if i < len(due_months) else due_months[-1]
                due_date = f"{academic_year}-{month}-15" if int(month) >= 4 else \
                    f"{int(academic_year)+1}-{month}-15"

                paid = float(s.get(f"{fee_type}_paid_{i+1}", 0) or 0)
                student_paid += paid

                schedule.append({
                    "fee_type": fee_type,
                    "installment_no": i + 1,
                    "due_date": due_date,
                    "gross_amount": round(per_installment, 2),
                    "concession": round(concession_amount, 2),
                    "net_amount": round(net_per_installment, 2),
                    "paid": round(paid, 2),
                    "balance": round(net_per_installment - paid, 2),
                    "status": "paid" if paid >= net_per_installment else
                              "partial" if paid > 0 else "unpaid",
                    "overdue": _is_overdue(due_date),
                })

                student_total += per_installment
                student_concession += concession_amount

        # Apply scholarship offset
        net_after_scholarship = student_total - student_concession - scholarship
        student_outstanding = net_after_scholarship - student_paid

        student_records.append({
            "student_id": sid,
            "name": name,
            "class": class_name,
            "section": section,
            "academic_year": academic_year,
            "gross_annual_fee": round(student_total, 2),
            "concession_amount": round(student_concession, 2),
            "scholarship_offset": round(scholarship, 2),
            "net_fee": round(net_after_scholarship, 2),
            "amount_paid": round(student_paid, 2),
            "outstanding": round(student_outstanding, 2),
            "fee_schedule": schedule,
        })

        total_billing += student_total
        total_concession += student_concession
        total_paid += student_paid
        total_outstanding += student_outstanding

    return {
        "academic_year": academic_year,
        "total_students": len(students),
        "total_billing": round(total_billing, 2),
        "total_concession": round(total_concession, 2),
        "total_paid": round(total_paid, 2),
        "total_outstanding": round(total_outstanding, 2),
        "collection_efficiency_pct": round(
            total_paid / (total_billing - total_concession) * 100, 2
        ) if (total_billing - total_concession) else 0,
        "students": student_records,
        "overdue_count": sum(
            1 for s in student_records
            for f in s["fee_schedule"] if f["overdue"]
        ),
    }


def _is_overdue(due_date_str: str) -> bool:
    if not due_date_str:
        return False
    try:
        dd = datetime.strptime(due_date_str[:10], "%Y-%m-%d").date()
        return date.today() > dd
    except ValueError:
        return False


@requires_feature("industry_education")
def scholarship_tracking(scholarships: List[Dict]) -> Dict:
    """
    Track government and private scholarships.

    Scholarships:
      - Pre-Matric (SC/ST/OBC)
      - Post-Matric (SC/ST/OBC)
      - Means-cum-Merit
      - Central Sector Scheme
      - Private (Tata, Reliance, etc.)
    """

    summary = {
        "total_scholarships": len(scholarships),
        "total_amount": 0.0,
        "disbursed": 0.0,
        "pending": 0.0,
        "by_scheme": {},
        "by_class": {},
        "scholarships": [],
    }

    for sch in scholarships:
        student = sch.get("student_name", "")
        scheme = sch.get("scheme", "unknown")
        amount = float(sch.get("amount", 0) or 0)
        status = sch.get("status", "pending")
        class_name = sch.get("class", "")
        sanctioned = sch.get("sanctioned_date", "")
        disbursed_amt = float(sch.get("disbursed_amount", 0) or 0)
        pending_amt = amount - disbursed_amt

        summary["total_amount"] += amount
        summary["disbursed"] += disbursed_amt
        summary["pending"] += pending_amt

        summary["by_scheme"].setdefault(scheme, {"count": 0, "amount": 0.0, "disbursed": 0.0})
        summary["by_scheme"][scheme]["count"] += 1
        summary["by_scheme"][scheme]["amount"] += amount
        summary["by_scheme"][scheme]["disbursed"] += disbursed_amt

        summary["by_class"].setdefault(class_name, {"count": 0, "amount": 0.0})
        summary["by_class"][class_name]["count"] += 1
        summary["by_class"][class_name]["amount"] += amount

        summary["scholarships"].append({
            "student": student,
            "class": class_name,
            "scheme": scheme,
            "amount": round(amount, 2),
            "disbursed": round(disbursed_amt, 2),
            "pending": round(pending_amt, 2),
            "status": status,
            "sanctioned_date": sanctioned,
        })

    summary["total_amount"] = round(summary["total_amount"], 2)
    summary["disbursed"] = round(summary["disbursed"], 2)
    summary["pending"] = round(summary["pending"], 2)
    summary["by_scheme"] = {
        k: {kk: round(vv, 2) if isinstance(vv, float) else vv
            for kk, vv in v.items()}
        for k, v in summary["by_scheme"].items()
    }

    return summary


@requires_feature("industry_education")
def staff_payroll(staff: List[Dict], pay_period: str,
                  write_to_tally: bool = False,
                  confirm_write: bool = True) -> Dict:
    """
    Generate staff payroll with auto salary vouchers.

    staff: [{
        "name": "...", "employee_id": "...",
        "basic": 25000, "hra": 10000, "da": 5000,
        "conveyance": 2000, "special": 3000,
        "pf": 3000, "prof_tax": 200, "tds": 2500,
        "bank_account": "..."
    }]
    pay_period: "YYYY-MM"
    """

    payroll_records = []
    total_gross = 0.0
    total_deductions = 0.0
    total_net = 0.0
    total_pf = 0.0
    total_tds = 0.0
    total_pt = 0.0

    for s in staff:
        basic = float(s.get("basic", 0) or 0)
        hra = float(s.get("hra", 0) or 0)
        da = float(s.get("da", 0) or 0)
        conveyance = float(s.get("conveyance", 0) or 0)
        special = float(s.get("special", 0) or 0)
        gross = basic + hra + da + conveyance + special

        pf = float(s.get("pf", 0) or basic * 0.12)  # default 12% of basic
        pt = float(s.get("prof_tax", 0) or 200)  # default ₹200
        tds = float(s.get("tds", 0) or 0)
        deductions = pf + pt + tds
        net = gross - deductions

        total_gross += gross
        total_deductions += deductions
        total_net += net
        total_pf += pf
        total_tds += tds
        total_pt += pt

        payroll_records.append({
            "employee_id": s.get("employee_id", ""),
            "name": s.get("name", ""),
            "earnings": {
                "basic": round(basic, 2),
                "hra": round(hra, 2),
                "da": round(da, 2),
                "conveyance": round(conveyance, 2),
                "special": round(special, 2),
                "gross": round(gross, 2),
            },
            "deductions": {
                "pf": round(pf, 2),
                "prof_tax": round(pt, 2),
                "tds": round(tds, 2),
                "total": round(deductions, 2),
            },
            "net_pay": round(net, 2),
            "bank_account": s.get("bank_account", ""),
            "pay_period": pay_period,
        })

    payroll_summary = {
        "pay_period": pay_period,
        "total_staff": len(staff),
        "total_gross": round(total_gross, 2),
        "total_deductions": round(total_deductions, 2),
        "total_net_pay": round(total_net, 2),
        "total_pf_payable": round(total_pf, 2),
        "total_tds_payable": round(total_tds, 2),
        "total_pt_payable": round(total_pt, 2),
        "payroll_records": payroll_records,
    }

    if write_to_tally:
        from core.tally_writer import build_payment_voucher, create_vouchers_batch

        vdate = datetime.now().strftime("%Y%m%d")
        vouchers = []
        for r in payroll_records:
            voucher = build_payment_voucher(
                voucher_number=f"SAL-{pay_period}-{r['employee_id']}",
                voucher_date=vdate,
                party_name=r["name"][:50],
                amount=r["net_pay"],
                bank_ledger="Salary Payable",
                narration=f"Salary {pay_period} - {r['name']} (Net: ₹{r['net_pay']:.2f})",
            )
            vouchers.append(voucher)

        result = create_vouchers_batch(
            vouchers, dry_run=False, confirm=confirm_write,
        )
        payroll_summary["tally_write_result"] = result

    return payroll_summary


@requires_feature("industry_education")
def student_ledger(student_id: str, transactions: List[Dict]) -> Dict:
    """
    Generate per-student ledger statement.

    transactions: [{date, type: "fee"/"payment"/"concession"/"scholarship",
                    description, debit, credit}]
    """

    running_balance = 0.0
    entries = []
    total_debit = 0.0
    total_credit = 0.0

    for txn in transactions:
        debit = float(txn.get("debit", 0) or 0)
        credit = float(txn.get("credit", 0) or 0)
        running_balance += debit - credit
        total_debit += debit
        total_credit += credit

        entries.append({
            "date": txn.get("date", ""),
            "type": txn.get("type", ""),
            "description": txn.get("description", ""),
            "debit": round(debit, 2),
            "credit": round(credit, 2),
            "balance": round(running_balance, 2),
        })

    return {
        "student_id": student_id,
        "opening_balance": 0.0,
        "total_debit": round(total_debit, 2),
        "total_credit": round(total_credit, 2),
        "closing_balance": round(running_balance, 2),
        "entry_count": len(entries),
        "transactions": entries,
    }


@requires_feature("industry_education")
def donation_tracker(donations: List[Dict]) -> Dict:
    """
    Track donations and corpus fund contributions.

    Donations to educational institutions are eligible for 80G deduction.
    """

    summary = {
        "total_donations": len(donations),
        "total_amount": 0.0,
        "by_purpose": {},
        "by_donor_type": {"individual": 0.0, "corporate": 0.0, "alumni": 0.0, "govt": 0.0},
        "80g_eligible_amount": 0.0,
        "donations": [],
    }

    for d in donations:
        donor = d.get("donor_name", "")
        amount = float(d.get("amount", 0) or 0)
        purpose = d.get("purpose", "general")
        donor_type = d.get("donor_type", "individual").lower()
        pan = d.get("donor_pan", "")
        is_80g = d.get("80g_eligible", True)
        date_str = d.get("date", "")

        summary["total_amount"] += amount
        if is_80g:
            summary["80g_eligible_amount"] += amount

        summary["by_purpose"].setdefault(purpose, 0.0)
        summary["by_purpose"][purpose] += amount

        if donor_type in summary["by_donor_type"]:
            summary["by_donor_type"][donor_type] += amount

        summary["donations"].append({
            "date": date_str,
            "donor": donor,
            "donor_pan": pan,
            "donor_type": donor_type,
            "amount": round(amount, 2),
            "purpose": purpose,
            "80g_eligible": is_80g,
            "receipt_no": d.get("receipt_no", ""),
        })

    summary["total_amount"] = round(summary["total_amount"], 2)
    summary["80g_eligible_amount"] = round(summary["80g_eligible_amount"], 2)
    summary["by_purpose"] = {k: round(v, 2) for k, v in summary["by_purpose"].items()}
    summary["by_donor_type"] = {k: round(v, 2) for k, v in summary["by_donor_type"].items()}

    return summary
