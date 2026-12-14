"""
JTech Tally Bridge - License state persistence

Stores the active license payload and trial state in the
license_cache table.

Keys used:
    license_payload       - JSON of the active license (full payload
                            including signature)
    trial_started_at      - ISO timestamp when 14-day trial was started
    machine_fingerprint   - hash of machine characteristics (locked
                            one trial per installation)
"""

import json
import hashlib
import platform
import uuid
from datetime import datetime, timezone
from typing import Optional

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Generic key-value access
# ----------------------------------------------------------------------------

def _get(key: str) -> Optional[str]:
    # Ensure license_cache table exists
    from storage.database import initialize_database
    initialize_database()

    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM license_cache WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else None


def _set(key: str, value: str):
    # Ensure license_cache table exists
    from storage.database import initialize_database
    initialize_database()

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO license_cache (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )


def _delete(key: str):
    # Ensure license_cache table exists
    from storage.database import initialize_database
    initialize_database()

    with get_connection() as conn:
        conn.execute("DELETE FROM license_cache WHERE key = ?", (key,))


# ----------------------------------------------------------------------------
# License payload
# ----------------------------------------------------------------------------

def store_license_payload(payload: dict):
    _set("license_payload", json.dumps(payload))


def load_cached_license_payload() -> Optional[dict]:
    raw = _get("license_payload")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        log.warning("Cached license payload corrupt: %s", exc)
        return None


def clear_license_payload():
    _delete("license_payload")


# ----------------------------------------------------------------------------
# Trial state
# ----------------------------------------------------------------------------

def get_machine_fingerprint() -> str:
    """
    Compute a stable hash identifying this installation. Used to
    prevent trial re-use after expiry.

    Combines:
      - platform node (hostname)
      - platform processor
      - platform machine architecture
      - SQLite DB file path (different DB = different fingerprint)
    """

    cached = _get("machine_fingerprint")
    if cached:
        return cached

    from config.settings import DATABASE_PATH
    parts = [
        platform.node(),
        platform.processor() or "unknown-cpu",
        platform.machine(),
        str(DATABASE_PATH.resolve()),
    ]
    raw = "|".join(parts).encode("utf-8")
    fingerprint = hashlib.sha256(raw).hexdigest()[:32]

    _set("machine_fingerprint", fingerprint)
    return fingerprint


def get_trial_started_at() -> Optional[str]:
    """Return ISO timestamp when trial was started, or None."""

    return _get("trial_started_at")


def start_trial() -> str:
    """
    Mark trial as started now. Returns the ISO timestamp.

    Raises if trial was already started on this installation.
    """

    if get_trial_started_at():
        from core.exceptions import TrialAlreadyUsedError
        raise TrialAlreadyUsedError(
            "Trial has already been started on this installation. "
            "Each installation gets one 14-day trial only."
        )

    ts = datetime.now(timezone.utc).isoformat()
    _set("trial_started_at", ts)
    log.info("Trial started at %s (machine=%s)", ts, get_machine_fingerprint())
    return ts


def clear_trial():
    """Remove trial state. Used by deactivate-license."""

    _delete("trial_started_at")


# ----------------------------------------------------------------------------
# Status summary
# ----------------------------------------------------------------------------

def get_state_summary() -> dict:
    """Return a summary of license + trial state for display."""

    payload = load_cached_license_payload()
    trial_started = get_trial_started_at()

    return {
        "has_license": payload is not None,
        "license_payload": payload,
        "trial_started_at": trial_started,
        "machine_fingerprint": get_machine_fingerprint(),
    }
