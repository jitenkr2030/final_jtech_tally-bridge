"""
JTech Tally Bridge - Enhanced Anomaly Detection

Detects anomalous voucher patterns using statistical analysis:
- Z-score per (party, voucher_type) — enhanced
- Month-over-month trend analysis
- Seasonal pattern detection
- Round-number detection (possible manipulation)
- After-hours entry detection
- Unusual party (first-time transaction with large amount)

Tier: Enterprise (ai_anomaly_detection)
"""

from datetime import datetime, date
from typing import List, Dict
from collections import defaultdict
from statistics import mean, stdev

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def detect_anomalies(min_history: int = 5, z_threshold: float = 3.0) -> Dict:
    """
    Enhanced anomaly detection with multiple detection methods.

    Returns:
        {
            "total_vouchers": int,
            "anomalies": [
                {
                    "type": str (z_score/round_number/after_hours/new_party/trend_break),
                    "severity": "critical"/"high"/"medium"/"low",
                    "voucher": {...},
                    "detail": str,
                    "score": float,
                }
            ],
            "summary": {...},
        }
    """

    company_id = get_current_company_id()

    with get_connection() as conn:
        vouchers = [dict(r) for r in conn.execute(
            """
            SELECT id, voucher_type, voucher_number, voucher_date,
                   party, amount, narration, imported_at
            FROM vouchers
            WHERE company_id = ?
            ORDER BY voucher_date
            """,
            (company_id,),
        ).fetchall()]

    if len(vouchers) < min_history:
        return {
            "total_vouchers": len(vouchers),
            "anomalies": [],
            "summary": {"message": "Insufficient history for anomaly detection"},
        }

    anomalies = []

    # 1. Z-score anomaly (per party + voucher_type)
    anomalies.extend(_detect_zscore_anomalies(vouchers, min_history, z_threshold))

    # 2. Round-number detection (possible manipulation)
    anomalies.extend(_detect_round_numbers(vouchers))

    # 3. After-hours entry detection
    anomalies.extend(_detect_after_hours(vouchers))

    # 4. New party with large amount
    anomalies.extend(_detect_new_party_large(vouchers))

    # 5. Month-over-month trend break
    anomalies.extend(_detect_trend_breaks(vouchers))

    # Sort by severity then score
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    anomalies.sort(key=lambda x: (severity_order.get(x["severity"], 4), -x.get("score", 0)))

    # Deduplicate by voucher ID (keep highest severity per voucher)
    seen_voucher_ids = set()
    unique_anomalies = []
    for a in anomalies:
        vid = a["voucher"].get("id")
        if vid not in seen_voucher_ids:
            seen_voucher_ids.add(vid)
            unique_anomalies.append(a)

    severity_counts = defaultdict(int)
    for a in unique_anomalies:
        severity_counts[a["severity"]] += 1

    return {
        "total_vouchers": len(vouchers),
        "anomalies": unique_anomalies,
        "count": len(unique_anomalies),
        "summary": {
            "critical": severity_counts["critical"],
            "high": severity_counts["high"],
            "medium": severity_counts["medium"],
            "low": severity_counts["low"],
            "message": (
                f"Analyzed {len(vouchers)} vouchers. "
                f"Found {len(unique_anomalies)} anomalies "
                f"({severity_counts['critical']} critical, "
                f"{severity_counts['high']} high)."
            ),
        },
    }


def _detect_zscore_anomalies(vouchers, min_history, z_threshold):
    """Detect amounts that are z_threshold standard deviations from mean."""

    anomalies = []

    # Group by (party, voucher_type)
    groups = defaultdict(list)
    for v in vouchers:
        key = (v.get("party") or "(unknown)", v["voucher_type"])
        groups[key].append(v)

    for (party, vtype), group in groups.items():
        if len(group) < min_history:
            continue

        amounts = [abs(v["amount"] or 0) for v in group if v["amount"]]
        if len(amounts) < min_history:
            continue

        mu = mean(amounts)
        sigma = stdev(amounts) if len(amounts) > 1 else 0
        if sigma == 0 or mu == 0:
            continue

        for v in group:
            amt = abs(v["amount"] or 0)
            if mu == 0:
                continue
            z = (amt - mu) / sigma
            if abs(z) > z_threshold:
                severity = "critical" if abs(z) > 5 else "high" if abs(z) > 4 else "medium"
                anomalies.append({
                    "type": "z_score",
                    "severity": severity,
                    "voucher": {
                        "id": v["id"],
                        "type": v["voucher_type"],
                        "number": v["voucher_number"],
                        "date": v["voucher_date"],
                        "party": v.get("party"),
                        "amount": v["amount"],
                    },
                    "detail": (
                        f"Amount ₹{amt:,.2f} is {abs(z):.1f}σ from mean ₹{mu:,.2f} "
                        f"(std-dev ₹{sigma:,.2f}) for {vtype} with {party}"
                    ),
                    "score": round(abs(z), 2),
                })

    return anomalies


def _detect_round_numbers(vouchers):
    """Detect suspiciously round amounts (possible manipulation)."""

    anomalies = []
    round_patterns = [10000, 50000, 100000, 500000, 1000000]

    for v in vouchers:
        amt = abs(v["amount"] or 0)
        if amt == 0:
            continue

        # Check if amount is a "suspicious" round number
        for pattern in round_patterns:
            if amt >= pattern and amt % pattern == 0:
                anomalies.append({
                    "type": "round_number",
                    "severity": "low",
                    "voucher": {
                        "id": v["id"],
                        "type": v["voucher_type"],
                        "number": v["voucher_number"],
                        "date": v["voucher_date"],
                        "party": v.get("party"),
                        "amount": v["amount"],
                    },
                    "detail": f"Amount ₹{amt:,.2f} is an exact multiple of ₹{pattern:,}",
                    "score": 0.5,
                })
                break

    return anomalies


def _detect_after_hours(vouchers):
    """Detect vouchers imported after business hours or on weekends."""

    anomalies = []

    for v in vouchers:
        imported = v.get("imported_at")
        if not imported:
            continue
        try:
            dt = datetime.fromisoformat(str(imported).replace("Z", "+00:00"))
            hour = dt.hour
            weekday = dt.weekday()

            if weekday >= 5 or hour < 6 or hour > 22:
                time_desc = "weekend" if weekday >= 5 else f"at {hour}:00"
                anomalies.append({
                    "type": "after_hours",
                    "severity": "low",
                    "voucher": {
                        "id": v["id"],
                        "type": v["voucher_type"],
                        "number": v["voucher_number"],
                        "date": v["voucher_date"],
                        "party": v.get("party"),
                        "amount": v["amount"],
                    },
                    "detail": f"Voucher entered {time_desc} ({imported})",
                    "score": 0.3,
                })
        except (ValueError, TypeError):
            continue

    return anomalies


def _detect_new_party_large(vouchers):
    """Detect first transaction with a party that has a large amount."""

    anomalies = []
    first_transactions = {}

    for v in vouchers:
        party = v.get("party")
        if not party:
            continue
        if party not in first_transactions:
            first_transactions[party] = v

    # Calculate average voucher amount for context
    all_amounts = [abs(v["amount"] or 0) for v in vouchers if v["amount"]]
    avg_amount = mean(all_amounts) if all_amounts else 0

    for party, first_v in first_transactions.items():
        amt = abs(first_v["amount"] or 0)
        if avg_amount > 0 and amt > avg_amount * 5:
            anomalies.append({
                "type": "new_party_large",
                "severity": "medium",
                "voucher": {
                    "id": first_v["id"],
                    "type": first_v["voucher_type"],
                    "number": first_v["voucher_number"],
                    "date": first_v["voucher_date"],
                    "party": party,
                    "amount": first_v["amount"],
                },
                "detail": (
                    f"First transaction with '{party}' for ₹{amt:,.2f} "
                    f"({amt/avg_amount:.1f}x average ₹{avg_amount:,.2f})"
                ),
                "score": round(amt / avg_amount, 2),
            })

    return anomalies


def _detect_trend_breaks(vouchers):
    """Detect month-over-month revenue/expense trend breaks."""

    anomalies = []

    # Group by month
    monthly = defaultdict(lambda: {"income": 0.0, "expense": 0.0, "count": 0})
    for v in vouchers:
        vdate = str(v.get("voucher_date", ""))
        if len(vdate) >= 6:
            month_key = vdate[:6]
            amt = abs(v["amount"] or 0)
            if v["voucher_type"] in ("Sales", "Credit Note"):
                monthly[month_key]["income"] += amt
            elif v["voucher_type"] in ("Purchase", "Debit Note", "Payment"):
                monthly[month_key]["expense"] += amt
            monthly[month_key]["count"] += 1

    months = sorted(monthly.keys())
    if len(months) < 3:
        return anomalies

    # Check for sudden spikes/drops
    for i in range(2, len(months)):
        prev_avg = (monthly[months[i-1]]["income"] + monthly[months[i-2]]["income"]) / 2
        curr = monthly[months[i]]["income"]

        if prev_avg > 0:
            change_ratio = curr / prev_avg
            if change_ratio > 3 or change_ratio < 0.2:
                direction = "spike" if change_ratio > 1 else "drop"
                anomalies.append({
                    "type": "trend_break",
                    "severity": "medium" if change_ratio > 5 or change_ratio < 0.1 else "low",
                    "voucher": {
                        "id": None,
                        "type": "monthly_summary",
                        "number": months[i],
                        "date": months[i],
                        "party": None,
                        "amount": curr,
                    },
                    "detail": (
                        f"Revenue {direction} in {months[i]}: ₹{curr:,.2f} "
                        f"vs avg ₹{prev_avg:,.2f} ({change_ratio:.1f}x)"
                    ),
                    "score": round(abs(change_ratio - 1), 2),
                })

    return anomalies
