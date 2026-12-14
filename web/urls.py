"""Root URL configuration."""

from web.dashboard import views as dash_views
from django.contrib import admin
from django.urls import include, path
from django.http import JsonResponse
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

# Self-service billing portal pages (pricing, signup, payment success/failed)
# These live in the dashboard app but are mounted at the root URL space.
from web.dashboard.views import (
    pricing_page as views_pricing_pricing_page,
    signup_page as views_pricing_signup_page,
    payment_success_page as views_pricing_payment_success_page,
    payment_failed_page as views_pricing_payment_failed_page,
)


def health(request):
    """Comprehensive health check for production monitoring."""

    from datetime import datetime
    from pathlib import Path
    import shutil

    checks = {"status": "ok", "timestamp": datetime.utcnow().isoformat()}

    # 1. Database connectivity
    try:
        from storage.database import get_connection
        with get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {exc}"
        checks["status"] = "degraded"

    # 2. License status
    try:
        from core.licensing import get_active_license
        from core.feature_flags import current_tier
        lic = get_active_license()
        checks["license"] = {
            "status": "active" if lic else "free",
            "tier": current_tier(),
        }
        if lic:
            checks["license"]["days_until_expiry"] = lic.days_until_expiry()
    except Exception:
        checks["license"] = {"status": "unknown"}

    # 3. Disk space
    try:
        from config.settings import DATABASE_PATH
        usage = shutil.disk_usage(str(DATABASE_PATH.parent))
        checks["disk"] = {
            "total_gb": round(usage.total / (1024**3), 2),
            "used_gb": round(usage.used / (1024**3), 2),
            "free_gb": round(usage.free / (1024**3), 2),
            "free_pct": round(usage.free / usage.total * 100, 1),
        }
        if usage.free / usage.total < 0.1:
            checks["disk"]["warning"] = "Less than 10% free space"
            checks["status"] = "degraded"
    except Exception:
        pass

    # 4. Last successful sync
    try:
        from storage.sync_runs import get_sync_summary
        summary = get_sync_summary()
        if summary:
            checks["last_sync"] = summary[0]
        else:
            checks["last_sync"] = "never"
    except Exception:
        pass

    # 5. Version
    checks["version"] = "2.0.0"

    # Determine overall status
    if any(v == "error" or (isinstance(v, dict) and v.get("status") == "error")
           for v in checks.values()):
        checks["status"] = "down"
    elif any("error" in str(v) for v in checks.values()):
        checks["status"] = "degraded"

    status_code = 200 if checks["status"] == "ok" else 503 if checks["status"] == "down" else 200
    return JsonResponse(checks, status=status_code)


urlpatterns = [
    path("login/", dash_views.login_view, name="login"),
    path("register/", dash_views.register_view, name="register"),
    path("logout/", dash_views.logout_view, name="logout"),
    path("password-reset/", dash_views.password_reset_request, name="password_reset"),
    path("password-reset/done/", dash_views.password_reset_request, name="password_reset_done"),
    path("password-reset-confirm/<str:uidb64>/<str:token>/", dash_views.password_reset_confirm, name="password_reset_confirm"),

    path("admin/", admin.site.urls),
    path("health/", health),
    path("api/health/", health),

    # JWT authentication
    path("api/auth/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/auth/token/verify/", TokenVerifyView.as_view(), name="token_verify"),

    # OpenAPI/Swagger documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger_ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),

    # REST API
    path("api/", include("web.api.urls")),

    # Self-service billing portal (public, no login required)
    path("pricing/", views_pricing_pricing_page, name="pricing_page"),
    path("signup/", views_pricing_signup_page, name="signup_page"),
    path("payment-success/", views_pricing_payment_success_page, name="payment_success_page"),
    path("payment-failed/", views_pricing_payment_failed_page, name="payment_failed_page"),

    # Dashboard
    path("", include("web.dashboard.urls")),
]
