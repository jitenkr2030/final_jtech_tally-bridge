"""
JTech Tally Bridge - WhatsApp Business API integration

Sends invoices, payment reminders, and reports to customers via
WhatsApp Business API (Meta Cloud API).

ENVIRONMENT VARIABLES NEEDED:
- WHATSAPP_PHONE_NUMBER_ID: Meta WhatsApp phone number ID
- WHATSAPP_ACCESS_TOKEN: Meta access token (permanent)
- WHATSAPP_BUSINESS_ACCOUNT_ID: Business account ID (optional)
- WHATSAPP_API_VERSION: API version (default: v18.0)

SETUP:
1. Go to https://business.whatsapp.com/
2. Create WhatsApp Business account
3. Add phone number
4. Get phone_number_id and access_token from Meta Business Suite
5. Submit message templates for approval
6. Set env vars

API: https://graph.facebook.com/v18.0/{phone_number_id}/messages

Tier: Business (whatsapp_business)
"""

import os
import json
from datetime import datetime
from typing import Optional, List

import requests

from config.logging_config import get_logger

log = get_logger(__name__)

API_BASE = "https://graph.facebook.com"


def _get_api_version():
    return os.environ.get("WHATSAPP_API_VERSION", "v18.0")


def _get_phone_number_id():
    return os.environ.get("WHATSAPP_PHONE_NUMBER_ID")


def _get_access_token():
    return os.environ.get("WHATSAPP_ACCESS_TOKEN")


def is_configured() -> bool:
    return bool(_get_phone_number_id() and _get_access_token())


def get_config_status() -> dict:
    return {
        "configured": is_configured(),
        "api_version": _get_api_version(),
        "has_phone_number_id": bool(_get_phone_number_id()),
        "has_access_token": bool(_get_access_token()),
        "setup_instructions": (
            "1. Go to https://business.whatsapp.com/  \n"
            "2. Create WhatsApp Business account  \n"
            "3. Add phone number  \n"
            "4. Get phone_number_id and access_token  \n"
            "5. Submit message templates for approval  \n"
            "6. Set env: WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN"
        ),
    }


def _send_message(to_phone: str, message_type: str, payload: dict) -> dict:
    """Send a message via WhatsApp Business API."""

    if not is_configured():
        return {
            "error": "WhatsApp not configured",
            "configured": False,
            "setup": get_config_status()["setup_instructions"],
        }

    # Normalize phone (remove + and spaces)
    to_phone = to_phone.replace("+", "").replace(" ", "").replace("-", "")

    url = f"{API_BASE}/{_get_api_version()}/{_get_phone_number_id()}/messages"
    headers = {
        "Authorization": f"Bearer {_get_access_token()}",
        "Content-Type": "application/json",
    }
    body = {
        "messaging_product": "whatsapp",
        "to": to_phone,
        "type": message_type,
        **payload,
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()

        message_id = data.get("messages", [{}])[0].get("id", "")
        log.info("WhatsApp message sent to %s, ID=%s", to_phone, message_id)

        return {
            "sent": True,
            "message_id": message_id,
            "to": to_phone,
            "type": message_type,
            "timestamp": datetime.utcnow().isoformat(),
        }

    except requests.RequestException as exc:
        log.error("WhatsApp send failed: %s", exc)
        error_detail = ""
        try:
            error_detail = exc.response.json().get("error", {}).get("message", "")
        except Exception:
            pass
        return {
            "sent": False,
            "error": str(exc),
            "error_detail": error_detail,
            "to": to_phone,
        }


def send_text_message(to_phone: str, text: str) -> dict:
    """Send a simple text message."""

    return _send_message(to_phone, "text", {
        "text": {"body": text, "preview_url": False}
    })


def send_template_message(to_phone: str, template_name: str,
                           language_code: str = "en",
                           template_params: List[str] = None) -> dict:
    """
    Send a template message.

    Args:
        to_phone: recipient phone with country code (e.g. 919876543210)
        template_name: approved template name
        language_code: e.g. 'en', 'hi'
        template_params: list of parameter values for template placeholders
    """

    components = []
    if template_params:
        components.append({
            "type": "body",
            "parameters": [
                {"type": "text", "text": str(p)}
                for p in template_params
            ]
        })

    return _send_message(to_phone, "template", {
        "template": {
            "name": template_name,
            "language": {"code": language_code},
            "components": components,
        }
    })


def send_invoice(to_phone: str, invoice_number: str, amount: float,
                 customer_name: str = "", pdf_url: str = None) -> dict:
    """
    Send an invoice notification via WhatsApp.

    Requires approved template 'invoice_notification' with params:
    [customer_name, invoice_number, amount]
    """

    params = [
        customer_name or "Customer",
        invoice_number,
        f"Rs. {amount:,.2f}",
    ]

    result = send_template_message(
        to_phone=to_phone,
        template_name="invoice_notification",
        template_params=params,
    )

    # If PDF URL provided, send as document
    if pdf_url and result.get("sent"):
        _send_message(to_phone, "document", {
            "document": {
                "link": pdf_url,
                "caption": f"Invoice {invoice_number}",
            }
        })

    return result


def send_payment_reminder(to_phone: str, customer_name: str,
                           outstanding_amount: float,
                           due_date: str = "") -> dict:
    """
    Send a payment reminder.

    Requires approved template 'payment_reminder' with params:
    [customer_name, amount, due_date]
    """

    return send_template_message(
        to_phone=to_phone,
        template_name="payment_reminder",
        template_params=[
            customer_name,
            f"Rs. {outstanding_amount:,.2f}",
            due_date or "immediately",
        ]
    )


def send_monthly_statement(to_phone: str, customer_name: str,
                            summary: str) -> dict:
    """Send monthly statement summary."""

    return send_template_message(
        to_phone=to_phone,
        template_name="monthly_statement",
        template_params=[customer_name, summary[:200]],
    )


def send_interactive_message(to_phone: str, header_text: str,
                              body_text: str,
                              buttons: List[dict] = None) -> dict:
    """Send an interactive message with buttons."""

    if not buttons:
        buttons = [
            {"type": "reply", "reply": {"id": "yes", "title": "Yes"}},
            {"type": "reply", "reply": {"id": "no", "title": "No"}},
        ]

    return _send_message(to_phone, "interactive", {
        "interactive": {
            "type": "button",
            "header": {"type": "text", "text": header_text},
            "body": {"text": body_text},
            "action": {"buttons": buttons},
        }
    })


def get_message_status(message_id: str) -> dict:
    """Check delivery status of a sent message."""

    if not is_configured():
        return {"error": "Not configured"}

    url = f"{API_BASE}/{_get_api_version()}/{message_id}"
    headers = {"Authorization": f"Bearer {_get_access_token()}"}

    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        return {"success": True, "data": response.json()}
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}
