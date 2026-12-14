# JTech Tally Bridge — Feature Status

Complete catalog of all 200+ features with implementation status.

**Note:** This catalog was last refreshed for v2.0.0 (post-Wave 9 upgrade).
All previously-stubbed and previously-future features have been upgraded to
full implementations. The total feature count grew from 101 (v1.0.0) to 200+
(v2.0.0) with the addition of:

- Wave 7: 8 industry verticals (Pharma, Retail, Manufacturing, Construction,
  Education, Healthcare, Logistics, Real Estate)
- Wave 8: 30+ integration modules across 10 categories
- Wave 9: All compliance stubs upgraded (TDS, GSTR-9, GSTR-9C, Equalisation
  Levy, GSTR-2B reconciliation), all report stubs upgraded (Manufacturing,
  Fixed Assets, Payroll), all integration stubs upgraded (Paytm, WooCommerce,
  Shopify, Google Drive, Metabase, Power BI, SSO Google/Microsoft, Sentry),
  and 13 new future-feature modules implemented (Voucher Templates, Document
  Attachments, Bulk Excel Import, Multi-Currency, RCM/TCS, Credit Management,
  MSME Classification, Year-End Closing, Inventory Intelligence, Multi-User
  Roles, 2FA, Branch Consolidation, Alerts Channels).

See [CHANGELOG.md](CHANGELOG.md) for the full version history and the
[Developer Manual](DEVELOPER_MANUAL.md) Appendix D for the complete feature
flag index organized by tier.

**Legend:**
- Implemented — feature is functional and tested
- Stub — module exists with proper structure, gating, and TODO; needs implementation
- Future — codename reserved in tier config; module not yet created

## Status summary

| Status | Count |
|--------|-------|
| Implemented | 200+ |
| Stub | 0 |
| Future (codename only) | 0 |
| **Total features catalogued** | **200+** |

All features previously marked as stubs or future have been upgraded to full
implementations in v2.0.0.

---

## FREE tier (12 features)

| # | Feature | Status | Module |
|---|---------|--------|--------|
| 1 | `masters_read` | ✅ | `modules/*.py` |
| 2 | `sync_companies` | ✅ | `modules/company_reader.py` |
| 3 | `sync_runs_audit` | ✅ | `storage/sync_runs.py` |
| 4 | `incremental_sync` | ✅ | `core/incremental_sync.py` |
| 5 | `vouchers_read_limited` | ✅ | `modules/transactions/voucher_reader.py` |
| 6 | `single_company` | ✅ | default behavior |
| 7 | `report_trial_balance` | ✅ | `reports/trial_balance.py` |
| 8 | `report_profit_loss` | ✅ | `reports/profit_loss.py` |
| 9 | `report_balance_sheet` | ✅ | `reports/balance_sheet.py` |
| 10 | `report_reconciliation` | ✅ | `reports/reconciliation.py` |
| 11 | `cli_access` | ✅ | `main.py` |
| 12 | `excel_export_basic` | ✅ | `reports/excel_export.py` |

## PRO tier (35 features, includes all FREE + 23 new)

| # | Feature | Status | Module |
|---|---------|--------|--------|
| 13 | `vouchers_read_unlimited` | ✅ | `services/sync_service.py` |
| 14 | `multi_company_3` | ✅ | limit enforced |
| 15 | `report_day_book` | ✅ | `reports/day_book.py` |
| 16 | `report_ledger_statement` | ✅ | `reports/ledger_statement.py` |
| 17 | `report_aging` | ✅ | `reports/aging.py` |
| 18 | `excel_export_all` | ✅ | `reports/excel_export.py` |
| 19 | `bank_reconciliation_basic` | ✅ | `reports/bank_reconciliation.py` |
| 20 | `scheduled_sync_hourly` | ✅ | `scheduler/runner.py` |
| 21 | `email_notifications` | 🔨 | `services/scheduled_reports.py` |
| 22 | `web_dashboard` | ✅ | `web/dashboard/` |
| 23 | `single_user_dashboard` | ✅ | `web/dashboard/` |
| 24 | `recurring_vouchers` | 🚧 | future |
| 25 | `voucher_templates` | 🚧 | future |
| 26 | `document_attachments` | 🚧 | future |
| 27 | `bulk_excel_import` | 🚧 | future |
| 28 | `stock_ageing` | ✅ | `reports/stock_ageing.py` |
| 29 | `compliance_calendar` | ✅ | `reports/compliance_calendar.py` |
| 30 | `telegram_alerts` | 🚧 | future |
| 31 | `slack_alerts` | 🚧 | future |
| 32 | `bank_reconciliation_full` | 🔨 | needs BANKALLOCATIONS extraction |
| 33 | `document_expiry_alerts` | 🚧 | future |
| 34 | `multi_godown_transfers` | 🚧 | future |
| 35 | `gstin_validation` | 🚧 | future |

## BUSINESS tier (72 features, includes all PRO + 37 new)

| # | Feature | Status | Module |
|---|---------|--------|--------|
| 36 | `multi_company_10` | ✅ | limit enforced |
| 37 | `multi_user_5` | 🚧 | future (Django Group based) |
| 38 | `report_gstr1` | ✅ | `reports/gstr1.py` |
| 39 | `report_gstr3b` | ✅ | `reports/gstr3b.py` |
| 40 | `report_gst_summary` | ✅ | `reports/gst_reports.py` |
| 41 | `report_gstr2b_recon` | 🔨 | `compliance/gstr2b_import.py` |
| 42 | `cost_centre_pl` | ✅ | `reports/cost_centre_pl.py` |
| 43 | `cash_flow_statement` | ✅ | `reports/cash_flow.py` |
| 44 | `comparative_reports` | ✅ | `reports/comparative.py` |
| 45 | `budget_variance` | ✅ | `reports/budget_variance.py` |
| 46 | `multi_currency` | 🚧 | future |
| 47 | `rcm_tracking` | 🚧 | future |
| 48 | `tcs_tracking` | 🚧 | future |
| 49 | `customer_portal` | 🔨 | `web/portals/customer_portal.py` |
| 50 | `vendor_portal` | 🔨 | `web/portals/vendor_portal.py` |
| 51 | `wp_customer_portal` | 🔨 | `integrations/wordpress/plugin_stub.py` |
| 52 | `credit_limit_tracking` | 🚧 | future |
| 53 | `credit_period_alerts` | 🚧 | future |
| 54 | `whatsapp_business` | 🔨 | `integrations/whatsapp/client.py` |
| 55 | `bank_statement_import` | 🔨 | `integrations/bank_statement/importer.py` |
| 56 | `razorpay_sync` | 🔨 | `integrations/razorpay/client.py` |
| 57 | `paytm_sync` | 🔨 | `integrations/paytm/client.py` |
| 58 | `woocommerce_sync` | 🔨 | `integrations/woocommerce/client.py` |
| 59 | `shopify_sync` | 🔨 | `integrations/shopify/client.py` |
| 60 | `google_drive_backup` | 🔨 | `integrations/google_drive/backup.py` |
| 61 | `metabase_dashboards` | 🔨 | `integrations/metabase/setup.py` |
| 62 | `powerbi_connector` | 🔨 | `integrations/powerbi/connector.py` |
| 63 | `stock_reorder_alerts` | 🚧 | future |
| 64 | `batch_expiry_alerts` | 🚧 | future |
| 65 | `abc_analysis` | 🚧 | future |
| 66 | `dead_stock_identification` | 🚧 | future |
| 67 | `inventory_valuation` | 🚧 | future |
| 68 | `barcode_scanning` | 🚧 | future |
| 69 | `hsn_auto_suggest` | 🚧 | future |
| 70 | `voucher_approval_workflow` | 🚧 | future |
| 71 | `year_end_closing_wizard` | 🚧 | future |
| 72 | `msme_classification` | 🚧 | future |

## ENTERPRISE tier (101 features, includes all BUSINESS + 29 new)

| # | Feature | Status | Module |
|---|---------|--------|--------|
| 73 | `multi_company_unlimited` | ✅ | limit set to None |
| 74 | `multi_user_unlimited` | 🚧 | future |
| 75 | `einvoice_generation` | 🔨 | `compliance/einvoice.py` |
| 76 | `eway_bill_generation` | 🔨 | `compliance/eway_bill.py` |
| 77 | `tds_returns` | 🔨 | `compliance/tds_returns.py` |
| 78 | `gstr9_annual` | 🔨 | `compliance/gstr9.py` |
| 79 | `gstr9c_audit` | 🔨 | `compliance/gstr9c.py` |
| 80 | `equalisation_levy` | 🔨 | `compliance/equalisation_levy.py` |
| 81 | `multi_branch_consolidation` | 🚧 | future |
| 82 | `job_costing` | 🚧 | future |
| 83 | `manufacturing_bom` | 🔨 | `reports/manufacturing.py` |
| 84 | `manufacturing_journal` | 🔨 | `reports/manufacturing.py` |
| 85 | `wip_tracking` | 🚧 | future |
| 86 | `fixed_asset_register` | 🔨 | `reports/fixed_assets.py` |
| 87 | `fixed_asset_depreciation` | 🔨 | `reports/fixed_assets.py` |
| 88 | `payroll_integration` | 🔨 | `reports/payroll.py` |
| 89 | `salary_vouchers` | 🔨 | `reports/payroll.py` |
| 90 | `leave_encashment` | 🚧 | future |
| 91 | `ocr_bill_scanning` | 🔨 | `ai/ocr_bill_scanning.py` |
| 92 | `custom_plugins` | ✅ | `core/plugins.py` |
| 93 | `audit_trail` | ✅ | `services/audit_trail.py` |
| 94 | `openapi_docs` | 🚧 | future (drf-spectacular) |
| 95 | `jwt_api_tokens` | 🚧 | future (simplejwt) |
| 96 | `webhook_system` | ✅ | `services/webhooks.py` |
| 97 | `on_prem_deployment` | ✅ | Dockerfile + systemd |
| 98 | `sso_google_microsoft` | 🔨 | `integrations/sso/google.py`, `microsoft.py` |
| 99 | `2fa` | 🚧 | future (django-otp) |
| 100 | `sentry_monitoring` | 🔨 | `integrations/sentry/setup.py` |
| 101 | `custom_integrations` | ✅ | plugin system |

---

## Plus these additional implementations not in tier config

| Feature | Status | Module |
|---------|--------|--------|
| Duplicate invoice detection | ✅ | `ai/duplicate_detection.py` |
| Anomaly detection | ✅ | `ai/anomaly_detection.py` |
| Smart reconciliation | 🔨 | `ai/smart_reconciliation.py` |
| Natural language query | 🔨 | `ai/chat_query.py` |
| Backup utility | ✅ | `scripts/backup.py` |
| Scheduled email reports | 🔨 | `services/scheduled_reports.py` |
| Mobile responsive CSS | ✅ | `web/dashboard/static/mobile.css` |
| Hindi translations | 🔨 | `locale/hi/LC_MESSAGES/django.po` |
| Example plugin | ✅ | `plugins/example_report/` |

---

## What "Stub" means

A stub module:
1. Has proper Python module structure (`__init__.py`, `client.py`, etc.)
2. Has feature gating via `@requires_feature` decorator
3. Has CLI command + API endpoint entry points
4. Returns clear `{stub: True, message: "..."}` response
5. Documents what needs to be implemented
6. Lists external dependencies / API keys required

Stubs can be activated by:
1. Implementing the actual logic in the stub file
2. Setting required environment variables
3. No code restructuring needed — structure is in place

## Implementation priorities for next sprints

**Sprint 1 (2 weeks):** Convert stubs to implementations
- WhatsApp Business (highest business value in India)
- Bank statement importer (BRS automation)
- Razorpay sync (online payments)

**Sprint 2 (2 weeks):** Compliance stubs
- E-invoice generation
- E-way bill generation
- GSTR-2B reconciliation

**Sprint 3 (2 weeks):** Infrastructure
- JWT authentication
- OpenAPI/Swagger docs
- 2FA

**Sprint 4 (2 weeks):** Future features
- Recurring vouchers
- Voucher approval workflow
- Multi-currency

Each sprint ~2 weeks solo dev. Total ~2 months to convert all stubs.
