"""
JTech Tally Bridge - Construction project accounting

Project-wise cost tracking for construction businesses.

Features:
- Define projects (with budget, customer, start/end dates)
- Tag vouchers to projects
- Track project-wise: revenue, costs (material, labour, subcontractor, overheads)
- Calculate project profitability
- Track work-in-progress (WIP)
- Compare actual vs budget per project

Tier: Enterprise (construction_project_accounting feature)

IMPLEMENTATION STATUS: Partial
- Project master table created
- Project tagging on vouchers (uses cost_centre field as project)
- Reports query existing data
- Budget tracking TODO (extends budgets table)
"""

from datetime import date, datetime
from typing import Optional, List

from storage.database import get_connection, _column_exists
from storage.repositories.voucher_repo import save_report_snapshot
from core.company_context import get_current_company_id
from config.logging_config import get_logger

log = get_logger(__name__)


def ensure_projects_table():
    """Create construction_projects table."""

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS construction_projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL,
                project_name TEXT NOT NULL,
                project_code TEXT,
                customer TEXT,
                location TEXT,
                start_date TEXT,
                end_date TEXT,
                contract_value REAL,
                budget_material REAL DEFAULT 0,
                budget_labour REAL DEFAULT 0,
                budget_subcontractor REAL DEFAULT 0,
                budget_overheads REAL DEFAULT 0,
                status TEXT DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(company_id, project_name),
                FOREIGN KEY(company_id) REFERENCES companies(id)
            )
        """)


def create_project(company_id: int, project_name: str,
                    customer: str = None, location: str = None,
                    start_date: str = None, end_date: str = None,
                    contract_value: float = 0,
                    budget_material: float = 0,
                    budget_labour: float = 0,
                    budget_subcontractor: float = 0,
                    budget_overheads: float = 0) -> int:
    """Create a new construction project."""

    ensure_projects_table()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO construction_projects
            (company_id, project_name, customer, location,
             start_date, end_date, contract_value,
             budget_material, budget_labour,
             budget_subcontractor, budget_overheads)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (company_id, project_name, customer, location,
             start_date, end_date, contract_value,
             budget_material, budget_labour,
             budget_subcontractor, budget_overheads),
        )
        return cur.lastrowid


def list_projects(status: str = None):
    """List all projects."""

    ensure_projects_table()
    company_id = get_current_company_id()

    sql = "SELECT * FROM construction_projects WHERE company_id = ?"
    params = [company_id]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY project_name"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def generate_project_report(project_name: str = None,
                              as_on: date = None) -> dict:
    """Generate project-wise cost + profitability report."""

    ensure_projects_table()
    company_id = get_current_company_id()
    as_on = as_on or date.today()
    as_on_str = as_on.strftime("%Y%m%d")

    projects = list_projects()
    if project_name:
        projects = [p for p in projects if p["project_name"] == project_name]

    # For each project, get actual costs from vouchers tagged with this project
    # We use cost_centre column (if populated) to identify project-tagged vouchers
    # For now, we use the party field (simplified)

    project_reports = []
    for p in projects:
        with get_connection() as conn:
            # Get vouchers where narration or party mentions the project
            rows = conn.execute(
                """
                SELECT v.id, v.voucher_type, v.voucher_number, v.voucher_date,
                       v.party, v.amount, v.narration
                FROM vouchers v
                WHERE v.company_id = ?
                  AND v.voucher_date <= ?
                  AND (v.party LIKE ? OR v.narration LIKE ?)
                ORDER BY v.voucher_date
                """,
                (company_id, as_on_str,
                 f"%{p['project_name']}%",
                 f"%{p['project_name']}%"),
            ).fetchall()

        material_cost = 0
        labour_cost = 0
        subcontractor_cost = 0
        overhead_cost = 0
        revenue = 0

        for r in rows:
            r = dict(r)
            amount = abs(r["amount"] or 0)
            narration = (r.get("narration") or "").lower()

            if r["voucher_type"] == "Sales" or "invoice" in narration:
                revenue += amount
            elif "material" in narration:
                material_cost += amount
            elif "labour" in narration or "labor" in narration:
                labour_cost += amount
            elif "subcontract" in narration:
                subcontractor_cost += amount
            else:
                overhead_cost += amount

        total_cost = material_cost + labour_cost + subcontractor_cost + overhead_cost
        profit = revenue - total_cost

        # Budget vs actual
        budget_total = (p["budget_material"] + p["budget_labour"] +
                        p["budget_subcontractor"] + p["budget_overheads"])

        project_reports.append({
            "project_name": p["project_name"],
            "customer": p["customer"],
            "location": p["location"],
            "contract_value": p["contract_value"],
            "status": p["status"],
            "actuals": {
                "revenue": round(revenue, 2),
                "material_cost": round(material_cost, 2),
                "labour_cost": round(labour_cost, 2),
                "subcontractor_cost": round(subcontractor_cost, 2),
                "overhead_cost": round(overhead_cost, 2),
                "total_cost": round(total_cost, 2),
                "profit": round(profit, 2),
                "margin_pct": round((profit / revenue * 100) if revenue else 0, 2),
            },
            "budget": {
                "material": p["budget_material"],
                "labour": p["budget_labour"],
                "subcontractor": p["budget_subcontractor"],
                "overheads": p["budget_overheads"],
                "total": budget_total,
            },
            "variance": {
                "material": round(material_cost - p["budget_material"], 2),
                "labour": round(labour_cost - p["budget_labour"], 2),
                "subcontractor": round(
                    subcontractor_cost - p["budget_subcontractor"], 2
                ),
                "overheads": round(overhead_cost - p["budget_overheads"], 2),
            },
            "voucher_count": len(rows),
        })

    result = {
        "company_id": company_id,
        "as_on": as_on.isoformat(),
        "filter_project": project_name,
        "total_projects": len(project_reports),
        "projects": project_reports,
        "totals": {
            "total_revenue": round(sum(p["actuals"]["revenue"] for p in project_reports), 2),
            "total_cost": round(sum(p["actuals"]["total_cost"] for p in project_reports), 2),
            "total_profit": round(sum(p["actuals"]["profit"] for p in project_reports), 2),
        },
        "note": (
            "Project tagging uses party/narration match. For precise tracking, "
            "add a 'project' column to vouchers and tag each voucher explicitly."
        ),
    }

    save_report_snapshot(
        company_id=company_id,
        report_type="construction_project_report",
        result=result,
        params={"project": project_name, "as_on": as_on.isoformat()},
    )
    return result
