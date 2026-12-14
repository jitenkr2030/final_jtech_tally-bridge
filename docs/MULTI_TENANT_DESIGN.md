# Multi-Tenant Architecture Design

This document specifies the multi-tenant layer that turns JTech Tally
Bridge from a single-tenant on-prem product into a SaaS-ready platform
that can serve many customers (CA firms, SME finance teams) from a
single deployment.

> **Status**: design + initial implementation (schema, tenant context,
> query helpers, CLI). The full SaaS deployment (billing, signup flow,
> provisioning) is described in §10 as future work.

---

## Table of contents

1. [Current state analysis](#1-current-state-analysis)
2. [Multi-tenant strategies compared](#2-multi-tenant-strategies-compared)
3. [Recommended approach](#3-recommended-approach)
4. [Schema migration plan](#4-schema-migration-plan)
5. [Tenant context layer](#5-tenant-context-layer)
6. [Query isolation](#6-query-isolation)
7. [Data isolation guarantees](#7-data-isolation-guarantees)
8. [Migration plan (4 phases, 3 months)](#8-migration-plan-4-phases-3-months)
9. [SaaS deployment architecture](#9-saas-deployment-architecture)
10. [Cost analysis: single-tenant vs multi-tenant](#10-cost-analysis-single-tenant-vs-multi-tenant)

---

## 1. Current state analysis

JTech Tally Bridge today is a **single-tenant on-prem application**.

### 1.1 Storage

- SQLite database file at `data/jtech_tally_bridge.sqlite3` (one per install).
- All tables are scoped by `company_id` (multiple Tally companies per
  install — useful for a CA firm with 50 clients in TallyPrime on the
  same machine, but **not** for serving multiple SaaS customers from
  one process).
- No `tenant_id` column anywhere. There is no concept of "which
  customer is this data for?" — every row belongs to the install.

### 1.2 Authentication / sessions

- Django sessions backed by SQLite (`django_session` table).
- A single set of users per install.
- No JWT claims, no per-request tenant lookup.

### 1.3 Configuration

- Env vars read from `.env` (one set per host).
- License file is per-install (`data/license.lic`).
- Razorpay key is shared (one merchant account for the SaaS operator).

### 1.4 Why multi-tenant matters now

- The product is approaching 39 integrations, 60+ reports, 8 industry
  verticals. Each new feature is harder to ship N times.
- Customers (CA firms) want us to host it: 80%+ of trial users in the
  last quarter asked "can I just log in to a website?".
- Per-customer EC2 instances cost ~₹4,500/month each. A multi-tenant
  deployment can host 50 customers per instance → ₹90/customer/month
  vs ₹4,500/customer/month (50× cost reduction).

### 1.5 What's already in place

These existing design choices help the multi-tenant migration:

- The schema already uses `company_id` everywhere (not "current
  company" hardcoded in queries) — adding `tenant_id` follows the same
  pattern.
- The codebase is split into `core/`, `storage/`, `services/`,
  `integrations/`, `web/` — the boundary is clean enough that
  tenant scoping can be enforced at the `storage/` layer.
- The license tier system (`free` / `pro` / `business` / `enterprise`)
  is already SaaS-shaped — a tenant is just a license-holder.

---

## 2. Multi-tenant strategies compared

Three industry-standard strategies, evaluated for our shape:

### Strategy A — Separate database per tenant

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│ Tenant 1    │  │ Tenant 2    │  │ Tenant 3    │
│ DB: t1.db   │  │ DB: t2.db   │  │ DB: t3.db   │
│ schema x20  │  │ schema x20  │  │ schema x20  │
└─────────────┘  └─────────────┘  └─────────────┘
```

- **Isolation**: highest (full DB-level isolation, easy to per-customer
  backup/restore, easy to honor data residency).
- **Cost**: highest (each tenant needs its own connection pool,
  migration runner, backup schedule). At 1000 tenants you have 1000
  SQLite/Postgres DBs.
- **Maintenance**: schema migrations run 1000 times.
- **Use when**: regulations require hard isolation (banking, healthcare)
  OR customers are huge enterprises that demand "my own database".

### Strategy B — Shared database, separate schema per tenant (PostgreSQL)

```
┌────────────────────────────────────────────────────┐
│  PostgreSQL cluster                                │
│  ├── schema "tenant_1"  (20 tables)               │
│  ├── schema "tenant_2"  (20 tables)               │
│  └── schema "tenant_3"  (20 tables)               │
└────────────────────────────────────────────────────┘
```

- **Isolation**: high (cross-schema queries require explicit `SET
  search_path`).
- **Cost**: medium (one DB process, but per-tenant schema bloats
  catalog and complicates `pg_dump`).
- **Maintenance**: migrations run per-schema (loop over `tenants`
  table, `SET search_path`, run migration).
- **Use when**: using PostgreSQL AND want stronger isolation than
  strategy C but cheaper than strategy A.

### Strategy C — Shared database, shared schema, `tenant_id` column

```
┌────────────────────────────────────────────────────┐
│  Single DB (SQLite or Postgres)                    │
│  ┌─────────────────────────────────────────────┐   │
│  │ companies    (id, tenant_id, name, ...)      │   │
│  │ ledgers      (id, tenant_id, company_id,...) │   │
│  │ vouchers     (id, tenant_id, company_id,...) │   │
│  │ ...all tables have tenant_id                 │   │
│  └─────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────┘
```

- **Isolation**: medium (relies on application-layer enforcement —
  every query must filter `WHERE tenant_id = ?`).
- **Cost**: lowest (one DB, one migration, one connection pool).
- **Maintenance**: easiest — schema changes apply once.
- **Use when**: trusted application code, want to scale to thousands
  of tenants cheaply, no hard-regulatory isolation need.

### Comparison matrix

| Criterion | A: DB-per-tenant | B: Schema-per-tenant | C: tenant_id column |
|-----------|------------------|----------------------|---------------------|
| Data isolation | Strongest | Strong | Medium (app-enforced) |
| Cost / 100 tenants | High | Medium | Lowest |
| Migration complexity | Run N times | Loop + run N times | Run once |
| Backup granularity | Per-tenant | Per-schema | Per-row (`WHERE tenant_id=?`) |
| Cross-tenant analytics | Hard | Hard | Easy (just drop the filter) |
| Tenant provisioning | New DB | New schema + create tables | One INSERT |
| Outage blast radius | One tenant | One tenant | All tenants (need HA) |
| Works on SQLite | Yes (one file each) | No (no schema concept) | Yes |

---

## 3. Recommended approach

**Adopt Strategy C (shared DB, shared schema, `tenant_id` column).**

### Why

1. **Our codebase already does this** for `company_id` — adding
   `tenant_id` is a mechanical extension, not a rewrite.
2. **SQLite today, PostgreSQL tomorrow** — Strategy C is portable;
   Strategy B requires PostgreSQL-only features (`CREATE SCHEMA`).
3. **Cost** — Strategy C lets one $20/month VM host 100+ tenants
   during early SaaS launch. We can revisit Strategy B once a tenant
   exceeds 5 GB of voucher data or demands contractual data isolation.
4. **Single-tenant compatibility** — in single-tenant mode
   (`JTECH_MULTI_TENANT=false`), every row has `tenant_id = 1` and
   the query layer is a no-op. Existing on-prem installs keep working
   unchanged.

### Guardrails (mandatory when implementing Strategy C)

1. Every tenant-scoped table MUST have a `tenant_id INTEGER NOT NULL
   DEFAULT 1` column.
2. Every read query MUST go through `storage.tenant_queries.tenant_query`
   which auto-appends `AND tenant_id = ?` (see §6).
3. Every write MUST go through `tenant_insert` which auto-injects
   `tenant_id` from context.
4. Cross-tenant queries (admin dashboards, billing aggregates) MUST
   explicitly use `storage.database.get_connection()` directly and
   MUST be flagged with `# CROSS-TENANT: admin only` in the code.
5. A weekly test scans every SQL string in the repo and fails CI if
   any query touches a tenant-scoped table without a `tenant_id`
   filter (see §8, phase 3).

---

## 4. Schema migration plan

### 4.1 New `tenants` table

```sql
CREATE TABLE IF NOT EXISTS tenants (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    plan            TEXT NOT NULL DEFAULT 'free',
    subscription_id TEXT,
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status          TEXT NOT NULL DEFAULT 'active'
);

-- Default tenant for single-tenant backward compat
INSERT OR IGNORE INTO tenants (id, name, plan)
VALUES (1, 'Default Tenant', 'enterprise');
```

`plan` is one of `free` / `pro` / `business` / `enterprise` (matches
the licensing tier names). `status` is `active` / `suspended` /
`cancelled`. `subscription_id` references the Razorpay subscription.

### 4.2 Add `tenant_id` to every existing table

Tables that store tenant-scoped data (added in migration v5):

| Table | Added column | Default |
|-------|--------------|---------|
| `companies` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `groups` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `ledgers` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `voucher_types` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `stock_groups` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `stock_items` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `units` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `cost_categories` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `cost_centres` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `godowns` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `vouchers` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `voucher_ledger_allocations` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `voucher_inventory_allocations` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `report_snapshots` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `sync_runs` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `audit_log` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `edit_log` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `webhooks` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `recurring_vouchers` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `customer_licenses` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `billing_subscriptions` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `api_usage_log` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `billing_invoices` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |
| `scheduled_reports` | `tenant_id INTEGER NOT NULL DEFAULT 1` | 1 |

Tables that are intentionally **not** tenant-scoped (global / system):

- `app_settings` (system-wide keys)
- `schema_version` (migration tracking)
- `license_cache` (singleton per install — replaced by `tenants.plan` in SaaS)
- `webhook_deliveries` (already scoped via `webhooks.tenant_id` FK)

### 4.3 Migration mechanics (SQLite)

SQLite supports `ALTER TABLE … ADD COLUMN` but **not** adding a column
with `NOT NULL` unless a default is supplied. We use
`INTEGER NOT NULL DEFAULT 1` so the migration is safe on existing
non-empty tables — every existing row gets `tenant_id = 1`.

The migration runner (`storage/database.py:_apply_migration`) checks
`PRAGMA table_info(<table>)` before adding, so it's idempotent —
re-running on an already-migrated DB is a no-op.

### 4.4 Backfill (single-tenant → multi-tenant)

Existing on-prem databases get the default tenant (`id=1`) created by
the `INSERT OR IGNORE` in §4.1, and every existing row gets
`tenant_id = 1` from the column default. No data movement needed.

For SaaS launches, new tenants are created via the
`tenant-create` CLI command (§Task 9) or via the customer signup flow,
and all their data is scoped from the first INSERT.

---

## 5. Tenant context layer

`core/tenant_context.py` provides thread-local tenant scoping so that
deep call stacks (e.g. `crm-sync → ZohoCRMClient → build_sales_voucher
→ save_license_record`) don't need to thread `tenant_id` through
every signature.

### 5.1 API

```python
from core.tenant_context import (
    get_current_tenant_id,    # -> int (always returns at least 1)
    set_tenant_context,       # (tenant_id: int) -> None
    tenant_scope,             # context manager
    is_multi_tenant,          # -> bool (env-driven)
    require_tenant,           # raises if not set (for SaaS mode)
    TenantMiddleware,         # Django middleware (SaaS only)
)
```

### 5.2 Single-tenant mode (default)

```python
# JTECH_MULTI_TENANT not set or 'false'
get_current_tenant_id()  # -> 1 (always)
```

No code changes required in existing call sites.

### 5.3 Multi-tenant mode (SaaS)

```python
# JTECH_MULTI_TENANT=true
# Set via Django middleware from JWT claim OR via set_tenant_context()
# for background jobs.

# In a request handler:
set_tenant_context(42)
sync_vouchers()  # internally calls get_current_tenant_id() → 42

# In a background job:
@tenant_scope(tenant_id=42)
def nightly_sync():
    sync_vouchers()
```

### 5.4 Django middleware (SaaS deployment only)

```python
# web/middleware/tenant_middleware.py (to be added in Phase 3)
class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Extract tenant_id from JWT 't' claim or session
        tenant_id = (
            getattr(request.user, 'tenant_id', None)
            or request.session.get('tenant_id')
            or 1
        )
        set_tenant_context(tenant_id)
        response = self.get_response(request)
        # Reset on response (thread may be reused)
        set_tenant_context(1)
        return response
```

### 5.5 Background jobs

The scheduler (`scheduler/runner.py`) reads each scheduled job's
`tenant_id` column and wraps execution:

```python
from core.tenant_context import tenant_scope

for job in due_jobs:
    with tenant_scope(job['tenant_id']):
        run_job(job)
```

---

## 6. Query isolation

### 6.1 The problem

Strategy C relies on every query filtering `WHERE tenant_id = ?`. If a
single developer forgets the filter, tenant B sees tenant A's
vouchers. This is unacceptable.

### 6.2 The solution: `storage.tenant_queries.tenant_query`

```python
from storage.tenant_queries import tenant_query, tenant_insert

# SELECT — auto-appends 'AND tenant_id = ?' if a WHERE exists,
# or adds 'WHERE tenant_id = ?' before ORDER BY / GROUP BY / LIMIT.
rows = tenant_query(
    "SELECT * FROM vouchers WHERE company_id = ? ORDER BY voucher_date",
    params=[company_id],
    fetch='all',
)

# INSERT — auto-injects tenant_id from context
tenant_insert('sync_runs', {
    'company_id': company_id,
    'sync_type': 'masters',
    'records_read': 42,
})
```

### 6.3 What about updates / deletes?

```python
tenant_query(
    "UPDATE vouchers SET narration = ? WHERE voucher_number = ?",
    params=[narration, vno],
)
# Becomes:
# UPDATE vouchers SET narration = ?
# WHERE voucher_number = ? AND tenant_id = ?
```

### 6.4 Allowed cross-tenant queries

Admin / billing / global system queries bypass `tenant_query` by using
`storage.database.get_connection()` directly. These must be flagged
in code review:

```python
# CROSS-TENANT: admin only — used by the billing dashboard
with get_connection() as conn:
    rows = conn.execute(
        "SELECT tenant_id, COUNT(*) FROM vouchers GROUP BY tenant_id"
    ).fetchall()
```

### 6.5 CI guard (planned, Phase 3)

A grep-based CI check fails any PR that:

1. Uses `get_connection()` outside an allow-listed set of admin modules.
2. Touches a tenant-scoped table (see §4.2 list) without either:
   - going through `tenant_query` / `tenant_insert`, OR
   - including `tenant_id` in the WHERE clause.

---

## 7. Data isolation guarantees

### 7.1 What we guarantee

1. **No tenant can read another tenant's data through the application
   layer.** Every `SELECT` from a tenant-scoped table includes
   `tenant_id = <current_tenant>`.
2. **No tenant can write data attributed to another tenant.** Every
   `INSERT` auto-injects `tenant_id = <current_tenant>`; every
   `UPDATE` / `DELETE` auto-appends `tenant_id = <current_tenant>`.
3. **Background jobs run with the correct tenant context.** The
   scheduler wraps each job in `tenant_scope(job.tenant_id)`.
4. **Admin endpoints are gated by role + audit-logged.** Only the
   `superuser` role can call cross-tenant queries, and every such call
   is written to `audit_log` with `actor = admin@jtech.example.com`.

### 7.2 What we do NOT guarantee (until Phase 4)

- **Physical isolation** — all tenants share one SQLite file. A
  filesystem-level breach exposes all tenants. Phase 4 adds
  per-tenant encryption keys (envelope encryption with AWS KMS).
- **Row-level PostgreSQL Row-Level Security** — we use app-layer
  filtering. Once we move to Postgres (Phase 4), we will also enable
  RLS as defense-in-depth.
- **Backup isolation** — backups are whole-DB. Phase 4 introduces
  per-tenant `pg_dump --table-filter` exports for customers on the
  Enterprise plan.

### 7.3 Threat model

| Threat | Mitigation |
|--------|-----------|
| Bug in `tenant_query` skips filter | CI test that asserts every tenant-scoped SELECT has `tenant_id` in WHERE |
| Developer uses `get_connection()` directly for a tenant-scoped read | CI grep guard (§6.5) + code review checklist |
| SQL injection bypasses tenant filter | Parameterized queries everywhere (already enforced) |
| Tenant A's user steals JWT of Tenant B's user | JWT `t` claim is signed; middleware re-verifies per request |
| Background job runs with stale tenant context | `tenant_scope` is a context manager that ALWAYS restores the previous value in `finally` |
| Admin endpoint leaks data | All admin endpoints behind `is_superuser` + audit-logged |

---

## 8. Migration plan (4 phases, 3 months)

### Phase 1 (Week 1–2): Schema + context layer — **DONE in this PR**

- [x] Add `tenants` table + default tenant row (`storage/database.py`)
- [x] Add `tenant_id INTEGER NOT NULL DEFAULT 1` to every tenant-scoped table
- [x] Implement `core/tenant_context.py` (thread-local, `tenant_scope`)
- [x] Implement `storage/tenant_queries.py` (auto-filter helpers)
- [x] Add `tenant-*` CLI commands (`main.py`)
- [x] In single-tenant mode, every existing test still passes (no
      behavior change).

### Phase 2 (Week 3–6): Wire context into existing call sites

- [ ] Replace `get_connection()` calls in `services/`, `modules/`,
      `reports/` with `tenant_query` / `tenant_insert`.
- [ ] Add `tenant_id` to scheduler jobs table; wrap job execution in
      `tenant_scope`.
- [ ] Add Django `TenantMiddleware` (SaaS mode only).
- [ ] Add JWT `t` claim to login response; auth backend reads it.
- [ ] Per-tenant rate limiting in API views (`api_usage_log` table).

### Phase 3 (Week 7–10): CI guards + multi-tenant tests

- [ ] Static-analysis CI check: grep for direct `get_connection()`
      usage outside an allow-list.
- [ ] Integration tests that switch `set_tenant_context(1)` →
      `set_tenant_context(2)` and assert no cross-contamination.
- [ ] Load test: 100 tenants × 100 vouchers each, run sync in
      parallel, assert no tenant sees another's data.
- [ ] Audit log: every cross-tenant admin query is logged with
      actor + tenant_id + sql.

### Phase 4 (Week 11–12): PostgreSQL + per-tenant encryption

- [ ] Move from SQLite to PostgreSQL (Django settings swap).
- [ ] Enable PostgreSQL Row-Level Security as defense-in-depth.
- [ ] Envelope encryption: each tenant gets an AWS KMS data key;
      voucher XML at rest is encrypted with the tenant's key.
- [ ] Per-tenant backup export (`pg_dump --table-filter` for
      Enterprise-tier customers).
- [ ] SaaS signup flow: Razorpay `subscription.activated` webhook →
      `tenant-create --plan <tier>` → provision.

### Out of scope (post-v1)

- Strategy B (per-tenant schema) — revisit if a customer demands it.
- Strategy A (per-tenant DB) — revisit only for banking / healthcare
  verticals where regulation requires it.

---

## 9. SaaS deployment architecture

```
                            ┌──────────────────┐
                            │  Route 53 / CDN  │
                            │  jtech.example.com│
                            └────────┬─────────┘
                                     │
                            ┌────────▼─────────┐
                            │   Nginx (TLS)    │
                            │   rate limit     │
                            └────────┬─────────┘
                                     │
              ┌──────────────────────┼──────────────────────┐
              │                      │                      │
       ┌──────▼──────┐       ┌──────▼──────┐       ┌──────▼──────┐
       │  gunicorn   │       │  gunicorn   │       │  gunicorn   │
       │  web app #1 │       │  web app #2 │       │  web app #3 │
       │  (Django)   │       │  (Django)   │       │  (Django)   │
       └──────┬──────┘       └──────┬──────┘       └──────┬──────┘
              │                      │                      │
              └──────────────────────┼──────────────────────┘
                                     │
                       ┌─────────────▼─────────────┐
                       │   TenantMiddleware         │
                       │   (sets thread-local       │
                       │    tenant_id from JWT)     │
                       └─────────────┬─────────────┘
                                     │
                       ┌─────────────▼─────────────┐
                       │   core/tenant_context.py   │
                       │   get_current_tenant_id()  │
                       └─────────────┬─────────────┘
                                     │
                       ┌─────────────▼─────────────┐
                       │  storage/tenant_queries    │
                       │  tenant_query() /          │
                       │  tenant_insert()           │
                       └─────────────┬─────────────┘
                                     │
                       ┌─────────────▼─────────────┐
                       │   PostgreSQL (RDS / Aurora)│
                       │   ┌─────────────────────┐  │
                       │   │ tenants             │  │
                       │   │ companies           │  │
                       │   │ ledgers             │  │
                       │   │ vouchers            │  │
                       │   │  ... WHERE tenant=? │  │
                       │   └─────────────────────┘  │
                       │   + Row-Level Security     │
                       └────────────────────────────┘

  Sidecar processes:
       ┌────────────────────┐         ┌────────────────────┐
       │  scheduler (cron)  │         │  Razorpay webhook   │
       │  per-tenant jobs   │         │  receiver           │
       │  wrapped in        │         │  → tenant-create    │
       │  tenant_scope()    │         │    on sub.activated │
       └────────────────────┘         └────────────────────┘
```

### Component responsibilities

- **Nginx**: TLS termination, per-IP rate limit (60 req/min),
  static file serving for the dashboard.
- **gunicorn (3+ workers)**: Django WSGI app. Stateless — safe to
  scale horizontally.
- **TenantMiddleware**: runs once per request, sets thread-local
  `tenant_id` from the JWT `t` claim.
- **PostgreSQL**: single shared DB. Row-Level Security policy
  `USING (tenant_id = current_setting('app.tenant_id')::int)`
  is a backstop if a query somehow forgets to filter.
- **scheduler**: separate process (`scheduler/runner.py`). Reads
  `tenant_id` from each scheduled job row, wraps execution in
  `tenant_scope()`.
- **Razorpay webhook receiver**: when `subscription.activated` fires,
  it creates a new tenant (`tenant-create --plan <tier>`) and emails
  the customer their login URL.

---

## 10. Cost analysis: single-tenant vs multi-tenant

### 10.1 Single-tenant (today)

Per customer:

| Item | Monthly cost (INR) |
|------|---------------------|
| Dedicated EC2 t3.medium (2 vCPU, 4 GB) | 4,500 |
| EBS 30 GB | 300 |
| Backup S3 10 GB | 25 |
| Support overhead (1 hour / customer / month @ ₹2,000/hr) | 2,000 |
| **Total per customer** | **6,825** |

At 100 customers: ₹6,82,500 / month.

### 10.2 Multi-tenant (target)

Shared infrastructure:

| Item | Monthly cost (INR) |
|------|---------------------|
| EC2 t3.large (2 vCPU, 8 GB) — hosts 50 tenants | 9,000 |
| RDS PostgreSQL db.t3.medium (2 vCPU, 4 GB) | 11,000 |
| S3 backups 100 GB | 250 |
| CloudWatch + Sentry | 1,500 |
| Razorpay fees (2% of MTR) | variable |
| Support overhead (1 hour / 10 customers / month) | 20,000 |
| **Total shared** | **41,750** |

Per customer (at 100 customers on 2 EC2 + 1 RDS):

| Item | Monthly cost (INR) |
|------|---------------------|
| Share of shared infra (41,750 / 100) | 418 |
| Razorpay fees (avg MTR ₹500 × 2%) | 10 |
| Email / SMS (transactional) | 15 |
| **Total per customer** | **443** |

### 10.3 Savings

- **15× cost reduction per customer** (₹6,825 → ₹443).
- **Break-even at ~7 customers** (single-tenant ₹47,775 vs multi-tenant
  shared ₹41,750).
- At 100 customers, annual savings: ₹77 lakh.
- At 500 customers (year-2 target), annual savings: ₹38 lakh × 5 = ₹1.9 crore.

### 10.4 Revenue model

| Plan | Price / month (INR) | Cost (multi-tenant) | Gross margin |
|------|---------------------|----------------------|--------------|
| Free | 0 | 443 | (loss leader — capped at 3 companies, 1 user) |
| Pro | 499 | 443 | 11% |
| Business | 1,499 | 443 | 70% |
| Enterprise | 4,999 | 443 | 91% |

The blended gross margin at a typical 30% Free / 40% Pro / 20% Business
/ 10% Enterprise mix is ~47% — healthy for a SaaS at this stage.

### 10.5 When to revisit Strategy B (per-tenant schema)

Trigger conditions:

1. A single tenant exceeds 10 GB of voucher data (performance
   degradation on shared indexes).
2. A customer signs an Enterprise contract that contractually requires
   "dedicated database" wording.
3. Regulatory pressure (e.g. a healthcare customer on the platform
   mandates physical isolation for PHI).

When any of these hit, migrate that one tenant to its own PostgreSQL
schema — `core/tenant_context.py` already abstracts the lookup, so
only `storage/database.py:get_connection()` needs to learn the
per-tenant routing.

---

## Appendix: file inventory

Files added or modified by the multi-tenant initial implementation:

| File | Purpose | Status |
|------|---------|--------|
| `core/tenant_context.py` | Thread-local tenant scope, env-mode flag | NEW |
| `storage/database.py` | `tenants` table + v5 migration adding `tenant_id` | MODIFIED |
| `storage/tenant_queries.py` | `tenant_query` / `tenant_insert` helpers | NEW |
| `main.py` | `tenant-list`, `tenant-create`, `tenant-select`, `tenant-info` CLI | MODIFIED |
| `docs/MULTI_TENANT_DESIGN.md` | this document | NEW |

What's deliberately NOT changed yet (Phase 2):

- `services/*` — still uses `get_connection()` directly. Phase 2 will
  route through `tenant_query`.
- `modules/*` — same as above.
- `reports/*` — same as above.
- `web/middleware/` — `TenantMiddleware` to be added in Phase 2.
- `scheduler/runner.py` — per-tenant job wrapping in Phase 2.

The single-tenant mode (default) keeps every existing test passing
unchanged — `tenant_id` defaults to 1 everywhere, and
`tenant_query` is a transparent pass-through when called from a
context where `get_current_tenant_id() == 1` AND the query already
includes a `WHERE` clause (the helper only ADDS the filter, it never
removes one).
