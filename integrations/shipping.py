"""
JTech Tally Bridge - Shipping / Logistics API integrations

Modules:
  - delhivery  - Delhivery courier API
  - bluedart   - Blue Dart courier API
  - ekart      - Ekart (Flipkart group) courier API

All fetch shipment data → Tally freight bills / expenses.
Tier-gated: integration_delhivery, integration_bluedart, integration_ekart
"""

import os
import json
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# DELHIVERY
# ============================================================================

class DelhiveryAPI:
    """
    Delhivery courier API client.

    Setup:
      1. Register at https://www.delhivery.com (Shipway or Direct)
      2. Get API Token (Settings > API)
      3. Set env: DELHIVERY_API_TOKEN, DELHIVERY_CLIENT_ID
    """

    BASE_URL = "https://track.delhivery.com/api/v1"

    def __init__(self):
        self.api_token = os.environ.get("DELHIVERY_API_TOKEN")
        self.client_id = os.environ.get("DELHIVERY_CLIENT_ID")

    @property
    def configured(self) -> bool:
        return bool(self.api_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.delhivery.com\n"
                "2. Settings > API > Get token\n"
                "3. Set env: DELHIVERY_API_TOKEN, DELHIVERY_CLIENT_ID"
            ),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Token {self.api_token}",
                "Content-Type": "application/json"}

    def track_shipment(self, awb: str) -> Dict:
        """Track shipment by AWB number."""

        if not self.configured:
            return {"error": "Delhivery not configured"}

        url = f"{self.BASE_URL}/packages/json/"
        params = {"waybill": awb}
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            packages = data.get("ShipmentData", [])
            if packages:
                shipment = packages[0].get("Shipment", {})
                scan = shipment.get("Scan", [])
                return {
                    "awb": awb,
                    "status": shipment.get("Status", "Unknown"),
                    "courier": "Delhivery",
                    "current_location": scan[-1].get("ScanLocation", "") if scan else "",
                    "last_update": scan[-1].get("ScanTime", "") if scan else "",
                    "track_history": scan,
                }
            return {"awb": awb, "status": "Not Found"}
        except requests.RequestException as exc:
            log.error("Delhivery track failed: %s", exc)
            return {"error": str(exc)}

    def create_shipment(self, pickup_address: Dict, drop_address: Dict,
                        package: Dict, cod_amount: float = 0) -> Dict:
        """Create a new shipment / pickup request."""

        if not self.configured:
            return {"error": "Delhivery not configured"}

        url = f"{self.BASE_URL}/cmu/create.json"
        body = {
            "shipments": [{
                "name": drop_address.get("name", ""),
                "add": drop_address.get("address", ""),
                "city": drop_address.get("city", ""),
                "state": drop_address.get("state", ""),
                "country": drop_address.get("country", "India"),
                "phone": drop_address.get("phone", ""),
                "pin": drop_address.get("pincode", ""),
                "order": f"JTECH-{date.today().strftime('%Y%m%d')}-{os.getpid()}",
                "payment_mode": "COD" if cod_amount > 0 else "Prepaid",
                "cod_amount": cod_amount,
                "weight": package.get("weight", 0.5),
                "length": package.get("length", 10),
                "breadth": package.get("breadth", 10),
                "height": package.get("height", 10),
            }],
            "pickup_location": {
                "name": pickup_address.get("name", "Warehouse"),
                "add": pickup_address.get("address", ""),
                "city": pickup_address.get("city", ""),
                "state": pickup_address.get("state", ""),
                "country": "India",
                "phone": pickup_address.get("phone", ""),
                "pin": pickup_address.get("pincode", ""),
            },
        }
        try:
            r = requests.post(url, json=body, headers=self._headers(), timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("Delhivery create_shipment failed: %s", exc)
            return {"error": str(exc)}

    def fetch_invoices(self, from_date: date = None,
                       to_date: date = None) -> List[dict]:
        """Fetch Delhivery invoices/charges for accounting."""

        if not self.configured:
            return []

        url = f"{self.BASE_URL}/invoices/"
        params = {
            "from": (from_date or date.today() - timedelta(days=30)).strftime("%Y-%m-%d"),
            "to": (to_date or date.today()).strftime("%Y-%m-%d"),
        }
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("invoices", [])
        except requests.RequestException as exc:
            log.error("Delhivery fetch_invoices failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> Dict:
        invoices = self.fetch_invoices(from_date, to_date)
        if not invoices:
            return {"synced": 0, "message": "No Delhivery invoices"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for inv in invoices:
            amount = float(inv.get("amount", 0) or inv.get("total_charges", 0) or 0)
            inv_no = inv.get("invoice_no", "")
            vdate = (inv.get("invoice_date") or date.today().isoformat())[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"DLH-{inv_no}",
                voucher_date=vdate,
                supplier_name="Delhivery Courier",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"Delhivery freight charges invoice {inv_no}",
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
# BLUE DART
# ============================================================================

class BlueDartAPI:
    """
    Blue Dart courier API client.

    Setup:
      1. Register at https://www.bluedart.com
      2. Get License Key (Customer > API > Generate)
      3. Set env:
         BLUEDART_LICENSE_KEY, BLUEDART_LOGIN_ID, BLUEDART_APPOINTMENT_DATE
    """

    BASE_URL = "https://netconnect.bluedart.com/Ver1.7/ShippingAPI"

    def __init__(self):
        self.license_key = os.environ.get("BLUEDART_LICENSE_KEY")
        self.login_id = os.environ.get("BLUEDART_LOGIN_ID")

    @property
    def configured(self) -> bool:
        return bool(self.license_key and self.login_id)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.bluedart.com\n"
                "2. Customer > API > Generate license key\n"
                "3. Set env: BLUEDART_LICENSE_KEY, BLUEDART_LOGIN_ID"
            ),
        }

    def track_shipment(self, awb: str) -> Dict:
        if not self.configured:
            return {"error": "BlueDart not configured"}

        url = f"{self.BASE_URL}/TrackAPI/api/TrackShipment"
        params = {"awb": awb, "LicKey": self.license_key, "loginID": self.login_id}
        try:
            r = requests.get(url, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
            return {
                "awb": awb,
                "courier": "Blue Dart",
                "status": data.get("Status", "Unknown"),
                "current_location": data.get("CurrentLocation", ""),
                "expected_delivery": data.get("ExpectedDeliveryDate", ""),
                "track_history": data.get("TrackDetails", []),
            }
        except requests.RequestException as exc:
            log.error("BlueDart track failed: %s", exc)
            return {"error": str(exc)}

    def create_shipment(self, consignee: Dict, consignor: Dict,
                        package: Dict, cod_amount: float = 0) -> Dict:
        if not self.configured:
            return {"error": "BlueDart not configured"}

        url = f"{self.BASE_URL}/WayBill/api/WayBillGeneration"
        body = {
            "consignee": consignee,
            "consignor": consignor,
            "services": {
                "productType": "D" if cod_amount > 0 else "A",  # D = COD, A = Regular
                "codAmount": cod_amount,
                "weight": package.get("weight", 0.5),
                "dimensions": {
                    "length": package.get("length", 10),
                    "breadth": package.get("breadth", 10),
                    "height": package.get("height", 10),
                },
            },
            "loginID": self.login_id,
            "LicKey": self.license_key,
        }
        try:
            r = requests.post(url, json=body, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("BlueDart create_shipment failed: %s", exc)
            return {"error": str(exc)}

    def fetch_invoices(self, from_date: date = None,
                       to_date: date = None) -> List[dict]:
        if not self.configured:
            return []
        url = f"{self.BASE_URL}/BillingAPI/api/Invoices"
        params = {
            "from": (from_date or date.today() - timedelta(days=30)).strftime("%Y-%m-%d"),
            "to": (to_date or date.today()).strftime("%Y-%m-%d"),
            "loginID": self.login_id,
            "LicKey": self.license_key,
        }
        try:
            r = requests.get(url, params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("invoices", [])
        except requests.RequestException as exc:
            log.error("BlueDart fetch_invoices failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> Dict:
        invoices = self.fetch_invoices(from_date, to_date)
        if not invoices:
            return {"synced": 0, "message": "No BlueDart invoices"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for inv in invoices:
            amount = float(inv.get("amount", 0) or inv.get("total_amount", 0) or 0)
            inv_no = inv.get("invoice_no", "")
            vdate = (inv.get("invoice_date") or date.today().isoformat())[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"BD-{inv_no}",
                voucher_date=vdate,
                supplier_name="Blue Dart Courier",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"Blue Dart courier charges invoice {inv_no}",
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
# EKART
# ============================================================================

class EkartAPI:
    """
    Ekart courier API client (Flipkart group).

    Setup:
      1. Register at https://ekartlogistics.com
      2. Get Merchant ID, API key
      3. Set env:
         EKART_MERCHANT_ID, EKART_API_KEY
         EKART_API_BASE (default: https://api.ekartlogistics.com)
    """

    def __init__(self):
        self.merchant_id = os.environ.get("EKART_MERCHANT_ID")
        self.api_key = os.environ.get("EKART_API_KEY")
        self.base_url = os.environ.get("EKART_API_BASE", "https://api.ekartlogistics.com")

    @property
    def configured(self) -> bool:
        return bool(self.merchant_id and self.api_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://ekartlogistics.com\n"
                "2. Get Merchant ID and API key\n"
                "3. Set env: EKART_MERCHANT_ID, EKART_API_KEY"
            ),
        }

    def _headers(self) -> dict:
        return {"X-Merchant-ID": self.merchant_id,
                "X-API-Key": self.api_key,
                "Content-Type": "application/json"}

    def track_shipment(self, awb: str) -> Dict:
        if not self.configured:
            return {"error": "Ekart not configured"}

        url = f"{self.base_url}/v1/shipments/{awb}/track"
        try:
            r = requests.get(url, headers=self._headers(), timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("Ekart track failed: %s", exc)
            return {"error": str(exc)}

    def create_shipment(self, pickup_address: Dict, drop_address: Dict,
                        package: Dict) -> Dict:
        if not self.configured:
            return {"error": "Ekart not configured"}

        url = f"{self.base_url}/v1/shipments"
        body = {
            "merchant_id": self.merchant_id,
            "pickup": pickup_address,
            "drop": drop_address,
            "package": package,
        }
        try:
            r = requests.post(url, json=body, headers=self._headers(), timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("Ekart create_shipment failed: %s", exc)
            return {"error": str(exc)}

    def fetch_invoices(self, from_date: date = None,
                       to_date: date = None) -> List[dict]:
        if not self.configured:
            return []
        url = f"{self.base_url}/v1/invoices"
        params = {
            "from_date": (from_date or date.today() - timedelta(days=30)).strftime("%Y-%m-%d"),
            "to_date": (to_date or date.today()).strftime("%Y-%m-%d"),
        }
        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("invoices", [])
        except requests.RequestException as exc:
            log.error("Ekart fetch_invoices failed: %s", exc)
            return []

    def sync_to_tally(self, from_date: date = None, to_date: date = None,
                      write_to_tally: bool = False) -> Dict:
        invoices = self.fetch_invoices(from_date, to_date)
        if not invoices:
            return {"synced": 0, "message": "No Ekart invoices"}

        from core.tally_writer import build_payment_voucher

        vouchers = []
        for inv in invoices:
            amount = float(inv.get("amount", 0) or 0)
            inv_no = inv.get("invoice_no", "")
            vdate = (inv.get("invoice_date") or date.today().isoformat())[:10].replace("-", "")

            v = build_payment_voucher(
                voucher_number=f"EKT-{inv_no}",
                voucher_date=vdate,
                supplier_name="Ekart Logistics",
                amount=amount,
                bank_ledger="Bank Account",
                narration=f"Ekart courier charges invoice {inv_no}",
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

SHIPPING_CLIENTS = {
    "delhivery": DelhiveryAPI,
    "bluedart": BlueDartAPI,
    "ekart": EkartAPI,
}


def get_shipping_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in SHIPPING_CLIENTS.items()
    }


def track_shipment_any(awb: str, courier: str = None) -> Dict:
    """Auto-detect courier from AWB prefix and track."""

    # Auto-detect
    if courier is None:
        if awb.startswith(("1", "2", "3")) and len(awb) == 11:
            courier = "delhivery"
        elif awb.startswith(("6", "7", "8")):
            courier = "bluedart"
        elif awb.startswith("F"):
            courier = "ekart"
        else:
            courier = "delhivery"  # default

    cls = SHIPPING_CLIENTS.get(courier)
    if not cls:
        return {"error": f"Unknown courier: {courier}"}

    client = cls()
    if not client.configured:
        return {"error": f"{courier} not configured"}

    return client.track_shipment(awb)
