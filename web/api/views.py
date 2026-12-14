"""
JTech Tally Bridge - API views

All operations go through the services layer so views stay thin
and sync_runs audit logging is consistent across CLI / web /
scheduler.
"""

from datetime import datetime

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponse

from core.exceptions import FeatureNotLicensedError, LicenseError
from core.licensing import get_active_license, activate_license, deactivate_license
from core.feature_flags import current_tier, is_enabled
from core.tier_config import (
    features_for_tier, TIER_LIMITS, TRIAL_DURATION_DAYS, LICENSE_GRACE_PERIOD_DAYS,
)
from storage.company_registry import (
    sync_companies, list_companies, select_company, get_selected_company,
)
from storage.repositories import (
    list_ledgers, list_groups, list_voucher_types,
    list_stock_groups, list_stock_items, list_units,
    list_cost_centres, list_cost_categories, list_godowns,
)
from storage.repositories.voucher_repo import list_vouchers
from storage.sync_runs import list_sync_runs, get_sync_summary
from storage.license_state import (
    get_trial_started_at, start_trial, get_machine_fingerprint,
)
from services import sync_service, report_service
from web.api.connection_profiles import (
    list_profiles, save_profile, delete_profile, get_active_profile,
)


def _parse_date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _require_company():
    company = get_selected_company()
    if not company:
        return None, Response(
            {"detail": "No company selected"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return company, None


def _gate_call(fn, *args, **kwargs):
    """Call a gated service function. Returns (data, None) or (None, Response)."""

    try:
        return fn(*args, **kwargs), None
    except FeatureNotLicensedError as exc:
        return None, Response(
            {
                "detail": str(exc),
                "feature": exc.feature,
                "required_tier": exc.required_tier,
                "current_tier": exc.current_tier,
                "upgrade_url": "/license/",
            },
            status=status.HTTP_403_FORBIDDEN,
        )


# ---------- License ----------

@api_view(["GET"])
def license_info(request):
    """Return current license status + tier + features."""

    lic = get_active_license()
    tier = current_tier()
    trial_started = get_trial_started_at()

    payload = {
        "tier": tier,
        "is_free_tier": tier == "free",
        "is_paid_tier": tier in ("pro", "business", "enterprise"),
        "is_trial": tier == "trial",
        "features": sorted(features_for_tier(tier)),
        "limits": TIER_LIMITS.get(tier, TIER_LIMITS["free"]),
        "machine_fingerprint": get_machine_fingerprint()[:16] + "...",
        "trial_duration_days": TRIAL_DURATION_DAYS,
        "grace_period_days": LICENSE_GRACE_PERIOD_DAYS,
    }

    if lic:
        payload["license"] = {
            "license_id": lic.license_id,
            "customer_name": lic.customer_name,
            "customer_email": lic.customer_email,
            "tier": lic.tier,
            "issued_at": lic.issued_at.isoformat(),
            "expiry": lic.expiry.isoformat(),
            "days_until_expiry": lic.days_until_expiry(),
            "is_in_grace_period": lic.is_in_grace_period(),
            "max_companies": lic.max_companies,
            "max_users": lic.max_users,
            "features": sorted(lic.features),
        }
    elif trial_started:
        from datetime import datetime, timezone, timedelta
        try:
            started = datetime.fromisoformat(trial_started)
            end = started + timedelta(days=TRIAL_DURATION_DAYS)
            now = datetime.now(timezone.utc)
            payload["trial"] = {
                "started_at": started.isoformat(),
                "expires_at": end.isoformat(),
                "days_left": max(0, (end - now).days),
            }
        except Exception:
            payload["trial"] = {"started_at": trial_started}

    return Response(payload)


@api_view(["POST"])
def activate_license_view(request):
    """Activate a license from an uploaded file or JSON payload."""

    import json as _json
    from pathlib import Path
    import tempfile

    license_file = request.FILES.get("file")
    license_path = request.data.get("path")

    try:
        if license_file:
            # Save uploaded file to temp location
            with tempfile.NamedTemporaryFile(
                mode="wb", suffix=".lic", delete=False
            ) as tmp:
                for chunk in license_file.chunks():
                    tmp.write(license_file)
                tmp_path = tmp.name
            lic = activate_license(tmp_path)
            Path(tmp_path).unlink(missing_ok=True)
        elif license_path:
            lic = activate_license(license_path)
        else:
            return Response(
                {"detail": "Provide 'file' (upload) or 'path' (local file path)"},
                status=400,
            )
    except LicenseError as exc:
        return Response({"detail": str(exc)}, status=400)

    return Response({
        "activated": True,
        "license_id": lic.license_id,
        "tier": lic.tier,
        "customer_name": lic.customer_name,
        "expiry": lic.expiry.isoformat(),
        "days_until_expiry": lic.days_until_expiry(),
        "features": sorted(lic.features),
    })


@api_view(["POST"])
def start_trial_view(request):
    """Start the 14-day Pro trial."""

    from core.exceptions import TrialAlreadyUsedError
    try:
        ts = start_trial()
    except TrialAlreadyUsedError as exc:
        return Response({"detail": str(exc)}, status=400)

    from datetime import datetime, timedelta, timezone
    started = datetime.fromisoformat(ts)
    end = started + timedelta(days=TRIAL_DURATION_DAYS)
    return Response({
        "started": True,
        "tier": "trial",
        "started_at": started.isoformat(),
        "expires_at": end.isoformat(),
        "duration_days": TRIAL_DURATION_DAYS,
    })


@api_view(["POST"])
def deactivate_license_view(request):
    deactivate_license()
    return Response({"deactivated": True, "tier": "free"})


# ---------- Auth ----------

@api_view(["POST"])
@permission_classes([AllowAny])
@csrf_exempt
def api_login(request):
    username = request.data.get("username")
    password = request.data.get("password")
    user = authenticate(request, username=username, password=password)
    if user:
        login(request, user)
        return Response({"ok": True, "user": user.username})
    return Response({"detail": "Invalid credentials"}, status=401)


@api_view(["POST"])
def api_logout(request):
    logout(request)
    return Response({"ok": True})


# ---------- Companies ----------

@api_view(["GET", "POST"])
def companies(request):
    if request.method == "POST":
        companies_list = sync_companies()
        return Response({"synced": len(companies_list), "companies": companies_list})
    return Response({"companies": list_companies()})


@api_view(["POST"])
def select_company_view(request, company_id):
    try:
        company = select_company(company_id)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=404)
    return Response(company)


@api_view(["GET"])
def current_company(request):
    company = get_selected_company()
    if not company:
        return Response({"detail": "No company selected"}, status=400)
    return Response(company)


@api_view(["GET"])
def freshness(request):
    """Data freshness + last sync summary for the dashboard."""

    return Response(sync_service.get_data_freshness())


@api_view(["GET"])
def sync_history(request):
    limit = int(request.query_params.get("limit", 50))
    return Response({"runs": list_sync_runs(limit=limit)})


@api_view(["POST"])
def sync_masters(request):
    """Trigger a full master sync (parallel)."""

    result = sync_service.sync_all_masters(triggered_by="web")
    return Response(result, status=200)


@api_view(["POST"])
def sync_vouchers_view(request):
    """Trigger a voucher sync (defaults to incremental)."""

    date_from = _parse_date(request.data.get("from"))
    date_to = _parse_date(request.data.get("to"))
    vtype = request.data.get("type")
    result = sync_service.sync_vouchers(
        date_from=date_from, date_to=date_to,
        voucher_type=vtype, triggered_by="web",
    )
    return Response(result)


# ---------- Masters ----------

@api_view(["GET"])
def ledgers(request):
    company, err = _require_company()
    if err:
        return err
    return Response({"ledgers": list_ledgers(company["id"])})


@api_view(["GET"])
def groups(request):
    company, err = _require_company()
    if err:
        return err
    return Response({"groups": list_groups(company["id"])})


@api_view(["GET"])
def voucher_types(request):
    company, err = _require_company()
    if err:
        return err
    return Response({"voucher_types": list_voucher_types(company["id"])})


@api_view(["GET"])
def stock_items(request):
    company, err = _require_company()
    if err:
        return err
    return Response({"stock_items": list_stock_items(company["id"])})


@api_view(["GET"])
def masters(request):
    company, err = _require_company()
    if err:
        return err
    cid = company["id"]
    return Response({
        "company": company,
        "ledgers": list_ledgers(cid),
        "groups": list_groups(cid),
        "voucher_types": list_voucher_types(cid),
        "stock_groups": list_stock_groups(cid),
        "stock_items": list_stock_items(cid),
        "units": list_units(cid),
        "cost_centres": list_cost_centres(cid),
        "cost_categories": list_cost_categories(cid),
        "godowns": list_godowns(cid),
    })


# ---------- Transactions ----------

@api_view(["GET"])
def vouchers(request):
    company, err = _require_company()
    if err:
        return err
    date_from = _parse_date(request.query_params.get("from"))
    date_to = _parse_date(request.query_params.get("to"))
    vtype = request.query_params.get("type")
    rows = list_vouchers(company["id"], date_from, date_to, vtype)
    return Response({"count": len(rows), "vouchers": rows})


# ---------- Reports ----------

@api_view(["GET"])
def trial_balance(request):
    data, err = _gate_call(
        report_service.trial_balance,
        request.query_params.get("from"),
        request.query_params.get("to"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def profit_loss(request):
    data, err = _gate_call(
        report_service.profit_loss,
        request.query_params.get("from"),
        request.query_params.get("to"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def balance_sheet(request):
    data, err = _gate_call(
        report_service.balance_sheet,
        request.query_params.get("as_on"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def day_book(request):
    date_from = request.query_params.get("from")
    date_to = request.query_params.get("to")
    if not (date_from and date_to):
        return Response({"detail": "from and to required"}, status=400)
    data, err = _gate_call(report_service.day_book, date_from, date_to)
    return err if err else Response(data)


@api_view(["GET"])
def ledger_statement(request, ledger_name):
    date_from = request.query_params.get("from")
    date_to = request.query_params.get("to")
    if not (date_from and date_to):
        return Response({"detail": "from and to required"}, status=400)
    data, err = _gate_call(
        report_service.ledger_statement,
        ledger_name, date_from, date_to,
    )
    if err:
        return err
    return Response(data)


@api_view(["GET"])
def gst_summary(request):
    data, err = _gate_call(
        report_service.gst_summary,
        request.query_params.get("from"),
        request.query_params.get("to"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def gstr1(request):
    data, err = _gate_call(
        report_service.gstr1,
        request.query_params.get("from"),
        request.query_params.get("to"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def gstr3b(request):
    data, err = _gate_call(
        report_service.gstr3b,
        request.query_params.get("from"),
        request.query_params.get("to"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def aging(request):
    as_on = request.query_params.get("as_on")
    party_type = request.query_params.get("party_type", "both")
    data, err = _gate_call(
        report_service.aging_report, as_on, party_type=party_type,
    )
    return err if err else Response(data)


@api_view(["GET"])
def bank_reconciliation(request):
    data, err = _gate_call(
        report_service.bank_reconciliation,
        request.query_params.get("as_on"),
    )
    return err if err else Response(data)


@api_view(["GET"])
def reconcile(request):
    data, err = _gate_call(report_service.reconcile)
    return err if err else Response(data)


# ---------- Excel exports ----------

@api_view(["GET"])
def export_excel(request, report_type):
    """Download an .xlsx export of a report.

    Pass query params: from, to, as_on, ledger, party_type as
    relevant for the chosen report_type.
    """

    params = {
        "date_from_obj": _parse_date(request.query_params.get("from")),
        "date_to_obj": _parse_date(request.query_params.get("to")),
        "as_on_obj": _parse_date(request.query_params.get("as_on")),
        "ledger_name": request.query_params.get("ledger"),
        "party_type": request.query_params.get("party_type", "both"),
    }
    data, err = _gate_call(report_service.export_excel, report_type, params)
    if err:
        return err

    filename = f"{report_type}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        data,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# ---------- Connection profiles ----------

@api_view(["GET", "POST"])
def profiles(request):
    if request.method == "POST":
        data = request.data
        if not data.get("name") or not data.get("host"):
            return Response({"detail": "name and host required"}, status=400)
        profile = save_profile(
            name=data["name"],
            host=data["host"],
            port=data.get("port", 9000),
            active=data.get("active", False),
        )
        return Response(profile, status=201)
    return Response({"profiles": list_profiles()})


@api_view(["DELETE"])
def profile_detail(request, name):
    delete_profile(name)
    return Response({"deleted": name})


@api_view(["GET"])
def active_profile(request):
    return Response(get_active_profile() or {})


# ============================================================================
# Tier A + B API endpoints
# ============================================================================

def _gate(fn, *args, **kwargs):
    """Call a gated service function. Returns (data, None) or (None, Response)."""
    try:
        return fn(*args, **kwargs), None
    except FeatureNotLicensedError as exc:
        return None, Response({
            "detail": str(exc), "feature": exc.feature,
            "required_tier": exc.required_tier, "current_tier": exc.current_tier,
        }, status=status.HTTP_403_FORBIDDEN)


# ---------- Reports: Tier A ----------

@api_view(["GET"])
def cheque_banks(request):
    """List supported bank cheque layouts."""
    from reports.cheque_printing import list_supported_banks
    return Response({"banks": list_supported_banks()})


@api_view(["POST"])
def cheque_print(request):
    """Generate cheque PDF for a Payment voucher."""
    from core.feature_flags import check_feature
    try:
        check_feature("cheque_printing")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    voucher_id = request.data.get("voucher_id")
    bank = request.data.get("bank", "standard")
    if not voucher_id:
        return Response({"detail": "voucher_id required"}, status=400)

    from reports.cheque_printing import generate_cheque_pdf
    try:
        path = generate_cheque_pdf(int(voucher_id), bank=bank)
        return Response({
            "generated": True,
            "voucher_id": int(voucher_id),
            "bank": bank,
            "file": str(path),
        })
    except (ValueError, FileNotFoundError) as exc:
        return Response({"detail": str(exc)}, status=404)


@api_view(["GET", "POST"])
def barcodes(request):
    """Generate barcodes PDF or single PNG."""
    from core.feature_flags import check_feature
    try:
        check_feature("barcode_printing")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from reports.barcode_printing import (
        generate_barcodes_pdf, generate_single_barcode,
    )
    single = request.query_params.get("single") or request.data.get("single")
    barcode_type = request.query_params.get("type", "code128")

    if single:
        path = generate_single_barcode(single, barcode_type)
        from django.http import FileResponse
        return FileResponse(open(path, "rb"), content_type="image/png")

    path = generate_barcodes_pdf(barcode_type=barcode_type)
    return Response({"file": str(path)})


@api_view(["GET"])
def price_list(request):
    """Generate item price list."""
    from core.feature_flags import check_feature
    try:
        check_feature("item_price_list")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from reports.price_list import generate_price_list
    category = request.query_params.get("category")
    include_gst = request.query_params.get("include_gst", "true") != "false"
    return Response(generate_price_list(category=category, include_gst=include_gst))


@api_view(["GET"])
def godown_transfers(request):
    """Stock transfer report."""
    data, err = _gate(
        lambda: __import__("reports.godown_transfers", fromlist=["generate_godown_transfers"]).generate_godown_transfers(
            __import__("datetime", fromlist=["date"]).date.fromisoformat(request.query_params["from"])
            if request.query_params.get("from") else None,
            __import__("datetime", fromlist=["date"]).date.fromisoformat(request.query_params["to"])
            if request.query_params.get("to") else None,
        )
    )
    return err if err else Response(data)


@api_view(["GET"])
def godown_stock(request):
    """Godown-wise stock summary."""
    from reports.godown_stock_summary import generate_godown_stock_summary
    from datetime import date as _date
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_godown_stock_summary, as_on)
    return err if err else Response(data)


@api_view(["POST"])
def validate_gstin(request):
    """Validate one or more GSTINs."""
    gstin = request.data.get("gstin")
    gstins = request.data.get("gstins", [])
    from core.gstin_validator import validate_gstin, validate_gstin_batch
    if gstin:
        return Response(validate_gstin(gstin))
    if gstins:
        return Response({"results": validate_gstin_batch(gstins)})
    return Response({"detail": "Provide 'gstin' or 'gstins'"}, status=400)


@api_view(["GET"])
def hsn_suggest(request):
    """Suggest HSN for an item or list all missing-HSN items."""
    from core.hsn_suggest import suggest_hsn, suggest_for_missing_items, list_hsn_master
    item = request.query_params.get("item")
    if item == "__master__":
        return Response(list_hsn_master())
    if item:
        return Response(suggest_hsn(item))
    return Response(suggest_for_missing_items())


@api_view(["GET"])
def ratio_analysis(request):
    """Financial ratio analysis."""
    from reports.ratio_analysis import generate_ratio_analysis
    from datetime import date as _date
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_ratio_analysis, as_on)
    return err if err else Response(data)


@api_view(["GET"])
def mis_dashboard(request):
    """MIS dashboard with KPIs."""
    from reports.mis_dashboard import generate_mis_dashboard
    from datetime import date as _date
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_mis_dashboard, as_on)
    return err if err else Response(data)


@api_view(["GET"])
def stock_ageing_api(request):
    """Stock ageing analysis."""
    from reports.stock_ageing import generate_stock_ageing
    from datetime import date as _date
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_stock_ageing, as_on)
    return err if err else Response(data)


@api_view(["GET"])
def compliance_calendar_api(request):
    """Statutory compliance calendar."""
    from reports.compliance_calendar import generate_compliance_calendar
    days = int(request.query_params.get("days_ahead", 90))
    data, err = _gate(generate_compliance_calendar, days_ahead=days)
    return err if err else Response(data)


@api_view(["GET"])
def purchase_analysis_api(request):
    """Full-year purchase analysis."""
    from services.report_service import purchase_analysis
    fy = request.query_params.get("fy")
    supplier = request.query_params.get("supplier")
    item = request.query_params.get("item")
    data, err = _gate(purchase_analysis, fy, supplier, item)
    return err if err else Response(data)


# ---------- Reports: Tier B ----------

@api_view(["GET"])
def batch_tracking(request):
    """Batch & expiry tracking report."""
    from reports.batch_tracking import generate_batch_report
    data, err = _gate(generate_batch_report)
    return err if err else Response(data)


@api_view(["GET"])
def batch_expiry_alerts(request):
    """Batches expiring soon."""
    from reports.batch_tracking import get_expiry_alerts, get_expired_batches
    days = int(request.query_params.get("days", 30))
    try:
        check_feature("batch_expiry_tracking")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)
    return Response({
        "expiring_soon": get_expiry_alerts(days_ahead=days),
        "already_expired": get_expired_batches(),
    })


@api_view(["GET"])
def pharma_batches(request):
    """Pharma batch report."""
    from reports.pharma_batch import generate_pharma_batch_report
    data, err = _gate(generate_pharma_batch_report)
    return err if err else Response(data)


@api_view(["GET"])
def neft_rtgs(request):
    """NEFT/RTGS extraction report."""
    from reports.neft_rtgs import generate_neft_rtgs_report
    from datetime import date as _date
    df = request.query_params.get("from")
    dt = request.query_params.get("to")
    df = _date.fromisoformat(df) if df else None
    dt = _date.fromisoformat(dt) if dt else None
    data, err = _gate(generate_neft_rtgs_report, df, dt)
    return err if err else Response(data)


@api_view(["GET"])
def bill_wise_outstanding(request):
    """Bill-by-bill outstanding tracking."""
    from reports.bill_wise_outstanding import generate_bill_wise_outstanding
    from datetime import date as _date
    party_type = request.query_params.get("party_type", "debtors")
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_bill_wise_outstanding, party_type, as_on)
    return err if err else Response(data)


@api_view(["POST"])
def payment_reminders(request):
    """Send payment reminders (multi-channel)."""
    from services.payment_reminders import send_reminders
    channels = request.data.get("channels", ["whatsapp"])
    dry_run = request.data.get("dry_run", True)
    credit_period = int(request.data.get("credit_period", 30))
    try:
        check_feature("payment_reminders")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)
    result = send_reminders(
        channels=channels, dry_run=dry_run,
        credit_period_days=credit_period,
    )
    return Response(result)


@api_view(["GET"])
def branch_pl(request):
    """Branch-wise P&L."""
    from reports.multi_branch import generate_branch_pl
    from datetime import date as _date
    branch = request.query_params.get("branch")
    df = request.query_params.get("from")
    dt = request.query_params.get("to")
    df = _date.fromisoformat(df) if df else None
    dt = _date.fromisoformat(dt) if dt else None
    data, err = _gate(generate_branch_pl, branch, df, dt)
    return err if err else Response(data)


@api_view(["GET"])
def branch_dashboard(request):
    """Branch performance dashboard."""
    from reports.branch_performance import generate_branch_performance_dashboard
    from datetime import date as _date
    df = request.query_params.get("from")
    dt = request.query_params.get("to")
    df = _date.fromisoformat(df) if df else None
    dt = _date.fromisoformat(dt) if dt else None
    data, err = _gate(generate_branch_performance_dashboard, df, dt)
    return err if err else Response(data)


@api_view(["GET"])
def financial_statements(request):
    """ICAI / Schedule III financial statements."""
    from reports.financial_statements import generate_icai_financial_statements
    from datetime import date as _date
    entity_type = request.query_params.get("type", "nce")
    df = request.query_params.get("from")
    dt = request.query_params.get("to")
    df = _date.fromisoformat(df) if df else None
    dt = _date.fromisoformat(dt) if dt else None
    data, err = _gate(generate_icai_financial_statements, df, dt, entity_type)
    return err if err else Response(data)


@api_view(["GET"])
def construction_projects(request):
    """Construction project report."""
    from reports.construction_project import generate_project_report
    from datetime import date as _date
    project = request.query_params.get("project")
    as_on = request.query_params.get("as_on")
    as_on = _date.fromisoformat(as_on) if as_on else None
    data, err = _gate(generate_project_report, project, as_on)
    return err if err else Response(data)


@api_view(["POST"])
def construction_project_create(request):
    """Create a construction project."""
    from reports.construction_project import create_project
    from core.company_context import get_current_company_id
    try:
        check_feature("construction_project_accounting")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)
    pid = create_project(
        company_id=get_current_company_id(),
        project_name=request.data["name"],
        customer=request.data.get("customer"),
        location=request.data.get("location"),
        contract_value=float(request.data.get("contract_value", 0)),
    )
    return Response({"id": pid, "name": request.data["name"]}, status=201)


# ---------- Admin ----------

@api_view(["GET", "POST"])
def voucher_workflow(request):
    """Get/Set voucher approval status."""
    from core.voucher_workflow import (
        set_voucher_status, get_voucher_status,
        get_pending_approvals, get_workflow_summary,
    )

    if request.method == "GET":
        action = request.query_params.get("action", "summary")
        if action == "pending":
            return Response({"pending": get_pending_approvals()})
        if action == "summary":
            return Response(get_workflow_summary())
        return Response({"detail": "Use ?action=pending or ?action=summary"}, status=400)

    # POST: transition
    voucher_id = request.data.get("voucher_id")
    action = request.data.get("action")  # submit/approve/reject/post
    user = request.data.get("user", "api")
    note = request.data.get("note")

    if not voucher_id or not action:
        return Response({"detail": "voucher_id and action required"}, status=400)

    action_map = {
        "submit": "pending", "approve": "approved",
        "reject": "rejected", "post": "posted",
        "reset-to-draft": "draft",
    }
    new_status = action_map.get(action)
    if not new_status:
        return Response({"detail": f"Invalid action '{action}'"}, status=400)

    result = set_voucher_status(int(voucher_id), new_status, user=user, note=note)
    return Response(result)


@api_view(["GET"])
def edit_log(request):
    """View edit log entries."""
    from services.edit_log import get_field_change_history, get_edit_summary
    if request.query_params.get("summary"):
        days = int(request.query_params.get("days", 30))
        return Response({"summary": get_edit_summary(days=days)})
    entity_type = request.query_params.get("entity_type")
    field_name = request.query_params.get("field")
    limit = int(request.query_params.get("limit", 50))
    entries = get_field_change_history(
        entity_type=entity_type, field_name=field_name, limit=limit,
    )
    return Response({"entries": entries})


@api_view(["GET", "POST"])
def permissions(request):
    """Get/set user permissions."""
    from core.module_permissions import (
        get_permission_matrix, grant_permission,
        grant_default_permissions, revoke_permission, MODULES, LEVELS,
    )

    if request.method == "GET":
        return Response({
            "matrix": get_permission_matrix(),
            "modules": MODULES,
            "levels": LEVELS,
        })

    # POST: grant
    username = request.data.get("username")
    module = request.data.get("module")
    level = request.data.get("level", "view")
    role = request.data.get("role")

    if not username:
        return Response({"detail": "username required"}, status=400)

    if role:
        grant_default_permissions(username, role=role)
        return Response({"granted": True, "username": username, "role": role})

    if not module:
        return Response({"detail": "module or role required"}, status=400)

    grant_permission(username, module, level)
    return Response({
        "granted": True, "username": username, "module": module, "level": level,
    })


@api_view(["GET"])
def audit_log(request):
    """View audit log."""
    from services.audit_trail import list_audit_entries, audit_summary
    if request.query_params.get("summary"):
        days = int(request.query_params.get("days", 30))
        return Response({"summary": audit_summary(days=days)})
    action = request.query_params.get("action")
    entity_type = request.query_params.get("entity_type")
    user = request.query_params.get("user")
    limit = int(request.query_params.get("limit", 100))
    entries = list_audit_entries(
        action=action, entity_type=entity_type, user=user, limit=limit,
    )
    return Response({"entries": entries})


# ---------- Integrations ----------

@api_view(["GET", "POST"])
def amazon_sync(request):
    """Sync Amazon seller data."""
    from integrations.amazon.client import sync_orders, list_supported_marketplaces
    if request.method == "GET":
        return Response(list_supported_marketplaces())
    marketplace = request.data.get("marketplace", "IN")
    result = sync_orders(marketplace=marketplace)
    return Response(result)


@api_view(["GET", "POST"])
def pos_sync(request):
    """Sync POS daily sales."""
    from integrations.pos.client import sync_daily_sales, list_supported_providers
    if request.method == "GET":
        return Response(list_supported_providers())
    sale_date = request.data.get("date")
    provider = request.data.get("provider")
    from datetime import date as _date
    sale_date = _date.fromisoformat(sale_date) if sale_date else None
    result = sync_daily_sales(sale_date=sale_date, provider=provider)
    return Response(result)


# ---------- AI ----------

@api_view(["GET"])
def detect_duplicates(request):
    """Detect suspected duplicate vouchers."""
    from ai.duplicate_detection import detect_duplicates
    return Response(detect_duplicates())


@api_view(["GET"])
def detect_anomalies(request):
    """Detect anomalous voucher amounts."""
    from ai.anomaly_detection import detect_anomalies
    z_threshold = float(request.query_params.get("z_threshold", 3.0))
    return Response(detect_anomalies(z_threshold=z_threshold))


# ---------- Voucher locking ----------

@api_view(["POST"])
def voucher_lock(request):
    """Lock a voucher."""
    from core.voucher_locking import lock_voucher
    voucher_id = int(request.data.get("voucher_id"))
    locked_by = request.data.get("by", "api")
    result = lock_voucher(voucher_id, locked_by=locked_by)
    return Response({"locked": result, "voucher_id": voucher_id})


@api_view(["POST"])
def voucher_unlock(request):
    """Unlock a voucher."""
    from core.voucher_locking import unlock_voucher
    voucher_id = int(request.data.get("voucher_id"))
    result = unlock_voucher(voucher_id)
    return Response({"unlocked": result, "voucher_id": voucher_id})


@api_view(["GET"])
def voucher_locked_list(request):
    """List locked vouchers."""
    from core.voucher_locking import list_locked_vouchers
    return Response({"locked": list_locked_vouchers()})


@api_view(["POST"])
def voucher_lock_period(request):
    """Lock all vouchers up to a date."""
    from core.voucher_locking import lock_period
    from core.company_context import get_current_company_id
    from datetime import date as _date
    date_to = request.data.get("date_to")
    if not date_to:
        return Response({"detail": "date_to required (YYYY-MM-DD)"}, status=400)
    date_to = _date.fromisoformat(date_to)
    result = lock_period(
        get_current_company_id(),
        date_to.strftime("%Y%m%d"),
        request.data.get("by", "api"),
    )
    return Response(result)


# Customer portal API (imported from portals)
from web.portals.customer_portal import (
    api_customer_statement as api_customer_statement_portal,
    api_customer_outstanding as api_customer_outstanding_portal,
    api_list_customers as api_list_customers_portal,
)


@api_view(["GET"])
def integration_status(request):
    """Return configuration status for all integrations."""

    from integrations.whatsapp.client import get_config_status as whatsapp_status
    from integrations.razorpay.client import get_config_status as razorpay_status
    from integrations.amazon.client import get_config_status as amazon_status
    from integrations.pos.client import get_config_status as pos_status
    from compliance.einvoice import get_config_status as einvoice_status
    from compliance.eway_bill import get_config_status as ewaybill_status

    return Response({
        "whatsapp": whatsapp_status(),
        "razorpay": razorpay_status(),
        "amazon": amazon_status(),
        "pos": pos_status(),
        "einvoice": einvoice_status(),
        "eway_bill": ewaybill_status(),
    })


# ============================================================================
# WhatsApp Bot webhook
# ============================================================================

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@csrf_exempt
def whatsapp_webhook(request):
    """WhatsApp Business API webhook endpoint."""

    if request.method == "GET":
        # Webhook verification
        mode = request.GET.get("hub.mode")
        token = request.GET.get("hub.verify_token")
        challenge = request.GET.get("hub.challenge")
        from ai.whatsapp_bot import verify_webhook
        result = verify_webhook(mode, token, challenge)
        if result:
            return HttpResponse(result)
        return HttpResponse("Forbidden", status=403)

    # POST: incoming message
    from ai.whatsapp_bot import handle_incoming_message
    payload = request.data
    result = handle_incoming_message(payload)
    return Response(result)


# ============================================================================
# Real-time polling endpoints
# ============================================================================

@api_view(["GET"])
def realtime_status(request):
    """Live status for dashboard polling (every 5 seconds)."""

    from web.realtime import get_live_status
    return Response(get_live_status())


@api_view(["GET"])
def realtime_events(request):
    """Get recent real-time events."""

    from web.realtime import get_events
    since = request.query_params.get("since")
    return Response(get_events(since=since))


# ============================================================================
# Notifications
# ============================================================================

@api_view(["GET"])
def get_notifications_api(request):
    """Get dashboard notifications."""

    from services.notifications import get_notifications
    unread_only = request.query_params.get("unread", "false") == "true"
    return Response({"notifications": get_notifications(unread_only=unread_only)})


@api_view(["POST"])
def mark_notification_read(request, nid):
    """Mark notification as read."""

    from services.notifications import mark_as_read
    mark_as_read(nid)
    return Response({"read": True})


@api_view(["POST"])
def check_notifications(request):
    """Run notification checks (sync, overdue, stock, etc.)."""

    from services.notifications import check_and_notify
    result = check_and_notify()
    return Response(result)


# ============================================================================
# AI endpoints
# ============================================================================

@api_view(["GET"])
@permission_classes([AllowAny])  # Chat query works without auth for demo
def ai_chat_query(request):
    """Natural language query."""

    question = request.query_params.get("question", "")
    if not question:
        return Response({"detail": "Provide ?question=..."}, status=400)

    from ai.chat_query import answer_question
    result = answer_question(question)
    return Response(result)


@api_view(["GET"])
def ai_cashflow(request):
    """Predictive cash flow."""

    from core.feature_flags import check_feature
    try:
        check_feature("ai_predictive_cash_flow")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from ai.cash_flow_predictor import predict_cash_flow
    days = int(request.query_params.get("days", 90))
    return Response(predict_cash_flow(days_ahead=days))


@api_view(["GET"])
def ai_fraud(request):
    """Fraud detection."""

    from core.feature_flags import check_feature
    try:
        check_feature("ai_fraud_detection")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from ai.fraud_detection import detect_fraud
    return Response(detect_fraud())


@api_view(["GET"])
def ai_categorize(request):
    """Auto-categorize expenses."""

    from core.feature_flags import check_feature
    try:
        check_feature("ai_auto_categorization")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from ai.auto_categorizer import auto_categorize_expenses
    return Response(auto_categorize_expenses())


@api_view(["GET"])
def ai_vendor_predict(request):
    """Vendor payment prediction."""

    from core.feature_flags import check_feature
    try:
        check_feature("ai_vendor_payment_prediction")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from ai.vendor_payment_predictor import predict_vendor_payments
    return Response(predict_vendor_payments())


@api_view(["GET"])
def ai_budget(request):
    """Budget recommendations."""

    from core.feature_flags import check_feature
    try:
        check_feature("ai_budget_recommendations")
    except FeatureNotLicensedError as exc:
        return Response({"detail": str(exc)}, status=403)

    from ai.budget_recommender import recommend_budget
    fy = request.query_params.get("fy")
    return Response(recommend_budget(fy))


@api_view(["GET"])
@permission_classes([AllowAny])
def ai_list_queries(request):
    """List supported AI chat queries."""

    from ai.chat_query import list_supported_queries
    return Response({"queries": list_supported_queries()})


# ============================================================================
# Industry verticals (Wave 7)
# ============================================================================

@api_view(["GET"])
@permission_classes([AllowAny])
def industries_list_view(request):
    """List all available industry verticals."""

    from industries import list_industries, is_industry_enabled
    industries = list_industries()
    return Response({
        key: {**meta, "enabled": is_industry_enabled(key)}
        for key, meta in industries.items()
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_pharma_view(request):
    """Pharma vertical - batch tracking + alerts."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_pharma")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.pharma import track_batches, expiry_alerts, mrp_compliance_check
    items = request.data.get("items") if request.method == "POST" else []
    result = {
        "batches": track_batches(items),
        "mrp_compliance": mrp_compliance_check(items),
    }
    return Response(result)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_retail_view(request):
    """Retail vertical - barcodes, reorder, daily summary."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_retail")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.retail import (generate_barcodes, stock_reorder_alerts,
                                    daily_sales_summary)
    items = request.data.get("items", []) if request.method == "POST" else []
    vouchers = request.data.get("vouchers", []) if request.method == "POST" else []
    return Response({
        "barcodes": generate_barcodes(items),
        "reorder_alerts": stock_reorder_alerts(items),
        "daily_summary": daily_sales_summary(vouchers),
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_manufacturing_view(request):
    """Manufacturing vertical - BOM, WIP, machine hours."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_manufacturing")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.manufacturing import manage_bom, wip_tracking, machine_hour_costing
    data = request.data if request.method == "POST" else {}
    return Response({
        "bom": manage_bom(data.get("fg", ""),
                          data.get("components", []),
                          labour_cost=data.get("labour_cost", 0),
                          overhead_rate_per_hour=data.get("overhead_rate", 0),
                          machine_hours=data.get("machine_hours", 0)),
        "wip": wip_tracking(data.get("production_orders", [])),
        "machine_hours": machine_hour_costing(data.get("machine_logs", [])),
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_construction_view(request):
    """Construction vertical - BOQ, projects."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_construction")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.construction import bill_of_quantities, retention_tracker
    data = request.data if request.method == "POST" else {}
    return Response({
        "boq": bill_of_quantities(data.get("project_id", "PROJ-001"),
                                   data.get("boq_items", [])),
        "retention": retention_tracker(data.get("projects", [])),
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_healthcare_view(request):
    """Healthcare vertical - patient billing, insurance."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_healthcare")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.healthcare import patient_billing, insurance_claims_tracker
    data = request.data if request.method == "POST" else {}
    return Response({
        "billing": patient_billing(data.get("visits", [])),
        "insurance": insurance_claims_tracker(data.get("claims", [])),
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_logistics_view(request):
    """Logistics vertical - trips, freight, fuel."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_logistics")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.logistics import trip_costing, freight_billing, fuel_tracking
    data = request.data if request.method == "POST" else {}
    return Response({
        "trips": trip_costing(data.get("trips", [])),
        "freight": freight_billing(data.get("consignments", [])),
        "fuel": fuel_tracking(data.get("fuel_entries", [])),
    })


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def industry_real_estate_view(request):
    """Real Estate vertical - RERA, installments, TDS."""

    from core.feature_flags import check_feature
    try:
        check_feature("industry_real_estate")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from industries.real_estate import (rera_compliance, installment_tracking,
                                         tds_194ia_calculation)
    data = request.data if request.method == "POST" else {}
    sale_value = float(data.get("sale_value", 0) or 0)
    return Response({
        "rera": rera_compliance(data.get("projects", [])),
        "installments": installment_tracking(data.get("bookings", []),
                                              plan_type=data.get("plan", "CLP")),
        "tds_194ia": tds_194ia_calculation(sale_value, "") if sale_value else None,
    })


# ============================================================================
# Integration ecosystem (Wave 8)
# ============================================================================

@api_view(["GET"])
@permission_classes([AllowAny])
def integration_status_all(request):
    """Show config status for all integration categories."""

    from integrations.ecommerce import get_ecommerce_status
    from integrations.crm import get_crm_status
    from integrations.communication import get_communication_status
    from integrations.banking import get_banking_status
    from integrations.payments import get_payment_status
    from integrations.cloud_storage import get_cloud_status
    from integrations.bi_tools import get_bi_status
    from integrations.government import get_govt_status
    from integrations.hr_payroll import get_hr_status
    from integrations.shipping import get_shipping_status

    return Response({
        "ecommerce": get_ecommerce_status(),
        "crm": get_crm_status(),
        "communication": get_communication_status(),
        "banking": get_banking_status(),
        "payments": get_payment_status(),
        "cloud": get_cloud_status(),
        "bi": get_bi_status(),
        "government": get_govt_status(),
        "hr_payroll": get_hr_status(),
        "shipping": get_shipping_status(),
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def ecommerce_sync_view(request, platform):
    """Sync e-commerce orders to Tally."""

    from core.feature_flags import check_feature
    try:
        check_feature(f"integration_{platform}")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from integrations.ecommerce import ECOMMERCE_CLIENTS
    cls = ECOMMERCE_CLIENTS.get(platform)
    if not cls:
        return Response({"error": f"Unknown platform: {platform}"}, status=400)
    client = cls()
    if not client.configured:
        return Response({"error": f"{platform} not configured",
                         "setup": client.get_config_status()["setup_instructions"]}, status=400)

    write = request.data.get("write_to_tally", False) if request.method == "POST" else False
    result = client.sync_orders(write_to_tally=write) if hasattr(client, "sync_orders") else \
             client.sync_leads_to_tally([], write_to_tally=write) if hasattr(client, "sync_leads_to_tally") else \
             client.sync_leads(days=7) if hasattr(client, "sync_leads") else {"error": "no sync method"}
    return Response(result)


@api_view(["POST"])
@permission_classes([AllowAny])
def crm_sync_view(request, platform):
    """Sync CRM contacts/deals to Tally."""

    from core.feature_flags import check_feature
    try:
        check_feature(f"integration_{platform}")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from integrations.crm import CRM_CLIENTS
    cls = CRM_CLIENTS.get(platform)
    if not cls:
        return Response({"error": f"Unknown CRM: {platform}"}, status=400)
    client = cls()
    if not client.configured:
        return Response({"error": f"{platform} not configured",
                         "setup": client.get_config_status()["setup_instructions"]}, status=400)
    return Response(client.sync_to_tally())


@api_view(["POST"])
@permission_classes([AllowAny])
def comm_send_view(request, channel):
    """Send message via Telegram/Teams/Slack."""

    from core.feature_flags import check_feature
    try:
        check_feature(f"integration_{channel}")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from integrations.communication import COMMUNICATION_CLIENTS
    cls = COMMUNICATION_CLIENTS.get(channel)
    if not cls:
        return Response({"error": f"Unknown channel: {channel}"}, status=400)
    client = cls()
    if not client.configured:
        return Response({"error": f"{channel} not configured",
                         "setup": client.get_config_status()["setup_instructions"]}, status=400)

    title = request.data.get("title", "")
    message = request.data.get("message", "")
    severity = request.data.get("severity", "info")
    ok = client.send_alert(severity, title, message)
    return Response({"sent": ok})


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def govt_portal_view(request, portal):
    """Government portal API."""

    from core.feature_flags import check_feature
    try:
        check_feature(f"integration_{portal}")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from integrations.government import GOVT_CLIENTS
    cls = GOVT_CLIENTS.get(portal)
    if not cls:
        return Response({"error": f"Unknown portal: {portal}"}, status=400)
    client = cls()

    action = request.query_params.get("action") or request.data.get("action", "")
    if portal == "it_portal":
        if action == "verify_pan":
            pan = request.query_params.get("pan") or request.data.get("pan", "")
            return Response(client.verify_pan(pan))
        elif action == "itr_status":
            return Response(client.check_itr_status())
        elif action == "form_26as":
            return Response(client.download_form_26as())
    elif portal == "mca_portal":
        if action == "validate_cin":
            cin = request.query_params.get("cin") or request.data.get("cin", "")
            return Response(client.validate_cin(cin))
        elif action == "filings_due":
            cin = request.query_params.get("cin") or request.data.get("cin", "")
            return Response(client.check_filings_due(cin))
    elif portal == "gst_portal":
        if action == "filing_status":
            return Response(client.get_filing_status())
        elif action == "authenticate":
            return Response(client.authenticate())

    return Response({"error": f"Unknown action: {action}"}, status=400)


# ============================================================================
# Future feature modules (now implemented)
# ============================================================================

@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def voucher_templates_view(request):
    from modules.voucher_templates import list_templates, create_template, apply_template
    if request.method == "POST":
        data = request.data
        if data.get("apply"):
            result = apply_template(data["name"], data.get("overrides", {}))
        else:
            result = create_template(data.get("name", ""), data.get("type", "sales"))
        return Response(result)
    return Response({"templates": list_templates()})


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def document_attachments_view(request):
    from modules.document_attachments import list_attachments, attach_document
    if request.method == "POST":
        data = request.data
        result = attach_document(data.get("voucher_id"), data.get("file"), data.get("type", "invoice"))
        return Response(result)
    voucher_id = request.query_params.get("voucher_id")
    return Response({"attachments": list_attachments(voucher_id)})


@api_view(["POST"])
@permission_classes([AllowAny])
def bulk_excel_import_view(request):
    from modules.bulk_excel_import import import_vouchers_from_excel
    data = request.data
    result = import_vouchers_from_excel(
        data.get("file"), write_to_tally=data.get("write", False), dry_run=data.get("dry_run", True)
    )
    return Response(result)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def currency_convert_view(request):
    from modules.multi_currency import convert
    amount = float(request.query_params.get("amount") or request.data.get("amount", 0))
    from_curr = request.query_params.get("from") or request.data.get("from", "USD")
    to_curr = request.query_params.get("to") or request.data.get("to", "INR")
    return Response({"converted": convert(amount, from_curr, to_curr)})


@api_view(["GET"])
@permission_classes([AllowAny])
def currency_rates_view(request):
    from modules.multi_currency import FOREX_RATES
    return Response({"rates": FOREX_RATES})


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def rcm_register_view(request):
    from modules.rcm_tds import generate_rcm_register
    return Response(generate_rcm_register(None, None))


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def tcs_summary_view(request):
    from modules.rcm_tds import generate_tcs_summary
    return Response(generate_tcs_summary(None))


@api_view(["GET"])
@permission_classes([AllowAny])
def credit_limits_view(request):
    from modules.credit_management import get_credit_utilization_summary
    return Response(get_credit_utilization_summary())


@api_view(["POST"])
@permission_classes([AllowAny])
def msme_classify_view(request):
    from modules.msme_classification import classify_msme
    data = request.data
    return Response({"category": classify_msme(data.get("investment", 0), data.get("investment", 0), data.get("turnover", 0))})


@api_view(["GET"])
@permission_classes([AllowAny])
def msme_return_view(request):
    from modules.msme_classification import generate_msme_1_return
    half = request.query_params.get("half", "H2-2025")
    return Response(generate_msme_1_return(half))


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def year_end_checklist_view(request):
    from modules.year_end_closing import prepare_closing_checklist
    fy = request.query_params.get("fy") or request.data.get("fy", "2024-25")
    return Response(prepare_closing_checklist(fy))


@api_view(["POST"])
@permission_classes([AllowAny])
def inventory_abc_view(request):
    from modules.inventory_intelligence import abc_analysis
    items = request.data.get("items", [])
    return Response(abc_analysis(items))


@api_view(["POST"])
@permission_classes([AllowAny])
def inventory_dead_stock_view(request):
    from modules.inventory_intelligence import dead_stock_identification
    items = request.data.get("items", [])
    days = int(request.data.get("days", 180))
    return Response(dead_stock_identification(items, days))


@api_view(["POST"])
@permission_classes([AllowAny])
def inventory_valuation_view(request):
    from modules.inventory_intelligence import inventory_valuation
    items = request.data.get("items", [])
    method = request.data.get("method", "fifo")
    return Response(inventory_valuation(items, method))


@api_view(["GET"])
@permission_classes([AllowAny])
def roles_view(request):
    from modules.multi_user_roles import get_role_matrix
    return Response(get_role_matrix())


@api_view(["POST"])
@permission_classes([AllowAny])
def two_fa_setup_view(request):
    from modules.two_factor_auth import setup_2fa
    user = request.data.get("user", "admin")
    return Response(setup_2fa(user))


@api_view(["POST"])
@permission_classes([AllowAny])
def branch_consolidate_view(request):
    from modules.branch_consolidation import consolidate_branches
    branches = request.data.get("branches", [])
    return Response(consolidate_branches(branches))


@api_view(["POST"])
@permission_classes([AllowAny])
def document_expiry_alerts_view(request):
    from modules.alerts_channels import document_expiry_alerts
    docs = request.data.get("documents", [])
    days = int(request.data.get("days", 30))
    return Response(document_expiry_alerts(docs, days))


@api_view(["POST"])
@permission_classes([AllowAny])
def godown_transfers_view(request):
    from modules.alerts_channels import multi_godown_transfer_report
    transfers = request.data.get("transfers", [])
    return Response(multi_godown_transfer_report(transfers))


@api_view(["POST"])
@permission_classes([AllowAny])
def tds_return_view(request):
    from compliance.tds_returns import generate_quarterly_return
    data = request.data
    result = generate_quarterly_return(
        data.get("quarter", "Q1"), data.get("fy", "2024-25"),
        data.get("type", "26Q"), data.get("deductees", [])
    )
    return Response(result)


@api_view(["POST"])
@permission_classes([AllowAny])
def gstr9_view(request):
    from compliance.gstr9 import generate_gstr9
    fy = request.data.get("fy", "2024-25")
    monthly = request.data.get("monthly_data")
    return Response(generate_gstr9(fy, monthly))


@api_view(["POST"])
@permission_classes([AllowAny])
def gstr9c_view(request):
    from compliance.gstr9c import generate_gstr9c
    fy = request.data.get("fy", "2024-25")
    return Response(generate_gstr9c(fy))


@api_view(["POST"])
@permission_classes([AllowAny])
def equalisation_levy_view(request):
    from compliance.equalisation_levy import calculate_equalisation_levy
    fy = request.data.get("fy", "2024-25")
    txns = request.data.get("transactions")
    return Response(calculate_equalisation_levy(fy, txns))


@api_view(["POST"])
@permission_classes([AllowAny])
def gstr2b_import_view(request):
    from compliance.gstr2b_import import import_gstr2b_json
    file_path = request.data.get("file_path")
    if not file_path:
        return Response({"error": "file_path required"}, status=400)
    return Response(import_gstr2b_json(file_path))


@api_view(["POST"])
@permission_classes([AllowAny])
def gstr2b_reconcile_view(request):
    from compliance.gstr2b_import import reconcile_with_purchases
    data = request.data.get("gstr2b_data", {})
    purchases = request.data.get("purchase_vouchers")
    return Response(reconcile_with_purchases(data, purchases))


@api_view(["POST"])
@permission_classes([AllowAny])
def report_manufacturing_view(request):
    from reports.manufacturing import generate_manufacturing_journal
    data = request.data
    return Response(generate_manufacturing_journal(
        data.get("bom_id", 1), data.get("qty", 1),
        data.get("fg_name", "FG"), data.get("components", []),
        data.get("labour_cost", 0), data.get("overhead_rate", 0),
        data.get("machine_hours", 0),
    ))


@api_view(["POST"])
@permission_classes([AllowAny])
def report_fixed_assets_view(request):
    from reports.fixed_assets import calculate_depreciation
    data = request.data
    return Response(calculate_depreciation(
        data.get("fy", "2024-25"), data.get("assets", []),
        data.get("method", "slm"),
    ))


@api_view(["POST"])
@permission_classes([AllowAny])
def report_payroll_view(request):
    from reports.payroll import generate_salary_vouchers
    data = request.data
    return Response(generate_salary_vouchers(
        data.get("month", 12), data.get("year", 2024),
        write_to_tally=data.get("write", False),
    ))


# ============================================================================
# Batch scan (multiple invoices → multiple Tally vouchers)
# ============================================================================

@api_view(["POST"])
@permission_classes([AllowAny])
def scan_batch_view(request):
    """
    Scan multiple invoice files and create multiple vouchers in Tally.

    POST data:
      - files: list of file paths (server-side)
      - directory: folder path to scan (auto-pick PDF/PNG/JPG)
      - party: override party name for ALL vouchers (optional)
      - dry_run: if True, don't write to Tally
      - parallel: number of parallel workers (default 1)
      - stop_on_error: stop on first failure (default False)

    Returns: dict with summary + per-file results
    """

    from core.feature_flags import check_feature
    try:
        check_feature("tally_write_ocr")
    except Exception as exc:
        return Response({"detail": str(exc)}, status=403)

    from pathlib import Path
    from ai.ocr_tally_write import scan_to_tally, is_ocr_available

    if not is_ocr_available():
        return Response({
            "error": "OCR libraries not installed",
            "install": "pip install pytesseract pillow PyMuPDF; apt-get install tesseract-ocr",
        }, status=503)

    # Build file list
    files = request.data.get("files", [])
    directory = request.data.get("directory")
    party = request.data.get("party")
    dry_run = request.data.get("dry_run", False)
    parallel = int(request.data.get("parallel", 1) or 1)
    stop_on_error = request.data.get("stop_on_error", False)

    file_paths = []
    if directory:
        dir_path = Path(directory)
        if not dir_path.is_dir():
            return Response({"error": f"Directory not found: {directory}"}, status=400)
        valid_exts = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
        file_paths = [f for f in sorted(dir_path.iterdir())
                       if f.is_file() and f.suffix.lower() in valid_exts]
    else:
        for f in files:
            p = Path(f)
            if p.is_file():
                file_paths.append(p)

    if not file_paths:
        return Response({"error": "No valid invoice files found"}, status=400)

    # Process
    results = []
    success_count = 0
    failure_count = 0
    total_amount = 0.0

    if parallel <= 1:
        for path in file_paths:
            try:
                result = scan_to_tally(path, party_ledger=party,
                                        dry_run=dry_run, user="api")
                if result.get("error"):
                    failure_count += 1
                    if stop_on_error:
                        results.append({"file": str(path), "error": result["error"]})
                        break
                else:
                    ed = result.get("extracted_data", {})
                    amount = float(ed.get("total_amount", 0) or 0)
                    total_amount += amount
                    if not result.get("dry_run") and not result.get("tally_result", {}).get("success"):
                        failure_count += 1
                    else:
                        success_count += 1
                results.append({"file": str(path), **result})
            except Exception as exc:
                failure_count += 1
                results.append({"file": str(path), "error": str(exc)})
                if stop_on_error:
                    break
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        def _process(path):
            return path.name, scan_to_tally(path, party_ledger=party,
                                             dry_run=dry_run, user="api")
        with ThreadPoolExecutor(max_workers=parallel) as executor:
            futures = {executor.submit(_process, p): p for p in file_paths}
            for future in as_completed(futures):
                try:
                    name, result = future.result()
                    if result.get("error"):
                        failure_count += 1
                    else:
                        ed = result.get("extracted_data", {})
                        total_amount += float(ed.get("total_amount", 0) or 0)
                        success_count += 1
                    results.append({"file": name, **result})
                except Exception as exc:
                    failure_count += 1
                    results.append({"file": str(futures[future]), "error": str(exc)})

    return Response({
        "total_files": len(file_paths),
        "processed": len(results),
        "successful": success_count,
        "failed": failure_count,
        "total_invoice_value": round(total_amount, 2),
        "dry_run": dry_run,
        "results": results,
    })
