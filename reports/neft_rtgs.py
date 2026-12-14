"""
JTech Tally Bridge - NEFT/RTGS details extraction

Extracts NEFT/RTGS reference numbers from voucher narrations
and bank allocation fields.

TallyPrime stores UTR (Unique Transaction Reference) / RRN
(Retrieval Reference Number) in narration or in the
BANKALLOCATIONS block.

This module parses those and creates a structured view:
- Voucher → Bank ledger → NEFT/RTGS ref → Amount → Date

Tier: Pro (neft_rtgs_extraction feature)
"""

import re
from datetime import datetime
from typing import List

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


# Patterns for NEFT/RTGS references in narration
NEFT_PATTERNS = [
    re.compile(r'\bNEFT\s*[/:]?\s*([A-Z0-9]{12,22})\b', re.IGNORECASE),
    re.compile(r'\bUTR\s*[/:]?\s*([A-Z0-9]{12,22})\b', re.IGNORECASE),
    re.compile(r'\bRRN\s*[/:]?\s*([A-Z0-9]{12,22})\b', re.IGNORECASE),
    re.compile(r'\b(\d{16,22})\b'),  # Generic long numeric ref
]

RTGS_PATTERNS = [
    re.compile(r'\bRTGS\s*[/:]?\s*([A-Z0-9]{12,22})\b', re.IGNORECASE),
]

IMPS_PATTERNS = [
    re.compile(r'\bIMPS\s*[/:]?\s*([A-Z0-9]{12,22})\b', re.IGNORECASE),
]

UPI_PATTERNS = [
    re.compile(r'\bUPI\s*[/:]?\s*([A-Z0-9@.\-]{5,40})\b', re.IGNORECASE),
]


def extract_payment_reference(narration: str) -> dict:
    """
    Extract payment reference (NEFT/RTGS/IMPS/UPI/UTR) from narration.

    Returns:
        {
            "type": "neft/rtgs/imps/upi/utr/unknown",
            "reference": str,
            "raw_match": str
        }
    """

    if not narration:
        return {"type": "unknown", "reference": None}

    text = str(narration)

    # Check in priority order
    for pattern in RTGS_PATTERNS:
        m = pattern.search(text)
        if m:
            return {"type": "rtgs", "reference": m.group(1), "raw_match": m.group(0)}

    for pattern in NEFT_PATTERNS:
        m = pattern.search(text)
        if m:
            ref = m.group(1)
            # Distinguish UTR vs generic
            ptype = "utr" if "utr" in m.group(0).lower() else "neft"
            return {"type": ptype, "reference": ref, "raw_match": m.group(0)}

    for pattern in IMPS_PATTERNS:
        m = pattern.search(text)
        if m:
            return {"type": "imps", "reference": m.group(1), "raw_match": m.group(0)}

    for pattern in UPI_PATTERNS:
        m = pattern.search(text)
        if m:
            return {"type": "upi", "reference": m.group(1), "raw_match": m.group(0)}

    return {"type": "unknown", "reference": None}


def generate_neft_rtgs_report(date_from=None, date_to=None) -> dict:
    """Extract NEFT/RTGS references from vouchers in date range."""

    from datetime import date as _date
    company_id = get_current_company_id()

    if not (date_from and date_to):
        today = _date.today()
        if today.month >= 4:
            date_from = date_from or _date(today.year, 4, 1)
            date_to = date_to or today
        else:
            date_from = date_from or _date(today.year - 1, 4, 1)
            date_to = date_to or today

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            """
            SELECT v.id, v.voucher_type, v.voucher_number, v.voucher_date,
                   v.party, v.amount, v.narration,
                   vla.ledger AS bank_ledger
            FROM vouchers v
            LEFT JOIN voucher_ledger_allocations vla
                   ON vla.voucher_id = v.id
            WHERE v.company_id = ?
              AND v.voucher_date >= ?
              AND v.voucher_date <= ?
              AND v.voucher_type IN ('Receipt', 'Payment', 'Contra')
            ORDER BY v.voucher_date
            """,
            (company_id, df_str, dt_str),
        ).fetchall()]

    extracted = []
    by_type = {"neft": 0, "rtgs": 0, "imps": 0, "upi": 0, "utr": 0, "unknown": 0}
    total_amount_by_type = {k: 0.0 for k in by_type}

    for r in rows:
        ref_info = extract_payment_reference(r.get("narration"))
        ref_type = ref_info["type"]
        by_type[ref_type] = by_type.get(ref_type, 0) + 1
        total_amount_by_type[ref_type] += abs(r["amount"] or 0)

        if ref_type != "unknown":
            extracted.append({
                "voucher_id": r["id"],
                "voucher_type": r["voucher_type"],
                "voucher_number": r["voucher_number"],
                "voucher_date": r["voucher_date"],
                "party": r["party"],
                "amount": r["amount"],
                "bank_ledger": r["bank_ledger"],
                "payment_type": ref_type,
                "reference": ref_info["reference"],
                "narration": (r["narration"] or "")[:120],
            })

    result = {
        "company_id": company_id,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "summary": {
            "total_vouchers_scanned": len(rows),
            "with_payment_reference": len(extracted),
            "by_type": by_type,
            "total_amount_by_type": {
                k: round(v, 2) for k, v in total_amount_by_type.items()
            },
        },
        "transactions": extracted,
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="neft_rtgs_report",
        result=result,
        params={"from": date_from.isoformat(), "to": date_to.isoformat()},
    )
    return result
