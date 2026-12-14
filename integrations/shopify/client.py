"""
JTech Tally Bridge - Shopify Admin REST API integration

Syncs Shopify orders to Tally Sales vouchers and exposes
products/customers for inventory and ledger-creation suggestions.

ENVIRONMENT VARIABLES NEEDED:
- SHOPIFY_SHOP_DOMAIN    : e.g. mystore.myshopify.com (no protocol)
- SHOPIFY_ACCESS_TOKEN   : Admin API access token (shpat_xxx)
- SHOPIFY_API_VERSION    : default 2024-01

SETUP:
1. Shopify Admin > Apps > Develop apps > Create an app
2. Configure Admin API access scopes (read_orders, read_products,
   read_customers, read_inventory)
3. Install app and copy the Admin API access token
4. Set env: SHOPIFY_SHOP_DOMAIN, SHOPIFY_ACCESS_TOKEN, SHOPIFY_API_VERSION

API docs: https://shopify.dev/docs/api/admin-rest

Tier: Business (shopify_sync)
"""

import os
from datetime import date
from typing import List, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class ShopifyClient:
    """
    Shopify Admin REST API client.

    Usage:
        client = ShopifyClient()
        if client.configured:
            orders = client.list_orders(status="any")
            client.sync_orders_to_tally(write_to_tally=True)
    """

    DEFAULT_API_VERSION = "2024-01"

    def __init__(self):
        self.shop_domain = (
            os.environ.get("SHOPIFY_SHOP_DOMAIN")
            or os.environ.get("SHOPIFY_SHOP_URL", "")
        ).strip().rstrip("/")
        # Strip protocol if accidentally included
        if "://" in self.shop_domain:
            self.shop_domain = self.shop_domain.split("://", 1)[1]
        self.access_token = os.environ.get("SHOPIFY_ACCESS_TOKEN", "")
        self.api_version = os.environ.get(
            "SHOPIFY_API_VERSION", self.DEFAULT_API_VERSION
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.shop_domain and self.access_token)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_shop_domain": bool(self.shop_domain),
            "has_access_token": bool(self.access_token),
            "api_version": self.api_version,
            "base_url": self._base_url() if self.shop_domain else None,
            "setup_instructions": (
                "1. Shopify Admin > Apps > Develop apps > Create  \n"
                "2. Configure Admin API scopes (read_orders, read_products, "
                "read_customers, read_inventory)  \n"
                "3. Install app and copy Admin API access token  \n"
                "4. Set env: SHOPIFY_SHOP_DOMAIN, SHOPIFY_ACCESS_TOKEN, "
                "SHOPIFY_API_VERSION"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _base_url(self) -> str:
        return f"https://{self.shop_domain}/admin/api/{self.api_version}"

    def _headers(self) -> dict:
        return {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
        }

    # ------------------------------------------------------------------
    # API operations
    # ------------------------------------------------------------------

    def list_orders(self, status: str = "any", limit: int = 250,
                    page_info: Optional[str] = None) -> List[dict]:
        """Fetch orders (GET /admin/api/{v}/orders.json)."""

        if not self.configured:
            log.warning("Shopify not configured")
            return []

        url = f"{self._base_url()}/orders.json"
        params = {"status": status, "limit": min(limit, 250)}
        if page_info:
            params = {"limit": min(limit, 250), "page_info": page_info}

        try:
            r = requests.get(url, headers=self._headers(),
                             params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("orders", []) or []
        except requests.RequestException as exc:
            log.error("Shopify list_orders failed: %s", exc)
            return []

    def list_products(self, limit: int = 250,
                      page_info: Optional[str] = None) -> List[dict]:
        """Fetch products (GET /admin/api/{v}/products.json)."""

        if not self.configured:
            return []
        url = f"{self._base_url()}/products.json"
        params = {"limit": min(limit, 250)} if not page_info else \
                 {"limit": min(limit, 250), "page_info": page_info}
        try:
            r = requests.get(url, headers=self._headers(),
                             params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("products", []) or []
        except requests.RequestException as exc:
            log.error("Shopify list_products failed: %s", exc)
            return []

    def list_customers(self, limit: int = 250,
                       page_info: Optional[str] = None) -> List[dict]:
        """Fetch customers (GET /admin/api/{v}/customers.json)."""

        if not self.configured:
            return []
        url = f"{self._base_url()}/customers.json"
        params = {"limit": min(limit, 250)} if not page_info else \
                 {"limit": min(limit, 250), "page_info": page_info}
        try:
            r = requests.get(url, headers=self._headers(),
                             params=params, timeout=60)
            r.raise_for_status()
            return r.json().get("customers", []) or []
        except requests.RequestException as exc:
            log.error("Shopify list_customers failed: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Tally sync
    # ------------------------------------------------------------------

    def sync_orders_to_tally(
        self,
        status: str = "any",
        limit: int = 250,
        write_to_tally: bool = False,
        sales_ledger: str = "Shopify Sales",
        bank_ledger: str = "Bank A/C",
    ) -> dict:
        """Fetch Shopify orders and build Sales vouchers in Tally."""

        if not self.configured:
            return {
                "error": "Shopify not configured",
                "configured": False,
                "setup": self.get_config_status()["setup_instructions"],
            }

        orders = self.list_orders(status=status, limit=limit)
        if not orders:
            return {"found": 0, "synced": 0, "message": "No Shopify orders found"}

        from core.tally_writer import build_sales_voucher

        vouchers = []
        total_value = 0.0
        for o in orders:
            oid = str(o.get("name", o.get("id", "")))
            # Shopify order total is in the shop's currency; convert later if needed
            total = float(o.get("total_price", 0) or 0)
            total_value += total
            vdate_str = (o.get("created_at", "")[:10] or date.today().isoformat()).replace("-", "")

            customer_name = (
                (o.get("customer") or {}).get("first_name", "")
                or (o.get("shipping_address") or {}).get("first_name", "")
                or f"Shopify Customer {oid}"
            )

            items = []
            for li in o.get("line_items", []) or []:
                qty = int(float(li.get("quantity", 1) or 1))
                price = float(li.get("price", 0) or 0)
                items.append({
                    "stock_item": li.get("sku") or li.get("title", "Shopify Item"),
                    "qty": qty,
                    "rate": round(price, 2),
                    "amount": round(price * qty, 2),
                })

            vouchers.append(build_sales_voucher(
                voucher_number=f"SHOP-{oid}".replace("#", ""),
                voucher_date=vdate_str,
                customer_name=str(customer_name)[:50],
                amount=round(total, 2),
                sales_ledger=sales_ledger,
                narration=f"Shopify order {oid}",
                inventory_items=items,
            ))

        if not write_to_tally:
            return {
                "found": len(vouchers),
                "total_value": round(total_value, 2),
                "dry_run": True,
                "message": (
                    f"Found {len(vouchers)} Shopify orders. "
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

    def sync_inventory_to_tally(self, limit: int = 250) -> dict:
        """
        Fetch Shopify products and suggest Tally stock items.

        Each product variant becomes a suggested stock item.
        """

        products = self.list_products(limit=limit)
        suggestions = []
        for p in products:
            for v in p.get("variants", []) or []:
                suggestions.append({
                    "stock_item_name": (
                        f"{p.get('title', 'Product')} - {v.get('title', 'Default')}"
                    )[:50],
                    "sku": v.get("sku", ""),
                    "barcode": v.get("barcode", ""),
                    "price": float(v.get("price", 0) or 0),
                    "grams": v.get("grams", 0),
                    "inventory_quantity": int(v.get("inventory_quantity", 0) or 0),
                    "shopify_product_id": p.get("id"),
                    "shopify_variant_id": v.get("id"),
                    "unit": "Nos",
                    "group": "Stock-in-Hand",
                })

        return {
            "found": len(suggestions),
            "suggested_stock_items": suggestions,
            "message": (
                "Review suggested stock items and create them in Tally under "
                "'Stock-in-Hand' before syncing Shopify orders."
            ),
        }


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return ShopifyClient().configured


def get_config_status() -> dict:
    return ShopifyClient().get_config_status()


def sync_orders(date_from=None, date_to=None, write_to_tally: bool = False) -> dict:
    return ShopifyClient().sync_orders_to_tally(write_to_tally=write_to_tally)
