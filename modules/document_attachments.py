"""
JTech Tally Bridge - Document attachment tracking

Lightweight in-memory registry of files attached to vouchers. Each
attachment record stores the file path, document type, an MD5 hash of the
file content (for change detection / duplicate detection), the file size,
plus audit metadata (who/when).

This module is intentionally storage-agnostic: callers can later persist
the registry to a DB table without changing the public API. For now all
state lives in the module-level `_attachments` dict with an auto-incrementing
counter for IDs.

Tier: Pro
Feature flag: document_attachments
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Allowed document types — kept constrained for reporting / filtering.
DOCUMENT_TYPES = {
    "invoice": "Sales/Purchase invoice",
    "bill": "Expense bill / utility bill",
    "receipt": "Payment receipt",
    "payment_proof": "Bank transfer / UPI screenshot",
    "contract": "Signed contract / agreement",
    "grn": "Goods Received Note",
    "delivery_note": "Delivery note / challan",
    "other": "Unclassified document",
}


# ----------------------------------------------------------------------------
# In-memory storage
# ----------------------------------------------------------------------------

_attachments: Dict[int, Dict[str, Any]] = {}
_next_id: int = 1


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _next_attachment_id() -> int:
    """Return the next sequential attachment ID."""

    global _next_id
    aid = _next_id
    _next_id += 1
    return aid


def _hash_file(file_path: str) -> str:
    """Compute the MD5 hash of a file (chunked read)."""

    try:
        h = hashlib.md5()  # nosec B324 — used for de-dup, not security
        with open(file_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()
    except (FileNotFoundError, PermissionError, OSError) as exc:
        log.warning("Failed to hash file %s: %s", file_path, exc)
        return ""


def _file_size(file_path: str) -> int:
    """Return file size in bytes (0 if missing)."""

    try:
        return os.path.getsize(file_path)
    except OSError:
        return 0


def _coerce_document_type(document_type: Optional[str]) -> str:
    """Normalise document_type; default to 'other' if unknown."""

    if not document_type:
        return "other"
    dt = document_type.strip().lower()
    if dt not in DOCUMENT_TYPES:
        log.info("Unknown document_type %r — recording as 'other'", document_type)
        return "other"
    return dt


def _build_record(voucher_id: str, file_path: str, document_type: str,
                  description: str, attached_by: Optional[str]) -> Dict[str, Any]:
    """Build the attachment record dict."""

    return {
        "id": _next_attachment_id(),
        "voucher_id": str(voucher_id) if voucher_id is not None else "",
        "file_path": str(file_path),
        "file_name": Path(file_path).name if file_path else "",
        "document_type": _coerce_document_type(document_type),
        "description": (description or "").strip(),
        "attached_at": datetime.utcnow().isoformat(timespec="seconds"),
        "attached_by": attached_by or "system",
        "file_size": _file_size(file_path),
        "file_hash": _hash_file(file_path),
    }


# ----------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------

@requires_feature("document_attachments")
def attach_document(voucher_id: str, file_path: str,
                    document_type: str = "invoice",
                    description: str = "",
                    attached_by: Optional[str] = None) -> Dict[str, Any]:
    """
    Register a new attachment against a voucher.

    Args:
        voucher_id: voucher identifier (string or int)
        file_path: absolute or relative path to the file
        document_type: one of DOCUMENT_TYPES (else 'other')
        description: human-readable note
        attached_by: username / system identifier

    Returns:
        The stored attachment record (with id, hash, size, timestamps).
    """

    if not voucher_id:
        raise ValueError("voucher_id is required")
    if not file_path:
        raise ValueError("file_path is required")

    record = _build_record(voucher_id, file_path, document_type, description, attached_by)
    _attachments[record["id"]] = record

    log.info(
        "Attachment registered: id=%s voucher=%s type=%s size=%s hash=%s",
        record["id"], record["voucher_id"], record["document_type"],
        record["file_size"], record["file_hash"][:8] if record["file_hash"] else "-",
    )
    return record


def list_attachments(voucher_id: str) -> List[Dict[str, Any]]:
    """List all attachments for a given voucher (oldest first)."""

    vid = str(voucher_id) if voucher_id is not None else ""
    out = [r for r in _attachments.values() if r["voucher_id"] == vid]
    out.sort(key=lambda r: r["attached_at"])
    return out


def get_attachment(attachment_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single attachment record by ID, or None if missing."""

    try:
        return _attachments.get(int(attachment_id))
    except (TypeError, ValueError):
        return None


def delete_attachment(attachment_id: int) -> bool:
    """
    Remove an attachment record (the underlying file is NOT deleted).

    Returns True if deleted, False if the ID was not found.
    """

    try:
        aid = int(attachment_id)
    except (TypeError, ValueError):
        return False

    if aid in _attachments:
        rec = _attachments.pop(aid)
        log.info(
            "Attachment deleted: id=%s voucher=%s file=%s",
            aid, rec.get("voucher_id"), rec.get("file_name"),
        )
        return True
    return False


def list_by_document_type(document_type: str) -> List[Dict[str, Any]]:
    """List all attachments matching a given document type."""

    dt = _coerce_document_type(document_type)
    out = [r for r in _attachments.values() if r["document_type"] == dt]
    out.sort(key=lambda r: r["attached_at"])
    return out


# ----------------------------------------------------------------------------
# Extra utilities
# ----------------------------------------------------------------------------

def list_all_attachments() -> List[Dict[str, Any]]:
    """Return every attachment record (sorted by id)."""

    return sorted(_attachments.values(), key=lambda r: r["id"])


def find_duplicate_files() -> Dict[str, List[Dict[str, Any]]]:
    """
    Group attachments by file_hash. Entries with >1 attachment indicate
    duplicate uploads (same content under different voucher/record).
    """

    by_hash: Dict[str, List[Dict[str, Any]]] = {}
    for record in _attachments.values():
        if not record["file_hash"]:
            continue
        by_hash.setdefault(record["file_hash"], []).append(record)
    return {h: recs for h, recs in by_hash.items() if len(recs) > 1}


def get_storage_summary() -> Dict[str, Any]:
    """Return a quick summary of the in-memory registry."""

    total_size = sum(r["file_size"] for r in _attachments.values())
    by_type: Dict[str, int] = {}
    for r in _attachments.values():
        by_type[r["document_type"]] = by_type.get(r["document_type"], 0) + 1
    return {
        "total_attachments": len(_attachments),
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / (1024 * 1024), 2),
        "by_document_type": by_type,
        "unique_vouchers": len({r["voucher_id"] for r in _attachments.values()}),
    }


def reset_for_tests() -> None:
    """Clear the in-memory registry. Intended for test isolation only."""

    global _next_id
    _attachments.clear()
    _next_id = 1
