"""
JTech Tally Bridge - MSME Returns

Prepares MSME-1 half-yearly return (suppliers exceeding 45 days payment).

Tier: Enterprise (msme_returns)
"""

from datetime import date
from typing import Dict, List
from collections import defaultdict
from core.company_context import get_current_company_id
from core.feature_flags import requires_feature
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger
log = get_logger(__name__)


@requires_feature("msme_returns")
def prepare_msme1(half: str = "H1") -> Dict:
    """
    Prepare MSME-1 return.

    Args:
        half: "H1" (Apr-Sep) or "H2" (Oct-Mar)
    """

    company_id = get_current_company_id()
    today = date.today()

    if half == "H1":
        df, dt = date(today.year, 4, 1), date(today.year, 9, 30)
    else:
        df, dt = date(today.year, 10, 1), date(today.year + 1, 3, 31)

    df_str = df.strftime("%Y%m%d")
    dt_str = dt.strftime("%Y%m%d")

    with get_connection() as conn:
        # Find purchase vouchers where payment delayed > 45 days
        delayed = [dict(r) for r in conn.execute(
            """SELECT v.id, v.voucher_number, v.voucher_date, v.party,
                      v.amount, v.narration
               FROM vouchers v
               WHERE v.company_id = ?
                 AND v.voucher_type = 'Purchase'
                 AND v.voucher_date >= ?
                 AND v.voucher_date <= ?
               ORDER BY v.voucher_date""",
            (company_id, df_str, dt_str),
        ).fetchall()]

    # For each purchase, check if payment was made within 45 days
    msme_suppliers = []
    for p in delayed:
        # Simplified: assume all are MSME (real impl needs MSME classification)
        # Check payment date
        with get_connection() as conn:
            payment = conn.execute(
                """SELECT MIN(voucher_date) AS pay_date
                   FROM vouchers
                   WHERE company_id = ? AND voucher_type = 'Payment'
                     AND party = ? COLLATE NOCASE
                     AND voucher_date > ?""",
                (company_id, p["party"], p["voucher_date"]),
            ).fetchone()

        if payment and payment["pay_date"]:
            from datetime import datetime
            try:
                p_date = datetime.strptime(str(p["voucher_date"]), "%Y%m%d").date()
                pay_date = datetime.strptime(str(payment["pay_date"]), "%Y%m%d").date()
                days = (pay_date - p_date).days
            except (ValueError, TypeError):
                days = 999

            if days > 45:
                msme_suppliers.append({
                    "supplier": p["party"],
                    "invoice_number": p["voucher_number"],
                    "invoice_date": p["voucher_date"],
                    "amount": abs(p["amount"] or 0),
                    "payment_date": payment["pay_date"],
                    "days_delayed": days,
                    "interest_payable": round(abs(p["amount"] or 0) * 0.03 * days / 365, 2),
                })
        else:
            # No payment made yet
            msme_suppliers.append({
                "supplier": p["party"],
                "invoice_number": p["voucher_number"],
                "invoice_date": p["voucher_date"],
                "amount": abs(p["amount"] or 0),
                "payment_date": None,
                "days_delayed": "N/A",
                "interest_payable": 0,
            })

    result = {
        "company_id": company_id,
        "half": half,
        "period": f"{df.isoformat()} to {dt.isoformat()}",
        "total_delayed_suppliers": len(msme_suppliers),
        "total_amount": round(sum(s["amount"] for s in msme_suppliers), 2),
        "suppliers": msme_suppliers,
        "next_step": "File MSME-1 on https://www.mca.gov.in → MCA21 → MSME-1",
    }

    save_report_snapshot(company_id, "msme1", result, {"half": half})
    return result
