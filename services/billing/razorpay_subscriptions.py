"""
Razorpay Subscription API client for JTech Tally Bridge.

Handles:
- Plan creation (one-time setup)
- Subscription creation (when customer subscribes)
- Payment capture verification (webhook)
- Subscription cancellation
- Auto license generation on successful payment

Env vars:
- RAZORPAY_KEY_ID
- RAZORPAY_KEY_SECRET
- RAZORPAY_WEBHOOK_SECRET (for signature verification)

Setup:
1. https://razorpay.com -> create account
2. Generate API keys (Settings > API Keys)
3. Create plans for each tier (Pro Rs.499, Business Rs.1499, Enterprise Rs.4999)
4. Set webhook URL: https://yourdomain.com/api/billing/webhook/
5. Set env vars

Webhook events handled:
- payment.captured     -> issue license, email customer
- subscription.cancelled-> mark license expiring
- subscription.expired  -> deactivate license (after grace)
"""

import os
import json
import hmac
import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Pricing plan catalog (amounts in paise; Rs.1 = 100 paise)
# ---------------------------------------------------------------------------

PLANS: Dict[str, Dict[str, Any]] = {
    "free": {
        "name": "Free",
        "amount": 0,
        "currency": "INR",
        "period": "monthly",
        "tier": "free",
        "tagline": "For solo accountants trying things out",
        "features": [
            "1 company",
            "1 user",
            "3-month voucher history",
            "Basic reports (TB, P&L, BS)",
            "Excel export (basic)",
            "Compliance calendar (view only)",
        ],
    },
    "pro": {
        "name": "Pro",
        "amount": 49900,
        "currency": "INR",
        "period": "monthly",
        "tier": "pro",
        "tagline": "For individual accountants and small CAs",
        "features": [
            "3 companies",
            "1 user",
            "Unlimited voucher history",
            "All basic + Pro reports",
            "Cheque + barcode printing",
            "Tally writeback (CREATE vouchers)",
            "Recurring vouchers + templates",
            "Multi-godown transfers",
            "Telegram + Slack alerts",
        ],
    },
    "business": {
        "name": "Business",
        "amount": 149900,
        "currency": "INR",
        "period": "monthly",
        "tier": "business",
        "tagline": "For SME finance teams (5-50 employees)",
        "features": [
            "10 companies",
            "5 users",
            "Everything in Pro, plus:",
            "GSTR-1 / GSTR-3B returns",
            "Multi-currency + RCM/TCS",
            "Customer + vendor portals",
            "Bank statement import",
            "E-commerce sync (Amazon, WooCommerce)",
            "Stock reorder + ABC analysis",
            "Voucher approval workflow",
        ],
    },
    "enterprise": {
        "name": "Enterprise",
        "amount": 499900,
        "currency": "INR",
        "period": "monthly",
        "tier": "enterprise",
        "tagline": "For large orgs and CA firms (50+ clients)",
        "features": [
            "Unlimited companies",
            "Unlimited users",
            "Everything in Business, plus:",
            "e-Invoice + e-Way bill generation",
            "TDS / GSTR-9 / GSTR-9C filing",
            "Multi-branch consolidation",
            "Fixed asset register + depreciation",
            "Payroll integration",
            "AI features (anomaly, fraud, chat query)",
            "OCR bill scanning",
            "SSO (Google + Microsoft)",
            "Custom plugins + TDL customization",
            "White-label option",
        ],
    },
}

# Razorpay plan_id cache (populated after create_plan is called once per tier)
_PLAN_IDS: Dict[str, str] = {}


class RazorpayBilling:
    """Thin wrapper around the Razorpay Subscriptions REST API."""

    BASE_URL = "https://api.razorpay.com/v1"
    REQUEST_TIMEOUT = 30  # seconds

    def __init__(self):
        self.key_id = os.environ.get("RAZORPAY_KEY_ID")
        self.key_secret = os.environ.get("RAZORPAY_KEY_SECRET")
        self.webhook_secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET")

    # ------------------------------------------------------------------
    # Configuration status
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        """True if API credentials are set."""
        return bool(self.key_id and self.key_secret)

    def get_config_status(self) -> Dict[str, Any]:
        """Return a JSON-serializable status report for the dashboard."""
        return {
            "configured": self.configured,
            "has_key_id": bool(self.key_id),
            "has_key_secret": bool(self.key_secret),
            "has_webhook_secret": bool(self.webhook_secret),
            "api_base": self.BASE_URL,
            "plans": list(PLANS.keys()),
            "setup_instructions": (
                "1. Sign up at https://dashboard.razorpay.com/\n"
                "2. Settings -> API Keys -> Generate Key\n"
                "3. Create plans for each tier (see create_plan() method)\n"
                "4. Set webhook URL: https://yourdomain.com/api/billing/webhook/\n"
                "5. Set env: RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, "
                "RAZORPAY_WEBHOOK_SECRET"
            ),
        }

    def _auth(self):
        """HTTP Basic auth tuple for API calls."""
        if not self.configured:
            raise RuntimeError(
                "Razorpay not configured. Set RAZORPAY_KEY_ID and "
                "RAZORPAY_KEY_SECRET env vars."
            )
        return (self.key_id, self.key_secret)

    def _request(
        self,
        method: str,
        path: str,
        data: Optional[Dict] = None,
        params: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """Make an authenticated request to the Razorpay API."""
        url = f"{self.BASE_URL}{path}"
        try:
            response = requests.request(
                method=method,
                url=url,
                auth=self._auth(),
                json=data,
                params=params,
                timeout=self.REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            return response.json() if response.content else {}
        except requests.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.response.json()
            except Exception:
                err_body = exc.response.text[:500]
            log.error(
                "Razorpay API %s %s failed: %s body=%s",
                method, path, exc, err_body,
            )
            return {"error": str(exc), "status": exc.response.status_code,
                    "body": err_body}
        except requests.RequestException as exc:
            log.error("Razorpay request error %s %s: %s", method, path, exc)
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # Plans
    # ------------------------------------------------------------------

    def create_plan(self, tier: str) -> Dict[str, Any]:
        """
        Create a Razorpay plan (one-time setup). POST /plans.

        Call this once per tier when onboarding. After the plan_id is
        returned, save it to the app_settings table or .env so you
        don't re-create on every deploy.
        """
        tier = tier.lower()
        if tier not in PLANS:
            return {"error": f"Unknown tier: {tier}"}
        if tier == "free":
            return {"error": "Free tier has no paid plan"}

        plan_def = PLANS[tier]
        payload = {
            "period": plan_def["period"],
            "interval": 1,
            "item": {
                "name": f"JTech Tally Bridge - {plan_def['name']}",
                "amount": plan_def["amount"],
                "currency": plan_def["currency"],
                "description": plan_def["tagline"],
            },
            "notes": {
                "tier": tier,
                "product": "jtech-tally-bridge",
            },
        }
        result = self._request("POST", "/plans", data=payload)
        if "id" in result:
            _PLAN_IDS[tier] = result["id"]
            log.info("Created Razorpay plan for %s: id=%s", tier, result["id"])
        return result

    def list_plans(self) -> Dict[str, Any]:
        """List all plans on Razorpay (for verification)."""
        return self._request("GET", "/plans", params={"count": 100})

    def get_plan_id(self, tier: str) -> Optional[str]:
        """Return cached plan_id for a tier, or None."""
        return _PLAN_IDS.get(tier.lower())

    def set_plan_id(self, tier: str, plan_id: str):
        """Cache a plan_id (e.g. loaded from DB at startup)."""
        _PLAN_IDS[tier.lower()] = plan_id

    # ------------------------------------------------------------------
    # Subscriptions
    # ------------------------------------------------------------------

    def create_subscription(
        self,
        tier: str,
        customer_name: str,
        customer_email: str,
        customer_phone: str,
        customer_company: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a subscription for a customer. POST /subscriptions.

        Returns the subscription object including the
        `short_url` the customer should visit to complete payment.
        """
        tier = tier.lower()
        if tier not in PLANS:
            return {"error": f"Unknown tier: {tier}"}
        if tier == "free":
            return {"error": "Free tier has no paid subscription"}

        plan_id = self.get_plan_id(tier)
        if not plan_id:
            # Try to find an existing plan by listing
            existing = self.list_plans()
            for p in existing.get("items", []):
                notes = p.get("notes") or {}
                if notes.get("tier") == tier:
                    plan_id = p["id"]
                    self.set_plan_id(tier, plan_id)
                    break
            if not plan_id:
                # Auto-create the plan on first subscription
                created = self.create_plan(tier)
                plan_id = created.get("id")
                if not plan_id:
                    return {"error": f"Failed to create plan for {tier}",
                            "detail": created}

        # Validate customer inputs
        if not customer_email or "@" not in customer_email:
            return {"error": "Valid customer_email is required"}
        if not customer_name:
            return {"error": "customer_name is required"}
        # Phone: India format, strip leading 0 / +91
        phone = (customer_phone or "").lstrip("+").replace(" ", "").replace("-", "")
        if phone.startswith("91") and len(phone) == 12:
            phone = phone[2:]
        if not phone.isdigit() or len(phone) != 10:
            return {"error": "customer_phone must be a 10-digit Indian mobile"}

        payload = {
            "plan_id": plan_id,
            "customer_notify": 1,
            "quantity": 1,
            "total_count": 12,  # 12 monthly billing cycles = 1 year
            "customer_notify": 1,
            "notes": {
                "tier": tier,
                "customer_name": customer_name,
                "customer_email": customer_email,
                "customer_company": customer_company or "",
                "product": "jtech-tally-bridge",
            },
            "notify_info": {
                "notify_email": True,
                "notify_phone": True,
            },
        }

        # Razorpay Subscriptions API also accepts customer details inline
        # via "customer" sub-object (creation on the fly) — we use that
        # pattern so the customer record is auto-created.
        payload["customer"] = {
            "name": customer_name,
            "email": customer_email,
            "contact": customer_phone,
        }

        result = self._request("POST", "/subscriptions", data=payload)
        if "id" in result:
            log.info(
                "Created subscription %s for %s <%s> tier=%s",
                result["id"], customer_name, customer_email, tier,
            )
        return result

    def get_subscription(self, subscription_id: str) -> Dict[str, Any]:
        """GET /subscriptions/{id}."""
        return self._request("GET", f"/subscriptions/{subscription_id}")

    def cancel_subscription(
        self,
        subscription_id: str,
        cancel_at_cycle_end: bool = True,
    ) -> Dict[str, Any]:
        """
        Cancel a subscription. DELETE /subscriptions/{id}.

        Args:
            subscription_id: Razorpay subscription id (sub_...)
            cancel_at_cycle_end: if True, customer keeps access until
                the current billing cycle ends; if False, cancel
                immediately.
        """
        payload = {"cancel_at_cycle_end": 1 if cancel_at_cycle_end else 0}
        return self._request(
            "DELETE",
            f"/subscriptions/{subscription_id}",
            data=payload,
        )

    def pause_subscription(self, subscription_id: str) -> Dict[str, Any]:
        """Pause a subscription (resume later)."""
        return self._request(
            "PATCH",
            f"/subscriptions/{subscription_id}/pause",
            data={"pause_at": "now"},
        )

    def resume_subscription(self, subscription_id: str) -> Dict[str, Any]:
        """Resume a paused subscription."""
        return self._request(
            "PATCH",
            f"/subscriptions/{subscription_id}/resume",
            data={"resume_at": "now"},
        )

    # ------------------------------------------------------------------
    # Invoices
    # ------------------------------------------------------------------

    def list_invoices(self, subscription_id: Optional[str] = None,
                      customer_id: Optional[str] = None,
                      count: int = 50) -> Dict[str, Any]:
        """List invoices, optionally filtered by subscription or customer."""
        params = {"count": min(count, 100)}
        if subscription_id:
            params["subscription_id"] = subscription_id
        if customer_id:
            params["customer_id"] = customer_id
        return self._request("GET", "/invoices", params=params)

    def get_invoice(self, invoice_id: str) -> Dict[str, Any]:
        """GET /invoices/{id}."""
        return self._request("GET", f"/invoices/{invoice_id}")

    # ------------------------------------------------------------------
    # Webhook handling
    # ------------------------------------------------------------------

    def verify_webhook_signature(self, payload_body: str, signature: str) -> bool:
        """
        Verify Razorpay webhook signature using HMAC-SHA256.

        Razorpay sends the signature in the `X-Razorpay-Signature`
        header. The expected signature is HMAC-SHA256(webhook_secret,
        raw_request_body), hex-encoded.
        """
        if not self.webhook_secret:
            log.error(
                "RAZORPAY_WEBHOOK_SECRET env var not set. "
                "Cannot verify webhook signatures."
            )
            return False
        if not signature:
            return False
        try:
            expected = hmac.new(
                self.webhook_secret.encode("utf-8"),
                payload_body.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(expected, signature)
        except Exception as exc:
            log.error("Webhook signature verification error: %s", exc)
            return False

    def handle_webhook(self, payload: str, signature: str) -> Dict[str, Any]:
        """
        Process an inbound webhook from Razorpay.

        Args:
            payload: raw request body as a string (NOT parsed JSON)
            signature: X-Razorpay-Signature header value

        Returns:
            dict with `status` (ok|ignored|error) and optional `detail`.
        """
        if not self.verify_webhook_signature(payload, signature):
            log.warning("Razorpay webhook rejected: invalid signature")
            return {"status": "error", "error": "invalid signature"}

        try:
            event = json.loads(payload)
        except json.JSONDecodeError as exc:
            log.error("Webhook payload not JSON: %s", exc)
            return {"status": "error", "error": "invalid JSON"}

        event_type = event.get("event")
        log.info("Razorpay webhook received: %s", event_type)

        if event_type == "payment.captured":
            return self._on_payment_captured(event)
        elif event_type == "subscription.cancelled":
            return self._on_subscription_cancelled(event)
        elif event_type == "subscription.expired":
            return self._on_subscription_expired(event)
        elif event_type == "subscription.activated":
            return self._on_subscription_activated(event)
        elif event_type == "subscription.charged":
            return self._on_subscription_charged(event)
        elif event_type == "payment.failed":
            return self._on_payment_failed(event)
        else:
            log.info("Ignoring webhook event: %s", event_type)
            return {"status": "ignored", "event": event_type}

    # ------------------------------------------------------------------
    # Webhook event handlers
    # ------------------------------------------------------------------

    def _extract_customer_from_event(self, event: Dict) -> Dict[str, str]:
        """Pull customer_name / customer_email / tier from event payload."""
        payload = event.get("payload", {})
        payment = (
            payload.get("payment", {}).get("entity", {})
            if "payment" in payload
            else {}
        )
        subscription = (
            payload.get("subscription", {}).get("entity", {})
            if "subscription" in payload
            else {}
        )

        notes = payment.get("notes") or subscription.get("notes") or {}

        customer_email = (
            payment.get("email")
            or subscription.get("email")
            or notes.get("customer_email")
            or ""
        )
        customer_name = (
            payment.get("description")
            or notes.get("customer_name")
            or ""
        )
        customer_phone = (
            payment.get("contact")
            or subscription.get("contact")
            or notes.get("customer_phone")
            or ""
        )
        tier = notes.get("tier") or ""
        amount = payment.get("amount", 0)
        payment_id = payment.get("id", "")
        subscription_id = subscription.get("id", "")
        customer_id = payment.get("customer_id") or subscription.get("customer_id") or ""

        return {
            "customer_name": customer_name,
            "customer_email": customer_email,
            "customer_phone": customer_phone,
            "customer_company": notes.get("customer_company", ""),
            "tier": tier,
            "amount_paid": amount,
            "payment_id": payment_id,
            "subscription_id": subscription_id,
            "customer_id": customer_id,
            "currency": payment.get("currency", "INR"),
        }

    def _on_payment_captured(self, event: Dict) -> Dict[str, Any]:
        """
        Handle payment.captured event.

        Flow:
        1. Extract customer + tier from event payload
        2. Call auto_license.generate_customer_license()
        3. Email license file to customer
        4. Return confirmation
        """
        info = self._extract_customer_from_event(event)
        if not info["customer_email"] or not info["tier"]:
            log.error(
                "Webhook missing customer_email or tier. info=%s", info
            )
            return {"status": "error",
                    "error": "missing customer info in webhook payload"}

        if info["tier"] not in PLANS:
            log.error("Unknown tier in webhook: %s", info["tier"])
            return {"status": "error", "error": f"unknown tier {info['tier']}"}

        log.info(
            "Payment captured for %s <%s> tier=%s amount=%s%s payment_id=%s",
            info["customer_name"], info["customer_email"], info["tier"],
            info["amount_paid"] / 100, info["currency"], info["payment_id"],
        )

        try:
            from services.billing.auto_license import (
                generate_customer_license, save_license_record,
                email_license_to_customer,
            )
        except ImportError as exc:
            log.error("auto_license module unavailable: %s", exc)
            return {"status": "error", "error": "license generator unavailable"}

        try:
            result = generate_customer_license(
                customer_name=info["customer_name"],
                customer_email=info["customer_email"],
                tier=info["tier"],
                duration_days=365,
            )
            save_license_record(
                customer_email=info["customer_email"],
                tier=info["tier"],
                license_id=result["license_id"],
                expiry_date=result["expiry_date"],
                amount_paid=info["amount_paid"],
                payment_id=info["payment_id"],
                subscription_id=info["subscription_id"],
            )
            email_license_to_customer(
                customer_email=info["customer_email"],
                license_file_path=result["license_file_path"],
                tier=info["tier"],
                expiry_date=result["expiry_date"],
            )
            log.info(
                "License %s generated + emailed for %s",
                result["license_id"], info["customer_email"],
            )
            return {
                "status": "ok",
                "event": "payment.captured",
                "license_id": result["license_id"],
                "customer_email": info["customer_email"],
                "tier": info["tier"],
            }
        except Exception as exc:
            log.exception("License generation failed for %s: %s",
                          info["customer_email"], exc)
            return {"status": "error", "error": str(exc)}

    def _on_subscription_activated(self, event: Dict) -> Dict[str, Any]:
        info = self._extract_customer_from_event(event)
        log.info("Subscription activated: %s", info["subscription_id"])
        return {"status": "ok", "event": "subscription.activated",
                "subscription_id": info["subscription_id"]}

    def _on_subscription_charged(self, event: Dict) -> Dict[str, Any]:
        """Recurring monthly charge succeeded -> renew license."""
        info = self._extract_customer_from_event(event)
        log.info(
            "Recurring charge: %s for %s tier=%s",
            info["subscription_id"], info["customer_email"], info["tier"],
        )
        # Renew license for another month (extend by 31 days)
        try:
            from services.billing.auto_license import renew_license
            renew_license(info["customer_email"], days=31)
        except Exception as exc:
            log.error("License renewal failed: %s", exc)
        return {"status": "ok", "event": "subscription.charged"}

    def _on_subscription_cancelled(self, event: Dict) -> Dict[str, Any]:
        info = self._extract_customer_from_event(event)
        log.info(
            "Subscription cancelled: %s customer=%s",
            info["subscription_id"], info["customer_email"],
        )
        # Mark license as expiring at end of current period
        try:
            from services.billing.auto_license import mark_license_expiring
            mark_license_expiring(info["customer_email"])
        except Exception as exc:
            log.error("mark_license_expiring failed: %s", exc)
        return {"status": "ok", "event": "subscription.cancelled"}

    def _on_subscription_expired(self, event: Dict) -> Dict[str, Any]:
        info = self._extract_customer_from_event(event)
        log.warning(
            "Subscription expired: %s customer=%s",
            info["subscription_id"], info["customer_email"],
        )
        try:
            from services.billing.auto_license import deactivate_customer_license
            deactivate_customer_license(info["customer_email"])
        except Exception as exc:
            log.error("deactivate_customer_license failed: %s", exc)
        return {"status": "ok", "event": "subscription.expired"}

    def _on_payment_failed(self, event: Dict) -> Dict[str, Any]:
        info = self._extract_customer_from_event(event)
        log.warning(
            "Payment failed for %s tier=%s payment_id=%s",
            info["customer_email"], info["tier"], info["payment_id"],
        )
        return {"status": "ok", "event": "payment.failed"}

    # ------------------------------------------------------------------
    # Convenience: build a self-service plan-listing payload for the UI
    # ------------------------------------------------------------------

    @staticmethod
    def list_plans_public() -> Dict[str, Any]:
        """Return pricing catalog for the public pricing page (no secrets)."""
        plans = []
        for tier, plan in PLANS.items():
            plans.append({
                "tier": tier,
                "name": plan["name"],
                "amount": plan["amount"],
                "price_display": (
                    "Free" if plan["amount"] == 0
                    else f"Rs.{plan['amount'] // 100}/month"
                ),
                "currency": plan["currency"],
                "period": plan["period"],
                "tagline": plan["tagline"],
                "features": plan["features"],
            })
        return {
            "plans": plans,
            "currency": "INR",
            "trial_duration_days": 14,
            "license_duration_days": 365,
            "grace_period_days": 7,
        }
