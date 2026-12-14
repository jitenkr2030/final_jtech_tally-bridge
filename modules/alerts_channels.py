"""
JTech Tally Bridge - Alerts channels (Telegram, Slack) + document expiry + godown

Self-contained notifications + compliance alerts module:

  * `TelegramAlert`  — send messages via Telegram bot API
  * `SlackAlert`     — send messages via Slack incoming webhook
  * `document_expiry_alerts` — flag documents nearing expiry
  * `multi_godown_transfer_report` — summarise inter-godown stock moves

All network calls use `requests` if installed; otherwise the methods
return a structured error so callers can degrade gracefully.

Tier: Pro (telegram_alerts / slack_alerts / document_expiry_alerts /
       multi_godown_transfers)
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Optional requests import
try:
    import requests  # type: ignore
    _REQUESTS_AVAILABLE = True
except Exception:  # pragma: no cover
    _REQUESTS_AVAILABLE = False
    requests = None  # type: ignore


# ----------------------------------------------------------------------------
# Document-type metadata for expiry alerts
# ----------------------------------------------------------------------------

DOCUMENT_TYPES = {
    "gst_cert": {"label": "GST Registration Certificate", "renewal_window_days": 30},
    "pan": {"label": "PAN Card", "renewal_window_days": 60},
    "din": {"label": "DIN (Director Identification Number)", "renewal_window_days": 30},
    "drug_license": {"label": "Drug License", "renewal_window_days": 45},
    "fssai": {"label": "FSSAI License", "renewal_window_days": 30},
    "shop_act": {"label": "Shops & Establishment License", "renewal_window_days": 30},
    "trade_mark": {"label": "Trademark Registration", "renewal_window_days": 60},
    "iso_cert": {"label": "ISO Certification", "renewal_window_days": 45},
    "other": {"label": "Other Document", "renewal_window_days": 30},
}


# ============================================================================
# Telegram
# ============================================================================

class TelegramAlert:
    """
    Telegram bot alert sender.

    Reads credentials from env vars TELEGRAM_BOT_TOKEN and
    TELEGRAM_CHAT_ID at construction time. Use the `configured` property
    to check whether the bot is ready to send.
    """

    API_BASE = "https://api.telegram.org/bot{token}/sendMessage"

    def __init__(self, bot_token: Optional[str] = None,
                 chat_id: Optional[str] = None,
                 timeout: int = 10):
        self.bot_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID", "")
        self.timeout = int(timeout)

    @property
    def configured(self) -> bool:
        """True if both bot token and chat id are set."""

        return bool(self.bot_token and self.chat_id)

    def send_message(self, text: str,
                     parse_mode: str = "Markdown") -> Dict[str, Any]:
        """
        Send a raw text message.

        Returns:
            {"ok": bool, "response": dict|None, "error": str|None}
        """

        if not self.configured:
            return {"ok": False, "response": None,
                    "error": "Telegram bot not configured"}
        if not text:
            return {"ok": False, "response": None,
                    "error": "text is required"}

        url = self.API_BASE.format(token=self.bot_token)
        payload = {
            "chat_id": self.chat_id,
            "text": text[:4096],  # Telegram hard limit
            "parse_mode": parse_mode,
        }

        if not _REQUESTS_AVAILABLE:
            return {"ok": False, "response": None,
                    "error": "requests library not installed"}

        try:
            resp = requests.post(url, json=payload, timeout=self.timeout)
            data = resp.json()
            ok = resp.status_code == 200 and data.get("ok") is True
            if not ok:
                log.warning("Telegram send failed: %s", data)
            return {"ok": ok, "response": data,
                    "error": None if ok else f"HTTP {resp.status_code}"}
        except Exception as exc:
            log.error("Telegram send exception: %s", exc)
            return {"ok": False, "response": None, "error": str(exc)}

    def send_alert(self, severity: str, title: str, message: str) -> Dict[str, Any]:
        """
        Send a formatted alert message.

        Severity emojis: critical=🔴, high=🟠, medium=🟡, low=🟢, info=🔵
        """

        severity = (severity or "info").lower()
        emoji = {
            "critical": "🔴", "high": "🟠", "medium": "🟡",
            "low": "🟢", "info": "🔵",
        }.get(severity, "🔵")

        text = (
            f"{emoji} *[{severity.upper()}] {title}*\n\n"
            f"{message}\n\n"
            f"_— JTech Tally Bridge_"
        )
        return self.send_message(text, parse_mode="Markdown")


# ============================================================================
# Slack
# ============================================================================

class SlackAlert:
    """
    Slack incoming-webhook alert sender.

    Reads the webhook URL from env var SLACK_WEBHOOK_URL at construction
    time.
    """

    def __init__(self, webhook_url: Optional[str] = None,
                 timeout: int = 10):
        self.webhook_url = webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")
        self.timeout = int(timeout)

    @property
    def configured(self) -> bool:
        return bool(self.webhook_url)

    def send_message(self, text: str) -> Dict[str, Any]:
        """Send a plain text message to the configured Slack channel."""

        if not self.configured:
            return {"ok": False, "error": "Slack webhook not configured"}
        if not text:
            return {"ok": False, "error": "text is required"}

        if not _REQUESTS_AVAILABLE:
            return {"ok": False, "error": "requests library not installed"}

        payload = {"text": text}
        try:
            resp = requests.post(self.webhook_url, json=payload,
                                 timeout=self.timeout)
            ok = resp.status_code == 200 and resp.text.strip() == "ok"
            if not ok:
                log.warning("Slack send failed: HTTP %s body=%r",
                            resp.status_code, resp.text)
            return {"ok": ok, "error": None if ok else f"HTTP {resp.status_code}"}
        except Exception as exc:
            log.error("Slack send exception: %s", exc)
            return {"ok": False, "error": str(exc)}

    def send_alert(self, severity: str, title: str, message: str) -> Dict[str, Any]:
        """Send a formatted alert with colored emoji prefix."""

        severity = (severity or "info").lower()
        emoji = {
            "critical": ":rotating_light:", "high": ":large_orange_diamond:",
            "medium": ":large_yellow_diamond:", "low": ":large_green_diamond:",
            "info": ":information_source:",
        }.get(severity, ":information_source:")

        text = f"{emoji} *[{severity.upper()}] {title}*\n{message}\n_— JTech Tally Bridge_"
        return self.send_message(text)


# ============================================================================
# Document expiry alerts
# ============================================================================

@requires_feature("document_expiry_alerts")
def document_expiry_alerts(documents: List[Dict],
                            days: int = 30,
                            as_on: Any = None) -> Dict[str, Any]:
    """
    Flag documents nearing expiry.

    Args:
        documents: list of {name, type, expiry_date}
            type ∈ DOCUMENT_TYPES keys (gst_cert / pan / din / drug_license /
            fssai / shop_act / trade_mark / iso_cert / other)
        days: alert window — flag documents expiring within this many days
        as_on: snapshot date (default today)

    Returns:
        {"alerts": [...], "expired": N, "expiring_soon": N,
         "valid": N, "total_documents": N}
    """

    threshold = int(days or 0)
    today = as_on if isinstance(as_on, date) else (
        as_on if isinstance(as_on, datetime) else date.today()
    )
    if isinstance(today, datetime):
        today = today.date()

    alerts: List[Dict[str, Any]] = []
    expired_count = 0
    expiring_count = 0
    valid_count = 0

    for doc in documents:
        name = doc.get("name", "")
        dtype = (doc.get("type") or "other").lower().strip()
        meta = DOCUMENT_TYPES.get(dtype, DOCUMENT_TYPES["other"])
        exp_date = _parse_date(doc.get("expiry_date"))
        if not exp_date:
            continue

        days_to_expiry = (exp_date - today).days
        renewal_window = meta.get("renewal_window_days", threshold)

        if days_to_expiry < 0:
            status = "expired"
            urgency = "critical"
            expired_count += 1
        elif days_to_expiry <= min(threshold, renewal_window):
            status = "expiring_soon"
            urgency = "high" if days_to_expiry <= 7 else "medium"
            expiring_count += 1
        else:
            status = "valid"
            urgency = "low"
            valid_count += 1

        if status != "valid":
            alerts.append({
                "name": name,
                "type": dtype,
                "type_label": meta["label"],
                "expiry_date": exp_date.isoformat(),
                "days_to_expiry": days_to_expiry,
                "renewal_window_days": renewal_window,
                "status": status,
                "urgency": urgency,
                "action": "renew_immediately" if status == "expired" else "initiate_renewal",
            })

    alerts.sort(key=lambda a: a["days_to_expiry"])
    return {
        "alerts": alerts,
        "expired_count": expired_count,
        "expiring_soon_count": expiring_count,
        "valid_count": valid_count,
        "total_documents": len(documents),
        "alert_window_days": threshold,
        "as_on": today.isoformat(),
    }


# ============================================================================
# Multi-godown transfer report
# ============================================================================

@requires_feature("multi_godown_transfers")
def multi_godown_transfer_report(transfers: List[Dict]) -> Dict[str, Any]:
    """
    Summarise inter-godown stock transfers.

    Each transfer: {item, from_godown, to_godown, qty, rate, date,
                     voucher_number}

    Returns:
        {"total_transfers": N,
         "total_qty": float,
         "total_value_moved": float,
         "by_godown_pair": { "A→B": {count, qty, value}, ... },
         "by_item": { "ItemX": {count, qty, value}, ... },
         "transfers": [...]}
    """

    total_qty = 0.0
    total_value = 0.0
    by_pair: Dict[str, Dict[str, float]] = {}
    by_item: Dict[str, Dict[str, float]] = {}
    enriched: List[Dict[str, Any]] = []

    for t in transfers:
        item = t.get("item", "")
        src = t.get("from_godown", "")
        dst = t.get("to_godown", "")
        qty = _to_float(t.get("qty"))
        rate = _to_float(t.get("rate"))
        value = round(qty * rate, 2)
        pair_key = f"{src}→{dst}"

        total_qty = round(total_qty + qty, 2)
        total_value = round(total_value + value, 2)

        bucket = by_pair.setdefault(pair_key, {"count": 0, "qty": 0.0, "value": 0.0})
        bucket["count"] += 1
        bucket["qty"] = round(bucket["qty"] + qty, 2)
        bucket["value"] = round(bucket["value"] + value, 2)

        item_bucket = by_item.setdefault(item, {"count": 0, "qty": 0.0, "value": 0.0})
        item_bucket["count"] += 1
        item_bucket["qty"] = round(item_bucket["qty"] + qty, 2)
        item_bucket["value"] = round(item_bucket["value"] + value, 2)

        enriched.append({
            "item": item,
            "from_godown": src,
            "to_godown": dst,
            "qty": qty,
            "rate": rate,
            "value": value,
            "date": t.get("date", ""),
            "voucher_number": t.get("voucher_number", ""),
        })

    # Round pair + item summaries
    for bucket in by_pair.values():
        bucket["qty"] = round(bucket["qty"], 2)
        bucket["value"] = round(bucket["value"], 2)
    for bucket in by_item.values():
        bucket["qty"] = round(bucket["qty"], 2)
        bucket["value"] = round(bucket["value"], 2)

    return {
        "total_transfers": len(transfers),
        "total_qty": total_qty,
        "total_value_moved": total_value,
        "by_godown_pair": by_pair,
        "by_item": by_item,
        "transfers": enriched,
    }


# ============================================================================
# Helpers
# ============================================================================

def _parse_date(value: Any) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# Convenience: broadcast an alert to all configured channels
# ----------------------------------------------------------------------------

def broadcast_alert(severity: str, title: str, message: str,
                     channels: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Broadcast an alert to every configured channel.

    Args:
        channels: list of "telegram" / "slack" (default: both if configured)
    """

    channels = channels or ["telegram", "slack"]
    results: Dict[str, Any] = {}

    if "telegram" in channels:
        tg = TelegramAlert()
        if tg.configured:
            results["telegram"] = tg.send_alert(severity, title, message)
        else:
            results["telegram"] = {"ok": False, "error": "not_configured"}

    if "slack" in channels:
        sl = SlackAlert()
        if sl.configured:
            results["slack"] = sl.send_alert(severity, title, message)
        else:
            results["slack"] = {"ok": False, "error": "not_configured"}

    return {
        "severity": severity,
        "title": title,
        "channels": results,
        "any_sent": any(r.get("ok") for r in results.values() if isinstance(r, dict)),
    }
