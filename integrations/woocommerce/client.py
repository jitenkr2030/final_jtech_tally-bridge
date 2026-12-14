"""
JTech Tally Bridge - WooCommerce REST API integration

Syncs WooCommerce orders to Tally Sales vouchers, and exposes
customer list for ledger-creation suggestions.

ENVIRONMENT VARIABLES NEEDED:
- WC_STORE_URL       : WooCommerce store URL (e.g. https://shop.example.com)
- WC_CONSUMER_KEY    : REST API consumer key (ck_xxx)
- WC_CONSUMER_SECRET : REST API consumer secret (cs_xxx)

SETUP:
1. Log in to WooCommerce admin
2. WooCommerce > Settings > Advanced > REST API > Add key
3. Permissions: Read/Write, Description: JTech Tally Bridge
4. Set env: WC_STORE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET

API docs: https://woocommerce.github.io/woocommerce-rest-api-docs/

Tier: Business (woocommerce_sync)
"""

import os
from datetime import date
from typing import List, Optional

import requests
from requests.auth import HTTPBasicAuth

from config.logging_config import get_logger

log = get_logger(__name__)


class WooCommerceClient:
    """
    WooCommerce REST API (v3) client.

    Usage:
        client = WooCommerceClient()
        if client.configured:
            orders = client.list_orders(status="completed")
            client.sync_orders_to_tally(write_to_tally=True)
    """

    def __init__(self):
        self.store_url = (os.environ.get("WC_STORE_URL")
                          or os.environ.get("WOOCOMMERCE_URL", "")).rstrip("/")
        self.consumer_key = os.environ.get(
            "WC_CONSUMER_KEY",
            os.environ.get("WOOCOMMERCE_CONSUMER_KEY", ""),
        )
        self.consumer_secret = os.environ.get(
            "WC_CONSUMER_SECRET",
            os.environ.get("WOOCOMMERCE_CONSUMER_SECRET", ""),
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.store_url and self.consumer_key and self.consumer_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_store_url": bool(self.store_url),
            "has_consumer_key": bool(self.consumer_key),
            "has_consumer_secret": bool(self.consumer_secret),
            "base_url": self._base_url() if self.store_url else None,
            "setup_instructions": (
                "1. WooCommerce > Settings > Advanced > REST API  \n"
                "2. Add key (Read/Write permissions)  \n"
                "3. Set env: WC_STORE_URL, WC_CONSUMER_KEY, WC_CONSUMER_SECRET"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _base_url(self) -> str:
        return f"{self.store_url}/wp-json/wc/v3"

    def _auth(self) -> HTTPBasicAuth:
        if not self.configured:
            raise RuntimeError("WooCommerce not configured")
        return HTTPBasicAuth(self.consumer_key, self.consumer_secret)

    def _headers(self) -> dict:
        return {"Accept": "application/json", "Content-Type": "application/json"}

    # ------------------------------------------------------------------
    # API operations
    # ------------------------------------------------------------------

    def list_orders(
        self,
        status: str = "completed",
        per_page: int = 100,
        page: int = 1,
    ) -> List[dict]:
        """Fetch orders (GET /wp-json/wc/v3/orders)."""

        if not self.configured:
            log.warning("WooCommerce not configured")
            return []

        url = f"{self._base_url()}/orders"
        params = {"status": status, "per_page": per_page, "page": page}
        try:
            r = requests.get(url, auth=self._auth(),
                             headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json() or []
        except requests.RequestException as exc:
            log.error("WooCommerce list_orders failed: %s", exc)
            return []

    def list_customers(self, per_page: int = 100, page: int = 1) -> List[dict]:
        """Fetch customers (GET /wp-json/wc/v3/customers)."""

        if not self.configured:
            return []
        url = f"{self._base_url()}/customers"
        params = {"per_page": per_page, "page": page}
        try:
            r = requests.get(url, auth=self._auth(),
                             headers=self._headers(), params=params, timeout=60)
            r.raise_for_status()
            return r.json() or []
        except requests.RequestException as exc:
            log.error("WooCommerce list_customers failed: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Tally sync
    # ------------------------------------------------------------------

    def sync_orders_to_tally(
        self,
        status: str = "completed",
        per_page: int = 100,
        write_to_tally: bool = False,
        sales_ledger: str = "WooCommerce Sales",
        bank_ledger: str = "Bank A/C",
    ) -> dict:
        """Fetch WooCommerce orders and build Sales vouchers in Tally."""

        if not self.configured:
            return {
                "error": "WooCommerce not configured",
                "configured": False,
                "setup": self.get_config_status()["setup_instructions"],
            }

        orders = self.list_orders(status=status, per_page=per_page)
        if not orders:
            return {"found": 0, "synced": 0, "message": "No WooCommerce orders found"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        total_value = 0.0
        for o in orders:
            oid = str(o.get("id", ""))
            total = float(o.get("total", 0) or 0)
            total_value += total
            vdate_str = (o.get("date_created", "")[:10] or date.today().isoformat()).replace("-", "")
            customer = (
                o.get("billing", {}).get("first_name", "")
                or o.get("customer_name", "")
                or f"WooCommerce Customer {oid}"
            )

            items = []
            for li in o.get("line_items", []) or []:
                qty = int(float(li.get("quantity", 1) or 1))
                subtotal = float(li.get("subtotal", 0) or 0)
                rate = subtotal / qty if qty else 0.0
                items.append({
                    "stock_item": li.get("sku") or li.get("name", "WooCommerce Item"),
                    "qty": qty,
                    "rate": round(rate, 2),
                    "amount": round(subtotal, 2),
                })

            vouchers.append(build_sales_voucher(
                voucher_number=f"WC-{oid}",
                voucher_date=vdate_str,
                customer_name=str(customer)[:50],
                amount=round(total, 2),
                sales_ledger=sales_ledger,
                narration=f"WooCommerce order #{oid}",
                inventory_items=items,
            ))

        if not write_to_tally:
            return {
                "found": len(vouchers),
                "total_value": round(total_value, 2),
                "dry_run": True,
                "message": (
                    f"Found {len(vouchers)} WooCommerce orders. "
                    "Use write_to_tally=True to sync."
                ),
            }

        from core.tally_writer import create_vouchers_batch
        result = create_vouchers_batch(vouchers, dry_run=False, confirm=True)
        return {
            "found": len(vouchers),
            "total_value": round(total_value, 2),
            "vouchers_built": len(vouchers),
            "tally_write_result": result,
        }

    def sync_customers_to_tally(self, per_page: int = 100) -> dict:
        """
        Fetch customers and suggest ledger creation in Tally.

        We do NOT auto-create ledgers here - the user should review and
        approve the suggested names.  Returns a structured suggestion list.
        """

        customers = self.list_customers(per_page=per_page)
        suggestions = []
        for c in customers:
            suggestions.append({
                "tally_ledger_name": (c.get("first_name", "") + " " + c.get("last_name", "")).strip()[:50],
                "email": c.get("email", ""),
                "phone": c.get("billing", {}).get("phone", ""),
                "city": c.get("billing", {}).get("city", ""),
                "state": c.get("billing", {}).get("state", ""),
                "country": c.get("billing", {}).get("country", ""),
                "wc_customer_id": c.get("id"),
                "parent_group": "Sundry Debtors",
            })

        return {
            "found": len(suggestions),
            "suggested_ledgers": suggestions,
            "message": (
                "Review suggested ledgers and create them in Tally under "
                "'Sundry Debtors' before syncing WooCommerce orders."
            ),
        }


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return WooCommerceClient().configured


def get_config_status() -> dict:
    return WooCommerceClient().get_config_status()


def sync_orders(date_from=None, date_to=None, write_to_tally: bool = False) -> dict:
    return WooCommerceClient().sync_orders_to_tally(write_to_tally=write_to_tally)
