# License Activation Guide (for customers)

This guide explains how to activate your JTech Tally Bridge license
or start a free 14-day Pro trial.

## Quick start: 14-day free trial

No payment required. Get full Pro features for 14 days:

### Option A: via command line

```bash
python main.py start-trial
```

### Option B: via dashboard

1. Open the dashboard in your browser
2. Click **License** in the top navigation
3. Click **Start Free Trial** button

Trial gives you access to all Pro features:
- Multiple Tally companies (up to 3)
- Unlimited voucher history
- Day book, ledger statement
- Aging analysis (debtors/creditors)
- Excel export of all reports
- Web dashboard access

After 14 days, trial expires and the app reverts to Free tier.
Each installation gets one trial only.

## Activating a paid license

After purchasing a license, you'll receive a `.lic` file via email.

### Option A: via command line

```bash
python main.py activate-license /path/to/your/license.lic
```

You'll see output like:

```
============================================================
LICENSE ACTIVATED
============================================================
  Customer : ABC Traders
  Email    : owner@abctraders.com
  Tier     : pro
  License ID: abc123-def456-...
  Issued   : 2025-11-22T10:00:00+00:00
  Expires  : 2026-11-22T10:00:00+00:00
  Days left: 365
```

### Option B: via dashboard

1. Open the dashboard
2. Click **License** in the top navigation
3. Under **Activate a License**, click **Choose File**
4. Select your `.lic` file
5. Click **Activate License**

## Checking your license status

### Command line

```bash
python main.py license-info
```

Output shows:
- Current tier (Free / Trial / Pro / Business / Enterprise)
- License ID, customer name, expiry date
- Days until expiry
- Active features count
- Tier limits (companies, users, voucher history)

### List enabled features

```bash
python main.py license-features
```

## Deactivating a license

To remove the active license and revert to Free tier:

```bash
python main.py deactivate-license
```

Or via dashboard: License page → **Deactivate License** button.

Use this when:
- Switching to a different license (e.g. upgrading Pro → Business)
- Troubleshooting activation issues
- Decommissioning an installation

## License expiry and grace period

- License is valid for **365 days** from issue date
- After expiry, there's a **7-day grace period** with full functionality
- Dashboard shows warning 30 days before expiry
- After grace period: app reverts to Free tier
- Renew by purchasing a new license and activating it

## Troubleshooting

### "License signature verification failed"

The `.lic` file may have been corrupted or tampered with. Contact
support to re-issue the license.

### "Trial has already been started"

Each installation gets one trial only. If you believe this is an
error, contact support with your machine fingerprint
(run `python main.py license-info` to see it).

### "License expired beyond grace period"

The license is no longer valid. Renew by purchasing a new license.

### "Feature requires Pro tier" but I have a license

Run `python main.py license-info` to verify your tier. If it shows
"free" despite having a license, the license may have expired or
been deactivated. Re-activate with `python main.py activate-license`.

## Tier comparison

| Tier | Price (₹/month) | Companies | Users | Best for |
|------|-----------------|-----------|-------|----------|
| Free | 0 | 1 | 1 (CLI) | Trying out the bridge |
| Pro | 499 | 3 | 1 | Individual accountants |
| Business | 1,499 | 10 | 5 | SME finance teams |
| Enterprise | 4,999+ | Unlimited | Unlimited | Large orgs / multi-entity |

All paid tiers are billed annually (365 days). Volume discounts
available for 3+ licenses — contact sales.

## Contact support

- Email: support@jtech-tally-bridge.example.com
- Include your machine fingerprint (from `license-info`) in support requests
- Include the license ID if you have an active license
