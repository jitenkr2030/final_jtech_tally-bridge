"""Dashboard views - server-rendered HTML"""

from datetime import datetime
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect

from storage.company_registry import (
    list_companies, select_company, get_selected_company, sync_companies,
)
from storage.repositories import (
    list_ledgers, list_groups, list_voucher_types,
    list_stock_items, list_godowns,
)
from storage.repositories.voucher_repo import list_vouchers
from web.api.connection_profiles import list_profiles


def _parse(s):
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


@login_required
def index(request):
    """Production-grade dashboard home with KPI tiles + activity feed."""

    company = get_selected_company()
    companies = list_companies()
    profiles = list_profiles()

    # ---- Compute stats ----
    from core.licensing import get_active_license
    from core.feature_flags import current_tier
    from services.sync_service import get_sync_history, get_data_freshness
    from storage.sync_runs import get_sync_summary
    from datetime import datetime, timezone

    tier = current_tier()
    lic = get_active_license()
    days_until_expiry = lic.days_until_expiry() if lic else None

    # Sync history → activity feed + last sync stats
    activity = []
    sync_runs = []
    last_sync_at = None
    last_sync_relative = None
    is_fresh = False
    freshness = None
    try:
        sync_runs = get_sync_history(limit=10)
    except Exception:
        sync_runs = []

    for run in sync_runs[:10]:
        ts = run.get("started_at") or run.get("completed_at")
        records = (run.get("records_read") or 0) + (run.get("records_persisted") or 0)
        st = (run.get("status") or "").lower()
        sev = (
            "danger" if st == "failed"
            else "warning" if st == "running"
            else "success"
        )
        title_bits = [
            run.get("sync_type", "sync"),
        ]
        if run.get("reader_name"):
            title_bits.append(run.get("reader_name"))
        activity.append({
            "title": " ".join(title_bits).title(),
            "timestamp": ts,
            "records": records if records else None,
            "triggered_by": run.get("triggered_by"),
            "status": st,
            "severity": sev,
        })
        if not last_sync_at and ts:
            last_sync_at = ts

    # "Fresh" if last sync within 24h
    if last_sync_at and company:
        try:
            dt = datetime.fromisoformat(last_sync_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
            is_fresh = age_hours < 24
            if age_hours < 1:
                last_sync_relative = "Just now"
            elif age_hours < 24:
                last_sync_relative = f"{int(age_hours)}h ago"
            else:
                last_sync_relative = f"{int(age_hours // 24)}d ago"
        except Exception:
            last_sync_relative = "Recently"
    elif last_sync_at:
        last_sync_relative = "Recently"

    # Freshness widget (only if a company is selected)
    if company:
        try:
            freshness = get_data_freshness()
            if freshness:
                freshness["is_fresh"] = is_fresh
        except Exception:
            freshness = None

    # Compliance calendar — next 5 due dates
    compliance_items = []
    try:
        if company:
            from reports.compliance_calendar import generate_compliance_calendar
            cal = generate_compliance_calendar(days_ahead=90)
            for item in (cal.get("items") or [])[:5]:
                compliance_items.append({
                    "label": item["label"],
                    "due_date": item["due_date"],
                    "days_until_due": item.get("days_until_due"),
                    "urgency": item.get("urgency"),
                })
    except Exception:
        pass

    # Voucher count + last voucher date
    total_vouchers = 0
    last_voucher_date = None
    if company:
        try:
            from storage.repositories.voucher_repo import list_vouchers
            rows = list_vouchers(company["id"], None, None, None)
            total_vouchers = len(rows)
            if rows:
                dates = [r.get("voucher_date") for r in rows if r.get("voucher_date")]
                if dates:
                    last_voucher_date = max(dates)
        except Exception:
            pass

    stats = {
        "total_companies": len(companies),
        "total_vouchers": total_vouchers,
        "last_voucher_date": last_voucher_date,
        "last_sync_at": last_sync_at,
        "last_sync_relative": last_sync_relative,
        "fresh": is_fresh,
        "tier": tier,
        "days_until_expiry": days_until_expiry,
    }

    return render(request, "dashboard/index.html", {
        "company": company,
        "companies": companies,
        "profiles": profiles,
        "stats": stats,
        "activity": activity,
        "compliance_items": compliance_items,
        "freshness": freshness,
    })


@login_required
def sync_companies_action(request):
    """Trigger company discovery from Tally (legacy POST handler)."""

    if request.method == "POST":
        sync_companies()
    return redirect("dashboard:index")


@login_required
def select(request, company_id):
    select_company(company_id)
    return redirect("dashboard:index")


@login_required
def ledgers_view(request):
    company = get_selected_company()
    rows = list_ledgers(company["id"]) if company else []
    return render(request, "dashboard/ledgers.html", {
        "company": company,
        "ledgers": rows,
        "count": len(rows),
    })


@login_required
def groups_view(request):
    company = get_selected_company()
    rows = list_groups(company["id"]) if company else []
    return render(request, "dashboard/groups.html", {
        "company": company,
        "groups": rows,
        "count": len(rows),
    })


@login_required
def voucher_types_view(request):
    company = get_selected_company()
    rows = list_voucher_types(company["id"]) if company else []
    return render(request, "dashboard/voucher_types.html", {
        "company": company,
        "voucher_types": rows,
        "count": len(rows),
    })


@login_required
def stock_items_view(request):
    company = get_selected_company()
    rows = list_stock_items(company["id"]) if company else []
    return render(request, "dashboard/stock_items.html", {
        "company": company,
        "stock_items": rows,
        "count": len(rows),
    })


@login_required
def vouchers_view(request):
    company = get_selected_company()
    date_from = _parse(request.GET.get("from"))
    date_to = _parse(request.GET.get("to"))
    vtype = request.GET.get("type")
    rows = list_vouchers(company["id"], date_from, date_to, vtype) if company else []
    return render(request, "dashboard/vouchers.html", {
        "company": company,
        "vouchers": rows[:500],  # limit for UI sanity
        "count": len(rows),
        "filters": {
            "from": request.GET.get("from", ""),
            "to": request.GET.get("to", ""),
            "type": vtype or "",
        },
    })


@login_required
def license_view(request):
    """License management page: status + upload + start trial."""

    from core.licensing import get_active_license
    from core.feature_flags import current_tier
    from core.tier_config import (
        TIER_LIMITS, TRIAL_DURATION_DAYS, LICENSE_GRACE_PERIOD_DAYS,
        features_for_tier,
    )
    from storage.license_state import get_trial_started_at

    lic = get_active_license()
    tier = current_tier()
    trial_started = get_trial_started_at()
    features = sorted(features_for_tier(tier))
    limits = TIER_LIMITS.get(tier, TIER_LIMITS["free"])

    # Compute trial status
    trial_info = None
    if trial_started:
        from datetime import datetime, timedelta, timezone
        try:
            started = datetime.fromisoformat(trial_started)
            end = started + timedelta(days=TRIAL_DURATION_DAYS)
            now = datetime.now(timezone.utc)
            trial_info = {
                "started_at": started.isoformat(),
                "expires_at": end.isoformat(),
                "days_left": max(0, (end - now).days),
                "expired": now > end,
            }
        except Exception:
            trial_info = {"started_at": trial_started}

    return render(request, "dashboard/license.html", {
        "license": lic,
        "tier": tier,
        "is_free": tier == "free",
        "is_paid": tier in ("pro", "business", "enterprise"),
        "is_trial": tier == "trial",
        "trial_started": trial_started is not None,
        "trial_info": trial_info,
        "trial_duration_days": TRIAL_DURATION_DAYS,
        "grace_period_days": LICENSE_GRACE_PERIOD_DAYS,
        "features": features,
        "limits": limits,
    })


@csrf_protect
@login_required
def activate_license_action(request):
    """Handle license file upload from dashboard."""

    if request.method == "POST":
        from core.licensing import activate_license
        from core.exceptions import LicenseError

        uploaded = request.FILES.get("license_file")
        path = request.POST.get("license_path")

        try:
            if uploaded:
                import tempfile
                from pathlib import Path
                with tempfile.NamedTemporaryFile(
                    mode="wb", suffix=".lic", delete=False
                ) as tmp:
                    for chunk in uploaded.chunks():
                        tmp.write(uploaded)
                    tmp_path = tmp.name
                activate_license(tmp_path)
                Path(tmp_path).unlink(missing_ok=True)
            elif path:
                activate_license(path)
            else:
                return render(request, "dashboard/license.html", {
                    "error": "Provide a license file or path.",
                    "tier": "free",
                    "features": [],
                })
        except LicenseError as exc:
            return render(request, "dashboard/license.html", {
                "error": str(exc),
                "tier": "free",
                "features": [],
            })

    return redirect("dashboard:license")


@csrf_protect
@login_required
def start_trial_action(request):
    """Start 14-day Pro trial from dashboard."""

    if request.method == "POST":
        from storage.license_state import start_trial
        from core.exceptions import TrialAlreadyUsedError
        try:
            start_trial()
        except TrialAlreadyUsedError:
            pass  # Ignore - already started
    return redirect("dashboard:license")


@csrf_protect
@login_required
def deactivate_license_action(request):
    """Remove active license."""

    if request.method == "POST":
        from core.licensing import deactivate_license
        deactivate_license()
    return redirect("dashboard:license")


@login_required
def sync_view(request):
    """Sync history + data freshness dashboard page."""

    from services.sync_service import get_data_freshness, get_sync_history
    company = get_selected_company()
    if not company:
        # No company selected yet — show empty state instead of crashing
        return render(request, "dashboard/sync.html", {
            "company": None,
            "runs": [],
            "freshness": None,
            "warning": "No company selected. Use python main.py sync-companies && python main.py select-company 1 to get started.",
        })
    try:
        runs = get_sync_history(limit=50)
        freshness = get_data_freshness()
    except Exception as exc:
        runs = []
        freshness = None
    return render(request, "dashboard/sync.html", {
        "company": company,
        "runs": runs,
        "freshness": freshness,
    })


@login_required
def sync_masters(request):
    """Trigger parallel master sync from the web UI."""

    if request.method == "POST":
        from services.sync_service import sync_all_masters
        sync_all_masters(triggered_by="web")
    return redirect("dashboard:sync")


@login_required
def reports_view(request):
    company = get_selected_company()
    report = None
    report_type = request.GET.get("type", "trial_balance")
    date_from = _parse(request.GET.get("from"))
    date_to = _parse(request.GET.get("to"))
    as_on = _parse(request.GET.get("as_on"))

    if company:
        from services import report_service
        try:
            if report_type == "trial_balance":
                report = report_service.trial_balance(date_from, date_to)
            elif report_type == "profit_loss":
                report = report_service.profit_loss(date_from, date_to)
            elif report_type == "balance_sheet":
                report = report_service.balance_sheet(as_on or date_to)
            elif report_type == "aging":
                report = report_service.aging_report(
                    as_on or date_to,
                    party_type=request.GET.get("party_type", "both"),
                )
            elif report_type == "gstr1":
                report = report_service.gstr1(date_from, date_to)
            elif report_type == "gstr3b":
                report = report_service.gstr3b(date_from, date_to)
            elif report_type == "reconcile":
                report = report_service.reconcile()
        except Exception as exc:
            report = {"error": str(exc)}

    return render(request, "dashboard/reports.html", {
        "company": company,
        "report_type": report_type,
        "report": report,
        "filters": {
            "from": request.GET.get("from", ""),
            "to": request.GET.get("to", ""),
            "as_on": request.GET.get("as_on", ""),
            "party_type": request.GET.get("party_type", "both"),
        },
    })


@login_required
def profiles_view(request):
    profiles = list_profiles()
    return render(request, "dashboard/profiles.html", {
        "profiles": profiles,
    })


@csrf_protect
def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user:
            auth_login(request, user)
            return redirect("dashboard:index")
        return render(request, "dashboard/login.html", {"form": {"errors": True}})
    return render(request, "dashboard/login.html", {"form": {}})


@login_required
def logout_view(request):
    auth_logout(request)
    return redirect("dashboard:login")


@csrf_protect
@login_required
def add_profile(request):
    if request.method == "POST":
        from web.api.connection_profiles import save_profile
        save_profile(
            name=request.POST.get("name", ""),
            host=request.POST.get("host", ""),
            port=int(request.POST.get("port", 9000)),
            active=request.POST.get("active") == "on",
        )
    return redirect("dashboard:profiles")


# ============================================================================
# Tier A + B dashboard pages
# ============================================================================

@login_required
def mis_dashboard_view(request):
    """MIS dashboard with KPIs."""
    from services.report_service import mis_dashboard, freshness
    company = get_selected_company()
    try:
        report = mis_dashboard() if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/mis_dashboard.html", {
        "company": company, "report": report,
    })


@login_required
def ratio_analysis_view(request):
    """Financial ratio analysis."""
    from services.report_service import ratio_analysis
    company = get_selected_company()
    try:
        report = ratio_analysis() if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/ratio_analysis.html", {
        "company": company, "report": report,
    })


@login_required
def batch_tracking_view(request):
    """Batch & expiry tracking."""
    from reports.batch_tracking import generate_batch_report, get_expiry_alerts, get_expired_batches
    company = get_selected_company()
    try:
        if company:
            report = generate_batch_report()
            alerts = get_expiry_alerts(days_ahead=30)
            expired = get_expired_batches()
        else:
            report = alerts = expired = None
    except Exception as exc:
        report = {"error": str(exc)}
        alerts = expired = []
    return render(request, "dashboard/batch_tracking.html", {
        "company": company, "report": report,
        "alerts": alerts, "expired": expired,
    })


@login_required
def bill_wise_view(request):
    """Bill-by-bill outstanding."""
    from reports.bill_wise_outstanding import generate_bill_wise_outstanding
    from datetime import date as _date, datetime as _dt
    company = get_selected_company()
    party_type = request.GET.get("party_type", "debtors")
    as_on_str = request.GET.get("as_on")
    as_on = _date.fromisoformat(as_on_str) if as_on_str else _date.today()
    try:
        report = generate_bill_wise_outstanding(party_type, as_on) if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/bill_wise.html", {
        "company": company, "report": report,
        "party_type": party_type, "as_on": as_on_str,
    })


@login_required
def neft_rtgs_view(request):
    """NEFT/RTGS extraction."""
    from reports.neft_rtgs import generate_neft_rtgs_report
    from datetime import date as _date
    company = get_selected_company()
    df_str = request.GET.get("from")
    dt_str = request.GET.get("to")
    df = _date.fromisoformat(df_str) if df_str else None
    dt = _date.fromisoformat(dt_str) if dt_str else None
    try:
        report = generate_neft_rtgs_report(df, dt) if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/neft_rtgs.html", {
        "company": company, "report": report,
        "from": df_str or "", "to": dt_str or "",
    })


@login_required
def branch_dashboard_view(request):
    """Branch performance dashboard."""
    from reports.branch_performance import generate_branch_performance_dashboard
    from datetime import date as _date
    company = get_selected_company()
    df_str = request.GET.get("from")
    dt_str = request.GET.get("to")
    df = _date.fromisoformat(df_str) if df_str else None
    dt = _date.fromisoformat(dt_str) if dt_str else None
    try:
        report = generate_branch_performance_dashboard(df, dt) if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/branch_dashboard.html", {
        "company": company, "report": report,
        "from": df_str or "", "to": dt_str or "",
    })


@login_required
def financial_statements_view(request):
    """ICAI / Schedule III financial statements."""
    from reports.financial_statements import generate_icai_financial_statements
    from datetime import date as _date
    company = get_selected_company()
    entity_type = request.GET.get("type", "nce")
    df_str = request.GET.get("from")
    dt_str = request.GET.get("to")
    df = _date.fromisoformat(df_str) if df_str else None
    dt = _date.fromisoformat(dt_str) if dt_str else None
    try:
        report = generate_icai_financial_statements(df, dt, entity_type) if company else None
    except Exception as exc:
        report = {"error": str(exc)}
    return render(request, "dashboard/financial_statements.html", {
        "company": company, "report": report,
        "entity_type": entity_type,
        "from": df_str or "", "to": dt_str or "",
    })


@login_required
def workflow_view(request):
    """Voucher approval workflow dashboard."""
    from core.voucher_workflow import (
        get_pending_approvals, get_workflow_summary, list_vouchers_by_status,
    )
    company = get_selected_company()
    status = request.GET.get("status")
    try:
        pending = get_pending_approvals() if company else []
        summary = get_workflow_summary() if company else {}
        vouchers = list_vouchers_by_status(status) if status else []
    except Exception as exc:
        pending = []
        summary = {"error": str(exc)}
        vouchers = []
    return render(request, "dashboard/workflow.html", {
        "company": company, "pending": pending,
        "summary": summary, "vouchers": vouchers,
        "status_filter": status,
    })


@login_required
def permissions_view(request):
    """User permissions management."""
    from core.module_permissions import (
        get_permission_matrix, MODULES, LEVELS,
    )
    matrix = get_permission_matrix()
    return render(request, "dashboard/permissions.html", {
        "matrix": matrix, "modules": MODULES, "levels": LEVELS,
    })


@login_required
def edit_log_view(request):
    """Field-level edit log."""
    from services.edit_log import get_field_change_history, get_edit_summary
    entity_type = request.GET.get("entity_type")
    field = request.GET.get("field")
    limit = int(request.GET.get("limit", 50))
    entries = get_field_change_history(
        entity_type=entity_type, field_name=field, limit=limit,
    )
    summary = get_edit_summary(days=30)
    return render(request, "dashboard/edit_log.html", {
        "entries": entries, "summary": summary,
        "entity_type": entity_type or "", "field": field or "",
    })


@login_required
def audit_log_view(request):
    """Audit trail dashboard."""
    from services.audit_trail import list_audit_entries, audit_summary
    action = request.GET.get("action")
    entity_type = request.GET.get("entity_type")
    user = request.GET.get("user")
    limit = int(request.GET.get("limit", 100))
    entries = list_audit_entries(
        action=action, entity_type=entity_type, user=user, limit=limit,
    )
    summary = audit_summary(days=30)
    return render(request, "dashboard/audit_log.html", {
        "entries": entries, "summary": summary,
        "action": action or "", "entity_type": entity_type or "",
        "user": user or "",
    })


@login_required
def api_docs_view(request):
    """Redirect to Swagger UI."""
    from django.shortcuts import redirect as _redirect
    return _redirect("/api/docs/")


# Customer portal views (imported from portals module)
from web.portals.customer_portal import (
    portal_login, portal_dashboard,
)


@login_required
def mobile_dashboard_view(request):
    """Mobile-optimized dashboard with KPI cards + quick actions."""

    from services.report_service import mis_dashboard
    company = get_selected_company()
    try:
        report = mis_dashboard() if company else None
    except Exception as exc:
        report = {"error": str(exc), "kpis": {}, "alerts": [], "top_5_customers": []}
    return render(request, "dashboard/mobile_dashboard.html", {
        "company": company, "report": report or {"kpis": {}, "alerts": [], "top_5_customers": []},
    })


# ============================================================================
# Self-service billing portal pages (Gap 3 + Gap 5)
# ============================================================================
# These pages are public (no @login_required) so prospects can view pricing,
# sign up, and pay without first logging in.

def pricing_page(request):
    """Public pricing page with plan cards + feature comparison table."""

    from services.billing.razorpay_subscriptions import RazorpayBilling, PLANS

    catalog = RazorpayBilling.list_plans_public()
    # Convert amount (paise) to rupees for display
    plans = []
    for plan in catalog["plans"]:
        plans.append({
            "tier": plan["tier"],
            "name": plan["name"],
            "amount": plan["amount"] // 100 if plan["amount"] else 0,
            "price_display": plan["price_display"],
            "currency": plan["currency"],
            "period": plan["period"],
            "tagline": plan["tagline"],
            "features": plan["features"],
        })

    return render(request, "dashboard/pricing.html", {
        "plans": plans,
        "trial_duration_days": catalog["trial_duration_days"],
        "license_duration_days": catalog["license_duration_days"],
        "grace_period_days": catalog["grace_period_days"],
    })


def signup_page(request):
    """
    Public signup form (name/email/phone/company/tier).

    On POST:
    1. Validate input
    2. Generate a 14-day trial license
    3. Attempt to create a Razorpay subscription
    4. If Razorpay is configured -> redirect to short_url (Razorpay hosted checkout)
    5. If Razorpay is not configured -> redirect to payment_success page
       (license was still issued; customer can pay later via invoice)
    """

    from services.billing.razorpay_subscriptions import RazorpayBilling, PLANS
    from services.billing.auto_license import (
        generate_customer_license, save_license_record,
    )

    # Plan choices for the radio selector (exclude free — free has no signup)
    plan_choices = {
        k: {"name": v["name"],
            "amount": v["amount"] // 100 if v["amount"] else 0}
        for k, v in PLANS.items() if k != "free"
    }

    if request.method == "GET":
        # Pre-fill tier from query string (?tier=business)
        tier_q = request.GET.get("tier", "pro").lower()
        if tier_q not in plan_choices:
            tier_q = "pro"
        return render(request, "dashboard/signup.html", {
            "plan_choices": plan_choices,
            "form_data": {"tier": tier_q},
        })

    # POST
    name = (request.POST.get("name") or "").strip()
    email = (request.POST.get("email") or "").strip().lower()
    phone = (request.POST.get("phone") or "").strip()
    company = (request.POST.get("company") or "").strip()
    tier = (request.POST.get("tier") or "").strip().lower()
    agree = request.POST.get("agree_terms") == "on"

    form_data = {"name": name, "email": email, "phone": phone,
                 "company": company, "tier": tier}

    # Validation
    import re
    errors = []
    if not name or len(name) < 2:
        errors.append("Name is required (min 2 characters).")
    if not email or not re.match(r"^[^@]+@[^@]+\.[^@]+$", email):
        errors.append("Valid email is required.")
    phone_clean = phone.lstrip("+").replace(" ", "").replace("-", "")
    if phone_clean.startswith("91") and len(phone_clean) == 12:
        phone_clean = phone_clean[2:]
    if not phone_clean.isdigit() or len(phone_clean) != 10:
        errors.append("Phone must be a valid 10-digit Indian mobile.")
    if tier not in plan_choices:
        errors.append("Choose a valid plan.")
    if not agree:
        errors.append("You must agree to the Terms of Service.")

    if errors:
        return render(request, "dashboard/signup.html", {
            "plan_choices": plan_choices,
            "form_data": form_data,
            "error": " ".join(errors),
        })

    # Issue 14-day trial license
    try:
        result = generate_customer_license(
            customer_name=name,
            customer_email=email,
            tier=tier,
            duration_days=14,
            customer_phone=phone_clean,
            customer_company=company,
        )
        save_license_record(
            customer_email=email,
            tier=tier,
            license_id=result["license_id"],
            expiry_date=result["expiry_date"],
            customer_name=name,
            customer_phone=phone_clean,
            customer_company=company,
            license_file_path=result["license_file_path"],
            status="trial",
        )
    except Exception as exc:
        return render(request, "dashboard/signup.html", {
            "plan_choices": plan_choices,
            "form_data": form_data,
            "error": f"Could not generate trial license: {exc}",
        })

    # Try to create a Razorpay subscription
    client = RazorpayBilling()
    if client.configured:
        sub = client.create_subscription(
            tier=tier,
            customer_name=name,
            customer_email=email,
            customer_phone=phone_clean,
            customer_company=company,
        )
        if "error" in sub:
            # License was issued; payment can be retried later
            return render(request, "dashboard/payment_failed.html", {
                "error_detail": {
                    "title": "Could not start payment",
                    "message": sub["error"],
                },
                "form_data": form_data,
            })
        if sub.get("short_url"):
            # Redirect to Razorpay hosted checkout
            from django.shortcuts import redirect as _redirect
            return _redirect(sub["short_url"])

    # Razorpay not configured — license was issued, treat as success
    # (customer can pay later via invoice / bank transfer)
    return render(request, "dashboard/payment_success.html", {
        "customer_name": name,
        "customer_email": email,
        "tier_name": tier,
        "license": {
            "license_id": result["license_id"],
            "tier": tier,
            "issued_at": result["issued_at"],
            "expiry_date": result["expiry_date"],
        },
        "license_file_path": result["license_file_path"],
    })


def payment_success_page(request):
    """Thank-you page after successful payment (Razorpay redirect target)."""

    from services.billing.auto_license import get_customer_license

    # Razorpay redirects back with ?razorpay_payment_id=...&razorpay_subscription_id=...
    payment_id = request.GET.get("razorpay_payment_id")
    subscription_id = request.GET.get("razorpay_subscription_id")
    email = request.GET.get("email", "").strip().lower()

    license_obj = None
    if email:
        license_obj = get_customer_license(email)

    return render(request, "dashboard/payment_success.html", {
        "customer_name": license_obj.get("customer_name") if license_obj else None,
        "customer_email": email or (license_obj.get("customer_email") if license_obj else None),
        "tier_name": license_obj.get("tier") if license_obj else None,
        "license": license_obj,
        "license_file_path": license_obj.get("license_file_path") if license_obj else None,
    })


def payment_failed_page(request):
    """Payment failed landing page (Razorpay redirect target)."""
    error = request.GET.get("error_description") or request.GET.get("error")
    return render(request, "dashboard/payment_failed.html", {
        "error_detail": {"message": error} if error else None,
    })


# ============================================================================
# Authentication: Register + Password Reset
# ============================================================================

from django.contrib.auth import authenticate, login as django_login
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sites.shortcuts import get_current_site
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.conf import settings


def register_view(request):
    """User registration (self-service signup)."""
    if request.user.is_authenticated:
        return redirect("/")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        email = request.POST.get("email", "").strip()
        password1 = request.POST.get("password1", "")
        password2 = request.POST.get("password2", "")
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()

        errors = []
        if not username:
            errors.append("Username is required")
        elif len(username) < 3:
            errors.append("Username must be at least 3 characters")
        elif User.objects.filter(username=username).exists():
            errors.append("Username already taken")

        if not email:
            errors.append("Email is required")
        elif User.objects.filter(email=email).exists():
            errors.append("Email already registered")

        if not password1:
            errors.append("Password is required")
        elif len(password1) < 8:
            errors.append("Password must be at least 8 characters")
        elif password1 != password2:
            errors.append("Passwords do not match")

        if not errors:
            try:
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password1,
                    first_name=first_name or "",
                    last_name=last_name or "",
                )
                django_login(request, user)
                messages.success(request, "Account created successfully! Welcome.")
                return redirect("/")
            except Exception as exc:
                errors.append(f"Registration failed: {exc}")

        return render(request, "dashboard/register.html", {
            "errors": errors,
            "form_data": {
                "username": username, "email": email,
                "first_name": first_name, "last_name": last_name,
            },
        })

    return render(request, "dashboard/register.html", {"errors": [], "form_data": {}})


def password_reset_request(request):
    """Step 1: User enters email → send reset link."""
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            # Don't reveal whether email exists — show success anyway
            return render(request, "dashboard/password_reset_done.html")

        # Generate reset token + uid
        token = default_token_generator.make_token(user)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        current_site = get_current_site(request)
        protocol = "https" if request.is_secure() else "http"

        reset_url = f"{protocol}://{current_site.domain}/password-reset-confirm/{uid}/{token}/"

        # Send email
        try:
            send_mail(
                subject="JTech Tally Bridge — Password Reset",
                message=render_to_string("dashboard/password_reset_email.txt", {
                    "user": user,
                    "reset_url": reset_url,
                    "site_name": current_site.name,
                }),
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@jtech-tally-bridge.com"),
                recipient_list=[email],
                fail_silently=True,
            )
        except Exception:
            pass  # Email sending may fail in dev; still show success page

        return render(request, "dashboard/password_reset_done.html")

    return render(request, "dashboard/password_reset.html", {})


def password_reset_confirm(request, uidb64, token):
    """Step 2: User clicks reset link → set new password."""
    try:
        uid = urlsafe_base64_decode(uidb64).decode()
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is None or not default_token_generator.check_token(user, token):
        return render(request, "dashboard/password_reset_invalid.html", {})

    if request.method == "POST":
        password1 = request.POST.get("password1", "")
        password2 = request.POST.get("password2", "")
        errors = []
        if not password1:
            errors.append("Password is required")
        elif len(password1) < 8:
            errors.append("Password must be at least 8 characters")
        elif password1 != password2:
            errors.append("Passwords do not match")

        if not errors:
            user.set_password(password1)
            user.save()
            return render(request, "dashboard/password_reset_complete.html", {})

        return render(request, "dashboard/password_reset_confirm_form.html", {
            "uidb64": uidb64, "token": token, "errors": errors,
        })

    return render(request, "dashboard/password_reset_confirm_form.html", {
        "uidb64": uidb64, "token": token, "errors": [],
    })
