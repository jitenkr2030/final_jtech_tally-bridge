"""
Auto license generation + delivery on successful payment.

Flow:
1. Razorpay webhook -> payment.captured event
2. This module generates a license file (RSA-signed)
3. Saves license record to DB (customer_licenses table)
4. Emails license file + activation instructions to customer
5. Returns license_id for tracking

Database schema (created lazily on first call):
    customer_licenses (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        license_id      TEXT UNIQUE NOT NULL,
        customer_name   TEXT NOT NULL,
        customer_email  TEXT NOT NULL,
        customer_phone  TEXT,
        customer_company TEXT,
        tier            TEXT NOT NULL,
        amount_paid     INTEGER,         -- paise
        currency        TEXT DEFAULT 'INR',
        payment_id      TEXT,
        subscription_id TEXT,
        license_file_path TEXT,
        issued_at       TEXT NOT NULL,
        expiry_date     TEXT NOT NULL,
        status          TEXT DEFAULT 'active',  -- active|expiring|expired|revoked
        created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )

Indexes:
    idx_cl_email   ON customer_licenses(customer_email)
    idx_cl_sub_id  ON customer_licenses(subscription_id)
    idx_cl_status  ON customer_licenses(status)
"""

import json
import os
import smtplib
import tempfile
from datetime import datetime, timedelta, timezone
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from config.settings import BASE_DIR
from storage.database import get_connection
from core.tier_config import LICENSE_DURATION_DAYS, LICENSE_GRACE_PERIOD_DAYS

log = get_logger(__name__)

LICENSE_DURATION_DAYS_DEFAULT = LICENSE_DURATION_DAYS  # 365
GRACE_PERIOD_DAYS = LICENSE_GRACE_PERIOD_DAYS          # 7

# Where generated license files live before being emailed
LICENSE_OUTPUT_DIR = BASE_DIR / "data" / "customer_licenses"

# Schema bootstrap (idempotent)
_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customer_licenses (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    license_id       TEXT UNIQUE NOT NULL,
    customer_name    TEXT NOT NULL,
    customer_email   TEXT NOT NULL,
    customer_phone   TEXT,
    customer_company TEXT,
    tier             TEXT NOT NULL,
    amount_paid      INTEGER,
    currency         TEXT DEFAULT 'INR',
    payment_id       TEXT,
    subscription_id  TEXT,
    license_file_path TEXT,
    issued_at        TEXT NOT NULL,
    expiry_date      TEXT NOT NULL,
    status           TEXT DEFAULT 'active',
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_cl_email   ON customer_licenses(customer_email);
CREATE INDEX IF NOT EXISTS idx_cl_sub_id  ON customer_licenses(subscription_id);
CREATE INDEX IF NOT EXISTS idx_cl_status  ON customer_licenses(status);
"""


def _ensure_schema():
    """Create the customer_licenses table if it doesn't exist."""
    with get_connection() as conn:
        conn.executescript(_SCHEMA_SQL)


def _slugify(text: str) -> str:
    import re
    s = re.sub(r"[^A-Za-z0-9]+", "_", text or "").strip("_")
    return s or "customer"


# ---------------------------------------------------------------------------
# License generation
# ---------------------------------------------------------------------------

def generate_customer_license(
    customer_name: str,
    customer_email: str,
    tier: str,
    duration_days: int = LICENSE_DURATION_DAYS_DEFAULT,
    customer_phone: Optional[str] = None,
    customer_company: Optional[str] = None,
    amount_paid: Optional[int] = None,
    payment_id: Optional[str] = None,
    subscription_id: Optional[str] = None,
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Generate a signed license file for a customer.

    Uses the existing scripts/issue_license.issue_license() helper
    which signs with the project's RSA private key.

    Returns:
        dict with keys: license_id, license_file_path, license_content,
                        expiry_date, issued_at, tier, customer_email
    """
    log.info(
        "Generating license: name=%s email=%s tier=%s duration=%dd",
        customer_name, customer_email, tier, duration_days,
    )

    # Defer import so a missing cryptography lib doesn't crash module import
    from scripts.issue_license import issue_license as _issue

    output_dir = output_dir or LICENSE_OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    # Try production key first; fall back to test key if prod key missing
    # (this should never happen in a live webhook handler, but it
    # makes local development painless).
    use_test_key = not (BASE_DIR / "keys" / "private_key.pem").exists()
    if use_test_key:
        log.warning(
            "Production private key not found at keys/private_key.pem. "
            "Falling back to TEST key. Generated license will only "
            "verify on a development install."
        )

    now = datetime.now(timezone.utc)
    expiry = now + timedelta(days=duration_days)

    try:
        license_path = _issue(
            customer_name=customer_name,
            customer_email=customer_email,
            tier=tier,
            duration_days=duration_days,
            use_test_key=use_test_key,
            output_dir=output_dir,
        )
    except Exception as exc:
        log.exception("issue_license failed: %s", exc)
        raise

    # Parse the license_id from the written file
    license_content = license_path.read_text(encoding="utf-8")
    payload = json.loads(license_content)
    license_id = payload["license_id"]

    log.info(
        "License generated: id=%s file=%s expires=%s",
        license_id, license_path, expiry.isoformat(),
    )

    return {
        "license_id": license_id,
        "license_file_path": str(license_path),
        "license_content": license_content,
        "expiry_date": expiry.isoformat(),
        "issued_at": now.isoformat(),
        "tier": tier,
        "customer_email": customer_email,
        "customer_name": customer_name,
    }


# ---------------------------------------------------------------------------
# DB persistence
# ---------------------------------------------------------------------------

def save_license_record(
    customer_email: str,
    tier: str,
    license_id: str,
    expiry_date: str,
    amount_paid: Optional[int] = None,
    payment_id: Optional[str] = None,
    subscription_id: Optional[str] = None,
    customer_name: Optional[str] = None,
    customer_phone: Optional[str] = None,
    customer_company: Optional[str] = None,
    license_file_path: Optional[str] = None,
    currency: str = "INR",
    status: str = "active",
) -> int:
    """Save license record to DB for tracking. Returns the row id."""
    _ensure_schema()
    issued_at = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO customer_licenses
                (license_id, customer_name, customer_email, customer_phone,
                 customer_company, tier, amount_paid, currency, payment_id,
                 subscription_id, license_file_path, issued_at, expiry_date,
                 status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                license_id, customer_name, customer_email, customer_phone,
                customer_company, tier, amount_paid, currency, payment_id,
                subscription_id, license_file_path, issued_at, expiry_date,
                status,
            ),
        )
        row_id = cur.lastrowid

    log.info(
        "License record saved id=%d license_id=%s email=%s",
        row_id, license_id, customer_email,
    )
    return row_id


def get_customer_license(customer_email: str) -> Optional[Dict[str, Any]]:
    """Look up a customer's most recent active license by email."""
    _ensure_schema()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM customer_licenses
            WHERE customer_email = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (customer_email,),
        ).fetchone()
    return dict(row) if row else None


def list_customer_licenses(customer_email: Optional[str] = None,
                           limit: int = 50) -> List[Dict[str, Any]]:
    """List customer licenses, optionally filtered by email."""
    _ensure_schema()
    with get_connection() as conn:
        if customer_email:
            rows = conn.execute(
                """
                SELECT * FROM customer_licenses
                WHERE customer_email = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (customer_email, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM customer_licenses
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [dict(r) for r in rows]


def renew_license(customer_email: str, days: int = 31) -> Optional[Dict[str, Any]]:
    """Extend the customer's active license by `days` days (recurring charge)."""
    _ensure_schema()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM customer_licenses
            WHERE customer_email = ? AND status IN ('active', 'expiring')
            ORDER BY created_at DESC LIMIT 1
            """,
            (customer_email,),
        ).fetchone()
        if not row:
            log.warning("renew_license: no active license for %s", customer_email)
            return None
        try:
            current_expiry = datetime.fromisoformat(row["expiry_date"])
        except ValueError:
            current_expiry = datetime.now(timezone.utc)
        new_expiry = current_expiry + timedelta(days=days)
        conn.execute(
            """
            UPDATE customer_licenses
            SET expiry_date = ?, status = 'active', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (new_expiry.isoformat(), row["id"]),
        )
    log.info(
        "License renewed for %s: extended to %s (+%dd)",
        customer_email, new_expiry.isoformat(), days,
    )
    return {"license_id": row["license_id"],
            "new_expiry": new_expiry.isoformat()}


def mark_license_expiring(customer_email: str) -> int:
    """Mark all active licenses for a customer as 'expiring' (cancelled sub)."""
    _ensure_schema()
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE customer_licenses
            SET status = 'expiring', updated_at = CURRENT_TIMESTAMP
            WHERE customer_email = ? AND status = 'active'
            """,
            (customer_email,),
        )
        return cur.rowcount


def deactivate_customer_license(customer_email: str) -> int:
    """Mark all licenses for a customer as 'expired' (subscription expired)."""
    _ensure_schema()
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE customer_licenses
            SET status = 'expired', updated_at = CURRENT_TIMESTAMP
            WHERE customer_email = ?
            """,
            (customer_email,),
        )
        return cur.rowcount


# ---------------------------------------------------------------------------
# Email delivery
# ---------------------------------------------------------------------------

_EMAIL_ACTIVATION_TEMPLATE = """\
Hello {customer_name},

Thank you for subscribing to JTech Tally Bridge - {tier_name} plan!

Your license file is attached to this email. To activate:

  1. Save the attached .lic file to your computer
  2. Open a terminal in your JTech Tally Bridge install
  3. Run:  python main.py activate-license /path/to/{filename}
  4. Or via the dashboard: License > Upload License File

License details:
  License ID : {license_id}
  Tier       : {tier_name}
  Issued     : {issued_at}
  Expires    : {expiry_date}
  Duration   : {duration_days} days (+ {grace_days}-day grace period)

Need help? Reply to this email or visit:
  https://jtech-tally-bridge.example.com/docs/activation

To manage your subscription (upgrade / cancel):
  https://jtech-tally-bridge.example.com/pricing/

- JTech Tally Bridge Team
"""


def email_license_to_customer(
    customer_email: str,
    license_file_path: str,
    tier: str,
    expiry_date: str,
    customer_name: Optional[str] = None,
    license_id: Optional[str] = None,
    issued_at: Optional[str] = None,
    duration_days: int = LICENSE_DURATION_DAYS_DEFAULT,
) -> Dict[str, Any]:
    """
    Email the license file with activation instructions.

    Uses SMTP env vars (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
    SMTP_FROM). If SMTP is not configured, the email is written to a
    local .eml file as a fallback (useful in dev) and the path is
    returned in the result.
    """
    log.info("Emailing license to %s", customer_email)

    tier_name = tier.title()
    fname = Path(license_file_path).name
    customer_name = customer_name or customer_email.split("@")[0]
    issued_at = issued_at or datetime.now(timezone.utc).isoformat()

    body = _EMAIL_ACTIVATION_TEMPLATE.format(
        customer_name=customer_name,
        tier_name=tier_name,
        filename=fname,
        license_id=license_id or "(see attached license file)",
        issued_at=issued_at,
        expiry_date=expiry_date,
        duration_days=duration_days,
        grace_days=GRACE_PERIOD_DAYS,
    )

    msg = MIMEMultipart()
    msg["Subject"] = f"Your JTech Tally Bridge {tier_name} License"
    msg["From"] = os.environ.get("SMTP_FROM", "billing@jtech-tally-bridge.example.com")
    msg["To"] = customer_email
    msg.attach(MIMEText(body, "plain", "utf-8"))

    # Attach license file
    try:
        with open(license_file_path, "rb") as fh:
            part = MIMEApplication(fh.read(), _subtype="json")
            part.add_header(
                "Content-Disposition",
                "attachment",
                filename=fname,
            )
            msg.attach(part)
    except OSError as exc:
        log.error("Failed to attach license file %s: %s", license_file_path, exc)

    smtp_host = os.environ.get("SMTP_HOST")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER")
    smtp_password = os.environ.get("SMTP_PASSWORD")

    if smtp_host and smtp_user and smtp_password:
        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
                server.starttls()
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
            log.info("License email sent to %s via SMTP", customer_email)
            return {"sent": True, "method": "smtp", "to": customer_email}
        except Exception as exc:
            log.error("SMTP send failed: %s — writing .eml fallback", exc)

    # Fallback: write .eml file (dev / not-configured)
    fallback_dir = LICENSE_OUTPUT_DIR / "emails"
    fallback_dir.mkdir(parents=True, exist_ok=True)
    fallback_path = fallback_dir / f"{_slugify(customer_email)}_{int(datetime.now().timestamp())}.eml"
    fallback_path.write_bytes(msg.as_bytes())
    log.info(
        "SMTP not configured; license email written to %s", fallback_path
    )
    return {
        "sent": False,
        "method": "eml_fallback",
        "to": customer_email,
        "fallback_path": str(fallback_path),
    }


# ---------------------------------------------------------------------------
# End-to-end helper (used by CLI / tests)
# ---------------------------------------------------------------------------

def generate_and_deliver(
    customer_name: str,
    customer_email: str,
    tier: str,
    duration_days: int = LICENSE_DURATION_DAYS_DEFAULT,
    customer_phone: Optional[str] = None,
    customer_company: Optional[str] = None,
    amount_paid: Optional[int] = None,
    payment_id: Optional[str] = None,
    subscription_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    One-shot helper: generate license, save record, email customer.

    Returns the combined result of all three steps.
    """
    license_result = generate_customer_license(
        customer_name=customer_name,
        customer_email=customer_email,
        tier=tier,
        duration_days=duration_days,
        customer_phone=customer_phone,
        customer_company=customer_company,
    )

    record_id = save_license_record(
        customer_email=customer_email,
        tier=tier,
        license_id=license_result["license_id"],
        expiry_date=license_result["expiry_date"],
        amount_paid=amount_paid,
        payment_id=payment_id,
        subscription_id=subscription_id,
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_company=customer_company,
        license_file_path=license_result["license_file_path"],
    )

    email_result = email_license_to_customer(
        customer_email=customer_email,
        license_file_path=license_result["license_file_path"],
        tier=tier,
        expiry_date=license_result["expiry_date"],
        customer_name=customer_name,
        license_id=license_result["license_id"],
        issued_at=license_result["issued_at"],
        duration_days=duration_days,
    )

    return {
        "license_id": license_result["license_id"],
        "license_file_path": license_result["license_file_path"],
        "expiry_date": license_result["expiry_date"],
        "issued_at": license_result["issued_at"],
        "record_id": record_id,
        "email": email_result,
    }
