"""
JTech Tally Bridge - GSTIN validation

Validates GSTIN (Goods and Services Tax Identification Number)
format and checksum.

GSTIN format:
  - 15 characters total
  - Position 1-2: 2-digit state code (01-38)
  - Position 3-12: 10-character PAN
  - Position 13: Entity type (1-9)
  - Position 14: 'Z' (always)
  - Position 15: Checksum digit (alphanumeric)

Algorithm:
  1. Take first 14 characters
  2. Convert each to numeric value per GSTN formula
  3. Apply alternating weights (1, 2, 1, 2, ...)
  4. Sum digits (if > 9, sum digits again)
  5. Mod 36 — map to character set "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

Tier: Pro (free for basic validation)
Feature flag: gstin_validation
"""

import re
from typing import Optional

from config.logging_config import get_logger

log = get_logger(__name__)


# State codes (01-38)
STATE_CODES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman and Diu",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "28": "Andhra Pradesh (Old)",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh (New)",
    "38": "Ladakh",
}

# Character set for GSTIN checksum
CHECKSUM_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _char_value(c: str) -> int:
    """Return numeric value per GSTN formula."""

    if c.isdigit():
        return int(c)
    if c.isalpha() and c.isupper():
        return ord(c) - ord('A') + 10
    return 0


def _calculate_checksum(first_14: str) -> str:
    """Calculate the 15th checksum character."""

    # Step 1: Convert each char to value, multiply by alternating 1/2
    # Final sum is built per GSTN formula
    sum_total = 0
    for i, ch in enumerate(first_14):
        val = _char_value(ch)
        # Multiply by 1 or 2 alternating
        if i % 2 == 0:
            prod = val * 1
        else:
            prod = val * 2
        # Sum digits (handle if > 9 by summing digits)
        digit_sum = (prod // 10) + (prod % 10)
        sum_total += digit_sum

    # Step 2: Mod 36
    checksum_val = sum_total % 36
    return CHECKSUM_CHARS[checksum_val]


def validate_gstin(gstin: str) -> dict:
    """
    Validate a GSTIN.

    Returns:
        {
            "valid": bool,
            "gstin": normalized,
            "errors": [list of error messages],
            "details": {
                "state_code": str,
                "state_name": str,
                "pan": str,
                "entity_type": str,
                "checksum_calculated": str,
                "checksum_provided": str,
            }
        }
    """

    if gstin is None:
        return {"valid": False, "errors": ["GSTIN is None"]}

    gstin = str(gstin).strip().upper().replace(" ", "")
    errors = []
    details = {}

    if len(gstin) != 15:
        errors.append(f"GSTIN must be 15 characters, got {len(gstin)}")

    if not re.match(r'^[A-Z0-9]+$', gstin):
        errors.append("GSTIN must contain only alphanumeric characters")

    if len(gstin) >= 2:
        state_code = gstin[:2]
        if not state_code.isdigit() or state_code not in STATE_CODES:
            errors.append(f"Invalid state code '{state_code}'")
        else:
            details["state_code"] = state_code
            details["state_name"] = STATE_CODES[state_code]

    if len(gstin) >= 12:
        pan = gstin[2:12]
        # PAN format: 5 letters + 4 digits + 1 letter
        if not re.match(r'^[A-Z]{5}[0-9]{4}[A-Z]$', pan):
            errors.append(f"Invalid PAN format in GSTIN: {pan}")
        details["pan"] = pan

    if len(gstin) >= 13:
        entity_code = gstin[12]
        if entity_code not in "1234569":
            errors.append(f"Suspicious entity type code: '{entity_code}'")
        details["entity_type"] = entity_code

    if len(gstin) >= 14:
        if gstin[13] != "Z":
            errors.append(f"Position 14 must be 'Z', got '{gstin[13]}'")

    if len(gstin) == 15:
        first_14 = gstin[:14]
        provided_checksum = gstin[14]
        calculated = _calculate_checksum(first_14)
        details["checksum_calculated"] = calculated
        details["checksum_provided"] = provided_checksum
        if calculated != provided_checksum:
            errors.append(
                f"Checksum mismatch: calculated '{calculated}', "
                f"provided '{provided_checksum}'"
            )

    return {
        "valid": len(errors) == 0,
        "gstin": gstin,
        "errors": errors,
        "details": details,
    }


def validate_gstin_batch(gstins: list) -> list:
    """Validate multiple GSTINs at once."""

    return [validate_gstin(g) for g in gstins]


def is_valid_gstin(gstin: str) -> bool:
    """Simple bool check."""

    return validate_gstin(gstin)["valid"]


def get_state_name(gstin: str) -> Optional[str]:
    """Return state name from GSTIN, or None if invalid."""

    result = validate_gstin(gstin)
    return result["details"].get("state_name")
