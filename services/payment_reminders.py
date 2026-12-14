"""
JTech Tally Bridge - Payment reminders (multi-channel)

Sends payment reminders to customers via:
- WhatsApp Business API
- SMS (via Indian SMS gateways)
- Email

Reminder logic:
- Identify overdue bills (bill_wise_outstanding with days_outstanding > credit_period)
- Send progressive reminders: 3 days before due, on due date,
  7 days overdue, 15 days overdue, 30 days overdue
- Different message templates per stage

Tier: Pro (payment_reminders feature)
"""

from datetime import date, datetime, timedelta
from typing import List

from core.company_context import get_current_company_id
from storage.database import get_connection
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger

log = get_logger(__name__)


REMINDER_STAGES = [
    {"days_offset": -3, "stage": "pre_due", "template": "upcoming_due"},
    {"days_offset": 0, "stage": "on_due", "template": "due_today"},
    {"days_offset": 7, "stage": "overdue_7", "template": "overdue_7_days"},
    {"days_offset": 15, "stage": "overdue_15", "template": "overdue_15_days"},
    {"days_offset": 30, "stage": "overdue_30", "template": "overdue_30_days"},
]


MESSAGE_TEMPLATES = {
    "upcoming_due": (
        "Dear {party},\n"
        "Your invoice {bill_number} dated {bill_date} for ₹{amount:,.2f} "
        "is due on {due_date}.\n"
        "Kindly arrange payment.\n"
        "- {company_name}"
    ),
    "due_today": (
        "Dear {party},\n"
        "Your invoice {bill_number} for ₹{amount:,.2f} is due TODAY.\n"
        "Please process payment at the earliest.\n"
        "- {company_name}"
    ),
    "overdue_7_days": (
        "Dear {party},\n"
        "Your invoice {bill_number} for ₹{amount:,.2f} is now 7 days overdue.\n"
        "Please arrange payment immediately to avoid late fees.\n"
        "- {company_name}"
    ),
    "overdue_15_days": (
        "URGENT: Dear {party},\n"
        "Invoice {bill_number} for ₹{amount:,.2f} is 15 days overdue.\n"
        "Please clear dues within 48 hours or contact us.\n"
        "- {company_name}"
    ),
    "overdue_30_days": (
        "FINAL NOTICE: Dear {party},\n"
        "Invoice {bill_number} for ₹{amount:,.2f} is 30+ days overdue.\n"
        "Account will be suspended. Contact us immediately.\n"
        "- {company_name}"
    ),
}


def identify_overdue_bills(as_on: date = None, credit_period_days: int = 30):
    """Identify bills that need reminders today."""

    from reports.bill_wise_outstanding import generate_bill_wise_outstanding

    as_on = as_on or date.today()
    outstanding = generate_bill_wise_outstanding(
        party_type="debtors", as_on=as_on,
    )

    reminders_to_send = []
    for bill in outstanding["all_bills"]:
        if bill["outstanding"] <= 0:
            continue
        if not bill["days_outstanding"]:
            continue

        # Days overdue relative to credit period
        days_overdue = bill["days_outstanding"] - credit_period_days

        # Check which reminder stage applies
        for stage in REMINDER_STAGES:
            if days_overdue == stage["days_offset"]:
                reminders_to_send.append({
                    "party": bill["party"],
                    "bill_number": bill["bill_number"],
                    "bill_date": bill["bill_date"],
                    "amount": bill["outstanding"],
                    "days_outstanding": bill["days_outstanding"],
                    "days_overdue": days_overdue,
                    "stage": stage["stage"],
                    "template": stage["template"],
                })
                break

    return reminders_to_send


def render_message(template_name: str, party: str, bill_number: str,
                   bill_date: str, amount: float, due_date: str,
                   company_name: str = "JTech Tally Bridge") -> str:
    """Render a reminder message from template."""

    template = MESSAGE_TEMPLATES.get(template_name, MESSAGE_TEMPLATES["due_today"])
    return template.format(
        party=party,
        bill_number=bill_number,
        bill_date=bill_date,
        amount=amount,
        due_date=due_date,
        company_name=company_name,
    )


def send_reminders(channels: List[str] = None,
                   as_on: date = None,
                   dry_run: bool = True,
                   credit_period_days: int = 30) -> dict:
    """
    Send payment reminders via specified channels.

    Args:
        channels: list of ['whatsapp', 'sms', 'email']
        as_on: cutoff date
        dry_run: if True, just return what would be sent (no actual send)
        credit_period_days: default credit period per customer
    """

    channels = channels or ["whatsapp"]
    as_on = as_on or date.today()

    reminders = identify_overdue_bills(as_on, credit_period_days)

    results = {
        "as_on": as_on.isoformat(),
        "channels": channels,
        "dry_run": dry_run,
        "reminders_identified": len(reminders),
        "sent": [],
        "failed": [],
        "skipped": [],
    }

    # Get customer phone/email mapping (from ledger master in real app)
    # For now we just send to the channel stubs
    for reminder in reminders:
        message = render_message(
            template_name=reminder["template"],
            party=reminder["party"],
            bill_number=reminder["bill_number"],
            bill_date=reminder["bill_date"],
            amount=reminder["amount"],
            due_date=reminder["bill_date"],  # simplified
        )

        send_result = {
            "party": reminder["party"],
            "bill_number": reminder["bill_number"],
            "amount": reminder["amount"],
            "stage": reminder["stage"],
            "template": reminder["template"],
            "message": message,
            "channels": {},
        }

        if dry_run:
            for ch in channels:
                send_result["channels"][ch] = "dry_run"
            results["sent"].append(send_result)
            continue

        # Actual sending (uses stubs unless configured)
        for channel in channels:
            try:
                if channel == "whatsapp":
                    from integrations.whatsapp.client import send_payment_reminder
                    # Phone number would come from ledger master
                    result = send_payment_reminder(
                        ledger_name=reminder["party"],
                        outstanding_amount=reminder["amount"],
                        to_phone="",  # TODO: lookup from ledger
                    )
                    send_result["channels"][channel] = result
                elif channel == "sms":
                    # TODO: integrate SMS gateway (MSG91, Twilio, etc.)
                    send_result["channels"][channel] = {
                        "stub": True,
                        "message": "SMS gateway integration needed",
                    }
                elif channel == "email":
                    from services.scheduled_reports import send_report_email
                    sent = send_report_email(
                        report_type="payment_reminder",
                        params=reminder,
                        recipients=[],  # TODO: lookup from ledger
                    )
                    send_result["channels"][channel] = {"sent": sent}
            except Exception as exc:
                log.error("Failed to send %s reminder to %s: %s",
                          channel, reminder["party"], exc)
                send_result["channels"][channel] = {"error": str(exc)}

        results["sent"].append(send_result)

    save_report_snapshot(
        company_id=get_current_company_id(),
        report_type="payment_reminders_sent",
        result=results,
        params={
            "as_on": as_on.isoformat(),
            "channels": ",".join(channels),
            "dry_run": dry_run,
        },
    )
    return results
