"""
JTech Tally Bridge - Chat-based Query (NL → SQL → Result)

Converts natural language questions into SQL queries and executes
them against the SQLite database.

No external LLM required — uses rule-based NL parsing.

Examples:
    "Pichle 3 mahine mein Sales kitna?" → monthly sales for last 3 months
    "Top 10 customers by sales" → top customers
    "Total purchases in FY 2024-25" → sum of purchase vouchers
    "Show all vouchers for Customer A" → voucher list
    "What is the outstanding for Supplier XYZ?" → outstanding balance

Tier: Enterprise (ai_chat_query)
"""

import re
from datetime import date, datetime, timedelta
from typing import Dict, Optional

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.logging_config import get_logger

log = get_logger(__name__)


# Query patterns (English + Hindi/Hinglish)
QUERY_PATTERNS = [
    {
        "pattern": re.compile(r'(?:top|best)\s+(\d+)\s+(?:customers|buyers|parties)', re.IGNORECASE),
        "handler": "top_customers",
        "description": "Top N customers by sales",
    },
    {
        "pattern": re.compile(r'(?:top|best)\s+(\d+)\s+(?:suppliers|vendors)', re.IGNORECASE),
        "handler": "top_suppliers",
        "description": "Top N suppliers by purchases",
    },
    {
        "pattern": re.compile(r'(?:total\s+)?sales.*(?:last|past)\s+(\d+)\s*(?:months|mahine|month)', re.IGNORECASE),
        "handler": "monthly_sales",
        "description": "Monthly sales for last N months",
    },
    {
        "pattern": re.compile(r'(?:total\s+)?purchases?.*(?:last|past)\s+(\d+)\s*(?:months|mahine)', re.IGNORECASE),
        "handler": "monthly_purchases",
        "description": "Monthly purchases for last N months",
    },
    {
        "pattern": re.compile(r'(?:total\s+)?sales.*(?:fy|financial year)\s+(\d{4})', re.IGNORECASE),
        "handler": "fy_sales",
        "description": "Total sales for a financial year",
    },
    {
        "pattern": re.compile(r'(?:total\s+)?purchases?.*(?:fy|financial year)\s+(\d{4})', re.IGNORECASE),
        "handler": "fy_purchases",
        "description": "Total purchases for a financial year",
    },
    {
        "pattern": re.compile(r'(?:outstanding|balance|dues?).*(?:for|of)?\s+(.+)', re.IGNORECASE),
        "handler": "party_outstanding",
        "description": "Outstanding balance for a party",
    },
    {
        "pattern": re.compile(r'(?:vouchers?|entries).*(?:for|of)\s+(.+)', re.IGNORECASE),
        "handler": "vouchers_for_party",
        "description": "All vouchers for a party",
    },
    {
        "pattern": re.compile(r'(?:how many|count|kitna|kitne)\s+(?:vouchers|entries)', re.IGNORECASE),
        "handler": "voucher_count",
        "description": "Total voucher count",
    },
    {
        "pattern": re.compile(r'(?:trial balance|tb)', re.IGNORECASE),
        "handler": "trial_balance_summary",
        "description": "Trial balance summary",
    },
    {
        "pattern": re.compile(r'(?:profit|loss|net)', re.IGNORECASE),
        "handler": "profit_summary",
        "description": "Profit/loss summary",
    },
    {
        "pattern": re.compile(r'(?:cash|bank)\s+(?:position|balance)', re.IGNORECASE),
        "handler": "cash_position",
        "description": "Cash + bank balance",
    },
    {
        "pattern": re.compile(r'(?:gst|tax)\s*(?:summary|report)', re.IGNORECASE),
        "handler": "gst_summary",
        "description": "GST summary",
    },
    {
        "pattern": re.compile(r'(?:debtor|creditor)\s*(?:aging|ageing)', re.IGNORECASE),
        "handler": "aging_summary",
        "description": "Debtor/creditor aging summary",
    },
    {
        "pattern": re.compile(r'(?:low\s+stock|reorder)', re.IGNORECASE),
        "handler": "low_stock",
        "description": "Low stock items",
    },
]


def answer_question(question: str) -> Dict:
    """
    Convert a natural language question to SQL and execute it.

    Args:
        question: Natural language question (English or Hinglish)

    Returns:
        {
            "question": str,
            "interpreted_as": str,
            "sql": str (optional),
            "data": list or dict,
            "format": "table" | "summary" | "number",
            "error": str (if any),
        }
    """

    if not question:
        return {"error": "Empty question", "question": question}

    company_id = get_current_company_id()
    question_clean = question.strip()

    # Try each pattern
    for pattern_info in QUERY_PATTERNS:
        match = pattern_info["pattern"].search(question_clean)
        if match:
            handler_name = pattern_info["handler"]
            handler = HANDLERS.get(handler_name)
            if handler:
                result = handler(company_id, match, question_clean)
                result["interpreted_as"] = pattern_info["description"]
                result["question"] = question
                return result

    # No pattern matched — try generic search
    return _generic_search(company_id, question_clean)


# ============================================================================
# Query Handlers
# ============================================================================

def _top_customers(company_id, match, question):
    n = int(match.group(1)) if match.group(1).isdigit() else 10

    sql = """
        SELECT vla.ledger AS customer,
               COUNT(*) AS invoice_count,
               SUM(ABS(vla.amount)) AS total_sales
        FROM voucher_ledger_allocations vla
        JOIN vouchers v ON v.id = vla.voucher_id
        JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                      AND l.company_id = v.company_id
        WHERE v.company_id = ?
          AND v.voucher_type = 'Sales'
          AND l.parent_group = 'Sundry Debtors'
        GROUP BY vla.ledger
        ORDER BY total_sales DESC
        LIMIT ?
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, n)).fetchall()]

    return {
        "data": rows,
        "format": "table",
        "sql": sql.replace("?", f"'{company_id}', {n}"),
    }


def _top_suppliers(company_id, match, question):
    n = int(match.group(1)) if match.group(1).isdigit() else 10

    sql = """
        SELECT vla.ledger AS supplier,
               COUNT(*) AS invoice_count,
               SUM(ABS(vla.amount)) AS total_purchases
        FROM voucher_ledger_allocations vla
        JOIN vouchers v ON v.id = vla.voucher_id
        JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                      AND l.company_id = v.company_id
        WHERE v.company_id = ?
          AND v.voucher_type = 'Purchase'
          AND l.parent_group = 'Sundry Creditors'
        GROUP BY vla.ledger
        ORDER BY total_purchases DESC
        LIMIT ?
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, n)).fetchall()]

    return {
        "data": rows,
        "format": "table",
    }


def _monthly_sales(company_id, match, question):
    n = int(match.group(1))

    today = date.today()
    start_date = today - timedelta(days=n * 30)
    start_str = start_date.strftime("%Y%m%d")

    sql = """
        SELECT substr(v.voucher_date, 1, 6) AS month,
               COUNT(*) AS invoice_count,
               SUM(ABS(v.amount)) AS total_sales
        FROM vouchers v
        WHERE v.company_id = ?
          AND v.voucher_date >= ?
          AND v.voucher_type = 'Sales'
        GROUP BY substr(v.voucher_date, 1, 6)
        ORDER BY month
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, start_str)).fetchall()]

    total = sum(r["total_sales"] for r in rows)
    return {
        "data": rows,
        "format": "table",
        "summary": {"total_sales": round(total, 2), "months": len(rows)},
    }


def _monthly_purchases(company_id, match, question):
    n = int(match.group(1))

    today = date.today()
    start_date = today - timedelta(days=n * 30)
    start_str = start_date.strftime("%Y%m%d")

    sql = """
        SELECT substr(v.voucher_date, 1, 6) AS month,
               COUNT(*) AS invoice_count,
               SUM(ABS(v.amount)) AS total_purchases
        FROM vouchers v
        WHERE v.company_id = ?
          AND v.voucher_date >= ?
          AND v.voucher_type = 'Purchase'
        GROUP BY substr(v.voucher_date, 1, 6)
        ORDER BY month
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, start_str)).fetchall()]

    total = sum(r["total_purchases"] for r in rows)
    return {
        "data": rows,
        "format": "table",
        "summary": {"total_purchases": round(total, 2), "months": len(rows)},
    }


def _fy_sales(company_id, match, question):
    year = int(match.group(1))

    sql = """
        SELECT SUM(ABS(v.amount)) AS total_sales,
               COUNT(*) AS invoice_count
        FROM vouchers v
        WHERE v.company_id = ?
          AND v.voucher_type = 'Sales'
          AND v.voucher_date >= ?
          AND v.voucher_date <= ?
    """
    df_str = f"{year}0401"
    dt_str = f"{year+1}0331"

    with get_connection() as conn:
        row = conn.execute(sql, (company_id, df_str, dt_str)).fetchone()

    if row:
        return {
            "data": {"total_sales": row["total_sales"] or 0, "invoice_count": row["invoice_count"]},
            "format": "summary",
        }
    return {"data": {}, "format": "summary"}


def _fy_purchases(company_id, match, question):
    year = int(match.group(1))

    sql = """
        SELECT SUM(ABS(v.amount)) AS total_purchases,
               COUNT(*) AS invoice_count
        FROM vouchers v
        WHERE v.company_id = ?
          AND v.voucher_type = 'Purchase'
          AND v.voucher_date >= ?
          AND v.voucher_date <= ?
    """
    df_str = f"{year}0401"
    dt_str = f"{year+1}0331"

    with get_connection() as conn:
        row = conn.execute(sql, (company_id, df_str, dt_str)).fetchone()

    if row:
        return {
            "data": {"total_purchases": row["total_purchases"] or 0, "invoice_count": row["invoice_count"]},
            "format": "summary",
        }
    return {"data": {}, "format": "summary"}


def _party_outstanding(company_id, match, question):
    party_name = match.group(1).strip().rstrip("?")

    sql = """
        SELECT name, parent_group, closing_balance_amount
        FROM ledgers
        WHERE company_id = ? AND name LIKE ? COLLATE NOCASE
        LIMIT 5
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, f"%{party_name}%")).fetchall()]

    if not rows:
        return {"data": [], "format": "summary", "error": f"No ledger found matching '{party_name}'"}

    return {
        "data": [{"name": r["name"], "group": r["parent_group"],
                  "outstanding": r["closing_balance_amount"]} for r in rows],
        "format": "table",
    }


def _vouchers_for_party(company_id, match, question):
    party_name = match.group(1).strip().rstrip("?")

    sql = """
        SELECT id, voucher_type, voucher_number, voucher_date, amount, narration
        FROM vouchers
        WHERE company_id = ? AND party LIKE ? COLLATE NOCASE
        ORDER BY voucher_date DESC LIMIT 50
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, f"%{party_name}%")).fetchall()]

    return {
        "data": rows,
        "format": "table",
        "summary": {"count": len(rows), "party": party_name},
    }


def _voucher_count(company_id, match, question):
    sql = """
        SELECT voucher_type, COUNT(*) AS count, SUM(ABS(amount)) AS total_value
        FROM vouchers
        WHERE company_id = ?
        GROUP BY voucher_type
        ORDER BY total_value DESC
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    total = sum(r["count"] for r in rows)
    return {
        "data": rows,
        "format": "table",
        "summary": {"total_vouchers": total, "types": len(rows)},
    }


def _trial_balance_summary(company_id, match, question):
    sql = """
        SELECT parent_group,
               SUM(opening_balance_amount) AS opening,
               SUM(closing_balance_amount) AS closing
        FROM ledgers
        WHERE company_id = ?
        GROUP BY parent_group
        ORDER BY parent_group
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    return {"data": rows, "format": "table"}


def _profit_summary(company_id, match, question):
    sql = """
        SELECT
            (SELECT COALESCE(SUM(ABS(vla.amount)), 0)
             FROM voucher_ledger_allocations vla
             JOIN vouchers v ON v.id = vla.voucher_id
             JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                           AND l.company_id = v.company_id
             WHERE v.company_id = ? AND l.parent_group = 'Sales Accounts') AS revenue,
            (SELECT COALESCE(SUM(ABS(vla.amount)), 0)
             FROM voucher_ledger_allocations vla
             JOIN vouchers v ON v.id = vla.voucher_id
             JOIN ledgers l ON l.name = vla.ledger COLLATE NOCASE
                           AND l.company_id = v.company_id
             WHERE v.company_id = ?
               AND l.parent_group IN ('Direct Expenses', 'Indirect Expenses',
                                      'Purch. Expenses', 'Selling Expenses')) AS expenses
    """

    with get_connection() as conn:
        row = conn.execute(sql, (company_id, company_id)).fetchone()

    if row:
        revenue = row["revenue"] or 0
        expenses = row["expenses"] or 0
        profit = revenue - expenses
        return {
            "data": {"revenue": round(revenue, 2), "expenses": round(expenses, 2),
                     "net_profit": round(profit, 2),
                     "margin_pct": round((profit / revenue * 100) if revenue else 0, 2)},
            "format": "summary",
        }
    return {"data": {}, "format": "summary"}


def _cash_position(company_id, match, question):
    sql = """
        SELECT name, parent_group, closing_balance_amount
        FROM ledgers
        WHERE company_id = ?
          AND parent_group IN ('Cash-in-Hand', 'Bank Accounts')
        ORDER BY parent_group, name
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    total = sum(abs(r["closing_balance_amount"] or 0) for r in rows)
    return {
        "data": rows,
        "format": "table",
        "summary": {"total_cash_bank": round(total, 2)},
    }


def _gst_summary(company_id, match, question):
    sql = """
        SELECT v.voucher_type, COUNT(*) AS count, SUM(ABS(v.amount)) AS total_value
        FROM vouchers v
        WHERE v.company_id = ?
          AND v.voucher_type IN ('Sales', 'Purchase', 'Credit Note', 'Debit Note')
        GROUP BY v.voucher_type
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    return {"data": rows, "format": "table"}


def _aging_summary(company_id, match, question):
    sql = """
        SELECT
            CASE
                WHEN parent_group = 'Sundry Debtors' THEN 'Debtors'
                WHEN parent_group = 'Sundry Creditors' THEN 'Creditors'
                ELSE parent_group
            END AS type,
            COUNT(*) AS count,
            SUM(ABS(closing_balance_amount)) AS total
        FROM ledgers
        WHERE company_id = ?
          AND parent_group IN ('Sundry Debtors', 'Sundry Creditors')
          AND ABS(closing_balance_amount) > 0
        GROUP BY parent_group
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    return {"data": rows, "format": "table"}


def _low_stock(company_id, match, question):
    sql = """
        SELECT name, closing_qty, uom, parent
        FROM stock_items
        WHERE company_id = ?
          AND closing_qty < 10
          AND closing_qty > 0
        ORDER BY closing_qty ASC
        LIMIT 20
    """

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id,)).fetchall()]

    return {
        "data": rows,
        "format": "table",
        "summary": {"low_stock_count": len(rows)},
    }


def _generic_search(company_id, question):
    """Fallback: search vouchers by keyword in narration/party."""

    # Extract search term (remove common words)
    search_term = question.strip().rstrip("?")
    if len(search_term) < 3:
        return {"error": "Query too short", "question": question}

    sql = """
        SELECT id, voucher_type, voucher_number, voucher_date,
               party, amount, narration
        FROM vouchers
        WHERE company_id = ?
          AND (party LIKE ? OR narration LIKE ? OR voucher_number LIKE ?)
        ORDER BY voucher_date DESC
        LIMIT 20
    """
    pattern = f"%{search_term}%"

    with get_connection() as conn:
        rows = [dict(r) for r in conn.execute(sql, (company_id, pattern, pattern, pattern)).fetchall()]

    return {
        "data": rows,
        "format": "table",
        "interpreted_as": f"Search for '{search_term}'",
        "question": question,
        "summary": {"results": len(rows)},
    }


# Handler registry
HANDLERS = {
    "top_customers": _top_customers,
    "top_suppliers": _top_suppliers,
    "monthly_sales": _monthly_sales,
    "monthly_purchases": _monthly_purchases,
    "fy_sales": _fy_sales,
    "fy_purchases": _fy_purchases,
    "party_outstanding": _party_outstanding,
    "vouchers_for_party": _vouchers_for_party,
    "voucher_count": _voucher_count,
    "trial_balance_summary": _trial_balance_summary,
    "profit_summary": _profit_summary,
    "cash_position": _cash_position,
    "gst_summary": _gst_summary,
    "aging_summary": _aging_summary,
    "low_stock": _low_stock,
}


def list_supported_queries():
    """List all supported query patterns."""

    return [
        {
            "pattern": p["pattern"].pattern,
            "description": p["description"],
            "example": _get_example(p["handler"]),
        }
        for p in QUERY_PATTERNS
    ]


def _get_example(handler_name):
    examples = {
        "top_customers": "Top 10 customers",
        "top_suppliers": "Top 5 suppliers",
        "monthly_sales": "Total sales last 3 months",
        "monthly_purchases": "Total purchases last 6 months",
        "fy_sales": "Total sales FY 2024",
        "fy_purchases": "Total purchases FY 2024",
        "party_outstanding": "Outstanding for Customer A",
        "vouchers_for_party": "Vouchers for Supplier XYZ",
        "voucher_count": "How many vouchers",
        "trial_balance_summary": "Trial balance",
        "profit_summary": "Profit or loss",
        "cash_position": "Cash bank balance",
        "gst_summary": "GST summary",
        "aging_summary": "Debtor aging",
        "low_stock": "Low stock items",
    }
    return examples.get(handler_name, "")
