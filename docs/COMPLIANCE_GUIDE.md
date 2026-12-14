# JTech Tally Bridge — Compliance Guide

A practical compliance officer's guide to using JTech Tally Bridge for GST,
TDS, MCA, Income Tax, MSME, and Equalisation Levy workflows.

This manual covers the compliance modules in `compliance/` and the related
CLI commands and API endpoints. For installation and general usage, see the
[User Manual](USER_MANUAL.md). For deployment, see the
[Deployment Guide](DEPLOYMENT_GUIDE.md).

---

## Table of Contents

1. [Compliance Calendar](#1-compliance-calendar)
2. [GST Compliance](#2-gst-compliance)
3. [TDS Compliance](#3-tds-compliance)
4. [GSTR-9 Annual Return](#4-gstr-9-annual-return)
5. [GSTR-9C Reconciliation](#5-gstr-9c-reconciliation)
6. [GSTR-2B Reconciliation](#6-gstr-2b-reconciliation)
7. [MCA Filings](#7-mca-filings)
8. [Income Tax](#8-income-tax)
9. [MSME Returns](#9-msme-returns)
10. [Equalisation Levy](#10-equalisation-levy)
11. [Audit Trail](#11-audit-trail)
12. [Tier Requirements](#12-tier-requirements)

---

## 1. Compliance Calendar

JTech Tally Bridge ships a built-in compliance calendar that surfaces
upcoming statutory due dates. Run:

```bash
python main.py compliance-calendar
```

| Frequency | Return | Due Date |
|-----------|--------|----------|
| Monthly | GSTR-1 (turnover > ₹1.5 cr) | 11th of next month |
| Monthly | GSTR-3B | 20th of next month |
| Monthly | TDS deposit | 7th of next month |
| Monthly | PF challan | 15th of next month |
| Monthly | ESI contribution | 15th of next month |
| Quarterly | TDS return 24Q/26Q/27Q | Last day of month after quarter end |
| Quarterly | GSTR-2B (auto-drafted) | 12th of next month |
| Half-yearly | MSME-1 | 30 April (Oct-Mar) and 30 October (Apr-Sep) |
| Half-yearly | DPT-3 | 29 June |
| Annual | GSTR-9 (turnover > ₹2 cr) | 31 December of next FY |
| Annual | GSTR-9C (turnover > ₹2 cr, audit) | 31 December of next FY |
| Annual | ITR (individual) | 31 July |
| Annual | ITR (company, non-transfer pricing) | 31 October |
| Annual | ITR (company, transfer pricing) | 30 November |
| Annual | MCA AOC-4 (financials) | 30 days from AGM |
| Annual | MCA MGT-7 (annual return) | 60 days from AGM |
| Event-based | MCA ADT-1 (auditor appointment) | 15 days from AGM |
| Event-based | MCA MGT-14 (board resolution) | 30 days from resolution |

The scheduler runs a daily check at 09:00 IST and pushes notifications for
any item due within 7 days. Configure alert channels (Email, Telegram,
Slack, MS Teams) via the [Admin Manual](ADMIN_MANUAL.md).

---

## 2. GST Compliance

### 2.1 e-Invoice (IRN generation)

Required for businesses with turnover > ₹5 crore (extended periodically by
GSTN). Generates Invoice Reference Number (IRN) and QR code via the IRP
(Invoice Registration Portal).

```bash
# Generate IRN for a single invoice
python main.py generate-einvoice --voucher-number SALES-001

# Auto-generate IRN when voucher is saved in Tally (background)
python main.py auto-einvoice --enable

# Cancel an IRN
python main.py cancel-einvoice --irn <irn-number>
```

Module: `compliance/einvoice.py` — full IRP API client with auth, IRN
generation, cancellation, and QR code download.

### 2.2 e-Way Bill

Required for movement of goods > ₹50,000 in value. Generated via NIC
(National Informatics Centre) portal.

```bash
# Generate e-Way Bill for an invoice
python main.py generate-ewaybill --voucher-number SALES-001

# Extend validity (before expiry)
python main.py extend-ewaybill --ewb-number <number> --reason "transit delay"

# Cancel e-Way Bill
python main.py cancel-ewaybill --ewb-number <number> --reason "goods not moved"
```

Module: `compliance/eway_bill.py` — NIC API client with auth, generation,
cancellation, and extension.

### 2.3 GSTR-1 (Outward supplies)

Monthly return of all outward supplies (sales). Aggregated from sales
vouchers in the bridge.

```bash
python main.py report-gstr1 --month 11 --year 2024
python main.py export-excel gstr1 --month 11 --year 2024 --output gstr1_112024.xlsx
```

### 2.4 GSTR-3B (Summary return)

Monthly summary return showing tax liability and ITC claimed.

```bash
python main.py report-gstr3b --month 11 --year 2024
```

### 2.5 GST return filing (push to portal)

Push prepared GSTR-1 or GSTR-3B data directly to the GST portal via API.
Requires GST portal API credentials.

```bash
python main.py file-gstr1 --month 11 --year 2024
python main.py file-gstr3b --month 11 --year 2024
```

Module: `compliance/gst_filing.py`

### 2.6 GST summary

Quick dashboard of GST liability vs ITC for a period.

```bash
python main.py report-gst-summary --from 2024-04-01 --to 2025-03-31
```

---

## 3. TDS Compliance

### 3.1 TDS deduction tracking

The bridge extracts TDS deducted from payment vouchers by section (194C,
194J, 194I, 194H, 194Q, etc.).

```bash
python main.py tds-register --from 2024-04-01 --to 2025-03-31
```

### 3.2 Quarterly return generation (24Q, 26Q, 27Q)

Generate TRACES-format quarterly returns:

| Return | Applicability | Due Date |
|--------|---------------|----------|
| 24Q | TDS on salary | Last day of month after quarter end |
| 26Q | TDS on non-salary (residents) | Last day of month after quarter end |
| 27Q | TDS on non-residents | Last day of month after quarter end |

```bash
# Generate 26Q for Q1 of FY 2024-25
python main.py tds-return --quarter Q1 --fy 2024-25 --type 26Q --json deductees.json

# Generate 24Q for Q4 (salary)
python main.py tds-return --quarter Q4 --fy 2024-25 --type 24Q --json salary_deductees.json
```

The deductees JSON should contain:

```json
[
  {
    "deductee_pan": "ABCPE1234F",
    "deductee_name": "Rahul Sharma",
    "section": "194C",
    "payment_amount": 150000,
    "tds_deducted": 1500,
    "tds_deposited": 1500,
    "challan_bsr": "1234567",
    "challan_serial": "001",
    "challan_date": "2024-07-15"
  }
]
```

Module: `compliance/tds_returns.py` (699 lines) — full TRACES-compatible
generator with:
- PAN validation (regex `^[A-Z]{5}[0-9]{4}[A-Z]$`)
- Higher rate (20%) flagging when PAN is missing
- Challan aggregation by BSR + serial + date
- Section-wise summary
- Late fee computation (₹200/day for 24Q max ₹5,000; ₹100/day for 26Q/27Q
  max ₹10,000)
- 24Q Annexure I (salary summary) + Annexure II (quarterly breakup)
- 27Q surcharge + 4% cess handling

### 3.3 TDS deposit challan tracking

Track BSR code, serial number, and deposit date for each challan. Required
when filing returns.

---

## 4. GSTR-9 Annual Return

Annual reconciliation return (due 31 December of next FY for businesses with
turnover > ₹2 crore).

```bash
# Generate GSTR-9 with monthly data
python main.py gstr9 --fy 2024-25 --json monthly_data.json

# Generate template (empty structure for manual fill)
python main.py gstr9 --fy 2024-25
```

Module: `compliance/gstr9.py` (791 lines) — generates all 13 sections:

- Part I: Basic info (GSTIN, legal name, trade name, FY)
- Section 4: Annual outward supplies (4A B2B, 4B B2C, 4C Exports, 4D NIL
  rated, 4E Non-GST, 4F Total)
- Section 5: Annual inward supplies (5A ITC availed, 5B Reversal, 5C Total)
- Section 6: ITC details (6A per GSTR-3B, 6B availed, 6C reversed, 6D
  closing balance)
- Section 7: Tax paid (7A Output tax, 7B Tax paid, 7C Late fee)
- Section 8: Interest and late fee
- Section 9: Refunds claimed
- Sections 10-11: HSN summary of outward + inward
- Sections 12-13: Demand and other adjustments

The module aggregates 12 monthly data dicts into annual totals and flags
reconciliation deltas between GSTR-1 annual, GSTR-3B ITC, and GSTR-9 totals.

---

## 5. GSTR-9C Reconciliation

Reconciliation statement between GSTR-9 and audited financial statements.
Mandatory for businesses with turnover > ₹2 crore (along with GSTR-9).

```bash
python main.py gstr9c --fy 2024-25
```

Module: `compliance/gstr9c.py` (518 lines) — generates:

- **Part A — Reconciliation**:
  - Annual turnover per audited P&L vs turnover declared in GSTR-9
  - Taxable turnover reconciliation (non-GST, exempt, export breakup)
  - ITC reconciliation per tax head (IGST, CGST, SGST, cess)
  - Output tax reconciliation
  - Summary block with discrepancy categorization:
    - `matched` (difference ≤ ₹1,000)
    - `minor_discrepancy` (₹1,000 - ₹1,00,000)
    - `major_discrepancy` (> ₹1,00,000)

- **Part B — Certification**:
  - CA certifier details (name, membership number, FRN, UDIN)
  - Date and place of signing
  - Observations list
  - Declaration text

The module flags mandatory-filing threshold (₹2 crore turnover) and
generates suggested remediation actions for each discrepancy category.

---

## 6. GSTR-2B Reconciliation

GSTR-2B is the auto-drafted ITC statement from the GST portal (vendor-side
GSTR-1 data). Reconciliation against purchase register is critical for ITC
claim accuracy.

### 6.1 Download GSTR-2B

Download the JSON file from the GST portal:

1. Login to https://www.gst.gov.in
2. Returns → Returns Dashboard → Select period
3. GSTR-2B → "Download GSTR-2B (JSON)"
4. File format: `GST2B_<gstin>_<month>.json`

### 6.2 Import and reconcile

```bash
# Import GSTR-2B JSON
python main.py gstr2b-import /path/to/GST2B_27ABCDE1234F1Z5_112024.json

# Reconcile against purchase vouchers
python main.py gstr2b-reconcile \
  --json /path/to/gstr2b_parsed.json \
  --purchases /path/to/purchase_vouchers.json
```

### 6.3 Reconciliation categories

Module: `compliance/gstr2b_import.py` (807 lines) parses all CBIC 2B blocks
(b2b, b2ba, cdnr, cdnra, nil, itcavl, imprc) and produces a 4-way
reconciliation:

| Category | Meaning | Action |
|----------|---------|--------|
| **matched** | 2B invoice matches a purchase voucher in books (within ±2 days date, ±₹1 amount tolerance) | No action — ITC safe to claim |
| **mismatched_amount** | 2B invoice found but amounts differ | Verify and amend either 2B or books before claiming ITC |
| **missing_in_books** | 2B invoice has no matching purchase voucher | Record the purchase in books, or confirm goods/services not received |
| **missing_in_2b** | Purchase voucher has no matching 2B entry | Vendor has not filed GSTR-1 or filed with wrong GSTIN — follow up |

The reconciliation summary includes:
- Total 2B invoices vs total purchase vouchers
- Match rate %
- Total ITC claimed vs total ITC eligible
- Suggested actions per category

This is the **killer compliance feature** — mismatches between 2B and
purchase register are the #1 cause of ITC reversal notices from GST
department.

---

## 7. MCA Filings

Ministry of Corporate Affairs filings for companies (registered under
Companies Act, 2013).

### 7.1 CIN validation

```bash
python main.py govt-portal mca_portal validate_cin --cin U12345MH2022PTC123456
```

Validates the 21-character CIN format:
- Position 1: Listing status (U=Unlisted, L=Listed, P=Private)
- Positions 2-6: Year prefix
- Positions 7-8: State code (MH, DL, KA, etc.)
- Positions 9-10: Industry code
- Positions 11-14: Incorporation year
- Positions 15-21: Sequence number

### 7.2 Filings due tracker

```bash
python main.py govt-portal mca_portal filings_due --cin U12345MH2022PTC123456
```

Returns list of annual and event-based filings due:

**Annual filings:**
| Form | Purpose | Due Date | Late Fee |
|------|---------|----------|----------|
| AOC-4 | Financial statements | 30 days from AGM | ₹100/day, max ₹10L (small co) / ₹100L (others) |
| MGT-7 | Annual return | 60 days from AGM | ₹100/day, max ₹50K (small co) / ₹500K (others) |
| ADT-1 | Auditor appointment | 15 days from AGM | Flat fee |

**Event-based filings:**
| Form | Purpose | Due Date |
|------|---------|----------|
| MGT-14 | Board resolution | 30 days from resolution |
| DIR-12 | Director changes | 30 days from event |
| SH-7 | Increase in share capital | 30 days |
| SH-8 | Buy-back of shares | 30 days |
| CHG-1 | Creation of charge | 30 days |
| CHG-9 | Modification of charge | 30 days |

Module: `integrations/government.py` — `MCAPortal` class. Note: MCA portal
does not have a public API; actual filing requires web login.

---

## 8. Income Tax

### 8.1 PAN verification

```bash
python main.py govt-portal it_portal verify_pan --pan ABCPE1234F
```

Returns:
- Format validity (5 letters + 4 digits + 1 letter, 4th char indicates type)
- Holder type based on 4th character:
  - P = Individual
  - C = Company
  - H = HUF (Hindu Undivided Family)
  - F = Firm
  - A = AOP (Association of Persons)
  - T = Trust
  - B = Body of Individuals
  - L = Local Authority
  - J = Artificial Juridical Person
  - G = Agency

### 8.2 ITR status check

```bash
python main.py govt-portal it_portal itr_status
```

### 8.3 Form 26AS download instructions

Form 26AS is the Tax Credit Statement showing TDS deducted against your PAN.
Required for ITR filing.

```bash
python main.py govt-portal it_portal form_26as
```

Returns step-by-step instructions to download from TRACES
(https://www.tdscpc.gov.in).

### 8.4 Income tax computation

Module: `compliance/income_tax.py` — computes:
- Tax liability per slab (old regime vs new regime)
- Advance tax installments (15% / 45% / 75% / 100% by June 15, Sep 15, Dec
  15, March 15)
- Surcharge (10% above ₹50L, 15% above ₹1cr, 25% above ₹2cr, 37% above ₹5cr)
- Health and education cess (4%)

---

## 9. MSME Returns

### 9.1 MSME classification

Classify a vendor as Micro / Small / Medium per Udyam (MSMED Act 2006):

```bash
python main.py msme-classify --investment 5000000 --turnover 30000000
# Output: Category: small
```

Thresholds:

| Category | Investment (plant/machinery) | Turnover |
|----------|------------------------------|----------|
| Micro | ≤ ₹1 crore | ≤ ₹5 crore |
| Small | ≤ ₹10 crore | ≤ ₹50 crore |
| Medium | ≤ ₹50 crore | ≤ ₹250 crore |
| Large | > ₹50 crore | > ₹250 crore |

### 9.2 45-day payment compliance

Per MSMED Act, payment to micro and small enterprises must be made within
45 days of accepting goods/services. Delay attracts interest at **3x bank
rate** (Section 16).

```bash
python main.py msme-compliance --vendor "ABC Micro Enterprises" \
  --invoice-amount 50000 --invoice-date 2024-11-01 --payment-date 2024-12-20
```

Returns days delay, interest payable at 3x bank rate (currently 18% annual).

### 9.3 MSME-1 half-yearly return

Filed by companies that have not paid micro/small vendors within 45 days.
Due 30 April (Oct-Mar half) and 30 October (Apr-Sep half).

```bash
python main.py msme-1-return --half H2-2025
```

Module: `modules/msme_classification.py` (513 lines) — generates MSME-1
return with:
- Vendor details (name, PAN, GSTIN, Udyam number)
- Invoice details (amount, date, days delayed)
- Interest payable per vendor

---

## 10. Equalisation Levy

2% levy on specified digital services from non-residents (Google, Facebook,
LinkedIn ads, etc.). Applicable when aggregate annual payment > ₹1 lakh.

```bash
python main.py equalisation-levy --fy 2024-25 --json transactions.json
```

The transactions JSON:

```json
[
  {
    "vendor": "Google Ireland",
    "country": "Ireland",
    "service_description": "Online advertising on Google Ads",
    "amount": 50000,
    "currency": "USD",
    "exchange_rate": 83.0
  }
]
```

Module: `compliance/equalisation_levy.py` (356 lines) — computes:
- INR equivalent per transaction
- Aggregate INR vs ₹1 lakh threshold
- Levy @ 2% if above threshold
- Per-vendor summary
- Per-country summary
- Compliance notes:
  - Equalisation Levy is not creditable as ITC
  - Not deductible under Section 40 (added back)
  - No surcharge or cess applicable

---

## 11. Audit Trail

Every compliance action is logged in the audit trail:

```bash
python main.py audit-log --limit 50
```

Captures:
- e-Invoice generation (IRN, QR code, timestamp)
- e-Way bill generation (EWB number, validity)
- TDS return filing (return type, quarter, FY)
- GSTR-9 / 9C generation
- 2B reconciliation runs
- License activations and tier changes

Audit trail retention: 7 years per IT Act 2000 (Rule 6F) requirement.

---

## 12. Tier Requirements

All compliance features are gated under the freemium model:

| Feature | Minimum Tier |
|---------|--------------|
| Compliance calendar | Free |
| GST summary report | Business |
| GSTR-1, GSTR-3B reports | Business |
| e-Invoice generation | Enterprise |
| e-Way bill generation | Enterprise |
| Auto e-invoice on save | Enterprise |
| GST return filing via API | Enterprise |
| GSTR-2B import + reconciliation | Enterprise |
| TDS quarterly returns | Enterprise |
| GSTR-9 annual return | Enterprise |
| GSTR-9C audit | Enterprise |
| MCA filings | Enterprise |
| Income tax computation | Enterprise |
| MSME returns | Enterprise |
| Equalisation levy | Enterprise |
| RCM tracking | Business |
| TCS tracking | Business |

Activate a license:

```bash
python main.py activate-license --file /path/license.lic
python main.py license-info  # verify tier
python main.py license-features  # list enabled features
```

For license generation and management, see
[LICENSING.md](LICENSING.md) and the [Admin Manual](ADMIN_MANUAL.md).

---

End of Compliance Guide.
