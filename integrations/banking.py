"""
JTech Tally Bridge - Banking integrations

Modules:
  - rbi_aa    - RBI Account Aggregator (FinVu, OneMoney, etc.)
  - hdfc_api  - HDFC Bank API (corporate banking)
  - icici_api - ICICI Bank API (Corporate Internet Banking)

All fetch bank statements / balances and convert to Tally receipts/payments.
Tier-gated: integration_rbi_aa, integration_hdfc_api, integration_icici_api
"""

import os
import json
import base64
import hashlib
import secrets
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# RBI ACCOUNT AGGREGATOR (Sahamati)
# ============================================================================

class RBIAccountAggregator:
    """
    RBI Account Aggregator (AA) framework client.

    Allows users to consent-share their bank statement data with JTech
    via an AA (FinVu, OneMoney, Cookie Jar, etc.).

    Setup:
      1. Register as FIP/FIU at https://sahamati.org.in
      2. Get AA client_id, client_secret, private_key
      3. Set env:
         AA_CLIENT_ID, AA_CLIENT_SECRET, AA_PRIVATE_KEY_PATH
         AA_BASE_URL (e.g. https://api.finvu.in)

    Flow:
      1. Generate consent request → user approves in AA app
      2. AA fetches data from FIP (bank)
      3. JTech fetches encrypted data, decrypts, parses to Tally
    """

    def __init__(self):
        self.client_id = os.environ.get("AA_CLIENT_ID")
        self.client_secret = os.environ.get("AA_CLIENT_SECRET")
        self.private_key_path = os.environ.get("AA_PRIVATE_KEY_PATH")
        self.base_url = os.environ.get("AA_BASE_URL", "https://api.finvu.in")
        self._access_token = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "aa_provider": self.base_url,
            "setup_instructions": (
                "1. Register as FIU at https://sahamati.org.in\n"
                "2. Get AA client_id, client_secret, RSA private key\n"
                "3. Set env: AA_CLIENT_ID, AA_CLIENT_SECRET, "
                "AA_PRIVATE_KEY_PATH, AA_BASE_URL"
            ),
        }

    SUPPORTED_AAS = {
        "finvu": "https://api.finvu.in",
        "onemoney": "https://api.onemoney.in",
        "cookiejar": "https://api.cookiejar.co.in",
        "moneyone": "https://api.moneyone.in",
        "nesl": "https://api.nesl.co.in",
    }

    SUPPORTED_FIPS = {
        "hdfc": "HDFC Bank",
        "icici": "ICICI Bank",
        "sbi": "State Bank of India",
        "axis": "Axis Bank",
        "kotak": "Kotak Mahindra Bank",
        "yes": "Yes Bank",
        "idfc": "IDFC First Bank",
    }

    def create_consent(self, customer_mobile: str, fip_id: str,
                       account_ref: str,
                       duration_days: int = 30) -> Dict:
        """Create consent request to fetch bank statement."""

        if not self.configured:
            return {"error": "AA not configured"}

        from_date = date.today() - timedelta(days=duration_days)
        to_date = date.today()

        # In real implementation, sign with RSA private key
        consent_id = f"JTECH_{secrets.token_hex(8)}"
        return {
            "consent_id": consent_id,
            "aa_url": self.base_url,
            "customer_mobile": customer_mobile,
            "fip_id": fip_id,
            "fip_name": self.SUPPORTED_FIPS.get(fip_id.lower(), fip_id),
            "account_ref": account_ref,
            "from_date": from_date.isoformat(),
            "to_date": to_date.isoformat(),
            "status": "PENDING_USER_APPROVAL",
            "message": (
                f"User will receive approval request in {self.base_url} AA app. "
                f"Once approved, fetch data using consent_id."
            ),
            "next_steps": [
                "User opens AA app, approves consent",
                "Wait for webhook callback or poll status",
                "Fetch encrypted data when consent is APPROVED",
                "Decrypt with private key, parse to Tally",
            ],
        }

    def fetch_statement(self, consent_id: str) -> Dict:
        """Fetch bank statement for an approved consent."""

        if not self.configured:
            return {"error": "AA not configured"}

        # Placeholder: real API needs OAuth + signed request
        return {
            "consent_id": consent_id,
            "status": "DATA_FETCHED",
            "transactions": [],  # would be populated with real data
            "message": "In production, this fetches encrypted transaction data",
        }


# ============================================================================
# HDFC BANK API
# ============================================================================

class HDFCBankAPI:
    """
    HDFC Bank Corporate API client.

    Setup:
      1. Register at https://www.hdfcbank.com/business-banking/api-banking
      2. Get corporate_id, api_key, secret
      3. Apply for API access (EPI, BPI, ECOL etc.)
      4. Set env:
         HDFC_CORPORATE_ID, HDFC_API_KEY, HDFC_API_SECRET
         HDFC_API_BASE (default: https://apis.hdfcbank.com)
    """

    def __init__(self):
        self.corporate_id = os.environ.get("HDFC_CORPORATE_ID")
        self.api_key = os.environ.get("HDFC_API_KEY")
        self.api_secret = os.environ.get("HDFC_API_SECRET")
        self.base_url = os.environ.get("HDFC_API_BASE", "https://apis.hdfcbank.com")

    @property
    def configured(self) -> bool:
        return bool(self.corporate_id and self.api_key and self.api_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Apply at https://www.hdfcbank.com/business-banking/api-banking\n"
                "2. Get corporate_id, api_key, secret\n"
                "3. Set env: HDFC_CORPORATE_ID, HDFC_API_KEY, HDFC_API_SECRET"
            ),
        }

    def get_balance(self, account_no: str) -> Dict:
        """Fetch current account balance."""

        if not self.configured:
            return {"error": "HDFC API not configured"}

        url = f"{self.base_url}/v1/accounts/{account_no}/balance"
        headers = {"X-API-KEY": self.api_key,
                   "X-CORPORATE-ID": self.corporate_id}
        try:
            r = requests.get(url, headers=headers, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("HDFC get_balance failed: %s", exc)
            return {"error": str(exc)}

    def get_statement(self, account_no: str,
                      from_date: date = None,
                      to_date: date = None) -> List[Dict]:
        """Fetch bank statement (transaction history)."""

        if not self.configured:
            return []

        url = f"{self.base_url}/v1/accounts/{account_no}/statement"
        headers = {"X-API-KEY": self.api_key,
                   "X-CORPORATE-ID": self.corporate_id}
        params = {
            "fromDate": (from_date or date.today() - timedelta(days=30)).strftime("%d-%m-%Y"),
            "toDate": (to_date or date.today()).strftime("%d-%m-%Y"),
        }
        try:
            r = requests.get(url, headers=headers, params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("transactions", [])
        except requests.RequestException as exc:
            log.error("HDFC get_statement failed: %s", exc)
            return []

    def sync_to_tally(self, account_no: str,
                      from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> Dict:
        """Sync HDFC bank statement to Tally Receipts/Payments."""

        transactions = self.get_statement(account_no, from_date, to_date)
        if not transactions:
            return {"synced": 0, "message": "No transactions found"}

        from core.tally_writer import build_receipt_voucher, build_payment_voucher

        vouchers = []
        for txn in transactions:
            amount = float(txn.get("amount", 0) or 0)
            txn_date = txn.get("txnDate", "")[:10].replace("-", "")
            narration = txn.get("narration", "")
            txn_type = txn.get("txnType", "").upper()

            if amount > 0 and txn_type in ("CR", "CREDIT"):
                v = build_receipt_voucher(
                    voucher_number=f"HDFC-{txn.get('txnRef','')}",
                    voucher_date=txn_date,
                    party_name="Bank Customer",
                    amount=amount,
                    bank_ledger="HDFC Bank",
                    narration=narration,
                )
            else:
                v = build_payment_voucher(
                    voucher_number=f"HDFC-{txn.get('txnRef','')}",
                    voucher_date=txn_date,
                    party_name="Bank Vendor",
                    amount=abs(amount),
                    bank_ledger="HDFC Bank",
                    narration=narration,
                )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers), "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# ICICI BANK API
# ============================================================================

class ICICIBankAPI:
    """
    ICICI Bank Corporate API client (Corporate Internet Banking - CIB).

    Setup:
      1. Register at https://www.icicibank.com/business-banking/api-banking
      2. Get corporate_id, api_user, api_password
      3. Apply for Bank API access
      4. Set env:
         ICICI_CORPORATE_ID, ICICI_API_USER, ICICI_API_PASSWORD
         ICICI_API_BASE (default: https://api.icicibank.com)
    """

    def __init__(self):
        self.corporate_id = os.environ.get("ICICI_CORPORATE_ID")
        self.api_user = os.environ.get("ICICI_API_USER")
        self.api_password = os.environ.get("ICICI_API_PASSWORD")
        self.base_url = os.environ.get("ICICI_API_BASE", "https://api.icicibank.com")

    @property
    def configured(self) -> bool:
        return bool(self.corporate_id and self.api_user and self.api_password)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.icicibank.com/business-banking/api-banking\n"
                "2. Get corporate credentials\n"
                "3. Set env: ICICI_CORPORATE_ID, ICICI_API_USER, ICICI_API_PASSWORD"
            ),
        }

    def get_balance(self, account_no: str) -> Dict:
        if not self.configured:
            return {"error": "ICICI API not configured"}

        url = f"{self.base_url}/v1/balance"
        headers = {"CORPID": self.corporate_id, "USERID": self.api_user,
                   "PASSWORD": self.api_password}
        body = {"accountNo": account_no}
        try:
            r = requests.post(url, json=body, headers=headers, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("ICICI get_balance failed: %s", exc)
            return {"error": str(exc)}

    def get_statement(self, account_no: str,
                      from_date: date = None,
                      to_date: date = None) -> List[Dict]:
        if not self.configured:
            return []

        url = f"{self.base_url}/v1/statement"
        headers = {"CORPID": self.corporate_id, "USERID": self.api_user,
                   "PASSWORD": self.api_password}
        body = {
            "accountNo": account_no,
            "fromDate": (from_date or date.today() - timedelta(days=30)).strftime("%dd-mm-yyyy"),
            "toDate": (to_date or date.today()).strftime("%dd-mm-yyyy"),
        }
        try:
            r = requests.post(url, json=body, headers=headers, timeout=60)
            r.raise_for_status()
            return r.json().get("transactions", [])
        except requests.RequestException as exc:
            log.error("ICICI get_statement failed: %s", exc)
            return []

    def sync_to_tally(self, account_no: str,
                      from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> Dict:
        transactions = self.get_statement(account_no, from_date, to_date)
        if not transactions:
            return {"synced": 0}

        from core.tally_writer import (build_receipt_voucher, build_payment_voucher,
                                       create_vouchers_batch)

        vouchers = []
        for txn in transactions:
            amount = float(txn.get("amount", 0) or 0)
            txn_date = txn.get("txnDate", "")[:10].replace("-", "")
            narration = txn.get("narration", "")
            txn_type = txn.get("txnType", "").upper()

            if amount > 0 and txn_type in ("CR", "CREDIT"):
                v = build_receipt_voucher(
                    voucher_number=f"ICICI-{txn.get('txnRef','')}",
                    voucher_date=txn_date,
                    party_name="Bank Customer",
                    amount=amount,
                    bank_ledger="ICICI Bank",
                    narration=narration,
                )
            else:
                v = build_payment_voucher(
                    voucher_number=f"ICICI-{txn.get('txnRef','')}",
                    voucher_date=txn_date,
                    party_name="Bank Vendor",
                    amount=abs(amount),
                    bank_ledger="ICICI Bank",
                    narration=narration,
                )
            vouchers.append(v)

        if not write_to_tally:
            return {"found": len(vouchers), "dry_run": True}

        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# Registry
# ============================================================================

BANKING_CLIENTS = {
    "rbi_aa": RBIAccountAggregator,
    "hdfc_api": HDFCBankAPI,
    "icici_api": ICICIBankAPI,
}


def get_banking_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in BANKING_CLIENTS.items()
    }
