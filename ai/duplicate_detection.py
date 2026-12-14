"""
JTech Tally Bridge - Enhanced Duplicate Invoice Detection

Detects suspected duplicate vouchers using multi-field fuzzy matching:
- Voucher type + number
- Party name (Levenshtein similarity)
- Amount (±1% tolerance)
- Date proximity (±7 days)
- Narration similarity

Enhanced over basic version with:
- Levenshtein distance for party name matching
- Confidence scoring (0-100)
- Severity classification (high/medium/low)
- Actionable recommendations

Tier: Enterprise (ai_duplicate_detection)
"""

import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from collections import defaultdict

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def _levenshtein(s1: str, s2: str) -> int:
    """Compute Levenshtein distance between two strings."""

    if len(s1) < len(s2):
        return _levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row
    return prev_row[-1]


def _string_similarity(s1: str, s2: str) -> float:
    """Return similarity score 0-1 based on Levenshtein distance."""

    if not s1 and not s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    max_len = max(len(s1), len(s2))
    dist = _levenshtein(s1.lower().strip(), s2.lower().strip())
    return 1.0 - (dist / max_len)


def _amount_similarity(a1: float, a2: float, tolerance: float = 0.01) -> float:
    """Return 0-1 similarity based on amount proximity."""

    if a1 is None or a2 is None:
        return 0.0
    if a1 == 0 and a2 == 0:
        return 1.0
    avg = (abs(a1) + abs(a2)) / 2
    if avg == 0:
        return 0.0
    diff = abs(abs(a1) - abs(a2))
    ratio = diff / avg
    if ratio <= tolerance:
        return 1.0
    return max(0.0, 1.0 - ratio)


def _date_similarity(d1_str: str, d2_str: str, tolerance_days: int = 7) -> float:
    """Return 0-1 similarity based on date proximity."""

    if not d1_str or not d2_str:
        return 0.0
    try:
        d1 = datetime.strptime(str(d1_str), "%Y%m%d")
        d2 = datetime.strptime(str(d2_str), "%Y%m%d")
    except (ValueError, TypeError):
        return 0.0
    diff = abs((d1 - d2).days)
    if diff == 0:
        return 1.0
    if diff > tolerance_days * 4:
        return 0.0
    return max(0.0, 1.0 - diff / (tolerance_days * 4))


def _narration_similarity(n1: str, n2: str) -> float:
    """Return similarity based on common keywords in narration."""

    if not n1 or not n2:
        return 0.0
    w1 = set(str(n1).lower().split())
    w2 = set(str(n2).lower().split())
    if not w1 or not w2:
        return 0.0
    intersection = w1 & w2
    union = w1 | w2
    return len(intersection) / len(union)


def detect_duplicates(confidence_threshold: float = 0.6) -> Dict:
    """
    Enhanced duplicate detection with multi-field fuzzy matching.

    Args:
        confidence_threshold: 0-1, only report pairs above this score

    Returns:
        {
            "total_vouchers": int,
            "pairs_checked": int,
            "suspected_duplicates": [
                {
                    "confidence": float (0-1),
                    "severity": "high"/"medium"/"low",
                    "match_details": {
                        "amount_match": float,
                        "party_match": float,
                        "date_match": float,
                        "narration_match": float,
                    },
                    "voucher_1": {...},
                    "voucher_2": {...},
                    "recommendation": str,
                }
            ],
        }
    """

    company_id = get_current_company_id()

    with get_connection() as conn:
        vouchers = [dict(r) for r in conn.execute(
            """
            SELECT id, voucher_type, voucher_number, voucher_date,
                   party, amount, narration
            FROM vouchers
            WHERE company_id = ?
            ORDER BY voucher_date
            """,
            (company_id,),
        ).fetchall()]

    if len(vouchers) < 2:
        return {
            "total_vouchers": len(vouchers),
            "pairs_checked": 0,
            "suspected_duplicates": [],
            "message": "Insufficient vouchers for duplicate detection",
        }

    # Group by voucher type for efficiency
    by_type = defaultdict(list)
    for v in vouchers:
        by_type[v["voucher_type"]].append(v)

    suspects = []
    pairs_checked = 0

    for vtype, group in by_type.items():
        for i, v1 in enumerate(group):
            for v2 in group[i + 1:]:
                pairs_checked += 1

                # Skip exact same voucher number
                if v1.get("voucher_number") and v1["voucher_number"] == v2.get("voucher_number"):
                    continue

                # Compute similarities
                amt_sim = _amount_similarity(v1.get("amount"), v2.get("amount"))
                party_sim = _string_similarity(
                    str(v1.get("party", "")),
                    str(v2.get("party", ""))
                )
                date_sim = _date_similarity(
                    str(v1.get("voucher_date", "")),
                    str(v2.get("voucher_date", ""))
                )
                narr_sim = _narration_similarity(
                    str(v1.get("narration", "")),
                    str(v2.get("narration", ""))
                )

                # Weighted confidence score
                # Amount is most important, then party, then date, then narration
                confidence = (
                    amt_sim * 0.40 +
                    party_sim * 0.30 +
                    date_sim * 0.20 +
                    narr_sim * 0.10
                )

                if confidence >= confidence_threshold:
                    # Determine severity
                    if confidence >= 0.9:
                        severity = "high"
                        recommendation = "Almost certainly duplicate. Review immediately."
                    elif confidence >= 0.75:
                        severity = "medium"
                        recommendation = "Likely duplicate. Verify before taking action."
                    else:
                        severity = "low"
                        recommendation = "Possible duplicate. Manual review recommended."

                    suspects.append({
                        "confidence": round(confidence, 3),
                        "severity": severity,
                        "match_details": {
                            "amount_match": round(amt_sim, 3),
                            "party_match": round(party_sim, 3),
                            "date_match": round(date_sim, 3),
                            "narration_match": round(narr_sim, 3),
                        },
                        "voucher_1": {
                            "id": v1["id"],
                            "type": v1["voucher_type"],
                            "number": v1["voucher_number"],
                            "date": v1["voucher_date"],
                            "party": v1.get("party"),
                            "amount": v1.get("amount"),
                            "narration": v1.get("narration"),
                        },
                        "voucher_2": {
                            "id": v2["id"],
                            "type": v2["voucher_type"],
                            "number": v2["voucher_number"],
                            "date": v2["voucher_date"],
                            "party": v2.get("party"),
                            "amount": v2.get("amount"),
                            "narration": v2.get("narration"),
                        },
                        "recommendation": recommendation,
                    })

    # Sort by confidence descending
    suspects.sort(key=lambda x: -x["confidence"])

    severity_counts = {
        "high": sum(1 for s in suspects if s["severity"] == "high"),
        "medium": sum(1 for s in suspects if s["severity"] == "medium"),
        "low": sum(1 for s in suspects if s["severity"] == "low"),
    }

    return {
        "total_vouchers": len(vouchers),
        "pairs_checked": pairs_checked,
        "suspected_duplicates": suspects,
        "count": len(suspects),
        "severity_counts": severity_counts,
        "message": (
            f"Checked {pairs_checked} pairs across {len(vouchers)} vouchers. "
            f"Found {len(suspects)} suspected duplicates "
            f"({severity_counts['high']} high, {severity_counts['medium']} medium, "
            f"{severity_counts['low']} low severity)."
        ),
    }
