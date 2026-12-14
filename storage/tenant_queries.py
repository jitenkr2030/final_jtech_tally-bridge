"""
Tenant-scoped query helpers for JTech Tally Bridge.

All reads / writes of tenant-isolated data SHOULD go through these
helpers so that ``tenant_id`` filtering is always applied. Bypassing
them is allowed only for cross-tenant admin queries (see
``MULTI_TENANT_DESIGN.md`` §6.4).

The helpers auto-inject ``tenant_id`` from the thread-local context
(``core.tenant_context.get_current_tenant_id()``). In single-tenant
mode (default) the value is always ``1``, so the helpers are
effectively pass-through — every existing query still works unchanged.

API
---
- ``tenant_query(sql, params=None, fetch='all')``
    Execute a SELECT / UPDATE / DELETE with automatic tenant_id filtering.

- ``tenant_insert(table, data_dict)``
    INSERT a single row with auto-injected tenant_id. Returns the new row id.

- ``tenant_insert_many(table, rows)``
    Bulk INSERT multiple rows; all get the same tenant_id.

- ``tenant_update(table, set_dict, where_dict)``
    UPDATE with auto-appended ``AND tenant_id = ?``.

- ``tenant_delete(table, where_dict)``
    DELETE with auto-appended ``AND tenant_id = ?``.

- ``tenant_count(table, where_dict=None)``
    COUNT(*) with tenant_id filter.

Example
-------
::

    from storage.tenant_queries import tenant_query, tenant_insert

    # SELECT
    rows = tenant_query(
        "SELECT * FROM vouchers WHERE company_id = ? ORDER BY voucher_date",
        params=[company_id],
    )

    # INSERT
    new_id = tenant_insert('sync_runs', {
        'company_id': 1,
        'sync_type': 'masters',
        'records_read': 42,
    })

In single-tenant mode the generated SQL is::

    -- SELECT (WHERE already present)
    SELECT * FROM vouchers
    WHERE company_id = ? AND tenant_id = 1
    ORDER BY voucher_date

    -- INSERT (tenant_id auto-injected)
    INSERT INTO sync_runs (company_id, sync_type, records_read, tenant_id)
    VALUES (?, ?, ?, 1)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from storage.database import get_connection
from core.tenant_context import get_current_tenant_id

log = __import__("config.logging_config", fromlist=["get_logger"]).get_logger(__name__)


# ---------------------------------------------------------------------------
# SQL rewriting helpers
# ---------------------------------------------------------------------------


# Order matters: we look for the earliest "structural" keyword that
# follows the WHERE clause's scope. UPDATE/DELETE statements have only
# one WHERE; SELECT statements can have GROUP BY / ORDER BY / LIMIT /
# HAVING / OFFSET after WHERE.
_TRAILING_KEYWORDS = ("GROUP BY", "ORDER BY", "HAVING", "LIMIT", "OFFSET",
                      "WINDOW", "UNION", "INTERSECT", "EXCEPT")

# Match a whole-word WHERE (case-insensitive). Used both for detection
# and for positioning the tenant_id filter injection.
_WHERE_RE = re.compile(r"\bWHERE\b", re.IGNORECASE)


def _inject_tenant_filter(sql: str, tenant_id: int) -> str:
    """Return ``sql`` with ``AND tenant_id = <id>`` (or ``WHERE tenant_id = <id>``)
    appended so every row touched by the statement belongs to ``tenant_id``.

    Rules:
    1. If the SQL has no WHERE clause:
       - INSERT it just before the first trailing keyword (GROUP BY / ORDER BY / …).
       - If no trailing keyword, append at the end.
    2. If the SQL has a WHERE clause:
       - Insert ``AND tenant_id = <id>`` immediately after the WHERE keyword.
    3. Detection is case-insensitive on the WHERE keyword.

    This is a deliberately simple rewriter — it does NOT parse SQL. It
    works for the kinds of statements the codebase generates (single
    SELECT / UPDATE / DELETE with at most one WHERE). For anything more
    complex (subqueries, CTEs) the caller should write the tenant_id
    filter explicitly.
    """
    sql_stripped = sql.strip()
    where_match = _WHERE_RE.search(sql_stripped)
    if where_match:
        # Insert "AND tenant_id = <id>" right after the WHERE keyword.
        end = where_match.end()
        return (
            sql_stripped[:end]
            + f" tenant_id = {int(tenant_id)} AND "
            + sql_stripped[end:]
        )

    # No WHERE clause — find the earliest trailing keyword and inject before it.
    earliest_idx = len(sql_stripped)
    earliest_kw = None
    upper = sql_stripped.upper()
    for kw in _TRAILING_KEYWORDS:
        # Use word-boundary regex so "ORDER BY" doesn't match "REORDER BY"
        idx = re.search(r"\b" + re.escape(kw) + r"\b", upper)
        if idx and idx.start() < earliest_idx:
            earliest_idx = idx.start()
            earliest_kw = kw

    if earliest_kw is None:
        # No trailing keyword — just append "WHERE tenant_id = <id>"
        # Handle trailing semicolon gracefully.
        has_semicolon = sql_stripped.endswith(";")
        body = sql_stripped[:-1].rstrip() if has_semicolon else sql_stripped
        new_sql = f"{body} WHERE tenant_id = {int(tenant_id)}"
        return new_sql + ";" if has_semicolon else new_sql

    # Insert "WHERE tenant_id = <id>" before the trailing keyword.
    return (
        sql_stripped[:earliest_idx]
        + f"WHERE tenant_id = {int(tenant_id)} "
        + sql_stripped[earliest_idx:]
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def tenant_query(
    sql: str,
    params: Optional[Sequence[Any]] = None,
    fetch: str = "all",
) -> Union[List[Dict[str, Any]], Optional[Dict[str, Any]], int]:
    """Execute ``sql`` with auto-injected ``tenant_id`` filtering.

    Args:
        sql: SELECT / UPDATE / DELETE / INSERT-…-SELECT statement. If it
            contains a WHERE clause, ``AND tenant_id = ?`` is inserted
            immediately after WHERE. If not, ``WHERE tenant_id = ?`` is
            inserted before ORDER BY / GROUP BY / LIMIT / etc.
        params: bind parameters for the original SQL (without the tenant_id).
        fetch: 'all' (default) → return list of dicts; 'one' → return a
            single dict or None; 'none' → return rowcount (for UPDATE/DELETE).

    Returns:
        - For SELECT with fetch='all': ``list[dict]``
        - For SELECT with fetch='one': ``dict | None``
        - For UPDATE/DELETE (fetch='none'): ``int`` rowcount
    """
    tenant_id = get_current_tenant_id()
    rewritten = _inject_tenant_filter(sql, tenant_id)
    bind_params = list(params) if params else []

    log.debug("tenant_query (tenant=%d): %s | params=%s",
              tenant_id, rewritten, bind_params)

    with get_connection() as conn:
        cur = conn.execute(rewritten, bind_params)
        if fetch == "all":
            rows = cur.fetchall()
            return [dict(r) for r in rows]
        if fetch == "one":
            row = cur.fetchone()
            return dict(row) if row else None
        if fetch == "none":
            return cur.rowcount
        raise ValueError(
            f"fetch must be 'all', 'one', or 'none' — got {fetch!r}"
        )


def tenant_insert(table: str, data: Dict[str, Any]) -> int:
    """INSERT a single row into ``table`` with auto-injected ``tenant_id``.

    Args:
        table: target table name (must be a tenant-scoped table — see
            ``MULTI_TENANT_DESIGN.md`` §4.2).
        data: column → value dict. Must NOT already contain ``tenant_id``;
            if it does, the existing value is overwritten with the
            current tenant.

    Returns:
        The new row's id (``lastrowid``).
    """
    if not isinstance(data, dict) or not data:
        raise ValueError("data must be a non-empty dict")

    tenant_id = get_current_tenant_id()
    cols = list(data.keys()) + ["tenant_id"]
    vals = list(data.values()) + [tenant_id]
    placeholders = ", ".join("?" for _ in cols)
    col_list = ", ".join(cols)

    sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"
    log.debug("tenant_insert (tenant=%d): %s | vals=%s",
              tenant_id, sql, vals)

    with get_connection() as conn:
        cur = conn.execute(sql, vals)
        return cur.lastrowid


def tenant_insert_many(table: str, rows: List[Dict[str, Any]]) -> List[int]:
    """Bulk INSERT multiple rows. All get the same tenant_id (current context).

    Args:
        table: target table.
        rows: list of column → value dicts. All must have the same keys.

    Returns:
        List of new row ids (one per row).
    """
    if not rows:
        return []
    tenant_id = get_current_tenant_id()
    # Use the keys of the first row (assume uniformity)
    base_cols = list(rows[0].keys())
    cols = base_cols + ["tenant_id"]
    placeholders = ", ".join("?" for _ in cols)
    col_list = ", ".join(cols)
    sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"

    ids: List[int] = []
    with get_connection() as conn:
        for r in rows:
            vals = [r[c] for c in base_cols] + [tenant_id]
            cur = conn.execute(sql, vals)
            ids.append(cur.lastrowid)
    return ids


def tenant_update(
    table: str,
    set_dict: Dict[str, Any],
    where_dict: Dict[str, Any],
) -> int:
    """UPDATE rows in ``table`` with auto-appended ``AND tenant_id = ?``.

    Args:
        table: target table.
        set_dict: column → new value.
        where_dict: column → value filters (joined by AND).

    Returns:
        rowcount of updated rows.
    """
    if not set_dict:
        raise ValueError("set_dict must not be empty")
    tenant_id = get_current_tenant_id()
    set_clause = ", ".join(f"{k} = ?" for k in set_dict)
    where_parts = [f"{k} = ?" for k in where_dict] + [f"tenant_id = ?"]
    where_clause = " AND ".join(where_parts)
    sql = f"UPDATE {table} SET {set_clause} WHERE {where_clause}"
    vals = list(set_dict.values()) + list(where_dict.values()) + [tenant_id]

    log.debug("tenant_update (tenant=%d): %s | vals=%s",
              tenant_id, sql, vals)
    with get_connection() as conn:
        cur = conn.execute(sql, vals)
        return cur.rowcount


def tenant_delete(table: str, where_dict: Dict[str, Any]) -> int:
    """DELETE rows in ``table`` with auto-appended ``AND tenant_id = ?``.

    Args:
        table: target table.
        where_dict: column → value filters (joined by AND).

    Returns:
        rowcount of deleted rows.
    """
    tenant_id = get_current_tenant_id()
    where_parts = [f"{k} = ?" for k in where_dict] + [f"tenant_id = ?"]
    where_clause = " AND ".join(where_parts)
    sql = f"DELETE FROM {table} WHERE {where_clause}"
    vals = list(where_dict.values()) + [tenant_id]

    log.debug("tenant_delete (tenant=%d): %s | vals=%s",
              tenant_id, sql, vals)
    with get_connection() as conn:
        cur = conn.execute(sql, vals)
        return cur.rowcount


def tenant_count(
    table: str,
    where_dict: Optional[Dict[str, Any]] = None,
) -> int:
    """COUNT(*) rows in ``table`` for the current tenant.

    Args:
        table: target table.
        where_dict: optional column → value filters (joined by AND).

    Returns:
        row count for the current tenant (matching where_dict if given).
    """
    tenant_id = get_current_tenant_id()
    where_parts = [f"tenant_id = ?"]
    vals: List[Any] = [tenant_id]
    if where_dict:
        where_parts.extend(f"{k} = ?" for k in where_dict)
        vals.extend(where_dict.values())
    where_clause = " AND ".join(where_parts)
    sql = f"SELECT COUNT(*) AS cnt FROM {table} WHERE {where_clause}"

    with get_connection() as conn:
        row = conn.execute(sql, vals).fetchone()
        return int(row["cnt"]) if row else 0


__all__ = [
    "tenant_query",
    "tenant_insert",
    "tenant_insert_many",
    "tenant_update",
    "tenant_delete",
    "tenant_count",
]
