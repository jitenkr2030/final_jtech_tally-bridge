"""Dashboard URL routes"""

from django.urls import path
from web.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("sync-companies/", views.sync_companies_action, name="sync"),
    path("sync/", views.sync_view, name="sync_dashboard"),
    path("sync/masters/", views.sync_masters, name="sync_masters"),
    path("license/", views.license_view, name="license"),
    path("license/activate/", views.activate_license_action, name="license_activate"),
    path("license/start-trial/", views.start_trial_action, name="license_start_trial"),
    path("license/deactivate/", views.deactivate_license_action, name="license_deactivate"),
    path("select/<int:company_id>/", views.select, name="select"),
    path("ledgers/", views.ledgers_view, name="ledgers"),
    path("groups/", views.groups_view, name="groups"),
    path("voucher-types/", views.voucher_types_view, name="voucher_types"),
    path("stock-items/", views.stock_items_view, name="stock_items"),
    path("vouchers/", views.vouchers_view, name="vouchers"),
    path("reports/", views.reports_view, name="reports"),
    path("profiles/", views.profiles_view, name="profiles"),
    path("profiles/add/", views.add_profile, name="add_profile"),

    # Tier A + B new pages
    path("mis-dashboard/", views.mis_dashboard_view, name="mis_dashboard"),
    path("ratio-analysis/", views.ratio_analysis_view, name="ratio_analysis"),
    path("batch-tracking/", views.batch_tracking_view, name="batch_tracking"),
    path("bill-wise/", views.bill_wise_view, name="bill_wise"),
    path("neft-rtgs/", views.neft_rtgs_view, name="neft_rtgs"),
    path("branch-dashboard/", views.branch_dashboard_view, name="branch_dashboard"),
    path("financial-statements/", views.financial_statements_view, name="financial_statements"),
    path("workflow/", views.workflow_view, name="workflow"),
    path("permissions/", views.permissions_view, name="permissions"),
    path("edit-log/", views.edit_log_view, name="edit_log"),
    path("audit-log/", views.audit_log_view, name="audit_log"),
    path("api-docs/", views.api_docs_view, name="api_docs"),

    # Mobile & Real-Time
    path("mobile/", views.mobile_dashboard_view, name="mobile_dashboard"),

    # Customer portal
    path("portal/", views.portal_login, name="portal_login"),
    path("portal/dashboard/", views.portal_dashboard, name="portal_dashboard"),
]
