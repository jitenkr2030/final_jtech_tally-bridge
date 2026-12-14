"""
JTech Tally Bridge - WhatsApp Bot

A WhatsApp bot that responds to natural language queries about
accounting data. Users send messages like:
    "Today's sales"
    "Top 5 customers"
    "Outstanding for Customer A"
    "Cash balance"

The bot:
1. Receives WhatsApp message via webhook
2. Passes to ai/chat_query.answer_question()
3. Formats result as WhatsApp text message
4. Sends reply via WhatsApp Business API

Setup:
1. Configure WhatsApp Business API (env vars set)
2. Set webhook URL: https://your-domain/api/whatsapp/webhook/
3. WhatsApp sends messages to this webhook
4. Bot processes and replies

Tier: Business (whatsapp_bot)
"""

import json
from datetime import datetime
from typing import Dict, Optional

from config.logging_config import get_logger

log = get_logger(__name__)


def handle_incoming_message(message_data: Dict) -> Dict:
    """
    Handle incoming WhatsApp message webhook payload.

    Expected payload format (from Meta WhatsApp API):
    {
        "entry": [{
            "changes": [{
                "value": {
                    "messages": [{
                        "from": "919876543210",
                        "id": "wamid.xxx",
                        "text": {"body": "Today's sales"}
                    }]
                }
            }]
        }]
    }

    Returns: response to send back (handled by Django view)
    """

    try:
        # Extract message text and sender
        entries = message_data.get("entry", [])
        if not entries:
            return {"status": "no_entry"}

        changes = entries[0].get("changes", [])
        if not changes:
            return {"status": "no_changes"}

        value = changes[0].get("value", {})
        messages = value.get("messages", [])
        if not messages:
            return {"status": "no_messages"}

        msg = messages[0]
        sender = msg.get("from", "")
        msg_type = msg.get("type", "")
        msg_id = msg.get("id", "")

        if msg_type != "text":
            # Send help message for non-text
            _send_reply(sender, "I can only understand text messages. Try:\n\n"
                               "• Today's sales\n• Top 5 customers\n• Cash balance\n"
                               "• Outstanding for [party name]\n• Profit\n• GST summary")
            return {"status": "non_text_handled"}

        text = msg.get("text", {}).get("body", "").strip()
        if not text:
            return {"status": "empty_message"}

        log.info("WhatsApp bot received: from=%s text=%s", sender, text[:50])

        # Process the query
        result = _process_query(text)

        # Send reply
        reply_sent = _send_reply(sender, result["reply"])

        return {
            "status": "processed",
            "sender": sender,
            "message_id": msg_id,
            "query": text,
            "reply": result["reply"][:200],
            "reply_sent": reply_sent,
        }

    except Exception as exc:
        log.error("WhatsApp bot error: %s", exc)
        return {"status": "error", "error": str(exc)}


def _process_query(text: str) -> Dict:
    """
    Process a natural language query and format the response.
    """

    # Handle greetings
    greetings = ["hi", "hello", "hey", "namaste", "namaskar", "start", "help"]
    if text.lower().strip() in greetings:
        return {
            "reply": (
                "👋 *JTech Tally Bridge Bot*\n\n"
                "I can answer questions about your Tally data:\n\n"
                "📊 *Reports:*\n"
                "• Today's sales\n• Total sales last 3 months\n"
                "• Top 10 customers\n• Top 5 suppliers\n\n"
                "💰 *Finance:*\n"
                "• Cash balance\n• Profit\n• Trial balance\n\n"
                "📋 *Vouchers:*\n"
                "• How many vouchers\n• Vouchers for [party]\n"
                "• Outstanding for [party]\n\n"
                "📦 *Inventory:*\n"
                "• Low stock items\n• GST summary\n• Debtor aging\n\n"
                "Type your question!"
            ),
        }

    # Handle "stop" / "unsubscribe"
    if text.lower().strip() in ["stop", "unsubscribe", "cancel"]:
        return {"reply": "You will stop receiving messages. Send 'start' to reactivate."}

    # Process as AI chat query
    try:
        from ai.chat_query import answer_question
        result = answer_question(text)

        reply = _format_reply(result, text)
        return {"reply": reply}

    except Exception as exc:
        log.error("Query processing failed: %s", exc)
        return {"reply": f"Sorry, I couldn't process that. Error: {exc}"}


def _format_reply(result: Dict, question: str) -> str:
    """Format AI query result as WhatsApp-friendly text."""

    if result.get("error"):
        return f"❌ {result['error']}"

    data = result.get("data", [])
    summary = result.get("summary", {})
    interpreted = result.get("interpreted_as", "")

    lines = []
    lines.append(f"📊 *{interpreted}*")
    lines.append("")

    if isinstance(data, list) and data:
        # Table-like data
        for i, row in enumerate(data[:10]):  # Top 10 only
            if isinstance(row, dict):
                # Format key fields
                parts = []
                for key in ["customer", "supplier", "name", "ledger",
                            "voucher_type", "voucher_number"]:
                    if key in row and row[key]:
                        parts.append(str(row[key]))
                    elif key == "name" and row.get("party"):
                        parts.append(str(row["party"]))

                # Amount fields
                for key in ["total_sales", "total_purchases", "amount",
                            "total_value", "closing_balance_amount", "total"]:
                    if key in row and row[key]:
                        parts.append(f"₹{float(row[key]):,.0f}")

                if not parts:
                    parts.append(str(row))

                lines.append(f"{i+1}. {' | '.join(parts[:4])}")

        if len(data) > 10:
            lines.append(f"\n... and {len(data) - 10} more")

    elif isinstance(data, dict):
        # Summary data
        for k, v in data.items():
            if isinstance(v, (int, float)):
                if "amount" in k or "sales" in k or "purchase" in k or "profit" in k or "revenue" in k:
                    lines.append(f"• {k.replace('_', ' ').title()}: ₹{v:,.2f}")
                else:
                    lines.append(f"• {k.replace('_', ' ').title()}: {v}")
            else:
                lines.append(f"• {k.replace('_', ' ').title()}: {v}")

    if summary:
        lines.append("")
        for k, v in summary.items():
            if isinstance(v, (int, float)):
                if "total" in k or "amount" in k:
                    lines.append(f"📈 {k.replace('_', ' ').title()}: ₹{v:,.2f}")
                else:
                    lines.append(f"📈 {k.replace('_', ' ').title()}: {v}")

    if not lines:
        lines.append("No data found for your query.")

    return "\n".join(lines)


def _send_reply(to_phone: str, message: str) -> bool:
    """Send reply via WhatsApp Business API."""

    try:
        from integrations.whatsapp.client import send_text_message
        result = send_text_message(to_phone, message)
        return result.get("sent", False)
    except Exception as exc:
        log.error("WhatsApp reply failed: %s", exc)
        return False


# Webhook verification (Meta requirement)
def verify_webhook(mode: str, token: str, challenge: str,
                   verify_token: str = None) -> Optional[str]:
    """
    Verify WhatsApp webhook setup.

    Meta sends GET request with:
        hub.mode=subscribe
        hub.verify_token=<your_verify_token>
        hub.challenge=<challenge_string>

    Returns challenge string if verified, None otherwise.
    """

    import os
    expected_token = verify_token or os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")

    if mode == "subscribe" and token == expected_token:
        log.info("WhatsApp webhook verified")
        return challenge

    log.warning("WhatsApp webhook verification failed")
    return None
