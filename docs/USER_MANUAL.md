# JTech Tally Bridge - User Manual

**Version:** 1.0
**Audience:** Accountants, Chartered Accountant (CA) firms, business owners, and finance teams
**Product:** JTech Tally Bridge - Accounting Integration Engine for TallyPrime
**Last updated:** 2025

---

## Table of Contents

1. [Introduction & Overview](#1-introduction--overview)
2. [Installation & First-Time Setup](#2-installation--first-time-setup)
3. [CLI Usage](#3-cli-usage)
4. [Web Dashboard](#4-web-dashboard)
5. [Daily Workflows](#5-daily-workflows)
6. [Industry Verticals Usage](#6-industry-verticals-usage)
7. [Integrations Setup](#7-integrations-setup)
8. [AI Features Usage](#8-ai-features-usage)
9. [Compliance Automation](#9-compliance-automation)
10. [Write to Tally](#10-write-to-tally)
11. [Reports Catalog](#11-reports-catalog)
12. [Notifications & Alerts](#12-notifications--alerts)
13. [TDL Customization](#13-tdl-customization)
14. [Backup & Restore](#14-backup--restore)
15. [Troubleshooting](#15-troubleshooting)
16. [Keyboard Shortcuts & Tips](#16-keyboard-shortcuts--tips)
17. [FAQ](#17-faq)
18. [Glossary](#18-glossary)
19. [Get Support](#get-support)

---

## 1. Introduction & Overview

### 1.1 What JTech Tally Bridge Does

JTech Tally Bridge is an accounting integration engine that connects TallyPrime to the rest of your business software ecosystem. In plain English, it does four things:

1. **Reads data FROM TallyPrime** using the official Tally HTTP/XML protocol. It pulls companies, ledgers, stock items, vouchers, groups, godowns, cost centres, and every master that TallyPrime exposes.

2. **Writes data TO TallyPrime** using the CREATE XML envelope. It can create vouchers, ledgers, stock items, and units of measurement - individually, from Excel files, from scanned bills (OCR), from bank statements, or from third-party systems like Amazon Seller Central and POS terminals.

3. **Generates and deploys TDL (Tally Definition Language) customizations** so you can extend TallyPrime with custom fields, reports, and menus without writing TDL yourself.

4. **Connects TallyPrime to 30+ external systems** - e-commerce marketplaces (Flipkart, Meesho, Snapdeal), CRM (Zoho, Salesforce, HubSpot), communication (Telegram, MS Teams, Slack), banks (RBI Account Aggregator, HDFC, ICICI), payment gateways (PhonePe, Stripe, Cashfree), cloud storage (AWS S3, OneDrive, Dropbox), government portals (GST, IT, MCA, EPFO), HR/payroll (Keka, Zoho People, GreytHR), and shipping (Delhivery, BlueDart, Ekart).

The product runs **on your own machine or server**. Data is stored in a local SQLite database that auto-migrates its schema on each upgrade. Nothing leaves your network unless you explicitly configure an integration.

### 1.2 Who Should Use It

| Role | Why they use it |
|------|------------------|
| **Practising accountants** | Pull client Tally data, generate MIS reports, batch-export to Excel, automate monthly bookkeeping |
| **CA firms** | Manage 50+ clients from one dashboard, batch compliance calendar, auto e-invoice/e-way bill, GSTR-2B recon |
| **SME business owners** | Daily dashboard of cash position, sales alerts on WhatsApp/Telegram, payment approvals from mobile |
| **Finance teams (SME / mid-market)** | Multi-user voucher approval workflow, edit-log audit trail, cost-centre and branch P&L |
| **E-commerce sellers** | Sync Flipkart, Meesho, Snapdeal, Amazon orders directly into Tally as sales vouchers |
| **Pharma distributors / retailers** | Batch tracking, expiry alerts, Schedule H/H1 register, drug license expiry tracking |
| **Construction firms** | BOQ, RA bills, retention, project profitability, contractor ledgers |
| **Schools / colleges / hospitals** | Industry-specific billing and fee modules pre-built |

### 1.3 Key Benefits

| Benefit | How it is delivered |
|---------|---------------------|
| **Time saved** | One-command sync replaces manual export-import. Excel-to-Tally and scan-batch-to-tally can post hundreds of vouchers in minutes |
| **Accuracy** | AI duplicate detection, anomaly detection, and GSTIN validation catch errors before they reach Tally |
| **Compliance** | Built-in compliance calendar, e-invoice (IRN + QR), e-way bill, GSTR-1/3B/2B recon, TDS returns, GSTR-9, MCA filings |
| **Auditability** | Every voucher write, edit, lock, and approval is recorded in an audit log and edit log |
| **Cost** | Five freemium tiers from Free (Rs 0) to Enterprise (Rs 4,999/mo). Pro at Rs 499/mo covers most SME needs |
| **Mobility** | Web dashboard is mobile-responsive and installable as a PWA. Telegram/WhatsApp alerts reach you anywhere |

### 1.4 System Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| Operating System | Windows 10 / Ubuntu 20.04 / macOS 12 | Windows 11 / Ubuntu 22.04 LTS |
| Python | 3.11 | 3.12 |
| RAM | 2 GB | 4 GB or more for OCR and AI features |
| Disk | 500 MB (app) + 100 MB per year of voucher history | 2 GB SSD |
| TallyPrime | TallyPrime (latest release) with TallyPrime Developer License for TDL deploy | Same LAN or accessible via VPN |
| Network | TallyPrime HTTP port (default 9000) reachable from the bridge machine | Gigabit LAN for large syncs |
| Optional | Tesseract OCR (for bill scanning), Chrome/Edge (for PWA), Internet (for cloud integrations) | - |

> **Important:** The bridge requires TallyPrime to be **running** with the **TallyPrime Gateway Server** active on port 9000 (default). Without an active TallyPrime instance, only previously-synced cached data is available.

---

## 2. Installation & First-Time Setup

### 2.1 Prerequisites Checklist

Before you install, verify each of the following.

1. **Python 3.11+ installed.** Verify:
   ```bash
   python --version
   # Expected: Python 3.11.x or 3.12.x
   ```
2. **TallyPrime installed and licensed** on a machine reachable from where the bridge will run.
3. **TallyPrime Gateway Server enabled.** In TallyPrime: `F1 (Help) > Settings > Connectivity > TallyPrime as Server` - set to **Active**. Note the port (default 9000).
4. **A company opened in TallyPrime** that you want to sync. The bridge cannot create a company in Tally; it only reads/writes within an existing one.
5. **Network access** - if Tally is on a different machine, ensure port 9000 is open in Windows Firewall.
6. **(Optional) Tesseract OCR** installed if you plan to use scan-to-tally features. See section 15.3.

### 2.2 Installation Steps

#### 2.2.1 Get the source

```bash
# From a release archive
unzip jtech-tally-bridge-1.0.zip
cd jtech-tally-bridge-1.0

# Or from a Git clone
git clone <repository-url> jtech-tally-bridge
cd jtech-tally-bridge
```

#### 2.2.2 Create a virtual environment (recommended)

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1

# Windows (cmd)
.\.venv\Scripts\activate.bat
```

#### 2.2.3 Install dependencies

```bash
pip install -r requirements.txt
```

This installs Django, SQLite drivers, HTTP libraries, OCR libraries, and all integration SDKs.

#### 2.2.4 Configure the environment file

Copy the example and edit:

```bash
cp .env.example .env
```

Open `.env` in a text editor. The most important settings:

| Variable | Default | What to set |
|----------|---------|-------------|
| `TALLY_PROFILE` | `auto` | `auto` (auto-detect), `localhost`, or `manual` |
| `TALLY_HOST` | `auto` | If `manual`, set to TallyPrime machine IP, e.g. `192.168.1.10` |
| `TALLY_PORT` | `9000` | Match TallyPrime Gateway port |
| `TALLY_TIMEOUT` | `60` | Increase to 120 for slow networks |
| `DATABASE_PATH` | `data/jtech_tally_bridge.sqlite3` | Keep default unless relocating |
| `DJANGO_SECRET_KEY` | `change-me-in-production` | Generate a strong random key for production |
| `DJANGO_DEBUG` | `True` | Set `False` for production deployments |
| `LOG_LEVEL` | `INFO` | Use `DEBUG` for troubleshooting |

#### 2.2.5 Initialize the database

The database auto-migrates on first run. To force a fresh migration check:

```bash
python manage.py migrate
```

You should see migration output and a file `data/jtech_tally_bridge.sqlite3` appear.

### 2.3 Verify TallyPrime Connectivity

Before any sync, confirm the bridge can reach TallyPrime.

```bash
python main.py connectors
```

You should see `tally` listed among available connectors. Then test it:

```bash
python main.py connector-test tally
```

Expected output:

```
Testing connector: tally
  Host    : 127.0.0.1
  Port    : 9000
  Status  : OK
  Companies visible: 3
  Latency : 42 ms
```

If the status is `FAIL`, check section 15.1.

### 2.4 Activate License or Start Trial

You can run the bridge on the Free tier forever (one company, three months voucher history, basic reports). To unlock multi-company, full history, day book, aging, Excel export, and all AI/compliance features, activate a license or start a trial.

#### 2.4.1 Start a 14-day free trial

```bash
python main.py start-trial
```

Output:

```
============================================================
TRIAL ACTIVATED - 14 days of Pro features
============================================================
  Started at      : 2025-01-15T10:30:00
  Expires at      : 2025-01-29T10:30:00
  Days remaining  : 14
  Machine         : <fingerprint-hash>
============================================================
```

Each installation gets exactly one trial.

#### 2.4.2 Activate a paid license

After purchasing a license you receive a `.lic` file by email.

```bash
python main.py activate-license /path/to/your/license.lic
```

Output:

```
============================================================
LICENSE ACTIVATED
============================================================
  Customer  : ABC Traders
  Email     : owner@abctraders.com
  Tier      : pro
  License ID: abc123-def456-...
  Issued    : 2025-01-15T10:00:00+00:00
  Expires   : 2026-01-15T10:00:00+00:00
  Days left : 365
============================================================
```

Verify at any time:

```bash
python main.py license-info
```

### 2.5 First Company Sync

With TallyPrime running and a company open, sync the list of companies:

```bash
python main.py sync-companies
```

List what was discovered:

```bash
python main.py list-companies
```

Output (example):

```
ID  Name                      GUID                                  Books From
--- ------------------------- ------------------------------------ ------------
1   ABC Traders (P) Ltd       12345678-90ab-cdef-1234-567890abcdef 2021-04-01
2   XYZ Distributors          abcdef12-3456-7890-abcd-ef1234567890 2023-04-01
3   Demo Company              11111111-2222-3333-4444-555555555555 2024-04-01
```

Select the active company:

```bash
python main.py select-company 1
```

Now pull all masters for that company:

```bash
python main.py read-all-masters
```

And incremental vouchers:

```bash
python main.py read-vouchers
```

Verify the data landed:

```bash
python main.py show-context
python main.py trial-balance
```

You are now ready for daily use.

---

## 3. CLI Usage

Most accountants drive the bridge from the command line. The CLI has 110+ commands grouped into categories. Below is the **top-30 cheatsheet**, followed by the conventions every command shares.

### 3.1 Conventions

- All commands start with `python main.py <command>`.
- Add `--help` to any command to see its arguments, e.g. `python main.py trial-balance --help`.
- Date arguments accept `YYYY-MM-DD` (ISO), `DD-MM-YYYY`, or `DD/MM/YYYY`.
- Output format defaults to a human-readable table. Add `--json` for machine-readable JSON.
- File outputs (Excel, PDF, TDL) are written under `data/exports/` unless `--out` is specified.
- Every command respects the **currently selected company** (set via `select-company`).
- Destructive writes (`write-*`, `cancel-*`, `excel-to-tally`) accept `--dry-run` to preview without posting.

### 3.2 Top-30 Commands Cheatsheet

| # | Command | Purpose |
|---|---------|---------|
| 1 | `sync-companies` | Discover and store companies from Tally |
| 2 | `list-companies` | List companies in registry |
| 3 | `select-company <id>` | Set the active company |
| 4 | `show-context` | Show currently selected company |
| 5 | `read-all-masters` | Pull every master for the active company |
| 6 | `read-vouchers` | Incremental voucher pull (since last sync) |
| 7 | `read-all-vouchers` | Full voucher pull for the current financial year |
| 8 | `trial-balance` | Generate trial balance |
| 9 | `profit-loss` | Generate Profit & Loss statement |
| 10 | `balance-sheet` | Generate Balance Sheet |
| 11 | `day-book` | Day book for a date range |
| 12 | `ledger-statement` | Ledger statement (single ledger) |
| 13 | `gst-summary` | GST summary report |
| 14 | `aging` | Debtor/Creditor aging analysis |
| 15 | `reconcile` | Data validation and reconciliation run |
| 16 | `compliance-calendar` | Statutory due-date calendar |
| 17 | `export-excel` | Export any report to `.xlsx` |
| 18 | `write-voucher` | Create a single voucher in Tally |
| 19 | `write-ledger` | Create a ledger in Tally |
| 20 | `write-stock-item` | Create a stock item in Tally |
| 21 | `cancel-voucher` | Cancel/delete a voucher in Tally |
| 22 | `excel-to-tally` | Import Excel vouchers directly into Tally |
| 23 | `scan-to-tally` | OCR a single bill and create a voucher |
| 24 | `scan-batch-to-tally` | OCR a folder of bills and create multiple vouchers |
| 25 | `bank-to-tally` | Import bank statement as Receipts |
| 26 | `activate-license <file>` | Activate a paid license |
| 27 | `license-info` | Show current tier and limits |
| 28 | `start-trial` | Begin 14-day Pro trial |
| 29 | `backup` | Backup the SQLite database |
| 30 | `runserver` | Start the Django web dashboard |

### 3.3 Detailed Examples

#### 3.3.1 sync-companies

```bash
python main.py sync-companies
```

Output:

```
Discovering companies from Tally at 127.0.0.1:9000 ...
Found 3 companies.
  [1] ABC Traders (P) Ltd        books-from 2021-04-01
  [2] XYZ Distributors           books-from 2023-04-01
  [3] Demo Company               books-from 2024-04-01
Stored to registry. 3 companies now visible via list-companies.
```

#### 3.3.2 list-companies

```bash
python main.py list-companies
```

Useful when you forgot which company is currently selected.

#### 3.3.3 select-company

```bash
python main.py select-company 2
```

Output:

```
Active company set to: XYZ Distributors (ID 2)
```

#### 3.3.4 read-all-masters

```bash
python main.py read-all-masters
```

Pulls ledgers, groups, voucher types, stock groups, stock items, UOMs, cost centres, cost categories, and godowns in one shot. Expect a few seconds for small companies and a minute or more for large ones.

#### 3.3.5 read-vouchers

```bash
python main.py read-vouchers
```

Incremental - only pulls vouchers created since the last successful sync. Use `--from YYYY-MM-DD --to YYYY-MM-DD` to override the window, or use `read-all-vouchers` for the full financial year.

#### 3.3.6 trial-balance

```bash
python main.py trial-balance --from 2024-04-01 --to 2025-03-31
```

Output (abbreviated):

```
Trial Balance - XYZ Distributors
Period: 2024-04-01 to 2025-03-31

Group                      Debit (Rs)        Credit (Rs)
-------------------------- ----------------- -----------------
Capital Account                                5,000,000.00
Current Assets             3,200,000.00
  Sundry Debtors           2,100,000.00
  Cash-in-hand               150,000.00
...
Total                      8,750,000.00      8,750,000.00
```

#### 3.3.7 profit-loss

```bash
python main.py profit-loss --from 2024-04-01 --to 2025-03-31
```

#### 3.3.8 balance-sheet

```bash
python main.py balance-sheet --as-on 2025-03-31
```

#### 3.3.9 export-excel

Pipe any report through Excel export:

```bash
python main.py trial-balance --from 2024-04-01 --to 2025-03-31 --json \
  | python main.py export-excel --name "TrialBalance" --out data/exports/tb.xlsx
```

Or use the report's own `--excel` shortcut if available.

#### 3.3.10 license-info

```bash
python main.py license-info
```

Output:

```
============================================================
LICENSE STATUS
============================================================
  Tier          : pro
  Customer      : ABC Traders
  Email         : owner@abctraders.com
  License ID    : abc123-def456-...
  Issued        : 2025-01-15
  Expires       : 2026-01-15
  Days left     : 365
  Max companies : 3
  Max users     : 1
  Voucher hist. : Unlimited
============================================================
```

#### 3.3.11 activate-license

```bash
python main.py activate-license /home/user/Downloads/license_ABC_Traders_pro_20250115.lic
```

#### 3.3.12 start-trial

```bash
python main.py start-trial
```

#### 3.3.13 backup

```bash
python main.py backup
```

Creates `data/backups/jtech_tally_bridge_YYYYMMDD_HHMMSS.sqlite3.gz`.

### 3.4 Help and Discovery

```bash
# Top-level command list
python main.py --help

# Per-command help
python main.py <command> --help

# Discover connectors
python main.py connectors

# Discover integrations status
python main.py integration-status

# Discover add-ons
python main.py addons

# Discover industry verticals
python main.py industries-list
```

---

## 4. Web Dashboard

For users who prefer a browser interface, the bridge ships a Django-based dashboard that mirrors the CLI. It is mobile-responsive and installable as a Progressive Web App (PWA).

### 4.1 Starting the Server

```bash
python main.py runserver
```

Default bind is `http://127.0.0.1:8000`. To bind to all interfaces (for LAN access):

```bash
python main.py runserver --bind 0.0.0.0:8000
```

For production, use Gunicorn (see `.env.prod.example`):

```bash
gunicorn web.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 5 \
    --threads 2 \
    --timeout 60
```

### 4.2 First Login

1. Open `http://127.0.0.1:8000/` in your browser.
2. Default credentials: username `admin`, password `admin`.
3. **Change the password immediately** from `Profile > Change Password`.

> **Security note:** The default `admin/admin` is intended only for first-time setup on a trusted machine. For any deployment reachable beyond localhost, change the password and set `DJANGO_DEBUG=False` in `.env`.

### 4.3 Dashboard Pages

| Page | Path | Purpose |
|------|------|---------|
| Home | `/` | KPI cards, recent sync status, pending approvals, compliance alerts |
| Companies | `/companies/` | List, select, sync, per-company settings |
| Ledgers | `/ledgers/` | Browse ledgers, view statement, create new |
| Vouchers | `/vouchers/` | Browse day book, view single voucher, write/cancel, workflow |
| Reports | `/reports/` | Trial balance, P&L, balance sheet, GST, aging, MIS dashboard |
| Integrations | `/integrations/` | E-commerce, CRM, communication, banking, payment, cloud, govt, HR, shipping |
| Compliance | `/compliance/` | Calendar, e-invoice queue, GSTR recon, TDS |
| AI | `/ai/` | Chat box, anomaly dashboard, cash-flow forecast, fraud flags |
| Audit | `/audit/` | Edit log, audit log, permission matrix |
| License | `/license/` | Activate, deactivate, start trial, see tier limits |
| Settings | `/settings/` | Users, roles, Tally connection, integrations env vars |

### 4.4 Real-Time Sync Status

The Home page shows a Sync Status panel with:

- Last successful sync timestamp per company
- Pending incremental voucher count
- Failed syncs with error message and retry button
- Background scheduler status

A background scheduler (`python main.py run-scheduler`) drives scheduled syncs. Without it, syncs are triggered manually from the dashboard or CLI.

### 4.5 Mobile and PWA

The dashboard layout adapts to phones and tablets. To install as a PWA:

1. Open the dashboard in Chrome or Edge on your phone.
2. Browser menu > **Install App** / **Add to Home Screen**.
3. Launch from the home screen icon - it runs full-screen.

PWA supports offline caching of the last sync, so you can browse reports even when the Tally machine is offline. Writes are queued and replayed when connectivity returns.

---

## 5. Daily Workflows

Organized by role so you can jump to the section that matches your job.

### 5.1 For Accountants

A typical day for an in-house accountant managing one or two companies:

**Morning (9:00 AM)**

1. Ensure TallyPrime is running on the server.
2. Pull yesterday's vouchers:
   ```bash
   python main.py read-vouchers
   ```
3. Check data freshness:
   ```bash
   python main.py data-freshness
   ```
4. Run a quick reconciliation:
   ```bash
   python main.py reconcile
   ```
5. Look at the day book for any unusual entries:
   ```bash
   python main.py day-book --from 2025-01-14 --to 2025-01-14
   ```

**Mid-day (work as it comes)**

- Post vendor bills received by email using OCR:
  ```bash
  python main.py scan-to-tally --file bills/invoice_001.pdf --dry-run
  python main.py scan-to-tally --file bills/invoice_001.pdf
  ```
- Post a batch of bills at once:
  ```bash
  python main.py scan-batch-to-tally --dir bills/january/
  ```
- Send payment reminders:
  ```bash
  python main.py payment-reminders --aging-bucket 60+
  ```

**Close of day (6:00 PM)**

1. Generate today's trial balance:
   ```bash
   python main.py trial-balance --from 2025-04-01 --to 2025-01-15
   ```
2. Export to Excel for the auditor:
   ```bash
   python main.py export-excel --report trial-balance --out data/exports/tb_2025-01-15.xlsx
   ```
3. Backup:
   ```bash
   python main.py backup
   ```

**Month-end**

1. Run full voucher pull:
   ```bash
   python main.py read-all-vouchers
   ```
2. Aging analysis:
   ```bash
   python main.py aging --as-on 2025-01-31
   ```
3. Bank reconciliation:
   ```bash
   python main.py reconcile --bank-only
   ```
4. GST summary for the month:
   ```bash
   python main.py gst-summary --from 2025-01-01 --to 2025-01-31
   ```
5. Close the books by locking the period:
   ```bash
   python main.py voucher-lock-period --upto 2025-01-31
   ```

### 5.2 For CA Firms

A CA firm managing 20+ clients typically uses multi-company mode and the compliance calendar.

**Morning**

1. List all client companies:
   ```bash
   python main.py list-companies
   ```
2. Bulk-sync all clients (scripted):
   ```bash
   for cid in 1 2 3 4 5 6 7 8 9 10; do
       python main.py select-company $cid
       python main.py read-vouchers
   done
   ```
3. Check the compliance calendar across clients:
   ```bash
   python main.py compliance-calendar --all-clients
   ```

**Through the day**

- Per-client reporting - example for client ID 3:
  ```bash
  python main.py select-company 3
  python main.py trial-balance --as-on 2025-01-31
  python main.py profit-loss --from 2024-04-01 --to 2025-01-31
  python main.py balance-sheet --as-on 2025-01-31
  ```
- GSTR-2B reconciliation per client:
  ```bash
  python main.py gst-recon-dashboard
  ```
- Auto e-invoice for clients above the turnover threshold:
  ```bash
  python main.py auto-einvoice --from 2025-01-01 --to 2025-01-31
  ```
- File GSTR-1 / GSTR-3B:
  ```bash
  python main.py gst-file --return-type GSTR-1 --period 012025
  ```

**Quarter-end**

- TDS returns (24Q / 26Q / 27Q) - filed via the Compliance page.
- GSTR-9 annual return preparation (December / January rush).

### 5.3 For Business Owners

Business owners rarely use the CLI. They use the web dashboard and mobile alerts.

**Daily routine (mobile)**

1. Open the dashboard PWA on your phone.
2. Home page shows:
   - Cash position (today's bank + cash balance)
   - Yesterday's sales and purchases
   - Top 5 debtors by outstanding
   - Pending voucher approvals awaiting your sign-off
3. Approve vouchers one tap at a time. Each approval is logged.
4. Receive WhatsApp / Telegram alerts when:
   - A sale above Rs 1 lakh is booked
   - A vendor payment above Rs 50,000 is initiated
   - GST return due in 3 days
   - An anomaly is detected in any ledger

**Weekly**

- Look at the MIS Dashboard (`/reports/mis-dashboard/`) for trends.
- Review cash flow prediction (`/ai/cashflow/`) for the next 30/60/90 days.
- Approve recurring vouchers generated automatically (rent, salaries, retainers).

**To enable alerts**

```bash
# Telegram
python main.py comm-send --channel telegram --chat-id <bot-chat-id> \
    --message "Test alert from JTech Tally Bridge"

# Slack
python main.py comm-send --channel slack --channel-name "#finance" \
    --message "Daily close completed"

# Email
python main.py email-send --to owner@abctraders.com \
    --subject "Daily summary" --body-file data/exports/daily.txt
```

### 5.4 For Finance Teams

Finance teams in mid-market firms use the voucher approval workflow and audit features.

**Approval workflow**

Each voucher moves through states: `Draft` > `Pending Approval` > `Approved` > `Posted to Tally` (or `Rejected`).

1. Junior accountant creates a draft:
   ```bash
   python main.py write-voucher --type payment --date 2025-01-15 \
       --debit "HDFC Bank" --credit "ABC Supplier" --amount 50000 --state draft
   ```
2. Manager reviews the pending queue:
   ```bash
   python main.py pending-approvals
   ```
3. Manager approves or rejects:
   ```bash
   python main.py voucher-workflow --voucher-id V-00123 --action approve
   ```
4. On approval, the voucher is posted to TallyPrime and becomes immutable. The edit log records every state change with timestamp and user.

**Audit trail**

```bash
# View edit log for a voucher
python main.py edit-log --voucher-id V-00123

# Show recent audit log entries
python main.py audit-log --limit 100
```

**Permissions**

Grant per-feature access to team members:

```bash
python main.py grant-permission --user junior@firm.com --feature reports --level read
python main.py grant-role --user junior@firm.com --role accountant
python main.py permission-matrix
```

---

## 6. Industry Verticals Usage

The bridge ships pre-built industry modules. Run `python main.py industries-list` to see all eight.

### 6.1 Pharma

Pharma distributors and retailers have unique compliance: batch tracking, expiry alerts, Schedule H/H1 drug sale register, drug license expiry, and MRP compliance.

| Command | Purpose |
|---------|---------|
| `pharma-batches` | Pharma batch report with MRP focus |
| `pharma-batch-track` | Track batches with expiry |
| `batch-expiry-alerts` | Batches expiring in next N days |
| `pharma-mrp-check` | MRP compliance check |
| `pharma-schedule-register` | Schedule H/H1 drug sale register |
| `pharma-drug-license` | Track drug license expiry |

**Typical daily use**

```bash
# What batches are expiring in 90 days?
python main.py batch-expiry-alerts --days 90

# Print the Schedule H1 register for last month
python main.py pharma-schedule-register --from 2024-12-01 --to 2024-12-31 \
    --out data/exports/schedule_h1_dec.pdf

# Drug license renewal check
python main.py pharma-drug-license
```

### 6.2 Retail

| Command | Purpose |
|---------|---------|
| `retail-pos-sync` | Sync POS transactions to Tally |
| `retail-barcodes` | Generate barcodes PDF for stock items |
| `retail-reorder-alerts` | Stock reorder alerts |
| `retail-daily-summary` | Daily sales Z-report |
| `barcodes` | Generate barcodes PDF (generic) |
| `price-list` | Generate item price list |

**Daily Z-report**

```bash
python main.py retail-daily-summary --date 2025-01-15
```

**Reorder alerts**

```bash
python main.py retail-reorder-alerts --threshold 10
```

### 6.3 Manufacturing

| Command | Purpose |
|---------|---------|
| `mfg-bom` | Manage Bill of Materials |
| `mfg-job-costing` | Job costing |
| `mfg-wip` | Work-in-Progress tracking |
| `mfg-machine-hours` | Machine-hour costing |

**Job costing example**

```bash
python main.py mfg-job-costing --job JOB-2025-001 --from 2025-01-01 --to 2025-01-31
```

### 6.4 Construction

| Command | Purpose |
|---------|---------|
| `construction-boq` | Bill of Quantities |
| `construction-ra-bill` | Generate RA bill |
| `construction-retention` | Retention tracker |
| `construction-profitability` | Project profitability |
| `construction-projects` | Construction project report |
| `construction-project-create` | Create project |

**Create a project**

```bash
python main.py construction-project-create \
    --name "Tower A - Phase 1" \
    --client "Greenfield Developers" \
    --value 50000000 \
    --start 2025-01-01 --end 2026-12-31
```

**Generate RA bill**

```bash
python main.py construction-ra-bill --project "Tower A - Phase 1" \
    --period 012025 --cumulative-percent 35
```

### 6.5 Education

| Command | Purpose |
|---------|---------|
| `edu-fee-management` | Student fee management |
| `edu-payroll` | Education staff payroll |

**Fee defaults report**

```bash
python main.py edu-fee-management --report defaults --as-on 2025-01-31
```

### 6.6 Healthcare

| Command | Purpose |
|---------|---------|
| `healthcare-billing` | Patient billing |
| `healthcare-insurance` | Insurance claims tracker |
| `healthcare-room-billing` | IPD room billing |

**Insurance claims aging**

```bash
python main.py healthcare-insurance --report aging --bucket 30,60,90
```

### 6.7 Logistics

| Command | Purpose |
|---------|---------|
| `logistics-trip-costing` | Trip costing |
| `logistics-maintenance` | Vehicle maintenance log |
| `logistics-freight-billing` | Freight billing |
| `logistics-fuel-tracking` | Fuel tracking |

**Trip profit for a vehicle**

```bash
python main.py logistics-trip-costing --vehicle MH-12-AB-1234 \
    --from 2025-01-01 --to 2025-01-31
```

### 6.8 Real Estate

| Command | Purpose |
|---------|---------|
| `realestate-rera` | RERA compliance tracker |
| `realestate-installments` | Installment tracking |
| `realestate-gst` | GST on property |
| `realestate-stamp-duty` | Stamp duty calculator |

**TDS 194-IA on property purchase**

```bash
python main.py realestate-installments --project "Skyline Residency" \
    --unit A-1201 --tds-section 194IA
```

---

## 7. Integrations Setup

The bridge supports 30+ integrations. Each is configured via environment variables in `.env` (or `.env.prod`), then tested, then used. Run `python main.py integration-status` at any time to see what is configured.

### 7.1 E-commerce

**Supported:** Flipkart, Meesho, Snapdeal, IndiaMART, TradeIndia, Amazon Seller Central.

**Environment variables (example for Flipkart)**

```
FLIPKART_CLIENT_ID=your_client_id
FLIPKART_CLIENT_SECRET=your_client_secret
FLIPKART_MARKETPLACE=flipkart
```

**Setup steps**

1. Log in to your seller portal and create an API app. Capture client ID and secret.
2. Add the credentials to `.env`.
3. Test:
   ```bash
   python main.py connector-test flipkart
   ```
4. Sync orders for a date range:
   ```bash
   python main.py ecommerce-sync --provider flipkart --from 2025-01-01 --to 2025-01-15
   ```
5. Each order becomes a Sales Voucher in Tally with proper GST treatment and HSN codes (matched against your stock items).

For Amazon, also run `python main.py amazon-marketplaces` to list supported marketplaces and `python main.py amazon-sync --marketplace IN` to sync.

### 7.2 CRM

**Supported:** Zoho CRM, Salesforce, HubSpot, Pipedrive.

**Environment variables (example for Zoho CRM)**

```
ZOHO_CLIENT_ID=...
ZOHO_CLIENT_SECRET=...
ZOHO_REFRESH_TOKEN=...
ZOHO_DC=com  # or 'in' for India datacenter
```

**Sync contacts and deals**

```bash
python main.py crm-sync --provider zoho --entity contacts
python main.py crm-sync --provider zoho --entity deals --from 2025-01-01
```

Synced contacts become Sundry Debtors ledgers in Tally. Closed-won deals become pending sales vouchers.

### 7.3 Communication

**Supported:** Telegram, Microsoft Teams, Slack, Email SMTP.

**Telegram**

1. Create a bot via `@BotFather`. Capture the bot token.
2. ```
   TELEGRAM_BOT_TOKEN=123456:ABC-DEF...
   TELEGRAM_DEFAULT_CHAT_ID=987654321
   ```
3. Send a test message:
   ```bash
   python main.py comm-send --channel telegram --message "Setup OK"
   ```

**Microsoft Teams**

Use an incoming webhook URL. In Teams, channel menu > Connectors > Incoming Webhook > Configure > copy URL.

```
TEAMS_WEBHOOK_URL=https://outlook.office.com/webhook/...
```

**Slack**

```
SLACK_BOT_TOKEN=xoxb-...
SLACK_DEFAULT_CHANNEL=#finance
```

**Email SMTP**

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=alerts@abctraders.com
SMTP_PASSWORD=app-specific-password
SMTP_FROM=alerts@abctraders.com
```

```bash
python main.py email-send --to owner@abctraders.com \
    --subject "Daily close" --body "Done."
```

### 7.4 Banking

**Supported:** RBI Account Aggregator, HDFC (Cash Management), ICICI (Corporate Banking).

**RBI Account Aggregator**

```
AA_CLIENT_ID=...
AA_CLIENT_SECRET=...
AA_SANDBOX=true  # set false in production
```

The AA flow links customer bank accounts securely and pulls statement data into Tally as Receipt vouchers. The bridge handles the consent handshake.

```bash
python main.py bank-sync --provider aa --consent-handle <handle>
```

**HDFC / ICICI**

Configure corporate banking API credentials per bank documentation. Then:

```bash
python main.py bank-sync --provider hdfc --account 1234567890 \
    --from 2025-01-01 --to 2025-01-15
```

### 7.5 Payment

**Supported:** PhonePe, Stripe, Cashfree.

```
STRIPE_SECRET_KEY=sk_live_...
PHONEPE_MERCHANT_ID=...
PHONEPE_SALT_KEY=...
PHONEPE_SALT_INDEX=1
CASHFREE_APP_ID=...
CASHFREE_SECRET_KEY=...
```

Sync settlement reports:

```bash
python main.py payment-sync --provider stripe --from 2025-01-01 --to 2025-01-31
```

Settlements become Receipt vouchers in Tally against the matching sales invoices (matched by reference number).

### 7.6 Cloud

**Supported:** AWS S3, Microsoft OneDrive, Dropbox. Used for cloud backups and document storage.

```
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_S3_BUCKET=jtech-backups
AWS_S3_REGION=ap-south-1

ONEDRIVE_CLIENT_ID=...
ONEDRIVE_CLIENT_SECRET=...
ONEDRIVE_TENANT=...

DROPBOX_ACCESS_TOKEN=...
```

Backup to cloud:

```bash
python main.py cloud-backup --provider s3 --file data/backups/latest.sqlite3.gz
python main.py cloud-list --provider s3
```

### 7.7 Government

**Supported:** GST Portal (via GSP), Income Tax Portal, MCA Portal, EPFO.

```
GST_GSP_CODE=...
GST_GSP_API_KEY=...
GST_USERNAME=...
GST_PASSWORD=...  # or OTP flow for new IRP
GST_GSTIN=29ABCDE1234F1Z5

IT_PORTAL_USER=...
IT_PORTAL_PASSWORD=...

MCA_USER=...
MCA_PASSWORD=...

EPFO_USER=...
EPFO_PASSWORD=...
```

**File a GST return**

```bash
python main.py gst-file --return-type GSTR-1 --period 012025 --submit
```

> Replace `--submit` with `--dry-run` for a trial filing that returns the JSON without submitting.

**MCA filings**

```bash
python main.py govt-portal --service mca --filing AOC-4 --period 2024-25
python main.py govt-portal --service mca --filing MGT-7 --period 2024-25
```

### 7.8 HR / Payroll

**Supported:** Keka, Zoho People, GreytHR.

```
KEKA_API_KEY=...
KEKA_DOMAIN=abctraders
ZOHO_PEOPLE_TOKEN=...
GREYTHR_API_KEY=...
GREYTHR_COMPANY_ID=...
```

Sync payroll journals:

```bash
python main.py hr-sync --provider keka --period 012025
```

Each payroll run becomes a Journal Voucher in Tally with salary heads mapped to ledgers defined in your chart of accounts.

### 7.9 Shipping

**Supported:** Delhivery, BlueDart, Ekart.

```
DELHIVERY_API_TOKEN=...
BLUEDART_LICENSE_KEY=...
EKART_PARTNER_ID=...
```

Sync courier invoices:

```bash
python main.py shipping-sync --provider delhivery --from 2025-01-01 --to 2025-01-31
```

Track a shipment:

```bash
python main.py shipping-track --provider bluedart --awb 1234567890
```

---

## 8. AI Features Usage

The bridge ships AI/ML features that work locally - no third-party AI API calls. Models are pre-trained and run in-process.

### 8.1 Natural Language Chat

Ask questions about your books in plain English. The engine translates your question to a SQL query, runs it against the SQLite cache, and returns a formatted answer.

```bash
python main.py ai-chat "show me sales last month"
python main.py ai-chat "top 5 debtors by outstanding"
python main.py ai-chat "GST liability for December 2024"
python main.py ai-chat "compare Q3 expense vs Q2"
```

Sample output:

```
Query: "show me sales last month"

Interpretation: Sum of Sales Account credits for 2024-12-01 to 2024-12-31

Result: Rs 42,87,500
  - Local sales   : Rs 35,12,000 (GST applicable)
  - Export sales  : Rs 7,75,500  (zero-rated)
  - Taxable value : Rs 35,12,000
  - CGST + SGST   : Rs 6,32,160
  - IGST          : Rs 0
```

### 8.2 Anomaly Detection

Flag vouchers that deviate from historical patterns: unusual amount, unusual party, unusual time, round-number suspicion.

```bash
python main.py ai-anomalies --from 2025-01-01 --to 2025-01-31
```

Each anomaly is scored 0-100 with reason text. Review and either approve (mark as legitimate) or refer to the audit team.

### 8.3 Cash Flow Prediction

Forecast cash position 30, 60, and 90 days ahead using receivable aging, payable aging, recurring vouchers, and historical seasonality.

```bash
python main.py ai-cashflow --horizon 90
```

Output includes:

- Expected inflows per week
- Expected outflows per week
- Projected closing balance per week
- Confidence band (low / expected / high)

### 8.4 Fraud Detection

Pattern analysis for fraud red flags: round-tripping, vendor-employee overlap, weekend entries, duplicate invoices, and split-billing to stay below approval thresholds.

```bash
python main.py ai-fraud --from 2024-04-01 --to 2025-03-31
```

### 8.5 OCR Bill Scan

Convert a bill image or PDF into a voucher. Requires Tesseract OCR installed.

**Single bill**

```bash
python main.py scan-to-tally --file bills/invoice_001.pdf --dry-run
```

The dry-run shows what the OCR detected (party, date, line items, totals, GST) and the proposed voucher. Review, then re-run without `--dry-run` to post:

```bash
python main.py scan-to-tally --file bills/invoice_001.pdf
```

**Multiple bills in one command** (the killer feature for AP teams)

```bash
python main.py scan-batch-to-tally --dir bills/january/ --dry-run
python main.py scan-batch-to-tally --dir bills/january/
```

Each bill in the directory is processed, mapped to a voucher, validated (GSTIN check, HSN match, duplicate detection), and posted. A summary report lists successes, failures, and items needing manual review.

### 8.6 Auto-categorization of Expenses

Auto-suggest the correct ledger for an expense based on vendor name and historical patterns.

```bash
python main.py ai-categorize --from 2025-01-01 --to 2025-01-31
```

Each uncategorized expense is paired with a suggested ledger and a confidence score. Apply suggestions in bulk or one by one.

### 8.7 Vendor Payment Prediction

Predict the date a vendor is likely to be paid, based on past payment cycle, current outstanding, and cash flow forecast.

```bash
python main.py ai-vendor-predict --vendor "ABC Supplier"
```

### 8.8 Budget Recommendations

```bash
python main.py ai-budget --fy 2025-26
```

Suggests a budget per ledger based on prior-year actuals, seasonality, and inflation factor.

---

## 9. Compliance Automation

The bridge keeps you ahead of statutory deadlines. Run `python main.py compliance-calendar` for a full picture.

### 9.1 Compliance Calendar

A rolling calendar of all GST, TDS, Income Tax, MCA, EPFO, and MSME due dates applicable to your entity type.

```bash
python main.py compliance-calendar --all-clients --next 30
```

Output (sample):

```
Due Date    Filing           Entity       Status
----------  ----------------  -----------  -------
2025-01-11  GSTR-1 (Dec)      ABC Traders  Pending
2025-01-15  TDS 24Q (Q3)      ABC Traders  Pending
2025-01-20  GSTR-3B (Dec)     ABC Traders  Pending
2025-01-30  ITR (Corp)        XYZ Dist.    Not Applicable (FY end)
2025-02-07  EPF (Dec)         ABC Traders  Pending
```

### 9.2 e-Invoice Generation

For B2B supplies above the turnover threshold, generate an IRN (Invoice Reference Number) and QR code via the IRP.

```bash
python main.py auto-einvoice --from 2025-01-01 --to 2025-01-31
```

Or per voucher:

```bash
python main.py auto-einvoice --voucher-id V-00123
```

You can enable **auto e-invoice on voucher save** from `Settings > e-Invoice > Auto-generate IRN for eligible vouchers`. When enabled, every Sales voucher above the threshold automatically gets an IRN within seconds of creation.

### 9.3 e-Way Bill Generation

For consignments above Rs 50,000, generate an e-Way Bill.

```bash
python main.py auto-einvoice --voucher-id V-00123 --eway --vehicle MH12AB1234
```

The bridge supports Part-B update (vehicle number, transporter) and extension.

### 9.4 GSTR-2B Reconciliation Dashboard

Reconcile auto-drafted GSTR-2B (from suppliers) with your purchase register.

```bash
python main.py gst-recon-dashboard
```

The dashboard shows matched invoices, mismatches (rate, value, GSTIN), invoices in 2B but not in books, and invoices in books but not in 2B. Use it monthly to claim accurate ITC.

### 9.5 GST Return Filing

| Return | Command | Frequency |
|--------|---------|-----------|
| GSTR-1 | `gst-file --return-type GSTR-1 --period MMYYYY` | Monthly |
| GSTR-3B | `gst-file --return-type GSTR-3B --period MMYYYY` | Monthly |
| GSTR-9 | `gst-file --return-type GSTR-9 --period YYYY` | Annual |
| GSTR-9C | `gst-file --return-type GSTR-9C --period YYYY` | Annual (reconciliation) |

Always run with `--dry-run` first.

### 9.6 TDS Quarterly Returns

| Return | Coverage |
|--------|----------|
| 24Q | TDS on salary |
| 26Q | TDS on non-salary payments to residents |
| 27Q | TDS on payments to non-residents |

```bash
python main.py govt-portal --service it --filing 24Q --period Q3-2025
```

Generates the return file in the prescribed format and uploads via the TRACES API.

### 9.7 GSTR-9 Annual Return

Pre-populated from your monthly GSTR-1 and GSTR-3B filings through the year. Review and submit by 31 December following the financial year.

### 9.8 MCA Filings

| Filing | Purpose | Due |
|--------|---------|-----|
| AOC-4 | Financial statements | 30 days from AGM |
| MGT-7 | Annual return | 60 days from AGM |
| ADT-1 | Auditor appointment | 15 days from AGM |

```bash
python main.py govt-portal --service mca --filing AOC-4 --period 2024-25
```

### 9.9 Income Tax Computation

Compute taxable income and tax liability for the company.

```bash
python main.py income-tax --fy 2024-25
```

### 9.10 MSME Returns

For buyers dealing with MSME suppliers, file MSME-1 (half-yearly) listing dues outstanding beyond 45 days.

```bash
python main.py govt-portal --service msme --filing MSME-1 --period H2-2024-25
```

---

## 10. Write to Tally

This is where the bridge moves from read-only reporting to active bookkeeping. All write commands accept `--dry-run` to preview without posting.

### 10.1 Single Voucher

```bash
python main.py write-voucher \
    --type payment \
    --date 2025-01-15 \
    --narration "Payment to ABC Supplier against bill B-001" \
    --debit "ABC Supplier" 50000 \
    --credit "HDFC Bank" 50000 \
    --cheque-no 123456
```

Expected output:

```
Voucher created in Tally.
  Voucher ID : V-00124
  Type       : Payment
  Date       : 2025-01-15
  Amount     : Rs 50,000.00
  Status     : Posted
```

### 10.2 Single Ledger

```bash
python main.py write-ledger \
    --name "New Supplier Ltd" \
    --group "Sundry Creditors" \
    --opening 0 \
    --gst-in "29NEWSP1234F1Z5"
```

### 10.3 Single Stock Item

```bash
python main.py write-stock-item \
    --name "Widget A" \
    --group "Finished Goods" \
    --uom "Nos" \
    --hsn "8517" \
    --rate 100 \
    --gst-percent 18
```

### 10.4 Batch from Excel

Prepare an Excel file using the template:

```bash
python main.py import-template --output template.xlsx
```

Fill the template (one row per voucher) and import directly into Tally:

```bash
python main.py excel-to-tally --file vouchers.xlsx --dry-run
python main.py excel-to-tally --file vouchers.xlsx
```

A summary report lists posted vouchers, validation errors, and duplicates skipped.

### 10.5 From OCR

Covered in section 8.5. Recap:

```bash
python main.py scan-to-tally --file invoice.pdf
python main.py scan-batch-to-tally --dir bills/january/
```

### 10.6 From Amazon Seller Central / POS

```bash
python main.py amazon-sync --marketplace IN --from 2025-01-01 --to 2025-01-31
python main.py pos-sync --provider shopify --date 2025-01-15
```

Each Amazon order becomes a Sales voucher with proper marketplace fee, TCS, and GST treatment.

### 10.7 From Bank Statement

```bash
python main.py bank-to-tally --file statement.csv --account "HDFC Bank"
```

Each credit in the statement becomes a Receipt voucher; each debit becomes a Payment voucher. The bridge auto-matches narration text to known ledgers using fuzzy matching plus the AI auto-categorization engine.

### 10.8 Recurring Vouchers

Define a recurring template (rent, salary, retainer, lease EMI):

```bash
python main.py recurring-create \
    --type payment \
    --name "Office Rent" \
    --debit "Rent Payable" 50000 \
    --credit "HDFC Bank" 50000 \
    --frequency monthly \
    --start 2025-04-01 \
    --end 2026-03-31 \
    --day-of-month 5
```

Generate due vouchers in one command:

```bash
python main.py recurring-run --as-on 2025-01-05
```

List templates:

```bash
python main.py recurring-list
```

### 10.9 Cancel a Voucher

If you posted the wrong voucher, cancel it (does not delete - marks as cancelled in Tally for audit):

```bash
python main.py cancel-voucher --voucher-id V-00124 --reason "Wrong party"
```

---

## 11. Reports Catalog

Every report supports `--json` for piping and `--excel` for export. Default output is a formatted table on screen.

### 11.1 Core Financial Statements

| Report | Command | Purpose |
|--------|---------|---------|
| Trial Balance | `trial-balance` | Debit/Credit balance per ledger/group |
| Profit & Loss | `profit-loss` | Income statement for a period |
| Balance Sheet | `balance-sheet` | As-on financial position |
| Cash Flow | `cash-flow` | Cash inflows/outflows by activity |
| Comparative P&L | `comparative-pl` | Side-by-side two periods |
| Budget vs Actual | `budget-variance` | Variance per ledger |
| Financial Statements (ICAI/Schedule III) | `financial-statements` | Schedule III formatted |
| Ratio Analysis | `ratio-analysis` | Current ratio, debt-equity, etc. |
| MIS Dashboard | `mis-dashboard` | KPI cards and trend charts |

### 11.2 Day Book and Ledger

| Report | Command |
|--------|---------|
| Day Book | `day-book --from --to` |
| Ledger Statement | `ledger-statement --ledger <name>` |
| Edit Log | `edit-log --voucher-id <id>` |
| Audit Log | `audit-log --limit <n>` |

### 11.3 GST Reports

| Report | Command |
|--------|---------|
| GST Summary | `gst-summary` |
| GSTR-1 (draft) | `gst-file --return-type GSTR-1 --dry-run` |
| GSTR-3B (draft) | `gst-file --return-type GSTR-3B --dry-run` |
| GSTR-2B Reconciliation | `gst-recon-dashboard` |
| GSTIN Validation | `validate-gstin <gstin>` |
| Batch GSTIN Validation | `validate-gstin-batch --file gstins.txt` |

### 11.4 Aging

| Report | Command |
|--------|---------|
| Aging (debtors/creditors) | `aging --as-on <date>` |
| Bill-wise Outstanding | `bill-wise-outstanding` |
| Stock Ageing | `stock-ageing` |

### 11.5 Bank and Reconciliation

| Report | Command |
|--------|---------|
| Reconciliation | `reconcile` |
| NEFT/RTGS Extraction | `neft-rtgs` |
| Bank to Tally Import | `bank-to-tally --file <csv>` |

### 11.6 Stock Reports

| Report | Command |
|--------|---------|
| Godown Transfers | `godown-transfers` |
| Godown Stock | `godown-stock` |
| Stock Ageing | `stock-ageing` |
| Barcodes PDF | `barcodes` |
| Price List | `price-list` |

### 11.7 Compliance Reports

| Report | Command |
|--------|---------|
| Compliance Calendar | `compliance-calendar` |
| Auto e-Invoice | `auto-einvoice` |
| Income Tax | `income-tax` |

### 11.8 Cost Centre and Branch

| Report | Command |
|--------|---------|
| Cost Centre P&L | `cost-centre-pl` |
| Branch P&L | `branch-pl` |
| Branch Dashboard | `branch-dashboard` |

### 11.9 Operations

| Report | Command |
|--------|---------|
| Purchase Analysis | `purchase-analysis` |
| HSN Master | `hsn-master` |
| HSN Suggest | `hsn-suggest --item <name>` |
| Cheque Print | `cheque-print --voucher-id <id>` |
| Payment Reminders | `payment-reminders` |

### 11.10 Pharma-Specific

| Report | Command |
|--------|---------|
| Batch Tracking | `batch-tracking` |
| Batch Expiry Alerts | `batch-expiry-alerts` |
| Pharma Batches (MRP) | `pharma-batches` |

---

## 12. Notifications & Alerts

The bridge pushes alerts through five channels and supports five alert categories.

### 12.1 Alert Categories

| Category | Triggers when |
|----------|---------------|
| Sync | A scheduled sync fails or finishes after a long delay |
| Voucher approval | A voucher is awaiting your approval, approved, or rejected |
| Compliance due | A statutory filing is due in 3 / 7 / 15 days |
| Anomaly detected | The AI anomaly engine flags a voucher |
| Batch expiry | A stock batch (pharma or any) is expiring in 30 / 60 / 90 days |

### 12.2 Email Notifications

Configure SMTP (section 7.3) and then subscribe to alert categories:

```bash
python main.py email-send --to owner@abctraders.com \
    --subject "Daily summary" \
    --body-file data/exports/daily.txt
```

For scheduled digests, configure the scheduler (`run-scheduler`) with email digests enabled.

### 12.3 WhatsApp Bot

A WhatsApp Business bot is available via the web dashboard at `/integrations/whatsapp/`. Pair by scanning the QR code once. Then any alert category can be routed to WhatsApp.

### 12.4 Telegram Bot

After configuring `TELEGRAM_BOT_TOKEN`, send a test:

```bash
python main.py comm-send --channel telegram --message "Test"
```

Subscribe to alert categories in `Settings > Alerts`.

### 12.5 Microsoft Teams Alerts

Configure `TEAMS_WEBHOOK_URL` (section 7.3) and post a test:

```bash
python main.py comm-send --channel teams --message "Test"
```

### 12.6 Slack Alerts

```bash
python main.py comm-send --channel slack --channel-name "#finance" --message "Test"
```

### 12.7 Push Notifications

Browser push notifications work for the PWA dashboard. Enable them under `Profile > Notifications`. Each alert category can be toggled on or off.

---

## 13. TDL Customization

Tally Definition Language (TDL) extends TallyPrime with custom fields, reports, and menus. The bridge generates, validates, and deploys TDL for you.

### 13.1 Built-in Templates

Run `python main.py tdl-templates` to list. Five templates ship out of the box:

1. **Custom UDF Report** - adds a User Defined Field to vouchers and a report to view it.
2. **GST Dashboard** - custom GST summary report with comparison.
3. **Aging Dashboard** - enhanced aging with bucket drill-down.
4. **Voucher Lock Indicator** - shows lock status in the voucher list.
5. **Bank Reconciliation Helper** - highlights unreconciled entries.

### 13.2 Generate TDL

```bash
python main.py tdl-generate --template custom-udf --name "Project Code UDF" \
    --output data/exports/project_code_udf.txt
```

### 13.3 Validate TDL Syntax

Before deploying, validate:

```bash
python main.py tdl-validate --file data/exports/project_code_udf.txt
```

Output:

```
Validating TDL syntax ...
  Lines processed : 142
  Errors          : 0
  Warnings        : 1 (unused variable 'xMenuPos')
Validation: PASS
```

### 13.4 Deploy to TallyPrime

```bash
python main.py tdl-deploy --file data/exports/project_code_udf.txt
```

This pushes the TDL into TallyPrime's `TDL` folder and loads it (requires TallyPrime Developer license on the target machine).

### 13.5 List Loaded TDLs

```bash
python main.py tdl-list
```

---

## 14. Backup & Restore

### 14.1 Local Backup

```bash
python main.py backup
```

Creates a gzipped SQLite dump at `data/backups/jtech_tally_bridge_YYYYMMDD_HHMMSS.sqlite3.gz`. Includes all masters, vouchers, audit logs, license cache, and configuration.

### 14.2 Restore

```bash
python main.py restore data/backups/jtech_tally_bridge_20250115_093000.sqlite3.gz
```

The restore stops the scheduler, replaces the active DB, runs a migration check, and re-activates the license.

### 14.3 Cloud Backup

```bash
python main.py cloud-backup --provider s3 --file data/backups/latest.sqlite3.gz
python main.py cloud-list --provider s3
```

Supported providers: AWS S3, OneDrive, Dropbox (section 7.6).

### 14.4 Scheduled Backups

Start the scheduler:

```bash
python main.py run-scheduler
```

By default, the scheduler runs:

- Voucher incremental sync: every 15 minutes
- Master sync: every 6 hours
- Local backup: daily at 02:00
- Cloud backup: daily at 02:30 (if configured)
- Compliance calendar refresh: daily at 06:00

Schedule a periodic master sync explicitly:

```bash
python main.py schedule-sync --frequency 6h
```

---

## 15. Troubleshooting

### 15.1 TallyPrime Connection Issues

**Symptom:** `connector-test tally` returns `FAIL`.

**Checks**

1. Is TallyPrime running on the target machine?
   - On the Tally machine, open Task Manager and verify `TallyPrime.exe` is running.
2. Is the Gateway Server active?
   - In TallyPrime: `F1 > Settings > Connectivity > TallyPrime as Server` - set to **Active**.
3. Is the port correct?
   - Default is 9000. Confirm in TallyPrime connectivity settings.
4. Is the firewall open?
   - On Windows: `Control Panel > Windows Defender Firewall > Advanced Settings > Inbound Rules`. Add a rule allowing TCP port 9000 from the bridge machine IP.
5. From the bridge machine, test raw HTTP:
   ```bash
   curl http://<tally-host>:9000
   ```
   You should see an XML response.

**Resolution matrix**

| Error | Likely cause | Fix |
|-------|--------------|-----|
| `Connection refused` | Tally not running or Gateway inactive | Start Tally, enable Gateway |
| `Connection timed out` | Firewall blocking port | Add firewall rule for 9000 |
| `HTTP 500` | Tally crashed mid-request | Restart TallyPrime |
| `XML parse error` | Non-XML response (proxy / captive portal) | Bypass proxy for Tally host |

### 15.2 License Activation Errors

| Error message | Likely cause | Fix |
|---------------|--------------|-----|
| `License signature verification failed` | File tampered, wrong key, or outdated public key in app | Re-issue license via support |
| `Trial has already been started` | One trial per installation already used | Activate a paid license |
| `License expired beyond grace period` | 365 + 7 days elapsed | Renew via support |
| `Feature requires Pro tier` despite having license | License deactivated or expired | Run `license-info`, re-activate |

### 15.3 OCR Not Working

The OCR features require **Tesseract OCR** installed on the system PATH.

**Linux (Ubuntu / Debian)**

```bash
sudo apt-get install tesseract-ocr
sudo apt-get install tesseract-ocr-eng tesseract-ocr-hin  # English + Hindi
tesseract --version
```

**Windows**

1. Download the installer from the official Tesseract GitHub releases.
2. Install to `C:\Program Files\Tesseract-OCR\`.
3. Add `C:\Program Files\Tesseract-OCR\` to the system PATH.
4. Restart your terminal and run `tesseract --version` to verify.

**Verify from the bridge**

```bash
python main.py scan-to-tally --file sample.pdf --dry-run
```

If Tesseract is missing, you will see `OCR engine not found` in the output.

### 15.4 Integration Setup Failures

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `connector-test <provider>` returns FAIL | Missing or wrong env vars | Run `integration-status`, fill missing vars in `.env`, restart |
| OAuth flow does not complete | Browser not opened / wrong redirect URI | Copy the redirect URI exactly as shown in `Settings > Integrations` |
| Rate limit (HTTP 429) | Too many requests per minute | Reduce frequency; the scheduler auto-backs-off |
| Token expired | Refresh token missing or revoked | Re-run OAuth consent |

### 15.5 Sync Failures (XML Parse Errors)

| Symptom | Fix |
|---------|-----|
| `XML parse error at line N` | TallyPrime Gateway returned a non-XML response. Restart TallyPrime. |
| `Unexpected EOF in stream` | Network interrupted mid-sync. Re-run `read-vouchers` - it is incremental. |
| `Duplicate voucher rejected` | A voucher with the same GUID exists in Tally. Run `detect-duplicates` to identify and `cancel-voucher` to resolve. |
| `Ledger does not exist` | You are writing a voucher with a ledger name not present in Tally. Run `write-ledger` first, or use `excel-to-tally --auto-create-ledgers`. |

### 15.6 Common Error Messages

| Message | Meaning | Action |
|---------|---------|--------|
| `Feature requires Pro tier` | Your tier does not include this feature | Upgrade tier or use a different command |
| `Voucher locked` | Voucher is in a locked period | Unlock with `voucher-unlock` or extend lock date |
| `Permission denied: reports` | Your user role lacks permission | Ask admin to `grant-permission` |
| `Database is locked` | Another process holds the SQLite lock | Stop duplicate `runserver` or `run-scheduler` instances |
| `TallyPrime not reachable` | Gateway inactive or firewall issue | See section 15.1 |

---

## 16. Keyboard Shortcuts & Tips

### 16.1 CLI Tips

- **Pipe to Excel**: most reports accept `--json` then pipe to `export-excel`:
  ```bash
  python main.py trial-balance --json | python main.py export-excel --name TB
  ```
- **Combine with shell tools**:
  ```bash
  python main.py list-companies | grep "Traders"
  python main.py day-book --json | jq '.entries | length'
  ```
- **Set the active company once per session**: most terminals let you alias:
  ```bash
  alias sel="python main.py select-company"
  sel 1
  ```
- **Dry-run before write**: every write command supports `--dry-run`. Use it.
- **Verbose logging**: add `--verbose` or set `LOG_LEVEL=DEBUG` in `.env`.

### 16.2 Web Dashboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `g` then `h` | Go to Home |
| `g` then `r` | Go to Reports |
| `g` then `v` | Go to Vouchers |
| `g` then `i` | Go to Integrations |
| `g` then `c` | Go to Compliance |
| `g` then `a` | Go to AI |
| `/` | Focus the search bar |
| `?` | Show full shortcut help |
| `c` | Open the company switcher |
| `n` then `v` | New voucher |

### 16.3 Quick Workflows

| Workflow | One-liner |
|----------|-----------|
| Morning sync | `python main.py read-vouchers && python main.py data-freshness` |
| Month-end close | `python main.py read-all-vouchers && python main.py trial-balance --excel` |
| Bulk bill scan | `python main.py scan-batch-to-tally --dir bills/` |
| Send reminders | `python main.py payment-reminders --aging-bucket 60+` |
| Backup + cloud | `python main.py backup && python main.py cloud-backup --provider s3 --file $(ls -t data/backups/*.gz \| head -1)` |

---

## 17. FAQ

**Q1. Can I use the bridge without TallyPrime running?**

No. The bridge needs an active TallyPrime instance with the Gateway Server enabled on port 9000 (or your configured port). Without TallyPrime, you can only view previously-synced cached data. Writes require a live TallyPrime.

**Q2. Does the bridge modify Tally data?**

Only when you explicitly run a write command (`write-voucher`, `write-ledger`, `write-stock-item`, `excel-to-tally`, `scan-to-tally`, `scan-batch-to-tally`, `bank-to-tally`, `amazon-sync`, `pos-sync`, `recurring-run`, `cancel-voucher`). Read commands never modify Tally. Every write is logged in the audit log.

**Q3. Is data stored in the cloud?**

No. All data is stored locally in a SQLite database at `data/jtech_tally_bridge.sqlite3`. Cloud backup is optional and only enabled if you configure S3, OneDrive, or Dropbox credentials.

**Q4. Can I sync multiple Tally companies?**

Yes. The Free tier supports one company. Pro supports three. Business supports ten. Enterprise supports unlimited. Run `sync-companies` to discover them and `select-company <id>` to switch.

**Q5. What is the difference between dry-run and write?**

`--dry-run` validates the request and shows what would be posted (the proposed voucher, ledger, or stock item) without actually posting to Tally. Always run dry-run first when you are unsure.

**Q6. How do I undo a wrong voucher?**

Use `cancel-voucher --voucher-id <id> --reason "..."`. The voucher is marked as cancelled in Tally (not deleted) so the audit trail is preserved. If you need to repost, create a fresh voucher.

**Q7. Is the bridge GSTN compliant?**

Yes. The e-invoice integration uses the official IRP APIs. e-Way bill generation uses the NIC portal APIs. GSTR-1 and GSTR-3B filing uses GSP (GST Suvidha Provider) APIs. The bridge adheres to the latest GSTN specifications.

**Q8. Can I use the bridge on a Mac?**

Yes. Python 3.11+ runs on macOS. Tesseract OCR is available via Homebrew (`brew install tesseract`). The only constraint is that TallyPrime must be reachable over the network from the Mac - typically TallyPrime runs on a Windows machine on the same LAN.

**Q9. How often should I sync?**

For active bookkeeping, every 15 minutes is the default scheduled cadence. For reporting-only use, once a day is sufficient. For audit and compliance, run a full `read-all-vouchers` at month-end.

**Q10. Does the bridge support multi-currency?**

Yes. Tally's native multi-currency support is preserved. Vouchers with foreign currency come through with the original amount and the INR equivalent. Reports display in INR by default with a toggle to the original currency.

**Q11. Can I export to Tally from a CSV instead of Excel?**

Yes. `excel-to-tally --file data.csv` works for CSV. The column structure must match the template generated by `import-template`.

**Q12. How does the AI chat work? Does it send my data anywhere?**

No. The AI features run locally using pre-trained models bundled with the bridge. No vendor API calls are made. Your books never leave your machine.

**Q13. What happens if my license expires mid-month?**

The license has a 7-day grace period with full functionality. After grace, the app reverts to Free tier (one company, three months voucher history). Your data is never lost - renew the license and all features resume.

**Q14. Can two users use the bridge at the same time?**

The Free and Pro tiers allow one user. Business allows five. Enterprise allows unlimited. For simultaneous access, run the web dashboard behind Gunicorn with multiple workers.

**Q15. How do I move the bridge to a new machine?**

1. Run `python main.py backup`.
2. Copy the backup file plus the `.env` file to the new machine.
3. Install Python 3.11+ and `pip install -r requirements.txt`.
4. Run `python main.py restore <backup-file>`.
5. Run `python main.py license-info` to confirm the license is intact (it is locked to the original machine fingerprint - if it fails, contact support with the new fingerprint).

**Q16. How do I upgrade to a newer version of the bridge?**

1. Run `python main.py backup`.
2. Pull the new release (or unzip the archive over the existing directory).
3. `pip install -r requirements.txt` (in case of new dependencies).
4. `python manage.py migrate` (auto-migrates the schema).
5. `python main.py license-info` to verify.

**Q17. Can I integrate with my own custom system?**

Yes. The REST API exposes 101 endpoints (see `web/api/views.py`). Use the webhooks system to receive push events: `python main.py webhooks-register --url https://your-system/hook --event voucher.created`.

**Q18. Does the bridge work offline?**

For reads, the dashboard PWA caches the last sync so you can browse reports offline. Writes queue locally and replay when TallyPrime connectivity returns. AI features work offline. External integrations obviously require internet.

---

## 18. Glossary

### Accounting Terms

| Term | Definition |
|------|------------|
| **Aging** | Classification of receivables/payables into time buckets (0-30, 31-60, 61-90, 90+ days) |
| **BOM** | Bill of Materials - the recipe of inputs for a manufactured product |
| **BOQ** | Bill of Quantities - itemized list of materials, labor, and costs in construction |
| **B2B / B2C** | Business-to-Business / Business-to-Consumer supply classification under GST |
| **Cost Centre** | A unit within an organization to which costs can be allocated |
| **Credit Note** | Voucher reducing a buyer's payable, typically for returns or post-sale discount |
| **Debit Note** | Voucher increasing a buyer's payable, typically for additional charges |
| **Day Book** | Chronological list of all vouchers for a date range |
| **GSTR** | GST Return - periodic filing of GST details (GSTR-1, GSTR-3B, GSTR-2B, GSTR-9) |
| **GSTIN** | Goods and Services Tax Identification Number (15 characters) |
| **HSN** | Harmonized System of Nomenclature - GST commodity code |
| **IRN** | Invoice Reference Number - mandatory for e-invoice |
| **ITC** | Input Tax Credit - GST paid on purchases, creditable against output tax |
| **Journal** | Voucher type for non-cash, non-bank accounting entries |
| **Ledger** | Account in the books representing a party, asset, liability, income, or expense |
| **MIS** | Management Information System - dashboards and KPIs |
| **RCM** | Reverse Charge Mechanism - recipient pays GST instead of supplier |
| **RA Bill** | Running Account Bill - construction progress billing |
| **Reconciliation** | Matching two sets of records (e.g., bank vs books, GSTR-2B vs purchase register) |
| **Retention** | Percentage of payment withheld until project completion (construction) |
| **Schedule III** | Format prescribed by ICAI for financial statements presentation |
| **TDS** | Tax Deducted at Source - deducted by payer before paying the payee |
| **TCS** | Tax Collected at Source - collected by seller from buyer |
| **Trial Balance** | List of all ledger balances to verify total debits equal total credits |
| **UDF** | User Defined Field - custom field added via TDL |
| **WIP** | Work-in-Progress - partially completed manufactured goods |

### Technical Terms

| Term | Definition |
|------|------------|
| **CLI** | Command Line Interface - text-based interaction with the bridge |
| **Connector** | Adapter that reads from / writes to an external accounting system |
| **CREATE XML** | TallyPrime's XML envelope for writing masters and vouchers |
| **Dry-run** | Mode that validates and previews without writing to Tally |
| **e-Way Bill** | Electronic document for movement of goods above Rs 50,000 |
| **GSP** | GST Suvidha Provider - intermediary between taxpayer and GSTN |
| **IRP** | Invoice Registration Portal - issues IRN for e-invoices |
| **JSON** | JavaScript Object Notation - machine-readable output format (`--json`) |
| **PWA** | Progressive Web App - installable web app with offline support |
| **REST API** | HTTP-based API for programmatic access |
| **SQLite** | Embedded file-based database used by the bridge |
| **TDL** | Tally Definition Language - TallyPrime's customization language |
| **TALLYREQUEST=EXPORT** | TallyPrime HTTP command to read data |
| **Webhook** | HTTP callback - the bridge pushes events to your URL |
| **WhatsApp Bot** | Automated WhatsApp account for alerts and queries |

### Compliance Acronyms

| Acronym | Meaning |
|---------|---------|
| **AOC-4** | MCA filing for financial statements |
| **MGT-7** | MCA filing for annual return |
| **ADT-1** | MCA filing for auditor appointment |
| **24Q** | TDS return for salary |
| **26Q** | TDS return for non-salary (resident) |
| **27Q** | TDS return for non-resident payments |
| **MSME-1** | Half-yearly return for dues to MSME suppliers |
| **EPFO** | Employees' Provident Fund Organisation |
| **RERA** | Real Estate (Regulation and Development) Act |
| **NIC** | National Informatics Centre (hosts e-Way bill and IRP portals) |

---

## Get Support

If you need help beyond this manual, reach out through any of the channels below.

| Channel | Contact | Best for |
|---------|---------|----------|
| Email support | support@jtech-tally-bridge.example.com | License issues, bugs, feature requests |
| Sales | sales@jtech-tally-bridge.example.com | Upgrades, volume discounts, demos |
| Documentation portal | https://docs.jtech-tally-bridge.example.com | Detailed API docs, tutorials |
| Community forum | https://community.jtech-tally-bridge.example.com | Peer advice, recipes, integration tips |
| WhatsApp support | +91-XXXXXXXXXX (Enterprise customers) | Urgent production issues |
| Phone support | +91-XXXXXXXXXX (Enterprise customers, 24x7) | Critical outages |

**When reporting an issue, please include**

1. Your machine fingerprint - run `python main.py license-info` and copy it.
2. Your license ID (if you have an active license).
3. The exact command you ran, including all arguments.
4. The full error output.
5. The contents of `data/jtech_tally_bridge.log` for the time of the issue.
6. Your TallyPrime version and the bridge version (`python main.py --version`).

**Before contacting support, please**

- Check the relevant section of this manual.
- Run `python main.py integration-status` and `python main.py license-info`.
- Try the command with `--dry-run` if applicable.
- Restart TallyPrime and re-run the failing command.

We aim to respond to email support within one business day for Pro customers, within four hours for Business, and within one hour for Enterprise. Community forum responses are typically faster thanks to active practitioner members.

---

*End of User Manual. This document is maintained alongside the product. For the latest version, see the documentation portal.*
