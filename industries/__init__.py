"""
JTech Tally Bridge - Industry-specific vertical solutions

Each vertical is a self-contained module that wraps TallyPrime data
with industry-specific business logic:

  industries.pharma         - batch tracking, expiry alerts, Schedule H/H1
  industries.retail         - POS sync, barcode, stock reorder, daily summary
  industries.manufacturing  - BOM, job costing, WIP, machine-hour costing
  industries.construction   - project costing, BOQ, contractor management
  industries.education      - fee management, scholarships, payroll
  industries.healthcare     - patient billing, insurance claims, pharmacy
  industries.logistics      - trip costing, vehicle maintenance, freight
  industries.real_estate    - RERA compliance, installment tracking

All verticals are tier-gated via `industry_<name>` feature flags.
"""

INDUSTRIES = {
    "pharma": {
        "name": "Pharmaceutical Retail & Distribution",
        "feature_flag": "industry_pharma",
        "min_tier": "enterprise",
        "market_size": "40K+ pharmacies in India",
        "modules": ["batch_tracking", "expiry_alerts", "mrp_compliance",
                    "schedule_h_h1", "drug_license_tracking"],
    },
    "retail": {
        "name": "Retail & POS",
        "feature_flag": "industry_retail",
        "min_tier": "business",
        "market_size": "5L+ retailers in India",
        "modules": ["pos_sync", "barcode_printing", "stock_reorder",
                    "daily_sales_summary", "scheme_pricing"],
    },
    "manufacturing": {
        "name": "Manufacturing & Production",
        "feature_flag": "industry_manufacturing",
        "min_tier": "enterprise",
        "market_size": "2L+ manufacturers in India",
        "modules": ["bom_management", "job_costing", "wip_tracking",
                    "machine_hour_costing", "production_order"],
    },
    "construction": {
        "name": "Construction & Infrastructure",
        "feature_flag": "industry_construction",
        "min_tier": "business",
        "market_size": "50K+ contractors in India",
        "modules": ["project_costing", "bill_of_quantities",
                    "contractor_management", "ra_bills", "retention"],
    },
    "education": {
        "name": "Education & Schools",
        "feature_flag": "industry_education",
        "min_tier": "business",
        "market_size": "10K+ schools/colleges in India",
        "modules": ["fee_management", "scholarship_tracking",
                    "staff_payroll", "student_ledger", "hostel_fees"],
    },
    "healthcare": {
        "name": "Healthcare & Clinics",
        "feature_flag": "industry_healthcare",
        "min_tier": "enterprise",
        "market_size": "50K+ clinics/hospitals in India",
        "modules": ["patient_billing", "insurance_claims",
                    "pharmacy_integration", "ipd_opd", "doctor_revenue"],
    },
    "logistics": {
        "name": "Logistics & Transport",
        "feature_flag": "industry_logistics",
        "min_tier": "enterprise",
        "market_size": "1L+ transporters in India",
        "modules": ["trip_costing", "vehicle_maintenance",
                    "freight_billing", "driver_settlement", "fuel_tracking"],
    },
    "real_estate": {
        "name": "Real Estate & Property",
        "feature_flag": "industry_real_estate",
        "min_tier": "business",
        "market_size": "Growing sector in India",
        "modules": ["rera_compliance", "installment_tracking",
                    "project_wise_revenue", "customer_ledger",
                    "construction_stage_billing"],
    },
}


def list_industries() -> dict:
    """Return all available industry verticals with metadata."""
    return INDUSTRIES


def get_industry(industry_key: str) -> dict:
    """Get metadata for a specific industry vertical."""
    return INDUSTRIES.get(industry_key.lower())


def is_industry_enabled(industry_key: str) -> bool:
    """Check if the industry vertical is enabled for current tier."""
    from core.feature_flags import is_enabled
    meta = INDUSTRIES.get(industry_key.lower())
    if not meta:
        return False
    return is_enabled(meta["feature_flag"])
