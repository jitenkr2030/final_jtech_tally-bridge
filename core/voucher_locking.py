"""
JTech Tally Bridge - Voucher locking

Allows locking vouchers so they cannot be modified or deleted.
Useful after voucher is approved or after period closing.

- Locked vouchers are skipped during re-imports (no overwrite)
- Locked vouchers cannot be deleted via API
- Lock state persists in DB

Tier: Pro
Feature flag: voucher_locking
"""

from datetime import datetime, timezone
from typing import List, Optional

from storage.database import get_connection, _column_exists
from config.logging_config import get_logger

log = get_logger(__name__)


def ensure_lock_column():
    """Add is_locked column to vouchers table if missing."""

    with get_connection() as conn:
        if not _column_exists(conn, "vouchers", "is_locked"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN is_locked INTEGER DEFAULT 0"
            )
            log.info("Added is_locked column to vouchers table")

        if not _column_exists(conn, "vouchers", "locked_at"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN locked_at TEXT"
            )

        if not _column_exists(conn, "vouchers", "locked_by"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN locked_by TEXT"
            )


def lock_voucher(voucher_id: int, locked_by: str = "cli") -> bool:
    """Lock a voucher. Returns True if locked, False if already locked."""

    ensure_lock_column()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT is_locked FROM vouchers WHERE id = ?",
            (voucher_id,),
        ).fetchone()

        if not existing:
            raise ValueError(f"Voucher {voucher_id} not found")

        if existing["is_locked"]:
            return False

        conn.execute(
            """
            UPDATE vouchers
            SET is_locked = 1, locked_at = ?, locked_by = ?
            WHERE id = ?
            """,
            (datetime.utcnow().isoformat(), locked_by, voucher_id),
        )

    log.info("Voucher %d locked by %s", voucher_id, locked_by)
    return True


def unlock_voucher(voucher_id: int) -> bool:
    """Unlock a voucher. Returns True if unlocked, False if was not locked."""

    ensure_lock_column()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT is_locked FROM vouchers WHERE id = ?",
            (voucher_id,),
        ).fetchone()

        if not existing:
            raise ValueError(f"Voucher {voucher_id} not found")

        if not existing["is_locked"]:
            return False

        conn.execute(
            """
            UPDATE vouchers
            SET is_locked = 0, locked_at = NULL, locked_by = NULL
            WHERE id = ?
            """,
            (voucher_id,),
        )

    log.info("Voucher %d unlocked", voucher_id)
    return True


def lock_vouchers_batch(voucher_ids: List[int], locked_by: str = "cli") -> dict:
    """Lock multiple vouchers at once."""

    results = {"locked": [], "already_locked": [], "errors": []}
    for vid in voucher_ids:
        try:
            if lock_voucher(vid, locked_by):
                results["locked"].append(vid)
            else:
                results["already_locked"].append(vid)
        except ValueError as exc:
            results["errors"].append({"voucher_id": vid, "error": str(exc)})
    return results


def is_voucher_locked(voucher_id: int) -> bool:
    """Check if a voucher is locked."""

    ensure_lock_column()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT is_locked FROM vouchers WHERE id = ?",
            (voucher_id,),
        ).fetchone()
    return bool(row and row["is_locked"])


def list_locked_vouchers(company_id: int = None):
    """List all locked vouchers."""

    ensure_lock_column()

    from core.company_context import get_current_company_id
    cid = company_id or get_current_company_id()

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, voucher_type, voucher_number, voucher_date, party,
                   amount, locked_at, locked_by
            FROM vouchers
            WHERE company_id = ? AND is_locked = 1
            ORDER BY locked_at DESC
            """,
            (cid,),
        ).fetchall()
    return [dict(r) for r in rows]


def lock_period(company_id: int, date_to: str, locked_by: str = "admin") -> dict:
    """
    Lock all vouchers up to (and including) date_to.
    Useful for period closing.

    Args:
        company_id: company ID
        date_to: YYYYMMDD string — lock all vouchers with voucher_date <= date_to
        locked_by: who triggered the lock

    Returns: count of newly locked vouchers
    """

    ensure_lock_column()

    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE vouchers
            SET is_locked = 1, locked_at = ?, locked_by = ?
            WHERE company_id = ?
              AND voucher_date <= ?
              AND (is_locked = 0 OR is_locked IS NULL)
            """,
            (datetime.utcnow().isoformat(), locked_by,
             company_id, date_to),
        )
        count = cur.rowcount

    log.info("Period lock: company=%s up to %s locked %d vouchers",
             company_id, date_to, count)
    return {"company_id": company_id, "locked_until": date_to,
            "vouchers_locked": count}
