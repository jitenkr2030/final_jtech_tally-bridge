"""
JTech Tally Bridge - Two-factor authentication (TOTP)

Time-based One-Time Password (TOTP, RFC 6238) implementation backed by
`pyotp` for token generation/verification. Stores TOTP secrets and backup
codes in-memory keyed by user identifier. Designed to be importable
without Django installed (Django imports wrapped in try/except).

Functions:
  * `is_2fa_enabled(user)`       — does the user have a TOTP device?
  * `setup_2fa(user)`            — generate secret + QR URI + backup codes
  * `verify_2fa(user, token)`    — verify a 6-digit TOTP
  * `disable_2fa(user)`          — remove the TOTP device
  * `generate_backup_codes(user)`— 10 random 8-digit codes
  * `verify_backup_code(user, code)`— check + invalidate a backup code

Tier: Enterprise
Feature flag: 2fa
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Optional dependencies
# ----------------------------------------------------------------------------

try:
    import pyotp  # type: ignore
    _PYOTP_AVAILABLE = True
except Exception:  # pragma: no cover
    _PYOTP_AVAILABLE = False
    pyotp = None  # type: ignore

try:
    from django.contrib.auth import get_user_model  # type: ignore
    _DJANGO_AVAILABLE = True
except Exception:  # pragma: no cover
    _DJANGO_AVAILABLE = False
    get_user_model = None  # type: ignore


# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------

TOTP_ISSUER = "JTech Tally Bridge"
DEFAULT_BACKUP_CODE_COUNT = 10
BACKUP_CODE_LENGTH = 8       # numeric digits
OTP_DIGITS = 6
OTP_INTERVAL = 30            # seconds


# ----------------------------------------------------------------------------
# In-memory device + backup store
# ----------------------------------------------------------------------------

# username → {secret, backup_codes (set), enabled_at, last_used}
_totp_devices: Dict[str, Dict[str, Any]] = {}


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _username_of(user: Any) -> str:
    if user is None:
        return ""
    if isinstance(user, str):
        return user
    for attr in ("username", "get_username"):
        try:
            val = getattr(user, attr)
            return (val() if callable(val) else val) or ""
        except Exception:
            continue
    return str(user)


def _generate_secret() -> str:
    """Generate a base32 TOTP secret."""

    if _PYOTP_AVAILABLE:
        return pyotp.random_base32()
    # Fallback: 20 random bytes → base32 (manual)
    raw = os.urandom(20)
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    bits = 0
    value = 0
    out = []
    for b in raw:
        value = (value << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            out.append(chars[(value >> bits) & 0x1F])
    return "".join(out)


def _generate_backup_codes(count: int = DEFAULT_BACKUP_CODE_COUNT) -> List[str]:
    """Generate `count` random 8-digit numeric codes."""

    return [secrets.randbelow(10 ** BACKUP_CODE_LENGTH)
            .__format__(f"0{BACKUP_CODE_LENGTH}d")
            for _ in range(count)]


def _manual_totp(secret: str, timestamp: Optional[int] = None) -> str:
    """
    RFC 6238 TOTP computation fallback used when `pyotp` is not installed.
    Returns the 6-digit code.
    """

    if timestamp is None:
        timestamp = int(time.time())
    counter = timestamp // OTP_INTERVAL

    # Decode base32 secret
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    bits = 0
    value = 0
    key_bytes = bytearray()
    for ch in secret.upper():
        if ch == "=":
            break
        idx = chars.find(ch)
        if idx < 0:
            continue
        value = (value << 5) | idx
        bits += 5
        if bits >= 8:
            bits -= 8
            key_bytes.append((value >> bits) & 0xFF)
    key = bytes(key_bytes)

    # Pack counter as 8-byte big-endian
    msg = counter.to_bytes(8, "big")
    h = hmac.new(key, msg, hashlib.sha1).digest()
    offset = h[-1] & 0x0F
    binary = ((h[offset] & 0x7F) << 24
              | (h[offset + 1] & 0xFF) << 16
              | (h[offset + 2] & 0xFF) << 8
              | (h[offset + 3] & 0xFF))
    return f"{binary % (10 ** OTP_DIGITS):0{OTP_DIGITS}d}"


def _verify_totp(secret: str, token: str, window: int = 1) -> bool:
    """Verify a TOTP token, allowing ±`window` intervals of drift."""

    if not token or not secret:
        return False
    token = str(token).strip()
    now = int(time.time())
    for offset in range(-window, window + 1):
        ts = now + offset * OTP_INTERVAL
        expected = (_pyotp_compute(secret, ts) if _PYOTP_AVAILABLE
                    else _manual_totp(secret, ts))
        if hmac.compare_digest(expected, token):
            return True
    return False


def _pyotp_compute(secret: str, timestamp: int) -> str:
    """Compute a TOTP via pyotp (helper kept separate for clarity)."""

    totp = pyotp.TOTP(secret, digits=OTP_DIGITS, interval=OTP_INTERVAL)
    return totp.at(timestamp)


# ----------------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------------

def is_2fa_enabled(user: Any) -> Dict[str, Any]:
    """
    Check if the user has a TOTP device configured.

    Returns:
        {"user": str, "enabled": bool, "enabled_at": str|None,
         "backup_codes_remaining": int}
    """

    username = _username_of(user)
    device = _totp_devices.get(username)
    if not device:
        return {"user": username, "enabled": False,
                "enabled_at": None, "backup_codes_remaining": 0}
    return {
        "user": username,
        "enabled": True,
        "enabled_at": device.get("enabled_at"),
        "backup_codes_remaining": len(device.get("backup_codes", set())),
    }


@requires_feature("2fa")
def setup_2fa(user: Any) -> Dict[str, Any]:
    """
    Generate a new TOTP secret + QR URI + backup codes for the user.
    Stores the device record (enabled = True).

    Returns:
        {"user": str, "secret": str, "qr_uri": str,
         "backup_codes": [...], "issuer": str, "digits": int,
         "interval": int}
    """

    username = _username_of(user)
    if not username:
        raise ValueError("Could not resolve username from user object")

    secret = _generate_secret()
    backup_codes = _generate_backup_codes()

    if _PYOTP_AVAILABLE:
        totp = pyotp.TOTP(secret, digits=OTP_DIGITS, interval=OTP_INTERVAL)
        provisioning_uri = totp.provisioning_uri(name=username, issuer_name=TOTP_ISSUER)
    else:
        # Construct otpauth:// URI manually
        provisioning_uri = (
            f"otpauth://totp/{TOTP_ISSUER}:{username}?"
            f"secret={secret}&issuer={TOTP_ISSUER}"
            f"&digits={OTP_DIGITS}&period={OTP_INTERVAL}"
        )

    _totp_devices[username] = {
        "secret": secret,
        "backup_codes": set(backup_codes),
        "enabled_at": int(time.time()),
        "last_used": None,
    }

    log.info("2FA setup: user=%s (pyotp=%s)", username, _PYOTP_AVAILABLE)
    return {
        "user": username,
        "secret": secret,
        "qr_uri": provisioning_uri,
        "backup_codes": backup_codes,
        "issuer": TOTP_ISSUER,
        "digits": OTP_DIGITS,
        "interval": OTP_INTERVAL,
        "note": "Store the secret safely. Show backup codes to the user ONCE.",
    }


@requires_feature("2fa")
def verify_2fa(user: Any, token: str) -> Dict[str, Any]:
    """
    Verify a TOTP token for the user.

    Returns:
        {"user": str, "verified": bool, "reason": str}
    """

    username = _username_of(user)
    device = _totp_devices.get(username)
    if not device:
        return {"user": username, "verified": False,
                "reason": "2fa_not_enabled"}

    token_str = str(token or "").strip()
    ok = _verify_totp(device["secret"], token_str)
    if ok:
        device["last_used"] = int(time.time())
        return {"user": username, "verified": True, "reason": "ok"}

    return {"user": username, "verified": False, "reason": "invalid_token"}


@requires_feature("2fa")
def disable_2fa(user: Any) -> Dict[str, Any]:
    """Remove the user's TOTP device + backup codes."""

    username = _username_of(user)
    removed = _totp_devices.pop(username, None)
    if not removed:
        return {"user": username, "disabled": False, "reason": "not_enabled"}
    log.info("2FA disabled for user=%s", username)
    return {"user": username, "disabled": True, "reason": "removed"}


def generate_backup_codes(user: Any,
                           count: int = DEFAULT_BACKUP_CODE_COUNT) -> Dict[str, Any]:
    """
    Generate (and replace) backup codes for the user.

    Returns:
        {"user": str, "backup_codes": [...], "count": int,
         "replaced": bool}
    """

    username = _username_of(user)
    new_codes = _generate_backup_codes(count)
    device = _totp_devices.get(username)
    replaced = False
    if device is None:
        # Create a stub device with just backup codes (no secret)
        _totp_devices[username] = {
            "secret": "",
            "backup_codes": set(new_codes),
            "enabled_at": None,
            "last_used": None,
        }
    else:
        device["backup_codes"] = set(new_codes)
        replaced = True

    return {
        "user": username,
        "backup_codes": new_codes,
        "count": len(new_codes),
        "replaced": replaced,
    }


def verify_backup_code(user: Any, code: str) -> Dict[str, Any]:
    """
    Verify a backup code and invalidate it (single-use).

    Returns:
        {"user": str, "verified": bool, "remaining": int, "reason": str}
    """

    username = _username_of(user)
    device = _totp_devices.get(username)
    if not device:
        return {"user": username, "verified": False,
                "remaining": 0, "reason": "2fa_not_enabled"}

    raw = str(code or "").strip()
    backup = device.get("backup_codes", set())
    if raw in backup:
        backup.discard(raw)
        log.info("Backup code used: user=%s remaining=%d", username, len(backup))
        return {"user": username, "verified": True,
                "remaining": len(backup), "reason": "ok"}

    return {"user": username, "verified": False,
            "remaining": len(backup), "reason": "invalid_code"}


# ----------------------------------------------------------------------------
# Misc helpers
# ----------------------------------------------------------------------------

def current_token(user: Any) -> Optional[str]:
    """
    Return the current TOTP token for the user (for testing/demo only).
    Returns None if the user has no device.
    """

    username = _username_of(user)
    device = _totp_devices.get(username)
    if not device or not device.get("secret"):
        return None
    if _PYOTP_AVAILABLE:
        return pyotp.TOTP(device["secret"],
                          digits=OTP_DIGITS,
                          interval=OTP_INTERVAL).now()
    return _manual_totp(device["secret"])


def is_pyotp_available() -> bool:
    """True if `pyotp` library is installed."""

    return _PYOTP_AVAILABLE


def is_django_available() -> bool:
    """True if Django's auth framework is importable."""

    return _DJANGO_AVAILABLE


def reset_for_tests() -> None:
    """Clear the in-memory device store (tests only)."""

    _totp_devices.clear()
