"""
JTech Tally Bridge - Logistics industry vertical

Transport & logistics features:
  - Trip costing (per trip expense tracking)
  - Vehicle maintenance log
  - Freight billing (consignment-wise)
  - Driver settlement (advance + balance + deductions)
  - Fuel tracking with mileage
  - Route profitability analysis
  - E-way bill integration (linked to compliance/eway_bill)
  - Fastag expense tracking

Tier: Enterprise (industry_logistics feature flag)
Market: 1L+ transporters in India
"""

from datetime import datetime, date
from typing import List, Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


@requires_feature("industry_logistics")
def trip_costing(trips: List[Dict]) -> Dict:
    """
    Compute per-trip costing.

    Each trip:
      - trip_id, vehicle_no, driver_name
      - origin, destination, distance_km
      - start_date, end_date
      - freight_revenue
      - expenses: {diesel, toll, fastag, driver_allowance,
                   maintenance, loading_unloading, other}
    """

    summary = {
        "total_trips": len(trips),
        "total_revenue": 0.0,
        "total_expenses": 0.0,
        "total_profit": 0.0,
        "profitable_trips": 0,
        "loss_trips": 0,
        "total_km": 0.0,
        "total_diesel": 0.0,
        "trips": [],
    }

    for t in trips:
        revenue = float(t.get("freight_revenue", 0) or 0)
        expenses = t.get("expenses") or {}
        diesel = float(expenses.get("diesel", 0) or 0)
        toll = float(expenses.get("toll", 0) or 0)
        fastag = float(expenses.get("fastag", 0) or 0)
        allowance = float(expenses.get("driver_allowance", 0) or 0)
        maintenance = float(expenses.get("maintenance", 0) or 0)
        loading = float(expenses.get("loading_unloading", 0) or 0)
        other = float(expenses.get("other", 0) or 0)
        total_expense = diesel + toll + fastag + allowance + maintenance + loading + other
        profit = revenue - total_expense
        distance = float(t.get("distance_km", 0) or 0)
        diesel_ltr = float(t.get("diesel_litres", 0) or 0)

        mileage = (distance / diesel_ltr) if diesel_ltr else 0
        cost_per_km = (total_expense / distance) if distance else 0
        revenue_per_km = (revenue / distance) if distance else 0

        if profit > 0:
            summary["profitable_trips"] += 1
        elif profit < 0:
            summary["loss_trips"] += 1

        summary["total_revenue"] += revenue
        summary["total_expenses"] += total_expense
        summary["total_profit"] += profit
        summary["total_km"] += distance
        summary["total_diesel"] += diesel_ltr

        summary["trips"].append({
            "trip_id": t.get("trip_id", ""),
            "vehicle_no": t.get("vehicle_no", ""),
            "driver": t.get("driver_name", ""),
            "route": f"{t.get('origin','')} -> {t.get('destination','')}",
            "distance_km": distance,
            "revenue": round(revenue, 2),
            "expenses": {
                "diesel": round(diesel, 2),
                "toll": round(toll, 2),
                "fastag": round(fastag, 2),
                "driver_allowance": round(allowance, 2),
                "maintenance": round(maintenance, 2),
                "loading_unloading": round(loading, 2),
                "other": round(other, 2),
                "total": round(total_expense, 2),
            },
            "profit": round(profit, 2),
            "margin_pct": round(profit / revenue * 100, 2) if revenue else 0,
            "mileage_kmpl": round(mileage, 2),
            "cost_per_km": round(cost_per_km, 2),
            "revenue_per_km": round(revenue_per_km, 2),
            "start_date": t.get("start_date", ""),
            "end_date": t.get("end_date", ""),
        })

    summary["total_revenue"] = round(summary["total_revenue"], 2)
    summary["total_expenses"] = round(summary["total_expenses"], 2)
    summary["total_profit"] = round(summary["total_profit"], 2)
    summary["overall_margin_pct"] = round(
        summary["total_profit"] / summary["total_revenue"] * 100, 2
    ) if summary["total_revenue"] else 0
    summary["avg_mileage"] = round(
        summary["total_km"] / summary["total_diesel"], 2
    ) if summary["total_diesel"] else 0
    summary["avg_cost_per_km"] = round(
        summary["total_expenses"] / summary["total_km"], 2
    ) if summary["total_km"] else 0

    return summary


@requires_feature("industry_logistics")
def vehicle_maintenance_log(vehicles: List[Dict],
                            maintenance_records: List[Dict]) -> Dict:
    """
    Track vehicle-wise maintenance and predict service due.

    vehicles: [{vehicle_no, make, model, purchase_date, km_reading, last_service_km}]
    maintenance_records: [{vehicle_no, date, type, amount, odometer_km, vendor}]
    """

    summary = {
        "total_vehicles": len(vehicles),
        "total_maintenance_cost": 0.0,
        "by_vehicle": {},
        "by_type": {},
        "service_due_vehicles": [],
        "vehicles": [],
    }

    # Aggregate maintenance
    for m in maintenance_records:
        vno = m.get("vehicle_no", "")
        mtype = m.get("type", "general")
        amount = float(m.get("amount", 0) or 0)

        summary["total_maintenance_cost"] += amount
        summary["by_vehicle"].setdefault(vno, {"count": 0, "amount": 0.0, "last_service_km": 0})
        summary["by_vehicle"][vno]["count"] += 1
        summary["by_vehicle"][vno]["amount"] += amount
        summary["by_vehicle"][vno]["last_service_km"] = max(
            summary["by_vehicle"][vno]["last_service_km"],
            int(m.get("odometer_km", 0) or 0),
        )

        summary["by_type"].setdefault(mtype, 0.0)
        summary["by_type"][mtype] += amount

    # Check service due (every 15000 km)
    service_interval = 15000
    for v in vehicles:
        vno = v.get("vehicle_no", "")
        current_km = int(v.get("km_reading", 0) or 0)
        last_service = summary["by_vehicle"].get(vno, {}).get("last_service_km", 0)
        km_since_service = current_km - last_service

        service_due = km_since_service >= service_interval
        km_to_service = service_interval - km_since_service

        summary["vehicles"].append({
            "vehicle_no": vno,
            "make_model": f"{v.get('make','')} {v.get('model','')}",
            "current_km": current_km,
            "last_service_km": last_service,
            "km_since_service": km_since_service,
            "km_to_next_service": km_to_service,
            "service_due": service_due,
            "maintenance_records": summary["by_vehicle"].get(vno, {}).get("count", 0),
            "maintenance_cost": round(summary["by_vehicle"].get(vno, {}).get("amount", 0.0), 2),
        })

        if service_due:
            summary["service_due_vehicles"].append({
                "vehicle_no": vno,
                "overdue_by_km": km_since_service - service_interval,
                "urgency": "high" if km_since_service > service_interval * 1.2 else "medium",
            })

    summary["total_maintenance_cost"] = round(summary["total_maintenance_cost"], 2)
    summary["by_vehicle"] = {
        k: {"count": v["count"], "amount": round(v["amount"], 2),
            "last_service_km": v["last_service_km"]}
        for k, v in summary["by_vehicle"].items()
    }
    summary["by_type"] = {k: round(v, 2) for k, v in summary["by_type"].items()}
    summary["service_due_count"] = len(summary["service_due_vehicles"])

    return summary


@requires_feature("industry_logistics")
def freight_billing(consignments: List[Dict]) -> Dict:
    """
    Generate freight bills per consignment.

    Each consignment:
      - consignment_no, consignor, consignee
      - origin, destination
      - weight_kg, freight_rate_per_kg
      - hamali (loading/unloading), st_charge, other_charges
      - gst_applicable: 5% (transport of goods by road - GTA)
    """

    bills = []
    total_freight = 0.0
    total_charges = 0.0
    total_gst = 0.0

    for c in consignments:
        cno = c.get("consignment_no", "")
        consignor = c.get("consignor", "")
        consignee = c.get("consignee", "")
        weight = float(c.get("weight_kg", 0) or 0)
        rate_per_kg = float(c.get("freight_rate_per_kg", 0) or 0)
        freight = weight * rate_per_kg
        hamali = float(c.get("hamali", 0) or 0)
        st_charge = float(c.get("st_charge", 0) or 0)
        other = float(c.get("other_charges", 0) or 0)

        # GTA under GST: 5% (2.5% CGST + 2.5% SGST) or IGST 5%
        gst_rate = 5.0
        gst_amount = (freight + hamali + st_charge) * gst_rate / 100
        total_bill = freight + hamali + st_charge + other + gst_amount

        total_freight += freight
        total_charges += (hamali + st_charge + other)
        total_gst += gst_amount

        bills.append({
            "consignment_no": cno,
            "consignor": consignor,
            "consignee": consignee,
            "route": f"{c.get('origin','')} -> {c.get('destination','')}",
            "weight_kg": weight,
            "freight_rate_per_kg": rate_per_kg,
            "freight_amount": round(freight, 2),
            "hamali": round(hamali, 2),
            "st_charge": round(st_charge, 2),
            "other_charges": round(other, 2),
            "subtotal": round(freight + hamali + st_charge + other, 2),
            "gst_rate": gst_rate,
            "gst_amount": round(gst_amount, 2),
            "total_bill": round(total_bill, 2),
            "invoice_no": f"FB-{cno}",
            "invoice_date": date.today().isoformat(),
        })

    return {
        "total_consignments": len(bills),
        "total_freight": round(total_freight, 2),
        "total_other_charges": round(total_charges, 2),
        "total_gst": round(total_gst, 2),
        "grand_total": round(total_freight + total_charges + total_gst, 2),
        "bills": bills,
    }


@requires_feature("industry_logistics")
def driver_settlement(drivers: List[Dict], trips: List[Dict],
                      period: str = None) -> Dict:
    """
    Generate driver settlements.

    Each driver: {driver_id, name, bank_account, basic_salary}
    Trips reference driver_id and driver_allowance paid.

    Settlement = basic_salary + trip_allowances - advances - deductions
    """

    trip_by_driver = {}
    for t in trips:
        did = t.get("driver_id") or t.get("driver_name", "")
        allowance = float(t.get("expenses", {}).get("driver_allowance", 0) or 0)
        trip_by_driver.setdefault(did, []).append({
            "trip_id": t.get("trip_id", ""),
            "allowance": allowance,
            "date": t.get("start_date", ""),
        })

    settlements = []
    total_salary = 0.0
    total_allowance = 0.0
    total_advance = 0.0
    total_deduction = 0.0
    total_net = 0.0

    for d in drivers:
        did = d.get("driver_id") or d.get("name", "")
        name = d.get("name", "")
        basic = float(d.get("basic_salary", 0) or 0)
        trips_d = trip_by_driver.get(did, [])
        allowance = sum(t["allowance"] for t in trips_d)
        advance = float(d.get("advance_paid", 0) or 0)
        deduction = float(d.get("deduction", 0) or 0)
        net = basic + allowance - advance - deduction

        total_salary += basic
        total_allowance += allowance
        total_advance += advance
        total_deduction += deduction
        total_net += net

        settlements.append({
            "driver_id": did,
            "name": name,
            "period": period or date.today().strftime("%Y-%m"),
            "basic_salary": round(basic, 2),
            "trip_count": len(trips_d),
            "trip_allowance": round(allowance, 2),
            "gross_earnings": round(basic + allowance, 2),
            "advance_deducted": round(advance, 2),
            "other_deductions": round(deduction, 2),
            "net_payable": round(net, 2),
            "bank_account": d.get("bank_account", ""),
            "trip_details": trips_d,
        })

    return {
        "period": period or date.today().strftime("%Y-%m"),
        "total_drivers": len(settlements),
        "total_basic_salary": round(total_salary, 2),
        "total_allowance": round(total_allowance, 2),
        "total_advance": round(total_advance, 2),
        "total_deduction": round(total_deduction, 2),
        "total_net_payable": round(total_net, 2),
        "settlements": settlements,
    }


@requires_feature("industry_logistics")
def fuel_tracking(fuel_entries: List[Dict]) -> Dict:
    """
    Track fuel expenses with mileage calculation.

    Each entry: {vehicle_no, date, litres, amount, odometer_km, fuel_station}
    """

    by_vehicle = {}
    total_litres = 0.0
    total_amount = 0.0

    for f in fuel_entries:
        vno = f.get("vehicle_no", "")
        litres = float(f.get("litres", 0) or 0)
        amount = float(f.get("amount", 0) or 0)
        odo = int(f.get("odometer_km", 0) or 0)
        rate = amount / litres if litres else 0

        total_litres += litres
        total_amount += amount

        v = by_vehicle.setdefault(vno, {
            "vehicle_no": vno,
            "fuel_entries": 0,
            "total_litres": 0.0,
            "total_amount": 0.0,
            "first_odometer": odo,
            "last_odometer": odo,
            "avg_rate": 0.0,
            "mileage_kmpl": 0.0,
        })
        v["fuel_entries"] += 1
        v["total_litres"] += litres
        v["total_amount"] += amount
        v["last_odometer"] = max(v["last_odometer"], odo)
        v["first_odometer"] = min(v["first_odometer"], odo) if v["fuel_entries"] > 1 else v["first_odometer"]

    for v in by_vehicle.values():
        v["avg_rate"] = round(v["total_amount"] / v["total_litres"], 2) if v["total_litres"] else 0
        distance = v["last_odometer"] - v["first_odometer"]
        v["mileage_kmpl"] = round(distance / v["total_litres"], 2) if v["total_litres"] else 0
        v["total_amount"] = round(v["total_amount"], 2)
        v["total_litres"] = round(v["total_litres"], 2)

    return {
        "total_entries": len(fuel_entries),
        "total_litres": round(total_litres, 2),
        "total_amount": round(total_amount, 2),
        "avg_rate_per_litre": round(total_amount / total_litres, 2) if total_litres else 0,
        "by_vehicle": list(by_vehicle.values()),
    }


@requires_feature("industry_logistics")
def route_profitability(trips: List[Dict]) -> Dict:
    """Analyze profitability by route (origin -> destination)."""

    by_route = {}
    for t in trips:
        origin = t.get("origin", "")
        dest = t.get("destination", "")
        route = f"{origin} -> {dest}"
        revenue = float(t.get("freight_revenue", 0) or 0)
        expenses = t.get("expenses") or {}
        total_exp = sum(float(v or 0) for v in expenses.values())
        profit = revenue - total_exp
        distance = float(t.get("distance_km", 0) or 0)

        r = by_route.setdefault(route, {
            "route": route,
            "trips": 0, "revenue": 0.0, "expenses": 0.0, "profit": 0.0,
            "total_km": 0.0,
        })
        r["trips"] += 1
        r["revenue"] += revenue
        r["expenses"] += total_exp
        r["profit"] += profit
        r["total_km"] += distance

    routes = []
    for r in by_route.values():
        r["avg_revenue_per_trip"] = round(r["revenue"] / r["trips"], 2)
        r["avg_profit_per_trip"] = round(r["profit"] / r["trips"], 2)
        r["margin_pct"] = round(r["profit"] / r["revenue"] * 100, 2) if r["revenue"] else 0
        r["profit_per_km"] = round(r["profit"] / r["total_km"], 2) if r["total_km"] else 0
        r["revenue"] = round(r["revenue"], 2)
        r["expenses"] = round(r["expenses"], 2)
        r["profit"] = round(r["profit"], 2)
        routes.append(r)

    return {
        "total_routes": len(routes),
        "routes": sorted(routes, key=lambda x: x["profit_per_km"], reverse=True),
    }
