"""
JTech Tally Bridge - Tests for industry verticals

Tests core functionality of all 8 industry modules without requiring
enterprise tier (uses raw helper functions to bypass decorator).
"""

import sys
import os
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# === Pharma ===

def test_pharma_classify_drug():
    from industries.pharma import classify_drug

    # Schedule H1 (antibiotics)
    result = classify_drug("Amoxicillin 500mg")
    assert result["schedule"] == "H1"
    assert result["requires_prescription"] is True
    assert result["requires_record_keeping"] is True

    # Schedule H (sleeping pills)
    result = classify_drug("Alprazolam 0.5mg")
    assert result["schedule"] == "H"
    assert result["requires_prescription"] is True

    # OTC (over-the-counter)
    result = classify_drug("Paracetamol 500mg")
    assert result["schedule"] == "OTC"
    assert result["requires_prescription"] is False


def test_pharma_batch_tracking():
    from industries.pharma import _track_batches_raw, _batch_status, _days_until

    stock = [
        {"name": "Crocin", "batch": "B001", "mfg_date": "2024-01-15",
         "expiry_date": "2026-01-15", "mrp": 25, "qty": 100, "rate": 18},
        {"name": "Crocin", "batch": "B002", "mfg_date": "2024-06-01",
         "expiry_date": "2026-06-01", "mrp": 25, "qty": 50, "rate": 18},
        {"name": "Azee", "batch": "B003", "mfg_date": "2024-06-01",
         "expiry_date": "2026-06-01", "mrp": 80, "qty": 50, "rate": 65},
    ]
    grouped = _track_batches_raw(stock)
    assert "Crocin" in grouped
    assert len(grouped["Crocin"]) == 2
    assert "Azee" in grouped

    # Test status
    assert _batch_status("2020-01-01") == "expired"
    assert _batch_status("2099-12-31") == "valid"

    # Test days_until
    assert _days_until("2099-12-31") > 0
    assert _days_until("2020-01-01") < 0
    assert _days_until("") is None


def test_pharma_mrp_compliance():
    from industries.pharma import _mrp_compliance_raw

    stock = [
        {"name": "Crocin", "mrp": 25, "rate": 18, "mfg_date": "2024-01-15",
         "expiry_date": "2026-01-15"},  # OK
        {"name": "Dolo", "mrp": 30, "rate": 35, "mfg_date": "2024-01-15",
         "expiry_date": "2026-01-15"},  # rate > MRP violation
        {"name": "NoMRP", "mrp": 0, "rate": 10, "mfg_date": "",
         "expiry_date": ""},  # MRP missing
    ]
    result = _mrp_compliance_raw(stock)
    assert result["total_items_checked"] == 3
    assert result["violations_count"] == 2  # Dolo + NoMRP
    assert result["compliance_pct"] < 100


# === Retail ===

def test_retail_ean13_checksum():
    from industries.retail import _ean13_checksum, _upc_checksum

    # EAN-13: India prefix 890
    cs = _ean13_checksum("890123456789")
    assert isinstance(cs, int) and 0 <= cs <= 9

    # UPC-A
    cs = _upc_checksum("01234567890")
    assert isinstance(cs, int) and 0 <= cs <= 9

    # Invalid input returns 0
    assert _ean13_checksum("invalid") == 0
    assert _ean13_checksum("") == 0


def test_retail_loyalty_tier():
    from industries.retail import _loyalty_tier

    assert _loyalty_tier(150000) == "Platinum"
    assert _loyalty_tier(75000) == "Gold"
    assert _loyalty_tier(25000) == "Silver"
    assert _loyalty_tier(5000) == "Bronze"


# === Manufacturing ===

def test_manufacturing_bom():
    from industries.manufacturing import manage_bom

    components = [
        {"item": "Steel rod", "qty": 2, "rate": 50},
        {"item": "Plastic cap", "qty": 1, "rate": 20},
    ]
    bom = manage_bom.__wrapped__(
        "Widget A", components,
        labour_cost=100, overhead_rate_per_hour=200, machine_hours=0.5,
    )
    assert bom["material_cost"] == 120.0
    assert bom["labour_cost"] == 100.0
    assert bom["overhead_cost"] == 100.0
    assert bom["total_standard_cost"] == 320.0
    assert bom["component_count"] == 2


def test_manufacturing_job_costing():
    from industries.manufacturing import job_costing

    result = job_costing.__wrapped__(
        "JOB-001", "Custom Steel Frame", "ABC Corp",
        direct_materials=[{"item": "Steel", "amount": 5000}],
        direct_labour=[{"worker": "Ravi", "amount": 1500}],
        machine_hours=8, overhead_rate=200, quoted_price=10000,
    )
    assert result["total_job_cost"] == 5000 + 1500 + (8 * 200)
    assert result["total_job_cost"] == 8100
    assert result["profit_loss"] == 10000 - 8100
    assert result["status"] == "profitable"


# === Construction ===

def test_construction_tds_rate():
    from industries.construction import _tds_rate

    assert _tds_rate("194C") == 1.0
    assert _tds_rate("194J") == 10.0
    assert _tds_rate("194H") == 5.0
    assert _tds_rate("unknown_section") == 1.0  # default


def test_construction_create_project():
    from industries.construction import create_project

    project = create_project.__wrapped__(
        "PROJ-001", "Bridge", "Govt MH",
        contract_value=10000000,
        start_date="2024-04-01", end_date="2026-03-31",
        retention_pct=5, tds_section="194C",
    )
    assert project["retention_amount"] == 500000.0
    assert project["tds_rate"] == 1.0


def test_construction_boq():
    from industries.construction import bill_of_quantities

    items = [
        {"description": "Excavation", "unit": "cum", "qty": 100,
         "rate": 250, "category": "civil"},
        {"description": "Wiring", "unit": "m", "qty": 500,
         "rate": 50, "category": "electrical"},
    ]
    boq = bill_of_quantities.__wrapped__("PROJ-001", items)
    assert boq["total_boq_value"] == 25000 + 25000
    assert "civil" in boq["category_totals"]
    assert boq["category_totals"]["civil"] == 25000


# === Education ===

def test_education_overdue():
    from industries.education import _is_overdue

    assert _is_overdue("2020-01-01") is True
    assert _is_overdue("2099-12-31") is False
    assert _is_overdue("") is False
    assert _is_overdue("invalid") is False


def test_education_scholarship():
    from industries.education import scholarship_tracking

    sch = [
        {"student_name": "Rahul", "scheme": "Post-Matric SC",
         "amount": 12000, "class": "10", "disbursed_amount": 12000,
         "status": "disbursed"},
        {"student_name": "Anita", "scheme": "Pre-Matric OBC",
         "amount": 5000, "class": "8", "disbursed_amount": 0,
         "status": "pending"},
    ]
    result = scholarship_tracking.__wrapped__(sch)
    assert result["total_amount"] == 17000
    assert result["disbursed"] == 12000
    assert result["pending"] == 5000
    assert len(result["by_scheme"]) == 2


# === Healthcare ===

def test_healthcare_billing():
    from industries.healthcare import _billing_raw

    visits = [
        {"patient_id": "P001", "patient_name": "Rahul",
         "visit_type": "opd", "department": "general",
         "doctor_name": "Dr. Sharma",
         "consultation_fee": 500, "procedure_charges": 0,
         "lab_charges": 300, "pharmacy_charges": 200, "room_charges": 0,
         "insurance": {"claim_amount": 0, "status": "cash"}},
        {"patient_id": "P002", "patient_name": "Sita",
         "visit_type": "ipd", "department": "cardiology",
         "doctor_name": "Dr. Mehta",
         "consultation_fee": 1000, "procedure_charges": 50000,
         "lab_charges": 5000, "pharmacy_charges": 8000, "room_charges": 15000,
         "insurance": {"claim_amount": 60000, "status": "pending"}},
    ]
    result = _billing_raw(visits)
    assert result["total_visits"] == 2
    assert result["opd_visits"] == 1
    assert result["ipd_visits"] == 1
    assert result["by_revenue_type"]["consultation"] == 1500
    assert result["by_revenue_type"]["procedure"] == 50000
    assert result["insurance_claims"]["pending"] == 60000


# === Logistics ===

def test_logistics_trip_costing():
    from industries.logistics import trip_costing

    trips = [{
        "trip_id": "T001", "vehicle_no": "MH12AB1234", "driver_name": "Suresh",
        "origin": "Mumbai", "destination": "Pune", "distance_km": 150,
        "freight_revenue": 12000,
        "expenses": {"diesel": 3000, "toll": 500, "fastag": 300,
                     "driver_allowance": 500, "maintenance": 200,
                     "loading_unloading": 200, "other": 100},
        "diesel_litres": 25,
    }]
    result = trip_costing.__wrapped__(trips)
    assert result["total_revenue"] == 12000
    assert result["total_km"] == 150
    assert result["trips"][0]["mileage_kmpl"] == 6.0
    assert result["trips"][0]["profit"] == 12000 - 4800  # 7200


def test_logistics_fuel_tracking():
    from industries.logistics import fuel_tracking

    entries = [
        {"vehicle_no": "MH12AB1234", "date": "2024-12-01", "litres": 50,
         "amount": 4500, "odometer_km": 10000, "fuel_station": "HP"},
        {"vehicle_no": "MH12AB1234", "date": "2024-12-15", "litres": 60,
         "amount": 5400, "odometer_km": 11000, "fuel_station": "IOCL"},
    ]
    result = fuel_tracking.__wrapped__(entries)
    assert result["total_litres"] == 110.0
    assert result["total_amount"] == 9900.0
    assert len(result["by_vehicle"]) == 1
    v = result["by_vehicle"][0]
    assert v["total_litres"] == 110.0
    # Distance 11000-10000 = 1000 km, mileage = 1000/110 = 9.09
    assert v["mileage_kmpl"] > 9 and v["mileage_kmpl"] < 10


# === Real Estate ===

def test_realestate_tds_194ia_above_threshold():
    from industries.real_estate import tds_194ia_calculation

    # Above 50L threshold
    result = tds_194ia_calculation.__wrapped__(8000000, "2024-12-01")
    assert result["applicable"] is True
    assert result["tds_amount"] == 80000
    assert result["section"] == "194-IA"
    assert result["form"] == "26QB"


def test_realestate_tds_194ia_below_threshold():
    from industries.real_estate import tds_194ia_calculation

    result = tds_194ia_calculation.__wrapped__(3000000, "2024-12-01")
    assert result["applicable"] is False


def test_realestate_gst_residential():
    from industries.real_estate import gst_property_calculation

    # Affordable residential - 1%
    result = gst_property_calculation.__wrapped__(4500000, "residential", affordable=True)
    assert result["applicable"] is True
    assert result["gst_rate"] == 1

    # Non-affordable residential - 5%
    result = gst_property_calculation.__wrapped__(7500000, "residential", affordable=False)
    assert result["gst_rate"] == 5

    # Commercial - 12%
    result = gst_property_calculation.__wrapped__(10000000, "commercial")
    assert result["gst_rate"] == 12

    # Ready-to-move - exempt
    result = gst_property_calculation.__wrapped__(5000000, "ready_to_move")
    assert result["applicable"] is False

    # Plot - exempt
    result = gst_property_calculation.__wrapped__(5000000, "plot")
    assert result["applicable"] is False


def test_realestate_stamp_duty():
    from industries.real_estate import stamp_duty_calculator

    # Maharashtra male
    result = stamp_duty_calculator.__wrapped__(5000000, "Maharashtra", gender="male")
    assert result["stamp_duty_amount"] == 250000  # 5%
    assert result["registration_amount"] == 50000  # 1%

    # Maharashtra female (4%)
    result = stamp_duty_calculator.__wrapped__(5000000, "Maharashtra", gender="female")
    assert result["stamp_duty_amount"] == 200000  # 4%
    assert result["gender_concession_applied"] is True

    # Delhi male (4%)
    result = stamp_duty_calculator.__wrapped__(5000000, "Delhi", gender="male")
    assert result["stamp_duty_amount"] == 200000  # 4%

    # Unknown state defaults to 5%
    result = stamp_duty_calculator.__wrapped__(5000000, "Unknown State", gender="male")
    assert result["stamp_duty_amount"] == 250000  # 5% default
