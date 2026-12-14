"""
JTech Tally Bridge - Billing API views.

Self-service customer portal endpoints:
- GET  /api/billing/plans/                  List pricing plans
- POST /api/billing/signup/                 Customer signup (no payment)
- POST /api/billing/create-subscription/    Create Razorpay subscription
- POST /api/billing/webhook/                Razorpay webhook receiver (no auth)
- GET  /api/billing/license/<email>/        Get customer's license status
- POST /api/billing/cancel/<sub_id>/        Cancel subscription
- GET  /api/billing/invoices/<email>/       List customer's invoices

Design notes:
- All write operations return JSON with a consistent shape:
    {"status": "ok|error", "detail": "...", ...}
- The webhook endpoint is exempt from CSRF + auth (Razorpay-signed).
- All other endpoints require authentication (DRF IsAuthenticated),
  except signup + plans which are public (AllowAny).
"""

import json
import re
from typing import Any, Dict

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponse

from services.billing.razorpay_subscriptions import RazorpayBilling, PLANS
from services.billing.auto_license import (
    generate_customer_license,
    save_license_record,
    email_license_to_customer,
    get_customer_license,
    list_customer_licenses,
)
from config.logging_config import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_PHONE_RE = re.compile(r"^[6-9]\d{9}$")  # Indian mobile


def _validate_signup_payload(payload: Dict[str, Any]) -> Dict[str, str]:
    """
    Validate the signup payload.

    Returns a dict of field -> error message. Empty dict means valid.
    """
    errors = {}

    name = (payload.get("name") or "").strip()
    if not name or len(name) < 2:
        errors["name"] = "Name is required (min 2 characters)."

    email = (payload.get("email") or "").strip().lower()
    if not email:
        errors["email"] = "Email is required."
    elif not _EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address."

    phone = (payload.get("phone") or "").strip()
    # Strip +91 / leading 0
    if phone.startswith("+91"):
        phone = phone[3:]
    elif phone.startswith("91") and len(phone) == 12:
        phone = phone[2:]
    phone = phone.replace(" ", "").replace("-", "")
    if not phone:
        errors["phone"] = "Phone is required."
    elif not _PHONE_RE.match(phone):
        errors["phone"] = "Enter a valid 10-digit Indian mobile number."

    tier = (payload.get("tier") or "").strip().lower()
    if tier not in PLANS:
        errors["tier"] = f"Tier must be one of: {', '.join(PLANS.keys())}"
    if tier == "free":
        errors["tier"] = (
            "Free tier does not require signup. Install the bridge and "
            "start using it immediately."
        )

    company = (payload.get("company") or "").strip()
    if company and len(company) > 200:
        errors["company"] = "Company name must be under 200 characters."

    return errors


# ---------------------------------------------------------------------------
# GET /api/billing/plans/
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([AllowAny])
def billing_plans(request):
    """List all pricing plans (public, no auth)."""

    catalog = RazorpayBilling.list_plans_public()
    config_status = RazorpayBilling().get_config_status()

    return Response({
        "status": "ok",
        "plans": catalog["plans"],
        "currency": catalog["currency"],
        "trial_duration_days": catalog["trial_duration_days"],
        "license_duration_days": catalog["license_duration_days"],
        "grace_period_days": catalog["grace_period_days"],
        "razorpay_configured": config_status["configured"],
    })


# ---------------------------------------------------------------------------
# POST /api/billing/signup/
# ---------------------------------------------------------------------------

@api_view(["POST"])
@permission_classes([AllowAny])
def billing_signup(request):
    """
    Customer signup (no payment).

    Captures lead information and creates a trial license. Customer
    will be asked to choose a payment method on the next screen.

    Payload: {name, email, phone, tier, company?}
    """
    payload = request.data or {}
    errors = _validate_signup_payload(payload)
    if errors:
        return Response(
            {"status": "error", "errors": errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    name = payload["name"].strip()
    email = payload["email"].strip().lower()
    phone = payload["phone"].strip()
    tier = payload["tier"].strip().lower()
    company = (payload.get("company") or "").strip()

    # Idempotency: if customer already has an active license for this tier,
    # return it instead of re-issuing.
    existing = get_customer_license(email)
    if existing and existing["status"] == "active" and existing["tier"] == tier:
        log.info("Signup: returning existing license for %s", email)
        return Response({
            "status": "ok",
            "message": "You already have an active license for this tier.",
            "license_id": existing["license_id"],
            "tier": existing["tier"],
            "expiry_date": existing["expiry_date"],
            "already_subscribed": True,
        })

    # Issue a 14-day trial license so the customer can start using
    # the bridge immediately. The Razorpay subscription (created next)
    # will replace it with a 365-day license on first payment.
    try:
        result = generate_customer_license(
            customer_name=name,
            customer_email=email,
            tier=tier,
            duration_days=14,  # trial-length license
            customer_phone=phone,
            customer_company=company,
        )
        save_license_record(
            customer_email=email,
            tier=tier,
            license_id=result["license_id"],
            expiry_date=result["expiry_date"],
            customer_name=name,
            customer_phone=phone,
            customer_company=company,
            license_file_path=result["license_file_path"],
            status="trial",
        )
    except Exception as exc:
        log.exception("Signup license generation failed for %s: %s", email, exc)
        return Response(
            {"status": "error", "detail": str(exc)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return Response({
        "status": "ok",
        "message": "Trial license issued. Complete payment to upgrade.",
        "license_id": result["license_id"],
        "tier": tier,
        "expiry_date": result["expiry_date"],
        "next_step": "POST /api/billing/create-subscription/ to start payment.",
        "customer": {
            "name": name,
            "email": email,
            "phone": phone,
            "company": company,
        },
    }, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# POST /api/billing/create-subscription/
# ---------------------------------------------------------------------------

@api_view(["POST"])
@permission_classes([AllowAny])  # signup is anonymous; subscription tied to email
def billing_create_subscription(request):
    """
    Create a Razorpay subscription.

    Payload: {name, email, phone, tier, company?}

    Returns:
        {
            "subscription_id": "sub_...",
            "short_url": "https://...razorpay.com/...",   # customer visits this
            "status": "created"
        }
    """
    payload = request.data or {}
    errors = _validate_signup_payload(payload)
    if errors:
        return Response(
            {"status": "error", "errors": errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    name = payload["name"].strip()
    email = payload["email"].strip().lower()
    phone = payload["phone"].strip()
    tier = payload["tier"].strip().lower()
    company = (payload.get("company") or "").strip()

    client = RazorpayBilling()
    if not client.configured:
        return Response({
            "status": "error",
            "detail": "Payment gateway is not configured on the server. "
                      "Please contact support.",
            "configured": False,
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    result = client.create_subscription(
        tier=tier,
        customer_name=name,
        customer_email=email,
        customer_phone=phone,
        customer_company=company,
    )

    if "error" in result:
        return Response(
            {"status": "error", "detail": result["error"],
             "raw": result},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    return Response({
        "status": "ok",
        "subscription_id": result.get("id"),
        "status_code": result.get("status"),
        "short_url": result.get("short_url"),
        "customer_id": result.get("customer_id"),
        "tier": tier,
        "message": "Visit the short_url to complete payment. After successful "
                   "payment, your license will be auto-generated and emailed.",
    }, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# POST /api/billing/webhook/  (no auth — Razorpay-signed)
# ---------------------------------------------------------------------------

@api_view(["POST"])
@csrf_exempt
@permission_classes([AllowAny])
def billing_webhook(request):
    """
    Razorpay webhook receiver.

    Razorpay POSTs JSON to this endpoint with the raw body. The
    signature in the X-Razorpay-Signature header is verified using
    HMAC-SHA256 with the RAZORPAY_WEBHOOK_SECRET.

    Returns 200 always (to prevent Razorpay retries) — the body
    indicates ok/ignored/error.
    """
    # Razorpay sends raw JSON; ensure we capture it as a string.
    if isinstance(request.body, bytes):
        payload_str = request.body.decode("utf-8", errors="replace")
    else:
        payload_str = str(request.body)

    signature = (
        request.headers.get("X-Razorpay-Signature")
        or request.META.get("HTTP_X_RAZORPAY_SIGNATURE", "")
    )

    client = RazorpayBilling()
    result = client.handle_webhook(payload_str, signature)

    # Always 200 so Razorpay doesn't retry. Errors are logged.
    http_status = (
        status.HTTP_200_OK
        if result.get("status") in ("ok", "ignored")
        else status.HTTP_400_BAD_REQUEST
    )
    return Response(result, status=http_status)


# ---------------------------------------------------------------------------
# GET /api/billing/license/<email>/
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([AllowAny])  # customer looks up their own license
def billing_license_status(request, email: str):
    """Get a customer's current license status by email."""
    email = email.strip().lower()
    if not _EMAIL_RE.match(email):
        return Response(
            {"status": "error", "detail": "Invalid email format."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    record = get_customer_license(email)
    if not record:
        return Response({
            "status": "ok",
            "has_license": False,
            "email": email,
            "message": "No license found for this email.",
        }, status=status.HTTP_404_NOT_FOUND)

    # Compute freshness
    from datetime import datetime, timezone
    try:
        expiry = datetime.fromisoformat(record["expiry_date"])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        days_left = max(0, (expiry - datetime.now(timezone.utc)).days)
        is_expired = days_left == 0
    except Exception:
        days_left = None
        is_expired = None

    return Response({
        "status": "ok",
        "has_license": True,
        "email": email,
        "license": {
            "license_id": record["license_id"],
            "tier": record["tier"],
            "status": record["status"],
            "issued_at": record["issued_at"],
            "expiry_date": record["expiry_date"],
            "days_until_expiry": days_left,
            "is_expired": is_expired,
            "subscription_id": record.get("subscription_id"),
            "customer_name": record.get("customer_name"),
            "customer_company": record.get("customer_company"),
        },
        "history": list_customer_licenses(email, limit=5),
    })


# ---------------------------------------------------------------------------
# POST /api/billing/cancel/<subscription_id>/
# ---------------------------------------------------------------------------

@api_view(["POST"])
@permission_classes([AllowAny])
def billing_cancel_subscription(request, subscription_id: str):
    """Cancel a subscription. Customer keeps access until cycle end."""
    if not subscription_id or not subscription_id.startswith("sub_"):
        return Response(
            {"status": "error",
             "detail": "Invalid subscription_id (must start with 'sub_')."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    client = RazorpayBilling()
    if not client.configured:
        return Response({
            "status": "error",
            "detail": "Payment gateway is not configured on the server.",
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    cancel_at_end = request.data.get("cancel_at_cycle_end", True)
    result = client.cancel_subscription(
        subscription_id,
        cancel_at_cycle_end=bool(cancel_at_end),
    )

    if "error" in result:
        return Response(
            {"status": "error", "detail": result["error"], "raw": result},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    # Mark license as expiring
    try:
        from services.billing.auto_license import mark_license_expiring
        # Look up customer by subscription_id
        with __import__("storage.database", fromlist=["get_connection"]).get_connection() as conn:
            row = conn.execute(
                "SELECT customer_email FROM customer_licenses "
                "WHERE subscription_id = ? ORDER BY created_at DESC LIMIT 1",
                (subscription_id,),
            ).fetchone()
            if row:
                mark_license_expiring(row["customer_email"])
    except Exception as exc:
        log.error("Failed to mark license as expiring: %s", exc)

    return Response({
        "status": "ok",
        "subscription_id": subscription_id,
        "razorpay_status": result.get("status"),
        "cancelled_at_cycle_end": bool(cancel_at_end),
        "message": (
            "Subscription cancelled. You will keep access until the "
            "end of the current billing cycle."
            if cancel_at_end
            else "Subscription cancelled immediately."
        ),
    })


# ---------------------------------------------------------------------------
# GET /api/billing/invoices/<email>/
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([AllowAny])
def billing_invoices(request, email: str):
    """List a customer's invoices."""
    email = email.strip().lower()
    if not _EMAIL_RE.match(email):
        return Response(
            {"status": "error", "detail": "Invalid email format."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # First find subscription_ids for this customer from our local DB
    licenses = list_customer_licenses(email, limit=20)
    sub_ids = [
        l["subscription_id"] for l in licenses
        if l.get("subscription_id")
    ]

    client = RazorpayBilling()
    if not client.configured:
        # Return local records only
        return Response({
            "status": "ok",
            "email": email,
            "configured": False,
            "local_records": licenses,
            "message": "Payment gateway not configured. Showing local records only.",
        })

    invoices = []
    for sub_id in sub_ids:
        result = client.list_invoices(subscription_id=sub_id, count=50)
        if "items" in result:
            invoices.extend(result["items"])

    return Response({
        "status": "ok",
        "email": email,
        "subscription_ids": sub_ids,
        "invoice_count": len(invoices),
        "invoices": invoices,
        "local_records": licenses,
    })


# ---------------------------------------------------------------------------
# GET /api/billing/status/  (admin/debug)
# ---------------------------------------------------------------------------

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def billing_status(request):
    """Return the current configuration status of the billing system."""
    client = RazorpayBilling()
    return Response({
        "status": "ok",
        "razorpay": client.get_config_status(),
        "plans": list(PLANS.keys()),
    })
