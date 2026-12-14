"""
JTech Tally Bridge - Payment gateway integrations

Modules:
  - phonepe   - PhonePe Business API
  - paytm_biz - Paytm Business (already has integrations/paytm; this is Business API)
  - stripe    - Stripe India
  - cashfree  - Cashfree Payments

All fetch settlements / transactions → Tally receipts.
Tier-gated: integration_phonepe, integration_stripe, integration_cashfree
"""

import os
import json
import base64
import hashlib
import hmac
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# PHONEPE BUSINESS
# ============================================================================

class PhonePeBusiness:
    """
    PhonePe Business API (PG + Switch).

    Setup:
      1. Register at https://business.phonepe.com
      2. Get Merchant ID, Salt, Salt Index
      3. Set env:
         PHONEPE_MERCHANT_ID, PHONEPE_SALT, PHONEPE_SALT_INDEX
         PHONEPE_API_BASE (default: https://api.phonepe.com/apis/hermes)
    """

    def __init__(self):
        self.merchant_id = os.environ.get("PHONEPE_MERCHANT_ID")
        self.salt = os.environ.get("PHONEPE_SALT")
        self.salt_index = int(os.environ.get("PHONEPE_SALT_INDEX", "1"))
        self.base_url = os.environ.get(
            "PHONEPE_API_BASE", "https://api.phonepe.com/apis/hermes"
        )

    @property
    def configured(self) -> bool:
        return bool(self.merchant_id and self.salt)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://business.phonepe.com\n"
                "2. Get Merchant ID, Salt, Salt Index\n"
                "3. Set env: PHONEPE_MERCHANT_ID, PHONEPE_SALT, "
                "PHONEPE_SALT_INDEX"
            ),
        }

    def _checksum(self, payload: str) -> str:
        """Compute PhonePe checksum: SHA256(payload + salt) + ### + salt_index."""

        data = payload + self.salt
        checksum = hashlib.sha256(data.encode()).hexdigest()
        return f"{checksum}###{self.salt_index}"

    def _headers(self, payload_str: str) -> dict:
        return {
            "Content-Type": "application/json",
            "X-VERIFY": self._checksum(payload_str),
            "X-MERCHANT-ID": self.merchant_id,
        }

    def get_settlements(self, from_date: date = None,
                        to_date: date = None) -> List[dict]:
        """Fetch PhonePe settlement reports."""

        if not self.configured:
            return []

        url = f"{self.base_url}/pg/v1/settlement/report"
        body = {
            "merchantId": self.merchant_id,
            "fromDate": (from_date or date.today() - timedelta(days=7)).strftime("%Y%m%d"),
            "toDate": (to_date or date.today()).strftime("%Y%m%d"),
        }
        payload = base64.b64encode(json.dumps(body).encode()).decode() + "/pg/v1/settlement/report"
        try:
            r = requests.post(url, json=body, headers=self._headers(payload), timeout=60)
            r.raise_for_status()
            data = r.json()
            return data.get("data", {}).get("settlements", [])
        except requests.RequestException as exc:
            log.error("PhonePe get_settlements failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> dict:
        settlements = self.get_settlements(from_date, to_date)
        if not settlements:
            return {"synced": 0, "message": "No PhonePe settlements"}

        from core.tally_writer import build_receipt_voucher

        vouchers = []
        for s in settlements:
            amount = float(s.get("amount", 0) or 0) / 100  # paise to rupees
            sdate = s.get("settledOn", "")[:10].replace("-", "")
            sref = s.get("settlementId", "")
            utr = s.get("utr", "")

            v = build_receipt_voucher(
                voucher_number=f"PHP-{sref}",
                voucher_date=sdate or date.today().strftime("%Y%m%d"),
                customer_name="PhonePe Settlements",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"PhonePe settlement {sref} UTR: {utr}",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_amount": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# STRIPE INDIA
# ============================================================================

class StripeIndia:
    """
    Stripe India API client.

    Setup:
      1. Register at https://dashboard.stripe.com
      2. Get API key (sk_live_... or sk_test_...)
      3. Set env: STRIPE_API_KEY
    """

    BASE_URL = "https://api.stripe.com"

    def __init__(self):
        self.api_key = os.environ.get("STRIPE_API_KEY")

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://dashboard.stripe.com\n"
                "2. Get API key (sk_live_... or sk_test_...)\n"
                "3. Set env: STRIPE_API_KEY"
            ),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/x-www-form-urlencoded"}

    def list_charges(self, limit: int = 100,
                     from_date: datetime = None) -> List[dict]:
        """List recent charges."""

        if not self.configured:
            return []

        url = f"{self.BASE_URL}/v1/charges"
        params = {"limit": limit}
        if from_date:
            params["created[gt]"] = int(from_date.timestamp())
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Stripe list_charges failed: %s", exc)
            return []

    def list_payouts(self, limit: int = 100,
                     from_date: datetime = None) -> List[dict]:
        """List bank payouts (settlements)."""

        if not self.configured:
            return []
        url = f"{self.BASE_URL}/v1/payouts"
        params = {"limit": limit}
        if from_date:
            params["arrival_date[gt]"] = int(from_date.timestamp())
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", [])
        except requests.RequestException as exc:
            log.error("Stripe list_payouts failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: datetime = None,
                      write_to_tally: bool = False) -> dict:
        payouts = self.list_payouts(from_date=from_date)
        if not payouts:
            return {"synced": 0, "message": "No Stripe payouts"}

        from core.tally_writer import build_receipt_voucher

        vouchers = []
        for p in payouts:
            amount = float(p.get("amount", 0) or 0) / 100  # cents to rupees
            arrival = p.get("arrival_date", 0)
            vdate = datetime.fromtimestamp(arrival).strftime("%Y%m%d") if arrival else ""
            pid = p.get("id", "")

            v = build_receipt_voucher(
                voucher_number=f"STR-{pid}",
                voucher_date=vdate or date.today().strftime("%Y%m%d"),
                customer_name="Stripe Settlements",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"Stripe payout {pid}",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_amount": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# CASHFREE
# ============================================================================

class CashfreePayments:
    """
    Cashfree Payments Gateway API.

    Setup:
      1. Register at https://www.cashfree.com
      2. Get App ID, Secret Key
      3. Set env:
         CASHFREE_APP_ID, CASHFREE_SECRET_KEY
         CASHFREE_API_BASE (default: https://api.cashfree.com/pg)
    """

    def __init__(self):
        self.app_id = os.environ.get("CASHFREE_APP_ID")
        self.secret_key = os.environ.get("CASHFREE_SECRET_KEY")
        self.base_url = os.environ.get(
            "CASHFREE_API_BASE", "https://api.cashfree.com/pg"
        )

    @property
    def configured(self) -> bool:
        return bool(self.app_id and self.secret_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.cashfree.com\n"
                "2. Get App ID, Secret Key\n"
                "3. Set env: CASHFREE_APP_ID, CASHFREE_SECRET_KEY"
            ),
        }

    def _headers(self) -> dict:
        return {
            "x-client-id": self.app_id,
            "x-client-secret": self.secret_key,
            "Content-Type": "application/json",
        }

    def get_settlements(self, from_date: date = None,
                        to_date: date = None) -> List[dict]:
        """Fetch Cashfree settlements."""

        if not self.configured:
            return []

        url = f"{self.base_url}/v2/settlements"
        params = {
            "start_date": (from_date or date.today() - timedelta(days=7)).strftime("%Y-%m-%d"),
            "end_date": (to_date or date.today()).strftime("%Y-%m-%d"),
        }
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("settlements", [])
        except requests.RequestException as exc:
            log.error("Cashfree get_settlements failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> dict:
        settlements = self.get_settlements(from_date, to_date)
        if not settlements:
            return {"synced": 0, "message": "No Cashfree settlements"}

        from core.tally_writer import build_receipt_voucher

        vouchers = []
        for s in settlements:
            amount = float(s.get("amount", 0) or s.get("settlement_amount", 0) or 0)
            sdate = (s.get("settled_at") or s.get("settlement_date", ""))[:10].replace("-", "")
            sid = s.get("settlement_id", "")

            v = build_receipt_voucher(
                voucher_number=f"CF-{sid}",
                voucher_date=sdate or date.today().strftime("%Y%m%d"),
                customer_name="Cashfree Settlements",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"Cashfree settlement {sid}",
            )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers),
                    "total_amount": sum(v["amount"] for v in vouchers),
                    "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# Registry
# ============================================================================

PAYMENT_CLIENTS = {
    "phonepe": PhonePeBusiness,
    "stripe": StripeIndia,
    "cashfree": CashfreePayments,
}


def get_payment_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in PAYMENT_CLIENTS.items()
    }
