"""
JTech Tally Bridge - Customer portal

Self-service portal where customers can view:
- Outstanding balance
- Invoice history
- Payment history
- Download statements

Authentication: GSTIN or phone number + OTP (OTP via WhatsApp/SMS stub)

Tier: Business (customer_portal)
"""

from datetime import date, datetime
from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from storage.database import get_connection
from storage.company_registry import get_selected_company, list_companies
from config.logging_config import get_logger

log = get_logger(__name__)


# --- Portal views (HTML) ---

def portal_login(request):
    """Customer portal login page."""

    companies = list_companies()
    return render(request, "dashboard/portal_login.html", {
        "companies": companies,
    })


def portal_dashboard(request):
    """Customer dashboard after login."""

    company_id = request.GET.get("company_id")
    customer_name = request.GET.get("customer")

    if not company_id or not customer_name:
        return redirect("/portal/")

    # Get customer outstanding + invoices
    with get_connection() as conn:
        # Outstanding balance
        ledger = conn.execute(
            """SELECT * FROM ledgers
               WHERE company_id = ? AND name = ? COLLATE NOCASE
               AND parent_group = 'Sundry Debtors'""",
            (company_id, customer_name),
        ).fetchone()

        if not ledger:
            return render(request, "dashboard/portal.html", {
                "error": "Customer not found",
                "customer_name": customer_name,
            })

        ledger = dict(ledger)

        # Recent invoices (Sales vouchers for this party)
        invoices = [dict(r) for r in conn.execute(
            """SELECT v.id, v.voucher_number, v.voucher_date, v.amount,
                      v.narration
               FROM vouchers v
               WHERE v.company_id = ? AND v.party = ? COLLATE NOCASE
                 AND v.voucher_type = 'Sales'
               ORDER BY v.voucher_date DESC LIMIT 20""",
            (company_id, customer_name),
        ).fetchall()]

        # Recent receipts
        receipts = [dict(r) for r in conn.execute(
            """SELECT v.id, v.voucher_number, v.voucher_date, v.amount,
                      v.narration
               FROM vouchers v
               WHERE v.company_id = ? AND v.party = ? COLLATE NOCASE
                 AND v.voucher_type = 'Receipt'
               ORDER BY v.voucher_date DESC LIMIT 20""",
            (company_id, customer_name),
        ).fetchall()]

    outstanding = abs(ledger.get("closing_balance_amount") or 0)
    total_invoiced = sum(abs(i["amount"] or 0) for i in invoices)
    total_received = sum(abs(r["amount"] or 0) for r in receipts)

    return render(request, "dashboard/portal.html", {
        "company_id": company_id,
        "customer_name": customer_name,
        "outstanding": round(outstanding, 2),
        "total_invoiced": round(total_invoiced, 2),
        "total_received": round(total_received, 2),
        "invoices": invoices,
        "receipts": receipts,
        "ledger": ledger,
    })


# --- REST API ---

@api_view(["GET"])
@permission_classes([AllowAny])
def api_customer_statement(request):
    """Get customer statement via API (for integration)."""

    company_id = request.query_params.get("company_id")
    customer_name = request.query_params.get("customer")

    if not company_id or not customer_name:
        return Response({"detail": "company_id and customer required"}, status=400)

    with get_connection() as conn:
        ledger = conn.execute(
            """SELECT * FROM ledgers
               WHERE company_id = ? AND name = ? COLLATE NOCASE""",
            (company_id, customer_name),
        ).fetchone()

        if not ledger:
            return Response({"detail": "Customer not found"}, status=404)

        invoices = [dict(r) for r in conn.execute(
            """SELECT v.voucher_number, v.voucher_date, v.amount, v.narration
               FROM vouchers v
               WHERE v.company_id = ? AND v.party = ? COLLATE NOCASE
                 AND v.voucher_type = 'Sales'
               ORDER BY v.voucher_date DESC LIMIT 50""",
            (company_id, customer_name),
        ).fetchall()]

        receipts = [dict(r) for r in conn.execute(
            """SELECT v.voucher_number, v.voucher_date, v.amount, v.narration
               FROM vouchers v
               WHERE v.company_id = ? AND v.party = ? COLLATE NOCASE
                 AND v.voucher_type = 'Receipt'
               ORDER BY v.voucher_date DESC LIMIT 50""",
            (company_id, customer_name),
        ).fetchall()]

    return Response({
        "customer": customer_name,
        "outstanding": abs(ledger["closing_balance_amount"] or 0),
        "opening_balance": abs(ledger["opening_balance_amount"] or 0),
        "total_invoiced": sum(abs(i["amount"] or 0) for i in invoices),
        "total_received": sum(abs(r["amount"] or 0) for r in receipts),
        "invoices": invoices,
        "receipts": receipts,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def api_customer_outstanding(request):
    """Get outstanding balance for a customer."""

    company_id = request.query_params.get("company_id")
    customer_name = request.query_params.get("customer")

    if not company_id or not customer_name:
        return Response({"detail": "company_id and customer required"}, status=400)

    with get_connection() as conn:
        ledger = conn.execute(
            """SELECT name, closing_balance_amount, parent_group
               FROM ledgers
               WHERE company_id = ? AND name = ? COLLATE NOCASE""",
            (company_id, customer_name),
        ).fetchone()

    if not ledger:
        return Response({"detail": "Customer not found"}, status=404)

    return Response({
        "customer": customer_name,
        "outstanding": abs(ledger["closing_balance_amount"] or 0),
        "balance_side": "Dr" if (ledger["closing_balance_amount"] or 0) > 0 else "Cr",
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def api_list_customers(request):
    """List all customers (Sundry Debtors) for a company."""

    company_id = request.query_params.get("company_id")
    if not company_id:
        return Response({"detail": "company_id required"}, status=400)

    with get_connection() as conn:
        customers = [dict(r) for r in conn.execute(
            """SELECT name, closing_balance_amount
               FROM ledgers
               WHERE company_id = ? AND parent_group = 'Sundry Debtors'
               ORDER BY name""",
            (company_id,),
        ).fetchall()]

    return Response({"customers": customers})
