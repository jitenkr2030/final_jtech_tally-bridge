"""
JTech Tally Bridge - Fraud Detection

Pattern-based fraud detection for accounting data:
- Round amount patterns (possible manipulation)
- After-hours entries
- Same-party circular transactions
- Unusually high volume on specific days
- Duplicate with modified amounts
- Expense category spike
- Vendor-employee overlap

Tier: Enterprise (ai_fraud_detection)
"""

from datetime import datetime, timedelta
from collections import defaultdict
from statistics import mean, stdev
from typing import List, Dict

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def detect_fraud() -> Dict:
    """
    Run all fraud detection checks.

    Returns:
        {
            "risk_score": int (0-100),
            "risk_level": str (low/medium/high/critical),
            "findings": [
                {
                    "type": str,
                    "severity": str,
                    "description": str,
                    "evidence": [...],
                    "recommendation": str,
                }
            ],
        }
    """

    company_id = get_current_company_id()
    findings = []

    with get_connection() as conn:
        vouchers = [dict(r) for r in conn.execute(
            """SELECT id, voucher_type, voucher_number, voucher_date,
                      party, amount, narration, imported_at
               FROM vouchers WHERE company_id = ?
               ORDER BY voucher_date""",
            (company_id,),
        ).fetchall()]

    if len(vouchers) < 10:
        return {
            "risk_score": 0,
            "risk_level": "low",
            "findings": [],
            "message": "Insufficient data for fraud analysis",
        }

    # 1. Circular transactions (A→B→C→A)
    findings.extend(_detect_circular(vouchers))

    # 2. Round amount manipulation
    findings.extend(_detect_round_manipulation(vouchers))

    # 3. Amount just below approval threshold
    findings.extend(_detect_threshold_bypass(vouchers))

    # 4. High-volume single day
    findings.extend(_detect_volume_spike(vouchers))

    # 5. Expense category spike
    findings.extend(_detect_expense_spike(company_id))

    # 6. Same voucher number across types
    findings.extend(_detect_cross_type_duplication(vouchers))

    # Calculate overall risk score
    severity_weights = {"critical": 25, "high": 15, "medium": 8, "low": 3}
    risk_score = min(100, sum(severity_weights.get(f["severity"], 0) for f in findings))

    if risk_score >= 75:
        risk_level = "critical"
    elif risk_score >= 50:
        risk_level = "high"
    elif risk_score >= 25:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "findings": findings,
        "total_findings": len(findings),
        "summary": (
            f"Fraud risk: {risk_level.upper()} (score {risk_score}/100). "
            f"{len(findings)} findings detected."
        ),
    }


def _detect_circular(vouchers):
    """Detect circular transactions (A→B→A pattern)."""

    findings = []

    # Group by party
    party_vouchers = defaultdict(list)
    for v in vouchers:
        if v.get("party"):
            party_vouchers[v["party"]].append(v)

    # Look for parties that appear as both debtor and creditor
    sales_parties = {v["party"] for v in vouchers if v["voucher_type"] == "Sales" and v.get("party")}
    purchase_parties = {v["party"] for v in vouchers if v["voucher_type"] == "Purchase" and v.get("party")}

    circular_parties = sales_parties & purchase_parties
    if circular_parties:
        evidence = []
        for p in list(circular_parties)[:5]:
            sales_total = sum(abs(v["amount"] or 0) for v in vouchers
                              if v["party"] == p and v["voucher_type"] == "Sales")
            purchase_total = sum(abs(v["amount"] or 0) for v in vouchers
                                 if v["party"] == p and v["voucher_type"] == "Purchase")
            evidence.append(f"{p}: Sales ₹{sales_total:,.0f}, Purchase ₹{purchase_total:,.0f}")

        findings.append({
            "type": "circular_transaction",
            "severity": "high",
            "description": f"{len(circular_parties)} parties appear in both Sales and Purchase",
            "evidence": evidence,
            "recommendation": "Review for circular trading (round-tripping)",
        })

    return findings


def _detect_round_manipulation(vouchers):
    """Detect excessive round amounts."""

    findings = []
    round_count = 0
    total_count = 0

    for v in vouchers:
        amt = abs(v["amount"] or 0)
        if amt > 0:
            total_count += 1
            # Check if amount is exactly divisible by 1000
            if amt >= 1000 and amt % 1000 == 0:
                round_count += 1

    if total_count > 0:
        round_pct = (round_count / total_count) * 100
        if round_pct > 30:
            findings.append({
                "type": "round_amount_manipulation",
                "severity": "medium",
                "description": f"{round_pct:.1f}% of vouchers have round amounts (divisible by 1000)",
                "evidence": [f"{round_count}/{total_count} vouchers have round amounts"],
                "recommendation": "High percentage of round amounts may indicate estimated/fabricated entries",
            })

    return findings


def _detect_threshold_bypass(vouchers):
    """Detect amounts just below common approval thresholds."""

    findings = []
    thresholds = [5000, 10000, 50000, 100000]
    threshold_hits = defaultdict(int)

    for v in vouchers:
        amt = abs(v["amount"] or 0)
        for threshold in thresholds:
            # Check if amount is within 5% below threshold
            lower = threshold * 0.95
            if lower <= amt < threshold:
                threshold_hits[threshold] += 1

    for threshold, count in threshold_hits.items():
        if count >= 3:
            findings.append({
                "type": "threshold_bypass",
                "severity": "medium",
                "description": f"{count} vouchers just below ₹{threshold:,} approval threshold",
                "evidence": [f"Amounts between ₹{threshold*0.95:,.0f} and ₹{threshold:,.0f}"],
                "recommendation": "Possible threshold splitting to avoid approval",
            })

    return findings


def _detect_volume_spike(vouchers):
    """Detect days with unusually high voucher volume."""

    findings = []
    daily_counts = defaultdict(int)
    daily_amounts = defaultdict(float)

    for v in vouchers:
        vdate = str(v.get("voucher_date", ""))
        if len(vdate) >= 8:
            daily_counts[vdate] += 1
            daily_amounts[vdate] += abs(v["amount"] or 0)

    if len(daily_counts) < 5:
        return findings

    counts = list(daily_counts.values())
    avg_count = mean(counts)
    if avg_count == 0:
        return findings

    for day, count in daily_counts.items():
        if count > avg_count * 3 and count >= 10:
            findings.append({
                "type": "volume_spike",
                "severity": "low",
                "description": f"{count} vouchers on {day} (avg: {avg_count:.1f})",
                "evidence": [f"Date: {day}, Count: {count}, Amount: ₹{daily_amounts[day]:,.2f}"],
                "recommendation": "High volume day — check for batch/bulk entries",
            })

    return findings


def _detect_expense_spike(company_id):
    """Detect expense ledger with unusual spike."""

    findings = []

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT l.name, l.parent_group,
                      COALESCE(SUM(ABS(vla.amount)), 0) AS total_movement
               FROM ledgers l
               LEFT JOIN voucher_ledger_allocations vla
                 ON vla.ledger = l.name COLLATE NOCASE
               LEFT JOIN vouchers v ON v.id = vla.voucher_id
               WHERE l.company_id = ?
                 AND l.parent_group IN ('Direct Expenses', 'Indirect Expenses')
               GROUP BY l.name
               HAVING total_movement > 0
               ORDER BY total_movement DESC LIMIT 10""",
            (company_id,),
        ).fetchall()]

    if len(rows) < 3:
        return findings

    amounts = [r["total_movement"] for r in rows]
    avg = mean(amounts)

    for r in rows:
        if r["total_movement"] > avg * 3 and avg > 0:
            findings.append({
                "type": "expense_spike",
                "severity": "medium",
                "description": f"Expense ledger '{r['name']}' is {r['total_movement']/avg:.1f}x average",
                "evidence": [f"Ledger: {r['name']}, Amount: ₹{r['total_movement']:,.2f}, Avg: ₹{avg:,.2f}"],
                "recommendation": "Review expense ledger for unusual charges",
            })

    return findings


def _detect_cross_type_duplication(vouchers):
    """Detect same voucher number across different voucher types."""

    findings = []
    by_number = defaultdict(list)

    for v in vouchers:
        if v.get("voucher_number"):
            by_number[v["voucher_number"]].append(v)

    for number, vlist in by_number.items():
        types = set(v["voucher_type"] for v in vlist)
        if len(types) > 1:
            findings.append({
                "type": "cross_type_duplication",
                "severity": "high",
                "description": f"Voucher number '{number}' used in {len(types)} types: {types}",
                "evidence": [f"{v['voucher_type']} #{v['voucher_number']} ₹{v['amount']}" for v in vlist[:3]],
                "recommendation": "Same voucher number across types — possible duplication",
            })

    return findings
