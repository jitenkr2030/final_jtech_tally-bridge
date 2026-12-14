"""
JTech Tally Bridge - E-commerce platform integrations

Modules:
  - flipkart     - Flipkart Seller API (V2)
  - meesho       - Meesho Seller API
  - snapdeal     - Snapdeal Seller API
  - indiamart    - IndiaMART Buyer Leads API
  - tradeindia   - TradeIndia Buyer Leads API

All sync sales/leads → Tally Sales vouchers.
Tier-gated: Enterprise (integration_flipkart, etc.)
"""

import os
import json
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# FLIPKART SELLER API
# ============================================================================

class FlipkartClient:
    """
    Flipkart Seller API V2 client.

    Setup:
      1. Register at https://seller.flipkart.com
      2. Get Client ID, Client Secret (Seller Dashboard > API Settings)
      3. Get FSN token (Seller Dashboard > API Tokens)
      4. Set env vars:
         FLIPKART_CLIENT_ID, FLIPKART_CLIENT_SECRET, FLIPKART_ACCESS_TOKEN
    """

    BASE_URL = "https://api.flipkart.net/sellers/v2"

    def __init__(self):
        self.client_id = os.environ.get("FLIPKART_CLIENT_ID")
        self.client_secret = os.environ.get("FLIPKART_CLIENT_SECRET")
        self.access_token = os.environ.get("FLIPKART_ACCESS_TOKEN")
        self._token_expiry = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_client_id": bool(self.client_id),
            "has_client_secret": bool(self.client_secret),
            "has_access_token": bool(self.access_token),
            "setup_instructions": (
                "1. Register at https://seller.flipkart.com\n"
                "2. Seller Dashboard > API Settings\n"
                "3. Get Client ID, Client Secret\n"
                "4. Set env: FLIPKART_CLIENT_ID, FLIPKART_CLIENT_SECRET, "
                "FLIPKART_ACCESS_TOKEN"
            ),
        }

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def list_orders(self, date_from: date = None,
                    date_to: date = None) -> List[dict]:
        """Fetch orders from Flipkart Seller API."""

        if not self.configured or not self.access_token:
            log.warning("Flipkart not configured")
            return []

        url = f"{self.BASE_URL}/orders/search"
        body = {
            "filter": {
                "states": ["APPROVED", "PACKED", "SHIPPED", "DELIVERED"],
                "dateRange": {
                    "from": (date_from or date.today() - timedelta(days=7)).isoformat(),
                    "to": (date_to or date.today()).isoformat(),
                },
            },
            "pagination": {"pageSize": 100, "pageNumber": 1},
        }

        try:
            r = requests.post(url, json=body, headers=self._headers(), timeout=60)
            r.raise_for_status()
            data = r.json()
            return data.get("orderItems") or data.get("orders", [])
        except requests.RequestException as exc:
            log.error("Flipkart list_orders failed: %s", exc)
            return []

    def sync_orders(self, date_from: date = None, date_to: date = None,
                    write_to_tally: bool = False) -> dict:
        """Sync Flipkart orders to Tally as Sales vouchers."""

        orders = self.list_orders(date_from, date_to)
        if not orders:
            return {"synced": 0, "message": "No Flipkart orders found"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        for o in orders:
            order_id = o.get("orderId", "")
            buyer = o.get("buyerName", f"Flipkart Customer {order_id}")
            amount = float(o.get("totalPrice", 0) or o.get("price", 0) or 0)
            vdate = o.get("orderDate", "")[:10].replace("-", "")

            items = []
            for li in o.get("items") or []:
                qty = int(float(li.get("quantity", 1) or 1))
                rate = float(li.get("sellingPrice", 0) or 0)
                items.append({
                    "stock_item": li.get("sku", li.get("title", "Flipkart Item")),
                    "qty": qty,
                    "rate": rate / qty if qty else 0,
                    "amount": rate,
                })

            voucher = build_sales_voucher(
                voucher_number=f"FK-{order_id}",
                voucher_date=vdate or date.today().strftime("%Y%m%d"),
                customer_name=buyer[:50],
                amount=amount,
                sales_ledger="Flipkart Sales",
                narration=f"Flipkart order {order_id}",
                inventory_items=items,
            )
            vouchers.append(voucher)

        if not write_to_tally:
            return {
                "found": len(vouchers),
                "total_value": sum(v["amount"] for v in vouchers),
                "dry_run": True,
            }

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# MEESHO SELLER API
# ============================================================================

class MeeshoClient:
    """
    Meesho Supplier API client.

    Setup:
      1. Register at https://supplier.meesho.com
      2. Get API key (Supplier Panel > Settings > API)
      3. Set env: MEESHO_API_KEY
    """

    BASE_URL = "https://supplier.meesho.com/api/v1"

    def __init__(self):
        self.api_key = os.environ.get("MEESHO_API_KEY")

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://supplier.meesho.com\n"
                "2. Settings > API > Generate API key\n"
                "3. Set env: MEESHO_API_KEY"
            ),
        }

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def list_orders(self, date_from: date = None,
                    date_to: date = None) -> List[dict]:
        """Fetch Meesho orders."""

        if not self.configured:
            return []

        url = f"{self.BASE_URL}/orders"
        params = {
            "from_date": (date_from or date.today() - timedelta(days=7)).isoformat(),
            "to_date": (date_to or date.today()).isoformat(),
            "limit": 100,
        }

        try:
            r = requests.get(url, headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("data", {}).get("orders", [])
        except requests.RequestException as exc:
            log.error("Meesho list_orders failed: %s", exc)
            return []

    def sync_orders(self, date_from: date = None, date_to: date = None,
                    write_to_tally: bool = False) -> dict:
        """Sync Meesho orders to Tally."""

        orders = self.list_orders(date_from, date_to)
        if not orders:
            return {"synced": 0, "message": "No Meesho orders found"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        for o in orders:
            oid = o.get("order_id", "")
            amount = float(o.get("total_amount", 0) or 0)
            buyer = o.get("customer_name", f"Meesho Customer {oid}")
            vdate = o.get("order_date", "")[:10].replace("-", "")

            items = []
            for li in o.get("products") or []:
                qty = int(float(li.get("quantity", 1) or 1))
                rate = float(li.get("supplier_price", 0) or 0)
                items.append({
                    "stock_item": li.get("sku", li.get("name", "Meesho Item")),
                    "qty": qty, "rate": rate / qty if qty else 0, "amount": rate,
                })

            vouchers.append(build_sales_voucher(
                voucher_number=f"MS-{oid}",
                voucher_date=vdate or date.today().strftime("%Y%m%d"),
                customer_name=buyer[:50],
                amount=amount,
                sales_ledger="Meesho Sales",
                narration=f"Meesho order {oid}",
                inventory_items=items,
            ))

        if not write_to_tally:
            return {"found": len(vouchers), "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# SNAPDEAL SELLER API
# ============================================================================

class SnapdealClient:
    """
    Snapdeal Seller API client.

    Setup:
      1. Register at https://seller.snapdeal.com
      2. Get API key (Seller Panel > API Tokens)
      3. Set env: SNAPDEAL_API_KEY, SNAPDEAL_CLIENT_CODE
    """

    BASE_URL = "https://apigateway.snapdeal.com/seller-api"

    def __init__(self):
        self.api_key = os.environ.get("SNAPDEAL_API_KEY")
        self.client_code = os.environ.get("SNAPDEAL_CLIENT_CODE")

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.client_code)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://seller.snapdeal.com\n"
                "2. Seller Panel > API Tokens\n"
                "3. Set env: SNAPDEAL_API_KEY, SNAPDEAL_CLIENT_CODE"
            ),
        }

    def list_orders(self, date_from: date = None,
                    date_to: date = None) -> List[dict]:
        if not self.configured:
            return []

        url = f"{self.BASE_URL}/orders/search"
        headers = {"X-Auth-Token": self.api_key, "client-code": self.client_code}
        body = {
            "fromDate": (date_from or date.today() - timedelta(days=7)).isoformat(),
            "toDate": (date_to or date.today()).isoformat(),
        }
        try:
            r = requests.post(url, json=body, headers=headers, timeout=60)
            r.raise_for_status()
            return r.json().get("orders", [])
        except requests.RequestException as exc:
            log.error("Snapdeal list_orders failed: %s", exc)
            return []

    def sync_orders(self, date_from: date = None, date_to: date = None,
                    write_to_tally: bool = False) -> dict:
        orders = self.list_orders(date_from, date_to)
        if not orders:
            return {"synced": 0, "message": "No Snapdeal orders found"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        for o in orders:
            oid = o.get("code", o.get("orderId", ""))
            amount = float(o.get("totalPrice", 0) or 0)
            vdate = o.get("createdOn", "")[:10].replace("-", "")

            items = []
            for li in o.get("orderItems") or []:
                qty = int(float(li.get("quantity", 1) or 1))
                rate = float(li.get("sellingPrice", 0) or 0)
                items.append({
                    "stock_item": li.get("skuCode", li.get("title", "Snapdeal Item")),
                    "qty": qty, "rate": rate / qty if qty else 0, "amount": rate,
                })

            vouchers.append(build_sales_voucher(
                voucher_number=f"SD-{oid}",
                voucher_date=vdate or date.today().strftime("%Y%m%d"),
                customer_name="Snapdeal Customer",
                amount=amount,
                sales_ledger="Snapdeal Sales",
                narration=f"Snapdeal order {oid}",
                inventory_items=items,
            ))

        if not write_to_tally:
            return {"found": len(vouchers), "dry_run": True}

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {"found": len(vouchers), "tally_write_result": result}


# ============================================================================
# INDIAMART BUYER LEADS API
# ============================================================================

class IndiaMARTClient:
    """
    IndiaMART Buyer Leads API client.

    Setup:
      1. Register at https://seller.indiamart.com
      2. Get CRM key (Seller Dashboard > CRM > API Settings)
      3. Set env: INDIAMART_CRM_KEY
    """

    BASE_URL = "https://mapi.indiamart.com/wservce/crmapicommon/v2"

    def __init__(self):
        self.crm_key = os.environ.get("INDIAMART_CRM_KEY")

    @property
    def configured(self) -> bool:
        return bool(self.crm_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://seller.indiamart.com\n"
                "2. Seller Dashboard > CRM > API Settings\n"
                "3. Set env: INDIAMART_CRM_KEY"
            ),
        }

    def fetch_leads(self, start_time: datetime = None,
                    end_time: datetime = None) -> List[dict]:
        """Fetch buyer leads from IndiaMART."""

        if not self.configured:
            return []

        now = datetime.utcnow()
        params = {
            "key": self.crm_key,
            "start_time": (start_time or now - timedelta(days=1)).strftime("%d %b %Y, %H:%M:%S"),
            "end_time": (end_time or now).strftime("%d %b %Y, %H:%M:%S"),
            "format": "json",
        }

        try:
            r = requests.get(self.BASE_URL, params=params, timeout=60)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else data.get("RESULT", [])
        except requests.RequestException as exc:
            log.error("IndiaMART fetch_leads failed: %s", exc)
            return []

    def sync_leads_to_tally(self, leads: List[dict],
                            write_to_tally: bool = False) -> dict:
        """Convert IndiaMART leads to Tally customer ledgers."""

        if not leads:
            return {"synced": 0, "message": "No IndiaMART leads to sync"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        for lead in leads:
            lead_id = lead.get("QUERY_ID", "")
            buyer = lead.get("SENDERNAME", f"IndiaMART Buyer {lead_id}")
            requirement = lead.get("SUBJECT", lead.get("REQ_PRODUCT", ""))
            contact = lead.get("MOB", lead.get("EMAIL", ""))

            # IndiaMART leads are inquiries, not invoices
            # Create an entry as "Sales Inquiry" voucher (Sales Order in Tally)
            # Here we just create a placeholder sales voucher
            vouchers.append({
                "lead_id": lead_id,
                "buyer": buyer,
                "requirement": requirement,
                "contact": contact,
                "city": lead.get("CITY_NAME", ""),
                "state": lead.get("STATE", ""),
                "country": lead.get("COUNTRY_NAME", "India"),
                "message": lead.get("MESSAGE", ""),
                "date": lead.get("DATE_TIME", ""),
            })

        return {
            "found": len(vouchers),
            "leads": vouchers[:50],
            "message": "Leads retrieved - create sales orders/quotations in Tally manually",
        }


# ============================================================================
# TRADEINDIA BUYER LEADS API
# ============================================================================

class TradeIndiaClient:
    """
    TradeIndia Buyer Leads API client.

    Setup:
      1. Register at https://www.tradeindia.com
      2. Get profile_id and API key (My Account > API)
      3. Set env: TRADEINDIA_PROFILE_ID, TRADEINDIA_API_KEY
    """

    BASE_URL = "https://www.tradeindia.com/api/v1"

    def __init__(self):
        self.profile_id = os.environ.get("TRADEINDIA_PROFILE_ID")
        self.api_key = os.environ.get("TRADEINDIA_API_KEY")

    @property
    def configured(self) -> bool:
        return bool(self.profile_id and self.api_key)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Register at https://www.tradeindia.com\n"
                "2. My Account > API > Get profile_id and key\n"
                "3. Set env: TRADEINDIA_PROFILE_ID, TRADEINDIA_API_KEY"
            ),
        }

    def fetch_leads(self, days: int = 7) -> List[dict]:
        """Fetch buyer leads from TradeIndia."""

        if not self.configured:
            return []

        url = f"{self.BASE_URL}/leads/{self.profile_id}.json"
        params = {"api_key": self.api_key, "days": days}

        try:
            r = requests.get(url, params=params, timeout=60)
            r.raise_for_status()
            data = r.json()
            return data.get("leads", [])
        except requests.RequestException as exc:
            log.error("TradeIndia fetch_leads failed: %s", exc)
            return []

    def sync_leads(self, days: int = 7, write_to_tally: bool = False) -> dict:
        leads = self.fetch_leads(days)
        if not leads:
            return {"synced": 0, "message": "No TradeIndia leads found"}

        formatted = []
        for l in leads:
            formatted.append({
                "lead_id": l.get("id", ""),
                "buyer": l.get("buyer_name", ""),
                "requirement": l.get("requirement", ""),
                "email": l.get("email", ""),
                "phone": l.get("phone", ""),
                "city": l.get("city", ""),
                "country": l.get("country", "India"),
                "date": l.get("inquiry_date", ""),
            })

        return {
            "found": len(formatted),
            "leads": formatted[:50],
            "message": "Leads retrieved - create quotations in Tally",
        }


# ============================================================================
# Registry & status
# ============================================================================

ECOMMERCE_CLIENTS = {
    "flipkart": FlipkartClient,
    "meesho": MeeshoClient,
    "snapdeal": SnapdealClient,
    "indiamart": IndiaMARTClient,
    "tradeindia": TradeIndiaClient,
}


def get_ecommerce_status() -> dict:
    """Get config status for all e-commerce integrations."""

    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in ECOMMERCE_CLIENTS.items()
    }
