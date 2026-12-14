"""
JTech Tally Bridge - Monetization Engine

Implements revenue streams:
1. Per-company pricing (₹499/company/month)
2. Add-on marketplace (third-party plugins)
3. API usage pricing (₹1 per 1000 calls)
4. CA/Firm license (₹15,000/year — 50+ clients)
5. White-label branding
6. Compliance add-ons (₹999/month)
7. WhatsApp add-on (₹499/month)
8. E-invoice add-on (₹999/month)
9. Mobile app (₹199/month per user)
10. Cloud backup (₹99/month per company)

License tiers support add-ons now:
- Base tier: Free/Pro/Business/Enterprise
- Add-ons: GST recon, WhatsApp, E-invoice, Mobile, Cloud backup

Tier: Enterprise (monetization features are admin-only)
"""

import os
import json
from datetime import datetime, date
from typing import Dict, List, Optional
from collections import defaultdict

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


# Add-on catalog
ADDONS = {
    "gst_reconciliation": {
        "name": "GST Reconciliation (2B)",
        "price_monthly": 999,
        "price_yearly": 9990,
        "description": "Auto GSTR-2B reconciliation dashboard",
    },
    "whatsapp_business": {
        "name": "WhatsApp Business",
        "price_monthly": 499,
        "price_yearly": 4990,
        "description": "Unlimited WhatsApp messages + bot",
    },
    "e_invoice": {
        "name": "E-invoice Auto Generation",
        "price_monthly": 999,
        "price_yearly": 9990,
        "description": "Auto IRN on voucher save",
    },
    "mobile_app": {
        "name": "Mobile App Access",
        "price_monthly": 199,
        "price_yearly": 1990,
        "description": "Per-user mobile app access",
    },
    "cloud_backup": {
        "name": "Cloud Backup",
        "price_monthly": 99,
        "price_yearly": 990,
        "description": "Daily backup to cloud storage",
    },
    "ca_firm": {
        "name": "CA/Firm License",
        "price_monthly": 1250,  # 15000/year
        "price_yearly": 15000,
        "description": "Manage 50+ client companies",
    },
    "white_label": {
        "name": "White Label",
        "price_monthly": 2500,
        "price_yearly": 25000,
        "description": "Sell under your own brand",
    },
}


def ensure_billing_tables():
    """Create billing tables if not exist."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS billing_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                addon_code TEXT NOT NULL,
                billing_cycle TEXT DEFAULT 'monthly',
                price REAL NOT NULL,
                started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                next_billing_at TEXT,
                is_active INTEGER DEFAULT 1,
                UNIQUE(company_id, addon_code)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS api_usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER,
                username TEXT,
                endpoint TEXT,
                method TEXT,
                timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                response_code INTEGER,
                response_time_ms INTEGER
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS billing_invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                invoice_number TEXT NOT NULL,
                period TEXT NOT NULL,
                items_json TEXT NOT NULL,
                total_amount REAL NOT NULL,
                generated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                paid_status TEXT DEFAULT 'pending',
                UNIQUE(company_id, invoice_number)
            )
        """)


def list_addons() -> List[Dict]:
    """List all available add-ons."""

    return [
        {"code": k, **v} for k, v in ADDONS.items()
    ]


def subscribe_addon(company_id: int, addon_code: str,
                     billing_cycle: str = "monthly") -> Dict:
    """Subscribe a company to an add-on."""

    if addon_code not in ADDONS:
        raise ValueError(f"Unknown add-on: {addon_code}")

    addon = ADDONS[addon_code]
    price = addon[f"price_{billing_cycle}"]

    ensure_billing_tables()

    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO billing_subscriptions
               (company_id, addon_code, billing_cycle, price, next_billing_at)
               VALUES (?, ?, ?, ?, date('now', '+1 month'))""",
            (company_id, addon_code, billing_cycle, price),
        )

    log.info("Add-on subscribed: company=%s addon=%s", company_id, addon_code)

    return {
        "company_id": company_id,
        "addon": addon_code,
        "name": addon["name"],
        "price": price,
        "cycle": billing_cycle,
        "active": True,
    }


def unsubscribe_addon(company_id: int, addon_code: str) -> Dict:

    ensure_billing_tables()
    with get_connection() as conn:
        conn.execute(
            "UPDATE billing_subscriptions SET is_active = 0 WHERE company_id = ? AND addon_code = ?",
            (company_id, addon_code),
        )
    return {"company_id": company_id, "addon": addon_code, "active": False}


def list_subscriptions(company_id: int) -> List[Dict]:

    ensure_billing_tables()
    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT * FROM billing_subscriptions
               WHERE company_id = ? AND is_active = 1""",
            (company_id,),
        ).fetchall()]
    return rows


def calculate_monthly_bill(company_id: int) -> Dict:
    """Calculate total monthly bill for a company."""

    subs = list_subscriptions(company_id)
    items = []
    total = 0

    for sub in subs:
        addon = ADDONS.get(sub["addon_code"], {})
        price = sub["price"]
        items.append({
            "addon": sub["addon_code"],
            "name": addon.get("name", sub["addon_code"]),
            "price": price,
            "cycle": sub["billing_cycle"],
        })
        total += price

    # Add base tier price
    from core.licensing import get_active_license
    from core.feature_flags import current_tier
    tier = current_tier()

    tier_prices = {"free": 0, "trial": 0, "pro": 499, "business": 1499, "enterprise": 4999}
    base_price = tier_prices.get(tier, 0)

    if base_price > 0:
        items.insert(0, {
            "addon": "base",
            "name": f"JTech Bridge — {tier.upper()} tier",
            "price": base_price,
            "cycle": "monthly",
        })
        total += base_price

    return {
        "company_id": company_id,
        "tier": tier,
        "items": items,
        "total_monthly": total,
        "total_yearly": total * 12,
        "items_count": len(items),
    }


def log_api_call(company_id: int, username: str, endpoint: str,
                 method: str = "GET", response_code: int = 200,
                 response_time_ms: int = 0):
    """Log API call for usage-based billing."""

    ensure_billing_tables()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO api_usage_log
               (company_id, username, endpoint, method, response_code, response_time_ms)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (company_id, username, endpoint, method, response_code, response_time_ms),
        )


def get_api_usage(company_id: int, days: int = 30) -> Dict:
    """Get API usage summary for billing period."""

    ensure_billing_tables()
    with get_connection() as conn:
        total_calls = conn.execute(
            """SELECT COUNT(*) FROM api_usage_log
               WHERE company_id = ? AND timestamp >= datetime('now', ?)""",
            (company_id, f"-{days} days"),
        ).fetchone()[0]

        by_endpoint = [dict(r) for r in conn.execute(
            """SELECT endpoint, COUNT(*) as calls,
                      AVG(response_time_ms) as avg_time
               FROM api_usage_log
               WHERE company_id = ? AND timestamp >= datetime('now', ?)
               GROUP BY endpoint ORDER BY calls DESC LIMIT 20""",
            (company_id, f"-{days} days"),
        ).fetchall()]

    # Calculate cost: ₹1 per 1000 calls
    cost = (total_calls / 1000) * 1.0

    return {
        "company_id": company_id,
        "period_days": days,
        "total_calls": total_calls,
        "cost": round(cost, 2),
        "rate": "₹1 per 1000 calls",
        "by_endpoint": by_endpoint,
    }


def generate_invoice(company_id: int) -> Dict:
    """Generate monthly invoice for a company."""

    bill = calculate_monthly_bill(company_id)

    invoice_number = f"JTB-{company_id}-{datetime.utcnow().strftime('%Y%m')}"

    ensure_billing_tables()

    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO billing_invoices
               (company_id, invoice_number, period, items_json, total_amount)
               VALUES (?, ?, ?, ?, ?)""",
            (company_id, invoice_number,
             datetime.utcnow().strftime("%Y-%m"),
             json.dumps(bill["items"]),
             bill["total_monthly"]),
        )

    return {
        "invoice_number": invoice_number,
        "company_id": company_id,
        "period": datetime.utcnow().strftime("%B %Y"),
        "items": bill["items"],
        "total": bill["total_monthly"],
        "status": "pending",
    }


def revenue_projection(num_companies: int = 100) -> Dict:
    """Project revenue based on expected company count."""

    # Assumptions
    tier_distribution = {
        "free": 0.50,      # 50% free
        "pro": 0.25,       # 25% Pro
        "business": 0.15,  # 15% Business
        "enterprise": 0.05, # 5% Enterprise
        "trial": 0.05,     # 5% trial
    }

    tier_prices = {"free": 0, "trial": 0, "pro": 499, "business": 1499, "enterprise": 4999}

    addon_adoption = {
        "gst_reconciliation": 0.30,  # 30% of paid users
        "whatsapp_business": 0.40,
        "e_invoice": 0.20,
        "mobile_app": 0.25,
        "cloud_backup": 0.50,
    }

    base_revenue = 0
    addon_revenue = 0

    for tier, percentage in tier_distribution.items():
        count = int(num_companies * percentage)
        base_revenue += count * tier_prices[tier]

    paid_companies = int(num_companies * (1 - tier_distribution["free"] - tier_distribution["trial"]))

    for addon_code, adoption_rate in addon_adoption.items():
        addon = ADDONS.get(addon_code, {})
        addon_revenue += int(paid_companies * adoption_rate) * addon.get("price_monthly", 0)

    total_monthly = base_revenue + addon_revenue

    return {
        "num_companies": num_companies,
        "base_revenue_monthly": base_revenue,
        "addon_revenue_monthly": addon_revenue,
        "total_revenue_monthly": total_monthly,
        "total_revenue_yearly": total_monthly * 12,
        "arpu": round(total_monthly / max(num_companies, 1), 2),
        "breakdown": {
            "base": base_revenue,
            "addons": addon_revenue,
        },
        "note": "Projection based on tier distribution + add-on adoption rates",
    }
