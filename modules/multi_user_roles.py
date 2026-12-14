"""
JTech Tally Bridge - Multi-user role management

Thin wrapper around Django's `auth.models.Group` + `Permission` system.

Designed to be importable without Django installed (all Django imports are
wrapped in try/except). When Django is available, the wrapper syncs the
in-memory role definitions to Django Groups; when not, the module
operates purely in-memory for testing.

Default role definitions:
  - admin:     ["all"]
  - accountant: ["vouchers_read", "vouchers_write",
                  "reports_read", "masters_read"]
  - approver:  ["vouchers_approve", "reports_read"]
  - viewer:    ["reports_read", "masters_read"]

Tier: Business / Enterprise (multi_user_5 / multi_user_unlimited)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Role catalogue
# ----------------------------------------------------------------------------

ROLE_DEFINITIONS: Dict[str, List[str]] = {
    "admin": ["all"],
    "accountant": [
        "vouchers_read", "vouchers_write",
        "reports_read", "masters_read",
    ],
    "approver": [
        "vouchers_approve", "reports_read",
    ],
    "viewer": [
        "reports_read", "masters_read",
    ],
}

WILDCARD_PERMISSION = "all"


# ----------------------------------------------------------------------------
# Django detection
# ----------------------------------------------------------------------------

try:
    from django.contrib.auth.models import Group, Permission, User  # type: ignore
    from django.contrib.contenttypes.models import ContentType  # type: ignore
    _DJANGO_AVAILABLE = True
except Exception:  # pragma: no cover - exercised when Django is absent
    _DJANGO_AVAILABLE = False
    Group = None  # type: ignore
    Permission = None  # type: ignore
    User = None  # type: ignore
    ContentType = None  # type: ignore


# Fallback in-memory store used when Django isn't available (for tests)
_role_store: Dict[str, Set[str]] = {}      # role_name → set of permissions
_user_roles: Dict[str, Set[str]] = {}      # username → set of role_names


# ----------------------------------------------------------------------------
# Initialisation
# ----------------------------------------------------------------------------

def _ensure_role_store() -> None:
    """Seed the in-memory role store from ROLE_DEFINITIONS (idempotent)."""

    for role, perms in ROLE_DEFINITIONS.items():
        _role_store.setdefault(role, set(perms))


def _ensure_django_roles() -> None:
    """Sync ROLE_DEFINITIONS into Django Groups (best effort)."""

    if not _DJANGO_AVAILABLE:
        return
    try:
        for role, perms in ROLE_DEFINITIONS.items():
            Group.objects.get_or_create(name=role)
        log.debug("Synced %d role groups to Django", len(ROLE_DEFINITIONS))
    except Exception as exc:  # pragma: no cover - DB not ready
        log.warning("Could not sync Django role groups: %s", exc)


_ensure_role_store()
_ensure_django_roles()


# ----------------------------------------------------------------------------
# Role CRUD
# ----------------------------------------------------------------------------

def create_role(group_name: str, permissions: List[str]) -> Dict[str, Any]:
    """
    Create a role (Django Group + associated permission list).

    Args:
        group_name: role name (becomes the Django Group name)
        permissions: list of permission code strings

    Returns:
        {"role": str, "permissions": [...], "django_group_id": int|None,
         "created": bool}
    """

    if not group_name:
        raise ValueError("group_name is required")

    perms = sorted({p for p in (permissions or []) if p})
    _role_store[group_name] = set(perms)
    django_group_id = None
    created = False

    if _DJANGO_AVAILABLE:
        try:
            grp, created = Group.objects.get_or_create(name=group_name)
            django_group_id = grp.id
        except Exception as exc:  # pragma: no cover - DB not ready
            log.warning("Django Group create failed for %r: %s", group_name, exc)

    log.info("Role created: %s (%d perms, django_id=%s)",
             group_name, len(perms), django_group_id)
    return {
        "role": group_name,
        "permissions": perms,
        "django_group_id": django_group_id,
        "created": created,
    }


def delete_role(group_name: str) -> bool:
    """Delete a role. Returns True if deleted, False if missing."""

    existed = _role_store.pop(group_name, None) is not None
    if _DJANGO_AVAILABLE:
        try:
            Group.objects.filter(name=group_name).delete()
        except Exception as exc:  # pragma: no cover
            log.warning("Django Group delete failed for %r: %s", group_name, exc)
    if existed:
        log.info("Role deleted: %s", group_name)
    return existed


def get_role_permissions(role_name: str) -> List[str]:
    """Return the permission list for a role (empty list if missing)."""

    return sorted(_role_store.get(role_name, set()))


def get_role_matrix() -> Dict[str, Any]:
    """
    Return the full role → permissions matrix.

    Returns:
        {"roles": {role_name: {"permissions": [...], "user_count": int}},
         "total_roles": int,
         "django_available": bool}
    """

    matrix: Dict[str, Any] = {}
    for role in sorted(_role_store.keys()):
        perms = sorted(_role_store[role])
        matrix[role] = {
            "permissions": perms,
            "user_count": get_users_in_role(role)["count"],
        }
    return {
        "roles": matrix,
        "total_roles": len(matrix),
        "django_available": _DJANGO_AVAILABLE,
    }


# ----------------------------------------------------------------------------
# User ↔ Role
# ----------------------------------------------------------------------------

@requires_feature("multi_user_5")
def assign_role(user: Any, role_name: str) -> Dict[str, Any]:
    """
    Assign a user to a role.

    Args:
        user: Django User instance OR a username string (for the
            in-memory fallback)
        role_name: must already exist in `ROLE_DEFINITIONS` (or via
            `create_role`)

    Returns:
        {"user": str, "role": str, "assigned": bool, "django_sync": bool}
    """

    if role_name not in _role_store:
        raise ValueError(
            f"Unknown role: {role_name!r}. Create it first via create_role()."
        )

    username = _username_of(user)
    _user_roles.setdefault(username, set()).add(role_name)

    django_sync = False
    if _DJANGO_AVAILABLE and user is not None and not isinstance(user, str):
        try:
            grp = Group.objects.get(name=role_name)
            user.groups.add(grp)
            django_sync = True
        except Exception as exc:  # pragma: no cover
            log.warning("Django group assign failed for %r → %s: %s",
                        username, role_name, exc)

    log.info("Role assigned: %s → %s", username, role_name)
    return {
        "user": username,
        "role": role_name,
        "assigned": True,
        "django_sync": django_sync,
    }


@requires_feature("multi_user_5")
def remove_role(user: Any, role_name: str) -> Dict[str, Any]:
    """Remove a role from a user. Returns the action summary."""

    username = _username_of(user)
    removed = False
    if username in _user_roles and role_name in _user_roles[username]:
        _user_roles[username].discard(role_name)
        removed = True

    django_sync = False
    if _DJANGO_AVAILABLE and user is not None and not isinstance(user, str):
        try:
            grp = Group.objects.filter(name=role_name).first()
            if grp:
                user.groups.remove(grp)
                django_sync = True
        except Exception as exc:  # pragma: no cover
            log.warning("Django group remove failed for %r → %s: %s",
                        username, role_name, exc)

    return {
        "user": username,
        "role": role_name,
        "removed": removed,
        "django_sync": django_sync,
    }


def get_user_roles(user: Any) -> Dict[str, Any]:
    """
    List all roles a user belongs to.

    Returns:
        {"user": str, "roles": [...], "count": int}
    """

    username = _username_of(user)
    roles = sorted(_user_roles.get(username, set()))

    if _DJANGO_AVAILABLE and user is not None and not isinstance(user, str):
        try:
            dj_roles = list(user.groups.values_list("name", flat=True))
            for r in dj_roles:
                if r not in roles:
                    roles.append(r)
            roles = sorted(set(roles))
        except Exception:  # pragma: no cover
            pass

    return {"user": username, "roles": roles, "count": len(roles)}


def get_users_in_role(role_name: str) -> Dict[str, Any]:
    """Return the usernames currently assigned to a role."""

    users: List[str] = []
    for username, roles in _user_roles.items():
        if role_name in roles:
            users.append(username)

    if _DJANGO_AVAILABLE:
        try:
            grp = Group.objects.filter(name=role_name).first()
            if grp:
                dj_users = list(grp.user_set.values_list("username", flat=True))
                for u in dj_users:
                    if u not in users:
                        users.append(u)
        except Exception:  # pragma: no cover
            pass

    return {"role": role_name, "users": sorted(set(users)), "count": len(users)}


# ----------------------------------------------------------------------------
# Permission checks
# ----------------------------------------------------------------------------

def check_permission(user: Any, permission: str) -> Dict[str, Any]:
    """
    Check whether the user has the given permission via any of their
    roles. The "all" wildcard permission grants everything.

    Returns:
        {"user": str, "permission": str, "granted": bool, "via_role": str|None}
    """

    username = _username_of(user)
    permission = (permission or "").strip()
    if not permission:
        return {"user": username, "permission": "",
                "granted": False, "via_role": None}

    user_roles = _user_roles.get(username, set())
    # Also pull from Django groups if available
    if _DJANGO_AVAILABLE and user is not None and not isinstance(user, str):
        try:
            for grp in user.groups.all():
                user_roles = user_roles | {grp.name}
        except Exception:  # pragma: no cover
            pass

    granted = False
    via_role = None
    for role in user_roles:
        role_perms = _role_store.get(role, set())
        if WILDCARD_PERMISSION in role_perms or permission in role_perms:
            granted = True
            via_role = role
            break

    return {
        "user": username,
        "permission": permission,
        "granted": granted,
        "via_role": via_role,
    }


def user_can(user: Any, permission: str) -> bool:
    """Convenience boolean wrapper around `check_permission`."""

    return check_permission(user, permission)["granted"]


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _username_of(user: Any) -> str:
    """Return a stable username string for either a Django User or a string."""

    if user is None:
        return ""
    if isinstance(user, str):
        return user
    # Django User-like
    for attr in ("username", "get_username"):
        try:
            val = getattr(user, attr)
            if callable(val):
                return val() or ""
            return val or ""
        except Exception:
            continue
    return str(user)


def is_django_available() -> bool:
    """Return True if Django's auth framework is importable."""

    return _DJANGO_AVAILABLE


def reset_for_tests() -> None:
    """Clear the in-memory fallback state (tests only)."""

    _role_store.clear()
    _user_roles.clear()
    _ensure_role_store()
