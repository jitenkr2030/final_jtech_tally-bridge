"""
JTech Tally Bridge - Communication channel integrations

Modules:
  - telegram     - Telegram bot for alerts + NL queries
  - ms_teams     - MS Teams webhook for alerts
  - slack        - Slack webhook for alerts
  - email_smtp   - Email SMTP for reports and notifications

All can push alerts, daily summaries, scheduled reports to channels.
Tier-gated: integration_telegram, integration_ms_teams, integration_slack,
            integration_email_smtp
"""

import os
import smtplib
import json
from datetime import datetime, date
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from typing import List, Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


# ============================================================================
# TELEGRAM BOT
# ============================================================================

class TelegramBot:
    """
    Telegram Bot for alerts + query support.

    Setup:
      1. Create bot via @BotFather -> get TELEGRAM_BOT_TOKEN
      2. Get chat_id by messaging bot and visiting
         https://api.telegram.org/bot<token>/getUpdates
      3. Set env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
    """

    BASE_URL = "https://api.telegram.org/bot{token}"

    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. Open Telegram, message @BotFather\n"
                "2. /newbot -> get bot token\n"
                "3. Send a message to your bot\n"
                "4. Visit https://api.telegram.org/bot<TOKEN>/getUpdates\n"
                "5. Get chat_id from response\n"
                "6. Set env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID"
            ),
        }

    def send_message(self, text: str, parse_mode: str = "Markdown") -> bool:
        """Send a text message to configured chat."""

        if not self.configured:
            log.warning("Telegram not configured")
            return False

        url = self.BASE_URL.format(token=self.token) + "/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": text[:4096],  # Telegram max 4096 chars
            "parse_mode": parse_mode,
        }
        try:
            r = requests.post(url, json=payload, timeout=30)
            r.raise_for_status()
            return r.json().get("ok", False)
        except requests.RequestException as exc:
            log.error("Telegram send_message failed: %s", exc)
            return False

    def send_alert(self, severity: str, title: str, message: str) -> bool:
        """Send formatted alert message."""

        emoji = {"high": "🔴", "medium": "🟡", "low": "🟢", "info": "ℹ️"}.get(
            severity.lower(), "ℹ️"
        )
        text = (
            f"{emoji} *{title}*\n"
            f"Severity: {severity.upper()}\n"
            f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"{message}"
        )
        return self.send_message(text)

    def send_daily_summary(self, summary: Dict) -> bool:
        """Send daily accounting summary."""

        text = (
            "*Daily Tally Summary*\n"
            f"Date: {date.today().isoformat()}\n\n"
            f"Total Vouchers: {summary.get('total_vouchers', 0)}\n"
            f"Total Sales: ₹{summary.get('total_sales', 0):,.2f}\n"
            f"Total Purchases: ₹{summary.get('total_purchases', 0):,.2f}\n"
            f"Receipts: ₹{summary.get('total_receipts', 0):,.2f}\n"
            f"Payments: ₹{summary.get('total_payments', 0):,.2f}\n\n"
            f"Outstanding Receivable: ₹{summary.get('receivable', 0):,.2f}\n"
            f"Outstanding Payable: ₹{summary.get('payable', 0):,.2f}\n"
            f"Bank Balance: ₹{summary.get('bank_balance', 0):,.2f}"
        )
        return self.send_message(text)

    def get_updates(self, offset: int = None) -> List[dict]:
        """Get pending updates (messages) from users."""

        if not self.configured:
            return []
        url = self.BASE_URL.format(token=self.token) + "/getUpdates"
        params = {"timeout": 30}
        if offset:
            params["offset"] = offset
        try:
            r = requests.get(url, params=params, timeout=35)
            r.raise_for_status()
            return r.json().get("result", [])
        except requests.RequestException as exc:
            log.error("Telegram get_updates failed: %s", exc)
            return []

    def reply_to_query(self, chat_id: str, reply: str) -> bool:
        """Reply to a specific chat (used by webhook)."""

        if not self.token:
            return False
        url = self.BASE_URL.format(token=self.token) + "/sendMessage"
        payload = {"chat_id": chat_id, "text": reply[:4096],
                   "parse_mode": "Markdown"}
        try:
            r = requests.post(url, json=payload, timeout=30)
            r.raise_for_status()
            return r.json().get("ok", False)
        except requests.RequestException as exc:
            log.error("Telegram reply failed: %s", exc)
            return False


# ============================================================================
# MS TEAMS WEBHOOK
# ============================================================================

class MSTeamsWebhook:
    """
    MS Teams incoming webhook for alerts.

    Setup:
      1. In MS Teams, go to channel > Manage channel > Connectors
      2. Add "Incoming Webhook"
      3. Configure name, get webhook URL
      4. Set env: TEAMS_WEBHOOK_URL
    """

    def __init__(self):
        self.webhook_url = os.environ.get("TEAMS_WEBHOOK_URL")

    @property
    def configured(self) -> bool:
        return bool(self.webhook_url)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. MS Teams > Channel > ... > Connectors\n"
                "2. Add Incoming Webhook\n"
                "3. Set env: TEAMS_WEBHOOK_URL"
            ),
        }

    def send_card(self, title: str, text: str,
                  theme_color: str = "0075FF") -> bool:
        """Send a MessageCard to Teams channel."""

        if not self.configured:
            return False

        payload = {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": theme_color,
            "summary": title,
            "sections": [{
                "activityTitle": title,
                "text": text,
            }],
        }
        try:
            r = requests.post(self.webhook_url, json=payload, timeout=30)
            return r.status_code == 200
        except requests.RequestException as exc:
            log.error("Teams send_card failed: %s", exc)
            return False

    def send_alert(self, severity: str, title: str, message: str) -> bool:
        colors = {"high": "FF0000", "medium": "FFA500",
                  "low": "00FF00", "info": "0075FF"}
        return self.send_card(
            title=f"[{severity.upper()}] {title}",
            text=message,
            theme_color=colors.get(severity.lower(), "0075FF"),
        )


# ============================================================================
# SLACK WEBHOOK
# ============================================================================

class SlackWebhook:
    """
    Slack incoming webhook for alerts.

    Setup:
      1. https://api.slack.com/apps > Create New App
      2. Add Incoming Webhooks
      3. Choose channel, get webhook URL
      4. Set env: SLACK_WEBHOOK_URL
    """

    def __init__(self):
        self.webhook_url = os.environ.get("SLACK_WEBHOOK_URL")

    @property
    def configured(self) -> bool:
        return bool(self.webhook_url)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": (
                "1. https://api.slack.com/apps > Create New App\n"
                "2. Incoming Webhooks > Enable\n"
                "3. Set env: SLACK_WEBHOOK_URL"
            ),
        }

    def send_message(self, text: str, channel: str = None) -> bool:
        if not self.configured:
            return False
        payload = {"text": text}
        if channel:
            payload["channel"] = channel
        try:
            r = requests.post(self.webhook_url, json=payload, timeout=30)
            return r.status_code == 200 and r.text == "ok"
        except requests.RequestException as exc:
            log.error("Slack send_message failed: %s", exc)
            return False

    def send_alert(self, severity: str, title: str, message: str) -> bool:
        emoji = {"high": ":rotating_light:", "medium": ":warning:",
                 "low": ":white_check_mark:", "info": ":information_source:"}
        text = f"{emoji.get(severity.lower(), ':information_source:')} *{title}*\n{message}"
        return self.send_message(text)


# ============================================================================
# EMAIL SMTP
# ============================================================================

class EmailSMTP:
    """
    SMTP email sender for reports and notifications.

    Setup:
      1. Get SMTP server details (Gmail: smtp.gmail.com:587)
      2. For Gmail, enable App Password (2FA required)
      3. Set env:
         SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM
    """

    def __init__(self):
        self.host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
        self.port = int(os.environ.get("SMTP_PORT", "587"))
        self.user = os.environ.get("SMTP_USER")
        self.password = os.environ.get("SMTP_PASSWORD")
        self.from_addr = os.environ.get("SMTP_FROM", self.user)
        self.use_tls = os.environ.get("SMTP_USE_TLS", "true").lower() == "true"

    @property
    def configured(self) -> bool:
        return bool(self.user and self.password)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "host": self.host,
            "port": self.port,
            "from_address": self.from_addr,
            "setup_instructions": (
                "1. Get SMTP server (Gmail: smtp.gmail.com:587)\n"
                "2. Enable App Password if using Gmail\n"
                "3. Set env: SMTP_HOST, SMTP_PORT, SMTP_USER, "
                "SMTP_PASSWORD, SMTP_FROM"
            ),
        }

    def send_email(self, to: List[str], subject: str,
                   body: str, html: bool = False,
                   attachments: List[str] = None) -> bool:
        """Send email with optional attachments."""

        if not self.configured:
            log.warning("SMTP not configured")
            return False

        msg = MIMEMultipart()
        msg["From"] = self.from_addr
        msg["To"] = ", ".join(to) if isinstance(to, list) else to
        msg["Subject"] = subject
        msg["Date"] = datetime.now().strftime("%a, %d %b %Y %H:%M:%S +0530")

        content_type = "html" if html else "plain"
        msg.attach(MIMEText(body, content_type))

        # Attachments
        if attachments:
            for filepath in attachments:
                try:
                    with open(filepath, "rb") as f:
                        part = MIMEBase("application", "octet-stream")
                        part.set_payload(f.read())
                        encoders.encode_base64(part)
                        part.add_header(
                            "Content-Disposition",
                            f'attachment; filename="{os.path.basename(filepath)}"',
                        )
                        msg.attach(part)
                except Exception as exc:
                    log.error("Failed to attach %s: %s", filepath, exc)

        try:
            server = smtplib.SMTP(self.host, self.port)
            if self.use_tls:
                server.starttls()
            server.login(self.user, self.password)
            server.sendmail(self.from_addr, to if isinstance(to, list) else [to],
                            msg.as_string())
            server.quit()
            return True
        except Exception as exc:
            log.error("SMTP send_email failed: %s", exc)
            return False

    def send_alert(self, to: List[str], severity: str,
                   title: str, message: str) -> bool:
        """Send formatted HTML alert email."""

        colors = {"high": "#dc3545", "medium": "#ffc107",
                  "low": "#28a745", "info": "#17a2b8"}
        color = colors.get(severity.lower(), "#17a2b8")

        html = f"""
        <html><body>
        <div style="border-left: 4px solid {color}; padding: 12px;
                    background: #f8f9fa; font-family: Arial;">
            <h2 style="color: {color}; margin: 0;">[{severity.upper()}] {title}</h2>
            <p style="color: #6c757d; margin: 4px 0;">
                {datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')}
            </p>
            <hr>
            <p style="font-size: 14px;">{message}</p>
        </div>
        <p style="color: #999; font-size: 11px;">
            Sent by JTech Tally Bridge
        </p>
        </body></html>
        """
        return self.send_email(to=to, subject=f"[{severity.upper()}] {title}",
                               body=html, html=True)

    def send_report(self, to: List[str], subject: str,
                    report_path: str, summary: str = "") -> bool:
        """Send a report file via email."""

        body = (
            f"Please find attached the report: {subject}\n\n"
            f"Summary: {summary}\n\n"
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Sent by JTech Tally Bridge"
        )
        return self.send_email(to=to, subject=subject, body=body,
                               attachments=[report_path])


# ============================================================================
# Registry
# ============================================================================

COMMUNICATION_CLIENTS = {
    "telegram": TelegramBot,
    "ms_teams": MSTeamsWebhook,
    "slack": SlackWebhook,
    "email_smtp": EmailSMTP,
}


def get_communication_status() -> dict:
    return {
        name: {"configured": cls().configured,
               "setup": cls().get_config_status()["setup_instructions"]}
        for name, cls in COMMUNICATION_CLIENTS.items()
    }


def broadcast_alert(severity: str, title: str, message: str,
                    channels: List[str] = None) -> Dict[str, bool]:
    """Broadcast alert to all configured communication channels."""

    channels = channels or list(COMMUNICATION_CLIENTS.keys())
    results = {}
    for ch in channels:
        cls = COMMUNICATION_CLIENTS.get(ch)
        if not cls:
            results[ch] = False
            continue
        client = cls()
        if not client.configured:
            results[ch] = False
            continue
        try:
            if ch == "email_smtp":
                # Email needs recipients - skip in broadcast
                results[ch] = False
            elif hasattr(client, "send_alert"):
                results[ch] = client.send_alert(severity, title, message)
            else:
                results[ch] = False
        except Exception as exc:
            log.error("Broadcast to %s failed: %s", ch, exc)
            results[ch] = False
    return results
