"""
JTech Tally Bridge - Bill-by-bill outstanding tracking

Tracks each bill separately with its clearance status.

For Sales vouchers: each invoice becomes a "bill" with:
- Bill number (voucher_number)
- Bill date
- Bill amount
- Allocations against it (Receipts that settled this bill)
- Outstanding amount
- Days outstanding

For Purchase vouchers: same logic from supplier side.

Tier: Pro (bill_wise_outstanding feature)
"""

from datetime import date, datetime
from typing import List

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


def generate_bill_wise_outstanding(party_type: str = "debtors",
                                    as_on: date = None) -> dict:
    """
    Generate bill-by-bill outstanding report.

    Args:
        party_type: 'debtors' or 'creditors'
        as_on: cutoff date
    """

    company_id = get_current_company_id()
    as_on = as_on or date.today()
    as_on_str = as_on.strftime("%Y%m%d")

    if party_type == "debtors":
        bill_voucher_type = "Sales"
        settle_voucher_type = "Receipt"
        party_group = "Sundry Debtors"
        sign = 1  # positive = customer owes us
    else:
        bill_voucher_type = "Purchase"
        settle_voucher_type = "Payment"
        party_group = "Sundry Creditors"
        sign = -1  # positive = we owe supplier

    with get_connection() as conn:
        # All bills (Sales/Purchase) up to as_on
        bills = [dict(r) for r in conn.execute(
            """
            SELECT v.id, v.voucher_number, v.voucher_date, v.party, v.amount
            FROM vouchers v
            WHERE v.company_id = ?
              AND v.voucher_date <= ?
              AND v.voucher_type = ?
            ORDER BY v.party, v.voucher_date
            """,
            (company_id, as_on_str, bill_voucher_type),
        ).fetchall()]

        # All settlements (Receipts/Payments) that reference bills
        # In Tally, bill-wise allocations appear in the LEDGERENTRIES block
        # with bill reference. We approximate by matching party + amount.
        settlements = [dict(r) for r in conn.execute(
            """
            SELECT v.id, v.voucher_number, v.voucher_date, v.party,
                   vla.ledger, vla.amount
            FROM vouchers v
            JOIN voucher_ledger_allocations vla ON vla.voucher_id = v.id
            WHERE v.company_id = ?
              AND v.voucher_date <= ?
              AND v.voucher_type = ?
            ORDER BY v.voucher_date
            """,
            (company_id, as_on_str, settle_voucher_type),
        ).fetchall()]

    # Match settlements to bills by party name (best-effort matching)
    # In a real Tally deployment, bill reference numbers would be
    # extracted from BANKALLOCATIONS or LEDGERENTRIES blocks.
    settlements_by_party = {}
    for s in settlements:
        party = s["party"] or s["ledger"]
        settlements_by_party.setdefault(party, []).append(s)

    by_party = {}
    all_bills_with_outstanding = []

    for bill in bills:
        party = bill["party"]
        if not party:
            continue
        bill_amount = abs(bill["amount"] or 0) * sign

        # Find matching settlements for this party
        party_settlements = settlements_by_party.get(party, [])
        settled_amount = 0
        matched_settlements = []

        # FIFO matching: oldest settlements first
        for s in sorted(party_settlements, key=lambda x: x["voucher_date"]):
            if settled_amount >= bill_amount:
                break
            remaining = bill_amount - settled_amount
            s_amount = abs(s["amount"] or 0)
            if s_amount <= 0:
                continue
            applied = min(s_amount, remaining)
            settled_amount += applied
            matched_settlements.append({
                "settlement_voucher": s["voucher_number"],
                "settlement_date": s["voucher_date"],
                "amount_applied": round(applied, 2),
            })

        outstanding = bill_amount - settled_amount

        if abs(outstanding) > 0.01:
            # Parse bill date
            try:
                bill_date = datetime.strptime(
                    str(bill["voucher_date"]), "%Y%m%d"
                ).date()
                days_outstanding = (as_on - bill_date).days
            except (ValueError, TypeError):
                bill_date = None
                days_outstanding = None

            bill_data = {
                "party": party,
                "bill_number": bill["voucher_number"],
                "bill_date": bill["voucher_date"],
                "bill_amount": round(bill_amount, 2),
                "settled_amount": round(settled_amount, 2),
                "outstanding": round(outstanding, 2),
                "days_outstanding": days_outstanding,
                "aging_bucket": (
                    "0-30" if days_outstanding is not None and days_outstanding <= 30
                    else "31-60" if days_outstanding is not None and days_outstanding <= 60
                    else "61-90" if days_outstanding is not None and days_outstanding <= 90
                    else "90+" if days_outstanding is not None
                    else "unknown"
                ),
                "matched_settlements": matched_settlements,
            }
            all_bills_with_outstanding.append(bill_data)

            if party not in by_party:
                by_party[party] = {
                    "party": party,
                    "total_bills": 0,
                    "total_outstanding": 0.0,
                    "bills": [],
                }
            by_party[party]["total_bills"] += 1
            by_party[party]["total_outstanding"] += outstanding
            by_party[party]["bills"].append(bill_data)

    # Aging summary
    aging_totals = {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0, "unknown": 0.0}
    for b in all_bills_with_outstanding:
        bucket = b["aging_bucket"]
        aging_totals[bucket] += b["outstanding"]

    result = {
        "company_id": company_id,
        "party_type": party_type,
        "as_on": as_on.isoformat(),
        "summary": {
            "total_bills": len(all_bills_with_outstanding),
            "total_outstanding": round(sum(b["outstanding"] for b in all_bills_with_outstanding), 2),
            "total_settled": round(sum(b["settled_amount"] for b in all_bills_with_outstanding), 2),
            "unique_parties": len(by_party),
        },
        "aging_summary": {k: round(v, 2) for k, v in aging_totals.items()},
        "by_party": sorted(by_party.values(), key=lambda x: -abs(x["total_outstanding"])),
        "all_bills": sorted(all_bills_with_outstanding, key=lambda x: -abs(x["outstanding"])),
        "note": (
            "Settlement matching is approximated using party name + FIFO. "
            "For precise bill-wise matching, extend voucher_ledger_allocations "
            "with a 'bill_reference' column populated from Tally's LEDGERENTRIES."
        ),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type=f"bill_wise_{party_type}",
        result=result,
        params={"party_type": party_type, "as_on": as_on.isoformat()},
    )
    return result
