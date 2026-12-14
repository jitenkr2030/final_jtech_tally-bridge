# JTech Tally Bridge — Developer Manual

**Audience:** Software engineers extending, customizing, or contributing to the JTech Tally Bridge codebase.
**Scope:** Architecture, project layout, environment setup, core modules, connectors, industries, integrations, AI/ML, compliance, database, web, scheduler, CLI, feature development, testing, code style, performance, security, CI/CD, contributing, glossary, and appendix.
**Project facts:** Python 3.11+, 270 Python files, 46,000+ lines, 7 accounting connectors, 8 industry verticals, 30+ third-party integrations, 101 REST endpoints, 183 CLI subcommands, 5 freemium tiers gated by 200+ feature flags.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Project Structure](#2-project-structure)
3. [Setting Up Development Environment](#3-setting-up-development-environment)
4. [Core Modules In-Depth](#4-core-modules-in-depth)
5. [Universal Connector Architecture](#5-universal-connector-architecture)
6. [Industry Vertical Architecture](#6-industry-vertical-architecture)
7. [Integration Architecture](#7-integration-architecture)
8. [AI/ML Implementation](#8-aiml-implementation)
9. [Compliance Modules](#9-compliance-modules)
10. [Database Layer](#10-database-layer)
11. [Web Layer](#11-web-layer)
12. [Scheduler](#12-scheduler)
13. [CLI Architecture](#13-cli-architecture)
14. [Adding New Features — Step by Step](#14-adding-new-features--step-by-step)
15. [Testing](#15-testing)
16. [Code Style & Conventions](#16-code-style--conventions)
17. [Performance Considerations](#17-performance-considerations)
18. [Security](#18-security)
19. [CI/CD](#19-cicd)
20. [Contributing](#20-contributing)
21. [Glossary](#21-glossary)
22. [Appendix](#22-appendix)
23. [Maintainer Notes](#maintainer-notes)

---

## 1. Architecture Overview

### 1.1 High-Level Architecture Diagram

```
                ┌─────────────────────────────────────────────────────────┐
                │                    PRESENTATION LAYER                    │
                │   CLI (main.py)     Django REST API (web/api)            │
                │   183 subcommands   101 endpoints + Swagger              │
                │                     Django Dashboard (HTML templates)    │
                │                     Customer/Vendor Portals               │
                └──────────────┬───────────────────────────┬──────────────┘
                               │                           │
                ┌──────────────▼─────────┐   ┌─────────────▼──────────────┐
                │     AI / ML LAYER      │   │     INTEGRATIONS LAYER      │
                │  chat_query (NL→SQL)   │   │  ecommerce, crm, comm,      │
                │  anomaly_detector      │   │  banking, payments,         │
                │  cashflow_predictor    │   │  cloud_storage, bi_tools,   │
                │  fraud_detector        │   │  government, hr_payroll,    │
                │  ocr_tally_write       │   │  shipping, sso              │
                │  auto_categorizer      │   │  (30+ third-party adapters) │
                │  vendor_payment_pred   │   └─────────────────────────────┘
                │  budget_recommender    │
                │  whatsapp_bot          │
                └──────────────┬─────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │                    SERVICE LAYER                         │
        │  audit_trail   edit_log        monetization              │
        │  notifications payment_reminders  report_service         │
        │  scheduled_reports  sync_service  webhooks               │
        └──────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │                  INDUSTRY VERTICALS                      │
        │  pharma  retail  manufacturing  construction             │
        │  education  healthcare  logistics  real_estate           │
        │  (tier-gated via @requires_feature("industry_*"))        │
        └──────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │                COMPLIANCE AUTOMATION                     │
        │  einvoice  eway_bill  gstr2b_import  gstr2b_recon        │
        │  gst_filing  tds_returns  gstr9  gstr9c                  │
        │  mca_filings  income_tax  msme_returns  equalisation_levy│
        └──────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │                   CORE LAYER (19 modules)                │
        │  connection  connection_manager  retry  xml_sanitizer    │
        │  xml_parser  tally_writer  voucher_validator             │
        │  voucher_locking  voucher_workflow  tally_request        │
        │  licensing  tier_config  feature_flags                   │
        │  tdl_generator  tdl_validator  tdl_deployer  tdl_manager │
        │  module_permissions  company_context  balance_parser     │
        │  gstin_validator  hsn_suggest  incremental_sync          │
        │  sync_tracker  plugins                                    │
        └──────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │              UNIVERSAL CONNECTOR LAYER                   │
        │  AccountingConnector ABC (connectors/base.py)            │
        │  ┌────────┬──────┬──────┬─────┬───────┬──────┬─────────┐│
        │  │ Tally  │ Zoho │ Busy │ Marg│ SAPB1 │ Odoo │ QB      ││
        │  └────────┴──────┴──────┴─────┴───────┴──────┴─────────┘│
        └──────────────────────┬──────────────────────────────────┘
                               │
        ┌──────────────────────▼──────────────────────────────────┐
        │            STORAGE / PERSISTENCE LAYER                   │
        │  SQLite (schema v4)  WAL mode  auto-migration runner     │
        │  repositories (base, master, voucher)                    │
        │  license_state  company_registry  sync_runs              │
        └─────────────────────────────────────────────────────────┘
```

### 1.2 Layer Breakdown

| Layer | Location | Responsibility |
|-------|----------|----------------|
| Connectors | `connectors/` | Abstract accounting systems behind a single ABC; 7 implementations. |
| Core | `core/` | Connection, XML parsing, voucher writing, licensing, TDL, feature flags. |
| Modules | `modules/` | Master and transaction readers (ledger, group, stock, voucher, cost-centre, godown). |
| Services | `services/` | Cross-cutting business services (audit, edit log, monetization, notifications, webhooks). |
| Web | `web/` | Django REST API, dashboard templates, portals, middleware. |
| AI | `ai/` | Rule-based NL→SQL, anomaly detection, cash flow, fraud, OCR, auto-categorization. |
| Integrations | `integrations/` | 30+ third-party adapters organized into 15 categories. |
| Industries | `industries/` | 8 vertical-specific business logic modules. |
| Compliance | `compliance/` | IRP e-invoice, NIC e-way bill, GSTR-2B recon, TDS, GSTR-9, MCA, income tax, MSME. |
| Storage | `storage/` | SQLite schema, migration runner, repositories. |
| Reports | `reports/` | 40+ financial, GST, reconciliation, industry reports. |
| Scheduler | `scheduler/` | Background master sync, scheduled reports, notifications. |
| Config | `config/` | Settings, profiles, logging. |

### 1.3 Read Flow (TallyPrime EXPORT)

```
HTTP request ──► core.connection.send_tally_request()
                     │
                     ▼
        ENVELOPE XML with <TALLYREQUEST>EXPORT</TALLYREQUEST>
                     │
                     ▼
            TallyPrime HTTP endpoint (default :9000)
                     │
                     ▼
        XML response (ENVELOPE/Body/DATA/TALLYMESSAGE)
                     │
                     ▼
            core.xml_parser.parse_xml()
                     │
                     ▼
            Module reader (modules/*.py)
                     │
                     ▼
            storage.database (SQLite UPSERT)
                     │
                     ▼
        API/UI consumes normalized rows
```

### 1.4 Write Flow (TallyPrime CREATE)

```
User input (CLI/API/OCR/Excel)
        │
        ▼
core.tally_writer.build_<type>_voucher()
        │
        ▼
core.voucher_validator.validate_voucher()
        │
        ▼
core.feature_flags.check_feature("tally_writeback")
        │
        ▼
Dry-run preview (optional) ──► user confirmation prompt
        │
        ▼
Construct CREATE XML envelope
        │
        ▼
core.xml_sanitizer.sanitize_xml()
        │
        ▼
core.connection.send_tally_request()
        │
        ▼
services.audit_trail.record() + services.edit_log.record()
        │
        ▼
TallyPrime persists voucher, returns GUID
```

### 1.5 Tech Stack

| Concern | Technology |
|---------|-----------|
| Language | Python 3.11+ (developed against 3.12/3.13) |
| Web framework | Django 5.x + Django REST Framework 3.15 |
| Auth | djangorestframework-simplejwt (JWT access + refresh) |
| API docs | drf-spectacular (OpenAPI 3, Swagger UI, ReDoc) |
| Database | SQLite (WAL mode, schema v4) |
| HTTP client | requests (with `Session` reuse) |
| Cryptography | cryptography (RSA-2048 + SHA-256 for licensing) |
| Excel | openpyxl |
| PDF | reportlab |
| Barcode | python-barcode |
| OCR | pytesseract + pdfplumber + Pillow + PyMuPDF |
| Static | WhiteNoise |
| WSGI | gunicorn |
| Reverse proxy | nginx |
| Process manager | systemd |
| Lint/format | black, isort, flake8, mypy |
| Tests | pytest + pytest-django |
| Scheduler | In-process loop (APScheduler optional) |
| Containerization | Docker + docker-compose |

---

## 2. Project Structure

```
jtech-tally-bridge/
├── main.py                     # CLI entry point — 183 subcommands via argparse
├── manage.py                   # Django management entry point
├── pyproject.toml              # black / isort / flake8 / mypy / pytest config
├── requirements.txt            # Pinned third-party dependencies
├── Dockerfile                  # Production image (Python slim + gunicorn)
├── docker-compose.yml          # Service composition (web + scheduler + nginx)
├── README.md                   # Project overview and quickstart
│
├── config/                     # Application configuration
│   ├── __init__.py
│   ├── settings.py             # BASE_DIR, DATABASE_PATH, DJANGO_* env reads
│   ├── profiles.py             # Connection profile persistence
│   └── logging_config.py       # get_logger(__name__) factory
│
├── core/                       # Core engine (19 modules)
│   ├── __init__.py
│   ├── connection.py           # send_tally_request (EXPORT only)
│   ├── connection_manager.py   # Active profile, WSL gateway, auto-discovery
│   ├── retry.py                # Retry policy for HTTP calls
│   ├── xml_sanitizer.py        # Strip invalid chars before POST
│   ├── xml_parser.py           # ElementTree helpers for ENVELOPE responses
│   ├── tally_request.py        # Build EXPORT request envelopes
│   ├── tally_writer.py         # CREATE XML voucher builders + batch + dry-run
│   ├── voucher_validator.py    # Pre-write validation rules
│   ├── voucher_locking.py      # Lock/unlock vouchers, lock period
│   ├── voucher_workflow.py     # draft → pending → approved → posted
│   ├── licensing.py            # RSA-SHA256 verify, trial, grace period
│   ├── tier_config.py          # Feature catalog (200+) + tier limits
│   ├── feature_flags.py        # @requires_feature, @requires_tier decorators
│   ├── tdl_generator.py        # TDL code builder
│   ├── tdl_validator.py        # TDL syntax/semantic checks
│   ├── tdl_deployer.py         # Copy .txt to Tally TDL folder + restart
│   ├── tdl_manager.py          # List/enable/disable/uninstall TDLs
│   ├── module_permissions.py   # Per-user role + module restrictions
│   ├── company_context.py      # Currently selected company state
│   ├── balance_parser.py       # Parse Tally "Rs 1,000 Dr" strings
│   ├── gstin_validator.py      # GSTIN format + checksum verification
│   ├── hsn_suggest.py          # HSN code suggestion from item name
│   ├── incremental_sync.py     # Resume from last_voucher_sync_at
│   ├── sync_tracker.py         # Sync run metadata
│   ├── plugins.py              # Plugin manifest loader
│   └── exceptions.py           # LicenseError, FeatureNotLicensedError, etc.
│
├── connectors/                 # Universal accounting connector layer
│   ├── __init__.py             # Auto-registers all 7 connectors
│   ├── base.py                 # AccountingConnector ABC + registry + auto-detect
│   ├── tally_connector.py      # TallyPrime adapter (default)
│   ├── zoho_books/             # Zoho Books REST adapter
│   ├── busy/                   # Busy Accounting adapter
│   ├── marg/                   # Marg ERP adapter
│   ├── sap_b1/                 # SAP Business One DI-API adapter
│   ├── odoo/                   # Odoo JSON-RPC adapter
│   └── quickbooks/             # QuickBooks Online adapter
│
├── modules/                    # Master + transaction readers
│   ├── __init__.py
│   ├── company_reader.py       # Discover companies from Tally
│   ├── ledger_reader.py        # Ledger master
│   ├── group_reader.py         # Group master
│   ├── stock_group_reader.py   # Stock Group master
│   ├── stock_item_reader.py    # Stock Item master
│   ├── uom_reader.py           # Units of measurement
│   ├── cost_centre_reader.py   # Cost centres
│   ├── cost_category_reader.py # Cost categories
│   ├── godown_reader.py        # Warehouses/godowns
│   ├── voucher_type_reader.py  # Voucher type master
│   ├── recurring_vouchers.py   # Recurring voucher engine
│   ├── transactions/
│   │   ├── voucher_reader.py        # Read vouchers (incremental or date-range)
│   │   ├── specialized_readers.py   # GST/sales/purchase-specific reads
│   │   └── recurring_vouchers.py    # Recurring voucher scheduler hooks
│   └── imports/
│       ├── excel_voucher_import.py  # Excel → voucher dict → Tally CREATE
│       └── tally_xml_import.py      # Import Tally-format XML/JSON
│
├── compliance/                 # Government compliance automation
│   ├── __init__.py
│   ├── einvoice.py             # IRP auth + IRN generate/cancel + QR code
│   ├── auto_einvoice.py        # Auto IRN on voucher save
│   ├── eway_bill.py            # NIC auth + e-way bill generate/cancel/extend
│   ├── gstr2b_import.py        # GSTR-2B JSON → SQLite
│   ├── gstr2b_recon.py         # GSTR-2B vs purchase reconciliation
│   ├── gst_filing.py           # Push GSTR-1/3B to GST portal
│   ├── tds_returns.py          # 24Q/26Q/27Q TRACES format
│   ├── gstr9.py                # GSTR-9 annual return
│   ├── gstr9c.py               # GSTR-9C reconciliation audit
│   ├── mca_filings.py          # AOC-4, MGT-7 prep
│   ├── income_tax.py           # Advance tax + ITR computation
│   ├── msme_returns.py         # MSME-1 half-yearly
│   └── equalisation_levy.py    # Equalisation levy computation
│
├── ai/                         # AI / ML modules (rule + statistical based)
│   ├── __init__.py
│   ├── chat_query.py           # NL → SQL with 15 patterns
│   ├── anomaly_detection.py    # Z-score + IQR outlier detection
│   ├── cash_flow_predictor.py  # 30/60/90 day forecast
│   ├── fraud_detection.py      # Pattern-based fraud rules
│   ├── ocr_bill_scanning.py    # Tesseract + invoice parsing
│   ├── ocr_tally_write.py      # OCR scan → voucher → Tally CREATE
│   ├── auto_categorizer.py     # Rule-based expense classification
│   ├── vendor_payment_predictor.py  # Vendor payment timing ML
│   ├── budget_recommender.py   # Category budget from historical averages
│   ├── smart_reconciliation.py # ML bank statement matching
│   ├── duplicate_detection.py  # Fuzzy duplicate voucher detection
│   └── whatsapp_bot.py         # WhatsApp webhook → NL chat → reply
│
├── integrations/               # Third-party integrations (15 categories)
│   ├── __init__.py
│   ├── ecommerce.py            # Flipkart, Meesho, Snapdeal, IndiaMART, TradeIndia
│   ├── crm.py                  # Zoho CRM, Salesforce, HubSpot, Pipedrive
│   ├── communication.py        # Telegram, MS Teams, Slack, Email SMTP
│   ├── banking.py              # RBI AA, HDFC API, ICICI API
│   ├── payments.py             # PhonePe, Stripe, Cashfree
│   ├── cloud_storage.py        # AWS S3, OneDrive, Dropbox
│   ├── bi_tools.py             # Tableau, Grafana, Looker
│   ├── government.py           # GST portal, IT portal, MCA portal, EPFO
│   ├── hr_payroll.py           # Keka, Zoho People, GreytHR
│   ├── shipping.py             # Delhivery, BlueDart, Ekart
│   ├── amazon/                 # Amazon Seller API client
│   ├── shopify/                # Shopify REST adapter
│   ├── woocommerce/            # WooCommerce adapter
│   ├── razorpay/               # Razorpay payment sync
│   ├── paytm/                  # Paytm Business sync
│   ├── pos/                    # POS hardware integration
│   ├── whatsapp/               # WhatsApp Business Cloud API
│   ├── wordpress/              # WordPress customer portal plugin
│   ├── google_drive/           # Google Drive backup
│   ├── metabase/               # Metabase embedded BI
│   ├── powerbi/                # Power BI dataset push
│   ├── sentry/                 # Sentry error monitoring setup
│   ├── sso/                    # Google + Microsoft SSO
│   └── bank_statement/         # Bank statement importer + Tally write
│
├── industries/                 # Industry vertical solutions
│   ├── __init__.py             # INDUSTRIES registry + is_industry_enabled()
│   ├── pharma.py               # Batch, expiry, Schedule H/H1
│   ├── retail.py               # POS sync, barcode, reorder
│   ├── manufacturing.py        # BOM, job costing, WIP
│   ├── construction.py         # Project costing, BOQ, RA bills
│   ├── education.py            # Fees, scholarships, payroll
│   ├── healthcare.py           # Patient billing, insurance
│   ├── logistics.py            # Trip costing, vehicle maintenance
│   └── real_estate.py          # RERA, installment tracking
│
├── services/                   # Cross-cutting business services
│   ├── __init__.py
│   ├── audit_trail.py          # Every CREATE/UPDATE/DELETE logged
│   ├── edit_log.py             # Field-level change tracking
│   ├── monetization.py         # Per-company pricing, addon marketplace
│   ├── notifications/          # Push + in-app notifications
│   ├── payment_reminders.py    # Multi-channel payment reminders
│   ├── report_service.py       # Report generation + caching layer
│   ├── scheduled_reports.py    # Email/schedule report distribution
│   ├── sync_service.py         # Orchestrate full sync sequence
│   └── webhooks.py             # Outbound webhook delivery
│
├── web/                        # Django web layer
│   ├── __init__.py
│   ├── settings.py             # Django config (REST_FRAMEWORK, JWT, CORS)
│   ├── urls.py                 # Top-level: admin, health, JWT, Swagger, api/
│   ├── wsgi.py                 # WSGI entry for gunicorn
│   ├── asgi.py                 # ASGI entry
│   ├── api/
│   │   ├── urls.py             # 101 REST endpoints
│   │   ├── views.py            # 200+ view functions
│   │   └── connection_profiles.py
│   ├── dashboard/
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── static/mobile.css
│   │   └── templates/dashboard/*.html
│   ├── middleware/
│   │   ├── license_middleware.py        # Inject tier into every request
│   │   └── request_id_middleware.py     # X-Request-ID correlation
│   ├── portals/
│   │   ├── customer_portal.py
│   │   └── vendor_portal.py
│   └── realtime/
│       └── __init__.py         # Polling-based realtime status
│
├── storage/                    # Persistence layer
│   ├── __init__.py
│   ├── database.py             # Schema v4 + auto-migration runner + WAL
│   ├── license_state.py        # License cache (DB-backed)
│   ├── company_registry.py     # Company selection state
│   ├── sync_runs.py            # Sync run metadata persistence
│   └── repositories/
│       ├── base_repository.py  # Generic CRUD base
│       ├── master_repo.py      # Ledger/group/stock reads
│       └── voucher_repo.py     # Voucher CRUD + filters
│
├── reports/                    # 40+ report modules
│   ├── __init__.py
│   ├── common.py               # Shared report helpers
│   ├── trial_balance.py
│   ├── profit_loss.py
│   ├── balance_sheet.py
│   ├── day_book.py
│   ├── ledger_statement.py
│   ├── aging.py
│   ├── bank_reconciliation.py
│   ├── reconciliation.py
│   ├── gst_reports.py
│   ├── gstr1.py
│   ├── gstr3b.py
│   ├── gst_recon_dashboard.py
│   ├── cash_flow.py
│   ├── comparative.py
│   ├── ratio_analysis.py
│   ├── mis_dashboard.py
│   ├── multi_branch.py
│   ├── branch_performance.py
│   ├── cost_centre_pl.py
│   ├── budget_variance.py
│   ├── stock_ageing.py
│   ├── godown_stock_summary.py
│   ├── godown_transfers.py
│   ├── batch_tracking.py
│   ├── pharma_batch.py
│   ├── manufacturing.py
│   ├── construction_project.py
│   ├── fixed_assets.py
│   ├── payroll.py
│   ├── cheque_printing.py
│   ├── barcode_printing.py
│   ├── price_list.py
│   ├── neft_rtgs.py
│   ├── bill_wise_outstanding.py
│   ├── purchase_analysis.py
│   ├── compliance_calendar.py
│   ├── excel_export.py
│   └── financial_statements.py
│
├── scheduler/                  # Background scheduler
│   ├── __init__.py
│   ├── runner.py               # while-loop dispatcher (30s tick)
│   └── tasks.py                # TASKS registry: master sync, transaction sync
│
├── scripts/                    # Operational scripts
│   ├── smoke_test.py           # End-to-end smoke test
│   ├── generate_keypair.py     # Generate RSA keypair for licensing
│   ├── issue_license.py        # Sign a license file with private key
│   └── backup.py               # SQLite + keys backup
│
├── tests/                      # Test suite
│   ├── __init__.py
│   ├── fixtures/
│   │   ├── test_private_key.pem
│   │   └── test_public_key.pem
│   ├── test_xml_parser.py
│   ├── test_xml_sanitizer.py
│   ├── test_balance_parser.py
│   ├── test_licensing.py
│   ├── test_module_permissions.py
│   ├── test_voucher_locking.py
│   ├── test_voucher_workflow.py
│   ├── test_company_registry.py
│   ├── test_ledger_reader.py
│   ├── test_gstin_validator.py
│   ├── test_hsn_suggest.py
│   ├── test_reports.py
│   ├── test_services.py
│   ├── test_industries.py
│   └── test_new_integrations.py
│
├── diagnostics/                # Diagnostic probes (excluded from lint)
│   ├── tally_probe.py
│   ├── inspect_tally_xml.py
│   ├── inspect_invalid_xml.py
│   └── ... (15+ diagnostic scripts)
│
├── plugins/                    # Example plugin
│   └── example_report/
│       ├── manifest.yaml
│       └── main.py
│
├── deploy/                     # Production deployment configs
│   ├── jtech-tally-bridge.service   # gunicorn systemd unit
│   ├── jtech-scheduler.service      # scheduler systemd unit
│   ├── gunicorn.conf.py
│   └── nginx.conf
│
├── keys/                       # License public key
│   └── public_key.pem
│
├── locale/hi/LC_MESSAGES/      # Hindi translation
│
└── data/                       # Runtime data (gitignored)
    ├── jtech_unified.sqlite3
    └── static/
```

### 2.1 Core Module Reference (tier_config.py is the central catalog)

The `core/` directory contains the engine. The most architecturally central files are:

- **`tier_config.py`** — Central feature catalog. Every feature in the system is declared here as a string in one of five sets (`FREE_FEATURES`, `TRIAL_FEATURES`, `PRO_FEATURES`, `BUSINESS_FEATURES`, `ENTERPRISE_FEATURES`). Tiers inherit upward; `tier_rank()` and `tier_at_least()` enable comparisons. The `TIER_LIMITS` table enforces numerical caps (max companies, voucher history days, sync runs per day).
- **`feature_flags.py`** — Decorator system. `@requires_feature("codename")` and `@requires_tier("pro")` wrap functions; on denial they raise `FeatureNotLicensedError` with a helpful activation message. Helpers `is_enabled()`, `check_feature()`, `check_tier()` support inline checks.
- **`licensing.py`** — RSA-2048 signed license loader. Multiple public keys are supported (production + test fixtures). On every tier-gated call, the cached license is consulted; if missing or expired beyond the 7-day grace, the call defaults to `free` tier.

---

## 3. Setting Up Development Environment

### 3.1 Clone and Bootstrap

```bash
git clone <repo-url> jtech-tally-bridge
cd jtech-tally-bridge

python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### 3.2 Pre-commit Hooks

A pre-commit configuration is expected at `.pre-commit-config.yaml` (create one if not present):

```yaml
repos:
  - repo: https://github.com/psf/black
    rev: 24.10.0
    hooks:
      - id: black
        language_version: python3.12
  - repo: https://github.com/pycqa/isort
    rev: 5.13.2
    hooks:
      - id: isort
  - repo: https://github.com/pycqa/flake8
    rev: 7.1.1
    hooks:
      - id: flake8
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.13.0
    hooks:
      - id: mypy
        additional_dependencies: [types-requests]
```

Install hooks:

```bash
pre-commit install
pre-commit run --all-files
```

### 3.3 IDE Recommendations

| IDE | Recommended extensions |
|-----|------------------------|
| VS Code | Python (ms-python), Pylance, Black Formatter, isort, Django (batisteo.vscode-django), SQLite Viewer |
| PyCharm | Python, Django, SQLite, requirements.txt, .env files support |

VS Code `settings.json` snippet:

```json
{
  "python.defaultInterpreterPath": "${workspaceFolder}/.venv/bin/python",
  "python.formatting.provider": "none",
  "[python]": { "editor.defaultFormatter": "ms-python.black-formatter" },
  "isort.args": ["--profile", "black"],
  "python.testing.pytestEnabled": true,
  "python.testing.pytestArgs": ["tests/"]
}
```

### 3.4 Environment Variables

Copy `.env.example` (create one if absent) and populate:

```bash
# TallyPrime connection
TALLY_HOST=127.0.0.1
TALLY_PORT=9000
TALLY_PROFILE=default

# Django
DJANGO_SECRET_KEY=change-me-in-production
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1

# License issuer (dev only)
LICENSE_PRIVATE_KEY_PATH=keys/dev_private.pem
LICENSE_PUBLIC_KEY_PATH=keys/public_key.pem

# IRP / NIC sandbox
IRP_ENVIRONMENT=sandbox
IRP_CLIENT_ID=
IRP_CLIENT_SECRET=
IRP_GSTIN=

# Integrations (only set what you will test)
AMAZON_SP_API_REFRESH_TOKEN=
RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
WHATSAPP_TOKEN=
```

### 3.5 Generate Dev RSA Keypair for Licensing

```bash
openssl genrsa -out keys/dev_private.pem 2048
openssl rsa -in keys/dev_private.pem -pubout -out keys/public_key.pem
chmod 600 keys/dev_private.pem
```

Or use the bundled helper:

```bash
python scripts/generate_keypair.py
```

To issue a development license:

```bash
python scripts/issue_license.py \
  --tier enterprise \
  --customer "Dev Test" \
  --days 365 \
  --private-key keys/dev_private.pem \
  --out data/dev_license.json
```

### 3.6 Run Tests

```bash
pytest tests/ -v
```

Expected: 188 tests passing across 15 test files.

### 3.7 Smoke Tests

```bash
python scripts/smoke_test.py                 # End-to-end bridge smoke
python scripts/smoke_test_industries.py      # All 8 verticals (if present)
```

### 3.8 Django Sanity Checks

```bash
python manage.py check
python manage.py migrate --run-syncdb
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8000
```

### 3.9 Useful Makefile Targets (optional)

```makefile
venv:        ; python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
test:        ; pytest tests/ -v
lint:        ; black . && isort . && flake8 . && mypy core web
smoke:       ; python scripts/smoke_test.py
run-web:     ; python manage.py runserver 0.0.0.0:8000
run-sched:   ; python main.py run-scheduler
docker-up:   ; docker-compose up --build
```

---

## 4. Core Modules In-Depth

### 4.1 Connection Management

Files: `core/connection.py`, `core/connection_manager.py`, `core/retry.py`, `core/xml_sanitizer.py`.

#### 4.1.1 TallyPrime HTTP XML API

TallyPrime exposes a single HTTP endpoint (default `http://127.0.0.1:9000`) that accepts an XML envelope and returns an XML envelope. Two operations are supported:

| `TALLYREQUEST` value | Purpose |
|----------------------|---------|
| `EXPORT` | Read data (companies, masters, vouchers, balances). |
| `CREATE` | Write data (vouchers, masters, TDL deployments). |

Request envelope shape (EXPORT):

```xml
<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>EXPORT</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Company</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCurrentCompany>Company Name</SVCurrentCompany>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE/>
    </DATA>
  </BODY>
</ENVELOPE>
```

#### 4.1.2 Auto-Discovery vs Manual Profile

`connection_manager.get_active_connection()` resolves the active profile in this order:

1. `TALLY_PROFILE` env var → look up named profile in `app_settings`.
2. `TALLY_HOST` + `TALLY_PORT` env vars → synthesized profile.
3. WSL gateway detection: if running under WSL and `TALLY_HOST` is `127.0.0.1`, automatically rewrite to the Windows host IP (read from `/etc/resolv.conf`).
4. Default fallback: `http://127.0.0.1:9000`.

#### 4.1.3 WSL Gateway Detection

WSL1/WSL2 cannot reach `127.0.0.1` on the Windows host. The bridge auto-detects the Windows host IP from `/etc/resolv.conf` `nameserver` line and rewrites the URL. The detection is logged at INFO level for transparency.

#### 4.1.4 Retry Mechanism

`core/retry.py` provides a configurable retry policy:

- Default 3 attempts with exponential backoff (0.5s, 1s, 2s).
- Retries on `requests.ConnectionError` and `requests.Timeout`.
- Does NOT retry on `requests.HTTPError` (4xx is a client error, not transient).

#### 4.1.5 XML Sanitization

`core/xml_sanitizer.py` strips characters invalid in XML 1.0 (control chars except `\t\r\n`) before posting to Tally. Without sanitization, Tally returns a 500 with no diagnostics.

### 4.2 XML Parser

File: `core/xml_parser.py`.

Tally responses follow a nested envelope. The parser provides helpers that abstract the ElementTree boilerplate:

```python
from core.xml_parser import parse_xml, local_name, get_field, count_elements

root = parse_xml(response.content)
# Walk: ENVELOPE → BODY → DATA → TALLYMESSAGE → ...
for msg in root.iter():
    if local_name(msg) == "TALLYMESSAGE":
        ledger_name = get_field(msg, "NAME")
        closing = get_field(msg, "CLOSINGBALANCE")
```

Helpers:

| Function | Returns |
|----------|---------|
| `parse_xml(content)` | ElementTree root, strips namespaces. |
| `local_name(elem)` | Tag name without namespace prefix. |
| `get_field(elem, tag)` | Text of first matching descendant, or `None`. |
| `count_elements(root, tag)` | Number of elements with that local name. |
| `get_name(elem)` | Convenience for `NAME` field. |

### 4.3 Tally Writer

File: `core/tally_writer.py` (830 lines). The CREATE/write-back engine.

#### 4.3.1 Voucher Builders

Each builder takes a dict of voucher fields, validates them, and returns a `<TALLYMESSAGE>` XML fragment:

| Function | Voucher type | Ledger allocation pattern |
|----------|--------------|---------------------------|
| `build_sales_voucher()` | Sales | Party Dr / Sales + Tax Cr |
| `build_purchase_voucher()` | Purchase | Purchase + Tax Dr / Party Cr |
| `build_receipt_voucher()` | Receipt | Bank Dr / Party Cr |
| `build_payment_voucher()` | Payment | Party Dr / Bank Cr |
| `build_journal_voucher()` | Journal | Arbitrary ledger pairs |
| `build_contra_voucher()` | Contra | Bank ↔ Cash |

#### 4.3.2 CREATE XML Envelope

```xml
<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>CREATE</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVCurrentCompany>Company Name</SVCurrentCompany>
      </STATICVARIABLES>
    </DESC>
    <DATA>
      <TALLYMESSAGE>
        <VOUCHER VCHTYPE="Sales" ACTION="Create">
          <DATE>20251130</DATE>
          <VOUCHERNUMBER>S-001</VOUCHERNUMBER>
          <!-- ledger allocations -->
        </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
```

#### 4.3.3 Validation

`core/voucher_validator.py` enforces:

- Required fields present (voucher_type, voucher_date, ledger_allocations).
- At least 2 ledger allocations (double-entry).
- Debit total equals credit total.
- Date is in YYYYMMDD format.
- Ledger names are non-empty and XML-safe.
- Amount is a positive number where applicable.

Returns a `List[str]` of error messages; empty list = valid.

#### 4.3.4 Dry-Run and Confirmation

Every write path supports `dry_run=True` to preview the XML without posting. The CLI gate additionally prompts `y/N` before posting unless `--yes` is passed.

#### 4.3.5 Batch Creation

`create_vouchers_batch(vouchers: List[dict])` packs up to `MAX_VOUCHERS_PER_BATCH = 100` vouchers per HTTP call. Returns per-voucher status (created / failed / reason).

#### 4.3.6 Voucher Locking

`core/voucher_locking.py` provides:

- `lock_voucher(voucher_id, user, reason)` — Prevent edits.
- `unlock_voucher(voucher_id, user)` — Lift lock.
- `set_lock_period(company_id, date_to)` — Lock all vouchers before a date (year-end close).
- `is_locked(voucher_id)` — Check.

Tier-gated by `voucher_locking`.

#### 4.3.7 Voucher Workflow

`core/voucher_workflow.py` implements the approval pipeline:

```
draft  ──submit──►  pending  ──approve──►  approved  ──post──►  posted
   ▲                   │                      │
   └──────reject───────┘                      │
   ▲                                          │
   └──────────────withdraw────────────────────┘
```

Each transition is logged in `audit_trail` and `edit_log`. Tier-gated by `voucher_approval_workflow`.

### 4.4 Licensing System

Files: `core/licensing.py`, `core/tier_config.py`, `core/feature_flags.py`, `storage/license_state.py`.

#### 4.4.1 License File Format

A license file is a JSON document with payload + RSA-SHA256 signature:

```json
{
  "license_id": "uuid-v4",
  "customer": "Customer Name",
  "tier": "enterprise",
  "issued_at": "2025-11-01T10:00:00Z",
  "expires_at": "2026-11-01T10:00:00Z",
  "installation_id": "host-uuid",
  "features": ["tally_writeback", "einvoice_generation", "..."],
  "limits": {"max_companies": null, "max_users": null},
  "signature": "base64(RSA-SHA256(payload))"
}
```

The signature is computed over the canonical JSON (sorted keys, no whitespace) of all fields except `signature`.

#### 4.4.2 Five Tiers

| Tier | Rank | Pricing | Max companies | Max users | Voucher history |
|------|------|---------|---------------|-----------|------------------|
| free | 0 | Free | 1 | 1 | 90 days |
| trial | 1 | 14-day Pro trial | 3 | 1 | Unlimited |
| pro | 2 | INR 499/mo | 3 | 1 | Unlimited |
| business | 3 | INR 1,499/mo | 10 | 5 | Unlimited |
| enterprise | 4 | INR 4,999+/mo | Unlimited | Unlimited | Unlimited |

Each tier inherits all features from the tier below (set union). Defined in `TIER_FEATURES` and `TIER_LIMITS`.

#### 4.4.3 Feature Catalog (200+)

The catalog lives in `core/tier_config.py`. Naming convention: lowercase snake_case grouped by theme. Examples:

- `masters_read`, `sync_companies`, `incremental_sync` (free)
- `voucher_locking`, `cheque_printing`, `barcode_printing` (pro)
- `report_gstr1`, `report_gstr3b`, `customer_portal`, `vendor_portal` (business)
- `einvoice_generation`, `eway_bill_generation`, `industry_pharma`, `ai_chat_query` (enterprise)
- `integration_*` (each third-party integration has its own flag)

#### 4.4.4 Decorators

```python
from core.feature_flags import requires_feature, requires_tier

@requires_feature("report_gstr1")
def generate_gstr1():
    ...

@requires_tier("business")
def export_consolidated_branch_reports():
    ...
```

The decorator stores the requirement on `wrapper.__required_feature__` / `wrapper.__required_tier__`, which is useful for documentation generation and for tests that bypass enforcement via `func.__wrapped__()`.

#### 4.4.5 License Activation Flow

```
load_license_file(path)
    │
    ▼
parse JSON payload + signature
    │
    ▼
load trusted public keys (keys/public_key.pem + tests/fixtures/test_public_key.pem)
    │
    ▼
verify signature against EACH public key (accept any match)
    │
    ▼
check expiry (expires_at + LICENSE_GRACE_PERIOD_DAYS = 7 days)
    │
    ▼
cache verified license in storage/license_state (SQLite table license_cache)
    │
    ▼
every tier-gated call: consult cache (no re-verify on each call)
```

If verification fails: `LicenseInvalidError`.
If past grace: `LicenseExpiredError` (feature flags fall back to free tier).
If no license: defaults to free tier (no exception unless a feature is gated).

#### 4.4.6 Trial System

- `start_trial()` grants 14-day Pro-equivalent access.
- One trial per installation (tracked in `app_settings` by `installation_id`).
- `TrialAlreadyUsedError` if a second start is attempted.
- `TrialExpiredError` if invoked after expiry.

#### 4.4.7 Grace Period

After `expires_at`, the license continues to function for 7 additional days (`LICENSE_GRACE_PERIOD_DAYS`). During this window the bridge logs a warning on every tier-gated call. After the grace period elapses, all gated features raise `LicenseExpiredError`.

#### 4.4.8 Helper API

| Helper | Behavior |
|--------|----------|
| `is_enabled(feature)` | `True` if feature is in current tier's set. |
| `check_feature(feature)` | Raise if not enabled; return `True` otherwise. |
| `check_tier(required_tier)` | Raise if current tier is below required. |
| `current_tier()` | String name of current tier (`free`/`trial`/...). |
| `get_max_companies()` | Numerical limit or `None` for unlimited. |
| `get_max_users()` | Numerical limit or `None`. |
| `get_voucher_history_days()` | Days or `None` (unlimited). |
| `get_max_sync_runs_per_day()` | Numerical limit or `None`. |

### 4.5 TDL Customization

Files: `core/tdl_generator.py`, `core/tdl_validator.py`, `core/tdl_deployer.py`, `core/tdl_manager.py`.

TDL (Tally Definition Language) is the customization language for TallyPrime. TDL files are plain text with a `.txt` or `.tdl` extension; TallyPrime compiles them into `.tcp` binaries when loaded.

#### 4.5.1 Built-in TDL Templates

Five built-in templates cover the most common customizations:

1. **JTech Reports Menu** — Adds a "JTech Reports" item to Gateway of Tally.
2. **Custom Voucher Type** — Defines a new voucher type with custom numbering.
3. **Custom Field on Voucher** — Adds a UDF (User Defined Field) on Sales/Purchase.
4. **Custom Report** — Standalone report with form/part/line/field hierarchy.
5. **Custom Menu** — Custom menu tree with sub-items and hotkeys.

#### 4.5.2 Generation

`tdl_generator.TDLBuilder` builds TDL code from definition objects. The builder exposes `add_menu_item()`, `add_report()`, `add_form()`, `add_part()`, `add_line()`, `add_field()`, and `add_attribute()`. The result is a string of TDL source text.

TDL hierarchy: `Report → Form → Part → Line → Field`.

TDL syntax:

```
[Definition: Name]        ;; new definition
[#Definition: Name]       ;; modify existing definition
[!Form: Name]             ;; new form variant
Add : Attribute : Value   ;; add attribute
Delete : Attribute        ;; remove attribute
Set as : "value"          ;; set field value
Option : Name : Condition ;; conditional option
```

#### 4.5.3 Validation

`tdl_validator.validate(tdl_text)` checks:

- Brace/bracket balance (`[` `]` `{` `}`).
- Quote balance (`"`).
- Section headers are well-formed (`[Type: Name]`).
- No unterminated lines (trailing `\`).
- Semantic checks: `Report` referenced by `Menu` item exists; `Form` referenced by `Report` exists; etc.

Returns `List[str]` of errors and warnings.

#### 4.5.4 Deployment

`tdl_deployer.deploy(tdl_text, name)`:

1. Write `name.txt` to a temporary path.
2. Copy to the TallyPrime TDL folder (default `%TALLY_HOME%\TDL` on Windows).
3. Optionally trigger TallyPrime reload via the `tally.ini` `TDL=<path>` directive.
4. Restart TallyPrime (if `TALLY_RESTART_ON_DEPLOY=1`).

#### 4.5.5 Manager

`tdl_manager` provides:

- `list_deployed()` — List deployed TDLs from `app_settings`.
- `enable(name)` / `disable(name)` — Toggle without uninstall.
- `uninstall(name)` — Remove file and registry entry.

Tier-gated by `tdl_customization`.

### 4.6 Module Permissions

File: `core/module_permissions.py`.

Per-user module restrictions layered on top of tier gating. A user may have a Pro license but be restricted from the `compliance` module by an admin.

#### 4.6.1 Roles

| Role | Permissions |
|------|-------------|
| admin | All modules. |
| accountant | All accounting modules except admin functions. |
| approver | Approve/reject vouchers; read-only elsewhere. |
| viewer | Read-only across all modules. |

#### 4.6.2 Decorator

```python
from core.module_permissions import check_permission, require_permission

@require_permission("compliance")
def generate_einvoice():
    ...

# Inline check
check_permission(user, "compliance")  # raises PermissionDeniedError
```

Permissions are stored in `app_settings` keyed by `user_permission_<username>_<module>`.

### 4.7 Audit Trail & Edit Log

Files: `services/audit_trail.py`, `services/edit_log.py`.

#### 4.7.1 Audit Trail

Every CREATE / UPDATE / DELETE on a Tally-bound entity is logged with:

- Timestamp (UTC).
- User (from session or JWT claim).
- Action (`create`, `update`, `delete`, `lock`, `unlock`, `approve`, `post`).
- Entity type and ID.
- Before and after JSON snapshot.
- Request ID (correlated via `X-Request-ID` middleware).

Stored in the `audit_trail` SQLite table. Retained indefinitely (purge is a manual admin task).

#### 4.7.2 Edit Log

Field-level change tracking. When a voucher is edited, only the changed fields are recorded:

```
voucher_id=123 field="narration" old="A" new="B" user="alice" at="2025-11-30T12:00:00Z"
voucher_id=123 field="amount"    old=1000.0 new=1200.0 user="alice" at="2025-11-30T12:00:00Z"
```

Stored in the `edit_log` table. Useful for forensic analysis without replaying the full audit trail.

Tier-gated by `edit_log_field_level`.

---

## 5. Universal Connector Architecture

File: `connectors/base.py`.

### 5.1 Abstract Base Class

`AccountingConnector` is an ABC that every connector implements. The bridge never imports a concrete connector directly in business logic; it goes through `get_active_connector()` or `get_connector(type)`.

### 5.2 Required Methods

| Method | Returns | Purpose |
|--------|---------|---------|
| `name` (property) | `str` | Display name (e.g. "TallyPrime"). |
| `connector_type` (property) | `str` | Type code (e.g. "tally"). |
| `is_configured()` | `bool` | Has valid credentials / config. |
| `get_config_status()` | `Dict` | Config status dict for dashboard. |
| `test_connection()` | `Dict` | Ping/health check. |
| `discover_companies()` | `List[CompanyInfo]` | List entities. |
| `read_ledgers(company_id)` | `List[LedgerInfo]` | Ledger master. |
| `read_groups(company_id)` | `List[Dict]` | Group master. |
| `read_vouchers(company_id, date_from, date_to, voucher_type=None)` | `List[VoucherInfo]` | Vouchers in date range. |
| `write_voucher(company_id, voucher)` | `Dict` | Create a voucher. |
| `read_stock_items(company_id)` | `List[Dict]` | Stock item master. |
| `read_voucher_types(company_id)` | `List[Dict]` | Voucher type master. |

### 5.3 Standard Dataclasses

```python
@dataclass
class CompanyInfo:
    name: str
    reserved_name: str = ""
    starting_from: str = ""
    books_from: str = ""
    fiscal_year: str = ""
    currency: str = "INR"
    gstin: str = ""

@dataclass
class LedgerInfo:
    name: str
    reserved_name: str = ""
    parent_group: str = ""
    opening_balance: float = 0.0
    closing_balance: float = 0.0
    gstin: str = ""
    pan: str = ""
    email: str = ""
    phone: str = ""

@dataclass
class VoucherInfo:
    voucher_type: str
    voucher_number: str
    voucher_date: str  # YYYYMMDD
    party: str = ""
    narration: str = ""
    amount: float = 0.0
    party_gstin: str = ""
    ledger_allocations: List[Dict] = field(default_factory=list)
    inventory_allocations: List[Dict] = field(default_factory=list)
```

### 5.4 Connector Registry

```python
# In connectors/__init__.py
from connectors.tally_connector import TallyConnector
from connectors.zoho_books.client import ZohoBooksConnector
from connectors.busy.client import BusyConnector
from connectors.marg.client import MargConnector
from connectors.sap_b1.client import SAPB1Connector
from connectors.odoo.client import OdooConnector
from connectors.quickbooks.client import QuickBooksConnector
```

Importing a connector module triggers `@register_connector` (or a class-level `_type_code`) and the class is added to `_REGISTRY`. `get_connector("tally")` returns a fresh instance.

### 5.5 Auto-Detection

`get_active_connector()` checks environment variables in priority order:

1. `ACCOUNTING_SOFTWARE` env var (explicit override).
2. `TALLY_HOST` + `TALLY_PORT` → TallyPrime.
3. `ZOHO_REFRESH_TOKEN` → Zoho Books.
4. `BUSY_API_KEY` → Busy.
5. `MARG_API_KEY` → Marg.
6. `SAP_SERVER` → SAP B1.
7. `ODOO_URL` → Odoo.
8. `QB_CLIENT_ID` → QuickBooks.
9. Default fallback: `TallyConnector()` (preserves legacy behavior).

### 5.6 Adding a New Connector

1. Create `connectors/my_connector/__init__.py` and `connectors/my_connector/client.py`.
2. In `client.py`, define `class MyConnector(AccountingConnector)` and implement all 11 abstract methods.
3. Decorate with `@register_connector` or set `_type_code = "my_connector"`.
4. Add `from connectors.my_connector.client import MyConnector` to `connectors/__init__.py`.
5. Add `my_connector` feature flag to `ENTERPRISE_FEATURES` in `core/tier_config.py`.
6. Add auto-detection env var pair to `detection_order` in `connectors/base.py`.
7. Write tests in `tests/test_my_connector.py`.

### 5.7 Multi-Connector Switching at Runtime

The active connector is determined once at process startup and cached. To switch mid-session (e.g. during a multi-entity consolidation), call `get_connector("zoho")` directly and pass the returned instance explicitly to reports / writers. The bridge's APIs accept an optional `connector=` kwarg for this reason.

---

## 6. Industry Vertical Architecture

Directory: `industries/`.

### 6.1 Registry Pattern

`industries/__init__.py` exposes a single `INDUSTRIES` dict mapping the vertical key to metadata:

```python
INDUSTRIES = {
    "pharma": {
        "name": "Pharmaceutical Retail & Distribution",
        "feature_flag": "industry_pharma",
        "min_tier": "enterprise",
        "market_size": "40K+ pharmacies in India",
        "modules": ["batch_tracking", "expiry_alerts", ...],
    },
    # ... 7 more
}
```

Helpers:

| Function | Returns |
|----------|---------|
| `list_industries()` | All 8 verticals with metadata. |
| `get_industry(key)` | One vertical's metadata. |
| `is_industry_enabled(key)` | `True` if the current tier has the flag. |

### 6.2 Vertical Module Structure

Each vertical (e.g. `industries/pharma.py`) is self-contained. It imports the modules it needs (`core.tally_writer`, `reports.pharma_batch`, etc.) and exposes functions decorated with `@requires_feature("industry_<name>")`.

### 6.3 Public Decorated + Private Raw Helper Pattern

To allow internal cross-vertical calls (and tests) to bypass tier gating, each public function has a private raw helper:

```python
from core.feature_flags import requires_feature

@requires_feature("industry_pharma")
def pharma_batch_expiry_report(as_on: str):
    return _pharma_batch_expiry_report_raw(as_on)

def _pharma_batch_expiry_report_raw(as_on: str):
    # actual implementation, callable internally
    ...
```

Tests call `_pharma_batch_expiry_report_raw(...)` directly to avoid tier setup.

### 6.4 Tier Gating

| Vertical | Min tier |
|----------|----------|
| pharma | enterprise |
| retail | business |
| manufacturing | enterprise |
| construction | business |
| education | business |
| healthcare | enterprise |
| logistics | enterprise |
| real_estate | business |

### 6.5 Adding a New Vertical

1. Create `industries/my_industry.py` with public functions (decorated) + private raw helpers.
2. Register in `industries/__init__.py` `INDUSTRIES` dict with `feature_flag` and `min_tier`.
3. Add `industry_my_industry` to `ENTERPRISE_FEATURES` (or appropriate tier) in `core/tier_config.py`.
4. Add CLI commands in `main.py` (e.g. `my-industry-report`).
5. Add API endpoint `industries/my-industry/` in `web/api/urls.py`.
6. Add tests in `tests/test_industries.py` (extend) or a new file.

---

## 7. Integration Architecture

Directory: `integrations/`.

### 7.1 Integration Class Pattern

Every integration is a class with the following shape:

```python
class MyIntegration:
    def __init__(self):
        self.client_id = os.environ.get("MY_CLIENT_ID")
        self.client_secret = os.environ.get("MY_CLIENT_SECRET")
        self.base_url = os.environ.get("MY_BASE_URL", "https://api.example.com")
        self._access_token = None

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "setup_instructions": "1. ... 2. ...",
        }

    def sync(self, **kwargs) -> dict:
        # HTTP calls via requests
        ...
```

### 7.2 Registry Pattern

Each category module (`integrations/ecommerce.py`, `integrations/crm.py`, etc.) ends with a registry dict:

```python
ECOMMERCE_CLIENTS = {
    "flipkart": FlipkartClient,
    "meesho": MeeshoClient,
    "snapdeal": SnapdealClient,
    "indiamart": IndiaMARTClient,
    "tradeindia": TradeIndiaClient,
}

def get_ecommerce_status() -> List[Dict]:
    return [
        {"name": name, "status": cls().get_config_status()}
        for name, cls in ECOMMERCE_CLIENTS.items()
    ]
```

### 7.3 Status Helper Convention

Every category exposes a `get_<category>_status()` function returning a list of dicts with `name` and `status` keys. The `/api/integrations/all-status/` endpoint aggregates these for the dashboard.

### 7.4 HTTP and Config Conventions

| Convention | Detail |
|-----------|--------|
| HTTP library | `requests` only (no httpx / aiohttp). |
| Session reuse | Each class holds a `requests.Session()` instance. |
| Config source | `os.environ.get(...)` only — no YAML config files. |
| Secrets | Never logged. Logs redact `client_secret`, `access_token`, `refresh_token`. |
| Retries | Optional; reuse `core.retry.retry_request` decorator if needed. |

### 7.5 Adding a New Integration

1. Pick the right category file (e.g. `integrations/payments.py` for a payment gateway).
2. Add a class with `__init__`, `configured`, `get_config_status`, `sync` methods.
3. Add to the registry dict at the bottom of the file (`PAYMENT_CLIENTS["mystore"] = MyStoreClient`).
4. Add `integration_mystore` flag to `ENTERPRISE_FEATURES` in `core/tier_config.py`.
5. Add CLI commands `mystore-sync`, `mystore-status` in `main.py`.
6. Add API endpoint (either through the category generic sync endpoint or a dedicated path).
7. Add a test in `tests/test_new_integrations.py`.

### 7.6 Naming Convention for Feature Flags

Pattern: `integration_<name>` for each integration. Examples already in the catalog:

```
integration_flipkart, integration_meesho, integration_snapdeal,
integration_indiamart, integration_tradeindia,
integration_zoho_crm, integration_salesforce, integration_hubspot, integration_pipedrive,
integration_telegram, integration_ms_teams, integration_slack, integration_email_smtp,
integration_rbi_aa, integration_hdfc_api, integration_icici_api,
integration_phonepe, integration_stripe, integration_cashfree,
integration_aws_s3, integration_onedrive, integration_dropbox,
integration_tableau, integration_grafana, integration_looker,
integration_gst_portal, integration_it_portal, integration_mca_portal, integration_epfo,
integration_keka, integration_zoho_people, integration_greythr,
integration_delhivery, integration_bluedart, integration_ekart,
```

---

## 8. AI/ML Implementation

Directory: `ai/`. All modules are deterministic, rule-based, or statistical — no external LLM API calls. This keeps operating cost predictable and avoids data egress concerns.

### 8.1 Module Inventory

| Module | Approach | Output |
|--------|----------|--------|
| `chat_query.py` | 15 NL→SQL patterns (regex + keyword extraction) | Result table for dashboard |
| `anomaly_detection.py` | Z-score + IQR statistical outlier detection | List of anomalous vouchers |
| `cash_flow_predictor.py` | Historical voucher averaging per ledger | 30/60/90-day forecast dict |
| `fraud_detection.py` | Pattern rules (round amounts, weekend entries, duplicate vendors) | Risk-scored voucher list |
| `ocr_bill_scanning.py` | Tesseract OCR + regex invoice parser | Parsed invoice dict |
| `ocr_tally_write.py` | OCR + voucher builder + Tally CREATE | Posted voucher ID |
| `auto_categorizer.py` | Rule-based expense classification by ledger name / narration | Category-tagged ledger list |
| `vendor_payment_predictor.py` | Payment history aggregation | Predicted payment date per vendor |
| `budget_recommender.py` | Category-wise historical average | Budget recommendation dict |
| `smart_reconciliation.py` | Bank statement matching rules | Matched + unmatched rows |
| `duplicate_detection.py` | Fuzzy match on party + amount + date | Duplicate group list |
| `whatsapp_bot.py` | Webhook → NL chat → reply | Outbound WhatsApp message |

### 8.2 chat_query.py — NL → SQL

The module registers 15 patterns such as:

- "show sales last month"
- "total gst collected in april"
- "top 5 customers by revenue"
- "expenses over 50000"
- "unreconciled bank transactions"

Each pattern compiles to a parameterized SQL query against the SQLite voucher/ledger tables. Result rows are formatted as a JSON table for the dashboard. No external LLM is invoked.

### 8.3 anomaly_detection.py

For each ledger's monthly amounts, compute:

- Z-score: `(x - mean) / std`; flag if `|z| > 3`.
- IQR: flag if `x > Q3 + 1.5*IQR` or `x < Q1 - 1.5*IQR`.

Returns a list of `(ledger, month, amount, score)` tuples.

### 8.4 cash_flow_predictor.py

Input: voucher history for last 12 months. Per ledger:

1. Compute mean monthly inflow / outflow.
2. Apply seasonality adjustment if data spans > 6 months.
3. Project forward 30 / 60 / 90 days.

Returns `{"30": float, "60": float, "90": float, "confidence": float}`.

### 8.5 fraud_detection.py

Rules engine with weighted scoring:

- Round-amount vouchers (e.g. exactly INR 50000) get +20.
- Entries timestamped on weekends get +15.
- Vendors with multiple GSTINs get +25.
- Duplicate party + amount within 7 days get +40.

Total score > 50 → flag as high-risk.

### 8.6 ocr_tally_write.py

```
Image/PDF  ──►  Tesseract OCR  ──►  raw text
                                      │
                                      ▼
                            regex parser (invoice fields)
                                      │
                                      ▼
                          voucher dict (ledger allocations)
                                      │
                                      ▼
                       core.tally_writer.build_sales_voucher()
                                      │
                                      ▼
                                 Tally CREATE
```

### 8.7 whatsapp_bot.py

Receives a WhatsApp webhook (POST JSON), extracts the message body, forwards to `ai.chat_query.process()`, and returns the result as a formatted WhatsApp text reply. Tier-gated by `whatsapp_bot`.

---

## 9. Compliance Modules

Directory: `compliance/`. All modules are tier-gated at enterprise unless noted.

### 9.1 einvoice.py — IRP API

The Invoice Registration Portal (IRP) issues IRNs (Invoice Reference Numbers) for B2B invoices.

| Operation | Endpoint |
|-----------|----------|
| Auth (LWA) | `https://api.einvoice.nic.in/v1.04/auth` |
| Generate IRN | `/v1.04/eicore/irn` |
| Cancel IRN | `/v1.04/eicore/irn/cancel` |
| Get IRN | `/v1.04/eicore/irn/{irn}` |

Env vars required: `IRP_CLIENT_ID`, `IRP_CLIENT_SECRET`, `IRP_GSTIN`, `IRP_USERNAME`, `IRP_PASSWORD`, `IRP_ENVIRONMENT`.

Returns IRN + signed QR code (base64 PNG) per invoice.

### 9.2 eway_bill.py — NIC API

The e-way bill portal (NIC) generates e-way bills for movement of goods > INR 50,000.

| Operation | Endpoint |
|-----------|----------|
| Auth | `https://ewaybill.nic.in/api/auth` |
| Generate | `/api/ewaybill` |
| Cancel | `/api/ewayapi/cancel` |
| Extend | `/api/ewayapi/extend` |

Env vars: `EWAY_USERNAME`, `EWAY_PASSWORD`, `EWAY_GSTIN`.

### 9.3 gstr2b_import.py + gstr2b_recon.py

- **Import**: Parse the JSON file downloaded from the GST portal (GSTR-2B) into SQLite tables `gstr2b_invoices` and `gstr2b_items`.
- **Recon**: Match purchase register vouchers against GSTR-2B rows by GSTIN + invoice number + date + amount. Tag matches as `matched`, `mismatched`, `missing_in_books`, `missing_in_2b`.

Reconciliation dashboard exposed at `/api/reports/gst-recon-dashboard/`.

### 9.4 gst_filing.py

Pushes generated GSTR-1 / GSTR-3B JSON to the GST portal via the public API. Returns filing acknowledgement number.

### 9.5 tds_returns.py

Generates TRACES-format TDS returns:

| Form | Applicability |
|------|---------------|
| 24Q | TDS on salary (quarterly) |
| 26Q | TDS on non-salary (quarterly) |
| 27Q | TDS on payments to non-residents |

Produces a conforming `.txt` file (pipe-delimited) for upload to TRACES.

### 9.6 gstr9.py + gstr9c.py

- **gstr9**: Annual GSTR-9 reconciliation (consolidates 12 months of GSTR-1 + GSTR-3B).
- **gstr9c**: GSTR-9C reconciliation statement (audit) — cross-checks audited financials with GSTR-9.

### 9.7 mca_filings.py

Prepares MCA (Ministry of Corporate Affairs) forms:

- **AOC-4**: Financial statements filing.
- **MGT-7**: Annual return filing.

Produces a pre-filled JSON that the MCA portal can import.

### 9.8 income_tax.py

- Advance tax computation (Section 211).
- ITR computation support (form-agnostic, returns taxable income + tax liability).
- Surcharge + cess calculation.

### 9.9 msme_returns.py

MSME-1 half-yearly filing: lists dues to MSME suppliers beyond 45 days. Returns a list of pending invoices with supplier MSME registration number.

### 9.10 equalisation_levy.py

Computes equalisation levy (6% on specified digital services from non-residents).

---

## 10. Database Layer

File: `storage/database.py` (408 lines). SQLite is the only database.

### 10.1 Schema Version

`SCHEMA_VERSION = 4`. The version is recorded in the `schema_version` table. On startup, `initialize_database()` compares the recorded version against `SCHEMA_VERSION` and applies migrations sequentially.

### 10.2 Migration Runner

The migration runner is a lightweight sequence of `ALTER TABLE` / `CREATE INDEX` / `CREATE TABLE IF NOT EXISTS` statements guarded by try/except (SQLite silently ignores duplicate column adds via IF NOT EXISTS, but ALTER TABLE does not support IF NOT EXISTS, so exception handling is required).

Version history:

| Version | Changes |
|---------|---------|
| 1 | Initial schema (companies, masters, vouchers, report_snapshots). |
| 2 | TALLY_PROFILE setting support (no schema change). |
| 3 | `sync_runs` table, `last_sync_at` columns on companies, GST fields on vouchers, `hsn_code`/`rate` on inventory allocations. |
| 4 | `voucher_locks`, `audit_trail`, `edit_log`, `notifications`, `webhooks`, `license_cache` tables added. |

### 10.3 Core Tables

| Table | Purpose |
|-------|---------|
| `companies` | Discovered Tally companies. |
| `app_settings` | Key-value store for runtime config (active company, profile, sync intervals). |
| `schema_version` | Single-row version marker. |
| `groups` | Group master per company. |
| `ledgers` | Ledger master per company (with opening/closing balances). |
| `voucher_types` | Voucher type master. |
| `stock_groups` | Stock group master. |
| `stock_items` | Stock item master (with HSN, GST rate, batch flag, godown). |
| `units` | Units of measurement. |
| `cost_categories` | Cost category master. |
| `cost_centres` | Cost centre master. |
| `godowns` | Warehouse master. |
| `vouchers` | Voucher header (with party, GSTIN, amount, narration). |
| `ledger_allocations` | Voucher line items (ledger, debit, credit). |
| `inventory_allocations` | Voucher inventory lines (stock item, qty, rate, godown, batch). |
| `sync_runs` | Sync run metadata (start, end, counts, status). |
| `report_snapshots` | Cached report outputs. |
| `voucher_locks` | Active voucher locks. |
| `audit_trail` | Mutation audit log. |
| `edit_log` | Field-level edit log. |
| `notifications` | In-app notifications. |
| `webhooks` | Outbound webhook delivery log. |
| `license_cache` | Cached verified license payload. |

### 10.4 Connection Pooling

SQLite uses a single connection per thread. `get_connection()` opens a fresh connection with `row_factory = sqlite3.Row`, `PRAGMA foreign_keys = ON`, and `PRAGMA journal_mode = WAL`. Connections are short-lived (open → execute → close within a `with` block).

### 10.5 WAL Mode

Write-Ahead Logging is enabled on every connection. Benefits:

- Concurrent readers do not block the writer.
- Reads see a consistent snapshot.
- Crash recovery is faster.

Trade-off: WAL requires write access to the database directory (for `-wal` and `-shm` files). Do not place the SQLite DB on a read-only filesystem.

### 10.6 Initialization

`initialize_database()` is called at the start of `main()` and during Django startup. It is idempotent: safe to call repeatedly.

---

## 11. Web Layer

Directory: `web/`.

### 11.1 Django Settings

File: `web/settings.py`. Highlights:

- `DEBUG` forced to `False` unless `DJANGO_DEBUG=True` explicitly.
- `SECRET_KEY` rejected if still default in production gunicorn context.
- `ALLOWED_HOSTS` from `DJANGO_ALLOWED_HOSTS` env var.
- `INSTALLED_APPS`: Django contrib + `rest_framework` + `rest_framework_simplejwt` + `rest_framework_simplejwt.token_blacklist` + `drf_spectacular` + `corsheaders` + `web.dashboard` + `web.api`.
- `MIDDLEWARE`: SecurityMiddleware, WhiteNoise, CORS, Session, Common, CSRF, Auth, Message, Clickjacking, **LicenseMiddleware** (custom), **RequestIDMiddleware** (custom).
- `REST_FRAMEWORK`: SessionAuth + JWTAuth, default IsAuthenticated, page size 50, throttles (anon 60/h, user 1000/h, enterprise 10000/h), drf-spectacular schema.
- `SIMPLE_JWT`: access 1 hour, refresh 7 days, rotate + blacklist, HS256.
- `SPECTACULAR_SETTINGS`: title, version, tags by category.
- `CORS_ALLOWED_ORIGINS`: localhost dev origins + env-driven extras.
- Production-only: HSTS 30 days, secure cookies, X-Frame DENY, SSL redirect.
- Session: 1 hour, HttpOnly, SameSite Lax, save every request.

### 11.2 URL Routing

Top-level `web/urls.py`:

| Path | View |
|------|------|
| `/admin/` | Django admin. |
| `/health/`, `/api/health/` | Health check (DB, license, disk, last sync). |
| `/api/auth/token/` | JWT token obtain. |
| `/api/auth/token/refresh/` | JWT refresh. |
| `/api/auth/token/verify/` | JWT verify. |
| `/api/schema/` | OpenAPI 3 schema. |
| `/api/docs/` | Swagger UI. |
| `/api/redoc/` | ReDoc UI. |
| `/api/` | Includes `web/api/urls.py` (101 endpoints). |
| `/` | Includes `web/dashboard/urls.py` (HTML dashboard). |

### 11.3 REST Endpoints (101)

Categories in `web/api/urls.py`:

| Category | Example paths |
|----------|---------------|
| Auth | `auth/login/`, `auth/logout/` |
| License | `license/info/`, `license/activate/`, `license/start-trial/`, `license/deactivate/` |
| Companies | `companies/`, `companies/<id>/select/`, `companies/current/` |
| Sync | `sync/freshness/`, `sync/history/`, `sync/masters/`, `sync/vouchers/` |
| Masters | `masters/`, `ledgers/`, `groups/`, `voucher-types/`, `stock-items/` |
| Transactions | `vouchers/` |
| Reports (core) | `reports/trial-balance/`, `reports/profit-loss/`, `reports/balance-sheet/`, `reports/day-book/`, `reports/ledger-statement/<name>/`, `reports/gst-summary/`, `reports/gstr1/`, `reports/gstr3b/`, `reports/aging/`, `reports/bank-reconciliation/`, `reports/reconcile/` |
| Reports (Tier A) | `reports/stock-ageing/`, `reports/compliance-calendar/`, `reports/ratio-analysis/`, `reports/mis-dashboard/`, `reports/purchase-analysis/`, `reports/price-list/`, `reports/godown-transfers/`, `reports/godown-stock/`, `reports/branch-pl/`, `reports/branch-dashboard/`, `reports/financial-statements/` |
| Reports (Tier B) | `reports/batch-tracking/`, `reports/batch-expiry-alerts/`, `reports/pharma-batches/`, `reports/neft-rtgs/`, `reports/bill-wise-outstanding/`, `reports/construction-projects/` |
| Cheque & Barcode | `cheque/banks/`, `cheque/print/`, `barcodes/` |
| GSTIN + HSN | `validate-gstin/`, `hsn-suggest/` |
| Exports | `export/<report_type>/` |
| Admin | `admin/voucher-workflow/`, `admin/edit-log/`, `admin/permissions/`, `admin/audit-log/`, `admin/voucher-lock/`, `admin/voucher-unlock/`, `admin/voucher-locked/`, `admin/voucher-lock-period/`, `admin/payment-reminders/`, `admin/construction-project-create/` |
| Integrations | `integrations/amazon/`, `integrations/pos/`, `integrations/status/`, `integrations/all-status/`, `integrations/ecommerce/<platform>/sync/`, `integrations/crm/<platform>/sync/`, `integrations/comm/<channel>/send/`, `integrations/govt/<portal>/` |
| AI | `ai/detect-duplicates/`, `ai/detect-anomalies/`, `ai/chat/`, `ai/cashflow/`, `ai/fraud/`, `ai/categorize/`, `ai/vendor-predict/`, `ai/budget/`, `ai/queries/` |
| Industries | `industries/`, `industries/pharma/`, `industries/retail/`, `industries/manufacturing/`, `industries/construction/`, `industries/healthcare/`, `industries/logistics/`, `industries/real-estate/` |
| Portals | `portal/customers/`, `portal/statement/`, `portal/outstanding/` |
| Profiles | `profiles/`, `profiles/<name>/`, `profiles/active/` |
| Real-time | `realtime/status/`, `realtime/events/` |
| Notifications | `notifications/`, `notifications/<id>/read/`, `notifications/check/` |
| WhatsApp | `whatsapp/webhook/` |
| Batch scan | `scan/batch/` |

### 11.4 Authentication

- **Session**: For dashboard (HTML). Login at `/login/`, session cookie 1 hour, refreshed on each request.
- **JWT**: For REST API. `Authorization: Bearer <access_token>`. Access token 1 hour, refresh token 7 days. Refresh tokens are rotated and the previous one is blacklisted.

### 11.5 Permissions

- `AllowAny`: Public endpoints (health, login, license info, WhatsApp webhook).
- `IsAuthenticated`: All other endpoints (default).
- Module-level: `core.module_permissions.require_permission("<module>")` decorator for sensitive operations.

### 11.6 Rate Limiting

Three throttle buckets defined in `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`:

| Bucket | Rate | Applies to |
|--------|------|-----------|
| `anon` | 60 / hour | Unauthenticated requests. |
| `user` | 1000 / hour | Authenticated users. |
| `enterprise` | 10000 / hour | Enterprise-tier licenses (override). |

### 11.7 Swagger / OpenAPI

- Schema: `/api/schema/` returns OpenAPI 3 YAML.
- Swagger UI: `/api/docs/`.
- ReDoc: `/api/redoc/`.
- Tags configured in `SPECTACULAR_SETTINGS["TAGS"]` (auth, license, companies, sync, masters, vouchers, reports, exports, admin, integrations, ai).

### 11.8 Real-Time Updates

`web/realtime/__init__.py` exposes a polling-based (not WebSocket) status endpoint at `/api/realtime/status/` and an events endpoint at `/api/realtime/events/`. Clients poll every 5–10 seconds. This avoids the operational complexity of running an ASGI process manager for WebSockets.

For true push, integrate the existing `services/notifications/push_notifications.py` module with a WebPush service.

### 11.9 Templates

`web/dashboard/templates/dashboard/*.html` covers 24 templates: index, ledgers, groups, vouchers, voucher_types, stock_items, financial_statements, ratio_analysis, reports, mis_dashboard, branch_dashboard, mobile_dashboard, audit_log, edit_log, permissions, workflow, license, sync, profiles, portal, portal_login, login, bill_wise, batch_tracking, neft_rtgs.

Mobile-optimized PWA styling lives in `web/dashboard/static/mobile.css`.

---

## 12. Scheduler

Directory: `scheduler/`.

### 12.1 Runner

File: `scheduler/runner.py`. A simple while-loop:

```python
def run_scheduler():
    last_run = {name: None for name in TASKS}
    while True:
        now = datetime.utcnow()
        for name, (fn, interval) in TASKS.items():
            last = last_run[name]
            if last is None or (now - last).total_seconds() >= interval:
                try:
                    fn()
                except Exception as exc:
                    log.error("Task %s raised: %s", name, exc, exc_info=True)
                last_run[name] = now
        time.sleep(30)
```

Each task runs in the main thread. Failures are logged but do not stop the loop.

### 12.2 Tasks

File: `scheduler/tasks.py`.

| Task | Interval | Action |
|------|----------|--------|
| `sync_masters` | 3600s (1 hour) | Pull all 9 master types for current company. |
| `sync_transactions` | 86400s (1 day) | Read current FY vouchers (incremental). |

To add a task: define a function, add a `(fn, interval_seconds)` tuple to `TASKS`.

### 12.3 Background Process

```bash
python main.py run-scheduler
```

This calls `scheduler.runner.run_scheduler()`. The loop runs forever until `KeyboardInterrupt`.

### 12.4 systemd Integration

File: `deploy/jtech-scheduler.service`:

```ini
[Unit]
Description=JTech Tally Bridge Scheduler
After=network.target

[Service]
Type=simple
User=jtech
WorkingDirectory=/opt/jtech-tally-bridge
ExecStart=/opt/jtech-tally-bridge/.venv/bin/python main.py run-scheduler
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### 12.5 Production Hardening

The in-process loop is single-instance by design. For multi-worker deployments, replace with APScheduler + a Redis job store (dependency is already in `requirements.txt` as optional).

---

## 13. CLI Architecture

File: `main.py` (3352 lines). 183 subcommands.

### 13.1 Entry Point

```python
def main():
    parser = build_parser()
    args = parser.parse_args()
    dispatch(args)
```

### 13.2 build_parser()

Creates an `ArgumentParser` with one subparser per command. Each subparser declares its own `--from`, `--to`, `--as-on`, `--type`, `--out`, etc. arguments. Date arguments use the `_parse_date` helper which enforces `YYYY-MM-DD` format.

### 13.3 dispatch(args)

A large `if/elif` dispatcher keyed on `args.command`. Each branch does a lazy import of the handler module (so `python main.py --help` does not import the entire codebase):

```python
def dispatch(args):
    cmd = args.command
    if cmd == "sync-companies":
        from modules.company_reader import discover_and_store_companies
        discover_and_store_companies()
    elif cmd == "trial-balance":
        from reports.trial_balance import generate_trial_balance
        result = generate_trial_balance(
            date_from=args.date_from, date_to=args.date_to
        )
        _print_report(result)
    # ... 180+ more branches
```

### 13.4 Helpers

| Helper | Purpose |
|--------|---------|
| `_parse_date(value)` | Argparse type-checker for YYYY-MM-DD. |
| `_load_json(filepath)` | Load JSON file; returns `[]` or `{}` on error with stderr message. |
| `_print_report(result)` | Pretty-print report dict to stdout. |
| `_print_table(rows, columns)` | ASCII table printer. |

### 13.5 Command Categories

| Category | Example commands |
|----------|------------------|
| Companies | `sync-companies`, `list-companies`, `select-company`, `show-context` |
| Masters | `read-ledgers`, `read-groups`, `read-voucher-types`, `read-stock-groups`, `read-stock-items`, `read-uom`, `read-cost-centres`, `read-cost-categories`, `read-godowns`, `read-all-masters` |
| Transactions | `read-vouchers`, `read-all-vouchers` |
| Reports | `trial-balance`, `profit-loss`, `balance-sheet`, `day-book`, `ledger-statement`, `gst-summary`, `gstr1`, `gstr3b`, `aging` |
| Tier A | `stock-ageing`, `compliance-calendar`, `ratio-analysis`, `mis-dashboard`, `purchase-analysis`, `price-list`, `godown-transfers`, `godown-stock`, `branch-pl`, `branch-dashboard`, `financial-statements` |
| Tier B | `batch-tracking`, `pharma-batches`, `neft-rtgs`, `bill-wise-outstanding`, `construction-projects` |
| Cheque/Barcode | `cheque-print`, `barcode-print` |
| GSTIN/HSN | `validate-gstin`, `hsn-suggest` |
| Write-back | `create-voucher`, `create-sales-voucher`, `create-purchase-voucher`, `create-receipt-voucher`, `create-payment-voucher`, `create-journal-voucher`, `create-contra-voucher`, `create-vouchers-batch`, `create-voucher-from-excel`, `create-voucher-from-ocr` |
| Voucher workflow | `voucher-submit`, `voucher-approve`, `voucher-reject`, `voucher-post`, `voucher-withdraw`, `voucher-lock`, `voucher-unlock`, `voucher-lock-period` |
| License | `activate-license`, `start-trial`, `deactivate-license`, `license-info` |
| TDL | `tdl-generate`, `tdl-validate`, `tdl-deploy`, `tdl-list`, `tdl-enable`, `tdl-disable`, `tdl-uninstall` |
| AI | `ai-chat`, `ai-cashflow`, `ai-fraud`, `ai-categorize`, `ai-vendor-predict`, `ai-budget`, `ai-detect-duplicates`, `ai-detect-anomalies`, `ocr-scan`, `ocr-scan-batch` |
| Compliance | `einvoice-generate`, `einvoice-cancel`, `eway-bill-generate`, `eway-bill-cancel`, `eway-bill-extend`, `gstr2b-import`, `gstr2b-recon`, `gst-file-gstr1`, `gst-file-gstr3b`, `tds-24q`, `tds-26q`, `tds-27q`, `gstr9`, `gstr9c`, `mca-aoc4`, `mca-mgt7`, `income-tax`, `msme-returns` |
| Integrations | `amazon-sync`, `shopify-sync`, `woocommerce-sync`, `razorpay-sync`, `paytm-sync`, `pos-sync`, `whatsapp-send`, `google-drive-backup`, `aws-s3-backup` |
| Industries | `pharma-batch-expiry`, `retail-daily-summary`, `manufacturing-bom`, `construction-project`, `education-fees`, `healthcare-patient-bill`, `logistics-trip-cost`, `real-estate-rera` |
| Sync/Scheduler | `sync-history`, `data-freshness`, `run-scheduler`, `incremental-sync` |
| Admin | `audit-log`, `edit-log`, `permissions`, `user-add`, `user-list` |
| Diagnostics | `test-connection`, `inspect-company-structure`, `probe-ledgers` |
| Export | `export-excel`, `export-pdf` |

### 13.6 Lazy Import Pattern

All handler imports live inside `if cmd == ...:` blocks. This keeps `python main.py --help` to under 200ms versus > 2s if every module were imported at top of file. The trade-off is that a typo in a handler module path is only caught at run time, not at parse time — caught by tests.

---

## 14. Adding New Features — Step by Step

This section walks through four common contribution scenarios with concrete file paths.

### 14.1 Adding a New Report

Goal: add a "Stock Valuation Summary" report.

1. **Create the report module**: `reports/stock_valuation.py`
   ```python
   """Stock Valuation Summary report.

   Tier: business
   Feature flag: report_stock_valuation
   """
   from core.feature_flags import requires_feature

   @requires_feature("report_stock_valuation")
   def generate_stock_valuation(as_on: str) -> dict:
       return _generate_stock_valuation_raw(as_on)

   def _generate_stock_valuation_raw(as_on: str) -> dict:
       from storage.database import get_connection
       with get_connection() as conn:
           rows = conn.execute(
               "SELECT name, closing_qty, closing_value FROM stock_items "
               "WHERE company_id = (SELECT value FROM app_settings WHERE key='active_company_id')"
           ).fetchall()
       return {"as_on": as_on, "items": [dict(r) for r in rows]}
   ```

2. **Add feature flag**: in `core/tier_config.py`, add `"report_stock_valuation"` to `BUSINESS_FEATURES`.

3. **Add CLI subparser**: in `main.py` `build_parser()`:
   ```python
   p_sv = sub.add_parser("stock-valuation", help="Stock Valuation Summary")
   p_sv.add_argument("--as-on", dest="as_on", type=_parse_date, required=True)
   ```

4. **Add dispatch handler**: in `main.py` `dispatch()`:
   ```python
   elif cmd == "stock-valuation":
       from reports.stock_valuation import generate_stock_valuation
       result = generate_stock_valuation(as_on=args.as_on.isoformat())
       _print_report(result)
   ```

5. **Add API view + URL**: in `web/api/views.py`:
   ```python
   @api_view(["GET"])
   @permission_classes([IsAuthenticated])
   def stock_valuation(request):
       from reports.stock_valuation import generate_stock_valuation
       as_on = request.query_params.get("as-on", date.today().isoformat())
       return Response(generate_stock_valuation(as_on))
   ```
   In `web/api/urls.py`:
   ```python
   path("reports/stock-valuation/", views.stock_valuation),
   ```

6. **Add test**: `tests/test_stock_valuation.py` calling `_generate_stock_valuation_raw()` directly (bypassing tier decorator).

7. **Document**: add a row to `docs/USER_MANUAL.md`.

### 14.2 Adding a New Integration

Goal: add a "Delhivery" shipping sync.

1. **Add the class**: in `integrations/shipping.py`:
   ```python
   class DelhiveryClient:
       def __init__(self):
           self.token = os.environ.get("DELHIVERY_TOKEN")
           self.base_url = os.environ.get("DELHIVERY_BASE_URL",
                                          "https://track.delhivery.com")
       @property
       def configured(self) -> bool:
           return bool(self.token)
       def get_config_status(self) -> dict:
           return {"configured": self.configured,
                   "setup_instructions": "Set DELHIVERY_TOKEN env var."}
       def sync(self, days: int = 7) -> dict:
           # call /api/v1/packages/json
           ...
   ```

2. **Register**: at the bottom of `integrations/shipping.py`:
   ```python
   SHIPPING_CLIENTS = {
       "delhivery": DelhiveryClient,
       "bluedart": BlueDartClient,
       "ekart": EkartClient,
   }
   def get_shipping_status():
       return [{"name": n, "status": c().get_config_status()}
               for n, c in SHIPPING_CLIENTS.items()]
   ```

3. **Add feature flag**: `"integration_delhivery"` in `ENTERPRISE_FEATURES`.

4. **Add CLI commands**: `delhivery-sync`, `delhivery-status` in `main.py`.

5. **Add API endpoint**: extend `integrations/shipping/<platform>/sync/` view to dispatch to `SHIPPING_CLIENTS[platform]`.

6. **Add test**: extend `tests/test_new_integrations.py`.

7. **Document**: add to `README.md` integration list.

### 14.3 Adding a New Industry Vertical

Goal: add an "Agriculture" vertical.

1. **Create the module**: `industries/agriculture.py`:
   ```python
   """Agriculture vertical — crop-wise cost tracking.

   Tier: enterprise
   Feature flag: industry_agriculture
   """
   from core.feature_flags import requires_feature

   @requires_feature("industry_agriculture")
   def agriculture_crop_cost_report(crop: str, from_date: str, to_date: str):
       return _agriculture_crop_cost_report_raw(crop, from_date, to_date)

   def _agriculture_crop_cost_report_raw(crop, from_date, to_date):
       ...
   ```

2. **Register**: in `industries/__init__.py` `INDUSTRIES`:
   ```python
   "agriculture": {
       "name": "Agriculture & Farming",
       "feature_flag": "industry_agriculture",
       "min_tier": "enterprise",
       "market_size": "Large agrarian sector in India",
       "modules": ["crop_cost_tracking", "subsidy_tracking",
                   "equipment_depreciation"],
   },
   ```

3. **Add tier flag**: `"industry_agriculture"` in `ENTERPRISE_FEATURES`.

4. **Add CLI commands**: `agriculture-crop-cost`, `agriculture-subsidy`.

5. **Add API endpoint**: `industries/agriculture/` in `web/api/urls.py` + view.

6. **Add tests**: extend `tests/test_industries.py`.

### 14.4 Adding a New Accounting Connector

Goal: add a "Sage Intacct" connector.

1. **Create the package**: `connectors/sage_intacct/__init__.py` + `connectors/sage_intacct/client.py`.

2. **Extend the ABC**: in `client.py`:
   ```python
   from connectors.base import AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo, register_connector

   @register_connector
   class SageIntacctConnector(AccountingConnector):
       _type_code = "sage_intacct"

       @property
       def name(self) -> str:
           return "Sage Intacct"
       @property
       def connector_type(self) -> str:
           return "sage_intacct"
       def is_configured(self) -> bool:
           return bool(os.environ.get("SAGE_SENDER_ID") and
                       os.environ.get("SAGE_SENDER_PASSWORD"))
       # ... implement remaining 9 methods
   ```

3. **Register**: add `from connectors.sage_intacct.client import SageIntacctConnector` to `connectors/__init__.py`.

4. **Add feature flag**: `"sage_intacct_connector"` in `ENTERPRISE_FEATURES`.

5. **Add auto-detection**: add `("sage_intacct", ["SAGE_SENDER_ID"])` to `detection_order` in `connectors/base.py`.

6. **Add tests**: `tests/test_sage_intacct_connector.py` using mocked HTTP responses.

---

## 15. Testing

### 15.1 Framework

pytest with pytest-django. Configuration in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "web.settings"
python_files = ["test_*.py", "*_test.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
addopts = "-v --tb=short"
filterwarnings = [
  "ignore::DeprecationWarning",
  "ignore::PendingDeprecationWarning",
]
```

### 15.2 Test Inventory

15+ test files, 188 tests passing:

| Test file | Coverage |
|-----------|----------|
| `test_xml_parser.py` | `core.xml_parser` parse + helpers. |
| `test_xml_sanitizer.py` | `core.xml_sanitizer` char stripping. |
| `test_balance_parser.py` | `core.balance_parser` "Rs 1,000 Dr" parsing. |
| `test_licensing.py` | `core.licensing` sign/verify/trial/grace. |
| `test_module_permissions.py` | `core.module_permissions` role checks. |
| `test_voucher_locking.py` | `core.voucher_locking` lock/unlock/period. |
| `test_voucher_workflow.py` | `core.voucher_workflow` transitions. |
| `test_company_registry.py` | `storage.company_registry` selection state. |
| `test_ledger_reader.py` | `modules.ledger_reader` master parse. |
| `test_gstin_validator.py` | `core.gstin_validator` checksum. |
| `test_hsn_suggest.py` | `core.hsn_suggest` item→HSN mapping. |
| `test_reports.py` | Sample report smoke tests. |
| `test_services.py` | `services.audit_trail`, `edit_log`. |
| `test_industries.py` | All 8 verticals (raw helpers). |
| `test_new_integrations.py` | New Wave 8 integrations config status. |

### 15.3 Test Fixtures

`tests/fixtures/test_public_key.pem` and `tests/fixtures/test_private_key.pem` are a 2048-bit RSA keypair used only for licensing tests. The licensing module loads both the production and test public keys at startup, so licenses signed with the test private key verify correctly in the dev/test environment.

### 15.4 Test Database

Tests use `/tmp/jtech_unified.sqlite3` to avoid polluting the dev database. The path is overridden via env var in CI:

```bash
JTECH_DATABASE_PATH=/tmp/jtech_unified_test.sqlite3 pytest tests/ -v
```

### 15.5 Coverage

`.coveragerc` configured. Run coverage:

```bash
coverage run -m pytest tests/
coverage report -m
coverage html   # opens htmlcov/index.html
```

Target: 80% line coverage on `core/`, `modules/`, `services/`, `compliance/`. New features must not decrease overall coverage.

### 15.6 Smoke Tests

```bash
python scripts/smoke_test.py                 # End-to-end CLI smoke
python scripts/smoke_test_industries.py      # All 8 verticals (if present)
```

The smoke test exercises every CLI subcommand with a no-op or trivial argument and asserts a 0 exit code. Useful for catching import-time errors and dispatch typos that unit tests miss.

### 15.7 Writing Tests — Bypassing Tier Decorators

Tier decorators prevent execution when the feature is not licensed. In tests, either:

- Activate a test license (enterprise tier) before running, OR
- Call the raw helper (the convention used throughout this codebase):

```python
from industries.pharma import pharma_batch_expiry_report

def test_pharma_report():
    # Bypass @requires_feature decorator
    result = pharma_batch_expiry_report.__wrapped__(as_on="2025-03-31")
    assert "items" in result
```

The `.__wrapped__` attribute is set by `functools.wraps` inside `core.feature_flags.requires_feature`.

---

## 16. Code Style & Conventions

### 16.1 Formatting

| Tool | Setting |
|------|---------|
| black | line-length 100, target py312/py313. |
| isort | profile "black", line-length 100, first-party groups: core/modules/reports/services/storage/web/config/integrations/compliance/ai. |
| flake8 | max-line-length 120, ignore E203/W503/E501, max-complexity 15. |
| mypy | python_version 3.12, ignore_missing_imports, no_strict_optional. |

Indent: 4 spaces. No tabs. Trailing newline at EOF. UTF-8 source encoding.

### 16.2 Module Docstring

Every Python module begins with a docstring of the form:

```python
"""
JTech Tally Bridge - <module purpose>

<one-paragraph description>

ENVIRONMENT VARIABLES NEEDED:
- VAR1: description
- VAR2: description

Tier: <tier name>
Feature flag: <codename>
"""
```

### 16.3 Function Docstring (Google style)

```python
def generate_gstr1(date_from: str, date_to: str) -> dict:
    """Generate GSTR-1 outward supplies report.

    Args:
        date_from: Start date (YYYY-MM-DD).
        date_to: End date (YYYY-MM-DD).

    Returns:
        Dict with keys: "b2b", "b2cl", "b2cs", "hsn", "nil_supplies",
        "cdn", "summary".

    Raises:
        FeatureNotLicensedError: If current tier does not include
            the report_gstr1 feature.
        TallyConnectionError: If Tally is unreachable.
    """
```

### 16.4 Logging

```python
from config.logging_config import get_logger
log = get_logger(__name__)

log.info("Syncing ledgers for company_id=%s", company_id)
log.warning("Ledger has no GSTIN: %s", ledger_name)
log.error("Failed to write voucher: %s", exc, exc_info=True)
```

Always use `%`-format (lazy), never f-strings, so that the log level filter avoids the format cost when the message is not emitted.

### 16.5 Error Handling

Custom exceptions live in `core/exceptions.py`:

| Exception | When |
|-----------|------|
| `LicenseError` | Base for all licensing errors. |
| `LicenseNotFoundError` | No license activated. |
| `LicenseInvalidError` | Signature verification failed. |
| `LicenseExpiredError` | Past expiry + grace. |
| `FeatureNotLicensedError` | Tier gate denied. Carries `feature`, `required_tier`, `current_tier`. |
| `TrialAlreadyUsedError` | Second trial attempt. |
| `TrialExpiredError` | Trial period ended. |
| `TallyConnectionError` | (in `core.connection_manager`) HTTP failure to Tally. |

Catch specific exceptions, never bare `except:`. Re-raise with `from exc` to preserve the chain.

### 16.6 Imports

Order (enforced by isort):

1. `__future__`
2. Standard library
3. Third party
4. First party (core, modules, reports, services, storage, web, config, integrations, compliance, ai)
5. Local folder

---

## 17. Performance Considerations

### 17.1 SQLite for Read-Heavy Workloads

The application is overwhelmingly read-heavy (reports, dashboards, audit queries). SQLite in WAL mode handles thousands of concurrent readers with a single writer. The bottleneck is typically TallyPrime HTTP latency, not SQLite.

### 17.2 Voucher Cache

Voucher reads are cached in the `vouchers` SQLite table. Reports query the cache, not Tally directly. Re-sync only fetches vouchers since `last_voucher_sync_at + 1 day` (incremental sync).

### 17.3 HTTP Session Reuse

`requests.Session()` is reused across calls within a single process. This avoids TCP handshake + TLS negotiation per call, reducing latency by ~80ms per call after the first.

### 17.4 Batch Voucher Creation

`create_vouchers_batch()` packs up to 100 vouchers into a single CREATE XML envelope. TallyPrime processes the batch in a single transaction, returning per-voucher status. This is 10x+ faster than per-voucher HTTP calls.

### 17.5 Lazy Imports in main.py

All handler imports are inside `if cmd == ...:` blocks. `python main.py --help` parses the entire 183-subcommand argparse tree in < 200ms because no handler module is imported until dispatch.

### 17.6 Pagination

List endpoints default to 50 rows per page (configurable up to 1000 via `?page_size=`). The `PageNumberPagination` class is configured globally in `REST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"]`.

### 17.7 Index Recommendations

The schema defines UNIQUE constraints on `(company_id, name)` for most master tables, which creates an index. For queries by date range on vouchers, ensure an index exists on `(company_id, voucher_date)`. Add via migration if missing:

```sql
CREATE INDEX IF NOT EXISTS idx_vouchers_company_date
ON vouchers(company_id, voucher_date);
```

### 17.8 Known Bottlenecks

| Bottleneck | Mitigation |
|-----------|------------|
| Tally HTTP round-trip (avg 200ms). | Master cache; incremental voucher sync. |
| Full FY voucher pull for large company (> 100k vouchers). | Stream in 30-day windows. |
| GSTR-2B recon on > 50k rows. | Batch by month; index on `(gstin, invoice_number, invoice_date)`. |
| OCR on multi-page PDF. | Parallel page processing; cache parsed result. |

---

## 18. Security

### 18.1 Authentication

- JWT (access + refresh) for REST API.
- Session auth for dashboard.
- Password validators enforced (Django contrib validators).

### 18.2 Authorization

- Tier gating via `@requires_feature` / `@requires_tier`.
- Module-level gating via `core.module_permissions`.
- Role-based: admin / accountant / approver / viewer.

### 18.3 Rate Limiting

60 / 1000 / 10000 per hour (anon / user / enterprise). Configured in `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`.

### 18.4 CORS

Whitelist: localhost dev origins + env-driven extras via `CORS_ALLOWED_ORIGINS`. Credentials allowed. Preflight cached 86400s.

### 18.5 Production Hardening (DEBUG=False)

| Setting | Value |
|---------|-------|
| `SECURE_HSTS_SECONDS` | 30 days |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | True |
| `SECURE_HSTS_PRELOAD` | True |
| `SECURE_CONTENT_TYPE_NOSNIFF` | True |
| `SECURE_BROWSER_XSS_FILTER` | True |
| `SESSION_COOKIE_SECURE` | True |
| `CSRF_COOKIE_SECURE` | True |
| `SESSION_COOKIE_HTTPONLY` | True |
| `CSRF_COOKIE_HTTPONLY` | True |
| `X_FRAME_OPTIONS` | DENY |
| `SECURE_PROXY_SSL_HEADER` | `HTTP_X_FORWARDED_PROTO: https` |
| `SECURE_SSL_REDIRECT` | True |
| `SESSION_COOKIE_AGE` | 3600s (1 hour) |
| `SESSION_COOKIE_SAMESITE` | Lax |

### 18.6 SQL Injection Prevention

All SQLite queries use parameterized statements (`?` placeholders). No f-string or `%` string formatting for SQL. Verified by `grep` in CI (no `execute("SELECT ... %s" %` patterns).

### 18.7 License Signing

RSA-2048 with SHA-256 padding. Private key kept offline (never shipped with the app). Public key embedded at `keys/public_key.pem`. Test keypair at `tests/fixtures/` for dev license issuance.

### 18.8 Audit Trail

Every CREATE / UPDATE / DELETE on Tally-bound entities is logged with user, timestamp, action, before/after JSON, request ID. Cannot be disabled in licensed tiers (enterprise).

### 18.9 Field-Level Edit Log

Independent of audit trail; captures only changed fields per edit. Useful for forensic review without replaying full audit trail.

### 18.10 Sensitive Data Handling

- Secrets are read from env vars only, never from config files committed to git.
- Logs redact `client_secret`, `access_token`, `refresh_token`, `password`, `IRP_PASSWORD`, etc. via a custom log filter in `config/logging_config.py`.
- License files are stored at user-specified paths; the default `data/license.json` is gitignored.

### 18.11 Reference

See `docs/SECURITY_AUDIT.md` for the full security audit including threat model, OWASP top 10 mapping, and remediation log.

---

## 19. CI/CD

### 19.1 Workflow Files (expected under `.github/workflows/`)

#### test.yml

```yaml
name: test
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - run: pip install -r requirements.txt
      - run: pip install pytest pytest-django coverage
      - run: coverage run -m pytest tests/ -v
      - run: coverage report -m
```

#### lint.yml

```yaml
name: lint
on: [pull_request]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install black isort flake8 mypy
      - run: black --check .
      - run: isort --check-only .
      - run: flake8 .
      - run: mypy core web
```

#### build.yml

```yaml
name: build
on:
  push:
    tags: ["v*"]
jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/login-action@v3
        with:
          username: ${{ secrets.DOCKER_USERNAME }}
          password: ${{ secrets.DOCKER_PASSWORD }}
      - uses: docker/build-push-action@v5
        with:
          push: true
          tags: jtech/tally-bridge:${{ github.ref_name }}
```

### 19.2 Pre-commit Hooks

`.pre-commit-config.yaml` runs black, isort, flake8, mypy locally before each commit. See Section 3.2.

### 19.3 Branch Protection

Recommended branch protection on `main`:

- Require PR review (1 approver minimum).
- Require status checks: `test`, `lint`.
- Require branches up-to-date before merge.
- Disallow force push.
- Require linear history.

---

## 20. Contributing

### 20.1 Workflow

1. Fork the repository.
2. Create a feature branch from `main`.
3. Implement with tests.
4. Run `pre-commit run --all-files`.
5. Run `pytest tests/ -v`.
6. Open a PR against `main`.

### 20.2 Branch Naming

| Prefix | Use |
|--------|-----|
| `feature/<name>` | New functionality. |
| `bugfix/<name>` | Defect fix. |
| `docs/<name>` | Documentation only. |
| `chore/<name>` | Tooling, deps, refactors. |
| `release/<version>` | Release prep. |

Example: `feature/stock-valuation-report`.

### 20.3 Commit Messages

Conventional Commits format:

```
<type>(<scope>): <subject>

<body>

<footer>
```

| Type | Use |
|------|-----|
| `feat` | New feature. |
| `fix` | Bug fix. |
| `docs` | Documentation. |
| `refactor` | Code restructure without behavior change. |
| `perf` | Performance improvement. |
| `test` | Test-only change. |
| `chore` | Tooling, deps. |

Example:

```
feat(reports): add stock valuation summary

Adds a new business-tier report generating closing-value totals per
stock item, grouped by godown.

Closes #142.
```

### 20.4 PR Template

Expected at `.github/PULL_REQUEST_TEMPLATE.md`:

```markdown
## Summary
<what and why>

## Changes
- <file>: <change>

## Tests
- [ ] Unit tests added / updated
- [ ] Smoke test passes locally
- [ ] Coverage did not decrease

## Tier / Feature Flag
- [ ] New feature flag added to core/tier_config.py
- [ ] Feature gated with @requires_feature

## Docs
- [ ] USER_MANUAL.md updated
- [ ] README.md updated (if integration)
```

### 20.5 Review Criteria

- All CI checks green.
- Tests cover the new behavior.
- No decrease in coverage.
- New tier-gated features declare a flag in `core/tier_config.py`.
- New integrations include setup docs.
- No secrets committed.
- Commit messages follow conventional format.

### 20.6 Release Process

1. Update `__version__` in `config/settings.py` (or equivalent).
2. Update `docs/USER_MANUAL.md` changelog section.
3. Tag: `git tag v2.X.Y && git push --tags`.
4. CI builds Docker image with the tag.
5. Announce in release notes.

---

## 21. Glossary

### 21.1 India Accounting & Compliance

| Term | Meaning |
|------|---------|
| TDL | Tally Definition Language — TallyPrime's customization language. |
| GSTN | Goods and Services Tax Network — operator of the GST portal. |
| IRP | Invoice Registration Portal — issues IRNs for e-invoices. |
| NIC | National Informatics Centre — operates the e-way bill portal. |
| IRN | Invoice Reference Number — 64-char unique ID per e-invoice. |
| e-Way Bill | Electronic document for movement of goods > INR 50,000. |
| TDS | Tax Deducted at Source — withholding tax on payments. |
| GST | Goods and Services Tax. |
| HSN | Harmonised System of Nomenclature — GST goods classification. |
| SAC | Services Accounting Code — GST services classification. |
| ITC | Input Tax Credit — GST credit on purchases. |
| RCM | Reverse Charge Mechanism — recipient pays GST instead of supplier. |
| TCS | Tax Collected at Source — e-commerce operator withholding. |
| MSME | Micro, Small, and Medium Enterprises. |
| RERA | Real Estate Regulatory Authority. |
| CIN | Corporate Identity Number (MCA). |
| PAN | Permanent Account Number (income tax). |
| DSC | Digital Signature Certificate. |
| ECR | Electronic Challan cum Return (PF). |
| AA | Account Aggregator (RBI framework). |
| FIP | Financial Information Provider (in AA framework). |
| FIU | Financial Information User (in AA framework). |
| GSTR-1 | Outward supplies return (monthly). |
| GSTR-2B | Auto-drafted ITC statement (monthly). |
| GSTR-3B | Summary return (monthly). |
| GSTR-9 | Annual return. |
| GSTR-9C | Reconciliation statement (audit). |
| 24Q / 26Q / 27Q | TDS return forms (salary / non-salary / non-resident). |
| AOC-4 | MCA financial statements filing. |
| MGT-7 | MCA annual return. |
| TRACES | TDS Reconciliation Analysis and Correction Enabling System. |

### 21.2 Internal / Technical

| Term | Meaning |
|-----|---------|
| ABC | Abstract Base Class (Python `abc` module). |
| DRF | Django REST Framework. |
| JWT | JSON Web Token. |
| OAuth | Open Authorization. |
| REST | Representational State Transfer. |
| OpenAPI | Specification for describing REST APIs (formerly Swagger). |
| PWA | Progressive Web App. |
| WSL | Windows Subsystem for Linux. |
| WAL | Write-Ahead Logging (SQLite journal mode). |

---

## 22. Appendix

### 22.1 Appendix A — File Tree (Top 3 Levels)

```
jtech-tally-bridge/
├── config/
│   ├── __init__.py
│   ├── settings.py
│   ├── profiles.py
│   └── logging_config.py
├── core/
│   ├── __init__.py
│   ├── balance_parser.py
│   ├── company_context.py
│   ├── connection.py
│   ├── connection_manager.py
│   ├── exceptions.py
│   ├── feature_flags.py
│   ├── gstin_validator.py
│   ├── hsn_suggest.py
│   ├── incremental_sync.py
│   ├── licensing.py
│   ├── module_permissions.py
│   ├── plugins.py
│   ├── retry.py
│   ├── sync_tracker.py
│   ├── tally_request.py
│   ├── tally_writer.py
│   ├── tdl_deployer.py
│   ├── tdl_generator.py
│   ├── tdl_manager.py
│   ├── tdl_validator.py
│   ├── tier_config.py
│   ├── voucher_locking.py
│   ├── voucher_validator.py
│   ├── voucher_workflow.py
│   ├── xml_parser.py
│   └── xml_sanitizer.py
├── connectors/
│   ├── __init__.py
│   ├── base.py
│   ├── tally_connector.py
│   ├── busy/{__init__.py, client.py}
│   ├── marg/{__init__.py, client.py}
│   ├── odoo/{__init__.py, client.py}
│   ├── quickbooks/{__init__.py, client.py}
│   ├── sap_b1/{__init__.py, client.py}
│   └── zoho_books/{__init__.py, client.py}
├── modules/
│   ├── __init__.py
│   ├── company_reader.py
│   ├── cost_category_reader.py
│   ├── cost_centre_reader.py
│   ├── godown_reader.py
│   ├── group_reader.py
│   ├── ledger_reader.py
│   ├── recurring_vouchers.py
│   ├── stock_group_reader.py
│   ├── stock_item_reader.py
│   ├── uom_reader.py
│   ├── voucher_type_reader.py
│   ├── imports/{__init__.py, excel_voucher_import.py, tally_xml_import.py}
│   └── transactions/{__init__.py, recurring_vouchers.py, specialized_readers.py, voucher_reader.py}
├── compliance/
│   ├── __init__.py
│   ├── auto_einvoice.py
│   ├── einvoice.py
│   ├── equalisation_levy.py
│   ├── eway_bill.py
│   ├── gst_filing.py
│   ├── gstr2b_import.py
│   ├── gstr2b_recon.py
│   ├── gstr9.py
│   ├── gstr9c.py
│   ├── income_tax.py
│   ├── mca_filings.py
│   ├── msme_returns.py
│   └── tds_returns.py
├── ai/
│   ├── __init__.py
│   ├── anomaly_detection.py
│   ├── auto_categorizer.py
│   ├── budget_recommender.py
│   ├── cash_flow_predictor.py
│   ├── chat_query.py
│   ├── duplicate_detection.py
│   ├── fraud_detection.py
│   ├── ocr_bill_scanning.py
│   ├── ocr_tally_write.py
│   ├── smart_reconciliation.py
│   ├── vendor_payment_predictor.py
│   └── whatsapp_bot.py
├── integrations/
│   ├── __init__.py
│   ├── banking.py
│   ├── bi_tools.py
│   ├── cloud_storage.py
│   ├── communication.py
│   ├── crm.py
│   ├── ecommerce.py
│   ├── government.py
│   ├── hr_payroll.py
│   ├── payments.py
│   ├── shipping.py
│   ├── amazon/{__init__.py, client.py}
│   ├── bank_statement/{__init__.py, importer.py, tally_write.py}
│   ├── google_drive/{__init__.py, backup.py}
│   ├── metabase/{__init__.py, setup.py}
│   ├── paytm/{__init__.py, client.py}
│   ├── pos/{__init__.py, client.py}
│   ├── powerbi/{__init__.py, connector.py}
│   ├── razorpay/{__init__.py, client.py}
│   ├── sentry/{__init__.py, setup.py}
│   ├── shopify/{__init__.py, client.py}
│   ├── sso/{__init__.py, google.py, microsoft.py}
│   ├── whatsapp/{__init__.py, client.py}
│   ├── woocommerce/{__init__.py, client.py}
│   └── wordpress/{__init__.py, plugin_stub.py}
├── industries/
│   ├── __init__.py
│   ├── construction.py
│   ├── education.py
│   ├── healthcare.py
│   ├── logistics.py
│   ├── manufacturing.py
│   ├── pharma.py
│   ├── real_estate.py
│   └── retail.py
├── services/
│   ├── __init__.py
│   ├── audit_trail.py
│   ├── edit_log.py
│   ├── monetization.py
│   ├── payment_reminders.py
│   ├── report_service.py
│   ├── scheduled_reports.py
│   ├── sync_service.py
│   ├── webhooks.py
│   └── notifications/{__init__.py, push_notifications.py}
├── web/
│   ├── __init__.py
│   ├── asgi.py
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   ├── api/{__init__.py, connection_profiles.py, urls.py, views.py}
│   ├── dashboard/{__init__.py, urls.py, views.py, static/, templates/}
│   ├── middleware/{__init__.py, license_middleware.py, request_id_middleware.py}
│   ├── portals/{__init__.py, customer_portal.py, vendor_portal.py}
│   └── realtime/__init__.py
├── storage/
│   ├── __init__.py
│   ├── company_registry.py
│   ├── database.py
│   ├── license_state.py
│   ├── sync_runs.py
│   └── repositories/{__init__.py, base_repository.py, master_repo.py, voucher_repo.py}
├── reports/
│   └── (40+ report modules listed in Section 2)
├── scheduler/
│   ├── __init__.py
│   ├── runner.py
│   └── tasks.py
├── scripts/
│   ├── backup.py
│   ├── generate_keypair.py
│   ├── issue_license.py
│   └── smoke_test.py
├── tests/
│   ├── __init__.py
│   ├── fixtures/{test_private_key.pem, test_public_key.pem}
│   └── (15+ test files listed in Section 15.2)
├── diagnostics/
│   └── (15+ diagnostic scripts, excluded from lint)
├── plugins/example_report/{__init__.py, main.py, manifest.yaml}
├── deploy/
│   ├── gunicorn.conf.py
│   ├── jtech-scheduler.service
│   ├── jtech-tally-bridge.service
│   └── nginx.conf
├── keys/public_key.pem
├── locale/hi/LC_MESSAGES/django.po
├── data/ (runtime, gitignored)
├── main.py
├── manage.py
├── pyproject.toml
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── README.md
```

### 22.2 Appendix B — CLI Command Index (183 commands, grouped)

```
# Companies
sync-companies                 # Discover and store companies from Tally
list-companies                 # List companies in registry
select-company <id>            # Select active company by ID
show-context                   # Show currently selected company

# Masters
read-ledgers                   # Read Ledger master
read-groups                    # Read Group master
read-voucher-types             # Read Voucher Type master
read-stock-groups              # Read Stock Group master
read-stock-items               # Read Stock Item master
read-uom                       # Read Unit of Measurement master
read-cost-centres              # Read Cost Centre master
read-cost-categories           # Read Cost Category master
read-godowns                   # Read Godown master
read-all-masters               # Read every master (parallel)

# Transactions
read-vouchers [--from --to --type]  # Incremental vouchers
read-all-vouchers              # All vouchers for current FY

# Reports (Free / Trial)
trial-balance [--from --to]
profit-loss [--from --to]
balance-sheet [--as-on]
day-book --from --to
ledger-statement <name> --from --to
gst-summary

# Reports (Pro)
aging --as-on [--party-type]
stock-ageing
compliance-calendar
ratio-analysis
mis-dashboard
purchase-analysis
price-list
godown-transfers
godown-stock
branch-pl
branch-dashboard
financial-statements

# Reports (Business / Tier B)
gstr1 [--from --to]
gstr3b [--from --to]
bank-reconciliation
reconcile
batch-tracking
batch-expiry-alerts
pharma-batches
neft-rtgs
bill-wise-outstanding
construction-projects

# Cheque / Barcode
cheque-print
barcode-print

# GSTIN / HSN
validate-gstin <gstin>
hsn-suggest "<item name>"

# Write-back (Pro+)
create-voucher --type <type> --date <date> [--dry-run]
create-sales-voucher
create-purchase-voucher
create-receipt-voucher
create-payment-voucher
create-journal-voucher
create-contra-voucher
create-vouchers-batch --input <json>
create-voucher-from-excel --file <xlsx>
create-voucher-from-ocr --file <img|pdf>

# Voucher workflow
voucher-submit <id>
voucher-approve <id>
voucher-reject <id>
voucher-post <id>
voucher-withdraw <id>
voucher-lock <id>
voucher-unlock <id>
voucher-lock-period --as-on <date>

# License
activate-license <path>
start-trial
deactivate-license
license-info

# TDL
tdl-generate --template <name> [--var KEY=VAL]
tdl-validate --file <tdl>
tdl-deploy --file <tdl> [--name <name>]
tdl-list
tdl-enable <name>
tdl-disable <name>
tdl-uninstall <name>

# AI (Enterprise)
ai-chat "<query>"
ai-cashflow [--days 90]
ai-fraud [--from --to]
ai-categorize
ai-vendor-predict [--vendor <name>]
ai-budget [--fy <year>]
ai-detect-duplicates [--from --to]
ai-detect-anomalies [--from --to]
ocr-scan --file <img|pdf>
ocr-scan-batch --dir <folder>

# Compliance (Enterprise)
einvoice-generate --voucher <id>
einvoice-cancel --irn <irn>
eway-bill-generate --voucher <id>
eway-bill-cancel --ewb <no>
eway-bill-extend --ewb <no>
gstr2b-import --file <json>
gstr2b-recon [--from --to]
gst-file-gstr1 [--fy <year>]
gst-file-gstr3b [--month <MM>]
tds-24q --quarter <Q>
tds-26q --quarter <Q>
tds-27q --quarter <Q>
gstr9 --fy <year>
gstr9c --fy <year>
mca-aoc4 --fy <year>
mca-mgt7 --fy <year>
income-tax --fy <year>
msme-returns --half <H>

# Integrations
amazon-sync [--days 7]
shopify-sync [--days 7]
woocommerce-sync [--days 7]
razorpay-sync [--days 7]
paytm-sync [--days 7]
pos-sync
whatsapp-send --to <num> --msg "<text>"
google-drive-backup
aws-s3-backup
integration-status

# Industries (Enterprise / Business)
pharma-batch-expiry --as-on <date>
retail-daily-summary --date <date>
manufacturing-bom --item <name>
construction-project --project <name>
education-fees --student <name>
healthcare-patient-bill --patient <id>
logistics-trip-cost --vehicle <no>
real-estate-rera --project <name>

# Sync / Scheduler
sync-history
data-freshness
run-scheduler
incremental-sync [--type masters|vouchers]

# Admin
audit-log [--user <u>] [--from --to]
edit-log [--voucher <id>]
permissions [--user <u>]
user-add --name <n> --role <r>
user-list

# Diagnostics
test-connection
inspect-company-structure
probe-ledgers

# Export
export-excel <report> --out <xlsx>
export-pdf <report> --out <pdf>
```

### 22.3 Appendix C — API Endpoint Index (101)

See Section 11.3 for the complete table. Endpoint count breakdown by category:

| Category | Count |
|----------|-------|
| Auth + JWT | 5 |
| License | 4 |
| Companies | 3 |
| Sync | 4 |
| Masters | 5 |
| Transactions | 1 |
| Reports (core) | 11 |
| Reports (Tier A) | 11 |
| Reports (Tier B) | 6 |
| Cheque & Barcode | 3 |
| GSTIN + HSN | 2 |
| Exports | 1 |
| Admin | 10 |
| Integrations | 8 |
| AI | 9 |
| Industries | 8 |
| Portals | 3 |
| Profiles | 3 |
| Real-time | 2 |
| Notifications | 3 |
| WhatsApp | 1 |
| Batch scan | 1 |
| Health | 2 |
| OpenAPI | 3 |
| **Total** | **~107 (101 functional + 6 framework)** |

### 22.4 Appendix D — Feature Flag Index (200+)

The complete catalog lives in `core/tier_config.py`. Counted by tier:

| Tier set | Approximate count |
|----------|--------------------|
| FREE_FEATURES | ~12 |
| TRIAL_FEATURES | FREE + ~15 additional |
| PRO_FEATURES | TRIAL + ~25 additional |
| BUSINESS_FEATURES | PRO + ~30 additional |
| ENTERPRISE_FEATURES | BUSINESS + ~130 additional (industry + integration + compliance + AI) |
| **Unique total** | **~200+** |

Grouped listing (selected highlights):

```
# Free
masters_read, sync_companies, sync_runs_audit, incremental_sync,
vouchers_read_limited, single_company, report_trial_balance,
report_profit_loss, report_balance_sheet, report_reconciliation,
cli_access, excel_export_basic

# Trial / Pro
vouchers_read_unlimited, multi_company_3, report_day_book,
report_ledger_statement, report_aging, excel_export_all,
bank_reconciliation_basic, scheduled_sync_hourly, email_notifications,
web_dashboard, single_user_dashboard, recurring_vouchers,
voucher_templates, document_attachments, bulk_excel_import,
stock_ageing, compliance_calendar, telegram_alerts, slack_alerts,
bank_reconciliation_full, document_expiry_alerts, multi_godown_transfers,
gstin_validation, report_purchase_analysis, cheque_printing,
barcode_printing, item_price_list, godown_transfer_reports,
godown_stock_summary, ratio_analysis, mis_dashboard, voucher_locking,
excel_bulk_import, tally_xml_import, tally_writeback,
batch_expiry_tracking, pharma_batch_tracking, neft_rtgs_extraction,
bill_wise_outstanding, payment_reminders, hsn_auto_suggest,
voucher_approval_workflow, module_level_permissions, edit_log_field_level,
multi_branch_reports, branch_performance_dashboard,
financial_statements_icai, financial_statements_schedule_iii

# Business
multi_company_10, multi_user_5, report_gstr1, report_gstr3b,
report_gst_summary, report_gstr2b_recon, cost_centre_pl,
cash_flow_statement, comparative_reports, budget_variance,
multi_currency, rcm_tracking, tcs_tracking, customer_portal,
vendor_portal, wp_customer_portal, credit_limit_tracking,
credit_period_alerts, whatsapp_business, bank_statement_import,
razorpay_sync, paytm_sync, woocommerce_sync, shopify_sync,
google_drive_backup, metabase_dashboards, powerbi_connector,
stock_reorder_alerts, batch_expiry_alerts, abc_analysis,
dead_stock_identification, inventory_valuation, barcode_scanning,
year_end_closing_wizard, msme_classification, amazon_data_import,
construction_project_accounting, retail_pos_integration

# Enterprise
multi_company_unlimited, multi_user_unlimited, einvoice_generation,
eway_bill_generation, tds_returns, gstr9_annual, gstr9c_audit,
equalisation_levy, multi_branch_consolidation, job_costing,
manufacturing_bom, manufacturing_journal, wip_tracking,
fixed_asset_register, fixed_asset_depreciation, payroll_integration,
salary_vouchers, leave_encashment, ocr_bill_scanning, custom_plugins,
audit_trail, openapi_docs, jwt_api_tokens, webhook_system,
on_prem_deployment, sso_google_microsoft, 2fa, sentry_monitoring,
custom_integrations, tdl_customization, tally_write_vouchers,
tally_write_excel_import, tally_write_ocr, tally_write_bank_statement,
tally_write_amazon_pos, tally_write_recurring,
ai_duplicate_detection, ai_anomaly_detection, ai_chat_query,
ai_predictive_cash_flow, ai_smart_reconciliation, ai_fraud_detection,
ai_auto_categorization, ai_vendor_payment_prediction,
ai_budget_recommendations, ai_ocr_line_items,
whatsapp_bot, realtime_sync, push_notifications, mobile_approvals,
mobile_dashboard,
tally_connector, zoho_books_connector, busy_connector, marg_connector,
sap_b1_connector, odoo_connector, quickbooks_connector,
multi_accounting_connectors,
gstr2b_auto_reconciliation, auto_einvoice_on_save, gst_return_filing,
tds_quarterly_returns, gstr9_annual_return, mca_filings,
income_tax_computation, msme_returns, gst_reconciliation_dashboard,
per_company_pricing, addon_marketplace, api_usage_pricing,
ca_firm_license, white_label,
industry_pharma, industry_retail, industry_manufacturing,
industry_construction, industry_education, industry_healthcare,
industry_logistics, industry_real_estate,
integration_flipkart, integration_meesho, integration_snapdeal,
integration_indiamart, integration_tradeindia,
integration_zoho_crm, integration_salesforce, integration_hubspot,
integration_pipedrive, integration_telegram, integration_ms_teams,
integration_slack, integration_email_smtp, integration_rbi_aa,
integration_hdfc_api, integration_icici_api, integration_phonepe,
integration_stripe, integration_cashfree, integration_aws_s3,
integration_onedrive, integration_dropbox, integration_tableau,
integration_grafana, integration_looker, integration_gst_portal,
integration_it_portal, integration_mca_portal, integration_epfo,
integration_keka, integration_zoho_people, integration_greythr,
integration_delhivery, integration_bluedart, integration_ekart
```

To query a flag programmatically:

```python
from core.tier_config import minimum_tier_for_feature, features_for_tier
print(minimum_tier_for_feature("einvoice_generation"))  # 'enterprise'
print(features_for_tier("pro"))                          # set of strings
```

---

## Maintainer Notes

### Authoritative References

This manual reflects the codebase at the time of writing. For authoritative truth, consult:

- `core/tier_config.py` — feature flag catalog (single source of truth).
- `connectors/base.py` — connector ABC contract.
- `web/api/urls.py` — REST endpoint inventory.
- `main.py` `build_parser()` — CLI command inventory.
- `storage/database.py` — schema definition.

### Operational Rhythms

| Cadence | Task |
|---------|------|
| Daily | Review Sentry alerts; check `health/` endpoint on production. |
| Weekly | Review `audit_trail` for unusual patterns; rotate `data/*.log`. |
| Monthly | Backup SQLite (`scripts/backup.py`); test license renewal flow. |
| Quarterly | Bump `SCHEMA_VERSION` if schema changes; update migrations. |
| Per release | Run full smoke + pytest; regenerate OpenAPI schema; tag git. |

### Known Limitations

1. Scheduler is single-instance (no clustering). Use APScheduler + Redis for HA.
2. Real-time updates are polling-based, not WebSocket. Acceptable for ≤ 50 concurrent dashboard users.
3. SQLite does not scale beyond ~ 1 TB. For larger deployments, migrate to PostgreSQL (only the `storage/repositories/` layer needs changes; the repository pattern insulates callers).
4. Industry verticals are stubbed in some areas (e.g. healthcare insurance claim submission is a placeholder pending payer API access).
5. AI modules are deterministic, not LLM-powered. This is intentional for cost predictability and data privacy.

### Deprecation Roadmap

| Item | Status | Replacement |
|------|--------|-------------|
| `modules/recurring_vouchers.py` (root-level) | Deprecated | Use `modules/transactions/recurring_vouchers.py`. |
| `diagnostics/ledger_reader_legacy.py` | Deprecated | Use `modules/ledger_reader.py`. |
| In-process scheduler (single-instance) | Will deprecate | APScheduler + Redis (optional dep already in requirements). |

### Testing Backlog

- Connector integration tests (currently mocked; need real sandbox accounts).
- GSTR-2B recon end-to-end test with real GSTR-2B JSON sample.
- TDL deployment test on Windows VM (currently dry-run only).
- Load test: 100 concurrent API users.

### Documentation Backlog

- `docs/INTEGRATIONS_GUIDE.md` — per-integration setup walkthroughs.
- `docs/CONNECTOR_DEV_GUIDE.md` — connector authoring deep dive.
- `docs/TDL_COOKBOOK.md` — recipe-style TDL customization guide.
- `docs/DEPLOYMENT_RUNBOOK.md` — production incident response.

### Contact

For questions about this manual or the codebase architecture, contact the JTech Tally Bridge maintainer team. For security-sensitive disclosures, follow the responsible disclosure process documented in `docs/SECURITY_AUDIT.md`.

---

**End of Developer Manual.**
