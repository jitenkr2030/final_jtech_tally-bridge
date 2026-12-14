"""
JTech Tally Bridge - Amazon seller data import

Imports Amazon seller data into Tally as Sales vouchers.

ENVIRONMENT VARIABLES NEEDED:
- AMAZON_LWA_CLIENT_ID: LWA client ID
- AMAZON_LWA_CLIENT_SECRET: LWA client secret
- AMAZON_REFRESH_TOKEN: LWA refresh token
- AMAZON_MARKETPLACE_ID: Marketplace ID (default: A21TJRUUN4KGV for India)
- AMAZON_SELLER_ID: Seller ID

SETUP:
1. Go to https://sellercentral.amazon.com
2. Apps & Services > Develop Apps > Create app
3. Get LWA client_id, client_secret
4. Authorize and get refresh_token
5. Set env vars

API: https://sellingpartnerapi-na.amazon.com/ (or regional)

Tier: Enterprise (amazon_data_import)
"""

import os
import json
from datetime import datetime, date
from typing import Optional, List

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


MARKETPLACES = {
    "IN": "A21TJRUUN4KGV",
    "US": "ATVPDKIKX0DER",
    "UK": "A1F83G8C2ARO7P",
    "DE": "A1PA6795UKMFR9",
    "AE": "A2VIGQ35RCS4UG",
}


def _get_api_endpoint():
    """Get SP-API endpoint based on marketplace."""
    marketplace = os.environ.get("AMAZON_MARKETPLACE_ID", "A21TJRUUN4KGV")
    if marketplace == "A21TJRUUN4KGV":
        return "https://sellingpartnerapi.amazonservices.in"
    return "https://sellingpartnerapi-na.amazon.com"


def is_configured() -> bool:
    return bool(
        os.environ.get("AMAZON_LWA_CLIENT_ID") and
        os.environ.get("AMAZON_LWA_CLIENT_SECRET") and
        os.environ.get("AMAZON_REFRESH_TOKEN")
    )


def get_config_status() -> dict:
    return {
        "configured": is_configured(),
        "has_client_id": bool(os.environ.get("AMAZON_LWA_CLIENT_ID")),
        "has_client_secret": bool(os.environ.get("AMAZON_LWA_CLIENT_SECRET")),
        "has_refresh_token": bool(os.environ.get("AMAZON_REFRESH_TOKEN")),
        "marketplace": os.environ.get("AMAZON_MARKETPLACE_ID", "A21TJRUUN4KGV (India)"),
        "setup_instructions": (
            "1. Register at https://sellercentral.amazon.com  \n"
            "2. Apps & Services > Develop Apps > Create  \n"
            "3. Get LWA client_id, client_secret  \n"
            "4. Authorize and get refresh_token  \n"
            "5. Set env: AMAZON_LWA_CLIENT_ID, AMAZON_LWA_CLIENT_SECRET,  \n"
            "   AMAZON_REFRESH_TOKEN, AMAZON_MARKETPLACE_ID"
        ),
    }


_access_token = None
_access_token_expiry = None


def get_access_token() -> str:
    """Get LWA access token (valid 1 hour)."""

    global _access_token, _access_token_expiry

    if _access_token and _access_token_expiry:
        if datetime.utcnow() < _access_token_expiry:
            return _access_token

    if not is_configured():
        raise RuntimeError("Amazon SP-API not configured")

    url = "https://api.amazon.com/auth/o2/token"
    body = {
        "grant_type": "refresh_token",
        "refresh_token": os.environ["AMAZON_REFRESH_TOKEN"],
        "client_id": os.environ["AMAZON_LWA_CLIENT_ID"],
        "client_secret": os.environ["AMAZON_LWA_CLIENT_SECRET"],
    }

    try:
        response = requests.post(url, data=body, timeout=30)
        response.raise_for_status()
        data = response.json()
        _access_token = data["access_token"]

        from datetime import timedelta
        _access_token_expiry = datetime.utcnow() + timedelta(
            seconds=int(data.get("expires_in", 3600)) - 60
        )
        return _access_token
    except requests.RequestException as exc:
        raise RuntimeError(f"LWA auth failed: {exc}") from exc


def list_orders(date_from: date = None, date_to: date = None,
                marketplace: str = "IN") -> List[dict]:
    """Fetch orders from Amazon SP-API."""

    if not is_configured():
        return []

    try:
        token = get_access_token()
    except RuntimeError:
        return []

    marketplace_id = MARKETPLACES.get(marketplace, MARKETPLACES["IN"])
    endpoint = _get_api_endpoint()

    url = f"{endpoint}/orders/v0/orders"
    headers = {
        "x-amz-access-token": token,
        "Content-Type": "application/json",
    }
    params = {
        "MarketplaceIds": marketplace_id,
        "CreatedAfter": (date_from or date.today()).isoformat() + "T00:00:00Z",
        "CreatedBefore": (date_to or date.today()).isoformat() + "T23:59:59Z",
    }

    try:
        response = requests.get(url, headers=headers, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
        return data.get("payload", {}).get("Orders", [])
    except requests.RequestException as exc:
        log.error("Amazon list_orders failed: %s", exc)
        return []


def get_order_items(order_id: str) -> List[dict]:
    """Fetch line items for a specific order."""

    if not is_configured():
        return []

    try:
        token = get_access_token()
    except RuntimeError:
        return []

    marketplace_id = os.environ.get("AMAZON_MARKETPLACE_ID", MARKETPLACES["IN"])
    endpoint = _get_api_endpoint()

    url = f"{endpoint}/orders/v0/orders/{order_id}/orderItems"
    headers = {"x-amz-access-token": token}
    params = {"MarketplaceIds": marketplace_id}

    try:
        response = requests.get(url, headers=headers, params=params, timeout=30)
        response.raise_for_status()
        return response.json().get("payload", {}).get("OrderItems", [])
    except requests.RequestException as exc:
        log.error("Amazon get_order_items failed: %s", exc)
        return []


def sync_orders(date_from: date = None, date_to: date = None,
                marketplace: str = "IN",
                write_to_tally: bool = False,
                confirm_tally_write: bool = True) -> dict:
    """
    Sync Amazon orders to Tally as Sales vouchers.

    Args:
        date_from: start date
        date_to: end date
        marketplace: country code
        write_to_tally: if True, create Sales vouchers in TallyPrime
        confirm_tally_write: ask confirmation
    """

    if not is_configured():
        return {
            "error": "Amazon SP-API not configured",
            "configured": False,
            "setup": get_config_status()["setup_instructions"],
        }

    orders = list_orders(date_from, date_to, marketplace)

    if not orders:
        return {"synced": 0, "message": "No orders found in date range"}

    # Build vouchers
    from core.tally_writer import build_sales_voucher

    vouchers = []
    for order in orders:
        order_id = order.get("AmazonOrderId", "")
        buyer_email = order.get("BuyerEmail", "")
        buyer_name = order.get("BuyerName", f"Amazon Customer {order_id}")
        order_total = float(order.get("OrderTotal", {}).get("Amount", 0))
        purchase_date = order.get("PurchaseDate", "")[:10].replace("-", "")

        # Get line items
        items = get_order_items(order_id)
        inventory_items = []
        for item in items:
            qty = int(float(item.get("QuantityOrdered", 1)))
            price = float(item.get("ItemPrice", {}).get("Amount", 0))
            inventory_items.append({
                "stock_item": item.get("SellerSKU", item.get("Title", "Amazon Item")),
                "qty": qty,
                "rate": price / qty if qty else 0,
                "amount": price,
            })

        voucher = build_sales_voucher(
            voucher_number=f"AMZ-{order_id}",
            voucher_date=purchase_date,
            customer_name=buyer_name[:50],
            amount=order_total,
            sales_ledger="Amazon Sales",
            narration=f"Amazon order {order_id}",
            inventory_items=inventory_items,
        )
        vouchers.append(voucher)

    if not write_to_tally:
        return {
            "found": len(vouchers),
            "total_value": sum(v["amount"] for v in vouchers),
            "dry_run": True,
            "message": f"Found {len(vouchers)} orders. Use write_to_tally=True to sync.",
        }

    from core.tally_writer import create_vouchers_batch
    result = create_vouchers_batch(
        vouchers, dry_run=False, confirm=confirm_tally_write,
    )

    return {
        "found": len(vouchers),
        "total_value": sum(v["amount"] for v in vouchers),
        "tally_write_result": result,
    }


def list_supported_marketplaces() -> dict:
    return {
        "marketplaces": [
            {"code": k, "id": v} for k, v in MARKETPLACES.items()
        ]
    }
