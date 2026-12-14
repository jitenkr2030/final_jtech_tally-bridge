"""
JTech Tally Bridge - Recurring vouchers auto-generation

Automatically generates and creates recurring vouchers in TallyPrime:
- Monthly rent
- Monthly salary
- Quarterly insurance
- Annual AMC

Templates stored in `recurring_voucher_templates` table.
Scheduler checks daily and creates vouchers for due templates.

Tier: Pro (tally_writeback required)
"""

from datetime import date, datetime, timedelta
from typing import List, Optional

from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


def ensure_templates_table():
    """Create recurring_voucher_templates table."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS recurring_voucher_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                template_name TEXT NOT NULL,
                voucher_type TEXT NOT NULL,
                voucher_number_prefix TEXT,
                party TEXT,
                narration TEXT,
                amount REAL NOT NULL,
                frequency TEXT NOT NULL,
                day_of_month INTEGER DEFAULT 1,
                month_of_year INTEGER,
                debit_ledger TEXT NOT NULL,
                credit_ledger TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                last_generated TEXT,
                next_due TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_id, template_name)
            )
        """)


def create_template(company_id: int, template_name: str,
                     voucher_type: str, amount: float,
                     debit_ledger: str, credit_ledger: str,
                     frequency: str = "monthly",
                     day_of_month: int = 1,
                     month_of_year: int = None,
                     party: str = None,
                     narration: str = None,
                     voucher_number_prefix: str = None) -> int:
    """
    Create a recurring voucher template.

    Args:
        frequency: 'daily', 'weekly', 'monthly', 'quarterly', 'yearly'
        day_of_month: 1-31 (for monthly/quarterly/yearly)
        month_of_year: 1-12 (for yearly)
    """

    ensure_templates_table()

    # Calculate next due date
    next_due = _calculate_next_due(frequency, day_of_month, month_of_year)

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO recurring_voucher_templates
            (company_id, template_name, voucher_type, voucher_number_prefix,
             party, narration, amount, frequency, day_of_month, month_of_year,
             debit_ledger, credit_ledger, next_due)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (company_id, template_name, voucher_type,
             voucher_number_prefix, party, narration, amount,
             frequency, day_of_month, month_of_year,
             debit_ledger, credit_ledger, next_due.isoformat()),
        )
        return cur.lastrowid


def _calculate_next_due(frequency: str, day_of_month: int = 1,
                        month_of_year: int = None) -> date:
    """Calculate next due date based on frequency."""

    today = date.today()

    if frequency == "daily":
        return today + timedelta(days=1)

    if frequency == "weekly":
        return today + timedelta(days=7 - today.weekday())

    if frequency == "monthly":
        # Next occurrence of day_of_month
        if today.day < day_of_month:
            return today.replace(day=day_of_month)
        else:
            month = today.month + 1
            year = today.year
            if month > 12:
                month = 1
                year += 1
            return date(year, month, day_of_month)

    if frequency == "quarterly":
        months_ahead = 3
        month = today.month + months_ahead
        year = today.year
        if month > 12:
            month -= 12
            year += 1
        return date(year, month, day_of_month)

    if frequency == "yearly":
        m = month_of_year or 1
        if today.month < m or (today.month == m and today.day < day_of_month):
            return date(today.year, m, day_of_month)
        else:
            return date(today.year + 1, m, day_of_month)

    return today + timedelta(days=30)


def list_templates(active_only: bool = True) -> List[dict]:
    """List all recurring voucher templates."""

    ensure_templates_table()
    from core.company_context import get_current_company_id
    cid = get_current_company_id()

    sql = "SELECT * FROM recurring_voucher_templates WHERE company_id = ?"
    if active_only:
        sql += " AND is_active = 1"
    sql += " ORDER BY next_due"

    with get_connection() as conn:
        rows = conn.execute(sql, (cid,)).fetchall()
    return [dict(r) for r in rows]


def run_due_templates(as_on: date = None, write_to_tally: bool = True,
                      confirm: bool = True) -> dict:
    """
    Check all templates and generate vouchers for any that are due.

    Args:
        as_on: check date (default today)
        write_to_tally: if True, create vouchers in Tally
        confirm: ask confirmation before writing
    """

    from core.company_context import get_current_company_id
    ensure_templates_table()

    as_on = as_on or date.today()
    as_on_str = as_on.isoformat()

    with get_connection() as conn:
        due = [dict(r) for r in conn.execute(
            """
            SELECT * FROM recurring_voucher_templates
            WHERE company_id = ?
              AND is_active = 1
              AND next_due <= ?
            ORDER BY next_due
            """,
            (get_current_company_id(), as_on_str),
        ).fetchall()]

    if not due:
        return {
            "as_on": as_on.isoformat(),
            "templates_checked": 0,
            "vouchers_generated": 0,
            "message": "No recurring vouchers due",
        }

    from core.tally_writer import build_journal_voucher, create_voucher

    results = []
    generated = 0

    for template in due:
        # Build voucher from template
        voucher_number = f"{template.get('voucher_number_prefix', 'REC')}-{as_on.strftime('%Y%m%d')}-{template['id']}"

        voucher = build_journal_voucher(
            voucher_number=voucher_number,
            voucher_date=as_on.strftime("%Y%m%d"),
            debit_ledger=template["debit_ledger"],
            credit_ledger=template["credit_ledger"],
            amount=template["amount"],
            narration=template.get("narration") or template["template_name"],
        )

        if write_to_tally:
            result = create_voucher(voucher, dry_run=False, confirm=confirm)
            results.append({
                "template": template["template_name"],
                "voucher_number": voucher_number,
                "amount": template["amount"],
                "success": result["success"],
                "message": result["message"],
            })
            if result["success"]:
                generated += 1
                # Update last_generated and next_due
                _update_template_after_generation(template["id"], as_on, template)
        else:
            results.append({
                "template": template["template_name"],
                "voucher_number": voucher_number,
                "amount": template["amount"],
                "dry_run": True,
            })

    return {
        "as_on": as_on.isoformat(),
        "templates_checked": len(due),
        "vouchers_generated": generated,
        "results": results,
    }


def _update_template_after_generation(template_id: int,
                                        generated_date: date,
                                        template: dict):
    """Update template's last_generated and next_due dates."""

    next_due = _calculate_next_due(
        template["frequency"],
        template.get("day_of_month", 1),
        template.get("month_of_year"),
    )

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE recurring_voucher_templates
            SET last_generated = ?, next_due = ?
            WHERE id = ?
            """,
            (generated_date.isoformat(), next_due.isoformat(), template_id),
        )


def deactivate_template(template_id: int):
    """Deactivate a recurring voucher template."""

    ensure_templates_table()
    with get_connection() as conn:
        conn.execute(
            "UPDATE recurring_voucher_templates SET is_active = 0 WHERE id = ?",
            (template_id,),
        )
