"""
JTech Tally Bridge - Smart Reconciliation

ML-assisted matching for bank reconciliation:
- Bank statement lines → outstanding vouchers
- Fuzzy matching: amount proximity, date proximity, party name
- Confidence scoring with weighted features
- Auto-match + manual review suggestions

Tier: Enterprise (ai_smart_reconciliation)
"""

from datetime import datetime, date
from typing import List, Dict
from collections import defaultdict

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger
from ai.duplicate_detection import _string_similarity, _amount_similarity

log = get_logger(__name__)


def suggest_matches(bank_lines: List[Dict],
                    outstanding_vouchers: List[Dict] = None,
                    confidence_threshold: float = 0.6) -> Dict:
    """
    Match bank statement lines against outstanding vouchers.

    Args:
        bank_lines: [{date, description, amount, reference}]
        outstanding_vouchers: [{id, type, number, date, party, amount}]
                              (auto-fetched if None)
        confidence_threshold: 0-1

    Returns:
        {
            "total_bank_lines": int,
            "matched": [...],
            "unmatched": [...],
            "needs_review": [...],
        }
    """

    company_id = get_current_company_id()

    # Auto-fetch outstanding vouchers if not provided
    if outstanding_vouchers is None:
        outstanding_vouchers = _fetch_outstanding(company_id)

    if not bank_lines:
        return {"error": "No bank lines provided"}

    if not outstanding_vouchers:
        return {
            "total_bank_lines": len(bank_lines),
            "matched": [],
            "unmatched": bank_lines,
            "needs_review": [],
            "message": "No outstanding vouchers to match against",
        }

    matched = []
    unmatched = []
    needs_review = []
    used_voucher_ids = set()

    for line in bank_lines:
        best_match = None
        best_score = 0
        best_details = None

        line_amount = line.get("amount", 0)
        line_desc = str(line.get("description", "")).lower()

        for vch in outstanding_vouchers:
            if vch.get("id") in used_voucher_ids:
                continue

            # Amount match (most important)
            vch_amount = abs(vch.get("amount", 0) or 0)
            amt_sim = _amount_similarity(line_amount, vch_amount, tolerance=0.02)

            # If amount doesn't match at all, skip
            if amt_sim < 0.5:
                continue

            # Party/description match
            party_sim = _string_similarity(
                line_desc,
                str(vch.get("party", "")).lower()
            )

            # Voucher number in description
            vch_num = str(vch.get("voucher_number", "")).lower()
            num_match = 1.0 if vch_num and vch_num in line_desc else 0.0

            # Date proximity
            date_sim = _date_proximity(
                line.get("date", ""),
                vch.get("date", "")
            )

            # Weighted score
            score = (
                amt_sim * 0.50 +
                max(party_sim, num_match) * 0.30 +
                date_sim * 0.20
            )

            if score > best_score:
                best_score = score
                best_match = vch
                best_details = {
                    "amount_match": round(amt_sim, 3),
                    "party_match": round(party_sim, 3),
                    "number_match": round(num_match, 3),
                    "date_match": round(date_sim, 3),
                }

        if best_match and best_score >= confidence_threshold:
            used_voucher_ids.add(best_match["id"])
            matched.append({
                "bank_line": line,
                "matched_voucher": best_match,
                "confidence": round(best_score, 3),
                "match_details": best_details,
                "action": "auto_matched" if best_score >= 0.85 else "needs_confirmation",
            })
        elif best_match and best_score >= 0.4:
            needs_review.append({
                "bank_line": line,
                "suggested_voucher": best_match,
                "confidence": round(best_score, 3),
                "match_details": best_details,
            })
        else:
            unmatched.append(line)

    return {
        "total_bank_lines": len(bank_lines),
        "matched": matched,
        "unmatched": unmatched,
        "needs_review": needs_review,
        "summary": {
            "auto_matched": sum(1 for m in matched if m["action"] == "auto_matched"),
            "needs_confirmation": sum(1 for m in matched if m["action"] == "needs_confirmation"),
            "needs_review": len(needs_review),
            "unmatched": len(unmatched),
            "match_rate": round(len(matched) / len(bank_lines) * 100, 1) if bank_lines else 0,
        },
        "message": (
            f"Matched {len(matched)}/{len(bank_lines)} bank lines "
            f"({round(len(matched)/len(bank_lines)*100, 1)}% match rate). "
            f"{len(needs_review)} need manual review."
        ),
    }


def _fetch_outstanding(company_id: int) -> List[Dict]:
    """Fetch outstanding Receipt/Payment vouchers from DB."""

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT id, voucher_type, voucher_number, voucher_date,
                      party, amount, narration
               FROM vouchers
               WHERE company_id = ?
                 AND voucher_type IN ('Receipt', 'Payment')
               ORDER BY voucher_date DESC LIMIT 500""",
            (company_id,),
        ).fetchall()]

    return rows


def _date_proximity(d1: str, d2: str, tolerance: int = 7) -> float:
    """Return 0-1 based on date proximity."""

    if not d1 or not d2:
        return 0.0
    try:
        # Try various formats
        for fmt in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                dt1 = datetime.strptime(str(d1).strip(), fmt)
                break
            except ValueError:
                continue
        else:
            return 0.0

        for fmt in ("%Y%m%d", "%Y-%m-%d"):
            try:
                dt2 = datetime.strptime(str(d2).strip(), fmt)
                break
            except ValueError:
                continue
        else:
            return 0.0

        diff = abs((dt1 - dt2).days)
        if diff == 0:
            return 1.0
        if diff > tolerance * 4:
            return 0.0
        return max(0.0, 1.0 - diff / (tolerance * 4))
    except Exception:
        return 0.0


def auto_reconcile(bank_lines: List[Dict],
                   write_to_tally: bool = False) -> Dict:
    """
    Full auto-reconciliation: match + optionally create vouchers in Tally.

    Args:
        bank_lines: bank statement lines
        write_to_tally: if True, create matching vouchers in Tally

    Returns: reconciliation result
    """

    result = suggest_matches(bank_lines)

    if write_to_tally:
        from core.feature_flags import check_feature
        check_feature("tally_writeback")

        from core.tally_writer import (
            build_receipt_voucher, build_payment_voucher,
            create_vouchers_batch,
        )

        vouchers = []
        for match in result.get("matched", []):
            if match["action"] == "auto_matched":
                line = match["bank_line"]
                amount = abs(line.get("amount", 0))
                if amount > 0:
                    v = build_receipt_voucher(
                        voucher_number=f"BNK-R-{line.get('reference', 'AUTO')}",
                        voucher_date=line.get("date", "").replace("-", ""),
                        customer_name=line.get("description", "")[:50],
                        amount=amount,
                        narration=f"Auto-reconciled: {line.get('description', '')}",
                    )
                    vouchers.append(v)

        if vouchers:
            tally_result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
            result["tally_write"] = tally_result

    return result
