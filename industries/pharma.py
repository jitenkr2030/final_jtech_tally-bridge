"""
JTech Tally Bridge - Pharma industry vertical

Pharmaceutical retail & distribution features:
  - Batch-wise stock tracking with mfg/expiry dates
  - MRP compliance (price printing on strips)
  - Schedule H / H1 drug tracking (prescription drugs)
  - Drug license number tracking
  - Expiry alerts (30/60/90 days)
  - Near-expiry stock quarantine workflow
  - GST composition scheme support for pharma

Tier: Enterprise (industry_pharma feature flag)
Market: 40K+ pharmacies in India
"""

from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Schedule H drugs require medical prescription
# Schedule H1 drugs require prescription + record-keeping (antibiotics etc.)
# Schedule X drugs have stricter controls (psychotropic)
SCHEDULE_H_DRUGS = {
    "alprazolam", "diazepam", "lorazepam", "clonazepam",
    "tramadol", "codeine", "morphine", "fentanyl",
    "zolpidem", "phenobarbital",
}

SCHEDULE_H1_DRUGS = {
    # Antibiotics requiring H1 prescription record
    "amoxicillin", "azithromycin", "ciprofloxacin", "levofloxacin",
    "cephalexin", "cefixime", "ofloxacin", "doxycycline",
    "clavulanate", "meropenem", "imipenem",
}

SCHEDULE_X_DRUGS = {
    "alprazolam_high_dose", "ketamine", "phentermine",
}


def classify_drug(item_name: str) -> Dict[str, str]:
    """
    Classify a pharma item by Schedule (H / H1 / X / None).

    Returns:
        {"schedule": "H1"|"H"|"X"|"OTC",
         "requires_prescription": bool,
         "requires_record_keeping": bool}
    """

    name_lower = (item_name or "").lower().strip()

    if any(d in name_lower for d in SCHEDULE_X_DRUGS):
        return {
            "schedule": "X",
            "requires_prescription": True,
            "requires_record_keeping": True,
            "warning": "Schedule X - psychotropic, strict record-keeping",
        }
    if any(d in name_lower for d in SCHEDULE_H1_DRUGS):
        return {
            "schedule": "H1",
            "requires_prescription": True,
            "requires_record_keeping": True,
            "warning": "Schedule H1 - antibiotic, prescription + record copy",
        }
    if any(d in name_lower for d in SCHEDULE_H_DRUGS):
        return {
            "schedule": "H",
            "requires_prescription": True,
            "requires_record_keeping": False,
            "warning": "Schedule H - prescription required",
        }
    return {
        "schedule": "OTC",
        "requires_prescription": False,
        "requires_record_keeping": False,
        "warning": "",
    }


@requires_feature("industry_pharma")
def track_batches(stock_items: List[dict]) -> Dict[str, List[dict]]:
    """
    Track batch-wise stock with mfg/expiry dates.

    Input: stock_items from Tally with batch details
    Output: dict grouped by stock_item -> list of batches
    """

    grouped = {}
    for item in stock_items:
        name = item.get("name") or item.get("stock_item", "")
        batch = item.get("batch") or item.get("batch_no", "")
        mfg = item.get("mfg_date") or item.get("manufacturing_date", "")
        exp = item.get("expiry_date") or item.get("exp_date", "")
        mrp = float(item.get("mrp", 0) or 0)
        qty = float(item.get("qty", 0) or 0)
        rate = float(item.get("rate", 0) or 0)

        batch_info = {
            "batch_no": batch,
            "mfg_date": mfg,
            "expiry_date": exp,
            "mrp": mrp,
            "qty": qty,
            "rate": rate,
            "value": qty * rate,
            "days_to_expiry": _days_until(exp),
            "status": _batch_status(exp),
        }

        grouped.setdefault(name, []).append(batch_info)

    return grouped


def _days_until(exp_date_str: str) -> Optional[int]:
    """Compute days from today to expiry. None if parse fails."""

    if not exp_date_str:
        return None
    try:
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d"):
            try:
                exp_date = datetime.strptime(exp_date_str, fmt).date()
                return (exp_date - date.today()).days
            except ValueError:
                continue
    except Exception:
        pass
    return None


def _batch_status(exp_date_str: str) -> str:
    """Return batch status: expired/near_expiry/valid."""

    days = _days_until(exp_date_str)
    if days is None:
        return "unknown"
    if days < 0:
        return "expired"
    if days <= 30:
        return "critical_30d"
    if days <= 60:
        return "warning_60d"
    if days <= 90:
        return "warning_90d"
    return "valid"


@requires_feature("industry_pharma")
def expiry_alerts(stock_items: List[dict],
                  alert_window_days: int = 60) -> List[dict]:
    """
    Generate expiry alerts for batches expiring within `alert_window_days`.

    Returns list of alert dicts sorted by days-to-expiry ascending.
    """

    grouped = track_batches.__wrapped__(stock_items) if hasattr(track_batches, "__wrapped__") else _track_batches_raw(stock_items)

    alerts = []
    for item_name, batches in grouped.items():
        for batch in batches:
            if batch["days_to_expiry"] is None:
                continue
            if batch["days_to_expiry"] <= alert_window_days:
                alerts.append({
                    "item": item_name,
                    "batch_no": batch["batch_no"],
                    "expiry_date": batch["expiry_date"],
                    "days_to_expiry": batch["days_to_expiry"],
                    "status": batch["status"],
                    "qty": batch["qty"],
                    "value": batch["value"],
                    "action": _expiry_action(batch["status"], batch["qty"]),
                })

    alerts.sort(key=lambda a: (a["days_to_expiry"] if a["days_to_expiry"] else 9999))
    return alerts


def _track_batches_raw(stock_items):
    """Raw batch tracking without tier check (used internally)."""

    grouped = {}
    for item in stock_items:
        name = item.get("name") or item.get("stock_item", "")
        batch = item.get("batch") or item.get("batch_no", "")
        mfg = item.get("mfg_date") or item.get("manufacturing_date", "")
        exp = item.get("expiry_date") or item.get("exp_date", "")
        mrp = float(item.get("mrp", 0) or 0)
        qty = float(item.get("qty", 0) or 0)
        rate = float(item.get("rate", 0) or 0)
        grouped.setdefault(name, []).append({
            "batch_no": batch,
            "mfg_date": mfg,
            "expiry_date": exp,
            "mrp": mrp,
            "qty": qty,
            "rate": rate,
            "value": qty * rate,
            "days_to_expiry": _days_until(exp),
            "status": _batch_status(exp),
        })
    return grouped


def _expiry_action(status: str, qty: float) -> str:
    """Recommended action based on expiry status."""

    actions = {
        "expired": "QUARANTINE - destroy or return to manufacturer",
        "critical_30d": "URGENT - sell at discount or return",
        "warning_60d": "PRIORITY - push sales, discount scheme",
        "warning_90d": "MONITOR - normal sales priority",
        "valid": "OK",
        "unknown": "VERIFY - update batch dates",
    }
    return actions.get(status, "REVIEW")


@requires_feature("industry_pharma")
def mrp_compliance_check(stock_items: List[dict]) -> Dict:
    """
    Check MRP compliance as per Legal Metrology Act:
      - MRP printed on pack
      - MRP >= rate (selling price cannot exceed MRP)
      - Manufacturing date present
      - Expiry/best-before date present

    Returns dict of violations grouped by item.
    """

    violations = []
    for item in stock_items:
        name = item.get("name") or item.get("stock_item", "")
        mrp = float(item.get("mrp", 0) or 0)
        rate = float(item.get("rate", 0) or 0)
        mfg = item.get("mfg_date") or ""
        exp = item.get("expiry_date") or ""

        issues = []
        if mrp <= 0:
            issues.append("MRP not set")
        if mrp > 0 and rate > mrp:
            issues.append(f"Selling rate ₹{rate:.2f} exceeds MRP ₹{mrp:.2f}")
        if not mfg:
            issues.append("Manufacturing date missing")
        if not exp:
            issues.append("Expiry date missing")

        if issues:
            violations.append({
                "item": name,
                "issues": issues,
                "mrp": mrp,
                "rate": rate,
                "severity": "high" if "exceeds MRP" in " ".join(issues) else "medium",
            })

    return {
        "total_items_checked": len(stock_items),
        "violations_count": len(violations),
        "violations": violations,
        "compliance_pct": (
            ((len(stock_items) - len(violations)) / len(stock_items) * 100)
            if stock_items else 0
        ),
    }


@requires_feature("industry_pharma")
def schedule_h_h1_register(vouchers: List[dict]) -> Dict:
    """
    Build Schedule H/H1 drug sale register for compliance audit.

    Input: sales vouchers with line items
    Output: register of H/H1 drug sales with patient/prescriber info
    """

    register = []
    for v in vouchers:
        vno = v.get("voucher_number", "")
        vdate = v.get("date", "")
        customer = v.get("party_name", "") or v.get("customer", "")

        for line in v.get("line_items") or v.get("inventory_entries") or []:
            item_name = line.get("stock_item", "") or line.get("item", "")
            qty = float(line.get("qty", 0) or 0)
            rate = float(line.get("rate", 0) or 0)

            classification = classify_drug(item_name)
            if classification["schedule"] in ("H", "H1", "X"):
                register.append({
                    "voucher_no": vno,
                    "date": vdate,
                    "customer": customer,
                    "drug_name": item_name,
                    "schedule": classification["schedule"],
                    "qty": qty,
                    "rate": rate,
                    "amount": qty * rate,
                    "prescription_required": classification["requires_prescription"],
                    "record_keeping_required": classification["requires_record_keeping"],
                    "prescriber_name": "",  # to be filled from prescription
                    "prescriber_reg_no": "",
                    "patient_name": "",
                    "warning": classification.get("warning", ""),
                })

    return {
        "register_entries": len(register),
        "schedule_h_sales": sum(1 for r in register if r["schedule"] == "H"),
        "schedule_h1_sales": sum(1 for r in register if r["schedule"] == "H1"),
        "schedule_x_sales": sum(1 for r in register if r["schedule"] == "X"),
        "total_value_h_h1": sum(r["amount"] for r in register),
        "register": register,
    }


@requires_feature("industry_pharma")
def drug_license_tracker(company_info: dict) -> Dict:
    """
    Track drug license numbers and expiry dates.

    Wholesale license (Form 20B/21B), Retail license (Form 20A/21A)
    must be renewed every 5 years.
    """

    licenses = company_info.get("drug_licenses") or []

    alerts = []
    for lic in licenses:
        lic_no = lic.get("license_no", "")
        lic_type = lic.get("type", "retail")  # retail/wholesale/manufacturing
        expiry = lic.get("expiry_date", "")
        days = _days_until(expiry) if expiry else None

        status = "valid"
        action = ""
        if days is not None:
            if days < 0:
                status = "expired"
                action = "STOP all sales - license expired, apply for renewal immediately"
            elif days <= 90:
                status = "renewal_due"
                action = f"Apply for renewal (expires in {days} days)"
            elif days <= 180:
                status = "renewal_warning"
                action = f"Plan renewal (expires in {days} days)"

        alerts.append({
            "license_no": lic_no,
            "type": lic_type,
            "expiry_date": expiry,
            "days_to_expiry": days,
            "status": status,
            "action": action,
        })

    return {
        "total_licenses": len(licenses),
        "expired": sum(1 for a in alerts if a["status"] == "expired"),
        "renewal_due": sum(1 for a in alerts if a["status"] == "renewal_due"),
        "renewal_warning": sum(1 for a in alerts if a["status"] == "renewal_warning"),
        "licenses": alerts,
    }


@requires_feature("industry_pharma")
def generate_pharma_dashboard(stock_items: List[dict],
                              vouchers: List[dict]) -> Dict:
    """
    Generate complete pharma dashboard:
      - Batch status summary
      - Expiry alerts count
      - Schedule H/H1 sales summary
      - MRP compliance status
      - Top near-expiry items
    """

    batch_summary = track_batches.__wrapped__(stock_items) if hasattr(track_batches, "__wrapped__") else _track_batches_raw(stock_items)

    # Status counts
    status_counts = {"valid": 0, "warning_90d": 0, "warning_60d": 0,
                     "critical_30d": 0, "expired": 0, "unknown": 0}
    near_expiry_value = 0.0
    expired_value = 0.0
    for batches in batch_summary.values():
        for b in batches:
            status_counts[b["status"]] = status_counts.get(b["status"], 0) + 1
            if b["status"] == "expired":
                expired_value += b["value"]
            elif b["status"] in ("critical_30d", "warning_60d"):
                near_expiry_value += b["value"]

    # Schedule H/H1 sales
    h_h1_register = schedule_h_h1_register.__wrapped__(vouchers) if hasattr(schedule_h_h1_register, "__wrapped__") else _schedule_h_h1_raw(vouchers)

    # MRP compliance
    mrp_check = mrp_compliance_check.__wrapped__(stock_items) if hasattr(mrp_compliance_check, "__wrapped__") else _mrp_compliance_raw(stock_items)

    return {
        "batch_status_summary": status_counts,
        "near_expiry_stock_value": near_expiry_value,
        "expired_stock_value": expired_value,
        "schedule_h_h1_summary": {
            "total_register_entries": h_h1_register["register_entries"],
            "schedule_h_sales": h_h1_register["schedule_h_sales"],
            "schedule_h1_sales": h_h1_register["schedule_h1_sales"],
            "total_value": h_h1_register["total_value_h_h1"],
        },
        "mrp_compliance": {
            "compliance_pct": mrp_check["compliance_pct"],
            "violations": mrp_check["violations_count"],
        },
        "top_near_expiry_items": sorted(
            [
                {
                    "item": name,
                    "batch": b["batch_no"],
                    "days": b["days_to_expiry"],
                    "qty": b["qty"],
                    "value": b["value"],
                }
                for name, batches in batch_summary.items()
                for b in batches
                if b["days_to_expiry"] is not None and b["days_to_expiry"] <= 60
            ],
            key=lambda x: x["days"],
        )[:10],
    }


def _schedule_h_h1_raw(vouchers):
    """Raw version without tier check."""
    register = []
    for v in vouchers:
        vno = v.get("voucher_number", "")
        vdate = v.get("date", "")
        customer = v.get("party_name", "") or v.get("customer", "")
        for line in v.get("line_items") or v.get("inventory_entries") or []:
            item_name = line.get("stock_item", "") or line.get("item", "")
            qty = float(line.get("qty", 0) or 0)
            rate = float(line.get("rate", 0) or 0)
            classification = classify_drug(item_name)
            if classification["schedule"] in ("H", "H1", "X"):
                register.append({
                    "voucher_no": vno,
                    "date": vdate,
                    "customer": customer,
                    "drug_name": item_name,
                    "schedule": classification["schedule"],
                    "qty": qty,
                    "rate": rate,
                    "amount": qty * rate,
                    "prescription_required": classification["requires_prescription"],
                    "record_keeping_required": classification["requires_record_keeping"],
                    "warning": classification.get("warning", ""),
                })
    return {
        "register_entries": len(register),
        "schedule_h_sales": sum(1 for r in register if r["schedule"] == "H"),
        "schedule_h1_sales": sum(1 for r in register if r["schedule"] == "H1"),
        "schedule_x_sales": sum(1 for r in register if r["schedule"] == "X"),
        "total_value_h_h1": sum(r["amount"] for r in register),
        "register": register,
    }


def _mrp_compliance_raw(stock_items):
    violations = []
    for item in stock_items:
        name = item.get("name") or item.get("stock_item", "")
        mrp = float(item.get("mrp", 0) or 0)
        rate = float(item.get("rate", 0) or 0)
        mfg = item.get("mfg_date") or ""
        exp = item.get("expiry_date") or ""
        issues = []
        if mrp <= 0:
            issues.append("MRP not set")
        if mrp > 0 and rate > mrp:
            issues.append(f"Selling rate ₹{rate:.2f} exceeds MRP ₹{mrp:.2f}")
        if not mfg:
            issues.append("Manufacturing date missing")
        if not exp:
            issues.append("Expiry date missing")
        if issues:
            violations.append({
                "item": name,
                "issues": issues,
                "mrp": mrp,
                "rate": rate,
                "severity": "high" if "exceeds MRP" in " ".join(issues) else "medium",
            })
    return {
        "total_items_checked": len(stock_items),
        "violations_count": len(violations),
        "violations": violations,
        "compliance_pct": (
            ((len(stock_items) - len(violations)) / len(stock_items) * 100)
            if stock_items else 0
        ),
    }
