# JTech Tally Bridge - API Reference

**Version:** 2.0.0
**Status:** Production
**Base URL:** `https://yourdomain.com/api/`
**Specification format:** REST + JSON
**OpenAPI Schema:** `/api/schema/`
**Interactive Docs:** `/api/docs/` (Swagger UI), `/api/redoc/` (ReDoc)
**Audience:** CA firms, finance teams, integration partners, and plugin developers.

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Authentication](#2-authentication)
3. [License Management](#3-license-management)
4. [Companies](#4-companies)
5. [Sync Operations](#5-sync-operations)
6. [Masters](#6-masters)
7. [Vouchers](#7-vouchers)
8. [Reports](#8-reports)
9. [Tier A Reports](#9-tier-a-reports)
10. [Tier B Reports](#10-tier-b-reports)
11. [Cheque and Barcode](#11-cheque-and-barcode)
12. [GSTIN and HSN](#12-gstin-and-hsn)
13. [Excel Exports](#13-excel-exports)
14. [Admin Operations](#14-admin-operations)
15. [Integrations - E-commerce and POS](#15-integrations---e-commerce-and-pos)
16. [AI Endpoints](#16-ai-endpoints)
17. [Connection Profiles](#17-connection-profiles)
18. [Customer Portal](#18-customer-portal)
19. [Real-Time](#19-real-time)
20. [Notifications](#20-notifications)
21. [WhatsApp Bot](#21-whatsapp-bot)
22. [Industry Verticals](#22-industry-verticals)
23. [Integration Ecosystem](#23-integration-ecosystem)
24. [Batch Scan](#24-batch-scan)
25. [Error Handling](#25-error-handling)
26. [Pagination](#26-pagination)
27. [Filtering and Sorting](#27-filtering-and-sorting)
28. [SDK and Client Libraries](#28-sdk-and-client-libraries)
29. [Postman Collection](#29-postman-collection)
30. [Appendix](#30-appendix)

---

## 1. Introduction

JTech Tally Bridge exposes a Django REST Framework API over the TallyPrime accounting system. The API is JSON-based, versioned through the application release, and provides 101 endpoints spanning authentication, license management, sync operations, master and voucher data, accounting reports, GST compliance, AI analysis, industry verticals, and an integration ecosystem.

### Base URL

All endpoints are relative to the base URL:

```
https://yourdomain.com/api/
```

### Authentication Methods

| Method              | Header                                                  | Use Case                                  |
|---------------------|---------------------------------------------------------|-------------------------------------------|
| JWT Bearer          | `Authorization: Bearer <access_token>`                  | Programmatic API clients, mobile apps     |
| Session Cookie      | `sessionid` cookie set by `/api/auth/login/`            | Browser dashboard and Postman cookie jar  |

JWT is the recommended authentication for third-party integrations. Session authentication is retained for the in-browser dashboard so that CSRF semantics and the existing SSO flows continue to work without changes.

### Rate Limiting

Throttle classes are configured globally in `web/settings.py`. The following tiers apply:

| Tier              | Throttle Bucket     | Limit           |
|-------------------|----------------------|-----------------|
| Free / Anonymous  | `anon`               | 60 per hour     |
| Pro / Business    | `user`               | 1,000 per hour  |
| Enterprise        | `enterprise`         | 10,000 per hour |

When a rate limit is exceeded, the API responds with HTTP `429 Too Many Requests` and a `Retry-After` header containing the number of seconds until the next permitted request.

### OpenAPI and Swagger

The full machine-readable schema is published by drf-spectacular:

- **Schema (YAML):** `GET /api/schema/`
- **Swagger UI:** `GET /api/docs/`
- **ReDoc:** `GET /api/redoc/`

Use the schema URL to generate client bindings in any OpenAPI-supported tool, including Postman, Insomnia, openapi-generator, and swagger-codegen.

### Postman Collection

A maintained Postman collection is bundled with each release:

```
/static/postman/jtech-tally-bridge.postman_collection.json
```

Import steps are documented in Section 29.

---

## 2. Authentication

### 2.1 Token Endpoints

| Method | Path                          | Description                                   |
|--------|-------------------------------|-----------------------------------------------|
| POST   | `/api/auth/token/`            | Obtain JWT access and refresh tokens          |
| POST   | `/api/auth/token/refresh/`    | Exchange a refresh token for a new access token |
| POST   | `/api/auth/token/verify/`     | Verify that a token is valid                  |
| POST   | `/api/auth/login/`            | Session login (browser dashboard)             |
| POST   | `/api/auth/logout/`           | Session logout                                |

### 2.2 Obtain JWT Tokens

```bash
curl -X POST https://yourdomain.com/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "ca.firm", "password": "S3cret!Pass"}'
```

```json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

### 2.3 Refresh an Access Token

```bash
curl -X POST https://yourdomain.com/api/auth/token/refresh/ \
  -H "Content-Type: application/json" \
  -d '{"refresh": "<refresh_token>"}'
```

### 2.4 Verify a Token

```bash
curl -X POST https://yourdomain.com/api/auth/token/verify/ \
  -H "Content-Type: application/json" \
  -d '{"token": "<access_or_refresh_token>"}'
```

A successful verification returns HTTP 200 with an empty body. An invalid or expired token returns HTTP 401.

### 2.5 Token Lifetimes

| Token   | Lifetime    | Algorithm | Notes                                            |
|---------|-------------|-----------|--------------------------------------------------|
| Access  | 60 minutes  | HS256     | Short-lived, refresh frequently                  |
| Refresh | 7 days      | HS256     | Rotated on each refresh and blacklisted on logout|

Refresh-token rotation and blacklisting after logout are enabled in `SIMPLE_JWT` configuration, ensuring a leaked refresh token cannot be reused after the legitimate client rotates it.

### 2.6 Using an Access Token

All authenticated endpoints require the `Authorization` header:

```
Authorization: Bearer <access_token>
```

```bash
curl https://yourdomain.com/api/vouchers/ \
  -H "Authorization: Bearer <access_token>"
```

---

## 3. License Management

The license subsystem gates every feature beyond the free tier. Endpoints below let integrators inspect, activate, and deactivate licenses programmatically.

| Method | Path                       | Description                                       |
|--------|----------------------------|---------------------------------------------------|
| GET    | `/api/license/info/`       | Return current tier, features, limits, expiry      |
| POST   | `/api/license/activate/`   | Activate a license file (multipart upload or path) |
| POST   | `/api/license/start-trial/`| Start a 14-day Pro trial                          |
| POST   | `/api/license/deactivate/` | Deactivate the current license                    |

### 3.1 License Info

```bash
curl https://yourdomain.com/api/license/info/ \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "tier": "business",
  "is_free_tier": false,
  "is_paid_tier": true,
  "is_trial": false,
  "features": ["report_gstr1", "report_gstr3b", "cheque_printing", "..."],
  "limits": {
    "max_companies": 10,
    "max_users": 5,
    "voucher_history_days": null,
    "max_sync_runs_per_day": null
  },
  "license": {
    "license_id": "LIC-2025-000117",
    "customer_name": "M/s Apex Traders",
    "customer_email": "accounts@apex.in",
    "tier": "business",
    "issued_at": "2025-04-01T05:30:00+00:00",
    "expiry": "2026-03-31T23:59:59+00:00",
    "days_until_expiry": 184,
    "is_in_grace_period": false,
    "max_companies": 10,
    "max_users": 5,
    "features": ["..."]
  }
}
```

### 3.2 Activate a License File

```bash
curl -X POST https://yourdomain.com/api/license/activate/ \
  -H "Authorization: Bearer <access_token>" \
  -F "file=@/path/to/license.lic"
```

The server accepts either `file` (multipart upload) or `path` (a server-local path the bridge process can read).

---

## 4. Companies

| Method | Path                                | Description                                    |
|--------|-------------------------------------|------------------------------------------------|
| GET    | `/api/companies/`                   | List synced companies                          |
| POST   | `/api/companies/`                   | Re-sync company list from Tally                |
| POST   | `/api/companies/<id>/select/`       | Set active company for subsequent operations   |
| GET    | `/api/companies/current/`           | Return currently selected company              |

```bash
curl -X POST https://yourdomain.com/api/companies/3/select/ \
  -H "Authorization: Bearer <access_token>"
```

Selecting a company stores the active context in the registry and routes all subsequent master, voucher, and report calls through that company.

---

## 5. Sync Operations

| Method | Path                  | Description                                            |
|--------|-----------------------|--------------------------------------------------------|
| GET    | `/api/sync/freshness/`| Per-data-type last sync timestamp and freshness state  |
| GET    | `/api/sync/history/`  | Recent sync runs (accepts `?limit=`)                   |
| POST   | `/api/sync/masters/`  | Trigger parallel master sync                            |
| POST   | `/api/sync/vouchers/` | Trigger voucher sync (incremental by default)          |

### 5.1 Trigger Voucher Sync

```bash
curl -X POST https://yourdomain.com/api/sync/vouchers/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"from": "2025-04-01", "to": "2025-04-30", "type": "Sales"}'
```

The `type` parameter restricts the sync to a specific voucher type (such as `Sales`, `Purchase`, `Receipt`, `Payment`, `Contra`, `Journal`). When omitted, all voucher types are synced.

---

## 6. Masters

All master endpoints require an active company to be selected via `/api/companies/<id>/select/`.

| Method | Path                 | Description                                       |
|--------|----------------------|---------------------------------------------------|
| GET    | `/api/masters/`      | Aggregate summary of all masters for the company  |
| GET    | `/api/ledgers/`      | List ledgers                                      |
| GET    | `/api/groups/`       | List groups                                       |
| GET    | `/api/voucher-types/`| List voucher types                                |
| GET    | `/api/stock-items/`  | List stock items                                  |

The `/api/masters/` endpoint additionally returns stock groups, units, cost centres, cost categories, and godowns in a single response, which is convenient for bootstrapping dropdowns and selection UIs.

---

## 7. Vouchers

| Method | Path                  | Description                                                         |
|--------|-----------------------|---------------------------------------------------------------------|
| GET    | `/api/vouchers/`      | List vouchers for the active company (supports filtering)           |
| POST   | `/api/vouchers/`      | Create a voucher in Tally (requires `tally_writeback` feature)      |
| DELETE | `/api/vouchers/<id>/` | Cancel an existing voucher                                          |

### 7.1 List Vouchers

```bash
curl "https://yourdomain.com/api/vouchers/?from=2025-04-01&to=2025-04-30&type=Sales" \
  -H "Authorization: Bearer <access_token>"
```

Supported query parameters:

| Parameter | Description                                       |
|-----------|---------------------------------------------------|
| `from`    | Start date (YYYY-MM-DD)                            |
| `to`      | End date (YYYY-MM-DD)                              |
| `type`    | Voucher type (Sales, Purchase, Receipt, Payment, etc.) |
| `party`   | Filter by party ledger name                        |

On the Free tier, voucher reads are limited to the last 90 days. Pro and above have unlimited history.

---

## 8. Reports

The reports module exposes both free-tier and paid-tier accounting reports. Each endpoint accepts date parameters as query strings and returns structured JSON.

| Method | Path                                          | Description                                  | Minimum Tier |
|--------|-----------------------------------------------|----------------------------------------------|--------------|
| GET    | `/api/reports/trial-balance/`                 | Trial balance (`from`, `to`)                 | Free         |
| GET    | `/api/reports/profit-loss/`                   | Profit and loss statement (`from`, `to`)     | Free         |
| GET    | `/api/reports/balance-sheet/`                 | Balance sheet (`as_on`)                      | Free         |
| GET    | `/api/reports/day-book/`                      | Day book (`from`, `to`, both required)       | Trial / Pro  |
| GET    | `/api/reports/ledger-statement/<ledger>/`     | Ledger statement (`from`, `to`)              | Trial / Pro  |
| GET    | `/api/reports/gst-summary/`                   | GST summary (`from`, `to`)                   | Business     |
| GET    | `/api/reports/gstr1/`                         | GSTR-1 report (`from`, `to`)                 | Business     |
| GET    | `/api/reports/gstr3b/`                        | GSTR-3B report (`from`, `to`)                | Business     |
| GET    | `/api/reports/aging/`                         | Receivable/payable aging (`as_on`, `party_type`) | Trial / Pro |
| GET    | `/api/reports/bank-reconciliation/`           | Bank reconciliation summary (`as_on`)        | Trial / Pro  |
| GET    | `/api/reports/reconcile/`                     | Reconciliation diagnostic                     | Free         |

### 8.1 Trial Balance Example

```bash
curl "https://yourdomain.com/api/reports/trial-balance/?from=2025-04-01&to=2025-04-30" \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "as_on": "2025-04-30",
  "from": "2025-04-01",
  "to": "2025-04-30",
  "rows": [
    {"ledger": "Cash in Hand",      "debit": 250000.00, "credit": 0.00},
    {"ledger": "Sales Account",     "debit": 0.00,      "credit": 1850000.00},
    {"ledger": "Purchase Account",  "debit": 1100000.00,"credit": 0.00}
  ],
  "totals": {"debit": 1350000.00, "credit": 1850000.00}
}
```

### 8.2 Feature Not Licensed Response

When a paid report is requested on an insufficient tier, the API returns HTTP 403 with a structured payload:

```json
{
  "detail": "Feature 'GSTR-1 report' requires Business tier",
  "feature": "report_gstr1",
  "required_tier": "business",
  "current_tier": "free",
  "upgrade_url": "/license/"
}
```

---

## 9. Tier A Reports

These reports close the gap between TallyPrime and Tally add-ons. Each is gated by the corresponding feature flag.

| Method | Path                                          | Description                                  | Minimum Tier |
|--------|-----------------------------------------------|----------------------------------------------|--------------|
| GET    | `/api/reports/stock-ageing/`                  | Stock ageing analysis (`as_on`)              | Pro          |
| GET    | `/api/reports/compliance-calendar/`           | Statutory compliance calendar (`days_ahead`) | Pro          |
| GET    | `/api/reports/ratio-analysis/`                | Financial ratios (`as_on`)                   | Pro          |
| GET    | `/api/reports/mis-dashboard/`                 | KPI dashboard (`as_on`)                      | Pro          |
| GET    | `/api/reports/purchase-analysis/`             | Full-year purchase analysis (`fy`, `supplier`, `item`) | Pro |
| GET    | `/api/reports/price-list/`                    | Item price list (`category`, `include_gst`)  | Pro          |
| GET    | `/api/reports/godown-transfers/`              | Stock transfer report (`from`, `to`)         | Pro          |
| GET    | `/api/reports/godown-stock/`                  | Godown-wise stock summary (`as_on`)          | Pro          |
| GET    | `/api/reports/branch-pl/`                     | Branch-wise profit and loss (`branch`, `from`, `to`) | Pro |
| GET    | `/api/reports/branch-dashboard/`              | Branch performance dashboard (`from`, `to`)  | Pro          |
| GET    | `/api/reports/financial-statements/`          | ICAI / Schedule III statements (`type`, `from`, `to`) | Pro |

### 9.1 Ratio Analysis Example

```bash
curl "https://yourdomain.com/api/reports/ratio-analysis/?as_on=2025-04-30" \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "as_on": "2025-04-30",
  "current_ratio": 1.85,
  "quick_ratio": 1.32,
  "debt_equity_ratio": 0.42,
  "inventory_turnover": 6.4,
  "net_profit_margin_pct": 11.2,
  "return_on_capital_employed_pct": 14.7
}
```

---

## 10. Tier B Reports

| Method | Path                                          | Description                                    | Minimum Tier |
|--------|-----------------------------------------------|------------------------------------------------|--------------|
| GET    | `/api/reports/batch-tracking/`                | Batch and expiry tracking                      | Pro          |
| GET    | `/api/reports/batch-expiry-alerts/`           | Batches expiring soon (`days`)                 | Pro          |
| GET    | `/api/reports/pharma-batches/`                | Pharma batch report (mfg, exp, MRP)            | Pro          |
| GET    | `/api/reports/neft-rtgs/`                     | NEFT/RTGS extraction (`from`, `to`)            | Pro          |
| GET    | `/api/reports/bill-wise-outstanding/`         | Bill-by-bill outstanding (`party_type`, `as_on`) | Pro        |
| GET    | `/api/reports/construction-projects/`         | Construction project report (`project`, `as_on`) | Business   |

---

## 11. Cheque and Barcode

| Method | Path                  | Description                                                |
|--------|-----------------------|------------------------------------------------------------|
| GET    | `/api/cheque/banks/`  | List supported bank cheque layouts                          |
| POST   | `/api/cheque/print/`  | Generate cheque PDF for a Payment voucher (`voucher_id`, `bank`) |
| GET    | `/api/barcodes/`      | Generate barcodes PDF or single PNG (`single`, `type`)     |
| POST   | `/api/barcodes/`      | Generate barcodes PDF or single PNG (same parameters)      |

### 11.1 Print a Cheque

```bash
curl -X POST https://yourdomain.com/api/cheque/print/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"voucher_id": 1842, "bank": "hdfc"}'
```

```json
{
  "generated": true,
  "voucher_id": 1842,
  "bank": "hdfc",
  "file": "/var/lib/jtech/cheques/cheque_1842.pdf"
}
```

Both cheque printing and barcode generation require the `cheque_printing` and `barcode_printing` features respectively, which are Pro-tier or above.

---

## 12. GSTIN and HSN

| Method | Path                   | Description                                                  |
|--------|------------------------|--------------------------------------------------------------|
| POST   | `/api/validate-gstin/` | Validate one or many GSTINs (`gstin` or `gstins` array)       |
| GET    | `/api/hsn-suggest/`    | Suggest HSN for an item (`item`) or list missing-HSN items    |

### 12.1 Validate GSTIN

```bash
curl -X POST https://yourdomain.com/api/validate-gstin/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"gstins": ["27ABCDE1234F1Z5", "29XYZAB4567C1Z2"]}'
```

```json
{
  "results": [
    {
      "gstin": "27ABCDE1234F1Z5",
      "valid": true,
      "state_code": "27",
      "state_name": "Maharashtra",
      "pan": "ABCDE1234F",
      "entity_type": "Regular",
      "errors": []
    }
  ]
}
```

---

## 13. Excel Exports

| Method | Path                          | Description                                                              |
|--------|-------------------------------|--------------------------------------------------------------------------|
| GET    | `/api/export/<report_type>/`  | Stream an `.xlsx` file for the given report type with the supplied query parameters |

Supported `<report_type>` values include: `trial-balance`, `profit-loss`, `balance-sheet`, `day-book`, `ledger-statement`, `gst-summary`, `gstr1`, `gstr3b`, `aging`, `bank-reconciliation`, `stock-ageing`, `ratio-analysis`, `mis-dashboard`, `price-list`, and other report types available in the active tier.

```bash
curl -L "https://yourdomain.com/api/export/trial-balance/?from=2025-04-01&to=2025-04-30" \
  -H "Authorization: Bearer <access_token>" \
  -o trial_balance.xlsx
```

The response carries `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` and a `Content-Disposition: attachment; filename="trial-balance_YYYYMMDD_HHMMSS.xlsx"` header.

---

## 14. Admin Operations

Admin endpoints support voucher approval workflow, audit trail, role-based permissions, voucher locking, and construction project creation.

| Method | Path                                          | Description                                                            |
|--------|-----------------------------------------------|------------------------------------------------------------------------|
| GET/POST | `/api/admin/voucher-workflow/`              | Summary, pending approvals, or transition (`?action=pending\|summary`) |
| GET    | `/api/admin/edit-log/`                       | Field-level change history (`entity_type`, `field`, `limit`, `summary`)|
| GET/POST | `/api/admin/permissions/`                   | Permission matrix or grant a permission (`username`, `module`, `level`, `role`) |
| GET    | `/api/admin/audit-log/`                      | Audit entries (`action`, `entity_type`, `user`, `limit`, `summary`)   |
| POST   | `/api/admin/voucher-lock/`                   | Lock a voucher (`voucher_id`, `by`)                                    |
| POST   | `/api/admin/voucher-unlock/`                 | Unlock a voucher (`voucher_id`)                                        |
| GET    | `/api/admin/voucher-locked/`                 | List all locked vouchers                                                |
| GET/POST | `/api/admin/voucher-lock-period/`          | Lock all vouchers up to a date (`date_to`)                             |
| GET/POST | `/api/admin/payment-reminders/`            | Send multi-channel reminders (`channels`, `dry_run`, `credit_period`) |
| POST   | `/api/admin/construction-project-create/`    | Create a construction project (`name`, `customer`, `location`, `contract_value`) |

### 14.1 Transition a Voucher Through Workflow

```bash
curl -X POST https://yourdomain.com/api/admin/voucher-workflow/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"voucher_id": 1842, "action": "approve", "user": "ca@apex.in", "note": "Verified against PO 118"}'
```

Supported `action` values are: `submit`, `approve`, `reject`, `post`, `reset-to-draft`.

---

## 15. Integrations - E-commerce and POS

| Method | Path                              | Description                                                       |
|--------|-----------------------------------|-------------------------------------------------------------------|
| GET    | `/api/integrations/amazon/`       | List supported Amazon marketplaces                                |
| POST   | `/api/integrations/amazon/`       | Sync Amazon seller orders (`marketplace`, default `IN`)           |
| GET    | `/api/integrations/pos/`          | List supported POS providers                                      |
| POST   | `/api/integrations/pos/`          | Sync daily POS sales (`date`, `provider`)                         |
| GET    | `/api/integrations/status/`       | Configuration status for WhatsApp, Razorpay, Amazon, POS, e-invoice, e-way bill |

---

## 16. AI Endpoints

AI endpoints run machine-learning heuristics against the synced data to surface duplicates, anomalies, fraud signals, and natural-language query results.

| Method | Path                          | Description                                                            |
|--------|-------------------------------|------------------------------------------------------------------------|
| GET    | `/api/ai/detect-duplicates/`  | Detect suspected duplicate vouchers                                     |
| GET    | `/api/ai/detect-anomalies/`   | Detect anomalous voucher amounts (`z_threshold`, default 3.0)           |
| GET    | `/api/ai/chat/`               | Natural-language query (`?question=show+sales+last+month`)             |
| GET    | `/api/ai/cashflow/`           | Predictive cash flow (`days`, default 90)                               |
| GET    | `/api/ai/fraud/`              | Fraud detection signals                                                 |
| GET    | `/api/ai/categorize/`         | Auto-categorize uncategorized expenses                                  |
| GET    | `/api/ai/vendor-predict/`     | Vendor payment timing prediction                                        |
| GET    | `/api/ai/budget/`             | Budget recommendations (`fy`)                                           |
| GET    | `/api/ai/queries/`            | List supported AI chat queries                                          |

### 16.1 Natural-Language Chat Query

```bash
curl "https://yourdomain.com/api/ai/chat/?question=show%20sales%20last%20month" \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "question": "show sales last month",
  "interpreted_as": "sales_total_for_previous_month",
  "sql": "SELECT SUM(amount) FROM vouchers WHERE type='Sales' AND date >= '2025-03-01' AND date <= '2025-03-31'",
  "result": [
    {"period": "2025-03", "total_sales": 1845000.00}
  ],
  "executed_at": "2025-04-30T11:22:33+00:00"
}
```

The AI chat endpoint is currently open for demo purposes; in production deployments it inherits the standard `IsAuthenticated` permission.

---

## 17. Connection Profiles

Connection profiles allow multiple TallyPrime instances to be registered and switched at runtime.

| Method   | Path                          | Description                                            |
|----------|-------------------------------|--------------------------------------------------------|
| GET      | `/api/profiles/`              | List all saved connection profiles                     |
| POST     | `/api/profiles/`              | Create or update a profile (`name`, `host`, `port`, `active`) |
| DELETE   | `/api/profiles/<name>/`       | Delete a profile by name                               |
| GET      | `/api/profiles/active/`       | Return the currently active profile                    |

```bash
curl -X POST https://yourdomain.com/api/profiles/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"name": "factory-tally", "host": "10.20.30.40", "port": 9000, "active": true}'
```

Setting `active: true` atomically deactivates any previously active profile.

---

## 18. Customer Portal

Customer-facing read-only endpoints suitable for embedding in a customer portal or vendor-facing app.

| Method | Path                          | Description                                          |
|--------|-------------------------------|------------------------------------------------------|
| GET    | `/api/portal/customers/`      | List all Sundry Debtors for a company (`company_id`) |
| GET    | `/api/portal/statement/`      | Customer statement (`company_id`, `customer`, `from`, `to`) |
| GET    | `/api/portal/outstanding/`    | Customer outstanding balance (`company_id`, `customer`) |

---

## 19. Real-Time

The bridge exposes a polling-based real-time surface suitable for 5-second dashboard refreshes.

| Method | Path                       | Description                                                          |
|--------|----------------------------|---------------------------------------------------------------------|
| GET    | `/api/realtime/status/`    | Live status snapshot (sync, alerts, vouchers)                       |
| GET    | `/api/realtime/events/`    | Events since the supplied cursor (`?since=<last_id>`)               |

```bash
curl "https://yourdomain.com/api/realtime/events/?since=evt_0421" \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "since": "evt_0421",
  "events": [
    {"id": "evt_0422", "type": "voucher.created",   "at": "2025-04-30T11:23:11+00:00", "voucher_id": 1843},
    {"id": "evt_0423", "type": "sync.completed",    "at": "2025-04-30T11:23:42+00:00", "duration_sec": 8.1}
  ]
}
```

WebSocket support is planned for v3.0 (see Appendix D).

---

## 20. Notifications

| Method | Path                                | Description                                            |
|--------|-------------------------------------|--------------------------------------------------------|
| GET    | `/api/notifications/`               | List dashboard notifications (`?unread=true`)           |
| POST   | `/api/notifications/<id>/read/`     | Mark a single notification as read                      |
| POST   | `/api/notifications/check/`         | Run notification checks (sync, overdue, stock, etc.)   |

---

## 21. WhatsApp Bot

| Method | Path                            | Description                                                            |
|--------|---------------------------------|------------------------------------------------------------------------|
| GET    | `/api/whatsapp/webhook/`        | Webhook verification for Meta (`hub.mode`, `hub.verify_token`, `hub.challenge`) |
| POST   | `/api/whatsapp/webhook/`        | Receive incoming WhatsApp messages from Meta or Twilio                 |

The GET verification handshake is unauthenticated so that Meta/Twilio can call it during setup. POST events are signed and verified server-side before dispatch to the message handler.

---

## 22. Industry Verticals

Industry vertical endpoints provide turnkey analytics and compliance for specific verticals. Each vertical exposes both a `GET` (default data) and `POST` (itemized payload) variant.

| Method | Path                              | Description                                                  | Minimum Tier |
|--------|-----------------------------------|--------------------------------------------------------------|--------------|
| GET    | `/api/industries/`                | List all available industry verticals with enabled state    | Free         |
| GET/POST | `/api/industries/pharma/`       | Pharma: batch tracking, MRP compliance (`items`)            | Enterprise   |
| GET/POST | `/api/industries/retail/`       | Retail: barcodes, reorder alerts, daily summary (`items`, `vouchers`) | Enterprise |
| GET/POST | `/api/industries/manufacturing/`| Manufacturing: BOM, WIP, machine-hour costing               | Enterprise   |
| GET/POST | `/api/industries/construction/` | Construction: BOQ, retention tracker (`project_id`, `boq_items`) | Enterprise |
| GET/POST | `/api/industries/healthcare/`   | Healthcare: patient billing, insurance claims (`visits`, `claims`) | Enterprise |
| GET/POST | `/api/industries/logistics/`    | Logistics: trips, freight, fuel (`trips`, `consignments`, `fuel_entries`) | Enterprise |
| GET/POST | `/api/industries/real-estate/`  | Real Estate: RERA, installments, TDS 194-IA (`projects`, `bookings`, `sale_value`) | Enterprise |

### 22.1 Manufacturing BOM Payload

```bash
curl -X POST https://yourdomain.com/api/industries/manufacturing/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "fg": "Widget-A",
    "components": [{"item": "Steel Rod", "qty": 2.5, "rate": 120}],
    "labour_cost": 80,
    "overhead_rate": 45,
    "machine_hours": 3
  }'
```

```json
{
  "bom": {
    "fg": "Widget-A",
    "material_cost": 300.0,
    "labour_cost": 80.0,
    "overhead_cost": 135.0,
    "total_cost": 515.0,
    "per_unit_cost": 515.0
  },
  "wip": {"open_wip": 0, "produced": 0, "closed_wip": 0},
  "machine_hours": {"total_hours": 3, "cost_per_hour": 45, "total_cost": 135.0}
}
```

---

## 23. Integration Ecosystem

A unified integration surface spanning e-commerce, CRM, communication, banking, payments, cloud storage, BI tools, government portals, HR/payroll, and shipping.

| Method   | Path                                                  | Description                                            |
|----------|-------------------------------------------------------|--------------------------------------------------------|
| GET      | `/api/integrations/all-status/`                       | Configuration status for all integration categories    |
| POST     | `/api/integrations/ecommerce/<platform>/sync/`        | Sync e-commerce orders to Tally (`write_to_tally`)     |
| POST     | `/api/integrations/crm/<platform>/sync/`              | Sync CRM contacts and deals to Tally                   |
| POST     | `/api/integrations/comm/<channel>/send/`              | Send an alert via the given channel                    |
| GET/POST | `/api/integrations/govt/<portal>/?action=<action>`    | Invoke a government portal action                       |

### 23.1 E-commerce Platforms

`<platform>` accepts: `flipkart`, `meesho`, `snapdeal`, `indiamart`, `tradeindia`.

### 23.2 CRM Platforms

`<platform>` accepts: `zoho_crm`, `salesforce`, `hubspot`, `pipedrive`.

### 23.3 Communication Channels

`<channel>` accepts: `telegram`, `ms_teams`, `slack`. Body parameters: `title`, `message`, `severity` (`info`, `warning`, `critical`).

### 23.4 Government Portals

| Portal         | Supported Actions                                  |
|----------------|----------------------------------------------------|
| `gst_portal`   | `filing_status`, `authenticate`                    |
| `it_portal`    | `verify_pan` (with `pan`), `itr_status`, `form_26as` |
| `mca_portal`   | `validate_cin` (with `cin`), `filings_due` (with `cin`) |
| `epfo`         | `authenticate`                                     |

```bash
curl "https://yourdomain.com/api/integrations/govt/it_portal/?action=verify_pan&pan=ABCDE1234F" \
  -H "Authorization: Bearer <access_token>"
```

```json
{
  "pan": "ABCDE1234F",
  "valid": true,
  "name": "APEX TRADERS PRIVATE LIMITED",
  "status": "Active",
  "pan_type": "Company"
}
```

---

## 24. Batch Scan

The batch scan endpoint ingests a folder or list of invoice files (PDF, PNG, JPG, TIFF, BMP), performs OCR extraction, and writes multiple vouchers into Tally in a single pass. This is the canonical end-to-end automation path for firms digitising paper purchase registers.

| Method | Path               | Description                                                                |
|--------|--------------------|----------------------------------------------------------------------------|
| POST   | `/api/scan/batch/` | Scan multiple invoice files and create multiple Tally vouchers             |

### 24.1 Request Body

| Field          | Type      | Required | Description                                                |
|----------------|-----------|----------|------------------------------------------------------------|
| `directory`    | string    | No       | Folder path to scan. Auto-selects PDF, PNG, JPG, TIFF, BMP.|
| `files`        | string[]  | No       | Explicit list of server-local file paths                  |
| `party`        | string    | No       | Override party ledger name for all vouchers in the batch  |
| `dry_run`      | boolean   | No       | If true, do not write to Tally (default false)            |
| `parallel`     | integer   | No       | Parallel workers (default 1)                              |
| `stop_on_error`| boolean   | No       | Halt on first failure (default false)                     |

One of `directory` or `files` must be supplied. If both are present, `files` takes precedence.

### 24.2 Sample Request

```bash
curl -X POST https://yourdomain.com/api/scan/batch/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "directory": "/data/april-invoices/",
    "party": "Apex Traders",
    "dry_run": false,
    "parallel": 4,
    "stop_on_error": false
  }'
```

### 24.3 Sample Response

```json
{
  "total_files": 12,
  "processed": 12,
  "successful": 11,
  "failed": 1,
  "total_invoice_value": 478250.50,
  "dry_run": false,
  "results": [
    {
      "file": "/data/april-invoices/INV_001.pdf",
      "extracted_data": {
        "invoice_no": "INV-001",
        "invoice_date": "2025-04-02",
        "party": "Apex Traders",
        "total_amount": 42500.00,
        "line_items": [
          {"item": "Steel Rod", "qty": 50, "rate": 850, "amount": 42500.00}
        ]
      },
      "tally_result": {"success": true, "voucher_id": 1903, "voucher_type": "Purchase"}
    },
    {
      "file": "/data/april-invoices/INV_012.pdf",
      "error": "OCR confidence below threshold (0.41)"
    }
  ]
}
```

If OCR libraries are not installed on the server, the endpoint responds with HTTP 503 and installation guidance.

---

## 25. Error Handling

### 25.1 Standard Error Format

All errors return a JSON object of the form:

```json
{"detail": "Human-readable message", "code": "machine_code"}
```

Additional fields are included where applicable (tier-upgrade context, validation errors, and so on).

### 25.2 HTTP Status Codes

| Code | Meaning               | Typical Cause                                                |
|------|-----------------------|--------------------------------------------------------------|
| 200  | OK                    | Successful GET, POST action                                   |
| 201  | Created               | Resource created (voucher, profile, construction project)     |
| 400  | Bad Request           | Missing or malformed parameter, validation failure             |
| 401  | Unauthorized          | Missing or invalid token                                       |
| 403  | Forbidden             | Feature not licensed, insufficient tier, permission denied     |
| 404  | Not Found             | Unknown resource or company id                                |
| 429  | Too Many Requests     | Rate limit exceeded                                            |
| 500  | Internal Server Error | Unexpected server exception                                    |
| 503  | Service Unavailable   | Health degraded or OCR backend missing                         |

### 25.3 Tier-Gated 403 Response

When a feature is requested below the required tier, the body carries the structured context required for upgrade UX:

```json
{
  "detail": "Feature 'Construction project accounting' requires Business tier",
  "feature": "construction_project_accounting",
  "required_tier": "business",
  "current_tier": "free"
}
```

### 25.4 Rate Limit 429 Response

```json
{"detail": "Rate limit exceeded. Try again in 47 seconds."}
```

The `Retry-After` header is set to the number of seconds remaining until the bucket refills.

---

## 26. Pagination

Endpoints returning collection-style payloads honour PageNumberPagination.

| Parameter   | Default | Maximum | Description                                  |
|-------------|---------|---------|----------------------------------------------|
| `page`      | 1       | -       | Page number (1-indexed)                       |
| `page_size` | 50      | 1000    | Items per page (configurable per tier)       |

Response shape for paginated endpoints:

```json
{
  "count": 1843,
  "next": "https://yourdomain.com/api/vouchers/?page=2&page_size=50",
  "previous": null,
  "results": ["..."]
}
```

Several master and voucher endpoints in this release return the legacy `{ "count": N, "vouchers": [...] }` shape; refer to individual response examples for the exact field name. Where the legacy shape is used, `page` and `page_size` still apply.

---

## 27. Filtering and Sorting

### Common Query Parameters

| Parameter    | Description                                                          |
|--------------|----------------------------------------------------------------------|
| `from`       | Inclusive start date in `YYYY-MM-DD` format                          |
| `to`         | Inclusive end date in `YYYY-MM-DD` format                            |
| `as_on`      | Point-in-time date for balance sheet, aging, ratios, and similar    |
| `type`       | Voucher type, ledger type, or entity type depending on endpoint      |
| `party`      | Party ledger name filter                                             |
| `search`     | Free-text keyword search where supported                             |
| `ordering`   | Sort field, prefixed with `-` for descending (e.g. `-date`)         |
| `limit`      | Non-paginated cap on returned records (used by `sync_history` and audit endpoints) |

### Example

```bash
curl "https://yourdomain.com/api/vouchers/?from=2025-04-01&to=2025-04-30&type=Sales&ordering=-date&page=1&page_size=100" \
  -H "Authorization: Bearer <access_token>"
```

---

## 28. SDK and Client Libraries

Client SDKs are planned for the next minor release. The intended distribution channels are:

### Python

```bash
pip install jtech-tally-bridge-client
```

```python
from jtech_tally_bridge import JTechClient

client = JTechClient(
    base_url="https://yourdomain.com",
    username="ca.firm",
    password="S3cret!Pass",
)
trial_balance = client.reports.trial_balance(from_date="2025-04-01", to_date="2025-04-30")
print(trial_balance["totals"])
```

### JavaScript / TypeScript

```bash
npm install @jtech/tally-bridge-client
```

```typescript
import { JTechClient } from "@jtech/tally-bridge-client";

const client = new JTechClient({
  baseUrl: "https://yourdomain.com",
  username: "ca.firm",
  password: "S3cret!Pass",
});

const tb = await client.reports.trialBalance({ from: "2025-04-01", to: "2025-04-30" });
console.log(tb.totals);
```

Until the SDKs ship, use any OpenAPI generator with `/api/schema/` to produce equivalent clients in Go, Java, Ruby, C#, PHP, Rust, and Swift.

---

## 29. Postman Collection

A Postman collection is published alongside each release.

### Download Location

```
/static/postman/jtech-tally-bridge.postman_collection.json
```

### Import Steps

1. Open Postman and click **Import** in the top-left toolbar.
2. Choose **File** and select the downloaded JSON.
3. Postman creates a collection named **JTech Tally Bridge**.
4. Open the collection variables and set:
   - `base_url` = `https://yourdomain.com`
   - `username` = your dashboard username
   - `password` = your dashboard password
5. Run the **Auth - Obtain Token** request first. A test script stores the access token in the `access_token` collection variable.
6. All subsequent requests automatically include `Authorization: Bearer {{access_token}}`.
7. To regenerate the collection from the live schema:

   ```bash
   curl -o schema.yaml https://yourdomain.com/api/schema/
   openapi-generator-cli generate -i schema.yaml -g postman -o ./postman-out
   ```

---

## 30. Appendix

### A. Endpoint Count by Category

| Category                    | Endpoint Count |
|-----------------------------|----------------|
| Auth                        | 5              |
| License                     | 4              |
| Companies                   | 3              |
| Sync                        | 4              |
| Masters                     | 5              |
| Vouchers                    | 3              |
| Reports (core)              | 11             |
| Tier A Reports              | 11             |
| Tier B Reports              | 6              |
| Cheque and Barcode          | 3              |
| GSTIN and HSN               | 2              |
| Excel Exports               | 1              |
| Admin                       | 10             |
| Integrations (E-comm + POS) | 3              |
| AI                          | 9              |
| Connection Profiles         | 4              |
| Customer Portal             | 3              |
| Real-Time                   | 2              |
| Notifications               | 3              |
| WhatsApp Bot                | 1              |
| Industry Verticals          | 8              |
| Integration Ecosystem       | 5              |
| Batch Scan                  | 1              |
| Health                      | 2              |
| OpenAPI Schema and Docs     | 3              |
| **Total**                   | **107**        |

The application exposes 101 business endpoints; the additional six cover health checks and OpenAPI/Swagger surface endpoints.

### B. Status Code Reference

| Code | Meaning               | Action by Client                                                  |
|------|-----------------------|-------------------------------------------------------------------|
| 200  | OK                    | Read the response body                                            |
| 201  | Created               | Resource was created; check the response for its id                |
| 204  | No Content            | Successful action with no payload                                 |
| 400  | Bad Request           | Fix the request payload and retry                                  |
| 401  | Unauthorized          | Refresh the access token using `/api/auth/token/refresh/`         |
| 403  | Forbidden             | Upgrade tier or grant module permission                            |
| 404  | Not Found             | Verify the resource id and the active company                      |
| 405  | Method Not Allowed    | Use the correct HTTP verb from this reference                     |
| 429  | Too Many Requests     | Wait the number of seconds in `Retry-After` before retrying       |
| 500  | Internal Server Error | Retry with exponential backoff; report to support if persistent    |
| 503  | Service Unavailable   | Health check is degraded; poll `/api/health/`                      |

### C. Common Request and Response Examples

#### Obtain Tokens

```bash
curl -X POST https://yourdomain.com/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "ca.firm", "password": "S3cret!Pass"}'
```

```json
{"access": "<jwt>", "refresh": "<jwt>"}
```

#### Create a Voucher

```bash
curl -X POST https://yourdomain.com/api/vouchers/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "Sales",
    "date": "2025-04-30",
    "party": "Apex Traders",
    "narration": "Sale of steel rods, 50 units",
    "line_items": [
      {"ledger": "Sales Account", "amount": 42500.00},
      {"ledger": "CGST Output",   "amount": 3825.00},
      {"ledger": "SGST Output",   "amount": 3825.00}
    ]
  }'
```

#### Trigger an Incremental Voucher Sync

```bash
curl -X POST https://yourdomain.com/api/sync/vouchers/ \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"from": "2025-04-01", "to": "2025-04-30", "type": "Sales"}'
```

#### Export Trial Balance to Excel

```bash
curl -L "https://yourdomain.com/api/export/trial-balance/?from=2025-04-01&to=2025-04-30" \
  -H "Authorization: Bearer <access_token>" \
  -o trial_balance.xlsx
```

### D. WebSocket Support (Planned for v3.0)

The current real-time surface is polling-based. Version 3.0 will introduce:

- **`wss://yourdomain.com/ws/realtime/`** - bidirectional event stream.
- **`wss://yourdomain.com/ws/sync/`** - sync progress notifications with sub-second granularity.
- **`wss://yourdomain.com/ws/notifications/`** - push notifications for voucher approvals, alerts, and overdue reminders.

Authentication will be via a short-lived JWT in the `Sec-WebSocket-Protocol` header. The polling endpoints in Section 19 will remain available as a compatibility shim.

### E. Changelog Highlights

| Version | Highlights                                                                                       |
|---------|--------------------------------------------------------------------------------------------------|
| 1.0     | Initial release: auth, license, companies, sync, masters, vouchers, core reports                 |
| 1.5     | Tier A reports, voucher workflow, voucher locking, edit log, module permissions                  |
| 1.8     | Tier B reports, Amazon and POS integrations, customer portal, notifications, WhatsApp webhook    |
| 1.9     | AI endpoints (duplicates, anomalies, chat, cashflow, fraud, categorize, vendor predict, budget)  |
| 2.0     | Industry verticals, integration ecosystem, government portal actions, batch scan (this release)  |

### F. Support and Contact

| Channel              | Address                                                       |
|----------------------|---------------------------------------------------------------|
| Email                | support@jtech-tally-bridge.example.com                        |
| OpenAPI Schema       | `https://yourdomain.com/api/schema/`                          |
| Swagger UI           | `https://yourdomain.com/api/docs/`                            |
| ReDoc                | `https://yourdomain.com/api/redoc/`                           |
| Health Check         | `https://yourdomain.com/api/health/`                          |
| Postman Collection   | `https://yourdomain.com/static/postman/jtech-tally-bridge.postman_collection.json` |

---

End of API Reference
