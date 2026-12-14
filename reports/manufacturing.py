"""
JTech Tally Bridge - Manufacturing journal + WIP module

Builds Manufacturing Journal vouchers that:
  * Credit (consume) raw-material stock items at qty * rate
  * Debit (produce) the finished good at total cost
  * Capitalize direct labour and overhead (overhead_rate * machine_hours)
    into the FG cost

Also tracks Work-In-Progress from a list of production orders so that
material issued-but-not-yet-consumed-for-completed-FG is reported.

Tier: Enterprise
Feature flag: manufacturing_bom
"""

from datetime import date, datetime
from typing import List, Dict, Optional, Any
from xml.sax.saxutils import escape as _xml_escape

from config.logging_config import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Manufacturing Journal
# ---------------------------------------------------------------------------

def generate_manufacturing_journal(
    bom_id: int,
    qty: float,
    fg_name: str,
    components: List[Dict[str, Any]],
    labour_cost: float = 0,
    overhead_rate: float = 0,
    machine_hours: float = 0,
) -> Dict[str, Any]:
    """
    Create a Manufacturing Journal voucher for `qty` units of `fg_name`.

    Args:
        bom_id           : BOM identifier (for narration / voucher number)
        qty              : number of FG units produced
        fg_name          : finished-good stock item name (debit)
        components       : list of {item, qty, rate} raw materials consumed
        labour_cost      : direct labour capitalized into FG cost
        overhead_rate    : per-machine-hour overhead absorption rate
        machine_hours    : machine hours consumed for this batch

    Returns:
        dict with voucher_type, fg_name, output_qty, components_consumed,
        labour_cost, overhead_cost, total_fg_cost, journal_voucher_xml
    """

    if qty <= 0:
        raise ValueError("qty must be positive")
    if not fg_name:
        raise ValueError("fg_name is required")
    if not isinstance(components, list):
        raise ValueError("components must be a list of {item, qty, rate}")

    # Per-unit vs total handling: components are expected to be for the
    # full batch (qty units).  If the caller passes per-unit rates/qty
    # we still just multiply qty*rate per line.  Overhead = rate * hours.
    overhead_cost = float(overhead_rate or 0) * float(machine_hours or 0)
    labour_cost = float(labour_cost or 0)

    components_consumed: List[Dict[str, Any]] = []
    material_cost = 0.0
    for idx, comp in enumerate(components):
        item_name = (comp.get("item") or "").strip()
        if not item_name:
            item_name = f"Component-{idx + 1}"
        c_qty = float(comp.get("qty", 0) or 0)
        c_rate = float(comp.get("rate", 0) or 0)
        line_amount = round(c_qty * c_rate, 2)
        components_consumed.append({
            "item": item_name,
            "qty": c_qty,
            "rate": c_rate,
            "amount": line_amount,
        })
        material_cost += line_amount

    material_cost = round(material_cost, 2)
    total_fg_cost = round(material_cost + labour_cost + overhead_cost, 2)

    voucher_number = f"MFG-{bom_id}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
    voucher_date = date.today().strftime("%Y%m%d")

    # Build Tally-style XML voucher.  Manufacturing Journal in Tally is
    # implemented as a Stock Journal with the FG produced on the debit
    # (PLUS) side and components consumed on the credit (MINUS) side.
    journal_voucher_xml = _build_manufacturing_voucher_xml(
        voucher_number=voucher_number,
        voucher_date=voucher_date,
        fg_name=fg_name,
        fg_qty=qty,
        fg_value=total_fg_cost,
        components=components_consumed,
        labour_cost=labour_cost,
        overhead_cost=overhead_cost,
        bom_id=bom_id,
    )

    result = {
        "voucher_type": "Manufacturing Journal",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "bom_id": bom_id,
        "fg_name": fg_name,
        "output_qty": qty,
        "components_consumed": components_consumed,
        "material_cost": material_cost,
        "labour_cost": labour_cost,
        "overhead_cost": overhead_cost,
        "total_fg_cost": total_fg_cost,
        "cost_per_unit": round(total_fg_cost / qty, 2) if qty else 0,
        "journal_voucher_xml": journal_voucher_xml,
    }

    log.info(
        "Manufacturing journal built: bom=%s fg=%s qty=%s cost=%.2f "
        "(material=%.2f labour=%.2f overhead=%.2f)",
        bom_id, fg_name, qty, total_fg_cost,
        material_cost, labour_cost, overhead_cost,
    )
    return result


def _build_manufacturing_voucher_xml(
    voucher_number: str,
    voucher_date: str,
    fg_name: str,
    fg_qty: float,
    fg_value: float,
    components: List[Dict[str, Any]],
    labour_cost: float,
    overhead_cost: float,
    bom_id: int,
) -> str:
    """
    Build a Tally-compatible Stock Journal (Manufacturing) XML envelope.

    Layout:
      <ENVELOPE>
        <HEADER>...</HEADER>
        <BODY>
          <TALLYMESSAGE>
            <VOUCHER VCHTYPE="Stock Journal">
              <VOUCHERNUMBER>
              <DATE>
              <NARRATION>
              <!-- produced FG (debit / positive) -->
              <ALLINVENTORIESENTRIES.LIST>
                <STOCKITEMNAME>FG</STOCKITEMNAME>
                <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                <AMOUNT> +fg_value </AMOUNT>
              </ALLINVENTORIESENTRIES.LIST>
              <!-- consumed components (credit / negative) -->
              <ALLINVENTORIESENTRIES.LIST>
                <STOCKITEMNAME>RM</STOCKITEMNAME>
                <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
                <AMOUNT> -amount </AMOUNT>
              </ALLINVENTORIESENTRIES.LIST>
              ...
              <!-- labour / overhead ledgers as ledger allocations -->
            </VOUCHER>
          </TALLYMESSAGE>
        </BODY>
      </ENVELOPE>
    """

    lines: List[str] = []
    lines.append("<ENVELOPE>")
    lines.append("  <HEADER>")
    lines.append("    <TALLYREQUEST>Import</TALLYREQUEST>")
    lines.append("    <VERSION>1</VERSION>")
    lines.append("    <TALLYTYPE>Data</TALLYTYPE>")
    lines.append(f"    <ID>Vouchers</ID>")
    lines.append("  </HEADER>")
    lines.append("  <BODY>")
    lines.append("    <DESC>")
    lines.append("      <STATICVARIABLES>")
    lines.append("        <SVCURRENTCOMPANY></SVCURRENTCOMPANY>")
    lines.append("      </STATICVARIABLES>")
    lines.append("    </DESC>")
    lines.append("    <DATA>")
    lines.append("      <TALLYMESSAGE>")
    lines.append(
        f'      <VOUCHER VCHTYPE="Stock Journal" '
        f'ACTION="Create">'
    )
    lines.append(f"        <VOUCHERNUMBER>{_xml_escape(voucher_number)}</VOUCHERNUMBER>")
    lines.append(f"        <DATE>{voucher_date}</DATE>")
    lines.append(
        f"        <NARRATION>BOM {bom_id} - produce {fg_qty} units of "
        f"{_xml_escape(fg_name)} (Material + Labour + Overhead)</NARRATION>"
    )

    # Produced FG (debit / positive entry)
    lines.append("        <ALLINVENTORIESENTRIES.LIST>")
    lines.append(f"          <STOCKITEMNAME>{_xml_escape(fg_name)}</STOCKITEMNAME>")
    lines.append("          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>")
    lines.append(f"          <ACTUALQTY>{fg_qty} Nos</ACTUALQTY>")
    lines.append(f"          <AMOUNT>{fg_value:.2f}</AMOUNT>")
    lines.append("          <ACCOUNTALLOCATIONS.LIST>")
    lines.append("            <LEDGERNAME>Manufacturing WIP</LEDGERNAME>")
    lines.append("            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>")
    lines.append(f"            <AMOUNT>{fg_value:.2f}</AMOUNT>")
    lines.append("          </ACCOUNTALLOCATIONS.LIST>")
    lines.append("        </ALLINVENTORIESENTRIES.LIST>")

    # Consumed components (credit / negative entries)
    for comp in components:
        lines.append("        <ALLINVENTORIESENTRIES.LIST>")
        lines.append(f"          <STOCKITEMNAME>{_xml_escape(comp['item'])}</STOCKITEMNAME>")
        lines.append("          <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>")
        lines.append(f"          <ACTUALQTY>{comp['qty']} Nos</ACTUALQTY>")
        lines.append(f"          <AMOUNT>-{comp['amount']:.2f}</AMOUNT>")
        lines.append("          <ACCOUNTALLOCATIONS.LIST>")
        lines.append("            <LEDGERNAME>Manufacturing WIP</LEDGERNAME>")
        lines.append("            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>")
        lines.append(f"            <AMOUNT>-{comp['amount']:.2f}</AMOUNT>")
        lines.append("          </ACCOUNTALLOCATIONS.LIST>")
        lines.append("        </ALLINVENTORIESENTRIES.LIST>")

    # Labour + overhead as separate ledger allocations (debit / positive)
    if labour_cost:
        lines.append("        <LEDGERENTRIES.LIST>")
        lines.append("          <LEDGERNAME>Direct Labour</LEDGERNAME>")
        lines.append("          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>")
        lines.append(f"          <AMOUNT>{labour_cost:.2f}</AMOUNT>")
        lines.append("        </LEDGERENTRIES.LIST>")

    if overhead_cost:
        lines.append("        <LEDGERENTRIES.LIST>")
        lines.append("          <LEDGERNAME>Factory Overheads</LEDGERNAME>")
        lines.append("          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>")
        lines.append(f"          <AMOUNT>{overhead_cost:.2f}</AMOUNT>")
        lines.append("        </LEDGERENTRIES.LIST>")

    lines.append("      </VOUCHER>")
    lines.append("    </TALLYMESSAGE>")
    lines.append("  </DATA>")
    lines.append("</BODY>")
    lines.append("</ENVELOPE>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Work-In-Progress summary
# ---------------------------------------------------------------------------

def get_wip_summary(
    as_on: Optional[date] = None,
    production_orders: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Track work-in-progress from a list of production orders.

    Each production order is expected to be a dict with:
        order_id, fg_name, target_qty, completed_qty,
        material_issued_value, material_consumed_value,
        labour_hours, machine_hours

    WIP value per order =
        (material_consumed_value * completion_pct)      # partial material
        + (labour_hours * labour_rate)                  # labour applied
        + (machine_hours * overhead_rate)               # overhead applied

    We default labour_rate=200/hr and overhead_rate=300/hr when not
    provided in the order dict via keys `labour_rate` / `overhead_rate`.

    Returns:
        {total_orders, wip_value, completed_value, by_order: [...]}
    """

    if not production_orders:
        log.info("WIP summary: no production orders provided")
        return {
            "as_on": (as_on or date.today()).isoformat(),
            "total_orders": 0,
            "wip_value": 0.0,
            "completed_value": 0.0,
            "by_order": [],
        }

    DEFAULT_LABOUR_RATE = 200.0
    DEFAULT_OVERHEAD_RATE = 300.0

    by_order: List[Dict[str, Any]] = []
    total_wip = 0.0
    total_completed = 0.0

    for order in production_orders:
        order_id = order.get("order_id") or order.get("id") or ""
        fg_name = order.get("fg_name") or ""
        target_qty = float(order.get("target_qty", 0) or 0)
        completed_qty = float(order.get("completed_qty", 0) or 0)
        material_issued = float(order.get("material_issued_value", 0) or 0)
        material_consumed = float(order.get("material_consumed_value", 0) or 0)
        labour_hours = float(order.get("labour_hours", 0) or 0)
        machine_hours = float(order.get("machine_hours", 0) or 0)
        labour_rate = float(order.get("labour_rate", DEFAULT_LABOUR_RATE) or 0)
        overhead_rate = float(order.get("overhead_rate", DEFAULT_OVERHEAD_RATE) or 0)

        completion_pct = (
            round(completed_qty / target_qty, 4) if target_qty > 0 else 0.0
        )

        # Material consumed-for-partial-completion: if order is fully
        # completed the entire material_consumed is in FG; otherwise the
        # unconsumed portion (material_issued - material_consumed) plus
        # the labour/overhead absorbed on the in-progress units is WIP.
        labour_applied = labour_hours * labour_rate
        overhead_applied = machine_hours * overhead_rate

        if completion_pct >= 1.0:
            # Fully completed: nothing in WIP, all value moved to FG
            wip_value = 0.0
            completed_value = (
                material_consumed + labour_applied + overhead_applied
            )
        else:
            # Partial: WIP = unconsumed material + labour + overhead
            # absorbed on completed portion.  In simpler terms:
            #   material_consumed_for_partial = material_consumed * (1 - pct)
            # but the more common accounting practice is:
            #   WIP = (material_issued - material_consumed) + labour + overhead
            unconsumed_material = max(0.0, material_issued - material_consumed)
            wip_value = (
                unconsumed_material + labour_applied + overhead_applied
            )
            completed_value = material_consumed

        wip_value = round(wip_value, 2)
        completed_value = round(completed_value, 2)

        by_order.append({
            "order_id": order_id,
            "fg_name": fg_name,
            "target_qty": target_qty,
            "completed_qty": completed_qty,
            "completion_pct": completion_pct,
            "material_issued_value": material_issued,
            "material_consumed_value": material_consumed,
            "labour_hours": labour_hours,
            "machine_hours": machine_hours,
            "labour_cost_applied": round(labour_applied, 2),
            "overhead_cost_applied": round(overhead_applied, 2),
            "wip_value": wip_value,
            "completed_value": completed_value,
        })

        total_wip += wip_value
        total_completed += completed_value

    result = {
        "as_on": (as_on or date.today()).isoformat(),
        "total_orders": len(production_orders),
        "wip_value": round(total_wip, 2),
        "completed_value": round(total_completed, 2),
        "by_order": by_order,
    }
    log.info(
        "WIP summary: orders=%s wip=%.2f completed=%.2f",
        len(production_orders), total_wip, total_completed,
    )
    return result
