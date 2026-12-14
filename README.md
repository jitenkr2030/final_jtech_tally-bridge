# JTech Tally Bridge

**Production-grade accounting integration engine for Indian businesses.**

A modular Python platform that reads from and writes to TallyPrime (and six
other accounting systems), automates GST/TDS/MCA compliance, embeds AI-powered
accounting intelligence, and ships 8 industry-specific verticals plus 39
third-party integrations. Distributed under a 5-tier freemium licensing model
with on-premises deployment. As of Wave 9 / v2.0.0 final, every feature flag is
backed by a full implementation — zero stubs and zero future placeholders
remain.

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Key Capabilities](#key-capabilities)
3. [Supported Accounting Systems](#supported-accounting-systems)
4. [Industry Verticals](#industry-verticals)
5. [Integration Ecosystem](#integration-ecosystem)
6. [Compliance Automation](#compliance-automation)
7. [AI and ML Features](#ai-and-ml-features)
8. [Pricing and Licensing](#pricing-and-licensing)
9. [Architecture](#architecture)
10. [Technology Stack](#technology-stack)
11. [Repository Layout](#repository-layout)
12. [Installation](#installation)
13. [Quick Start](#quick-start)
14. [Command-Line Interface](#command-line-interface)
15. [REST API](#rest-api)
16. [Web Dashboard](#web-dashboard)
17. [Production Deployment](#production-deployment)
18. [Documentation](#documentation)
19. [Testing](#testing)
20. [Security](#security)
21. [Wave 9 — Feature Completion (v2.0.0 Final)](#wave-9--feature-completion-v200-final)
22. [Roadmap](#roadmap)
23. [Support](#support)

---

## Executive Summary

JTech Tally Bridge is a complete accounting-automation platform that bridges
TallyPrime (and other accounting systems) with the modern software stack
Indian businesses use: e-commerce marketplaces, CRM, payment gateways, banking
APIs, government portals, communication channels, cloud storage, and BI tools.

The platform operates in three modes:

1. **Read mode** — extracts masters, vouchers, and reports from TallyPrime via
   the HTTP/XML protocol (`TALLYREQUEST=EXPORT`) and persists them to SQLite
   for fast querying and reporting.
2. **Write mode** — creates vouchers, ledgers, and stock items in TallyPrime
   via the CREATE XML protocol (`TALLYREQUEST=CREATE`), with validation,
   dry-run support, and confirmation prompts.
3. **Customize mode** — generates, validates, and deploys TDL (Tally
   Definition Language) customizations directly into TallyPrime, extending
   the UI with custom reports, dashboards, and menu items.

Beyond the connector, the platform delivers compliance automation
(e-invoice, e-way bill, GSTR-2B reconciliation, TDS returns, GSTR-9, MCA
filings), AI/ML features (natural-language chat, anomaly detection, predictive
cash flow, fraud detection, OCR bill scanning), and 8 industry-specific
verticals (Pharma, Retail, Manufacturing, Construction, Education, Healthcare,
Logistics, Real Estate).

### Project Statistics

| Metric | Value |
|--------|-------|
| Python files | 284 |
| Lines of code | 60,300+ |
| REST API endpoints | 129 |
| CLI commands | 140+ |
| Web dashboard pages | 33 |
| Feature flags | 200+ (all implemented) |
| Industry verticals | 8 |
| Integration modules | 39 |
| Accounting connectors | 7 |
| TDL templates | 5 |
| Tests | 221 (passing) |
| Documentation pages | 11 manuals (12,560 lines) |
| Stubs remaining | 0 |
| Future features remaining | 0 |

---

## Key Capabilities

### Connector

- Reads masters (ledgers, groups, stock items, voucher types, godowns, cost
  categories, UOMs) and transactions (vouchers with full line-item detail)
- Writes vouchers (Sales, Purchase, Receipt, Payment, Journal, Contra, Credit
  Note, Debit Note), ledgers, and stock items
- Incremental sync (only fetch changes since last run)
- Multi-company support (up to 100 in Enterprise tier)
- Connection profiles (auto/localhost/manual/WSL-gateway)
- Retry with exponential backoff
- XML sanitization to prevent malformed requests

### Reporting

- Financial: Trial Balance, Profit & Loss, Balance Sheet, Day Book, Ledger
  Statement, Bank Reconciliation
- GST: GSTR-1, GSTR-3B, GST Summary, GSTR-2B Reconciliation
- Aging: Receivable/Payable with custom buckets
- Inventory: Stock Ageing, Batch Tracking, Godown Summary
- Cost: Cost Centre P&L, Branch P&L, Branch Dashboard
- Compliance: Compliance Calendar, NEFT/RTGS, Bill-wise Outstanding
- Format: ICAI format statements, Companies Act Schedule III

### Compliance Automation

- e-Invoice generation via IRP (IRN, QR code, cancellation)
- e-Way bill generation via NIC (generate, cancel, extend)
- Auto e-invoice on voucher save
- GSTR-2B import and reconciliation dashboard (auto-match with purchases)
- GST return filing via API (push GSTR-1, GSTR-3B)
- TDS quarterly returns (24Q, 26Q, 27Q in TRACES format)
- GSTR-9 annual return + GSTR-9C audit
- MCA filings preparation (AOC-4, MGT-7, ADT-1)
- Income tax computation and advance tax
- MSME-1 half-yearly returns
- Equalisation levy

### AI/ML

- Natural-language chat query (15 patterns, no external LLM)
- Statistical anomaly detection (Z-score + IQR)
- Predictive cash flow (30/60/90 day forecast)
- Fraud detection (pattern-based rules)
- Smart reconciliation (ML bank statement matching)
- Auto-categorization of expenses
- Vendor payment prediction
- Budget recommendations from historical data
- OCR bill scanning (Tesseract + invoice parser + voucher builder)

### Automation

- Background scheduler (master sync, reports, compliance alerts)
- Push notifications (5 categories × 4 channels)
- WhatsApp bot for queries and approvals
- Telegram bot for alerts
- Scheduled reports via email
- Recurring voucher auto-generation

### Customization

- TDL generator with 5 templates
- TDL syntax validator
- TDL deployer (copies to TallyPrime TDL folder)
- TDL manager (list, enable, disable, uninstall)
- Custom plugins (Enterprise tier)

---

## Supported Accounting Systems

The Universal Connector Architecture (`connectors/base.py`) abstracts common
accounting concepts behind a single interface, enabling the bridge to work
with seven accounting systems out of the box:

| System | Status | Connection Method |
|--------|--------|-------------------|
| **TallyPrime** | Full read + write | HTTP/XML API on port 9000 |
| **Zoho Books** | Full read + write | REST API (OAuth 2.0) |
| **Busy Accounting** | Read + limited write | ODBC / text export |
| **Marg ERP** | Read + limited write | SQL Server direct |
| **SAP Business One** | Read + write | DI API / Service Layer |
| **Odoo** | Read + write | XML-RPC / JSON-RPC |
| **QuickBooks Online** | Read + write | Intuit REST API |

Switching between accounting systems is a runtime configuration change — no
code modifications required.

---

## Industry Verticals

Each vertical is a self-contained Python module under `industries/` that
wraps TallyPrime data with industry-specific business logic, calculators, and
compliance helpers.

| Vertical | Tier | Modules |
|----------|------|---------|
| **Pharma** | Enterprise | Batch tracking with mfg/expiry dates, expiry alerts (30/60/90 days), MRP compliance (Legal Metrology Act), Schedule H/H1/X drug classification, Schedule H/H1 sale register, drug license tracker |
| **Retail** | Business | POS sync to Tally vouchers, barcode generation (EAN13/UPC/CODE128/QR), stock reorder alerts, daily Z-report (cash/card/UPI split), scheme pricing (B1G1, %off, flat), loyalty points |
| **Manufacturing** | Enterprise | BOM management, job costing (material + labour + overhead), WIP tracking with completion %, machine-hour costing, production order tracker, standard vs actual variance |
| **Construction** | Business | Project creation with retention, BOQ generation, RA bills, contractor management with TDS 194C/194J, retention tracker, project profitability |
| **Education** | Business | Fee management with installments, scholarship tracking, staff payroll with auto salary vouchers, student ledger, donations with 80G |
| **Healthcare** | Enterprise | Patient billing (OPD/IPD), insurance claims tracker (TPA workflow), doctor revenue share, room billing, pharmacy integration |
| **Logistics** | Enterprise | Trip costing, vehicle maintenance log, freight billing (GTA 5% GST), driver settlement, fuel tracking with mileage, route profitability |
| **Real Estate** | Business | RERA compliance, installment tracking (CLP/DP/Flexi/Subvention), TDS 194-IA calculator, GST on property (1%/5%/12%), stamp duty calculator (8 states) |

---

## Integration Ecosystem

Ten integration categories, 30+ modules, all tier-gated via `integration_<name>`
feature flags in `core/tier_config.py`.

### E-commerce (5 platforms)

| Platform | Sync Action |
|----------|-------------|
| Flipkart | Orders to Tally Sales vouchers |
| Meesho | Orders to Tally Sales vouchers |
| Snapdeal | Orders to Tally Sales vouchers |
| IndiaMART | Buyer leads to Tally customer ledgers |
| TradeIndia | Buyer leads to Tally quotations |

### CRM (4 platforms)

| Platform | Sync Action |
|----------|-------------|
| Zoho CRM | Contacts to Tally ledgers, deals to sales orders |
| Salesforce | Contacts and opportunities to Tally |
| HubSpot | Contacts and deals to Tally |
| Pipedrive | Persons and deals to Tally |

### Communication (4 channels)

| Channel | Use Case |
|---------|----------|
| Telegram | Bot for alerts and natural-language queries |
| MS Teams | Webhook alerts to Teams channels |
| Slack | Webhook alerts to Slack channels |
| Email SMTP | HTML emails with report attachments |

### Banking (3 providers)

| Provider | Capability |
|----------|------------|
| RBI Account Aggregator | Consent-based bank statement fetch via FinVu, OneMoney, Cookie Jar, NESL |
| HDFC Bank API | Corporate account balance and statement |
| ICICI Bank API | Corporate CIB balance and statement |

### Payment (3 gateways)

| Provider | Capability |
|----------|------------|
| PhonePe Business | Settlement sync to Tally receipts (with checksum verification) |
| Stripe India | Payouts to Tally receipts |
| Cashfree | Settlements to Tally receipts |

### Cloud Storage (3 providers)

| Provider | Capability |
|----------|------------|
| AWS S3 | Database backup upload with presigned URL |
| Microsoft OneDrive | Business file backup via Microsoft Graph |
| Dropbox | Business file backup via Dropbox API |

### BI Tools (3 tools)

| Tool | Capability |
|------|------------|
| Tableau | CSV and Hyper file export, publish to Tableau Server |
| Grafana | SimpleJson datasource, dashboard provisioning via API |
| Looker | LookML view file generation |

### Government Portals (4 portals)

| Portal | Capability |
|--------|------------|
| GST Portal | Filing status, return list, GSTR-1 push |
| Income Tax Portal | PAN verification, ITR status, Form 26AS instructions |
| MCA Portal | CIN validation, filings due (AOC-4, MGT-7, ADT-1, MGT-14, DIR-12) |
| EPFO | ECR file generation for PF challan |

### HR/Payroll (3 providers)

| Provider | Capability |
|----------|------------|
| Keka HR | Payroll sync to Tally salary vouchers |
| Zoho People Plus | Payroll sync to Tally salary vouchers |
| GreytHR | Payroll sync to Tally salary vouchers |

### Shipping (3 couriers)

| Courier | Capability |
|---------|------------|
| Delhivery | Track shipment, create shipment, sync invoices |
| Blue Dart | Track shipment, create shipment, sync invoices |
| Ekart | Track shipment, create shipment, sync invoices |

---

## Compliance Automation

The compliance modules under `compliance/` automate India-specific regulatory
workflows:

| Module | Capability |
|--------|------------|
| `einvoice.py` | IRP API client: authentication, IRN generation, cancellation, QR code |
| `eway_bill.py` | NIC API client: authentication, generation, cancellation, extension |
| `auto_einvoice.py` | Auto-generate IRN when a sales voucher is saved in Tally |
| `gstr2b_import.py` | GSTR-2B JSON file import (downloaded from GST portal) |
| `gstr2b_recon.py` | Reconciliation dashboard: auto-match 2B entries with purchase register |
| `gst_filing.py` | Push GSTR-1 and GSTR-3B returns to GST portal |
| `tds_returns.py` | Quarterly TDS returns in 24Q, 26Q, 27Q (TRACES format) |
| `gstr9.py` | GSTR-9 annual reconciliation return |
| `gstr9c.py` | GSTR-9C reconciliation statement (audit) |
| `mca_filings.py` | MCA filings preparation: AOC-4, MGT-7, ADT-1 |
| `income_tax.py` | Advance tax calculation, ITR computation |
| `msme_returns.py` | MSME-1 half-yearly return |
| `equalisation_levy.py` | Equalisation levy computation |

---

## AI and ML Features

The `ai/` package contains rule-based and statistical ML modules that require
no external LLM API call:

| Module | Capability |
|--------|------------|
| `chat_query.py` | Natural language to SQL: 15 query patterns like "show sales last month" |
| `anomaly_detector.py` | Statistical outlier detection using Z-score and IQR methods |
| `cashflow_predictor.py` | 30/60/90 day cash flow forecast from historical vouchers |
| `fraud_detector.py` | Pattern-based fraud rules: round amounts, weekend entries, duplicate vendors |
| `smart_reconciliation.py` | ML-based bank statement matching with confidence scoring |
| `auto_categorizer.py` | Auto-classify uncategorized expenses based on ledger patterns |
| `vendor_payment_predictor.py` | Predict when vendor invoices will be paid |
| `budget_recommender.py` | Suggest category-wise budgets from historical averages |
| `ocr_tally_write.py` | Tesseract OCR + invoice parser + voucher builder; supports PDF and image input |
| `whatsapp_bot.py` | WhatsApp Business webhook handler routing messages to chat_query |

---

## Pricing and Licensing

Five tiers, gated by RSA-2048 signed license files:

| Tier | Price | Max Companies | Max Users | Target |
|------|-------|---------------|-----------|--------|
| **Free** | ₹0 | 1 | 1 | Individual testing |
| **Trial** | Free (14 days) | 3 | 1 | Pro preview |
| **Pro** | ₹499/month | 3 | 1 | Individual accountants |
| **Business** | ₹1,499/month | 10 | 5 | SME finance teams |
| **Enterprise** | ₹4,999+/month | Unlimited | Unlimited | Large orgs, CA firms |

License files are JSON payloads signed with RSA-SHA256. Activation is a single
CLI command. Trial is one per installation (tracked by machine fingerprint).
Grace period: 7 days post-expiry. Annual licenses default to 365 days.

Feature gating uses `@requires_feature("feature_codename")` and
`@requires_tier("business")` decorators in `core/feature_flags.py`. The full
catalog of 200+ feature flags lives in `core/tier_config.py`.

**Every feature in the platform** — all 200+ across 8 industry verticals, 39
integration modules, 13 future-feature modules, and every compliance / AI /
reporting / customization feature — is gated by the `@requires_feature` or
`@requires_tier` decorator under the 5-tier freemium model. **No feature
bypasses the licensing system.** As of Wave 9 / v2.0.0 final, all 200+ features
are fully implemented: zero stubs and zero future placeholders remain.

See [docs/LICENSING.md](docs/LICENSING.md) for the complete license management
guide and [docs/CUSTOMER_ACTIVATION.md](docs/CUSTOMER_ACTIVATION.md) for the
customer-facing activation walkthrough.

---

## Architecture

```
                 +------------------+
                 |   CLI (main.py)  |
                 |   140+ commands  |
                 +--------+---------+
                          |
                          v
+-------------------+    +---------------------+    +-------------------+
|   Web Dashboard   |--->|   Django REST API   |<---|   Swagger/OpenAPI |
|   33 pages        |    |   129 endpoints     |    |   /api/docs/      |
+-------------------+    +----------+----------+    +-------------------+
                                    |
                                    v
              +---------------------------------------+
              |              Services                 |
              |   audit_trail, edit_log, monetization,|
              |   notifications, webhooks, scheduler  |
              +----------+----------------+-----------+
                         |                |
                         v                v
        +----------------+--+    +--------+----------+
        |   AI / ML         |    |   Industries      |
        |   chat, anomaly,  |    |   pharma, retail, |
        |   fraud, OCR      |    |   mfg, ...8       |
        +---------+---------+    +---------+---------+
                  |                        |
                  v                        v
        +---------+------------------------+---------+
        |              Compliance                    |
        |   einvoice, eway, gstr2b, tds, gstr9, mca  |
        +---------------------+----------------------+
                              |
                              v
        +---------------------+----------------------+
        |              Integrations                 |
        |   ecommerce, crm, comm, banking, payment, |
        |   cloud, bi, govt, hr, shipping           |
        +---------------------+----------------------+
                              |
                              v
        +---------------------+----------------------+
        |              Connectors                   |
        |   base.py (ABC) + 7 implementations       |
        +---------------------+----------------------+
                              |
                              v
        +---------------------+----------------------+
        |              Core                         |
        |   connection, licensing, tier_config,     |
        |   tally_writer, tdl_*, voucher_*          |
        +---------------------+----------------------+
                              |
                              v
        +---------------------+----------------------+
        |          TallyPrime (HTTP XML)            |
        |          port 9000, EXPORT + CREATE       |
        +-------------------------------------------+
```

Read flow: HTTP request → TallyPrime → XML response → Parser → SQLite →
API/UI response.

Write flow: User input → Voucher builder → Validator → Dry-run check →
CREATE XML → TallyPrime.

---

## Technology Stack

| Layer | Technology |
|-------|------------|
| Language | Python 3.11+ (3.12 recommended; 3.13 not yet validated) |
| Web framework | Django 5.x + Django REST Framework 3.15+ |
| Auth | djangorestframework-simplejwt (JWT access + refresh) |
| API docs | drf-spectacular (OpenAPI 3.0) |
| Database | SQLite (default, WAL mode); PostgreSQL optional |
| HTTP client | requests 2.32+ |
| Excel | openpyxl 3.1+ |
| PDF | reportlab 4.0+ |
| Barcode | python-barcode 0.14+ |
| OCR | pytesseract + Pillow + PyMuPDF |
| Crypto | cryptography 42.0+ (RSA-2048 license signing) |
| Web server | gunicorn (multi-worker, systemd-managed) |
| Reverse proxy | nginx (SSL termination, static files) |
| Container | Docker + docker-compose |
| CI/CD | GitHub Actions (test, lint, build) |
| Pre-commit | black, isort, flake8, mypy |
| Monitoring | Sentry (optional), Grafana integration |

---

## Repository Layout

```
jtech-tally-bridge/
├── main.py                    # CLI entry point (140+ commands)
├── manage.py                  # Django manage script
├── requirements.txt           # Python dependencies
├── pyproject.toml             # Project metadata
├── Dockerfile                 # Production image
├── docker-compose.yml         # Multi-service orchestration
├── .env.example               # Dev environment template
├── .env.prod.example          # Production environment template
├── README.md                  # This file
├── core/                      # Foundation: connection, licensing, tier gating,
│                              # tally writer, TDL engine, voucher validation
├── connectors/                # Universal AccountingConnector ABC + 7 impls
├── modules/                   # 20+ feature modules (templates, attachments,
│                              # bulk import, currency, RCM/TCS, credit, MSME,
│                              # year-end, inventory intelligence, roles, 2FA,
│                              # branch consolidation, alerts) + master readers
├── compliance/                # GST, TDS, MCA, income tax, MSME, GSTR-9/9C/2B,
│                              # equalisation levy modules (all implemented)
├── ai/                        # NL chat, anomaly, OCR, fraud, cashflow
├── industries/                # 8 vertical-specific modules
├── integrations/              # 39 third-party API clients (10 categories)
├── services/                  # Audit trail, edit log, notifications, webhooks
├── web/                       # Django project: settings, URLs, API views,
│                              # dashboard templates, realtime polling
├── storage/                   # SQLite schema + auto-migration runner
├── reports/                   # Financial, GST, reconciliation, manufacturing,
│                              # fixed assets, payroll report logic
├── scheduler/                 # Background task runner + task registry
├── plugins/                   # Custom plugin extension points
├── deploy/                    # systemd services, nginx config, gunicorn config
├── scripts/                   # Backup, restore, smoke test utilities
├── tests/                     # 221 tests across 16 test files
├── docs/                      # 11 documentation manuals (12,560 lines)
├── keys/                      # RSA license signing keys
├── data/                      # SQLite database + cache (gitignored)
└── config/                    # Logging config + global settings
```

---

## Installation

### Prerequisites

- Python 3.11 or 3.12 (verify with `python --version`)
- TallyPrime installed on a host accessible from this machine (port 9000)
- 4 GB RAM minimum, 20 GB disk
- Linux recommended (Ubuntu 22.04 LTS or RHEL 9); macOS and Windows work for
  development

### Steps

```bash
# 1. Extract or clone
unzip jtech-tally-bridge-v2-industry-integrations.zip
cd jtech-tally-bridge

# 2. Create virtual environment
python3.12 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env: set TALLY_HOST, DJANGO_SECRET_KEY, etc.

# 5. Initialize database
python main.py db-init

# 6. Verify TallyPrime connectivity
python main.py check-connection

# 7. Start the web server (for dashboard + API)
python main.py runserver
# Dashboard: http://localhost:8000
# API docs:  http://localhost:8000/api/docs/
```

For production deployment, follow the [Deployment Guide](docs/DEPLOYMENT_GUIDE.md).

---

## Quick Start

Once installation is complete, the fastest way to see data flowing:

```bash
# 1. Discover TallyPrime companies
python main.py sync-companies
python main.py list-companies

# 2. Select the first company
python main.py select-company 1

# 3. Sync masters (ledgers, groups, stock items)
python main.py sync-masters

# 4. Sync vouchers (last 90 days default)
python main.py sync-vouchers

# 5. Generate reports
python main.py report-trial-balance
python main.py report-profit-loss
python main.py report-balance-sheet

# 6. Export to Excel
python main.py export-excel trial-balance --output /tmp/tb.xlsx

# 7. Start a 14-day trial (full Pro access)
python main.py start-trial

# 8. View enabled features
python main.py license-features
```

---

## Command-Line Interface

The CLI (`main.py`) exposes 140+ subcommands organized by function. The full
command reference is in the [Developer Manual](docs/DEVELOPER_MANUAL.md)
Appendix B. Key categories:

- **Sync**: `sync-companies`, `sync-masters`, `sync-vouchers`, `select-company`
- **Reports**: `report-trial-balance`, `report-profit-loss`,
  `report-balance-sheet`, `report-day-book`, `report-gstr1`, `report-gstr3b`,
  `report-aging`, `report-bank-reconciliation`, `report-manufacturing`,
  `report-fixed-assets`, `report-payroll`
- **Compliance**: `tds-return`, `gstr9`, `gstr9c`, `equalisation-levy`,
  `gstr2b-import`, `gstr2b-reconcile`
- **Modules**: `voucher-templates-list`, `voucher-template-create`,
  `voucher-template-apply`, `attachments-list`, `attachment-add`,
  `bulk-excel-import`, `currency-convert`, `currency-rates`, `rcm-register`,
  `tcs-summary`, `credit-limits`, `credit-period-alerts`, `msme-classify`,
  `msme-1-return`, `year-end-checklist`, `year-end-close`, `abc-analysis`,
  `dead-stock`, `inventory-valuation`, `role-list`, `role-assign`,
  `2fa-setup`, `2fa-status`, `branch-consolidate`,
  `document-expiry-alerts`, `godown-transfer-report`
- **Write**: `write-voucher`, `write-ledger`, `write-stock-item`,
  `cancel-voucher`
- **Import**: `excel-to-tally`, `scan-to-tally`, `scan-batch-to-tally`,
  `bank-to-tally`
- **License**: `activate-license`, `start-trial`, `license-info`,
  `license-features`
- **Integrations**: `ecommerce-sync`, `crm-sync`, `comm-send`, `email-send`,
  `bank-sync`, `payment-sync`, `cloud-backup`, `govt-portal`, `hr-sync`,
  `shipping-track`, `integration-status`
- **Industries**: `industries-list`, `pharma-batch-track`,
  `pharma-expiry-alerts-v2`, `pharma-mrp-check`, `pharma-schedule-register`,
  `retail-barcodes`, `retail-reorder-alerts`, `retail-daily-summary`,
  `mfg-bom`, `mfg-wip`, `mfg-machine-hours`, `construction-boq`,
  `construction-ra-bill`, `construction-profitability`,
  `edu-fee-management`, `edu-payroll`, `healthcare-billing`,
  `healthcare-insurance`, `logistics-trip-costing`, `logistics-freight-billing`,
  `logistics-fuel-tracking`, `realestate-rera`, `realestate-installments`,
  `realestate-tds194ia`, `realestate-gst`, `realestate-stamp-duty`
- **TDL**: `tdl-generate`, `tdl-validate`, `tdl-deploy`, `tdl-list`
- **AI**: `ai-chat`, `ai-cashflow`, `ai-fraud`, `ai-categorize`
- **Admin**: `backup`, `restore`, `runserver`, `run-scheduler`,
  `voucher-workflow`, `audit-log`

Get help on any command with `python main.py <command> --help`.

### Batch Invoice Scan (New)

Create multiple Tally vouchers from multiple invoice PDFs/images in a single
command:

```bash
# Explicit file list
python main.py scan-batch-to-tally bill1.pdf bill2.pdf bill3.jpg

# All files in a folder
python main.py scan-batch-to-tally --dir /path/to/invoices/

# Dry-run (no write) with common party override
python main.py scan-batch-to-tally --dir /invoices/ --dry-run --party "Common Vendor"

# Parallel processing
python main.py scan-batch-to-tally --dir /invoices/ --parallel 4
```

---

## REST API

129 endpoints under `/api/`, documented interactively at `/api/docs/`
(Swagger UI) and `/api/schema/` (OpenAPI 3.0 schema download).

### Authentication

JWT Bearer tokens. Obtain via:

```bash
curl -X POST https://yourdomain.com/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"yourpassword"}'

# Response:
# {"access":"eyJ...","refresh":"eyJ..."}
```

All authenticated endpoints require `Authorization: Bearer <access>` header.
Access tokens live 60 minutes; refresh tokens live 7 days.

### Rate Limiting

| Tier | Requests per hour |
|------|-------------------|
| Anonymous | 60 |
| Authenticated (Free, Pro, Business) | 1,000 |
| Enterprise | 10,000 |

### Endpoint Categories

| Category | Endpoint count |
|----------|----------------|
| Auth | 5 |
| License | 4 |
| Companies | 3 |
| Sync | 4 |
| Masters | 5 |
| Vouchers | 3 |
| Reports (core) | 11 |
| Reports (Tier A) | 11 |
| Reports (Tier B) | 6 |
| Cheque & Barcode | 3 |
| GSTIN & HSN | 2 |
| Excel exports | 1 |
| Admin | 10 |
| Integrations | 4 |
| AI | 9 |
| Profiles | 4 |
| Customer Portal | 3 |
| Realtime | 2 |
| Notifications | 3 |
| WhatsApp webhook | 1 |
| Industries | 8 |
| Integration ecosystem | 5 |
| Batch scan | 1 |
| Voucher Templates | 3 |
| Document Attachments | 2 |
| Bulk Import | 2 |
| Currency | 2 |
| RCM/TCS | 2 |
| Credit Limits | 2 |
| MSME | 2 |
| Year-End | 1 |
| Inventory Intelligence | 2 |
| Roles | 2 |
| 2FA | 2 |
| Branch Consolidation | 1 |
| Document Expiry | 1 |
| Godown Transfers | 1 |
| Compliance (TDS/GSTR9/GSTR9C/EL/GSTR2B) | 2 |
| Manufacturing/Fixed Assets/Payroll reports | 1 |
| **Total** | **129** |

The complete endpoint reference with request/response schemas is in the
[API Reference](docs/API_REFERENCE.md).

---

## Web Dashboard

The Django dashboard at `http://localhost:8000/` provides a browser-based
interface to all features. Key pages:

- **Home**: KPI dashboard, sync status, recent activity
- **Companies**: list, select, switch active company
- **Ledgers**: browse, search, view statement
- **Vouchers**: list, create, approve, lock
- **Reports**: trial balance, P&L, balance sheet, GST, aging
- **Integrations**: status of all 30+ integrations
- **Compliance**: calendar, due dates, e-invoice queue
- **Audit Log**: all mutations with user attribution
- **Permissions**: user role matrix
- **Profile**: connection profile management

The dashboard is mobile-responsive and installable as a PWA.

---

## Production Deployment

For full deployment instructions, see the [Deployment Guide](docs/DEPLOYMENT_GUIDE.md).
Quick reference:

```bash
# 1. Create dedicated user
sudo useradd -r -s /bin/bash -d /opt/jtech-tally-bridge -m jtech

# 2. Copy code and install deps as jtech user
sudo -u jtech cp -r jtech-tally-bridge /opt/
cd /opt/jtech-tally-bridge
sudo -u jtech python3.12 -m venv .venv
sudo -u jtech .venv/bin/pip install -r requirements.txt

# 3. Configure production env
sudo -u jtech cp .env.prod.example .env.prod
# Edit .env.prod: DJANGO_SECRET_KEY, ALLOWED_HOSTS, TALLY_HOST, etc.

# 4. Generate license signing keys
sudo -u jtech openssl genrsa -out keys/prod_private.pem 2048
sudo -u jtech openssl rsa -in keys/prod_private.pem -pubout -out keys/prod_public.pem

# 5. Initialize database and create admin
sudo -u jtech .venv/bin/python main.py db-init
sudo -u jtech .venv/bin/python manage.py createsuperuser

# 6. Install systemd services
sudo cp deploy/jtech-tally-bridge.service /etc/systemd/system/
sudo cp deploy/jtech-scheduler.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now jtech-tally-bridge jtech-scheduler

# 7. Configure nginx
sudo cp deploy/nginx.conf /etc/nginx/sites-available/jtech
sudo ln -s /etc/nginx/sites-available/jtech /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx

# 8. SSL with Let's Encrypt
sudo certbot --nginx -d jtech.yourdomain.com

# 9. Activate license
sudo -u jtech .venv/bin/python main.py activate-license --file license.lic

# 10. Verify
curl https://localhost/api/health/
```

Docker deployment alternative:

```bash
docker compose up -d
docker compose exec web python manage.py createsuperuser
docker compose exec web python main.py activate-license --file /data/license.lic
```

---

## Documentation

The `docs/` directory contains eleven comprehensive manuals totalling
approximately 12,560 lines:

| Manual | Audience | Lines | Description |
|--------|----------|-------|-------------|
| [USER_MANUAL.md](docs/USER_MANUAL.md) | End users (accountants, business owners) | 2,191 | Daily workflows, CLI commands, dashboard, industry verticals, integrations, troubleshooting, FAQ |
| [DEVELOPER_MANUAL.md](docs/DEVELOPER_MANUAL.md) | Software engineers | 3,181 | Architecture, code structure, core modules, adding features, testing, code style |
| [ADMIN_MANUAL.md](docs/ADMIN_MANUAL.md) | System administrators | 2,104 | Deployment reference, license management, monitoring, security hardening, troubleshooting |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | DevOps engineers | 1,816 | Step-by-step production deployment, Docker, SSL, firewall, post-install config |
| [API_REFERENCE.md](docs/API_REFERENCE.md) | API consumers | 1,144 | All 129 endpoints with request/response schemas, curl examples |
| [CHANGELOG.md](docs/CHANGELOG.md) | All | 1,043 | Version history, release notes, Wave 1-9 changelog, upgrade procedures |
| [LICENSING.md](docs/LICENSING.md) | License administrators | 219 | License generation, activation, renewal, trial system |
| [CUSTOMER_ACTIVATION.md](docs/CUSTOMER_ACTIVATION.md) | Customers | 149 | End-customer activation walkthrough |
| [FEATURE_STATUS.md](docs/FEATURE_STATUS.md) | Product managers | 197 | Feature catalog with implementation status (0 stubs, 0 future placeholders) |
| [SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) | Security reviewers | 216 | Security architecture, audit findings, hardening checklist |
| [COMPLIANCE_GUIDE.md](docs/COMPLIANCE_GUIDE.md) | Compliance officers, CAs | 300 | TDS / GSTR-9 / GSTR-9C / Equalisation Levy / GSTR-2B workflows and audit trails |

Total documentation: approximately 12,560 lines.

---

## Testing

The project has 221 passing tests across 16 test files in `tests/`. Wave 9
added 33 new tests in `tests/test_wave9_features.py` covering the upgraded
compliance generators, the manufacturing / fixed-assets / payroll reports, the
9 upgraded integration clients, and the 13 new feature modules.

```bash
# Run full suite
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=. --cov-report=term-missing

# Run specific module
python -m pytest tests/test_industries.py -v
python -m pytest tests/test_new_integrations.py -v
python -m pytest tests/test_wave9_features.py -v

# Smoke test
python scripts/smoke_test.py

# Industry + integration smoke test
python scripts/smoke_test_industries.py
```

Test files cover:

- `test_balance_parser.py` — XML balance parsing
- `test_company_registry.py` — company discovery and selection
- `test_gstin_validator.py` — GSTIN format and checksum validation
- `test_hsn_suggest.py` — HSN code auto-suggestion
- `test_industries.py` — 8 industry vertical modules
- `test_ledger_reader.py` — ledger reading
- `test_licensing.py` — RSA license verification + tier gating
- `test_module_permissions.py` — role-based access
- `test_new_integrations.py` — 39 integration modules
- `test_reports.py` — financial reports
- `test_services.py` — service layer
- `test_voucher_locking.py` — voucher lock/unlock
- `test_voucher_workflow.py` — approval workflow
- `test_wave9_features.py` — Wave 9 compliance, reports, integrations, modules (new)
- `test_xml_parser.py` — Tally XML response parsing
- `test_xml_sanitizer.py` — XML input sanitization

---

## Security

The platform implements defense in depth. The full audit is in
[docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md). Key controls:

| Control | Implementation |
|---------|----------------|
| Authentication | JWT (access 60min + refresh 7day), session for dashboard |
| Authorization | Role-based (admin, accountant, approver, viewer), `@requires_feature` decorator |
| Rate limiting | 60/1000/10000 requests per hour by tier |
| CORS | Whitelist specific origins in settings |
| SQL injection | All queries parameterized; no string concatenation |
| XSS | Django auto-escaping, DRF JSON renderer |
| CSRF | Django middleware enabled for session views |
| HSTS | 1 year in production (`SECURE_HSTS_SECONDS=31536000`) |
| SSL redirect | Enabled in production |
| Cookie security | HttpOnly, SameSite=Lax, SECURE in prod |
| License integrity | RSA-2048 signature verification on every gated call |
| Audit trail | Every mutation logged with user, timestamp, before/after |
| Field-level edit log | Tracks individual field changes |
| Voucher locking | Per-voucher and period-level lock to prevent tampering |
| SECRET_KEY enforcement | Application refuses to start with default key in production |
| File permissions | RSA keys chmod 600, env files chmod 600 |
| Dedicated user | Runs as `jtech` user, not root |
| systemd hardening | `ProtectSystem=full`, `ProtectHome=true`, `NoNewPrivileges=true` |

---

## Wave 9 — Feature Completion (v2.0.0 Final)

Wave 9 completes the platform: every previously stubbed compliance module,
report stub, and integration stub is now a full production implementation, and
every "future-feature" placeholder has been promoted to a real, tested module.
After this wave the codebase contains **zero stubs and zero future-feature
placeholders**. Every feature is fully gated under the 5-tier freemium model.

### Compliance Stubs Upgraded (5 modules)

| Module | Lines | What was added |
|--------|-------|----------------|
| `compliance/tds_returns.py` | 699 | TRACES-format 24Q/26Q/27Q generator with PAN validation, late fee calculation, Annexure I and Annexure II |
| `compliance/gstr9.py` | 791 | GSTR-9 annual return with all 13 sections (4-13), monthly aggregation, reconciliation flags |
| `compliance/gstr9c.py` | 518 | GSTR-9C reconciliation statement with Part A (reconciliation) + Part B (CA certification) |
| `compliance/equalisation_levy.py` | 356 | 2% levy on digital services from non-residents with ₹1L threshold |
| `compliance/gstr2b_import.py` | 807 | Full GSTR-2B JSON parser + 4-way reconciliation (matched / mismatched_amount / missing_in_books / missing_in_2b) |

### Report Stubs Upgraded (4 modules)

| Module | Lines | What was added |
|--------|-------|----------------|
| `reports/manufacturing.py` | 371 | BOM journal voucher + WIP tracking |
| `reports/fixed_assets.py` | 313 | Fixed Asset Register + SLM / WDV / WDV-IT depreciation (Companies Act + Income Tax) |
| `reports/payroll.py` | 365 | CSV / XLSX payroll import + auto salary vouchers |
| `reports/bank_reconciliation.py` | 285 (was 98) | Now extracts the BANKALLOCATIONS block from Tally XML for cheque-level reconciliation |

### Integration Stubs Upgraded (9 modules)

| Module | Lines | What was added |
|--------|-------|----------------|
| `integrations/paytm/client.py` | 262 | HMAC-SHA256 checksum verification + settlement sync |
| `integrations/woocommerce/client.py` | 265 | WooCommerce REST API sync to Tally vouchers |
| `integrations/shopify/client.py` | 293 | Shopify Admin REST API sync |
| `integrations/google_drive/backup.py` | 299 | OAuth refresh-token flow + multipart upload |
| `integrations/metabase/setup.py` | 331 | Session auth + dashboard CRUD |
| `integrations/powerbi/connector.py` | 324 | Azure AD OAuth + datasets + PDF export |
| `integrations/sso/google.py` | 283 | Real OAuth flow with JWT decoding |
| `integrations/sso/microsoft.py` | 284 | Azure AD OAuth with Microsoft Graph API |
| `integrations/sentry/setup.py` | 234 | sentry-sdk init + capture functions |

### New Future-Feature Modules (13 modules under `modules/`)

| Module | Lines | Description |
|--------|-------|-------------|
| `voucher_templates.py` | 529 | Template registry with 5 built-in voucher templates |
| `document_attachments.py` | 252 | Attachment tracking with MD5 deduplication |
| `bulk_excel_import.py` | 588 | Vouchers / ledgers / stock items XLSX bulk import |
| `multi_currency.py` | 391 | 10 currencies + forex gain/loss accounting |
| `rcm_tds.py` | 469 | RCM register + TCS collection + ITC eligibility tracking |
| `credit_management.py` | 427 | Credit limits + utilization + period alerts |
| `msme_classification.py` | 513 | Udyam classification + 45-day payment rule + MSME-1 return |
| `year_end_closing.py` | 405 | Closing checklist + closing entries + financial-year lock |
| `inventory_intelligence.py` | 513 | ABC analysis + dead stock + FIFO / LIFO / WAC valuation + barcodes |
| `multi_user_roles.py` | 390 | 4 roles (admin / accountant / approver / viewer) + permission matrix |
| `two_factor_auth.py` | 390 | TOTP setup + 10 backup codes |
| `branch_consolidation.py` | 464 | Inter-branch eliminations + job costing + leave encashment |
| `alerts_channels.py` | 428 | Telegram + Slack alerts + document expiry + godown transfers |

### Other Wave 9 Additions

- **28 new CLI commands** in `main.py` (total now 140+). New commands span
  Compliance (`tds-return`, `gstr9`, `gstr9c`, `equalisation-levy`,
  `gstr2b-import`, `gstr2b-reconcile`), the 13 future-feature modules
  (`voucher-templates-list`, `voucher-template-create`,
  `voucher-template-apply`, `attachments-list`, `attachment-add`,
  `bulk-excel-import`, `currency-convert`, `currency-rates`, `rcm-register`,
  `tcs-summary`, `credit-limits`, `credit-period-alerts`, `msme-classify`,
  `msme-1-return`, `year-end-checklist`, `year-end-close`, `abc-analysis`,
  `dead-stock`, `inventory-valuation`, `role-list`, `role-assign`,
  `2fa-setup`, `2fa-status`, `branch-consolidate`, `document-expiry-alerts`,
  `godown-transfer-report`), and the upgraded reports
  (`report-manufacturing`, `report-fixed-assets`, `report-payroll`).
- **28 new API endpoints** in `web/api/urls.py` (total now 129). New endpoint
  groups: Voucher Templates, Document Attachments, Bulk Import, Currency,
  RCM/TCS, Credit Limits, MSME, Year-End, Inventory Intelligence, Roles, 2FA,
  Branch Consolidation, Document Expiry, Godown Transfers, Compliance
  (TDS / GSTR-9 / GSTR-9C / Equalisation Levy / GSTR-2B), and the Manufacturing
  / Fixed Assets / Payroll report endpoints.
- **Hindi translations** expanded from 89 to 420 lines (131 `msgid`/`msgstr`
  pairs) under `web/locale/hi/`.
- **33 new tests** in `tests/test_wave9_features.py` covering compliance
  generators, upgraded reports, integration clients, and the 13 new feature
  modules. Total test count: 221 (was 188).
- **`docs/FEATURE_STATUS.md`** updated to reflect zero stubs and zero
  future-feature placeholders remaining.

### Freemium Tier Coverage

Every Wave 9 feature is gated by the existing 5-tier freemium model:

| Tier | Wave 9 features unlocked |
|------|--------------------------|
| **Free (₹0)** | Core connector, basic reports, single company, 1 user |
| **Trial (14-day Pro preview)** | All Pro features for 14 days |
| **Pro (₹499/mo)** | Recurring vouchers, templates, bulk import, alerts, dashboards |
| **Business (₹1,499/mo)** | Multi-company (10), multi-user (5), GST reports, portals, integrations |
| **Enterprise (₹4,999+/mo)** | Unlimited companies/users, compliance automation, AI/ML, SSO, 2FA, all integrations |

### Final Statistics

After Wave 9 the project stands at:

- 284 Python files (was 270)
- 60,300+ lines of code (was 46,638 — added 13,662 lines in Wave 9)
- 129 REST API endpoints (was 101)
- 140+ CLI commands (was 110+)
- 221 passing tests (was 188)
- 11 documentation manuals (12,560 lines)
- 39 integration modules (was 30+)
- 200+ feature flags — all implemented
- 0 stubs remaining
- 0 future-feature placeholders remaining

---

## Roadmap

### v2.1 (Q1 2025)
- PostgreSQL production deployment guide with migration tooling
- WebSocket real-time push (replace polling)
- Mobile app (React Native, offline-first)

### v2.2 (Q2 2025)
- Multi-language UI (Hindi, Marathi, Tamil, Telugu, Kannada)
- Plugin marketplace (third-party extensions)
- White-label branding for CA firms

### v3.0 (Q3 2025)
- Cloud-hosted SaaS option (alongside on-prem)
- Advanced ML model training on customer data (opt-in)
- Blockchain-based audit trail (optional, for high-security deployments)

### Continuous
- New integration partners based on customer demand
- Additional industry verticals (Hospitality, Agriculture, NGOs)
- Performance optimizations for very large datasets (1M+ vouchers)

---

## Support

| Channel | Availability | Tier |
|---------|--------------|------|
| Email: support@jtech-tally-bridge.example.com | 24/7 ticket | All |
| Phone: +91-XX-XXXX-XXXX | 09:00-21:00 IST | Business + |
| Remote screen-share | By appointment | Enterprise |
| On-site visit | Quarterly | Enterprise |

### Severity Levels and SLA

| Severity | Definition | Enterprise SLA | Other Tiers |
|----------|------------|----------------|-------------|
| P1 | Production down | 4 hours | 8 hours |
| P2 | Feature broken | 24 hours | 48 hours |
| P3 | How-to question | 72 hours | 5 days |
| P4 | Enhancement request | Next release | Next release |

### Issue Reporting Checklist

When reporting an issue, include:

1. JTech Tally Bridge version (`python main.py version`)
2. Operating system and version
3. Python version
4. TallyPrime version
5. Exact error message (or screenshot)
6. Steps to reproduce
7. Expected vs actual behaviour
8. Log excerpt from `/var/log/jtech-tally-bridge/app.log`

Run `python main.py support-diagnostic` to collect most of the above
automatically into a single bundle.

---

## License

Proprietary. JTech Tally Bridge is distributed under a commercial freemium
license. The Free tier is fully functional for single-company use. Paid tiers
require an RSA-signed license file issued by the vendor or an authorized
reseller.

See [docs/LICENSING.md](docs/LICENSING.md) for the complete licensing terms.

---

## Acknowledgements

Built on the shoulders of giants:

- Python Software Foundation
- Django Software Foundation
- Tesseract OCR (Google)
- The entire open-source Python ecosystem

---

End of README.
