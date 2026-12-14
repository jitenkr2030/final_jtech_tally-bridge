"""
JTech Tally Bridge - Manufacturing industry vertical

Manufacturing & production features:
  - BOM (Bill of Materials) management
  - Job costing (per job/work order)
  - WIP (Work-in-Progress) tracking
  - Machine-hour costing
  - Production order management
  - Yield and scrap tracking
  - Standard cost vs actual cost variance

Tier: Enterprise (industry_manufacturing feature flag)
Market: 2L+ manufacturers in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_manufacturing")
def manage_bom(finished_good: str,
               components: List[Dict],
               labour_cost: float = 0.0,
               overhead_rate_per_hour: float = 0.0,
               machine_hours: float = 0.0) -> Dict:
    """
    Create / validate Bill of Materials for a finished good.

    components: [{item, qty, rate, unit}]
    labour_cost: total direct labour cost
    overhead_rate_per_hour: factory overhead applied per machine hour
    machine_hours: total machine hours for one unit of FG
    """

    material_cost = 0.0
    bom_lines = []
    for c in components:
        qty = float(c.get("qty", 0) or 0)
        rate = float(c.get("rate", 0) or 0)
        line_amt = qty * rate
        material_cost += line_amt
        bom_lines.append({
            "component": c.get("item", ""),
            "qty": qty,
            "unit": c.get("unit", "nos"),
            "rate": rate,
            "amount": line_amt,
        })

    overhead_cost = overhead_rate_per_hour * machine_hours
    total_standard_cost = material_cost + labour_cost + overhead_cost

    return {
        "finished_good": finished_good,
        "bom_lines": bom_lines,
        "material_cost": round(material_cost, 2),
        "labour_cost": round(labour_cost, 2),
        "overhead_cost": round(overhead_cost, 2),
        "machine_hours": machine_hours,
        "total_standard_cost": round(total_standard_cost, 2),
        "cost_per_unit": round(total_standard_cost, 2),
        "bom_date": date.today().isoformat(),
        "component_count": len(bom_lines),
    }


@requires_feature("industry_manufacturing")
def job_costing(job_id: str,
                job_name: str,
                customer: str,
                direct_materials: List[Dict],
                direct_labour: List[Dict],
                machine_hours: float,
                overhead_rate: float = 200.0,
                quoted_price: float = 0.0) -> Dict:
    """
    Compute cost for a specific job/work order.

    direct_materials: [{item, qty, rate, amount}]
    direct_labour: [{worker, hours, rate, amount}]
    overhead_rate: ₹ per machine-hour (factory overhead applied)
    quoted_price: customer quote (for profit/loss calc)
    """

    material_total = sum(float(m.get("amount", 0) or 0) for m in direct_materials)
    labour_total = sum(float(l.get("amount", 0) or 0) for l in direct_labour)
    overhead_total = machine_hours * overhead_rate

    total_cost = material_total + labour_total + overhead_total
    profit = quoted_price - total_cost if quoted_price else 0
    margin_pct = (profit / quoted_price * 100) if quoted_price else 0

    return {
        "job_id": job_id,
        "job_name": job_name,
        "customer": customer,
        "cost_breakup": {
            "direct_materials": round(material_total, 2),
            "direct_labour": round(labour_total, 2),
            "machine_hours": machine_hours,
            "overhead_applied": round(overhead_total, 2),
            "overhead_rate_per_hour": overhead_rate,
        },
        "total_job_cost": round(total_cost, 2),
        "quoted_price": round(quoted_price, 2),
        "profit_loss": round(profit, 2),
        "margin_pct": round(margin_pct, 2),
        "status": "profitable" if profit > 0 else "loss" if profit < 0 else "breakeven",
        "cost_per_machine_hour": round(total_cost / machine_hours, 2) if machine_hours else 0,
    }


@requires_feature("industry_manufacturing")
def wip_tracking(production_orders: List[Dict]) -> Dict:
    """
    Track Work-in-Progress status.

    Each production order:
      - order_id, finished_good, target_qty, completed_qty
      - material_issued_value, material_consumed_value
      - labour_hours, machine_hours
      - status: not_started/in_progress/completed/held
    """

    summary = {
        "total_orders": len(production_orders),
        "status_breakup": {},
        "wip_value": 0.0,
        "completed_value": 0.0,
        "material_in_wip": 0.0,
        "labour_in_wip": 0.0,
        "overhead_in_wip": 0.0,
        "orders": [],
    }

    for po in production_orders:
        oid = po.get("order_id", "")
        fg = po.get("finished_good", "")
        target = float(po.get("target_qty", 0) or 0)
        completed = float(po.get("completed_qty", 0) or 0)
        status = po.get("status", "in_progress")
        completion_pct = (completed / target * 100) if target else 0

        # WIP = material consumed for partial completion + labour + overhead
        mat_issued = float(po.get("material_issued_value", 0) or 0)
        mat_consumed = float(po.get("material_consumed_value", 0) or 0)
        labour_hrs = float(po.get("labour_hours", 0) or 0)
        mach_hrs = float(po.get("machine_hours", 0) or 0)
        labour_rate = float(po.get("labour_rate", 100) or 100)
        overhead_rate = float(po.get("overhead_rate", 200) or 200)

        wip_mat = mat_consumed * (1 - completion_pct / 100) if status != "completed" else 0
        wip_labour = labour_hrs * labour_rate * (1 - completion_pct / 100) if status != "completed" else 0
        wip_overhead = mach_hrs * overhead_rate * (1 - completion_pct / 100) if status != "completed" else 0
        wip_value = wip_mat + wip_labour + wip_overhead

        completed_value = mat_consumed * (completion_pct / 100) + (
            labour_hrs * labour_rate + mach_hrs * overhead_rate
        ) * (completion_pct / 100)

        summary["status_breakup"][status] = summary["status_breakup"].get(status, 0) + 1
        summary["wip_value"] += wip_value
        summary["completed_value"] += completed_value
        summary["material_in_wip"] += wip_mat
        summary["labour_in_wip"] += wip_labour
        summary["overhead_in_wip"] += wip_overhead

        summary["orders"].append({
            "order_id": oid,
            "finished_good": fg,
            "target_qty": target,
            "completed_qty": completed,
            "completion_pct": round(completion_pct, 2),
            "status": status,
            "wip_value": round(wip_value, 2),
            "completed_value": round(completed_value, 2),
            "pending_value": round(wip_value, 2),
        })

    summary["wip_value"] = round(summary["wip_value"], 2)
    summary["completed_value"] = round(summary["completed_value"], 2)
    summary["material_in_wip"] = round(summary["material_in_wip"], 2)
    summary["labour_in_wip"] = round(summary["labour_in_wip"], 2)
    summary["overhead_in_wip"] = round(summary["overhead_in_wip"], 2)
    summary["total_production_value"] = round(summary["wip_value"] + summary["completed_value"], 2)

    return summary


@requires_feature("industry_manufacturing")
def machine_hour_costing(machine_logs: List[Dict],
                         machine_rates: Dict[str, float] = None) -> Dict:
    """
    Compute machine-hour costing across factory.

    machine_logs: [{machine_id, date, run_hours, idle_hours, job_id, operator}]
    machine_rates: {machine_id: ₹/hour} (default ₹200/hr)
    """

    rates = machine_rates or {}
    by_machine = {}
    by_job = {}
    total_cost = 0.0
    total_run_hours = 0.0
    total_idle_hours = 0.0

    for log in machine_logs:
        mid = log.get("machine_id", "M001")
        run_hrs = float(log.get("run_hours", 0) or 0)
        idle_hrs = float(log.get("idle_hours", 0) or 0)
        rate = float(rates.get(mid, 200.0))
        cost = run_hrs * rate
        job = log.get("job_id", "Unallocated")

        m = by_machine.setdefault(mid, {
            "machine_id": mid,
            "run_hours": 0.0,
            "idle_hours": 0.0,
            "cost": 0.0,
            "utilization_pct": 0.0,
        })
        m["run_hours"] += run_hrs
        m["idle_hours"] += idle_hrs
        m["cost"] += cost

        j = by_job.setdefault(job, {
            "job_id": job,
            "machine_hours": 0.0,
            "cost": 0.0,
        })
        j["machine_hours"] += run_hrs
        j["cost"] += cost

        total_cost += cost
        total_run_hours += run_hrs
        total_idle_hours += idle_hrs

    # Compute utilization
    for m in by_machine.values():
        total = m["run_hours"] + m["idle_hours"]
        m["utilization_pct"] = round(m["run_hours"] / total * 100, 2) if total else 0
        m["cost"] = round(m["cost"], 2)

    for j in by_job.values():
        j["cost"] = round(j["cost"], 2)

    return {
        "total_machines": len(by_machine),
        "total_jobs": len(by_job),
        "total_run_hours": round(total_run_hours, 2),
        "total_idle_hours": round(total_idle_hours, 2),
        "overall_utilization_pct": round(
            total_run_hours / (total_run_hours + total_idle_hours) * 100, 2
        ) if (total_run_hours + total_idle_hours) else 0,
        "total_machine_cost": round(total_cost, 2),
        "by_machine": list(by_machine.values()),
        "by_job": list(by_job.values()),
    }


@requires_feature("industry_manufacturing")
def production_order_tracker(orders: List[Dict]) -> Dict:
    """
    Track production orders with yield and scrap.

    Each order:
      - order_id, finished_good, target_qty, good_qty, scrap_qty
      - start_date, expected_completion, actual_completion
      - status
    """

    summary = {
        "total_orders": len(orders),
        "on_schedule": 0,
        "delayed": 0,
        "completed": 0,
        "in_progress": 0,
        "total_target_qty": 0.0,
        "total_good_qty": 0.0,
        "total_scrap_qty": 0.0,
        "avg_yield_pct": 0.0,
        "orders": [],
    }

    for o in orders:
        target = float(o.get("target_qty", 0) or 0)
        good = float(o.get("good_qty", 0) or 0)
        scrap = float(o.get("scrap_qty", 0) or 0)
        yield_pct = (good / target * 100) if target else 0
        scrap_pct = (scrap / (good + scrap) * 100) if (good + scrap) else 0

        summary["total_target_qty"] += target
        summary["total_good_qty"] += good
        summary["total_scrap_qty"] += scrap

        status = o.get("status", "in_progress")
        if status == "completed":
            summary["completed"] += 1
        elif status == "in_progress":
            summary["in_progress"] += 1

        # Schedule check
        expected = o.get("expected_completion", "")
        if expected and status != "completed":
            try:
                exp_date = datetime.strptime(expected[:10], "%Y-%m-%d").date()
                if date.today() > exp_date:
                    summary["delayed"] += 1
                else:
                    summary["on_schedule"] += 1
            except ValueError:
                pass

        summary["orders"].append({
            "order_id": o.get("order_id", ""),
            "finished_good": o.get("finished_good", ""),
            "target_qty": target,
            "good_qty": good,
            "scrap_qty": scrap,
            "yield_pct": round(yield_pct, 2),
            "scrap_pct": round(scrap_pct, 2),
            "status": status,
            "expected_completion": expected,
            "actual_completion": o.get("actual_completion", ""),
            "delayed": (
                date.today() > datetime.strptime(expected[:10], "%Y-%m-%d").date()
                if expected and status != "completed"
                else False
            ),
        })

    if summary["total_target_qty"]:
        summary["avg_yield_pct"] = round(
            summary["total_good_qty"] / summary["total_target_qty"] * 100, 2
        )

    return summary


@requires_feature("industry_manufacturing")
def standard_vs_actual_variance(std_costs: Dict[str, float],
                                actual_costs: Dict[str, float]) -> Dict:
    """
    Compute standard vs actual cost variance for finished goods.

    std_costs: {finished_good: standard_cost_per_unit}
    actual_costs: {finished_good: actual_cost_per_unit}
    """

    variances = []
    favorable = 0
    unfavorable = 0
    total_variance = 0.0

    all_fgs = set(list(std_costs.keys()) + list(actual_costs.keys()))
    for fg in all_fgs:
        std = float(std_costs.get(fg, 0))
        actual = float(actual_costs.get(fg, 0))
        variance = std - actual  # positive = favorable
        variance_pct = (variance / std * 100) if std else 0

        status = "favorable" if variance > 0 else "unfavorable" if variance < 0 else "on_target"
        if variance > 0:
            favorable += 1
        elif variance < 0:
            unfavorable += 1
        total_variance += variance

        variances.append({
            "finished_good": fg,
            "standard_cost": round(std, 2),
            "actual_cost": round(actual, 2),
            "variance": round(variance, 2),
            "variance_pct": round(variance_pct, 2),
            "status": status,
            "action": (
                "Investigate cost overrun" if variance < 0 else
                "Maintain efficiency" if variance > 0 else
                "On target"
            ),
        })

    return {
        "total_items": len(variances),
        "favorable": favorable,
        "unfavorable": unfavorable,
        "total_variance": round(total_variance, 2),
        "variances": sorted(variances, key=lambda x: x["variance"]),
    }


@requires_feature("industry_manufacturing")
def generate_manufacturing_dashboard(production_orders: List[Dict],
                                     machine_logs: List[Dict]) -> Dict:
    """Complete manufacturing KPI dashboard."""

    po_summary = production_order_tracker.__wrapped__(production_orders) if hasattr(production_order_tracker, "__wrapped__") else _po_raw(production_orders)
    machine_summary = machine_hour_costing.__wrapped__(machine_logs) if hasattr(machine_hour_costing, "__wrapped__") else _mh_raw(machine_logs)
    wip = wip_tracking.__wrapped__(production_orders) if hasattr(wip_tracking, "__wrapped__") else _wip_raw(production_orders)

    return {
        "production_summary": {
            "total_orders": po_summary["total_orders"],
            "completed": po_summary["completed"],
            "in_progress": po_summary["in_progress"],
            "delayed": po_summary["delayed"],
            "avg_yield_pct": po_summary["avg_yield_pct"],
        },
        "wip_summary": {
            "wip_value": wip["wip_value"],
            "completed_value": wip["completed_value"],
            "total_production_value": wip["total_production_value"],
        },
        "machine_summary": {
            "total_machines": machine_summary["total_machines"],
            "overall_utilization_pct": machine_summary["overall_utilization_pct"],
            "total_machine_cost": machine_summary["total_machine_cost"],
        },
        "alerts": _manufacturing_alerts(po_summary, wip, machine_summary),
    }


def _manufacturing_alerts(po, wip, mh):
    alerts = []
    if po["delayed"] > 0:
        alerts.append({
            "severity": "high",
            "message": f"{po['delayed']} production order(s) delayed",
        })
    if po["avg_yield_pct"] < 90:
        alerts.append({
            "severity": "high",
            "message": f"Average yield {po['avg_yield_pct']}% below 90% threshold",
        })
    if mh["overall_utilization_pct"] < 70:
        alerts.append({
            "severity": "medium",
            "message": f"Machine utilization {mh['overall_utilization_pct']}% below 70%",
        })
    if wip["wip_value"] > wip["completed_value"] * 0.5:
        alerts.append({
            "severity": "medium",
            "message": "High WIP value - review production throughput",
        })
    return alerts


def _po_raw(orders):
    """Raw version without decorator."""
    summary = {
        "total_orders": len(orders),
        "on_schedule": 0, "delayed": 0, "completed": 0, "in_progress": 0,
        "total_target_qty": 0.0, "total_good_qty": 0.0, "total_scrap_qty": 0.0,
        "avg_yield_pct": 0.0, "orders": [],
    }
    for o in orders:
        target = float(o.get("target_qty", 0) or 0)
        good = float(o.get("good_qty", 0) or 0)
        scrap = float(o.get("scrap_qty", 0) or 0)
        summary["total_target_qty"] += target
        summary["total_good_qty"] += good
        summary["total_scrap_qty"] += scrap
        status = o.get("status", "in_progress")
        if status == "completed":
            summary["completed"] += 1
        elif status == "in_progress":
            summary["in_progress"] += 1
        expected = o.get("expected_completion", "")
        if expected and status != "completed":
            try:
                exp_date = datetime.strptime(expected[:10], "%Y-%m-%d").date()
                if date.today() > exp_date:
                    summary["delayed"] += 1
                else:
                    summary["on_schedule"] += 1
            except ValueError:
                pass
    if summary["total_target_qty"]:
        summary["avg_yield_pct"] = round(
            summary["total_good_qty"] / summary["total_target_qty"] * 100, 2
        )
    return summary


def _mh_raw(machine_logs):
    total_run = sum(float(l.get("run_hours", 0) or 0) for l in machine_logs)
    total_idle = sum(float(l.get("idle_hours", 0) or 0) for l in machine_logs)
    return {
        "total_machines": len(set(l.get("machine_id", "M001") for l in machine_logs)),
        "overall_utilization_pct": round(
            total_run / (total_run + total_idle) * 100, 2
        ) if (total_run + total_idle) else 0,
        "total_machine_cost": round(total_run * 200, 2),
    }


def _wip_raw(orders):
    wip_total = 0.0
    for o in orders:
        if o.get("status") != "completed":
            mat = float(o.get("material_consumed_value", 0) or 0)
            wip_total += mat
    return {
        "wip_value": round(wip_total, 2),
        "completed_value": 0.0,
        "total_production_value": round(wip_total, 2),
    }
