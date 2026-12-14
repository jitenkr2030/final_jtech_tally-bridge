"""JTech Tally Bridge - API URL routes"""

from django.urls import path
from web.api import views
from web.api import billing_views

urlpatterns = [
    # Auth (session-based, kept for dashboard)
    path("auth/login/", views.api_login),
    path("auth/logout/", views.api_logout),
    # Note: JWT token endpoints at /api/auth/token/, /api/auth/token/refresh/,
    # /api/auth/token/verify/ are defined in web/urls.py

    # License (Wave 1)
    path("license/info/", views.license_info),
    path("license/activate/", views.activate_license_view),
    path("license/start-trial/", views.start_trial_view),
    path("license/deactivate/", views.deactivate_license_view),

    # Self-service billing portal (Gap 3 + Gap 5)
    path("billing/plans/", billing_views.billing_plans, name="billing_plans"),
    path("billing/signup/", billing_views.billing_signup, name="billing_signup"),
    path("billing/create-subscription/", billing_views.billing_create_subscription,
         name="billing_create_subscription"),
    path("billing/webhook/", billing_views.billing_webhook, name="billing_webhook"),
    path("billing/license/<str:email>/", billing_views.billing_license_status,
         name="billing_license_status"),
    path("billing/cancel/<str:subscription_id>/", billing_views.billing_cancel_subscription,
         name="billing_cancel_subscription"),
    path("billing/invoices/<str:email>/", billing_views.billing_invoices,
         name="billing_invoices"),
    path("billing/status/", billing_views.billing_status, name="billing_status"),

    # Companies
    path("companies/", views.companies),
    path("companies/<int:company_id>/select/", views.select_company_view),
    path("companies/current/", views.current_company),

    # Sync operations (Tier 1.1, 1.2)
    path("sync/freshness/", views.freshness),
    path("sync/history/", views.sync_history),
    path("sync/masters/", views.sync_masters),
    path("sync/vouchers/", views.sync_vouchers_view),

    # Masters
    path("masters/", views.masters),
    path("ledgers/", views.ledgers),
    path("groups/", views.groups),
    path("voucher-types/", views.voucher_types),
    path("stock-items/", views.stock_items),

    # Transactions
    path("vouchers/", views.vouchers),

    # Reports (Phase 4 + Tier 2.6/2.8)
    path("reports/trial-balance/", views.trial_balance),
    path("reports/profit-loss/", views.profit_loss),
    path("reports/balance-sheet/", views.balance_sheet),
    path("reports/day-book/", views.day_book),
    path("reports/ledger-statement/<str:ledger_name>/", views.ledger_statement),
    path("reports/gst-summary/", views.gst_summary),
    path("reports/gstr1/", views.gstr1),
    path("reports/gstr3b/", views.gstr3b),
    path("reports/aging/", views.aging),
    path("reports/bank-reconciliation/", views.bank_reconciliation),
    path("reports/reconcile/", views.reconcile),

    # Tier A reports
    path("reports/stock-ageing/", views.stock_ageing_api),
    path("reports/compliance-calendar/", views.compliance_calendar_api),
    path("reports/ratio-analysis/", views.ratio_analysis),
    path("reports/mis-dashboard/", views.mis_dashboard),
    path("reports/purchase-analysis/", views.purchase_analysis_api),
    path("reports/price-list/", views.price_list),
    path("reports/godown-transfers/", views.godown_transfers),
    path("reports/godown-stock/", views.godown_stock),
    path("reports/branch-pl/", views.branch_pl),
    path("reports/branch-dashboard/", views.branch_dashboard),
    path("reports/financial-statements/", views.financial_statements),

    # Tier B reports
    path("reports/batch-tracking/", views.batch_tracking),
    path("reports/batch-expiry-alerts/", views.batch_expiry_alerts),
    path("reports/pharma-batches/", views.pharma_batches),
    path("reports/neft-rtgs/", views.neft_rtgs),
    path("reports/bill-wise-outstanding/", views.bill_wise_outstanding),
    path("reports/construction-projects/", views.construction_projects),

    # Cheque & Barcode
    path("cheque/banks/", views.cheque_banks),
    path("cheque/print/", views.cheque_print),
    path("barcodes/", views.barcodes),

    # GSTIN + HSN
    path("validate-gstin/", views.validate_gstin),
    path("hsn-suggest/", views.hsn_suggest),

    # Excel exports (Tier 2.7)
    path("export/<str:report_type>/", views.export_excel),

    # Admin
    path("admin/voucher-workflow/", views.voucher_workflow),
    path("admin/edit-log/", views.edit_log),
    path("admin/permissions/", views.permissions),
    path("admin/audit-log/", views.audit_log),
    path("admin/voucher-lock/", views.voucher_lock),
    path("admin/voucher-unlock/", views.voucher_unlock),
    path("admin/voucher-locked/", views.voucher_locked_list),
    path("admin/voucher-lock-period/", views.voucher_lock_period),
    path("admin/payment-reminders/", views.payment_reminders),
    path("admin/construction-project-create/", views.construction_project_create),

    # Integrations
    path("integrations/amazon/", views.amazon_sync),
    path("integrations/pos/", views.pos_sync),

    # AI
    path("ai/detect-duplicates/", views.detect_duplicates),
    path("ai/detect-anomalies/", views.detect_anomalies),

    # Connection profiles
    path("profiles/", views.profiles),
    path("profiles/<str:name>/", views.profile_detail),
    path("profiles/active/", views.active_profile),

    # Customer portal API
    path("portal/customers/", views.api_list_customers_portal),
    path("portal/statement/", views.api_customer_statement_portal),
    path("portal/outstanding/", views.api_customer_outstanding_portal),

    # Config status for all integrations
    path("integrations/status/", views.integration_status),

    # WhatsApp Bot webhook
    path("whatsapp/webhook/", views.whatsapp_webhook),

    # Real-time polling
    path("realtime/status/", views.realtime_status),
    path("realtime/events/", views.realtime_events),

    # Notifications
    path("notifications/", views.get_notifications_api),
    path("notifications/<int:nid>/read/", views.mark_notification_read),
    path("notifications/check/", views.check_notifications),

    # AI chat query
    path("ai/chat/", views.ai_chat_query),
    path("ai/cashflow/", views.ai_cashflow),
    path("ai/fraud/", views.ai_fraud),
    path("ai/categorize/", views.ai_categorize),
    path("ai/vendor-predict/", views.ai_vendor_predict),
    path("ai/budget/", views.ai_budget),
    path("ai/queries/", views.ai_list_queries),

    # Industry verticals (Wave 7)
    path("industries/", views.industries_list_view),
    path("industries/pharma/", views.industry_pharma_view),
    path("industries/retail/", views.industry_retail_view),
    path("industries/manufacturing/", views.industry_manufacturing_view),
    path("industries/construction/", views.industry_construction_view),
    path("industries/healthcare/", views.industry_healthcare_view),
    path("industries/logistics/", views.industry_logistics_view),
    path("industries/real-estate/", views.industry_real_estate_view),

    # Integration ecosystem (Wave 8)
    path("integrations/all-status/", views.integration_status_all),
    path("integrations/ecommerce/<str:platform>/sync/", views.ecommerce_sync_view),
    path("integrations/crm/<str:platform>/sync/", views.crm_sync_view),
    path("integrations/comm/<str:channel>/send/", views.comm_send_view),
    path("integrations/govt/<str:portal>/", views.govt_portal_view),

    # Future feature modules
    path("voucher-templates/", views.voucher_templates_view),
    path("document-attachments/", views.document_attachments_view),
    path("bulk-excel-import/", views.bulk_excel_import_view),
    path("currency/convert/", views.currency_convert_view),
    path("currency/rates/", views.currency_rates_view),
    path("rcm/register/", views.rcm_register_view),
    path("tcs/summary/", views.tcs_summary_view),
    path("credit-limits/", views.credit_limits_view),
    path("msme/classify/", views.msme_classify_view),
    path("msme/return/", views.msme_return_view),
    path("year-end/checklist/", views.year_end_checklist_view),
    path("inventory/abc/", views.inventory_abc_view),
    path("inventory/dead-stock/", views.inventory_dead_stock_view),
    path("inventory/valuation/", views.inventory_valuation_view),
    path("roles/", views.roles_view),
    path("2fa/setup/", views.two_fa_setup_view),
    path("branches/consolidate/", views.branch_consolidate_view),
    path("documents/expiry-alerts/", views.document_expiry_alerts_view),
    path("godown/transfers/", views.godown_transfers_view),
    path("compliance/tds-return/", views.tds_return_view),
    path("compliance/gstr9/", views.gstr9_view),
    path("compliance/gstr9c/", views.gstr9c_view),
    path("compliance/equalisation-levy/", views.equalisation_levy_view),
    path("compliance/gstr2b/import/", views.gstr2b_import_view),
    path("compliance/gstr2b/reconcile/", views.gstr2b_reconcile_view),
    path("reports/manufacturing/", views.report_manufacturing_view),
    path("reports/fixed-assets/", views.report_fixed_assets_view),
    path("reports/payroll/", views.report_payroll_view),

    # Batch scan - multiple invoices → multiple Tally vouchers
    path("scan/batch/", views.scan_batch_view),
]
