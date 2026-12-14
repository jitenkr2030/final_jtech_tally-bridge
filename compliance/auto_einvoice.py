"""
JTech Tally Bridge - Auto E-invoice on Save

Automatically generates IRN when a Sales voucher is saved/created
in TallyPrime. No manual trigger needed.

Flow:
1. Voucher created in Tally (via bridge write or Tally UI)
2. Bridge detects new Sales voucher via sync
3. If voucher > ₹50,000 and party has GSTIN → auto-generate IRN
4. IRN saved back to voucher record

Tier: Enterprise (auto_einvoice_on_save)
"""

from datetime import date
from typing import Dict, List

from core.company_context import get_current_company_id
from core.feature_flags import requires_feature
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)

IRN_THRESHOLD = 50000  # Auto-generate for invoices >= ₹50,000


@requires_feature("auto_einvoice_on_save")
def check_and_generate_irns(date_from: date = None,
                              date_to: date = None) -> Dict:
    """
    Find Sales vouchers that need IRN and auto-generate.

    Called by scheduler after sync or manually.
    """

    company_id = get_current_company_id()

    if not date_from or not date_to:
        today = date.today()
        date_from = date(today.year, today.month, 1)
        date_to = today

    df_str = date_from.strftime("%Y%m%d")
    dt_str = date_to.strftime("%Y%m%d")

    with get_connection() as conn:
        # Find Sales vouchers without IRN
        eligible = [dict(r) for r in conn.execute(
            """SELECT id, voucher_number, voucher_date, party,
                      party_gstin, amount
               FROM vouchers
               WHERE company_id = ?
                 AND voucher_type = 'Sales'
                 AND voucher_date >= ?
                 AND voucher_date <= ?
                 AND ABS(amount) >= ?
                 AND party_gstin IS NOT NULL
                 AND party_gstin != ''
                 AND (irn IS NULL OR irn = '')
               ORDER BY voucher_date""",
            (company_id, df_str, dt_str, IRN_THRESHOLD),
        ).fetchall()]

    if not eligible:
        return {
            "checked": 0,
            "generated": 0,
            "message": "No eligible vouchers found for auto IRN",
        }

    results = []
    generated = 0

    for v in eligible:
        try:
            from compliance.einvoice import generate_irn, is_configured

            if not is_configured():
                return {
                    "checked": len(eligible),
                    "generated": 0,
                    "error": "IRP API not configured",
                }

            result = generate_irn(v["id"])

            results.append({
                "voucher_id": v["id"],
                "voucher_number": v["voucher_number"],
                "party": v["party"],
                "amount": v["amount"],
                "success": result.get("success", False),
                "irn": result.get("irn"),
                "ack_no": result.get("ack_no"),
                "error": result.get("error"),
            })

            if result.get("success"):
                generated += 1
                log.info("Auto IRN generated for voucher %s: %s",
                         v["voucher_number"], result["irn"])

        except Exception as exc:
            log.error("Auto IRN failed for voucher %s: %s",
                      v["voucher_number"], exc)
            results.append({
                "voucher_id": v["id"],
                "voucher_number": v["voucher_number"],
                "success": False,
                "error": str(exc),
            })

    return {
        "checked": len(eligible),
        "generated": generated,
        "failed": len(eligible) - generated,
        "results": results,
        "message": f"Auto IRN: {generated}/{len(eligible)} generated successfully",
    }
