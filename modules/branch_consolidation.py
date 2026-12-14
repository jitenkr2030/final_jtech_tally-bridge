"""
JTech Tally Bridge - Branch consolidation + job costing + leave encashment

Combined module of accounting extras that don't justify a standalone file:

  * **Branch consolidation** — accept trial balances / P&Ls / balance
    sheets by branch, return consolidated with inter-branch eliminations.
  * **Job costing** — compute cost for a single job/work order
    (standalone version of `industries.manufacturing.job_costing`).
  * **Leave encashment** — HR accounting: encash unused leave days
    and build a payment voucher.

Storage: all functions are stateless / pure — callers pass data in.
No DB schema changes required.

Tier: Enterprise
Feature flag: multi_branch_consolidation / job_costing / leave_encashment
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _parse_date(value: Any) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


# ============================================================================
# Branch consolidation
# ============================================================================

def eliminate_inter_branch_transactions(transactions: List[Dict]) -> Dict[str, Any]:
    """
    Cancel out transactions between branches (debit one = credit other).

    Each transaction: {from_branch, to_branch, ledger, amount, voucher_number}

    For each pair (from_branch, to_branch) + ledger, the smaller of the
    two directional sums is eliminated (offset).

    Returns:
        {"eliminated": [...], "unmatched": [...],
         "total_eliminated_amount": float}
    """

    # Group by (from_branch, to_branch, ledger)
    pairs: Dict[Tuple[str, str, str], float] = {}
    for txn in transactions:
        key = (txn.get("from_branch", ""), txn.get("to_branch", ""),
               txn.get("ledger", ""))
        pairs[key] = pairs.get(key, 0.0) + _to_float(txn.get("amount"))

    # For each (A→B, ledger) and (B→A, ledger) pair, net them
    eliminated: List[Dict[str, Any]] = []
    unmatched: List[Dict[str, Any]] = []
    seen_keys = set()
    total_eliminated = 0.0

    for (src, dst, ledger), amt in pairs.items():
        reverse_key = (dst, src, ledger)
        forward_key = (src, dst, ledger)
        if forward_key in seen_keys or reverse_key in seen_keys:
            continue
        reverse_amt = pairs.get(reverse_key, 0.0)
        if reverse_amt == 0:
            unmatched.append({
                "from_branch": src, "to_branch": dst,
                "ledger": ledger, "amount": round(amt, 2),
            })
            seen_keys.add(forward_key)
            continue

        eliminated_amt = min(amt, reverse_amt)
        net = amt - reverse_amt
        eliminated.append({
            "from_branch": src, "to_branch": dst,
            "ledger": ledger,
            "forward_amount": round(amt, 2),
            "reverse_amount": round(reverse_amt, 2),
            "eliminated_amount": round(eliminated_amt, 2),
            "net_remaining": round(net, 2),
            "net_direction": ("forward" if net > 0 else "reverse" if net < 0 else "balanced"),
        })
        total_eliminated = round(total_eliminated + eliminated_amt, 2)
        seen_keys.add(forward_key)
        seen_keys.add(reverse_key)

    return {
        "eliminated": eliminated,
        "unmatched": unmatched,
        "total_eliminated_amount": total_eliminated,
    }


@requires_feature("multi_branch_consolidation")
def consolidate_branches(branch_trial_balances: List[Dict]) -> Dict[str, Any]:
    """
    Consolidate trial balances across branches.

    Each TB: {branch, as_on, accounts: [ {ledger, debit, credit} ]}

    Returns:
        {"branches": [...],
         "consolidated_tb": [ {ledger, debit, credit} ... ],
         "eliminations": {...},
         "totals": {total_debit, total_credit}}
    """

    consolidated: Dict[str, Dict[str, float]] = {}
    branches: List[str] = []
    inter_branch_txns: List[Dict[str, Any]] = []

    for tb in branch_trial_balances:
        branch = tb.get("branch", "")
        branches.append(branch)
        for acct in tb.get("accounts", []):
            ledger = acct.get("ledger", "")
            debit = _to_float(acct.get("debit"))
            credit = _to_float(acct.get("credit"))

            # If the ledger name encodes an inter-branch payable/receivable
            # (e.g. "Branch A/C - Mumbai") mark it for elimination.
            if "branch" in ledger.lower() and any(
                b in ledger for b in branches if b != branch
            ):
                inter_branch_txns.append({
                    "from_branch": branch,
                    "to_branch": next((b for b in branches if b in ledger and b != branch), ""),
                    "ledger": ledger,
                    "amount": debit - credit,
                })

            slot = consolidated.setdefault(ledger, {"debit": 0.0, "credit": 0.0})
            slot["debit"] = round(slot["debit"] + debit, 2)
            slot["credit"] = round(slot["credit"] + credit, 2)

    eliminations = eliminate_inter_branch_transactions(inter_branch_txns)
    # Apply eliminations (zero out the smaller side)
    for elim in eliminations.get("eliminated", []):
        ledger = elim["ledger"]
        slot = consolidated.get(ledger, {"debit": 0.0, "credit": 0.0})
        elim_amt = elim["eliminated_amount"]
        if slot["debit"] >= slot["credit"]:
            slot["debit"] = round(max(slot["debit"] - elim_amt, 0.0), 2)
        else:
            slot["credit"] = round(max(slot["credit"] - elim_amt, 0.0), 2)

    consolidated_rows = [
        {"ledger": ledger,
         "debit": round(v["debit"], 2),
         "credit": round(v["credit"], 2)}
        for ledger, v in sorted(consolidated.items())
    ]
    total_debit = round(sum(r["debit"] for r in consolidated_rows), 2)
    total_credit = round(sum(r["credit"] for r in consolidated_rows), 2)

    return {
        "branches": branches,
        "consolidated_tb": consolidated_rows,
        "eliminations": eliminations,
        "totals": {
            "total_debit": total_debit,
            "total_credit": total_credit,
            "balanced": abs(total_debit - total_credit) < 0.05,
        },
    }


@requires_feature("multi_branch_consolidation")
def generate_consolidated_pnl(branch_pnls: List[Dict]) -> Dict[str, Any]:
    """
    Aggregate P&Ls across branches.

    Each branch P&L: {branch, period, line_items: [ {particular, amount} ]}
    Positive = income, negative = expense (or use sign in 'type').
    """

    consolidated: Dict[str, float] = {}
    branches: List[str] = []
    for pnl in branch_pnls:
        branches.append(pnl.get("branch", ""))
        for line in pnl.get("line_items", []):
            key = line.get("particular", "")
            amount = _to_float(line.get("amount"))
            consolidated[key] = round(consolidated.get(key, 0.0) + amount, 2)

    rows = [{"particular": k, "amount": v}
            for k, v in sorted(consolidated.items())]
    total_income = round(sum(v for v in consolidated.values() if v > 0), 2)
    total_expense = round(sum(-v for v in consolidated.values() if v < 0), 2)
    return {
        "branches": branches,
        "line_items": rows,
        "total_income": total_income,
        "total_expense": total_expense,
        "net_profit": round(total_income - total_expense, 2),
    }


@requires_feature("multi_branch_consolidation")
def generate_consolidated_balance_sheet(branch_bss: List[Dict]) -> Dict[str, Any]:
    """
    Aggregate balance sheets across branches.

    Each branch BS: {branch, as_on,
                     assets: [ {ledger, amount} ],
                     liabilities: [ {ledger, amount} ]}
    """

    assets: Dict[str, float] = {}
    liabilities: Dict[str, float] = {}
    branches: List[str] = []

    for bs in branch_bss:
        branches.append(bs.get("branch", ""))
        for line in bs.get("assets", []):
            key = line.get("ledger", "")
            assets[key] = round(assets.get(key, 0.0) + _to_float(line.get("amount")), 2)
        for line in bs.get("liabilities", []):
            key = line.get("ledger", "")
            liabilities[key] = round(liabilities.get(key, 0.0) + _to_float(line.get("amount")), 2)

    asset_rows = [{"ledger": k, "amount": v} for k, v in sorted(assets.items())]
    liab_rows = [{"ledger": k, "amount": v} for k, v in sorted(liabilities.items())]
    total_assets = round(sum(assets.values()), 2)
    total_liabilities = round(sum(liabilities.values()), 2)
    return {
        "branches": branches,
        "assets": asset_rows,
        "liabilities": liab_rows,
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "balanced": abs(total_assets - total_liabilities) < 0.05,
    }


# ============================================================================
# Job costing
# ============================================================================

@requires_feature("job_costing")
def compute_job_cost(job_id: str, materials: List[Dict],
                     labour: List[Dict], overheads: List[Dict],
                     machine_hours: float, overhead_rate: float,
                     quoted_price: float = 0.0,
                     customer: str = "") -> Dict[str, Any]:
    """
    Standalone job costing (mirrors industries.manufacturing.job_costing
    but without the industry_manufacturing feature gate).

    Args:
        job_id: job / work-order identifier
        materials: [{item, qty, rate, amount?}]
        labour:   [{worker, hours, rate, amount?}]
        overheads: [{description, amount}] (already in currency)
        machine_hours: total machine hours
        overhead_rate: ₹ per machine-hour (factory overhead applied)
        quoted_price: customer quote (for profit/loss calc)

    Returns:
        {"job_id", "customer",
         "materials_total", "labour_total", "overheads_total",
         "machine_hours", "overhead_rate",
         "total_job_cost", "quoted_price",
         "profit_loss", "margin_pct", "status",
         "cost_per_machine_hour"}
    """

    mat_rows: List[Dict[str, Any]] = []
    mat_total = 0.0
    for m in materials:
        qty = _to_float(m.get("qty"))
        rate = _to_float(m.get("rate"))
        amt = _to_float(m.get("amount")) or round(qty * rate, 2)
        mat_rows.append({
            "item": m.get("item", ""), "qty": qty,
            "rate": rate, "amount": amt,
        })
        mat_total = round(mat_total + amt, 2)

    lab_rows: List[Dict[str, Any]] = []
    lab_total = 0.0
    for l in labour:
        hrs = _to_float(l.get("hours"))
        rate = _to_float(l.get("rate"))
        amt = _to_float(l.get("amount")) or round(hrs * rate, 2)
        lab_rows.append({
            "worker": l.get("worker", ""), "hours": hrs,
            "rate": rate, "amount": amt,
        })
        lab_total = round(lab_total + amt, 2)

    ov_rows: List[Dict[str, Any]] = []
    ov_total = 0.0
    for o in overheads:
        amt = round(_to_float(o.get("amount")), 2)
        ov_rows.append({"description": o.get("description", ""), "amount": amt})
        ov_total = round(ov_total + amt, 2)

    applied_overhead = round(machine_hours * overhead_rate, 2)
    total_cost = round(mat_total + lab_total + ov_total + applied_overhead, 2)
    profit = round(quoted_price - total_cost, 2) if quoted_price else 0.0
    margin_pct = round(profit / quoted_price * 100, 2) if quoted_price else 0.0
    status = ("profitable" if profit > 0
              else "loss" if profit < 0 else "breakeven")

    return {
        "job_id": job_id,
        "customer": customer,
        "materials": mat_rows,
        "labour": lab_rows,
        "overheads": ov_rows,
        "materials_total": mat_total,
        "labour_total": lab_total,
        "overheads_total": ov_total,
        "machine_hours": machine_hours,
        "overhead_rate_per_hour": overhead_rate,
        "overhead_applied": applied_overhead,
        "total_job_cost": total_cost,
        "quoted_price": round(quoted_price, 2),
        "profit_loss": profit,
        "margin_pct": margin_pct,
        "status": status,
        "cost_per_machine_hour": (
            round(total_cost / machine_hours, 2) if machine_hours else 0.0
        ),
    }


# ============================================================================
# Leave encashment
# ============================================================================

@requires_feature("leave_encashment")
def compute_leave_encashment(employee_id: str, leave_balance_days: float,
                              basic_salary: float, encash_days: float,
                              working_days_per_month: int = 30) -> Dict[str, Any]:
    """
    Compute leave encashment amount for an employee.

    Formula (standard Indian payroll practice):
        encashment = (basic_salary / working_days_per_month) × encash_days

    Args:
        employee_id: employee identifier
        leave_balance_days: total leave balance available
        basic_salary: monthly basic salary
        encash_days: number of days being encashed
        working_days_per_month: divisor (default 30)

    Returns:
        {"employee_id", "leave_balance_days", "encash_days",
         "basic_salary", "per_day_rate", "encashment_amount",
         "leave_balance_after"}
    """

    basic = _to_float(basic_salary)
    balance = _to_float(leave_balance_days)
    encash = min(_to_float(encash_days), balance)
    days = int(working_days_per_month) or 30

    per_day_rate = round(basic / days, 2)
    encashment_amount = round(per_day_rate * encash, 2)

    return {
        "employee_id": employee_id,
        "leave_balance_days": balance,
        "encash_days": encash,
        "basic_salary": basic,
        "working_days_per_month": days,
        "per_day_rate": per_day_rate,
        "encashment_amount": encashment_amount,
        "leave_balance_after": round(balance - encash, 2),
        "formula": f"({basic} / {days}) × {encash}",
    }


@requires_feature("leave_encashment")
def generate_leave_encashment_voucher(employee_id: str, amount: float,
                                       date: Any,
                                       write_to_tally: bool = False,
                                       employee_name: str = "",
                                       payment_ledger: str = "Bank A/C",
                                       encashment_expense_ledger: str = "Leave Encashment Expense") -> Dict[str, Any]:
    """
    Build a payment voucher for leave encashment.

    The voucher dict is compatible with `core.tally_writer.create_voucher()`.

    Args:
        employee_id: employee identifier
        amount: encashment amount (INR)
        date: payment date
        write_to_tally: if True, attempt to push the voucher to Tally
        employee_name: optional display name
        payment_ledger: bank/cash ledger to credit
        encashment_expense_ledger: ledger to debit

    Returns:
        {"voucher": {...}, "write_result": {...} (only if write_to_tally=True)}
    """

    d = _parse_date(date) or datetime.now().date()
    amt = round(_to_float(amount), 2)
    party = employee_name or employee_id

    voucher = {
        "voucher_type": "Payment",
        "voucher_number": f"LE-{employee_id}-{d.strftime('%Y%m%d')}",
        "voucher_date": d.strftime("%Y%m%d"),
        "party": party,
        "narration": f"Leave encashment payment to {party} ({employee_id})",
        "amount": amt,
        "ledger_allocations": [
            {"ledger": encashment_expense_ledger, "amount": amt},
            {"ledger": payment_ledger, "amount": -amt},
        ],
        "inventory_allocations": [],
    }

    result: Dict[str, Any] = {"voucher": voucher}
    if write_to_tally:
        try:
            from core.feature_flags import check_feature
            check_feature("tally_writeback")
            from core.tally_writer import create_voucher
            result["write_result"] = create_voucher(
                voucher, dry_run=False, confirm=False,
            )
        except Exception as exc:
            result["write_result"] = {"success": False, "errors": [str(exc)]}
            log.error("Leave encashment voucher write failed: %s", exc)

    return result
