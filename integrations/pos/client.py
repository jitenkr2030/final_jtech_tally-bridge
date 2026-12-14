"""
JTech Tally Bridge - Retail POS integration

Syncs retail Point-of-Sale systems to Tally vouchers.

ENVIRONMENT VARIABLES NEEDED:
- POS_PROVIDER: POS provider code (petpooja/posist/slickpos/gofrugal/generic)
- POS_API_KEY: API key for POS
- POS_STORE_ID: Store ID
- POS_API_ENDPOINT: Base API URL (for generic provider)

SETUP:
1. Get API credentials from your POS provider
2. Set env vars: POS_PROVIDER, POS_API_KEY, POS_STORE_ID
3. For generic: also set POS_API_ENDPOINT

Tier: Enterprise (retail_pos_integration)
"""

import os
from datetime import date, datetime
from typing import Optional, List

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


SUPPORTED_POS = [
    {"code": "petpooja", "name": "Petpooja", "api_type": "rest",
     "docs": "https://petpooja.com/api/docs"},
    {"code": "posist", "name": "Posist", "api_type": "rest",
     "docs": "https://posist.com/api"},
    {"code": "slickpos", "name": "SlickPOS", "api_type": "rest",
     "docs": "https://slickpos.com/api"},
    {"code": "gofrugal", "name": "Gofrugal", "api_type": "rest",
     "docs": "https://gofrugal.com/api"},
    {"code": "shopkeep", "name": "ShopKeep", "api_type": "rest",
     "docs": "https://shopkeep.com/api"},
    {"code": "generic", "name": "Generic REST POS", "api_type": "rest",
     "docs": "Configure POS_API_ENDPOINT"},
]


# Provider-specific API configs
POS_CONFIGS = {
    "petpooja": {
        "base_url": "https://api.petpooja.com/v1",
        "auth_type": "bearer",
        "sales_endpoint": "/reports/sales",
    },
    "posist": {
        "base_url": "https://api.posist.com/v1",
        "auth_type": "bearer",
        "sales_endpoint": "/reports/daily_sales",
    },
    "slickpos": {
        "base_url": "https://api.slickpos.com/v1",
        "auth_type": "bearer",
        "sales_endpoint": "/reports/sales",
    },
    "gofrugal": {
        "base_url": "https://api.gofrugal.com/v1",
        "auth_type": "bearer",
        "sales_endpoint": "/reports/sales",
    },
    "generic": {
        "base_url": "",  # From POS_API_ENDPOINT env
        "auth_type": "bearer",
        "sales_endpoint": "/sales",
    },
}


def is_configured() -> bool:
    return bool(
        os.environ.get("POS_PROVIDER") and
        os.environ.get("POS_API_KEY") and
        os.environ.get("POS_STORE_ID")
    )


def get_config_status() -> dict:
    return {
        "configured": is_configured(),
        "provider": os.environ.get("POS_PROVIDER", "not set"),
        "has_api_key": bool(os.environ.get("POS_API_KEY")),
        "has_store_id": bool(os.environ.get("POS_STORE_ID")),
        "endpoint": os.environ.get("POS_API_ENDPOINT", "auto"),
        "setup_instructions": (
            "1. Get API credentials from your POS provider  \n"
            "2. Set env: POS_PROVIDER, POS_API_KEY, POS_STORE_ID  \n"
            "3. For generic POS: also set POS_API_ENDPOINT"
        ),
    }


def _get_base_url():
    provider = os.environ.get("POS_PROVIDER", "generic").lower()
    config = POS_CONFIGS.get(provider, POS_CONFIGS["generic"])

    if provider == "generic":
        return os.environ.get("POS_API_ENDPOINT", "")
    return config["base_url"]


def _get_headers():
    api_key = os.environ.get("POS_API_KEY", "")
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Store-Id": os.environ.get("POS_STORE_ID", ""),
    }


def fetch_daily_sales(sale_date: date) -> dict:
    """
    Fetch daily sales summary from POS.

    Returns:
        {
            "total_sales": float,
            "total_orders": int,
            "payment_modes": {"cash": ..., "card": ..., "upi": ...},
            "items_sold": [{name, qty, amount}],
            "tax_collected": {"cgst": ..., "sgst": ..., "igst": ...},
        }
    """

    if not is_configured():
        return {"error": "POS not configured"}

    base_url = _get_base_url()
    if not base_url:
        return {"error": "POS_API_ENDPOINT not set for generic provider"}

    provider = os.environ.get("POS_PROVIDER", "generic").lower()
    config = POS_CONFIGS.get(provider, POS_CONFIGS["generic"])
    endpoint = config["sales_endpoint"]

    url = f"{base_url}{endpoint}"
    params = {
        "date": sale_date.isoformat(),
        "store_id": os.environ.get("POS_STORE_ID"),
    }

    try:
        response = requests.get(
            url, headers=_get_headers(), params=params, timeout=30
        )
        response.raise_for_status()
        data = response.json()

        # Normalize response (different POS providers return different formats)
        return {
            "total_sales": float(data.get("total_sales", data.get("totalSales", 0))),
            "total_orders": int(data.get("total_orders", data.get("totalOrders", 0))),
            "payment_modes": data.get("payment_modes", data.get("paymentModes", {})),
            "items_sold": data.get("items", data.get("items_sold", [])),
            "tax_collected": data.get("tax", data.get("tax_collected", {})),
            "raw_response": data,
        }

    except requests.RequestException as exc:
        log.error("POS fetch_daily_sales failed: %s", exc)
        return {"error": str(exc)}


def sync_daily_sales(sale_date: date = None,
                     provider: str = None,
                     write_to_tally: bool = False,
                     confirm_tally_write: bool = True) -> dict:
    """
    Sync POS daily sales to a Sales voucher in Tally.

    Args:
        sale_date: which day's sales to sync
        provider: POS provider code
        write_to_tally: if True, create Sales voucher in TallyPrime
        confirm_tally_write: ask confirmation
    """

    if not is_configured():
        return {
            "error": "POS not configured",
            "configured": False,
            "setup": get_config_status()["setup_instructions"],
        }

    sale_date = sale_date or date.today()
    sales_data = fetch_daily_sales(sale_date)

    if sales_data.get("error"):
        return sales_data

    total_sales = sales_data.get("total_sales", 0)
    if total_sales <= 0:
        return {"synced": 0, "message": "No sales for this date"}

    if not write_to_tally:
        return {
            "found": True,
            "total_sales": total_sales,
            "total_orders": sales_data.get("total_orders", 0),
            "dry_run": True,
            "message": "Use write_to_tally=True to sync to Tally",
        }

    # Build Sales voucher
    from core.tally_writer import build_sales_voucher, create_voucher

    # Build inventory items from POS items
    inventory_items = []
    for item in sales_data.get("items_sold", []):
        inventory_items.append({
            "stock_item": item.get("name", item.get("itemName", "POS Item")),
            "qty": int(item.get("qty", item.get("quantity", 0))),
            "rate": float(item.get("rate", item.get("price", 0))),
            "amount": float(item.get("amount", item.get("total", 0))),
        })

    voucher = build_sales_voucher(
        voucher_number=f"POS-{sale_date.strftime('%Y%m%d')}",
        voucher_date=sale_date.strftime("%Y%m%d"),
        customer_name="POS Sales",
        amount=total_sales,
        sales_ledger="POS Sales",
        narration=f"POS daily sales {sale_date.isoformat()} - {sales_data.get('total_orders', 0)} orders",
        inventory_items=inventory_items,
    )

    result = create_voucher(voucher, dry_run=False, confirm=confirm_tally_write)

    return {
        "total_sales": total_sales,
        "total_orders": sales_data.get("total_orders", 0),
        "tally_result": result,
        "message": result.get("message", ""),
    }


def list_supported_providers() -> dict:
    return {"providers": SUPPORTED_POS}
