"""
JTech Tally Bridge - Edit log (field-level)

Tracks field-level changes to vouchers and masters.

For each change, records:
- Entity type (voucher, ledger, stock_item, etc.)
- Entity ID
- Field name that changed
- Old value
- New value
- Timestamp
- User who made the change

This is more granular than the audit_trail module (which tracks
action-level events). Use both together for full audit trail.

Tier: Pro (edit_log_field_level feature)
"""

import functools
import json
from datetime import datetime, timezone
from typing import Optional, List

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def _ensure_edit_log_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS edit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                old_value TEXT,
                new_value TEXT,
                user TEXT,
                source TEXT DEFAULT 'cli'
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_edit_log_entity
            ON edit_log(entity_type, entity_id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_edit_log_timestamp
            ON edit_log(timestamp)
        """)


def log_field_change(entity_type: str, entity_id,
                     field_name: str, old_value, new_value,
                     user: str = None, source: str = "cli"):
    """Log a single field change."""

    _ensure_edit_log_table()

    # Skip if no actual change
    if old_value == new_value:
        return

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO edit_log
            (timestamp, entity_type, entity_id, field_name,
             old_value, new_value, user, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.utcnow().isoformat(),
                entity_type,
                str(entity_id),
                field_name,
                str(old_value) if old_value is not None else None,
                str(new_value) if new_value is not None else None,
                user,
                source,
            ),
        )


def log_changes(entity_type: str, entity_id,
                before: dict, after: dict,
                user: str = None, source: str = "cli") -> List[dict]:
    """
    Compare before/after dicts and log every changed field.

    Returns: list of changes logged
    """

    changes = []
    all_fields = set(before.keys()) | set(after.keys())

    for field in all_fields:
        old_val = before.get(field)
        new_val = after.get(field)

        if old_val != new_val:
            log_field_change(
                entity_type=entity_type,
                entity_id=entity_id,
                field_name=field,
                old_value=old_val,
                new_value=new_val,
                user=user,
                source=source,
            )
            changes.append({
                "field": field,
                "old": old_val,
                "new": new_val,
            })

    return changes


def get_entity_edit_history(entity_type: str, entity_id) -> List[dict]:
    """Get all field-level changes for an entity."""

    _ensure_edit_log_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM edit_log
            WHERE entity_type = ? AND entity_id = ?
            ORDER BY timestamp DESC
            """,
            (entity_type, str(entity_id)),
        ).fetchall()
    return [dict(r) for r in rows]


def get_field_change_history(entity_type: str = None,
                              field_name: str = None,
                              limit: int = 100) -> List[dict]:
    """Get recent field changes, optionally filtered."""

    _ensure_edit_log_table()

    sql = "SELECT * FROM edit_log WHERE 1=1"
    params = []
    if entity_type:
        sql += " AND entity_type = ?"
        params.append(entity_type)
    if field_name:
        sql += " AND field_name = ?"
        params.append(field_name)
    sql += " ORDER BY timestamp DESC LIMIT ?"
    params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def track_edits(entity_type: str, get_entity_fn=None):
    """
    Decorator: wrap a function that modifies an entity.

    The decorated function should accept an `entity_id` parameter.
    If `get_entity_fn` is provided, it's called before to capture
    the "before" state, and the function's return is the "after" state.

    Example:
        @track_edits("voucher", get_entity_fn=get_voucher)
        def update_voucher(voucher_id, **fields):
            ...
            return updated_voucher
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Try to find entity_id
            entity_id = kwargs.get("entity_id") or (
                args[0] if args else None
            )

            before = None
            if get_entity_fn and entity_id is not None:
                try:
                    before = get_entity_fn(entity_id)
                    if before and not isinstance(before, dict):
                        before = dict(before)
                except Exception as exc:
                    log.debug("Failed to get before state: %s", exc)

            result = func(*args, **kwargs)

            if before and result and isinstance(result, dict):
                after = result
                log_changes(
                    entity_type=entity_type,
                    entity_id=entity_id,
                    before=before,
                    after=after,
                    user=kwargs.get("user", "cli"),
                )

            return result
        return wrapper
    return decorator


def get_edit_summary(days: int = 30):
    """Summary of edits by entity_type + field_name in last N days."""

    _ensure_edit_log_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT entity_type, field_name, COUNT(*) AS change_count,
                   MIN(timestamp) AS first_change,
                   MAX(timestamp) AS last_change
            FROM edit_log
            WHERE timestamp >= datetime('now', ?)
            GROUP BY entity_type, field_name
            ORDER BY change_count DESC
            """,
            (f"-{days} days",),
        ).fetchall()
    return [dict(r) for r in rows]
