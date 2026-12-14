"""
Multi-tenant context management for JTech Tally Bridge.

In single-tenant (current default): ``tenant_id`` always = 1.
In multi-tenant (SaaS, ``JTECH_MULTI_TENANT=true``):
``tenant_id`` comes from the JWT claim, Django session, or is set
explicitly by a background job.

Usage
-----
Single-tenant mode (default, no code change required)::

    from core.tenant_context import get_current_tenant_id
    tenant = get_current_tenant_id()    # -> 1

Multi-tenant mode (SaaS)::

    from core.tenant_context import (
        set_tenant_context, tenant_scope, get_current_tenant_id,
    )

    # In a Django request handler — TenantMiddleware sets this once
    # per request from the JWT ``t`` claim.
    set_tenant_context(42)
    sync_vouchers()   # every DB query sees tenant_id = 42

    # In a background job — wrap the whole job in tenant_scope:
    with tenant_scope(tenant_id=42):
        sync_vouchers()

Design
------
- Thread-local storage so the context survives deep call stacks
  (e.g. ``crm-sync`` → ``ZohoCRMClient`` → ``build_sales_voucher`` →
  ``save_license_record``) without threading ``tenant_id`` through
  every signature.
- ``tenant_scope`` is a context manager that ALWAYS restores the
  previous value in ``finally`` — safe for thread pool reuse.
- ``DEFAULT_TENANT_ID = 1`` is reserved for the single-tenant default
  tenant created by ``storage/database.py``.
- The module is import-safe: no DB calls at import time, no env var
  reads beyond ``JTECH_MULTI_TENANT``.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager
from typing import Generator, Optional

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Reserved tenant ID for single-tenant mode + the default tenant row
#: seeded by ``storage/database.py`` (``INSERT OR IGNORE INTO tenants
#: (id, name, plan) VALUES (1, 'Default Tenant', 'enterprise')``).
DEFAULT_TENANT_ID: int = 1

#: Env var name that flips the app into multi-tenant (SaaS) mode.
#: In multi-tenant mode, ``require_tenant()`` raises if no tenant is
#: set — useful for catching request-handler bugs that forget to
#: install TenantMiddleware.
_ENV_FLAG: str = "JTECH_MULTI_TENANT"

# ---------------------------------------------------------------------------
# Thread-local storage
# ---------------------------------------------------------------------------

_thread_local = threading.local()


# ---------------------------------------------------------------------------
# Read / write the current tenant
# ---------------------------------------------------------------------------


def get_current_tenant_id() -> int:
    """Return the current thread's tenant ID.

    Always returns an ``int >= 1``.

    - In single-tenant mode: always returns ``DEFAULT_TENANT_ID`` (1).
    - In multi-tenant mode: returns the value set by
      ``set_tenant_context()`` (called from TenantMiddleware or
      ``tenant_scope``). Falls back to ``DEFAULT_TENANT_ID`` if unset
      — this is a safety net, not a license to skip the middleware.
      Use ``require_tenant()`` in SaaS mode if you want to fail loud.
    """
    tenant_id = getattr(_thread_local, "tenant_id", None)
    if tenant_id is None or tenant_id < 1:
        return DEFAULT_TENANT_ID
    return int(tenant_id)


def set_tenant_context(tenant_id: int) -> None:
    """Set the current thread's tenant ID.

    Args:
        tenant_id: positive integer matching ``tenants.id``.

    Raises:
        ValueError: if ``tenant_id`` is not a positive int.
    """
    if not isinstance(tenant_id, int) or tenant_id < 1:
        raise ValueError(
            f"tenant_id must be a positive int, got {tenant_id!r}"
        )
    _thread_local.tenant_id = tenant_id


def clear_tenant_context() -> None:
    """Reset the current thread's tenant ID to the default.

    Useful in middleware ``__call__`` after the response is built so
    the thread pool doesn't leak tenant scope to the next request.
    """
    _thread_local.tenant_id = DEFAULT_TENANT_ID


# ---------------------------------------------------------------------------
# Context manager + decorator
# ---------------------------------------------------------------------------


@contextmanager
def tenant_scope(tenant_id: int) -> Generator[int, None, None]:
    """Temporarily set the tenant scope for the duration of the block.

    Restores the previous tenant ID on exit (even on exception).

    Example::

        with tenant_scope(42):
            sync_vouchers()   # queries see tenant_id = 42
        # outside the block, the previous tenant is restored

    Args:
        tenant_id: positive int, the tenant to scope to.

    Yields:
        The tenant_id that is now active (for assertion / logging).
    """
    if not isinstance(tenant_id, int) or tenant_id < 1:
        raise ValueError(
            f"tenant_id must be a positive int, got {tenant_id!r}"
        )
    previous = get_current_tenant_id()
    set_tenant_context(tenant_id)
    log.debug("tenant_scope: %d -> %d", previous, tenant_id)
    try:
        yield tenant_id
    finally:
        set_tenant_context(previous)
        log.debug("tenant_scope: restored -> %d", previous)


def with_tenant(tenant_id: int):
    """Decorator equivalent of ``tenant_scope``.

    Useful for wrapping background-job functions::

        @with_tenant(42)
        def nightly_sync():
            ...
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            with tenant_scope(tenant_id):
                return func(*args, **kwargs)
        wrapper.__name__ = getattr(func, "__name__", "wrapper")
        wrapper.__doc__ = getattr(func, "__doc__", None)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Mode detection
# ---------------------------------------------------------------------------


def is_multi_tenant() -> bool:
    """Return True if the app is running in multi-tenant (SaaS) mode.

    Driven by the ``JTECH_MULTI_TENANT`` env var. Any of
    ``true``/``1``/``yes``/``on`` (case-insensitive) enables it.

    In single-tenant mode (default), the entire tenant layer is a
    no-op: every query is tagged ``tenant_id = 1`` and there is no
    middleware.
    """
    raw = os.environ.get(_ENV_FLAG, "false")
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def require_tenant() -> int:
    """Return the current tenant ID, raising if unset in multi-tenant mode.

    In single-tenant mode: returns ``DEFAULT_TENANT_ID`` (1).
    In multi-tenant mode: raises ``RuntimeError`` if
    ``set_tenant_context()`` was never called on this thread.

    Use this at the top of any request handler or background job in
    SaaS mode to catch missing-middleware bugs early.
    """
    if not is_multi_tenant():
        return DEFAULT_TENANT_ID
    tenant_id = getattr(_thread_local, "tenant_id", None)
    if tenant_id is None:
        raise RuntimeError(
            "Multi-tenant mode is on (JTECH_MULTI_TENANT=true) but no "
            "tenant context is set on this thread. Did TenantMiddleware "
            "run? Or wrap your background job in `with tenant_scope(id):`."
        )
    if tenant_id < 1:
        raise RuntimeError(
            f"Invalid tenant_id on thread-local: {tenant_id}"
        )
    return int(tenant_id)


# ---------------------------------------------------------------------------
# Convenience: tenant info lookup (lazy — only when called)
# ---------------------------------------------------------------------------


def get_current_tenant_info() -> dict:
    """Return a small dict describing the current tenant.

    Looks up the ``tenants`` row for the current ``tenant_id``.
    Returns a minimal dict (with ``exists=False``) if the table or row
    is missing — useful in tests where the DB may not be initialized.

    This is the only function in this module that touches the DB, and
    it does so lazily so importing ``tenant_context`` is side-effect
    free.
    """
    tenant_id = get_current_tenant_id()
    try:
        # Import lazily so this module is safe to import from anywhere
        # (storage.database imports config.settings, which loads .env).
        from storage.database import get_connection
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id, name, plan, status FROM tenants WHERE id = ?",
                (tenant_id,),
            ).fetchone()
    except Exception as exc:  # pragma: no cover - defensive
        log.debug("tenant lookup failed: %s", exc)
        return {
            "id": tenant_id,
            "exists": False,
            "name": None,
            "plan": None,
            "status": None,
            "multi_tenant": is_multi_tenant(),
        }
    if row is None:
        return {
            "id": tenant_id,
            "exists": False,
            "name": None,
            "plan": None,
            "status": None,
            "multi_tenant": is_multi_tenant(),
        }
    return {
        "id": row["id"],
        "exists": True,
        "name": row["name"],
        "plan": row["plan"],
        "status": row["status"],
        "multi_tenant": is_multi_tenant(),
    }


# ---------------------------------------------------------------------------
# Django middleware (SaaS only)
# ---------------------------------------------------------------------------


class TenantMiddleware:
    """Django middleware that sets the tenant context per request.

    Add to ``MIDDLEWARE`` in ``web/settings.py`` ONLY when
    ``JTECH_MULTI_TENANT=true``. In single-tenant mode this middleware
    is a no-op (returns the response unchanged) so it's safe to leave
    installed but inactive.

    Order matters: install AFTER ``AuthenticationMiddleware`` so
    ``request.user`` is populated, BEFORE any view middleware that
    touches the DB.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not is_multi_tenant():
            # Single-tenant mode — no tenant context to set.
            return self.get_response(request)

        tenant_id = self._extract_tenant_id(request)
        previous = get_current_tenant_id()
        set_tenant_context(tenant_id)
        try:
            response = self.get_response(request)
        finally:
            # ALWAYS reset — thread pool reuse must not leak tenant scope.
            set_tenant_context(previous)
        return response

    @staticmethod
    def _extract_tenant_id(request) -> int:
        """Pull tenant_id from (in priority order):
        1. ``request.user.tenant_id`` (set by custom auth backend from JWT)
        2. ``request.session['tenant_id']`` (session-based auth)
        3. ``DEFAULT_TENANT_ID`` (anonymous / public endpoints)
        """
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "tenant_id", None):
            try:
                return int(user.tenant_id)
            except (TypeError, ValueError):
                pass
        session = getattr(request, "session", None)
        if session is not None:
            tid = session.get("tenant_id")
            if tid is not None:
                try:
                    return int(tid)
                except (TypeError, ValueError):
                    pass
        return DEFAULT_TENANT_ID


__all__ = [
    "DEFAULT_TENANT_ID",
    "get_current_tenant_id",
    "set_tenant_context",
    "clear_tenant_context",
    "tenant_scope",
    "with_tenant",
    "is_multi_tenant",
    "require_tenant",
    "get_current_tenant_info",
    "TenantMiddleware",
]
