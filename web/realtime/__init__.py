"""
JTech Tally Bridge - Real-time sync via polling

Provides real-time updates to the dashboard without requiring
WebSocket infrastructure. Uses a lightweight polling mechanism
that the frontend can call every 5 seconds.

For true WebSocket support (requires Django Channels + Redis):
1. pip install channels channels-redis
2. Add 'channels' to INSTALLED_APPS
3. Configure ASGI application
4. Create consumer class

This module provides a polling-based alternative that works
with standard Django (no extra infrastructure needed).

Tier: Enterprise (realtime_sync)
"""

import json
from datetime import datetime, timedelta
from typing import Dict, Optional

from storage.database import get_connection
from storage.sync_runs import list_sync_runs
from core.company_context import get_current_company, get_current_company_id
from core.feature_flags import current_tier
from config.logging_config import get_logger

log = get_logger(__name__)


# In-memory event store (for polling)
# In production, use Redis for this
_events = []
_MAX_EVENTS = 100


def emit_event(event_type: str, data: Dict, company_id: int = None):
    """
    Emit a real-time event.

    Called by sync operations, voucher writes, etc.
    Frontend polls /api/realtime/events/ to receive these.
    """

    event = {
        "type": event_type,
        "data": data,
        "company_id": company_id,
        "timestamp": datetime.utcnow().isoformat(),
    }

    _events.insert(0, event)
    if len(_events) > _MAX_EVENTS:
        _events.pop()

    log.debug("Event emitted: %s", event_type)


def get_events(since: str = None, limit: int = 20) -> Dict:
    """
    Get recent events for polling.

    Args:
        since: ISO timestamp — only return events after this
        limit: max events to return

    Returns:
        {
            "events": [...],
            "latest_timestamp": str,
            "has_new": bool,
        }
    """

    company_id = None
    try:
        company_id = get_current_company_id()
    except Exception:
        pass

    filtered = []
    for event in _events:
        # Filter by company
        if company_id and event.get("company_id") and event["company_id"] != company_id:
            continue

        # Filter by timestamp
        if since and event["timestamp"] <= since:
            continue

        filtered.append(event)
        if len(filtered) >= limit:
            break

    return {
        "events": filtered,
        "latest_timestamp": filtered[0]["timestamp"] if filtered else since,
        "has_new": len(filtered) > 0,
        "poll_interval_seconds": 5,
    }


def get_live_status() -> Dict:
    """
    Get current live status for dashboard polling.

    Frontend calls this every 5 seconds to update:
    - Sync status (running/idle)
    - Voucher count (live)
    - Last sync timestamp
    - Pending alerts
    """

    company = None
    try:
        company = get_current_company()
    except Exception:
        pass

    if not company:
        return {"status": "no_company"}

    company_id = company["id"]

    # Get current counts
    with get_connection() as conn:
        voucher_count = conn.execute(
            "SELECT COUNT(*) FROM vouchers WHERE company_id = ?",
            (company_id,),
        ).fetchone()[0]

        ledger_count = conn.execute(
            "SELECT COUNT(*) FROM ledgers WHERE company_id = ?",
            (company_id,),
        ).fetchone()[0]

        # Recent sync runs
        recent_sync = conn.execute(
            """SELECT status, sync_type, reader_name, started_at,
                      completed_at, records_read
               FROM sync_runs
               WHERE company_id = ?
               ORDER BY started_at DESC LIMIT 3""",
            (company_id,),
        ).fetchall()

        # Pending approvals
        pending_count = 0
        try:
            from core.voucher_workflow import get_pending_approvals
            pending_count = len(get_pending_approvals())
        except Exception:
            pass

    # Check if sync is running
    is_syncing = any(r["status"] == "running" for r in recent_sync)

    return {
        "company_id": company_id,
        "company_name": company["name"],
        "timestamp": datetime.utcnow().isoformat(),
        "is_syncing": is_syncing,
        "voucher_count": voucher_count,
        "ledger_count": ledger_count,
        "pending_approvals": pending_count,
        "tier": current_tier(),
        "last_sync": {
            "status": recent_sync[0]["status"] if recent_sync else None,
            "type": recent_sync[0]["sync_type"] if recent_sync else None,
            "completed_at": recent_sync[0]["completed_at"] if recent_sync else None,
            "records_read": recent_sync[0]["records_read"] if recent_sync else 0,
        } if recent_sync else None,
        "poll_interval_seconds": 5,
    }
