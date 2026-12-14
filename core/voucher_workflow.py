"""
JTech Tally Bridge - Voucher approval workflow

Implements draft → pending → approved → posted lifecycle.

States:
- draft:    created but not yet submitted for approval
- pending:  submitted, awaiting approval
- approved: approved by authorized user, ready to post
- posted:   final, immutable (treated as confirmed)
- rejected: rejected by approver

Uses the `approval_status` column on vouchers table.
Locked vouchers (voucher_locking) cannot change state.

Tier: Pro (voucher_approval_workflow feature)
"""

from datetime import datetime, timezone
from typing import Optional, List

from storage.database import get_connection, _column_exists
from config.logging_config import get_logger
from services.audit_trail import log_action

log = get_logger(__name__)


VALID_STATES = ("draft", "pending", "approved", "posted", "rejected")


def ensure_approval_columns():
    """Add approval_status, approved_by, approved_at columns to vouchers."""

    with get_connection() as conn:
        if not _column_exists(conn, "vouchers", "approval_status"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN approval_status "
                "TEXT DEFAULT 'posted'"
            )
            log.info("Added approval_status column to vouchers")

        if not _column_exists(conn, "vouchers", "approved_by"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN approved_by TEXT"
            )

        if not _column_exists(conn, "vouchers", "approved_at"):
            conn.execute(
                "ALTER TABLE vouchers ADD COLUMN approved_at TEXT"
            )


def get_voucher_status(voucher_id: int) -> str:
    """Get current approval status of a voucher."""

    ensure_approval_columns()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT approval_status FROM vouchers WHERE id = ?",
            (voucher_id,),
        ).fetchone()
    return row["approval_status"] if row else None


def set_voucher_status(voucher_id: int, new_status: str,
                       user: str = "cli",
                       note: str = None) -> dict:
    """
    Transition a voucher to a new approval status.

    Valid transitions:
      draft → pending (submit for approval)
      pending → approved (approver approves)
      pending → rejected (approver rejects)
      approved → posted (final posting)
      rejected → draft (resubmit)
      draft → posted (skip approval - direct post)

    Returns: {"voucher_id": int, "old_status": str, "new_status": str,
              "transitioned": bool, "error": str?}
    """

    if new_status not in VALID_STATES:
        raise ValueError(
            f"Invalid status '{new_status}'. Valid: {VALID_STATES}"
        )

    ensure_approval_columns()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT approval_status, is_locked FROM vouchers WHERE id = ?",
            (voucher_id,),
        ).fetchone()

        if not row:
            raise ValueError(f"Voucher {voucher_id} not found")

        old_status = row["approval_status"] or "posted"
        is_locked = bool(row["is_locked"]) if "is_locked" in row.keys() else False

        # Locked vouchers can't change state
        if is_locked and new_status != old_status:
            return {
                "voucher_id": voucher_id,
                "old_status": old_status,
                "new_status": old_status,
                "transitioned": False,
                "error": "Voucher is locked. Unlock first.",
            }

        # Validate transition
        valid_transitions = {
            "draft": {"pending", "posted"},
            "pending": {"approved", "rejected"},
            "approved": {"posted"},
            "rejected": {"draft"},
            "posted": set(),  # posted is final
        }

        if old_status == new_status:
            return {
                "voucher_id": voucher_id,
                "old_status": old_status,
                "new_status": new_status,
                "transitioned": False,
                "error": f"Already in '{new_status}' state",
            }

        if new_status not in valid_transitions.get(old_status, set()):
            return {
                "voucher_id": voucher_id,
                "old_status": old_status,
                "new_status": old_status,
                "transitioned": False,
                "error": (
                    f"Invalid transition: {old_status} → {new_status}. "
                    f"Allowed from '{old_status}': "
                    f"{valid_transitions.get(old_status, set())}"
                ),
            }

        # Perform transition
        update_fields = ["approval_status = ?"]
        params = [new_status]

        if new_status == "approved":
            update_fields.append("approved_by = ?")
            update_fields.append("approved_at = ?")
            params.extend([user, datetime.utcnow().isoformat()])
        elif new_status in ("draft", "pending"):
            update_fields.append("approved_by = NULL")
            update_fields.append("approved_at = NULL")

        params.append(voucher_id)

        conn.execute(
            f"UPDATE vouchers SET {', '.join(update_fields)} WHERE id = ?",
            params,
        )

    # Audit log
    log_action(
        action=f"voucher.approval.{new_status}",
        entity_type="voucher",
        entity_id=str(voucher_id),
        before={"status": old_status},
        after={"status": new_status, "user": user, "note": note},
        user=user,
    )

    log.info("Voucher %s transitioned: %s → %s by %s",
             voucher_id, old_status, new_status, user)

    return {
        "voucher_id": voucher_id,
        "old_status": old_status,
        "new_status": new_status,
        "transitioned": True,
        "approved_by": user if new_status == "approved" else None,
    }


def list_vouchers_by_status(status: str = None, limit: int = 100):
    """List vouchers by approval status."""

    ensure_approval_columns()
    from core.company_context import get_current_company_id
    cid = get_current_company_id()

    if status:
        sql = """
            SELECT id, voucher_type, voucher_number, voucher_date, party,
                   amount, approval_status, approved_by, approved_at, is_locked
            FROM vouchers
            WHERE company_id = ? AND approval_status = ?
            ORDER BY voucher_date DESC, id DESC
            LIMIT ?
        """
        params = [cid, status, limit]
    else:
        sql = """
            SELECT id, voucher_type, voucher_number, voucher_date, party,
                   amount, approval_status, approved_by, approved_at, is_locked
            FROM vouchers
            WHERE company_id = ?
            ORDER BY voucher_date DESC, id DESC
            LIMIT ?
        """
        params = [cid, limit]

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_pending_approvals():
    """Get all vouchers awaiting approval."""

    return list_vouchers_by_status(status="pending", limit=500)


def bulk_approve(voucher_ids: List[int], user: str = "cli") -> dict:
    """Approve multiple vouchers at once."""

    results = {"approved": [], "failed": []}
    for vid in voucher_ids:
        result = set_voucher_status(vid, "approved", user=user)
        if result["transitioned"]:
            results["approved"].append(vid)
        else:
            results["failed"].append({
                "voucher_id": vid,
                "error": result.get("error"),
            })
    return results


def get_workflow_summary():
    """Get summary counts by status."""

    ensure_approval_columns()
    from core.company_context import get_current_company_id
    cid = get_current_company_id()

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT approval_status, COUNT(*) AS count,
                   SUM(ABS(amount)) AS total_value
            FROM vouchers
            WHERE company_id = ?
            GROUP BY approval_status
            """,
            (cid,),
        ).fetchall()

    return {
        "company_id": cid,
        "by_status": {r["approval_status"]: {
            "count": r["count"],
            "total_value": round(r["total_value"] or 0, 2),
        } for r in rows},
    }
