"""
JTech Tally Bridge - HSN auto-suggest

Suggests HSN codes for stock items based on item name keyword
matching against a built-in HSN master.

Includes common Indian HSN codes for:
- Common goods (electronics, textiles, food, etc.)
- Common services (SAC codes)

When a stock item has no HSN code, this module can suggest one
based on keywords in the item name.

Tier: Pro (hsn_auto_suggest feature)
"""

import re
from typing import List, Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


# Built-in HSN master — common items
# Format: {"keywords": [...], "hsn": "XXXX", "description": "...", "gst_rate": N}
HSN_MASTER = [
    # Electronics
    {"keywords": ["mobile", "phone", "smartphone"], "hsn": "8517",
     "description": "Telephone sets, smartphones", "gst_rate": 18},
    {"keywords": ["laptop", "computer", "notebook"], "hsn": "8471",
     "description": "Automatic data processing machines", "gst_rate": 18},
    {"keywords": ["monitor", "display", "screen"], "hsn": "8528",
     "description": "Monitors and projectors", "gst_rate": 18},
    {"keywords": ["printer", "scanner"], "hsn": "8443",
     "description": "Printing machinery", "gst_rate": 18},
    {"keywords": ["battery", "charger", "adapter"], "hsn": "8504",
     "description": "Electrical transformers, batteries", "gst_rate": 18},
    {"keywords": ["cable", "wire"], "hsn": "8544",
     "description": "Insulated electric conductors", "gst_rate": 18},

    # Textiles & garments
    {"keywords": ["shirt", "kurta", "garment"], "hsn": "6105",
     "description": "Men's garments", "gst_rate": 5},
    {"keywords": ["saree", "sari"], "hsn": "5407",
     "description": "Woven fabrics", "gst_rate": 5},
    {"keywords": ["jeans", "trouser", "pant"], "hsn": "6203",
     "description": "Men's trousers", "gst_rate": 12},
    {"keywords": ["cotton", "fabric", "cloth"], "hsn": "5208",
     "description": "Cotton woven fabrics", "gst_rate": 5},

    # Food & groceries
    {"keywords": ["rice", "basmati"], "hsn": "1006",
     "description": "Rice", "gst_rate": 0},
    {"keywords": ["wheat", "flour", "atta"], "hsn": "1001",
     "description": "Wheat and meslin", "gst_rate": 0},
    {"keywords": ["milk", "dairy"], "hsn": "0401",
     "description": "Milk and cream", "gst_rate": 0},
    {"keywords": ["tea", "chai"], "hsn": "0902",
     "description": "Tea", "gst_rate": 5},
    {"keywords": ["coffee"], "hsn": "0901",
     "description": "Coffee", "gst_rate": 5},
    {"keywords": ["sugar"], "hsn": "1701",
     "description": "Cane or beet sugar", "gst_rate": 5},
    {"keywords": ["oil", "ghee"], "hsn": "1511",
     "description": "Palm oil and edible oils", "gst_rate": 5},
    {"keywords": ["biscuit", "cookie"], "hsn": "1905",
     "description": "Bakery products", "gst_rate": 18},
    {"keywords": ["chocolate"], "hsn": "1806",
     "description": "Chocolate and cocoa", "gst_rate": 18},
    {"keywords": ["spice", "masala"], "hsn": "0910",
     "description": "Spices", "gst_rate": 5},

    # FMCG
    {"keywords": ["soap", "shampoo"], "hsn": "3401",
     "description": "Soap and detergents", "gst_rate": 18},
    {"keywords": ["toothpaste", "tooth brush"], "hsn": "3306",
     "description": "Oral hygiene products", "gst_rate": 18},
    {"keywords": ["cosmetic", "perfume"], "hsn": "3303",
     "description": "Perfumes and cosmetics", "gst_rate": 18},

    # Hardware
    {"keywords": ["cement"], "hsn": "2523",
     "description": "Portland cement", "gst_rate": 28},
    {"keywords": ["steel", "iron", "rod"], "hsn": "7213",
     "description": "Iron and steel products", "gst_rate": 18},
    {"keywords": ["paint"], "hsn": "3208",
     "description": "Paints and varnishes", "gst_rate": 28},
    {"keywords": ["brick"], "hsn": "6810",
     "description": "Building bricks", "gst_rate": 5},
    {"keywords": ["sand"], "hsn": "2505",
     "description": "Natural sand", "gst_rate": 5},
    {"keywords": ["wood"], "hsn": "4407",
     "description": "Wood sawn", "gst_rate": 12},
    {"keywords": ["glass"], "hsn": "7005",
     "description": "Glass sheets", "gst_rate": 18},
    {"keywords": ["pipe"], "hsn": "7306",
     "description": "Iron/steel tubes and pipes", "gst_rate": 18},

    # Furniture
    {"keywords": ["chair", "table", "furniture"], "hsn": "9401",
     "description": "Seats and furniture", "gst_rate": 18},
    {"keywords": ["bed"], "hsn": "9403",
     "description": "Beds and bedding", "gst_rate": 18},

    # Books & stationery
    {"keywords": ["book", "notebook"], "hsn": "4901",
     "description": "Printed books", "gst_rate": 0},
    {"keywords": ["pen", "pencil"], "hsn": "9608",
     "description": "Writing instruments", "gst_rate": 12},
    {"keywords": ["paper"], "hsn": "4802",
     "description": "Paper", "gst_rate": 12},

    # Pharma
    {"keywords": ["medicine", "tablet", "capsule", "syrup"], "hsn": "3004",
     "description": "Pharmaceutical products", "gst_rate": 12},
    {"keywords": ["medical", "surgical", "instrument"], "hsn": "9018",
     "description": "Medical instruments", "gst_rate": 12},

    # Vehicles
    {"keywords": ["car", "vehicle", "automobile"], "hsn": "8703",
     "description": "Motor cars and vehicles", "gst_rate": 28},
    {"keywords": ["tyre", "tire"], "hsn": "4011",
     "description": "New pneumatic tyres", "gst_rate": 28},
    {"keywords": ["bike", "motorcycle"], "hsn": "8711",
     "description": "Motorcycles", "gst_rate": 28},

    # Services (SAC)
    {"keywords": ["service", "consultation"], "hsn": "9983",
     "description": "Professional services", "gst_rate": 18},
    {"keywords": ["transport", "logistics"], "hsn": "9965",
     "description": "Transport services", "gst_rate": 18},
    {"keywords": ["rent"], "hsn": "9973",
     "description": "Renting services", "gst_rate": 18},
    {"keywords": ["advertisement", "marketing"], "hsn": "9983",
     "description": "Advertising services", "gst_rate": 18},
]


def suggest_hsn(item_name: str, threshold: float = 0.15) -> dict:
    """
    Suggest HSN code for an item name.

    Args:
        item_name: stock item name
        threshold: minimum confidence (0-1) to return suggestion

    Returns:
        {
            "item_name": str,
            "suggested_hsn": str or None,
            "suggested_description": str,
            "suggested_gst_rate": float,
            "confidence": float,
            "matched_keyword": str,
        }
    """

    if not item_name:
        return {"item_name": "", "suggested_hsn": None, "confidence": 0}

    text = str(item_name).lower().strip()

    best_match = None
    best_score = 0
    best_keyword = None

    for entry in HSN_MASTER:
        for keyword in entry["keywords"]:
            if keyword in text:
                # Score = keyword length / item name length
                score = len(keyword) / max(len(text), 1)
                if score > best_score:
                    best_score = score
                    best_match = entry
                    best_keyword = keyword

    if best_match and best_score >= threshold:
        return {
            "item_name": item_name,
            "suggested_hsn": best_match["hsn"],
            "suggested_description": best_match["description"],
            "suggested_gst_rate": best_match["gst_rate"],
            "confidence": round(best_score, 3),
            "matched_keyword": best_keyword,
        }
    return {
        "item_name": item_name,
        "suggested_hsn": None,
        "suggested_description": None,
        "suggested_gst_rate": None,
        "confidence": round(best_score, 3),
        "matched_keyword": best_keyword,
    }


def suggest_for_missing_items() -> dict:
    """
    Find all stock items without HSN code and suggest one for each.

    Returns: list of suggestions
    """

    company_id = get_current_company_id()
    with get_connection() as conn:
        items = [dict(r) for r in conn.execute(
            """
            SELECT name, hsn_code, gst_rate, parent
            FROM stock_items
            WHERE company_id = ?
              AND (hsn_code IS NULL OR hsn_code = '' OR TRIM(hsn_code) = '')
            ORDER BY name
            """,
            (company_id,),
        ).fetchall()]

    suggestions = []
    for item in items:
        suggestion = suggest_hsn(item["name"])
        suggestion["current_hsn"] = item.get("hsn_code")
        suggestion["current_gst_rate"] = item.get("gst_rate")
        suggestions.append(suggestion)

    return {
        "company_id": company_id,
        "total_items_without_hsn": len(items),
        "items_with_suggestion": sum(
            1 for s in suggestions if s["suggested_hsn"] is not None
        ),
        "suggestions": suggestions,
    }


def list_hsn_master():
    """List the built-in HSN master for reference."""

    return {
        "total_entries": len(HSN_MASTER),
        "entries": [
            {"hsn": e["hsn"], "description": e["description"],
             "gst_rate": e["gst_rate"], "keywords": e["keywords"]}
            for e in HSN_MASTER
        ],
    }
