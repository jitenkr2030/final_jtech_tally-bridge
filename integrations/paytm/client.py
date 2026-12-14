"""
JTech Tally Bridge - Paytm Business API integration

Syncs Paytm/UPI settlements to Tally as Receipt vouchers.

ENVIRONMENT VARIABLES NEEDED:
- PAYTM_MERCHANT_ID     : Paytm merchant identifier
- PAYTM_MERCHANT_KEY    : Paytm merchant key (used for HMAC-SHA256 checksum)
- PAYTM_ENV             : "PROD" (default) or "STAGE"

SETUP:
1. Register at https://business.paytm.com
2. Developer Settings > API Keys > Generate Merchant Key
3. Set env vars: PAYTM_MERCHANT_ID, PAYTM_MERCHANT_KEY, PAYTM_ENV

API base (PROD) : https://payments.paytm.com
API base (STAGE): https://stagingsecure.paytm.in

Tier: Business (paytm_sync)
"""

import os
import hashlib
import hmac
from datetime import date, datetime
from typing import List, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class PaytmBusiness:
    """
    Paytm Business API client - settlements & payment sync to Tally.

    Usage:
        client = PaytmBusiness()
        if client.configured:
            settlements = client.list_settlements(date_from, date_to)
            client.sync_to_tally(write_to_tally=True)
    """

    BASE_URL_PROD = "https://payments.paytm.com"
    BASE_URL_STAGE = "https://stagingsecure.paytm.in"
    SETTLEMENT_PATH = "/v3/settlement/settlement-report"

    def __init__(self):
        self.merchant_id = os.environ.get("PAYTM_MERCHANT_ID", "")
        self.merchant_key = os.environ.get("PAYTM_MERCHANT_KEY", "")
        self.env = (os.environ.get("PAYTM_ENV", "PROD") or "PROD").upper()
        self._access_token = None

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.merchant_id and self.merchant_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_merchant_id": bool(self.merchant_id),
            "has_merchant_key": bool(self.merchant_key),
            "env": self.env,
            "base_url": self._base_url(),
            "setup_instructions": (
                "1. Register at https://business.paytm.com  \n"
                "2. Developer Settings > API Keys > Generate Merchant Key  \n"
                "3. Set env: PAYTM_MERCHANT_ID, PAYTM_MERCHANT_KEY, PAYTM_ENV (PROD/Stage)"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _base_url(self) -> str:
        if self.env == "STAGE":
            return self.BASE_URL_STAGE
        return self.BASE_URL_PROD

    def _generate_signature(self, params: dict) -> str:
        """
        Generate Paytm checksum (HMAC-SHA256) for the given params dict.

        Paytm's checksum algorithm sorts params alphabetically, concatenates
        them as key=value separated by '|', and HMAC-SHA256 signs with the
        merchant_key.  Returns a hex digest.
        """

        if not self.merchant_key:
            raise RuntimeError("PAYTM_MERCHANT_KEY not set - cannot sign")

        parts: List[str] = []
        for key in sorted(params.keys()):
            value = params[key]
            if value is None:
                continue
            parts.append(f"{key}={value}")
        body = "|".join(parts)
        return hmac.new(
            self.merchant_key.encode("utf-8"),
            body.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "merchantId": self.merchant_id,
        }

    # ------------------------------------------------------------------
    # API operations
    # ------------------------------------------------------------------

    def list_settlements(
        self,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> List[dict]:
        """
        Fetch settlements from Paytm Business API
        (GET /v3/settlement/settlement-report).
        """

        if not self.configured:
            log.warning("Paytm not configured")
            return []

        params = {
            "mid": self.merchant_id,
            "fromDate": (date_from or date.today()).strftime("%Y-%m-%d"),
            "toDate": (date_to or date.today()).strftime("%Y-%m-%d"),
            "pageNum": "1",
            "pageSize": "100",
        }
        params["checksum"] = self._generate_signature(params)

        url = f"{self._base_url()}{self.SETTLEMENT_PATH}"
        try:
            r = requests.get(url, headers=self._headers(),
                             params=params, timeout=60)
            r.raise_for_status()
            data = r.json()
            # Paytm returns either {"settlementList": [...]} or {"body": {...}}
            if isinstance(data, dict):
                return (
                    data.get("settlementList")
                    or data.get("body", {}).get("settlementList")
                    or data.get("result", {}).get("settlementList")
                    or []
                )
            return []
        except requests.RequestException as exc:
            log.error("Paytm list_settlements failed: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Tally sync
    # ------------------------------------------------------------------

    def sync_to_tally(
        self,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        write_to_tally: bool = False,
        bank_ledger: str = "Paytm",
    ) -> dict:
        """
        Fetch Paytm settlements and build Receipt vouchers in Tally.

        Args:
            date_from, date_to : settlement date range
            write_to_tally     : if True, push to Tally via
                                 build_receipt_voucher + create_vouchers_batch
            bank_ledger        : Tally ledger name for Paytm settlements
        """

        if not self.configured:
            return {
                "error": "Paytm not configured",
                "configured": False,
                "setup": self.get_config_status()["setup_instructions"],
            }

        settlements = self.list_settlements(date_from, date_to)
        if not settlements:
            return {
                "found": 0,
                "synced": 0,
                "message": "No Paytm settlements found in date range",
            }

        from core.tally_writer import build_receipt_voucher

        vouchers = []
        total_amount = 0.0
        for s in settlements:
            s_id = s.get("settlementId") or s.get("id") or ""
            amount = float(s.get("amount", 0) or s.get("settledAmount", 0) or 0)
            s_date = s.get("settleDate") or s.get("settlementDate") or ""
            s_date_str = str(s_date)[:10].replace("-", "") or date.today().strftime("%Y%m%d")
            customer = (
                s.get("merchantName")
                or s.get("customerName")
                or f"Paytm Settlement {s_id}"
            )
            narration = f"Paytm settlement {s_id}"

            vouchers.append(build_receipt_voucher(
                voucher_number=f"PAYTM-{s_id}" if s_id else f"PAYTM-{date.today().strftime('%Y%m%d')}",
                voucher_date=s_date_str,
                customer_name=str(customer)[:50],
                amount=amount,
                bank_ledger=bank_ledger,
                narration=narration,
            ))
            total_amount += amount

        if not write_to_tally:
            return {
                "found": len(vouchers),
                "total_amount": round(total_amount, 2),
                "dry_run": True,
                "message": (
                    f"Found {len(vouchers)} settlements. "
                    "Use write_to_tally=True to sync."
                ),
            }

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(
            vouchers, dry_run=False, confirm=True,
        )
        return {
            "found": len(vouchers),
            "total_amount": round(total_amount, 2),
            "vouchers_built": len(vouchers),
            "tally_write_result": result,
        }


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return PaytmBusiness().configured


def get_config_status() -> dict:
    return PaytmBusiness().get_config_status()


def sync_payments(date_from=None, date_to=None, write_to_tally: bool = False) -> dict:
    return PaytmBusiness().sync_to_tally(date_from, date_to, write_to_tally)
