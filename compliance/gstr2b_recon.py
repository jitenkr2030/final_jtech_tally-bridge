"""
JTech Tally Bridge - GSTR-2A/2B Auto-Reconciliation

The KILLER FEATURE — matches purchase register against GSTR-2B
data from GST portal.

Saves 2-3 days of manual ITC reconciliation per month.

Process:
1. Import GSTR-2B JSON (downloaded from gst.gov.in)
2. Fetch purchase vouchers from bridge DB
3. Auto-match: supplier GSTIN + invoice number + amount
4. Classify: matched / mismatched / missing in books / missing in 2B
5. Calculate ITC eligibility
6. Generate reconciliation dashboard + Excel export

Categories:
- MATCHED: Perfect match (GSTIN + invoice + amount)
- MISMATCHED: GSTIN + invoice match but amount differs
- MISSING_IN_BOOKS: In 2B but not in purchase register
- MISSING_IN_2B: In books but not in 2B (supplier hasn't filed)

Tier: Business (gstr2b_auto_reconciliation)
"""

import json
from datetime import date, datetime
from pathlib import Path
from typing import List, Dict, Optional
from collections import defaultdict

from core.company_context import get_current_company_id
from core.feature_flags import requires_feature
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


@requires_feature("gstr2b_auto_reconciliation")
def import_gstr2b(file_path: str) -> Dict:
    """
    Import GSTR-2B JSON file downloaded from GST portal.

    GSTR-2B JSON structure (CBIC format):
    {
        "gstin": "27ABCDE1234F1Z5",
        "fp": "2024-11",  # Filing period
        "b2b": [{"in": [{"itms": [...]}]}],
        "cdnr": [...],
        "nil": {...}
    }

    Returns: standardized 2B invoices list
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"GSTR-2B file not found: {file_path}")

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    invoices = []

    # Parse B2B invoices
    for b2b_entry in data.get("b2b", []):
        supplier_gstin = b2b_entry.get("ctin", "")

        for inv in b2b_entry.get("in", []):
            invoice_number = inv.get("inum", "")
            invoice_date = inv.get("idt", "")
            invoice_value = float(inv.get("val", 0))
            pos = inv.get("pos", "")
            rchrg = inv.get("rchrg", "N")
            itc_eligible = inv.get("itc", {}).get("elg", "")

            # Extract tax amounts from items
            igst = 0
            cgst = 0
            sgst = 0
            cess = 0
            taxable = 0

            for item in inv.get("itms", []):
                itm_det = item.get("itm_det", {})
                taxable += float(itm_det.get("txval", 0))
                igst += float(itm_det.get("iamt", 0))
                cgst += float(itm_det.get("camt", 0))
                sgst += float(itm_det.get("samt", 0))
                cess += float(itm_det.get("csamt", 0))

            invoices.append({
                "supplier_gstin": supplier_gstin,
                "invoice_number": invoice_number,
                "invoice_date": invoice_date.replace("-", ""),
                "invoice_value": round(invoice_value, 2),
                "taxable_value": round(taxable, 2),
                "igst": round(igst, 2),
                "cgst": round(cgst, 2),
                "sgst": round(sgst, 2),
                "cess": round(cess, 2),
                "total_tax": round(igst + cgst + sgst + cess, 2),
                "pos": pos,
                "reverse_charge": rchrg == "Y",
                "itc_eligible": itc_eligible,
                "source": "2B",
            })

    # Parse CDN (Credit/Debit Notes)
    for cdn_entry in data.get("cdnr", []):
        supplier_gstin = cdn_entry.get("ctin", "")
        for nt in cdn_entry.get("nt", []):
            invoices.append({
                "supplier_gstin": supplier_gstin,
                "invoice_number": nt.get("nt_num", ""),
                "invoice_date": nt.get("nt_dt", "").replace("-", ""),
                "invoice_value": float(nt.get("val", 0)),
                "source": "2B_CDN",
            })

    filing_period = data.get("fp", "")
    gstin = data.get("gstin", "")

    log.info(
        "GSTR-2B imported: gstin=%s period=%s invoices=%d",
        gstin, filing_period, len(invoices),
    )

    return {
        "gstin": gstin,
        "filing_period": filing_period,
        "total_invoices": len(invoices),
        "invoices": invoices,
    }


def _fetch_purchase_register(company_id, date_from, date_to):
    """Fetch purchase vouchers from bridge DB."""

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    with get_connection() as conn:
        vouchers = [dict(r) for r in conn.execute(
            """SELECT v.id, v.voucher_number, v.voucher_date, v.party,
                      v.party_gstin, v.amount, v.narration
               FROM vouchers v
               WHERE v.company_id = ?
                 AND v.voucher_date >= ?
                 AND v.voucher_date <= ?
                 AND v.voucher_type IN ('Purchase', 'Debit Note')
               ORDER BY v.voucher_date""",
            (company_id, df_str, dt_str),
        ).fetchall()]

        # Get inventory allocations for tax breakdown
        for v in vouchers:
            inv_rows = conn.execute(
                """SELECT via.stock_item, via.amount, via.hsn_code,
                          via.gst_rate, via.cgst_amount, via.sgst_amount,
                          via.igst_amount, via.cess_amount
                   FROM voucher_inventory_allocations via
                   WHERE via.voucher_id = ?""",
                (v["id"],),
            ).fetchall()

            v["taxable_value"] = sum(
                abs(r["amount"] or 0) - (r["cgst_amount"] or 0) -
                (r["sgst_amount"] or 0) - (r["igst_amount"] or 0) -
                (r["cess_amount"] or 0)
                for r in inv_rows
            )
            v["cgst"] = sum(r["cgst_amount"] or 0 for r in inv_rows)
            v["sgst"] = sum(r["sgst_amount"] or 0 for r in inv_rows)
            v["igst"] = sum(r["igst_amount"] or 0 for r in inv_rows)
            v["cess"] = sum(r["cess_amount"] or 0 for r in inv_rows)
            v["total_tax"] = v["cgst"] + v["sgst"] + v["igst"] + v["cess"]

    return vouchers


@requires_feature("gstr2b_auto_reconciliation")
def reconcile(gstr2b_file: str = None,
              gstr2b_data: Dict = None,
              date_from: date = None,
              date_to: date = None) -> Dict:
    """
    Run full GSTR-2B reconciliation.

    Args:
        gstr2b_file: path to GSTR-2B JSON file
        gstr2b_data: pre-imported 2B data (alternative to file)
        date_from: purchase register start date
        date_to: purchase register end date

    Returns:
        {
            "summary": {...},
            "matched": [...],
            "mismatched": [...],
            "missing_in_books": [...],
            "missing_in_2b": [...],
            "itc_summary": {...},
        }
    """

    company_id = get_current_company_id()

    # Import 2B data
    if gstr2b_data:
        data_2b = gstr2b_data
    elif gstr2b_file:
        data_2b = import_gstr2b(gstr2b_file)
    else:
        return {"error": "Provide gstr2b_file or gstr2b_data"}

    invoices_2b = data_2b["invoices"]
    filing_period = data_2b["filing_period"]

    # Default date range from filing period
    if not date_from or not date_to:
        if filing_period and len(filing_period) == 7:
            year = int(filing_period[:4])
            month = int(filing_period[5:7])
            if month == 12:
                date_from = date(year, 12, 1)
                date_to = date(year, 12, 31)
            else:
                date_from = date(year, month, 1)
                from calendar import monthrange
                date_to = date(year, month, monthrange(year, month)[1])
        else:
            today = date.today()
            date_from = date(today.year, today.month, 1)
            date_to = today

    # Fetch purchase register
    purchases = _fetch_purchase_register(company_id, date_from, date_to)

    # Build lookup indexes
    # Key: (supplier_gstin_lower, invoice_number_lower)
    index_2b = {}
    for inv in invoices_2b:
        key = (inv["supplier_gstin"].lower().strip(),
               inv["invoice_number"].lower().strip())
        index_2b[key] = inv

    index_books = {}
    for vch in purchases:
        gstin = (vch.get("party_gstin") or "").lower().strip()
        num = (vch.get("voucher_number") or "").lower().strip()
        if gstin and num:
            key = (gstin, num)
            index_books[key] = vch

    # Also build GSTIN-only index for fuzzy matching
    gstin_2b = defaultdict(list)
    for inv in invoices_2b:
        gstin_2b[inv["supplier_gstin"].lower().strip()].append(inv)

    gstin_books = defaultdict(list)
    for vch in purchases:
        gstin = (vch.get("party_gstin") or "").lower().strip()
        if gstin:
            gstin_books[gstin].append(vch)

    matched = []
    mismatched = []
    missing_in_books = []
    missing_in_2b = []
    used_book_ids = set()

    # Match 2B → Books
    for inv_2b in invoices_2b:
        gstin = inv_2b["supplier_gstin"].lower().strip()
        num = inv_2b["invoice_number"].lower().strip()
        key = (gstin, num)

        book_vch = index_books.get(key)

        if not book_vch:
            # Try fuzzy: same GSTIN, similar invoice number
            for vch in gstin_books.get(gstin, []):
                if vch["id"] in used_book_ids:
                    continue
                book_num = (vch.get("voucher_number") or "").lower().strip()
                # Check if numbers are similar (one contains the other)
                if num and book_num and (num in book_num or book_num in num):
                    book_vch = vch
                    break

        if book_vch:
            used_book_ids.add(book_vch["id"])

            # Compare amounts
            book_value = abs(book_vch.get("amount") or 0)
            twob_value = inv_2b.get("invoice_value", 0)
            diff = abs(book_value - twob_value)

            if diff <= 1.0:  # Perfect match (₹1 tolerance)
                matched.append({
                    "status": "matched",
                    "supplier_gstin": inv_2b["supplier_gstin"],
                    "invoice_number": inv_2b["invoice_number"],
                    "invoice_date_2b": inv_2b["invoice_date"],
                    "invoice_date_books": book_vch.get("voucher_date"),
                    "amount_2b": twob_value,
                    "amount_books": book_value,
                    "difference": round(diff, 2),
                    "itc_igst": inv_2b.get("igst", 0),
                    "itc_cgst": inv_2b.get("cgst", 0),
                    "itc_sgst": inv_2b.get("sgst", 0),
                    "itc_total": inv_2b.get("total_tax", 0),
                    "itc_eligible": inv_2b.get("itc_eligible", ""),
                    "voucher_id": book_vch["id"],
                    "voucher_number_books": book_vch.get("voucher_number"),
                    "party": book_vch.get("party"),
                })
            else:
                mismatched.append({
                    "status": "mismatched",
                    "supplier_gstin": inv_2b["supplier_gstin"],
                    "invoice_number": inv_2b["invoice_number"],
                    "amount_2b": twob_value,
                    "amount_books": book_value,
                    "difference": round(diff, 2),
                    "itc_total": inv_2b.get("total_tax", 0),
                    "reason": f"Amount diff: ₹{diff:,.2f}",
                    "voucher_id": book_vch["id"],
                    "party": book_vch.get("party"),
                })
        else:
            missing_in_books.append({
                "status": "missing_in_books",
                "supplier_gstin": inv_2b["supplier_gstin"],
                "invoice_number": inv_2b["invoice_number"],
                "invoice_date": inv_2b["invoice_date"],
                "amount": inv_2b.get("invoice_value", 0),
                "itc_total": inv_2b.get("total_tax", 0),
                "itc_eligible": inv_2b.get("itc_eligible", ""),
                "action": "Record this purchase invoice in books or verify",
            })

    # Find books entries not in 2B
    for vch in purchases:
        if vch["id"] not in used_book_ids:
            gstin = (vch.get("party_gstin") or "").lower().strip()
            num = (vch.get("voucher_number") or "").lower().strip()
            if gstin and num and (gstin, num) not in index_2b:
                missing_in_2b.append({
                    "status": "missing_in_2b",
                    "supplier_gstin": vch.get("party_gstin"),
                    "invoice_number": vch.get("voucher_number"),
                    "invoice_date": vch.get("voucher_date"),
                    "amount": abs(vch.get("amount") or 0),
                    "voucher_id": vch["id"],
                    "party": vch.get("party"),
                    "action": "Supplier hasn't filed GSTR-1. Follow up.",
                })

    # ITC summary
    itc_matched = sum(m["itc_total"] for m in matched)
    itc_mismatched = sum(m["itc_total"] for m in mismatched)
    itc_missing_books = sum(m["itc_total"] for m in missing_in_books)

    total_itc_available = itc_matched + itc_mismatched + itc_missing_books

    result = {
        "company_id": company_id,
        "filing_period": filing_period,
        "reconciliation_date": datetime.utcnow().isoformat(),
        "date_range": {
            "from": date_from.isoformat(),
            "to": date_to.isoformat(),
        },
        "summary": {
            "total_2b_invoices": len(invoices_2b),
            "total_book_invoices": len(purchases),
            "matched": len(matched),
            "mismatched": len(mismatched),
            "missing_in_books": len(missing_in_books),
            "missing_in_2b": len(missing_in_2b),
            "match_rate": round(
                len(matched) / max(len(invoices_2b), 1) * 100, 1
            ),
        },
        "itc_summary": {
            "itc_matched": round(itc_matched, 2),
            "itc_mismatched": round(itc_mismatched, 2),
            "itc_missing_in_books": round(itc_missing_books, 2),
            "itc_total_available": round(total_itc_available, 2),
            "itc_at_risk": round(itc_missing_in_2b_for_risk(missing_in_2b), 2),
            "message": (
                f"ITC available: ₹{total_itc_available:,.2f}. "
                f"Matched: ₹{itc_matched:,.2f}. "
                f"At risk (supplier not filed): ₹{itc_missing_in_2b_for_risk(missing_in_2b):,.2f}."
            ),
        },
        "matched": matched,
        "mismatched": mismatched,
        "missing_in_books": missing_in_books,
        "missing_in_2b": missing_in_2b,
        "recommendations": _generate_recommendations(
            matched, mismatched, missing_in_books, missing_in_2b
        ),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="gstr2b_reconciliation",
        result=result,
        params={"filing_period": filing_period},
    )

    return result


@requires_feature("gstr2b_auto_reconciliation")
def itc_missing_in_2b_for_risk(missing_in_2b):
    """Calculate ITC at risk from missing in 2B entries."""

    # We don't have ITC amounts for these from 2B (since they're not in 2B)
    # Estimate from book amounts with 18% GST
    total = 0
    for entry in missing_in_2b:
        amt = entry.get("amount", 0)
        total += amt * 0.18  # Assume 18% GST
    return total


def _generate_recommendations(matched, mismatched, missing_books, missing_2b):
    """Generate actionable recommendations."""

    recs = []

    if mismatched:
        recs.append({
            "priority": "high",
            "message": f"{len(mismatched)} invoices have amount mismatches. "
                       f"Verify with suppliers — possible data entry errors.",
        })

    if missing_books:
        recs.append({
            "priority": "critical",
            "message": f"{len(missing_books)} invoices in GSTR-2B not in books. "
                       f"Record these purchases to claim ITC.",
        })

    if missing_2b:
        recs.append({
            "priority": "medium",
            "message": f"{len(missing_2b)} book invoices not in GSTR-2B. "
                       f"Suppliers may not have filed. Follow up to claim ITC.",
        })

    if not recs:
        recs.append({
            "priority": "success",
            "message": "All invoices matched! ITC reconciliation complete.",
        })

    return recs
