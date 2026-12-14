"""
JTech Tally Bridge - Recurring vouchers → Tally auto-generate

Automatically generates recurring vouchers in TallyPrime on schedule.

Supported recurrence types:
- daily
- weekly
- monthly (most common — rent, salary, EMI)
- quarterly
- yearly

Flow:
1. User defines a recurring voucher template
2. Scheduler checks daily which recurring vouchers are due
3. For each due voucher, creates a new voucher in TallyPrime
4. Logs creation to audit_trail

Tier: Enterprise (tally_write_recurring feature)
"""

from datetime import date, datetime, timedelta
from typing import Optional, List

from storage.database import get_connection
from config.logging_config import get_logger
from core.tally_writer import create_voucher
from services.audit_trail import log_action

log = get_logger(__name__)


RECURRENCE_TYPES = ("daily", "weekly", "monthly", "quarterly", "yearly")


def _ensure_recurring_table():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS recurring_vouchers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                voucher_type TEXT NOT NULL,
                party TEXT,
                narration TEXT,
                amount REAL,
                ledger_allocations_json TEXT NOT NULL,
                recurrence_type TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                last_generated_date TEXT,
                next_due_date TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(company_id) REFERENCES companies(id)
            )
        """)


def create_recurring_voucher(name: str, voucher_type: str,
                              party: str, amount: float,
                              ledger_allocations: list,
                              recurrence_type: str,
                              start_date: date,
                              end_date: date = None,
                              narration: str = "") -> int:
    """Define a new recurring voucher."""

    from core.company_context import get_current_company_id
    import json

    if recurrence_type not in RECURRENCE_TYPES:
        raise ValueError(f"Invalid recurrence: {recurrence_type}")

    _ensure_recurring_table()

    next_due = _calculate_next_due(start_date, recurrence_type, start_date)

    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO recurring_vouchers
               (company_id, name, voucher_type, party, narration, amount,
                ledger_allocations_json, recurrence_type, start_date,
                end_date, next_due_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (get_current_company_id(), name, voucher_type, party,
             narration, amount, json.dumps(ledger_allocations),
             recurrence_type, start_date.isoformat(),
             end_date.isoformat() if end_date else None,
             next_due.isoformat()),
        )
        return cur.lastrowid


def list_recurring_vouchers(active_only: bool = True):
    """List all recurring voucher definitions."""

    from core.company_context import get_current_company_id
    _ensure_recurring_table()

    sql = "SELECT * FROM recurring_vouchers WHERE company_id = ?"
    params = [get_current_company_id()]
    if active_only:
        sql += " AND is_active = 1"
    sql += " ORDER BY next_due_date"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def generate_due_vouchers(as_on: date = None,
                           dry_run: bool = False,
                           user: str = "scheduler") -> dict:
    """Generate all recurring vouchers that are due."""

    from core.feature_flags import check_feature
    check_feature("tally_write_recurring")

    import json

    as_on = as_on or date.today()
    recurring = list_recurring_vouchers(active_only=True)

    due_vouchers = [r for r in recurring
                     if _parse_date(r["next_due_date"]) <= as_on]

    results = {"as_on": as_on.isoformat(), "due": len(due_vouchers),
               "generated": 0, "failed": 0, "details": []}

    for rv in due_vouchers:
        # Build voucher
        allocations = json.loads(rv["ledger_allocations_json"])
        voucher_number = f"RCR-{rv['id']}-{as_on.strftime('%Y%m%d')}"

        voucher = {
            "voucher_type": rv["voucher_type"],
            "voucher_number": voucher_number,
            "voucher_date": as_on.strftime("%Y%m%d"),
            "party": rv["party"],
            "narration": f"Recurring: {rv['name']} ({rv['narration'] or ''})",
            "ledger_allocations": allocations,
            "inventory_allocations": [],
        }

        if dry_run:
            results["details"].append({
                "recurring_id": rv["id"],
                "name": rv["name"],
                "voucher_number": voucher_number,
                "amount": rv["amount"],
                "dry_run": True,
            })
            results["generated"] += 1
            continue

        # Create in Tally
        result = create_voucher(voucher, dry_run=False, user=user)

        if result.get("success"):
            results["generated"] += 1
            # Update last_generated_date + next_due_date
            next_due = _calculate_next_due(
                as_on, rv["recurrence_type"],
                _parse_date(rv["start_date"])
            )
            with get_connection() as conn:
                conn.execute(
                    """UPDATE recurring_vouchers
                       SET last_generated_date = ?, next_due_date = ?
                       WHERE id = ?""",
                    (as_on.isoformat(), next_due.isoformat(), rv["id"]),
                )
        else:
            results["failed"] += 1

        results["details"].append({
            "recurring_id": rv["id"],
            "name": rv["name"],
            "voucher_number": voucher_number,
            "amount": rv["amount"],
            "success": result.get("success", False),
            "errors": result.get("errors", []),
        })

    log.info("Recurring vouchers: %d due, %d generated, %d failed",
             results["due"], results["generated"], results["failed"])
    return results


def _calculate_next_due(current: date, recurrence: str,
                         start: date) -> date:
    """Calculate next due date based on recurrence type."""

    if recurrence == "daily":
        return current + timedelta(days=1)
    elif recurrence == "weekly":
        return current + timedelta(weeks=1)
    elif recurrence == "monthly":
        # Same day next month
        month = current.month + 1
        year = current.year
        if month > 12:
            month = 1
            year += 1
        try:
            return date(year, month, current.day)
        except ValueError:
            # Day doesn't exist in next month (e.g., Jan 31 → Feb 28)
            return date(year, month, 28)
    elif recurrence == "quarterly":
        month = current.month + 3
        year = current.year
        while month > 12:
            month -= 12
            year += 1
        return date(year, month, current.day)
    elif recurrence == "yearly":
        return date(current.year + 1, current.month, current.day)
    return current + timedelta(days=30)


def _parse_date(s: str) -> date:
    try:
        return datetime.fromisoformat(s).date()
    except (ValueError, TypeError):
        return date.today()


def deactivate_recurring(recurring_id: int):
    """Deactivate a recurring voucher."""

    _ensure_recurring_table()
    with get_connection() as conn:
        conn.execute(
            "UPDATE recurring_vouchers SET is_active = 0 WHERE id = ?",
            (recurring_id,),
        )