"""
JTech Tally Bridge - Module-level user permissions

Per-user access control for individual modules.

Modules:
- sync (trigger syncs)
- vouchers (read vouchers)
- reports (run reports)
- exports (download Excel/PDF)
- imports (import data)
- license (manage license)
- webhooks (manage webhooks)
- audit_log (view audit log)
- settings (change settings)

Permission levels:
- none: no access
- view: read-only
- edit: read + write
- admin: full control

Permissions stored in `user_permissions` table.
On Pro tier, only 1 user (the owner) — all permissions granted.
On Business tier (up to 5 users), per-user permissions matter.
On Enterprise, full RBAC.

Tier: Pro (module_level_permissions feature)
"""

from datetime import datetime, timezone
from typing import Optional, List, Dict

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


MODULES = (
    "sync", "vouchers", "reports", "exports", "imports",
    "license", "webhooks", "audit_log", "settings",
    "companies", "masters",
)

LEVELS = ("none", "view", "edit", "admin")


def _ensure_permissions_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_permissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                module TEXT NOT NULL,
                level TEXT NOT NULL DEFAULT 'view',
                granted_by TEXT,
                granted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(username, module)
            )
        """)


def grant_permission(username: str, module: str, level: str,
                     granted_by: str = "admin"):
    """Grant a permission to a user for a module."""

    if module not in MODULES:
        raise ValueError(f"Unknown module '{module}'. Valid: {MODULES}")
    if level not in LEVELS:
        raise ValueError(f"Invalid level '{level}'. Valid: {LEVELS}")

    _ensure_permissions_table()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_permissions (username, module, level, granted_by)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(username, module) DO UPDATE SET
                level = excluded.level,
                granted_by = excluded.granted_by,
                granted_at = CURRENT_TIMESTAMP
            """,
            (username, module, level, granted_by),
        )

    log.info("Permission granted: %s -> %s (%s) by %s",
             username, module, level, granted_by)


def revoke_permission(username: str, module: str = None):
    """Revoke permissions. If module is None, revoke all for user."""

    _ensure_permissions_table()
    with get_connection() as conn:
        if module:
            conn.execute(
                "DELETE FROM user_permissions WHERE username = ? AND module = ?",
                (username, module),
            )
        else:
            conn.execute(
                "DELETE FROM user_permissions WHERE username = ?",
                (username,),
            )


def get_user_permissions(username: str) -> Dict[str, str]:
    """Get all permissions for a user. Returns {module: level} dict."""

    _ensure_permissions_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT module, level FROM user_permissions WHERE username = ?",
            (username,),
        ).fetchall()

    perms = {r["module"]: r["level"] for r in rows}
    # Default: full access if no entries (legacy / single-user mode)
    if not perms:
        perms = {m: "admin" for m in MODULES}
    return perms


def has_permission(username: str, module: str, required_level: str = "view") -> bool:
    """Check if user has required permission level for a module."""

    if module not in MODULES:
        return False

    perms = get_user_permissions(username)
    user_level = perms.get(module, "view")

    level_rank = {l: i for i, l in enumerate(LEVELS)}
    return level_rank.get(user_level, 0) >= level_rank.get(required_level, 0)


def list_users_with_permissions():
    """List all users who have explicit permissions set."""

    _ensure_permissions_table()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT username, module, level, granted_by, granted_at
            FROM user_permissions
            ORDER BY username, module
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_permission_matrix() -> Dict[str, Dict[str, str]]:
    """Return {username: {module: level}} for all users."""

    _ensure_permissions_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT username, module, level FROM user_permissions"
        ).fetchall()

    matrix = {}
    for r in rows:
        matrix.setdefault(r["username"], {})[r["module"]] = r["level"]
    return matrix


def grant_default_permissions(username: str, role: str = "viewer",
                              granted_by: str = "admin"):
    """
    Grant default permissions based on a role.

    Roles:
        admin:    admin on everything
        accountant: edit on sync/vouchers/reports/exports/imports/masters,
                    view on audit_log, none on license/settings/webhooks
        viewer:   view on everything except settings/license/webhooks (none)
        auditor:  view on everything
    """

    role_perms = {
        "admin": {m: "admin" for m in MODULES},
        "accountant": {
            "sync": "edit", "vouchers": "edit", "reports": "edit",
            "exports": "edit", "imports": "edit", "masters": "edit",
            "companies": "view", "audit_log": "view",
            "license": "none", "webhooks": "none", "settings": "view",
        },
        "viewer": {
            "sync": "none", "vouchers": "view", "reports": "view",
            "exports": "view", "imports": "none", "masters": "view",
            "companies": "view", "audit_log": "view",
            "license": "none", "webhooks": "none", "settings": "none",
        },
        "auditor": {m: "view" for m in MODULES},
    }

    if role not in role_perms:
        raise ValueError(
            f"Unknown role '{role}'. Valid: {list(role_perms.keys())}"
        )

    for module, level in role_perms[role].items():
        # Always insert (even "none") so the permission is explicit
        grant_permission(username, module, level, granted_by=granted_by)

    log.info("Default '%s' permissions granted to %s", role, username)
