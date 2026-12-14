"""
JTech Tally Bridge - Tier configuration

Defines which features belong to which tier. Used by the feature
flag system to decide whether to allow an operation.

Tiers (ascending):
    free        - default, no license needed
    trial       - 14-day Pro access (auto-granted on start-trial)
    pro         - paid, ₹499/month individual accountants
    business    - paid, ₹1,499/month SME finance teams
    enterprise  - paid, ₹4,999+/month large orgs

Each tier inherits all features from the tier below it.
"""

# Tier ordering (lower index = fewer features)
TIER_ORDER = ["free", "trial", "pro", "business", "enterprise"]


def tier_rank(tier: str) -> int:
    """Return numeric rank of a tier (higher = more features)."""

    try:
        return TIER_ORDER.index(tier.lower())
    except ValueError:
        return 0


def tier_at_least(actual: str, required: str) -> bool:
    """Check if `actual` tier meets or exceeds `required` tier."""

    return tier_rank(actual) >= tier_rank(required)


# ----------------------------------------------------------------------------
# Feature catalog
# ----------------------------------------------------------------------------
# Every feature that the bridge gates. Codename is what code calls
# via `is_enabled("feature_codename")`.
#
# Convention: lowercase snake_case. Group by theme in comments.

FREE_FEATURES = {
    # Core connector
    "masters_read",
    "sync_companies",
    "sync_runs_audit",
    "incremental_sync",

    # Voucher reads - free tier limited to last 3 months
    "vouchers_read_limited",     # 3 months back from today

    # Single company only
    "single_company",

    # Basic reports
    "report_trial_balance",
    "report_profit_loss",
    "report_balance_sheet",
    "report_reconciliation",

    # CLI access
    "cli_access",

    # Excel export of FREE-tier reports only
    "excel_export_basic",

    # Compliance calendar is an informational due-date view.
    # Free for all so businesses know what's due; only the
    # auto-filing / push-to-portal actions are tier-gated.
    "compliance_calendar",
}


# Trial tier = identical to Pro (14-day full Pro access)
TRIAL_FEATURES = FREE_FEATURES | {
    "vouchers_read_unlimited",
    "multi_company_3",
    "report_day_book",
    "report_ledger_statement",
    "report_aging",
    "excel_export_all",
    "bank_reconciliation_basic",
    "scheduled_sync_hourly",
    "email_notifications",
    "web_dashboard",
    "single_user_dashboard",
    # Future Pro features - trial users get full Pro preview
    "recurring_vouchers",
    "voucher_templates",
    "document_attachments",
    "bulk_excel_import",
    "stock_ageing",
    "compliance_calendar",
    "telegram_alerts",
    "slack_alerts",
}


PRO_FEATURES = TRIAL_FEATURES | {
    # Already in TRIAL_FEATURES but listed here for clarity
    "recurring_vouchers",
    "voucher_templates",
    "document_attachments",
    "bulk_excel_import",
    "stock_ageing",
    "compliance_calendar",
    "telegram_alerts",
    "slack_alerts",
    # Additional Pro features
    "bank_reconciliation_full",       # full BRS with cheque tracking
    "document_expiry_alerts",         # GST cert, PAN expiry
    "multi_godown_transfers",         # stock transfer reports
    "gstin_validation",               # GSTIN format validation
    "report_purchase_analysis",       # full FY purchase tracking
    # Tier A quick wins (Tally add-on gap closure)
    "cheque_printing",                # print cheques from payment vouchers
    "barcode_printing",               # generate barcodes for stock items
    "item_price_list",                # price list generation
    "godown_transfer_reports",        # stock transfer analysis
    "godown_stock_summary",           # godown-wise stock position
    "ratio_analysis",                 # financial ratios
    "mis_dashboard",                  # KPI dashboard
    "voucher_locking",                # lock/unlock vouchers
    "excel_bulk_import",              # import vouchers from Excel
    "tally_xml_import",               # import Tally-format JSON/XML
    "tally_writeback",                 # WRITE to TallyPrime (CREATE vouchers)
    # Tier B - Medium effort features
    "batch_expiry_tracking",          # batch-wise stock with expiry
    "pharma_batch_tracking",          # pharma-specific batch + MRP + mfg date
    "neft_rtgs_extraction",           # extract NEFT/RTGS references
    "bill_wise_outstanding",          # bill-by-bill outstanding tracking
    "payment_reminders",              # multi-channel payment reminders
    "hsn_auto_suggest",               # HSN suggestion from item name
    "voucher_approval_workflow",      # draft → pending → approved → posted
    "module_level_permissions",       # per-user module restrictions
    "edit_log_field_level",           # field-level change tracking
    "multi_branch_reports",           # branch-wise P&L, BS
    "branch_performance_dashboard",   # compare branches
    "financial_statements_icai",      # ICAI format statements
    "financial_statements_schedule_iii",  # Companies Act Schedule III
}


BUSINESS_FEATURES = PRO_FEATURES | {
    # Multi-entity
    "multi_company_10",
    "multi_user_5",

    # Compliance reports
    "report_gstr1",
    "report_gstr3b",
    "report_gst_summary",
    "report_gstr2b_recon",        # when implemented

    # Advanced accounting
    "cost_centre_pl",             # when implemented
    "cash_flow_statement",        # when implemented
    "comparative_reports",        # when implemented
    "budget_variance",            # when implemented

    # Multi-currency & RCM
    "multi_currency",             # when implemented
    "rcm_tracking",               # when implemented
    "tcs_tracking",               # when implemented

    # Customer/vendor portals
    "customer_portal",            # when implemented
    "vendor_portal",              # when implemented
    "wp_customer_portal",         # WordPress plugin variant
    "credit_limit_tracking",      # when implemented
    "credit_period_alerts",       # when implemented

    # Integrations
    "whatsapp_business",          # when implemented
    "bank_statement_import",      # when implemented
    "razorpay_sync",              # when implemented
    "paytm_sync",                 # when implemented
    "woocommerce_sync",           # when implemented
    "shopify_sync",               # when implemented
    "google_drive_backup",        # when implemented
    "metabase_dashboards",        # when implemented
    "powerbi_connector",          # Power BI connector

    # Inventory alerts
    "stock_reorder_alerts",       # when implemented
    "batch_expiry_alerts",        # when implemented
    "abc_analysis",               # Pareto analysis
    "dead_stock_identification",  # when implemented
    "inventory_valuation",        # FIFO/LIFO/weighted avg
    "barcode_scanning",           # inventory scanning
    "hsn_auto_suggest",           # HSN from item name

    # Workflow
    "voucher_approval_workflow",  # draft → approved → posted
    "year_end_closing_wizard",    # FY closing
    "msme_classification",        # MSME tracking
    # Industry-specific (Tier B)
    "amazon_data_import",         # Amazon seller data import
    "construction_project_accounting",  # project-wise cost tracking
    "retail_pos_integration",     # POS sync
}


ENTERPRISE_FEATURES = BUSINESS_FEATURES | {
    # Multi-entity
    "multi_company_unlimited",
    "multi_user_unlimited",

    # Compliance automation
    "einvoice_generation",        # when implemented
    "eway_bill_generation",       # when implemented
    "tds_returns",                # when implemented
    "gstr9_annual",               # when implemented
    "gstr9c_audit",               # when implemented
    "equalisation_levy",          # when implemented

    # Advanced accounting
    "multi_branch_consolidation", # when implemented
    "job_costing",                # when implemented
    "manufacturing_bom",          # when implemented
    "manufacturing_journal",      # BOM execution
    "wip_tracking",               # work in progress
    "fixed_asset_register",       # when implemented
    "fixed_asset_depreciation",   # depreciation calc
    "payroll_integration",        # when implemented
    "salary_vouchers",            # auto salary vouchers
    "leave_encashment",           # HR accounting

    # Automation
    "ocr_bill_scanning",          # when implemented

    # Platform features
    "custom_plugins",
    "audit_trail",                # when implemented
    "openapi_docs",               # when implemented
    "jwt_api_tokens",             # when implemented
    "webhook_system",             # when implemented
    "on_prem_deployment",
    "sso_google_microsoft",       # when implemented
    "2fa",                        # when implemented
    "sentry_monitoring",          # when implemented
    "custom_integrations",
    # TDL customization
    "tdl_customization",              # generate + validate + deploy TDL
    # Write-back capabilities (Tally CREATE)
    "tally_write_vouchers",           # create vouchers in Tally
    "tally_write_excel_import",       # Excel → Tally vouchers
    "tally_write_ocr",                # OCR scan → Tally vouchers
    "tally_write_bank_statement",     # Bank statement → Tally receipts
    "tally_write_amazon_pos",         # Amazon/POS → Tally sales
    "tally_write_recurring",          # auto-generate recurring vouchers
    # AI/ML features (Tier: Enterprise)
    "ai_duplicate_detection",          # enhanced duplicate detection (fuzzy)
    "ai_anomaly_detection",            # enhanced anomaly detection (seasonal)
    "ai_chat_query",                   # natural language → SQL → table
    "ai_predictive_cash_flow",         # 30/60/90 day cash flow forecast
    "ai_smart_reconciliation",         # ML bank statement matching
    "ai_fraud_detection",              # pattern-based fraud detection
    "ai_auto_categorization",          # auto-classify uncategorized expenses
    "ai_vendor_payment_prediction",   # predict when vendor will be paid
    "ai_budget_recommendations",       # suggest budget from historical data
    "ai_ocr_line_items",              # OCR with line-item extraction
    # Mobile & Real-Time features
    "whatsapp_bot",                   # WhatsApp bot for NL queries
    "realtime_sync",                  # WebSocket live updates
    "push_notifications",             # Sync/alert push notifications
    "mobile_approvals",              # Approve vouchers from mobile
    "mobile_dashboard",              # Mobile-optimized dashboard (PWA)
    # Multi-accounting connectors
    "tally_connector",               # TallyPrime (existing)
    "zoho_books_connector",          # Zoho Books
    "busy_connector",                # Busy Accounting
    "marg_connector",                # Marg ERP
    "sap_b1_connector",              # SAP Business One
    "odoo_connector",                # Odoo
    "quickbooks_connector",          # QuickBooks Online
    "multi_accounting_connectors",   # switch between accounting systems
    # Compliance automation
    "gstr2b_auto_reconciliation",    # GSTR-2A/2B vs purchase auto-match
    "auto_einvoice_on_save",         # auto IRN when voucher saved
    "gst_return_filing",             # push GSTR-1/3B to portal
    "tds_quarterly_returns",         # 24Q/26Q/27Q TRACES format
    "gstr9_annual_return",           # GSTR-9 annual reconciliation
    "mca_filings",                   # AOC-4, MGT-7 auto-prep
    "income_tax_computation",        # advance tax + filing
    "msme_returns",                  # MSME-1 half-yearly
    "gst_reconciliation_dashboard",  # ITC matching dashboard
    # Monetization features
    "per_company_pricing",           # charge per company, not flat
    "addon_marketplace",             # third-party plugin marketplace
    "api_usage_pricing",             # metered API billing
    "ca_firm_license",               # manage 50+ clients
    "white_label",                   # CAs sell under own brand
    # Industry-specific verticals
    "industry_pharma",               # batch/expiry/MRP/Schedule H/H1
    "industry_retail",               # POS sync/barcode/reorder/daily summary
    "industry_manufacturing",        # BOM/job costing/WIP/machine-hour
    "industry_construction",         # project costing/BOQ/contractor mgmt
    "industry_education",            # fees/scholarship/payroll
    "industry_healthcare",           # patient billing/insurance/pharmacy
    "industry_logistics",            # trip costing/vehicle maint/freight
    "industry_real_estate",          # RERA/installment tracking
    # Integration ecosystem (additional)
    "integration_flipkart",          # Flipkart seller sync
    "integration_meesho",            # Meesho seller sync
    "integration_snapdeal",          # Snapdeal seller sync
    "integration_indiamart",         # IndiaMART leads sync
    "integration_tradeindia",        # TradeIndia leads sync
    "integration_zoho_crm",          # Zoho CRM sync
    "integration_salesforce",        # Salesforce sync
    "integration_hubspot",           # HubSpot sync
    "integration_pipedrive",         # Pipedrive sync
    "integration_telegram",          # Telegram bot
    "integration_ms_teams",          # MS Teams webhook
    "integration_slack",             # Slack webhook
    "integration_email_smtp",        # Email SMTP
    "integration_rbi_aa",            # RBI Account Aggregator
    "integration_hdfc_api",          # HDFC banking API
    "integration_icici_api",         # ICICI banking API
    "integration_phonepe",           # PhonePe Business
    "integration_stripe",            # Stripe India
    "integration_cashfree",          # Cashfree
    "integration_aws_s3",            # AWS S3 backup
    "integration_onedrive",          # OneDrive backup
    "integration_dropbox",           # Dropbox backup
    "integration_tableau",           # Tableau connector
    "integration_grafana",           # Grafana datasource
    "integration_looker",            # Looker connector
    "integration_gst_portal",        # GST portal direct API
    "integration_it_portal",         # Income Tax portal API
    "integration_mca_portal",        # MCA portal API
    "integration_epfo",              # EPFO portal API
    "integration_keka",              # Keka HR/payroll
    "integration_zoho_people",       # Zoho People
    "integration_greythr",           # GreytHR
    "integration_delhivery",         # Delhivery shipping
    "integration_bluedart",          # BlueDart shipping
    "integration_ekart",             # Ekart shipping
}


TIER_FEATURES = {
    "free": FREE_FEATURES,
    "trial": TRIAL_FEATURES,
    "pro": PRO_FEATURES,
    "business": BUSINESS_FEATURES,
    "enterprise": ENTERPRISE_FEATURES,
}


def features_for_tier(tier: str):
    """Return the set of features enabled for the given tier."""

    return TIER_FEATURES.get(tier.lower(), FREE_FEATURES)


def minimum_tier_for_feature(feature: str) -> str:
    """Return the lowest tier that includes the given feature."""

    for tier in TIER_ORDER:
        if feature in TIER_FEATURES[tier]:
            return tier
    raise ValueError(f"Unknown feature: {feature}")


# ----------------------------------------------------------------------------
# Tier limits (numerical caps)
# ----------------------------------------------------------------------------

TIER_LIMITS = {
    "free": {
        "max_companies": 1,
        "max_users": 1,
        "voucher_history_days": 90,    # 3 months
        "max_sync_runs_per_day": 5,
    },
    "trial": {
        "max_companies": 3,
        "max_users": 1,
        "voucher_history_days": None,  # unlimited
        "max_sync_runs_per_day": None,
        "trial_duration_days": 14,
    },
    "pro": {
        "max_companies": 3,
        "max_users": 1,
        "voucher_history_days": None,
        "max_sync_runs_per_day": None,
    },
    "business": {
        "max_companies": 10,
        "max_users": 5,
        "voucher_history_days": None,
        "max_sync_runs_per_day": None,
    },
    "enterprise": {
        "max_companies": None,         # unlimited
        "max_users": None,
        "voucher_history_days": None,
        "max_sync_runs_per_day": None,
    },
}


def get_limit(tier: str, limit_name: str):
    """Return a numerical limit for the tier, or None if unlimited."""

    return TIER_LIMITS.get(tier.lower(), TIER_LIMITS["free"]).get(limit_name)


# Trial configuration
TRIAL_DURATION_DAYS = 14
TRIAL_TIER = "trial"
TRIAL_FEATURES_SET = TRIAL_FEATURES

# License configuration
LICENSE_DURATION_DAYS = 365
LICENSE_GRACE_PERIOD_DAYS = 7
