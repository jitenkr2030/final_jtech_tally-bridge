# Licensing Guide (for the developer / license issuer)

This document is for **you** (the developer). It explains how to:
- Generate your production keypair
- Issue licenses for paying customers
- Manage trials and renewals
- Handle customer support issues

For customer-facing documentation, see [CUSTOMER_ACTIVATION.md](./CUSTOMER_ACTIVATION.md).

## Architecture

The licensing system uses RSA-2048 digital signatures:

1. **Production keypair** (yours):
   - `keys/private_key.pem` — NEVER commit, NEVER share. Used to sign customer licenses.
   - `keys/public_key.pem` — embedded in the app. Used to verify licenses.

2. **Test keypair** (committed to repo):
   - `tests/fixtures/test_private_key.pem` — used by tests and smoke test.
   - `tests/fixtures/test_public_key.pem` — embedded in app alongside production public key.
   - The app accepts licenses signed by EITHER keypair.

3. **License file format**: JSON payload + RSA-SHA256 signature.
   ```
   {
     "version": 1,
     "tier": "pro",
     "customer_name": "...",
     "customer_email": "...",
     "license_id": "uuid",
     "issued_at": "2025-11-22T...",
     "expiry": "2026-11-22T...",
     "max_companies": 3,
     "max_users": 1,
     "features": [...],
     "trial": false,
     "signature": "<base64 RSA-SHA256 signature>"
   }
   ```

4. **Cached in DB**: After activation, the license payload is stored in the `license_cache` table so we don't re-read the file on every call.

## One-time setup

Generate your production keypair:

```bash
python scripts/generate_keypair.py
```

This creates:
- `keys/private_key.pem` (KEEP SECRET)
- `keys/public_key.pem` (safe to commit)
- `tests/fixtures/test_private_key.pem` + `tests/fixtures/test_public_key.pem`

Verify `keys/private_key.pem` is in `.gitignore`:

```
keys/private_key.pem
```

## Issuing a license for a customer

When a customer pays, issue a license:

```bash
# Pro tier, 1 year
python scripts/issue_license.py \
    --customer "ABC Traders" \
    --email "owner@abctraders.com" \
    --tier pro

# Business tier
python scripts/issue_license.py \
    --customer "ABC Traders" \
    --email "owner@abctraders.com" \
    --tier business

# Enterprise tier
python scripts/issue_license.py \
    --customer "ABC Traders" \
    --email "owner@abctraders.com" \
    --tier enterprise

# Custom duration (e.g. 6 months for a promotion)
python scripts/issue_license.py \
    --customer "ABC Traders" \
    --email "owner@abctraders.com" \
    --tier pro \
    --duration-days 180
```

Output: `data/licenses/license_ABC_Traders_pro_YYYYMMDD.lic`

Send this file to the customer via email. They activate it with:

```bash
python main.py activate-license /path/to/license.lic
```

Or via the dashboard at `/license/` → "Activate a License" → upload file.

## Trial system

- Each installation gets **one** 14-day Pro trial
- Trial is locked to the machine fingerprint (hash of hostname + CPU + DB path)
- Start: `python main.py start-trial` or via dashboard
- After 14 days: trial expires, reverts to Free tier
- Trial cannot be restarted on the same installation
- Trial = same features as Pro

To reset a trial in development (NOT for customers):

```bash
python -c "
from storage.license_state import clear_trial
clear_trial()
"
```

## Renewals

- Licenses are valid for 365 days from issue date
- 7-day grace period after expiry (full functionality)
- After grace period: reverts to Free tier
- Dashboard shows warning 30 days before expiry
- To renew: customer pays → issue new license → they activate

## Customer support scenarios

### "License activation fails with 'signature verification failed'"

Likely causes:
1. License file was tampered with (customer edited JSON)
2. License file was signed with a different private key (e.g. test key on production app)
3. Public key in app is outdated (re-bundle app with latest `keys/public_key.pem`)

Resolution: Re-issue the license with `python scripts/issue_license.py ...`

### "Customer says trial already started but they never used it"

Likely cause: machine fingerprint collided with another installation on the same host (e.g. same hostname + same DB path).

Resolution:
- For genuine cases, you can clear trial state on their machine:
  ```bash
  python -c "from storage.license_state import clear_trial; clear_trial()"
  ```
- Investigate if customer is trying to abuse trial across multiple installations

### "Customer wants to upgrade from Pro to Business"

Two options:
1. Issue a new Business license with full 365-day validity (recommended)
2. Issue a Business license prorated for remaining Pro validity:
   ```bash
   python scripts/issue_license.py \
       --customer "..." --email "..." \
       --tier business \
       --duration-days <days_remaining>
   ```

### "Customer lost their license file"

Re-issue from the script. The new license will have a different `license_id` but the customer name/email will be the same. Old license (if cached) can be deactivated first:

```bash
python main.py deactivate-license
python main.py activate-license /new/license.lic
```

## Tier structure

| Tier | Price (₹/month) | Companies | Users | Voucher history | Key features |
|------|-----------------|-----------|-------|------------------|--------------|
| Free | 0 | 1 | 1 (CLI) | 3 months | Masters + basic reports |
| Trial | 0 (14 days) | 3 | 1 | Unlimited | All Pro features |
| Pro | 499 | 3 | 1 | Unlimited | Day book, aging, Excel, bank recon |
| Business | 1,499 | 10 | 5 | Unlimited | GSTR-1/3B, cost-centre, cash flow |
| Enterprise | 4,999+ | Unlimited | Unlimited | Unlimited | E-invoice, e-way bill, TDS, GSTR-9 |

## Internal: regenerating keypair

**WARNING**: If you regenerate the production keypair, all previously issued licenses will fail verification. Only do this if you've lost the private key or it's been compromised.

To regenerate:
1. Backup the old `keys/private_key.pem` (if you have it)
2. Delete `keys/private_key.pem` and `keys/public_key.pem`
3. Run `python scripts/generate_keypair.py`
4. Re-issue licenses for all active customers
5. Push an app update with the new public key

## Audit

Every license activation is logged. To see active licenses per installation:

```sql
SELECT key, value, updated_at
FROM license_cache
WHERE key IN ('license_payload', 'trial_started_at', 'machine_fingerprint');
```

## Files reference

| File | Purpose |
|------|---------|
| `scripts/generate_keypair.py` | One-time keypair generation |
| `scripts/issue_license.py` | Issue signed licenses for customers |
| `core/licensing.py` | Load, verify, cache licenses |
| `core/tier_config.py` | Tier → features mapping |
| `core/feature_flags.py` | `is_enabled()`, decorators |
| `core/exceptions.py` | Licensing exceptions |
| `storage/license_state.py` | License/trial persistence in DB |
| `web/middleware/license_middleware.py` | Attach license to every request |
| `web/api/views.py` | `/api/license/*` endpoints |
| `web/dashboard/views.py` | `/license/` dashboard page |
| `web/dashboard/templates/dashboard/license.html` | License UI |
| `tests/test_licensing.py` | 25 unit tests for licensing |
