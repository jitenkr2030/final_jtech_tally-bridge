"""
JTech Tally Bridge - Batch & expiry tracking

Tracks stock items with batch-wise details:
- Batch number
- Manufacturing date
- Expiry date
- MRP
- Quantity per batch
- Godown where stored

Critical for: pharma, FMCG, food, chemicals — any perishable goods.

Implementation:
- New `stock_batches` table (auto-created)
- Functions to register batches, query expiry alerts, list batches
- Pharma extension adds MRP-focused queries

Tier: Pro (batch_expiry_tracking feature)
"""

from datetime import date, datetime, timedelta
from typing import List, Optional

from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from config.logging_config import get_logger

log = get_logger(__name__)


def ensure_batches_table():
    """Create stock_batches table if not exists."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                stock_item TEXT NOT NULL,
                batch_number TEXT NOT NULL,
                mfg_date TEXT,
                expiry_date TEXT,
                mrp REAL,
                rate REAL,
                qty REAL DEFAULT 0,
                godown TEXT,
                first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_id, stock_item, batch_number),
                FOREIGN KEY(company_id) REFERENCES companies(id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_stock_batches_company_item
            ON stock_batches(company_id, stock_item)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_stock_batches_expiry
            ON stock_batches(expiry_date)
        """)


def register_batch(company_id: int, stock_item: str, batch_number: str,
                   mfg_date: str = None, expiry_date: str = None,
                   mrp: float = None, rate: float = None,
                   qty: float = 0, godown: str = None) -> int:
    """
    Register or update a batch.

    Args:
        mfg_date, expiry_date: YYYYMMDD or YYYY-MM-DD strings
        mrp: maximum retail price
        rate: purchase/sale rate
        qty: quantity in this batch
        godown: where stored
    """

    ensure_batches_table()

    # Normalize dates to YYYY-MM-DD
    def _norm(d):
        if not d:
            return None
        s = str(d).strip()
        for fmt in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(s, fmt).date().isoformat()
            except ValueError:
                continue
        return s

    mfg_date = _norm(mfg_date)
    expiry_date = _norm(expiry_date)

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO stock_batches
            (company_id, stock_item, batch_number, mfg_date, expiry_date,
             mrp, rate, qty, godown)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(company_id, stock_item, batch_number) DO UPDATE SET
                mfg_date = excluded.mfg_date,
                expiry_date = excluded.expiry_date,
                mrp = excluded.mrp,
                rate = excluded.rate,
                qty = excluded.qty,
                godown = excluded.godown,
                last_seen_at = CURRENT_TIMESTAMP
            """,
            (company_id, stock_item, batch_number, mfg_date, expiry_date,
             mrp, rate, qty, godown),
        )
        # Get ID
        row = conn.execute(
            "SELECT id FROM stock_batches WHERE company_id = ? AND stock_item = ? AND batch_number = ?",
            (company_id, stock_item, batch_number),
        ).fetchone()
        return row["id"] if row else cur.lastrowid


def list_batches(stock_item: str = None, include_expired: bool = False):
    """List all batches, optionally filtered by item."""

    ensure_batches_table()
    company_id = get_current_company_id()

    conditions = ["company_id = ?"]
    params = [company_id]
    if stock_item:
        conditions.append("stock_item = ?")
        params.append(stock_item)
    if not include_expired:
        today = date.today().isoformat()
        conditions.append("(expiry_date IS NULL OR expiry_date >= ?)")
        params.append(today)

    sql = f"""
        SELECT * FROM stock_batches
        WHERE {' AND '.join(conditions)}
        ORDER BY expiry_date, stock_item
    """
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_expiry_alerts(days_ahead: int = 30):
    """
    Get batches expiring within next N days.

    Returns: list of dicts with batch details + days_until_expiry
    """

    ensure_batches_table()
    company_id = get_current_company_id()
    today = date.today()
    horizon = today + timedelta(days=days_ahead)

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM stock_batches
            WHERE company_id = ?
              AND expiry_date IS NOT NULL
              AND expiry_date >= ?
              AND expiry_date <= ?
            ORDER BY expiry_date
            """,
            (company_id, today.isoformat(), horizon.isoformat()),
        ).fetchall()

    alerts = []
    for r in rows:
        r = dict(r)
        try:
            exp_date = datetime.fromisoformat(r["expiry_date"]).date()
            r["days_until_expiry"] = (exp_date - today).days
            r["urgency"] = (
                "expired" if r["days_until_expiry"] < 0
                else "critical" if r["days_until_expiry"] <= 7
                else "warning" if r["days_until_expiry"] <= 30
                else "ok"
            )
            alerts.append(r)
        except (ValueError, TypeError):
            continue

    return alerts


def get_expired_batches():
    """Get batches that have already expired but still have stock."""

    ensure_batches_table()
    company_id = get_current_company_id()
    today = date.today().isoformat()

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM stock_batches
            WHERE company_id = ?
              AND expiry_date IS NOT NULL
              AND expiry_date < ?
              AND qty > 0
            ORDER BY expiry_date
            """,
            (company_id, today),
        ).fetchall()
    return [dict(r) for r in rows]


def generate_batch_report(as_on: date = None) -> dict:
    """Generate comprehensive batch tracking report."""

    ensure_batches_table()
    company_id = get_current_company_id()
    as_on = as_on or date.today()

    all_batches = list_batches(include_expired=True)
    expiring_soon = get_expiry_alerts(days_ahead=30)
    already_expired = get_expired_batches()

    # Aggregate by item
    by_item = {}
    for b in all_batches:
        item = b["stock_item"]
        if item not in by_item:
            by_item[item] = {
                "item": item,
                "total_batches": 0,
                "total_qty": 0.0,
                "total_value": 0.0,
                "earliest_expiry": None,
                "latest_expiry": None,
            }
        by_item[item]["total_batches"] += 1
        by_item[item]["total_qty"] += b["qty"] or 0
        by_item[item]["total_value"] += (b["qty"] or 0) * (b["rate"] or 0)
        if b["expiry_date"]:
            if by_item[item]["earliest_expiry"] is None or \
               b["expiry_date"] < by_item[item]["earliest_expiry"]:
                by_item[item]["earliest_expiry"] = b["expiry_date"]
            if by_item[item]["latest_expiry"] is None or \
               b["expiry_date"] > by_item[item]["latest_expiry"]:
                by_item[item]["latest_expiry"] = b["expiry_date"]

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "summary": {
            "total_batches": len(all_batches),
            "total_items": len(by_item),
            "expiring_within_30_days": len(expiring_soon),
            "already_expired": len(already_expired),
        },
        "by_item": sorted(by_item.values(), key=lambda x: -x["total_value"]),
        "expiring_soon": [
            {
                "stock_item": b["stock_item"],
                "batch_number": b["batch_number"],
                "expiry_date": b["expiry_date"],
                "days_until_expiry": b["days_until_expiry"],
                "urgency": b["urgency"],
                "qty": b["qty"],
                "godown": b["godown"],
            }
            for b in expiring_soon
        ],
        "already_expired": [
            {
                "stock_item": b["stock_item"],
                "batch_number": b["batch_number"],
                "expiry_date": b["expiry_date"],
                "qty": b["qty"],
                "mrp": b["mrp"],
                "godown": b["godown"],
            }
            for b in already_expired
        ],
        "all_batches": [
            {
                "stock_item": b["stock_item"],
                "batch_number": b["batch_number"],
                "mfg_date": b["mfg_date"],
                "expiry_date": b["expiry_date"],
                "mrp": b["mrp"],
                "rate": b["rate"],
                "qty": b["qty"],
                "godown": b["godown"],
            }
            for b in all_batches
        ],
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="batch_tracking",
        result=result,
        params={"as_on": as_on.isoformat()},
    )
    return result
