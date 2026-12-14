"""
JTech Tally Bridge - Razorpay integration

Syncs Razorpay payments to Tally as Receipt vouchers.

ENVIRONMENT VARIABLES NEEDED:
- RAZORPAY_KEY_ID: Razorpay API key ID
- RAZORPAY_KEY_SECRET: Razorpay API secret
- RAZORPAY_WEBHOOK_SECRET: Webhook secret (optional)

SETUP:
1. Go to https://dashboard.razorpay.com/
2. Navigate to Settings > API Keys
3. Generate API key
4. Set env vars: RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET

API: https://api.razorpay.com/v1/

Tier: Business (razorpay_sync)
"""

import os
import json
from datetime import datetime, date
from typing import Optional, List

import requests

from config.logging_config import get_logger

log = get_logger(__name__)

API_BASE = "https://api.razorpay.com/v1"


def is_configured() -> bool:
    return bool(
        os.environ.get("RAZORPAY_KEY_ID") and
        os.environ.get("RAZORPAY_KEY_SECRET")
    )


def get_config_status() -> dict:
    return {
        "configured": is_configured(),
        "has_key_id": bool(os.environ.get("RAZORPAY_KEY_ID")),
        "has_key_secret": bool(os.environ.get("RAZORPAY_KEY_SECRET")),
        "setup_instructions": (
            "1. Go to https://dashboard.razorpay.com/  \n"
            "2. Settings > API Keys > Generate Key  \n"
            "3. Set env: RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET"
        ),
    }


def _get_auth():
    return (
        os.environ["RAZORPAY_KEY_ID"],
        os.environ["RAZORPAY_KEY_SECRET"],
    )


def list_payments(date_from: date = None, date_to: date = None,
                  count: int = 100) -> List[dict]:
    """
    Fetch payments from Razorpay.

    Args:
        date_from: start date
        date_to: end date
        count: max results (max 100 per API call)
    """

    if not is_configured():
        return []

    url = f"{API_BASE}/payments"
    params = {"count": min(count, 100)}

    if date_from:
        params["from"] = int(datetime.combine(
            date_from, datetime.min.time()
        ).timestamp())
    if date_to:
        params["to"] = int(datetime.combine(
            date_to, datetime.max.time()
        ).timestamp())

    try:
        response = requests.get(url, auth=_get_auth(),
                                params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        return data.get("items", [])
    except requests.RequestException as exc:
        log.error("Razorpay list_payments failed: %s", exc)
        return []


def get_payment(payment_id: str) -> dict:
    """Fetch a single payment from Razorpay."""

    if not is_configured():
        return {"error": "Not configured"}

    url = f"{API_BASE}/payments/{payment_id}"
    try:
        response = requests.get(url, auth=_get_auth(), timeout=15)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        return {"error": str(exc)}


def sync_payments(date_from: date = None, date_to: date = None,
                  write_to_tally: bool = False,
                  confirm_tally_write: bool = True,
                  bank_ledger: str = "Razorpay") -> dict:
    """
    Sync Razorpay payments to Tally as Receipt vouchers.

    Args:
        date_from: start date
        date_to: end date
        write_to_tally: if True, create Receipt vouchers in TallyPrime
        confirm_tally_write: ask confirmation
        bank_ledger: Tally ledger for Razorpay settlements
    """

    if not is_configured():
        return {
            "error": "Razorpay not configured",
            "configured": False,
            "setup": get_config_status()["setup_instructions"],
        }

    payments = list_payments(date_from, date_to, count=100)

    if not payments:
        return {
            "synced": 0,
            "message": "No payments found in date range",
        }

    # Filter successful payments only
    successful = [p for p in payments if p.get("status") == "captured"]

    if not write_to_tally:
        return {
            "synced": 0,
            "found": len(successful),
            "total_amount": sum(p.get("amount", 0) for p in successful) / 100,
            "dry_run": True,
            "message": f"Found {len(successful)} payments. Use write_to_tally=True to sync.",
        }

    # Build vouchers
    from core.tally_writer import build_receipt_voucher, create_vouchers_batch

    vouchers = []
    for p in successful:
        amount = p.get("amount", 0) / 100  # Razorpay amounts in paise
        payment_date = datetime.fromtimestamp(
            p.get("created_at", datetime.utcnow().timestamp())
        ).strftime("%Y%m%d")
        customer_email = p.get("email", "")
        customer_contact = p.get("contact", "")
        payment_id = p.get("id", "")
        method = p.get("method", "")

        # Try to find customer name from notes or description
        customer_name = p.get("notes", {}).get("customer_name") or \
                        p.get("description", "") or \
                        customer_email or \
                        f"Customer {customer_contact}"

        voucher = build_receipt_voucher(
            voucher_number=f"RZP-{payment_id}",
            voucher_date=payment_date,
            customer_name=customer_name[:50],
            amount=amount,
            bank_ledger=bank_ledger,
            narration=f"Razorpay payment {payment_id} ({method})",
        )
        vouchers.append(voucher)

    # Write to Tally
    result = create_vouchers_batch(
        vouchers, dry_run=False, confirm=confirm_tally_write,
    )

    return {
        "found": len(successful),
        "total_amount": sum(p.get("amount", 0) for p in successful) / 100,
        "vouchers_built": len(vouchers),
        "tally_write_result": result,
        "message": result.get("message", ""),
    }


def list_settlements(date_from: date = None, date_to: date = None) -> List[dict]:
    """Fetch settlements from Razorpay."""

    if not is_configured():
        return []

    url = f"{API_BASE}/settlements"
    params = {"count": 100}

    if date_from:
        params["from"] = int(datetime.combine(
            date_from, datetime.min.time()
        ).timestamp())
    if date_to:
        params["to"] = int(datetime.combine(
            date_to, datetime.max.time()
        ).timestamp())

    try:
        response = requests.get(url, auth=_get_auth(),
                                params=params, timeout=30)
        response.raise_for_status()
        return response.json().get("items", [])
    except requests.RequestException as exc:
        log.error("Razorpay settlements failed: %s", exc)
        return []
