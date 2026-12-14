"""
JTech Tally Bridge - Webhook system

Allows external systems to register HTTP endpoints that receive
POST notifications when events happen in the bridge (sync.completed,
sync.failed, reconcile.issues_found, etc).

Webhooks are signed with HMAC-SHA256 using a shared secret.

Tier: Enterprise
Feature flag: webhook_system
"""

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from typing import Optional, List

import requests

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


SUPPORTED_EVENTS = (
    "sync.completed",
    "sync.failed",
    "reconcile.issues_found",
    "license.activated",
    "license.expired",
    "voucher.imported",
)


def _ensure_webhooks_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS webhooks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                event TEXT NOT NULL,
                secret TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_triggered_at TEXT,
                last_response_code INTEGER,
                last_error TEXT,
                UNIQUE(url, event)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS webhook_deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                webhook_id INTEGER NOT NULL,
                payload TEXT NOT NULL,
                signature TEXT NOT NULL,
                attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                response_code INTEGER,
                response_body TEXT,
                success INTEGER DEFAULT 0,
                FOREIGN KEY(webhook_id) REFERENCES webhooks(id)
            )
        """)


def register_webhook(url: str, event: str, secret: str = ""):
    """Register a new webhook endpoint."""

    _ensure_webhooks_table()
    if event not in SUPPORTED_EVENTS:
        raise ValueError(
            f"Unsupported event '{event}'. Supported: {SUPPORTED_EVENTS}"
        )

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO webhooks (url, event, secret)
            VALUES (?, ?, ?)
            ON CONFLICT(url, event) DO UPDATE SET
                secret = excluded.secret,
                is_active = 1
            """,
            (url, event, secret),
        )
    log.info("Webhook registered: %s for event %s", url, event)


def list_webhooks():
    _ensure_webhooks_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM webhooks ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_webhook(webhook_id):
    _ensure_webhooks_table()
    with get_connection() as conn:
        conn.execute("DELETE FROM webhooks WHERE id = ?", (webhook_id,))


def trigger_event(event: str, data: dict):
    """
    Trigger an event - notify all registered webhooks for this event.
    Failures are logged but don't raise.
    """

    _ensure_webhooks_table()
    if event not in SUPPORTED_EVENTS:
        log.warning("Triggered unsupported event: %s", event)
        return

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM webhooks WHERE event = ? AND is_active = 1",
            (event,),
        ).fetchall()

    if not rows:
        return

    payload = {
        "event": event,
        "data": data,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    for row in rows:
        _deliver(dict(row), payload)


def _deliver(webhook: dict, payload: dict, timeout: int = 10):
    """Deliver one webhook with retry."""

    body = json.dumps(payload, default=str).encode("utf-8")

    # HMAC signature
    secret = webhook.get("secret") or ""
    if secret:
        signature = hmac.new(
            secret.encode("utf-8"), body, hashlib.sha256
        ).hexdigest()
    else:
        signature = ""

    headers = {
        "Content-Type": "application/json",
        "X-JTech-Event": payload["event"],
        "X-JTech-Signature": f"sha256={signature}",
    }

    last_error = None
    response_code = None

    for attempt in range(3):
        try:
            response = requests.post(
                webhook["url"], data=body, headers=headers, timeout=timeout
            )
            response_code = response.status_code
            if 200 <= response_code < 300:
                log.info(
                    "Webhook %d delivered to %s (event=%s status=%d)",
                    webhook["id"], webhook["url"], payload["event"], response_code,
                )
                last_error = None
                break
            else:
                last_error = f"HTTP {response_code}: {response.text[:200]}"
        except requests.RequestException as exc:
            last_error = str(exc)
            log.warning(
                "Webhook %d attempt %d failed: %s",
                webhook["id"], attempt + 1, exc,
            )
        time.sleep(2 ** attempt)  # exponential backoff

    success = 1 if (response_code and 200 <= response_code < 300) else 0

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE webhooks
            SET last_triggered_at = CURRENT_TIMESTAMP,
                last_response_code = ?,
                last_error = ?
            WHERE id = ?
            """,
            (response_code, last_error, webhook["id"]),
        )
        conn.execute(
            """
            INSERT INTO webhook_deliveries
            (webhook_id, payload, signature, response_code, success)
            VALUES (?, ?, ?, ?, ?)
            """,
            (webhook["id"], body.decode("utf-8"), signature, response_code, success),
        )
