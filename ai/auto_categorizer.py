"""
JTech Tally Bridge - Auto-Categorization

Automatically classifies uncategorized expenses into proper
accounting categories using keyword matching.

Example:
    "Electricity bill payment" → Indirect Expenses → Electricity Charges
    "Petrol for vehicle" → Direct Expenses → Vehicle Running
    "Office rent" → Indirect Expenses → Rent Expenses

Tier: Enterprise (ai_auto_categorization)
"""

import re
from typing import Dict, List, Optional
from collections import defaultdict

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


# Category rules: keyword → (parent_group, suggested_ledger)
CATEGORY_RULES = [
    # Electricity / Power
    {"keywords": ["electric", "power", "light", "energy", "current bill"],
     "parent_group": "Indirect Expenses", "ledger": "Electricity Charges"},
    # Rent
    {"keywords": ["rent", "lease", "tenancy", "bhada"],
     "parent_group": "Indirect Expenses", "ledger": "Rent Expenses"},
    # Telephone / Internet
    {"keywords": ["telephone", "phone", "mobile", "internet", "broadband", "landline"],
     "parent_group": "Indirect Expenses", "ledger": "Telephone Expenses"},
    # Salary / Wages
    {"keywords": ["salary", "wages", "payroll", "stipend", "bonus", "incentive"],
     "parent_group": "Direct Expenses", "ledger": "Salaries & Wages"},
    # Travel / Conveyance
    {"keywords": ["travel", "conveyance", "petrol", "diesel", "fuel", "taxi", "uber", "ola"],
     "parent_group": "Indirect Expenses", "ledger": "Travelling Expenses"},
    # Stationery
    {"keywords": ["stationery", "paper", "pen", "print", "xerox", "photocopy", "cartridge"],
     "parent_group": "Indirect Expenses", "ledger": "Stationery Expenses"},
    # Repairs / Maintenance
    {"keywords": ["repair", "maintenance", "service", "amc", "overhaul"],
     "parent_group": "Indirect Expenses", "ledger": "Repairs & Maintenance"},
    # Bank charges
    {"keywords": ["bank charge", "bank fee", "sms charge", "annual charge", "minimum balance"],
     "parent_group": "Indirect Expenses", "ledger": "Bank Charges"},
    # Insurance
    {"keywords": ["insurance", "premium", "policy"],
     "parent_group": "Indirect Expenses", "ledger": "Insurance"},
    # Professional fees
    {"keywords": ["professional", "consulting", "legal", "advocate", "ca fee", "audit"],
     "parent_group": "Indirect Expenses", "ledger": "Professional Fees"},
    # Advertising / Marketing
    {"keywords": ["advertis", "marketing", "promotion", "hoarding", "banner", "social media"],
     "parent_group": "Indirect Expenses", "ledger": "Advertisement"},
    # Transport / Freight
    {"keywords": ["freight", "transport", "courier", "logistics", "loading", "unloading"],
     "parent_group": "Direct Expenses", "ledger": "Freight & Transport"},
    # Staff welfare
    {"keywords": ["tea", "coffee", " refreshment", "staff welfare", "canteen", "lunch"],
     "parent_group": "Indirect Expenses", "ledger": "Staff Welfare"},
    # Depreciation
    {"keywords": ["depreciation", "deprec"],
     "parent_group": "Indirect Expenses", "ledger": "Depreciation"},
    # Interest
    {"keywords": ["interest", "finance charge", "emi", "loan charge"],
     "parent_group": "Indirect Expenses", "ledger": "Interest Paid"},
    # Commission
    {"keywords": ["commission", "brokerage"],
     "parent_group": "Indirect Expenses", "ledger": "Commission"},
    # Cleaning
    {"keywords": ["cleaning", "housekeeping", "pest control"],
     "parent_group": "Indirect Expenses", "ledger": "Cleaning Expenses"},
    # Security
    {"keywords": ["security", "guard", "watchman"],
     "parent_group": "Indirect Expenses", "ledger": "Security Expenses"},
    # Software / IT
    {"keywords": ["software", "license", "subscription", "saas", "cloud", "domain", "hosting"],
     "parent_group": "Indirect Expenses", "ledger": "Software & IT"},
    # GST / Tax
    {"keywords": ["gst", "tax", "tds", "income tax", "penalty", "fine"],
     "parent_group": "Duties & Taxes", "ledger": "Duties & Taxes"},
    # Raw material
    {"keywords": ["raw material", "raw material purchase", "component"],
     "parent_group": "Purchase Accounts", "ledger": "Raw Material Purchase"},
    # Packaging
    {"keywords": ["packaging", "packing", "wrapper", "carton", "box"],
     "parent_group": "Direct Expenses", "ledger": "Packaging Expenses"},
]


def categorize_narration(narration: str) -> Dict:
    """
    Categorize a narration/description into accounting category.

    Returns:
        {
            "narration": str,
            "suggested_parent_group": str,
            "suggested_ledger": str,
            "confidence": float (0-1),
            "matched_keyword": str,
        }
    """

    if not narration:
        return {"narration": "", "suggested_parent_group": None,
                "suggested_ledger": None, "confidence": 0}

    text = str(narration).lower().strip()

    best_match = None
    best_confidence = 0
    best_keyword = None

    for rule in CATEGORY_RULES:
        for keyword in rule["keywords"]:
            if keyword in text:
                # Confidence = keyword length / narration length
                confidence = min(1.0, len(keyword) / max(len(text), 10))
                if confidence > best_confidence:
                    best_confidence = confidence
                    best_match = rule
                    best_keyword = keyword

    if best_match:
        return {
            "narration": narration,
            "suggested_parent_group": best_match["parent_group"],
            "suggested_ledger": best_match["ledger"],
            "confidence": round(best_confidence, 3),
            "matched_keyword": best_keyword,
        }

    return {
        "narration": narration,
        "suggested_parent_group": None,
        "suggested_ledger": None,
        "confidence": 0,
        "matched_keyword": None,
    }


def auto_categorize_expenses() -> Dict:
    """
    Find all uncategorized expense vouchers and suggest categories.

    Looks for vouchers where the narration suggests an expense
    category that doesn't match the actual ledger's parent_group.

    Returns:
        {
            "total_checked": int,
            "categorized": int,
            "uncategorized": int,
            "suggestions": [...],
        }
    """

    company_id = get_current_company_id()

    with get_connection() as conn:
        # Get all expense vouchers with their narrations
        vouchers = [dict(r) for r in conn.execute(
            """SELECT v.id, v.voucher_type, v.voucher_number,
                      v.voucher_date, v.party, v.amount, v.narration,
                      vla.ledger, l.parent_group
               FROM vouchers v
               LEFT JOIN voucher_ledger_allocations vla ON vla.voucher_id = v.id
               LEFT JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                                 AND l.company_id = v.company_id
               WHERE v.company_id = ?
                 AND v.voucher_type IN ('Payment', 'Journal')
               ORDER BY v.voucher_date DESC LIMIT 500""",
            (company_id,),
        ).fetchall()]

    suggestions = []
    categorized = 0
    uncategorized = 0

    for v in vouchers:
        narration = v.get("narration", "")
        if not narration:
            continue

        result = categorize_narration(narration)

        if result["suggested_ledger"]:
            categorized += 1

            # Check if suggestion differs from current
            current_ledger = v.get("ledger", "")
            current_group = v.get("parent_group", "")
            suggested = result["suggested_ledger"]

            # Only suggest if different from current
            if suggested.lower() not in (current_ledger or "").lower():
                suggestions.append({
                    "voucher_id": v["id"],
                    "voucher_number": v["voucher_number"],
                    "voucher_date": v["voucher_date"],
                    "amount": v["amount"],
                    "narration": narration[:100],
                    "current_ledger": current_ledger,
                    "current_group": current_group,
                    "suggested_ledger": result["suggested_ledger"],
                    "suggested_group": result["suggested_parent_group"],
                    "confidence": result["confidence"],
                    "matched_keyword": result["matched_keyword"],
                    "action": "recategorize" if current_ledger else "categorize",
                })
        else:
            uncategorized += 1

    return {
        "total_checked": len(vouchers),
        "categorized": categorized,
        "uncategorized": uncategorized,
        "suggestions": suggestions[:50],  # Top 50
        "suggestion_count": len(suggestions),
        "message": (
            f"Analyzed {len(vouchers)} vouchers. "
            f"{categorized} could be categorized, {uncategorized} remain uncategorized. "
            f"{len(suggestions)} re-categorization suggestions."
        ),
    }


def list_categories() -> List[Dict]:
    """List all available category rules."""

    return [
        {
            "keywords": rule["keywords"],
            "parent_group": rule["parent_group"],
            "ledger": rule["ledger"],
        }
        for rule in CATEGORY_RULES
    ]
