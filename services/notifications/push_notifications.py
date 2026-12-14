"""
JTech Tally Bridge - Push Notifications

Sends push notifications for:
- Sync completed/failed
- Overdue invoices
- Low stock alerts
- Pending approvals
- License expiry warnings
- Payment received

Delivery channels:
- Dashboard (in-app toast)
- Email (via SMTP)
- WhatsApp (via Business API)
- Telegram (via bot)
- Webhook (to external systems)

Tier: Enterprise (push_notifications)
"""

import json
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional
from collections import defaultdict

from storage.database import get_connection
from core.company_context import get_current_company_id
from config.logging_config import get_logger

log = get_logger(__name__)


# In-memory notification store (for dashboard polling)
_notifications = []
_MAX_NOTIFICATIONS = 50


def create_notification(title: str, message: str,
                        level: str = "info",
                        category: str = "general",
                        action_url: str = None) -> Dict:
    """
    Create a push notification.

    Args:
        title: short title
        message: notification body
        level: "info" | "warning" | "error" | "success"
        category: "sync" | "invoice" | "stock" | "approval" | "license" | "payment"
        action_url: URL to navigate to when clicked
    """

    notification = {
        "id": len(_notifications) + 1,
        "title": title,
        "message": message,
        "level": level,
        "category": category,
        "action_url": action_url,
        "timestamp": datetime.utcnow().isoformat(),
        "read": False,
    }

    _notifications.insert(0, notification)
    if len(_notifications) > _MAX_NOTIFICATIONS:
        _notifications.pop()

    # Emit real-time event
    try:
        from web.realtime import emit_event
        emit_event("notification", notification)
    except Exception:
        pass

    log.info("Notification created: [%s] %s", level, title)
    return notification


def get_notifications(unread_only: bool = False, limit: int = 20) -> List[Dict]:
    """Get recent notifications for dashboard display."""

    result = _notifications[:limit]
    if unread_only:
        result = [n for n in result if not n["read"]]
    return result


def mark_as_read(notification_id: int):
    """Mark a notification as read."""

    for n in _notifications:
        if n["id"] == notification_id:
            n["read"] = True
            break


def mark_all_read():
    """Mark all notifications as read."""

    for n in _notifications:
        n["read"] = True


# ============================================================================
# Auto-generated notifications
# ============================================================================

def check_and_notify():
    """
    Run all notification checks and create notifications for any alerts.

    Called by the scheduler periodically.
    """

    company_id = None
    try:
        company_id = get_current_company_id()
    except Exception:
        return {"checked": 0, "created": 0}

    if not company_id:
        return {"checked": 0, "created": 0}

    created_count = 0

    # 1. Check low stock
    created_count += _check_low_stock(company_id)

    # 2. Check overdue invoices
    created_count += _check_overdue(company_id)

    # 3. Check pending approvals
    created_count += _check_pending_approvals(company_id)

    # 4. Check sync failures
    created_count += _check_sync_failures(company_id)

    # 5. Check license expiry
    created_count += _check_license_expiry()

    return {"checked": 5, "created": created_count}


def _check_low_stock(company_id: int) -> int:
    """Check for low stock items."""

    count = 0
    try:
        with get_connection() as conn:
            low_items = conn.execute(
                """SELECT name, closing_qty, uom
                   FROM stock_items
                   WHERE company_id = ?
                     AND closing_qty < 10
                     AND closing_qty > 0
                   LIMIT 5""",
                (company_id,),
            ).fetchall()

        for item in low_items:
            create_notification(
                title=f"Low Stock: {item['name']}",
                message=f"Only {item['closing_qty']} {item['uom'] or 'units'} remaining",
                level="warning",
                category="stock",
                action_url="/stock-items/",
            )
            count += 1
    except Exception as exc:
        log.error("Low stock check failed: %s", exc)

    return count


def _check_overdue(company_id: int) -> int:
    """Check for overdue debtor invoices."""

    count = 0
    try:
        with get_connection() as conn:
            overdue = conn.execute(
                """SELECT l.name, ABS(l.closing_balance_amount) AS outstanding
                   FROM ledgers l
                   WHERE l.company_id = ?
                     AND l.parent_group = 'Sundry Debtors'
                     AND ABS(l.closing_balance_amount) > 10000
                   ORDER BY outstanding DESC LIMIT 5""",
                (company_id,),
            ).fetchall()

        for debtor in overdue:
            create_notification(
                title=f"High Outstanding: {debtor['name']}",
                message=f"Outstanding ₹{debtor['outstanding']:,.2f} — follow up required",
                level="warning",
                category="invoice",
                action_url="/reports/",
            )
            count += 1
    except Exception as exc:
        log.error("Overdue check failed: %s", exc)

    return count


def _check_pending_approvals(company_id: int) -> int:
    """Check for pending voucher approvals."""

    count = 0
    try:
        from core.voucher_workflow import get_pending_approvals
        pending = get_pending_approvals()

        if pending:
            create_notification(
                title=f"{len(pending)} Pending Approvals",
                message=f"{len(pending)} vouchers awaiting your approval",
                level="info",
                category="approval",
                action_url="/workflow/",
            )
            count = 1
    except Exception:
        pass

    return count


def _check_sync_failures(company_id: int) -> int:
    """Check for recent sync failures."""

    count = 0
    try:
        with get_connection() as conn:
            failed = conn.execute(
                """SELECT sync_type, reader_name, error_details_json
                   FROM sync_runs
                   WHERE company_id = ?
                     AND status = 'failed'
                     AND started_at >= datetime('now', '-1 day')
                   LIMIT 5""",
                (company_id,),
            ).fetchall()

        for fail in failed:
            create_notification(
                title=f"Sync Failed: {fail['reader_name'] or fail['sync_type']}",
                message=f"Sync failed in last 24 hours. Check logs.",
                level="error",
                category="sync",
                action_url="/sync/",
            )
            count += 1
    except Exception:
        pass

    return count


def _check_license_expiry() -> int:
    """Check for license expiry warnings."""

    count = 0
    try:
        from core.licensing import get_active_license
        lic = get_active_license()

        if lic:
            days_left = lic.days_until_expiry()
            if days_left <= 7:
                create_notification(
                    title="License Expiring Soon",
                    message=f"Your license expires in {days_left} days. Renew now.",
                    level="error" if days_left <= 1 else "warning",
                    category="license",
                    action_url="/license/",
                )
                count = 1
            elif days_left <= 30:
                create_notification(
                    title="License Renewal Reminder",
                    message=f"License expires in {days_left} days.",
                    level="info",
                    category="license",
                    action_url="/license/",
                )
                count = 1
    except Exception:
        pass

    return count


# ============================================================================
# Send notifications via external channels
# ============================================================================

def send_notification_external(notification: Dict,
                                channels: List[str] = None):
    """Send notification via external channels."""

    channels = channels or ["email"]

    for channel in channels:
        try:
            if channel == "email":
                _send_email(notification)
            elif channel == "whatsapp":
                _send_whatsapp(notification)
            elif channel == "telegram":
                _send_telegram(notification)
            elif channel == "webhook":
                _send_webhook(notification)
        except Exception as exc:
            log.error("Failed to send via %s: %s", channel, exc)


def _send_email(notification: Dict):
    """Send notification via email."""

    import os
    import smtplib
    from email.mime.text import MIMEText

    smtp_host = os.environ.get("SMTP_HOST")
    if not smtp_host:
        return

    msg = MIMEText(f"{notification['title']}\n\n{notification['message']}")
    msg["Subject"] = f"[JTech] {notification['title']}"
    msg["From"] = os.environ.get("EMAIL_FROM", "noreply@jtech.com")
    msg["To"] = os.environ.get("NOTIFICATION_EMAIL", "")

    if msg["To"]:
        try:
            with smtplib.SMTP(smtp_host, int(os.environ.get("SMTP_PORT", "587"))) as server:
                server.starttls()
                server.login(os.environ.get("SMTP_USER", ""),
                             os.environ.get("SMTP_PASS", ""))
                server.send_message(msg)
            log.info("Notification email sent: %s", notification["title"])
        except Exception as exc:
            log.error("Email send failed: %s", exc)


def _send_whatsapp(notification: Dict):
    """Send notification via WhatsApp."""

    try:
        from integrations.whatsapp.client import send_text_message
        phone = os.environ.get("NOTIFICATION_WHATSAPP", "")
        if phone:
            message = f"🔔 {notification['title']}\n\n{notification['message']}"
            send_text_message(phone, message)
    except Exception:
        pass


def _send_telegram(notification: Dict):
    """Send notification via Telegram bot."""

    import os
    import requests

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not bot_token or not chat_id:
        return

    text = f"🔔 *{notification['title']}*\n\n{notification['message']}"
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    try:
        requests.post(url, json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "Markdown",
        }, timeout=10)
    except Exception:
        pass


def _send_webhook(notification: Dict):
    """Send notification to registered webhooks."""

    try:
        from services.webhooks import trigger_event
        trigger_event("notification.created", notification)
    except Exception:
        pass
