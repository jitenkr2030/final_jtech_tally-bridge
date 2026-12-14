"""
JTech Tally Bridge - License loading and verification

License file format:
    JSON payload + RSA-SHA256 signature, base64-encoded.

Verification chain:
    1. Parse JSON payload
    2. Verify signature against embedded public key(s)
    3. Check expiry (with 7-day grace period)
    4. Cache result in DB so we don't re-verify on every call

Multiple public keys are supported so we can ship a test keypair
alongside the production keypair without compromising security.
"""

import base64
import json
import hashlib
import platform
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.exceptions import InvalidSignature

from config.settings import BASE_DIR
from config.logging_config import get_logger
from core.exceptions import (
    LicenseError,
    LicenseInvalidError,
    LicenseExpiredError,
)
from core.tier_config import (
    TIER_ORDER,
    LICENSE_DURATION_DAYS,
    LICENSE_GRACE_PERIOD_DAYS,
    TRIAL_DURATION_DAYS,
    features_for_tier,
)

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Public key loading
# ----------------------------------------------------------------------------

_PROD_PUBLIC_KEY_PATH = BASE_DIR / "keys" / "public_key.pem"
_TEST_PUBLIC_KEY_PATH = BASE_DIR / "tests" / "fixtures" / "test_public_key.pem"

_public_keys = []


def _load_public_keys():
    """Load all trusted public keys once at module import."""

    global _public_keys
    if _public_keys:
        return _public_keys

    for path in (_PROD_PUBLIC_KEY_PATH, _TEST_PUBLIC_KEY_PATH):
        if path.exists():
            try:
                pem = path.read_bytes()
                key = serialization.load_pem_public_key(pem)
                _public_keys.append(key)
                log.debug("Loaded public key: %s", path)
            except Exception as exc:
                log.warning("Failed to load public key %s: %s", path, exc)

    if not _public_keys:
        log.warning(
            "No public keys found. License verification will fail. "
            "Run: python scripts/generate_keypair.py"
        )

    return _public_keys


def _verify_signature(payload_bytes: bytes, signature_b64: str) -> bool:
    """Verify the signature against any of the trusted public keys."""

    keys = _load_public_keys()
    if not keys:
        return False

    try:
        signature = base64.b64decode(signature_b64)
    except Exception:
        return False

    for key in keys:
        try:
            key.verify(
                signature,
                payload_bytes,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            return True
        except InvalidSignature:
            continue
        except Exception as exc:
            log.debug("Signature verify error with one key: %s", exc)
            continue

    return False


# ----------------------------------------------------------------------------
# License payload schema
# ----------------------------------------------------------------------------

REQUIRED_FIELDS = (
    "version",
    "tier",
    "customer_name",
    "customer_email",
    "license_id",
    "issued_at",
    "expiry",
    "signature",
)


def parse_license_payload(payload: dict):
    """Validate that the payload has all required fields."""

    missing = [f for f in REQUIRED_FIELDS if f not in payload]
    if missing:
        raise LicenseInvalidError(
            f"License payload missing fields: {missing}"
        )

    return {
        "version": int(payload["version"]),
        "tier": str(payload["tier"]).lower(),
        "customer_name": str(payload["customer_name"]),
        "customer_email": str(payload["customer_email"]),
        "license_id": str(payload["license_id"]),
        "issued_at": str(payload["issued_at"]),
        "expiry": str(payload["expiry"]),
        "max_companies": int(payload.get("max_companies", 1)),
        "max_users": int(payload.get("max_users", 1)),
        "features": list(payload.get("features", [])),
        "signature": str(payload["signature"]),
        "trial": bool(payload.get("trial", False)),
    }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(s: str) -> datetime:
    """Parse ISO datetime, tolerant of trailing 'Z'."""

    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError as exc:
        raise LicenseInvalidError(f"Invalid datetime: {s}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ----------------------------------------------------------------------------
# License object
# ----------------------------------------------------------------------------

class License:
    """A parsed and verified license."""

    def __init__(self, payload: dict, raw_payload_bytes: bytes):
        self._payload = payload
        self._raw = raw_payload_bytes

    @property
    def tier(self) -> str:
        return self._payload["tier"]

    @property
    def customer_name(self) -> str:
        return self._payload["customer_name"]

    @property
    def customer_email(self) -> str:
        return self._payload["customer_email"]

    @property
    def license_id(self) -> str:
        return self._payload["license_id"]

    @property
    def issued_at(self) -> datetime:
        return _parse_iso(self._payload["issued_at"])

    @property
    def expiry(self) -> datetime:
        return _parse_iso(self._payload["expiry"])

    @property
    def max_companies(self):
        return self._payload["max_companies"]

    @property
    def max_users(self):
        return self._payload["max_users"]

    @property
    def is_trial(self) -> bool:
        return self._payload.get("trial", False)

    @property
    def features(self):
        return set(self._payload.get("features", []))

    def is_expired(self) -> bool:
        """True if past expiry + grace period."""

        now = datetime.now(timezone.utc)
        grace_end = self.expiry + timedelta(days=LICENSE_GRACE_PERIOD_DAYS)
        return now > grace_end

    def is_in_grace_period(self) -> bool:
        """True if past expiry but within grace period."""

        now = datetime.now(timezone.utc)
        return self.expiry < now <= (
            self.expiry + timedelta(days=LICENSE_GRACE_PERIOD_DAYS)
        )

    def days_until_expiry(self) -> int:
        now = datetime.now(timezone.utc)
        delta = self.expiry - now
        return max(0, delta.days)

    def to_dict(self) -> dict:
        return dict(self._payload)


# ----------------------------------------------------------------------------
# License file loading
# ----------------------------------------------------------------------------

def load_license_from_file(path) -> License:
    """Load, parse, and verify a license file."""

    path = Path(path)
    if not path.exists():
        raise LicenseError(f"License file not found: {path}")

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise LicenseError(f"Cannot read license file: {exc}") from exc

    return load_license_from_bytes(raw_bytes)


def load_license_from_bytes(raw_bytes: bytes) -> License:
    """Parse and verify a license from raw bytes."""

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LicenseInvalidError(f"License file is not valid JSON: {exc}") from exc

    # Separate payload (without signature) for signature verification
    signature = payload.get("signature")
    if not signature:
        raise LicenseInvalidError("License payload missing signature")

    payload_for_verification = {k: v for k, v in payload.items() if k != "signature"}
    payload_bytes = json.dumps(
        payload_for_verification, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")

    if not _verify_signature(payload_bytes, signature):
        raise LicenseInvalidError(
            "License signature verification failed. "
            "File may be tampered or signed with an untrusted key."
        )

    parsed = parse_license_payload(payload)
    return License(parsed, payload_bytes)


# ----------------------------------------------------------------------------
# Active license management (cached in DB)
# ----------------------------------------------------------------------------

_cache = {
    "license": None,        # License object or None
    "loaded": False,        # have we attempted to load?
}


def get_active_license() -> Optional[License]:
    """
    Return the currently active license, or None if no license is
    active (free tier).

    The result is cached in memory after the first call. To force
    a reload (e.g. after activation), call `reload_license()`.
    """

    if _cache["loaded"]:
        return _cache["license"]

    from storage.license_state import load_cached_license_payload

    payload = load_cached_license_payload()
    if payload:
        try:
            raw_bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
            license_obj = load_license_from_bytes(raw_bytes)
            if license_obj.is_expired():
                log.warning(
                    "License %s expired beyond grace period. "
                    "Reverting to free tier.",
                    license_obj.license_id,
                )
                _cache["license"] = None
            else:
                _cache["license"] = license_obj
                if license_obj.is_in_grace_period():
                    log.warning(
                        "License %s in grace period. Expires in %d days.",
                        license_obj.license_id,
                        license_obj.days_until_expiry(),
                    )
        except LicenseError as exc:
            log.error("Cached license invalid: %s. Reverting to free tier.", exc)
            _cache["license"] = None

    _cache["loaded"] = True
    return _cache["license"]


def reload_license():
    """Force re-reading the cached license from DB on next access."""

    _cache["loaded"] = False
    _cache["license"] = None


def activate_license(path) -> License:
    """Activate a license file. Stores it in DB and reloads cache."""

    license_obj = load_license_from_file(path)

    if license_obj.is_expired():
        raise LicenseExpiredError(
            f"License expired on {license_obj.expiry.isoformat()} "
            f"(beyond {LICENSE_GRACE_PERIOD_DAYS}-day grace period)."
        )

    from storage.license_state import store_license_payload

    store_license_payload(license_obj.to_dict())

    reload_license()
    log.info(
        "License activated: id=%s tier=%s customer=%s expires=%s",
        license_obj.license_id,
        license_obj.tier,
        license_obj.customer_name,
        license_obj.expiry.isoformat(),
    )
    return license_obj


def deactivate_license():
    """Remove the active license, reverting to free tier."""

    from storage.license_state import clear_license_payload
    clear_license_payload()
    reload_license()
    log.info("License deactivated. Reverted to free tier.")


# ----------------------------------------------------------------------------
# Current tier resolution
# ----------------------------------------------------------------------------

def get_current_tier() -> str:
    """
    Resolve the effective tier.

    Priority:
      1. Active paid license (pro/business/enterprise)
      2. Active trial (trial tier = Pro features)
      3. Free
    """

    license_obj = get_active_license()
    if license_obj:
        return license_obj.tier

    # Check trial
    from storage.license_state import get_trial_started_at
    trial_started = get_trial_started_at()
    if trial_started:
        try:
            started = _parse_iso(trial_started)
        except LicenseInvalidError:
            return "free"

        now = datetime.now(timezone.utc)
        trial_end = started + timedelta(days=TRIAL_DURATION_DAYS)
        if now < trial_end:
            return "trial"

    return "free"


def get_current_features():
    """Return the set of features enabled for the current tier."""

    tier = get_current_tier()
    base = features_for_tier(tier)

    # If a license has explicit features list, intersect
    license_obj = get_active_license()
    if license_obj and license_obj.features:
        # License features always wins (allows custom feature grants)
        return base | license_obj.features

    return base
