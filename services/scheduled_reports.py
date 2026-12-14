"""
JTech Tally Bridge - Scheduled email reports

Schedules report generation + email delivery on a cron-like basis.

Tier: Pro
"""

import json
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime, date
from pathlib import Path
from typing import List

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def _ensure_scheduled_reports_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_type TEXT NOT NULL,
                params_json TEXT,
                cron_schedule TEXT NOT NULL,
                recipients TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_run_at TEXT,
                last_run_status TEXT
            )
        """)


def schedule_report(report_type: str, params: dict, cron: str,
                    recipients: List[str]) -> int:
    """Schedule a recurring report email."""

    _ensure_scheduled_reports_table()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO scheduled_reports
            (report_type, params_json, cron_schedule, recipients)
            VALUES (?, ?, ?, ?)
            """,
            (report_type, json.dumps(params), cron, ",".join(recipients)),
        )
        return cur.lastrowid


def list_scheduled_reports():
    _ensure_scheduled_reports_table()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM scheduled_reports WHERE is_active = 1"
        ).fetchall()
    return [dict(r) for r in rows]


def run_due_reports():
    """Run all scheduled reports that are due. Called by scheduler."""

    # TODO: implement cron parsing and due-checking
    # For now, just log
    log.info("Checking for due scheduled reports...")
    return {"checked": 0, "sent": 0}


def send_report_email(report_type: str, params: dict,
                      recipients: List[str], xlsx_bytes: bytes = None):
    """Send a report via email with optional Excel attachment."""

    import os
    smtp_host = os.environ.get("SMTP_HOST")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASS")
    from_email = os.environ.get("EMAIL_FROM", smtp_user)

    if not (smtp_host and smtp_user and smtp_pass):
        log.warning("SMTP not configured. Skipping email send.")
        return False

    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = f"JTech Tally Bridge - {report_type} report"

    body = f"""
    <html>
    <body>
    <p>Please find attached the {report_type} report.</p>
    <p>Parameters: {params}</p>
    <p>Generated: {datetime.now().isoformat()}</p>
    </body>
    </html>
    """
    msg.attach(MIMEText(body, "html"))

    if xlsx_bytes:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(xlsx_bytes)
        encoders.encode_base64(part)
        part.add_header(
            "Content-Disposition",
            f"attachment; filename={report_type}.xlsx"
        )
        msg.attach(part)

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        log.info("Report email sent to %s", recipients)
        return True
    except Exception as exc:
        log.error("Failed to send report email: %s", exc)
        return False
