"""
JTech Tally Bridge - Audit trail

Records every significant operation in an immutable audit_log table:
- sync.triggered
- voucher.imported
- voucher.deleted
- license.activated
- license.deactivated
- report.generated
- config.changed

Entries include: timestamp, user, action, entity_type, entity_id,
before/after JSON, IP address.

Use the `@audit` decorator to wrap functions that should be logged.

Tier: Enterprise
Feature flag: audit_trail
"""

import functools
import json
from datetime import datetime, timezone
from typing import Optional

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def _ensure_audit_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                user TEXT,
                action TEXT NOT NULL,
                entity_type TEXT,
                entity_id TEXT,
                before_json TEXT,
                after_json TEXT,
                ip_address TEXT,
                user_agent TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_timestamp
            ON audit_log(timestamp)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_action
            ON audit_log(action)
        """)


def log_action(
    action: str,
    entity_type: str = None,
    entity_id: str = None,
    before: dict = None,
    after: dict = None,
    user: str = None,
    ip_address: str = None,
    user_agent: str = None,
):
    """Write a single audit log entry."""

    _ensure_audit_table()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO audit_log
            (timestamp, user, action, entity_type, entity_id,
             before_json, after_json, ip_address, user_agent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                user,
                action,
                entity_type,
                str(entity_id) if entity_id is not None else None,
                json.dumps(before, default=str) if before else None,
                json.dumps(after, default=str) if after else None,
                ip_address,
                user_agent,
            ),
        )


def audit(action: str, entity_type: str = None):
    """
    Decorator: wrap a function and log its invocation.

    Example:
        @audit(action="sync.triggered", entity_type="sync_run")
        def sync_masters(...):
            ...
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Capture "before" state if needed
            before = kwargs.get("before_state")

            result = func(*args, **kwargs)

            # Extract entity_id from result if it's a dict
            entity_id = None
            after = None
            if isinstance(result, dict):
                entity_id = result.get("id") or result.get("license_id")
                after = {k: v for k, v in result.items()
                         if not isinstance(v, (list, dict))}

            log_action(
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                before=before,
                after=after,
            )
            return result
        return wrapper
    return decorator


def list_audit_entries(
    action: str = None,
    entity_type: str = None,
    user: str = None,
    limit: int = 100,
    offset: int = 0,
):
    """Query audit log with optional filters."""

    _ensure_audit_table()
    sql = "SELECT * FROM audit_log WHERE 1=1"
    params = []
    if action:
        sql += " AND action = ?"
        params.append(action)
    if entity_type:
        sql += " AND entity_type = ?"
        params.append(entity_type)
    if user:
        sql += " AND user = ?"
        params.append(user)
    sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def audit_summary(days: int = 30):
    """Return summary counts by action for last N days."""

    _ensure_audit_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT action, COUNT(*) as count
            FROM audit_log
            WHERE timestamp >= datetime('now', ?)
            GROUP BY action
            ORDER BY count DESC
            """,
            (f"-{days} days",),
        ).fetchall()
    return [dict(r) for r in rows]
