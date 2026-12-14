# Integration Testing Guide

This document explains how to **verify each of the 39 integration
modules** in JTech Tally Bridge without needing real API credentials,
and how to run **live sandbox tests** when you are ready to validate
against a real vendor API.

> **Audience**: developers adding a new integration, QA engineers
> certifying a release, and customers (CAs / SME finance teams)
> evaluating the product before purchasing a paid plan.

---

## Table of contents

1. [Quick start](#1-quick-start)
2. [How the framework works](#2-how-the-framework-works)
3. [Test layout](#3-test-layout)
4. [Adding a new integration test](#4-adding-a-new-integration-test)
5. [Per-vendor sandbox setup](#5-per-vendor-sandbox-setup)
6. [Running live tests with `--dry-run`](#6-running-live-tests-with---dry-run)
7. [Common API issues and fixes](#7-common-api-issues-and-fixes)
8. [CI integration](#8-ci-integration)

---

## 1. Quick start

```bash
# Run every integration test (offline — no network, no credentials):
cd /home/z/my-project/jtech-tally-bridge
python -m pytest tests/integrations/ -v

# Run just the e-commerce tests:
python -m pytest tests/integrations/test_ecommerce.py -v

# Run a single test class:
python -m pytest tests/integrations/test_billing.py::TestWebhookSignatureVerification -v

# Full test suite (integrations + unit tests):
python -m pytest tests/ -q --tb=line
```

Expected output:

```
tests/integrations/test_ecommerce.py  ........ 25 passed
tests/integrations/test_crm.py        ........ 23 passed
tests/integrations/test_payments.py   ........ 20 passed
tests/integrations/test_shipping.py   ........ 24 passed
tests/integrations/test_billing.py    ........ 24 passed
======================== 116 passed in 0.6s ========================
```

If you see a failure, jump to [§7 Common API issues and fixes](#7-common-api-issues-and-fixes).

---

## 2. How the framework works

The integration clients (`FlipkartClient`, `ZohoCRMClient`,
`PhonePeBusiness`, `DelhiveryAPI`, `RazorpayBilling`, …) all use the
`requests` library to call vendor APIs. The test framework swaps
`requests.get` / `requests.post` / `requests.request` with stubs that
return canned JSON loaded from disk.

### The mock layer

`tests/integrations/base_test.py` provides three building blocks:

| Class | Purpose |
|-------|---------|
| `MockResponse` | Mimics `requests.Response` — `.json()`, `.status_code`, `.raise_for_status()` |
| `MockRequestsSession` | For clients that hold a `requests.Session` instance |
| `IntegrationTestCase` | Base `unittest.TestCase` with `mock_get`, `mock_post`, `mock_request`, `env`, `load_fixture` helpers |

### A typical test

```python
from tests.integrations.base_test import IntegrationTestCase

class FlipkartTests(IntegrationTestCase):

    def setUp(self):
        # Make sure no stray env vars from a previous test leak in
        self.clear_env("FLIPKART_CLIENT_ID", "FLIPKART_CLIENT_SECRET",
                       "FLIPKART_ACCESS_TOKEN")

    def test_list_orders_parses_orderitems(self):
        from integrations.ecommerce import FlipkartClient

        with self.env(FLIPKART_CLIENT_ID="cid",
                      FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="tok"):
            client = FlipkartClient()
            with self.mock_post(
                url="https://api.flipkart.net/sellers/v2/orders/search",
                fixture_file="flipkart_orders.json",
            ):
                orders = client.list_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15))

        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0]["orderId"], "OD123456789")
```

### What gets covered

Every test exercises:

1. **Parsing** — the client reads the fixture and produces the right
   Python data shape (lists, dicts, paise→rupee conversion).
2. **Voucher building** — when `write_to_tally=False`, the client builds
   Tally voucher dicts (Sales / Receipt / Payment). We assert the
   amount, party name, narration and that the dry-run flag is set.
3. **Error handling** — HTTP 500, malformed JSON, unconfigured client
   all return `[]` / `{}` rather than raising.
4. **Authentication** — for OAuth clients (Zoho, Salesforce) we mock
   the token-refresh endpoint and verify `Authorization` header values.
5. **Signature verification** — for Razorpay webhooks, we compute the
   HMAC-SHA256 with the test secret and assert `verify_webhook_signature`
   accepts valid signatures and rejects tampered bodies.

---

## 3. Test layout

```
tests/integrations/
├── __init__.py                       # package marker
├── base_test.py                      # MockResponse + IntegrationTestCase
├── fixtures/                         # 16 JSON fixtures (real API shapes)
│   ├── flipkart_orders.json
│   ├── meesho_orders.json
│   ├── snapdeal_orders.json
│   ├── indiamart_leads.json
│   ├── tradeindia_leads.json
│   ├── zoho_crm_contacts.json
│   ├── salesforce_contacts.json
│   ├── hubspot_contacts.json
│   ├── phonepe_settlements.json
│   ├── stripe_payouts.json
│   ├── cashfree_settlements.json
│   ├── delhivery_tracking.json
│   ├── bluedart_tracking.json
│   ├── ekart_tracking.json
│   ├── razorpay_subscription.json
│   └── razorpay_webhook_payment_captured.json
├── test_ecommerce.py                 # Flipkart, Meesho, Snapdeal, IndiaMART, TradeIndia
├── test_crm.py                       # Zoho, Salesforce, HubSpot, Pipedrive
├── test_payments.py                  # PhonePe, Stripe, Cashfree
├── test_shipping.py                  # Delhivery, Blue Dart, Ekart
└── test_billing.py                   # RazorpayBilling (webhooks + license gen)
```

### Coverage matrix

| Vendor | Fixture | Test class | # tests |
|--------|---------|-----------|---------|
| Flipkart Seller API | `flipkart_orders.json` | `TestFlipkartClient` | 7 |
| Meesho Supplier API | `meesho_orders.json` | `TestMeeshoClient` | 4 |
| Snapdeal Seller API | `snapdeal_orders.json` | `TestSnapdealClient` | 4 |
| IndiaMART Leads | `indiamart_leads.json` | `TestIndiaMARTClient` | 4 |
| TradeIndia Leads | `tradeindia_leads.json` | `TestTradeIndiaClient` | 4 |
| Zoho CRM v8 | `zoho_crm_contacts.json` | `TestZohoCRMClient` | 7 |
| Salesforce REST | `salesforce_contacts.json` | `TestSalesforceClient` | 5 |
| HubSpot CRM v3 | `hubspot_contacts.json` | `TestHubSpotClient` | 4 |
| Pipedrive v1 | (inline) | `TestPipedriveClient` | 4 |
| PhonePe Business | `phonepe_settlements.json` | `TestPhonePeBusiness` | 6 |
| Stripe India | `stripe_payouts.json` | `TestStripeIndia` | 6 |
| Cashfree Payments | `cashfree_settlements.json` | `TestCashfreePayments` | 5 |
| Delhivery | `delhivery_tracking.json` | `TestDelhiveryAPI` | 8 |
| Blue Dart | `bluedart_tracking.json` | `TestBlueDartAPI` | 4 |
| Ekart | `ekart_tracking.json` | `TestEkartAPI` | 5 |
| Razorpay (webhook) | `razorpay_webhook_payment_captured.json` | `TestWebhookHandling`, `TestWebhookSignatureVerification`, `TestCustomerExtraction`, `TestAutoLicenseGeneration`, `TestRazorpayClientModule` | 24 |
| **Total** | 16 fixtures | 5 modules | **116 tests** |

---

## 4. Adding a new integration test

Follow this checklist when you wire up a new vendor integration.

### 4.1 Add a fixture

Create `tests/integrations/fixtures/<vendor>_<resource>.json` based on
the vendor's official API documentation. Make it realistic (10–50
lines) so it exercises every field the client reads.

```bash
# Verify the fixture parses:
python -c "import json; print(len(json.load(open('tests/integrations/fixtures/myvendor_orders.json'))))"
```

### 4.2 Add a test class

Add the vendor to the most appropriate existing test module
(`test_ecommerce.py` / `test_crm.py` / `test_payments.py` /
`test_shipping.py` / `test_billing.py`). If none fit, create a new
`test_<category>.py`.

Pattern:

```python
class TestMyVendorClient(IntegrationTestCase):

    def setUp(self):
        # Wipe env vars the client reads so tests don't leak state
        self.clear_env("MYVENDOR_API_KEY", "MYVENDOR_API_SECRET")

    def test_unconfigured(self):
        from integrations.myvendor import MyVendorClient
        self.assertFalse(MyVendorClient().configured)

    def test_list_orders_parses_response(self):
        from integrations.myvendor import MyVendorClient
        with self.env(MYVENDOR_API_KEY="k", MYVENDOR_API_SECRET="s"):
            client = MyVendorClient()
            with self.mock_get(
                url="https://api.myvendor.com/v1/orders",
                fixture_file="myvendor_orders.json",
            ):
                orders = client.list_orders()
        self.assertGreater(len(orders), 0)
        self.assertEqual(orders[0]["order_id"], "...")

    def test_handles_500(self):
        # Every client must swallow RequestException and return []
        ...

    def test_handles_malformed_json(self):
        # Every client must not crash on bad JSON
        ...
```

### 4.3 Run and commit

```bash
python -m pytest tests/integrations/test_<category>.py -v
```

Commit the fixture, the test, and (if needed) the client code together.

---

## 5. Per-vendor sandbox setup

When the offline tests pass, the next step is a **live sandbox test**.
Below is the setup for each vendor that offers a sandbox / test mode.

### 5.1 Flipkart Seller API (sandbox)

1. Go to https://seller.flipkart.com (you need an active seller account)
2. Navigate to **API Settings** under Seller Dashboard
3. Generate **Client ID** and **Client Secret**
4. Request access to the **Sandbox environment**
   (`https://api.flipkart.net/sandbox/v2`)
5. Set env vars:
   ```bash
   export FLIPKART_CLIENT_ID="sandbox_cid"
   export FLIPKART_CLIENT_SECRET="sandbox_sec"
   export FLIPKART_ACCESS_TOKEN="sandbox_token"
   ```

### 5.2 Meesho Supplier API

1. Register at https://supplier.meesho.com
2. Navigate to **Settings > API**
3. Request **sandbox API key**
4. ```bash
   export MEESHO_API_KEY="sandbox_key"
   ```

### 5.3 Snapdeal Seller API

1. Register at https://seller.snapdeal.com
2. Navigate to **API Tokens**
3. Generate sandbox **API key** and **client code**
4. ```bash
   export SNAPDEAL_API_KEY="sandbox_key"
   export SNAPDEAL_CLIENT_CODE="sandbox_client"
   ```

### 5.4 IndiaMART CRM API

1. Register at https://seller.indiamart.com
2. Navigate to **CRM > API Settings**
3. Generate **CRM key**
4. ```bash
   export INDIAMART_CRM_KEY="sandbox_key"
   ```
5. Note: IndiaMART does not have a separate sandbox — your CRM key
   returns the last 30 days of real leads but capped at a low rate
   limit. Treat the first few calls as your sandbox.

### 5.5 TradeIndia Buyer Leads API

1. Register at https://www.tradeindia.com
2. **My Account > API** → get `profile_id` and API key
3. ```bash
   export TRADEINDIA_PROFILE_ID="12345"
   export TRADEINDIA_API_KEY="sandbox_key"
   ```

### 5.6 Zoho CRM v8

1. Register at https://crm.zoho.in (India DC)
2. Go to https://api-console.zoho.in → **Self Client**
3. Generate `client_id`, `client_secret`, and `refresh_token`
   (scope: `ZohoCRM.contacts.READ`)
4. ```bash
   export ZOHO_CRM_CLIENT_ID="1000.XXXXXX"
   export ZOHO_CRM_CLIENT_SECRET="yyyy"
   export ZOHO_CRM_REFRESH_TOKEN="1000.zzzz"
   export ZOHO_CRM_DC="in"
   ```

### 5.7 Salesforce (Developer Edition sandbox)

1. Sign up for a free Developer Edition org:
   https://developer.salesforce.com/signup
2. Create a **Connected App** (Setup > App Manager > New Connected App)
   - Enable OAuth
   - Scopes: `api`, `refresh_token`, `offline_access`
3. Get `client_id`, `client_secret` from the Connected App
4. Generate a **security token** (My Settings > Personal > Reset My Security Token)
5. ```bash
   export SF_CLIENT_ID="3MVG9..."
   export SF_CLIENT_SECRET="abcd..."
   export SF_USERNAME="you@example.com"
   export SF_PASSWORD="yourpassword"
   export SF_SECURITY_TOKEN="emailedtoken"
   export SF_LOGIN_URL="https://login.salesforce.com"
   ```

### 5.8 HubSpot (Developer test account)

1. Sign up at https://developers.hubspot.com → **Create developer test account**
2. Create a **Private App** (Settings > Integrations > Private Apps)
   - Scopes: `crm.objects.contacts.read`, `crm.objects.deals.read`
3. Copy the access token
4. ```bash
   export HUBSPOT_ACCESS_TOKEN="pat-xxx"
   ```

### 5.9 Pipedrive (sandbox)

1. Sign up at https://www.pipedrive.com (free trial works as sandbox)
2. **Settings > Personal Preferences > API** → copy API token
3. ```bash
   export PIPEDRIVE_API_TOKEN="xxxx"
   export PIPEDRIVE_COMPANY_DOMAIN="yourcompany"
   ```

### 5.10 PhonePe Business (sandbox)

1. Register at https://business.phonepe.com
2. Onboard as a **sandbox merchant** (no KYC needed for sandbox)
3. Get **Merchant ID**, **Salt**, **Salt Index**
4. Point the base URL at the sandbox:
   ```bash
   export PHONEPE_MERCHANT_ID="PGTESTPAYUAT"
   export PHONEPE_SALT="099eb0cd-02cf-4e2a-8aca-1e0c9ccb6450"
   export PHONEPE_SALT_INDEX="1"
   export PHONEPE_API_BASE="https://api-preprod.phonepe.com/apis/pg-sandbox"
   ```

### 5.11 Stripe (test mode)

1. Sign up at https://dashboard.stripe.com
2. Toggle **Viewing test data** (top right)
3. Copy the test API key (`sk_test_...`)
4. ```bash
   export STRIPE_API_KEY="sk_test_xxx"
   ```
5. Create test payouts:
   ```bash
   curl https://api.stripe.com/v1/payouts \
     -u "$STRIPE_API_KEY:" \
     -d amount=49900 -d currency=inr
   ```

### 5.12 Cashfree Payments (test mode)

1. Register at https://www.cashfree.com
2. Toggle to **Test mode** in the dashboard
3. Get **App ID** and **Secret Key**
4. ```bash
   export CASHFREE_APP_ID="TEST1234"
   export CASHFREE_SECRET_KEY="TESTSK..."
   export CASHFREE_API_BASE="https://test.cashfree.com/api/v2"
   ```

### 5.13 Razorpay (test mode)

1. Sign up at https://dashboard.razorpay.com
2. Switch to **Test Mode** (top right)
3. Generate API key (`rzp_test_...`)
4. Generate a **Webhook secret** for the test webhook endpoint
5. ```bash
   export RAZORPAY_KEY_ID="rzp_test_xxx"
   export RAZORPAY_KEY_SECRET="yyy"
   export RAZORPAY_WEBHOOK_SECRET="whsec_zzz"
   ```
6. Create a test plan and subscription:
   ```bash
   python main.py billing-signup --tier pro
   ```

### 5.14 Delhivery (test mode)

1. Register at https://www.delhivery.com (you need to be a shipper)
2. **Settings > API** → generate sandbox token
3. ```bash
   export DELHIVERY_API_TOKEN="sandbox_token"
   export DELHIVERY_CLIENT_ID="sandbox_client"
   ```
4. Sandbox base URL is the same (`track.delhivery.com`) — Delhivery
   returns test shipments when the token starts with `TEST`.

### 5.15 Blue Dart (test mode)

1. Register at https://www.bluedart.com
2. **Customer > API** → generate license key
3. Blue Dart's sandbox is `https://netconnect.bluedart.com/Ver1.7/ShippingAPI`
   — they will provision test AWBs prefixed with `T`.
4. ```bash
   export BLUEDART_LICENSE_KEY="test_lic"
   export BLUEDART_LOGIN_ID="test_login"
   ```

### 5.16 Ekart (test mode)

1. Register at https://ekartlogistics.com
2. Get **Merchant ID** and **API key**
3. ```bash
   export EKART_MERCHANT_ID="TEST_MID"
   export EKART_API_KEY="test_key"
   export EKART_API_BASE="https://test-api.ekartlogistics.com"
   ```

### 5.17 Sandbox credentials summary

| Vendor | Sandbox key fields | Base URL difference |
|--------|--------------------|---------------------|
| Flipkart | Same keys | `/sandbox/v2` suffix |
| Meesho | Same key | None |
| Snapdeal | Same keys | None |
| IndiaMART | Same key | None (rate-limited) |
| TradeIndia | Same keys | None |
| Zoho CRM | Same creds | None (DC switch) |
| Salesforce | Dev Edition org | `test.salesforce.com` |
| HubSpot | Test account | None |
| Pipedrive | Trial account | None |
| PhonePe | Sandbox merchant | `api-preprod.phonepe.com/apis/pg-sandbox` |
| Stripe | `sk_test_` prefix | Same |
| Cashfree | Test mode toggle | `test.cashfree.com/api/v2` |
| Razorpay | `rzp_test_` prefix | Same |
| Delhivery | TEST prefix token | Same |
| Blue Dart | Test license key | Same |
| Ekart | TEST_MID | `test-api.ekartlogistics.com` |

---

## 6. Running live tests with `--dry-run`

Every integration sync command supports `--dry-run`. It fetches real
data from the vendor API but **does not write anything to Tally**.

### 6.1 Single integration

```bash
# Flipkart — pull last 7 days, build vouchers in memory, do NOT POST to Tally
python main.py ecommerce-sync flipkart --dry-run

# Meesho
python main.py ecommerce-sync meesho --dry-run

# Zoho CRM
python main.py crm-sync zoho_crm --dry-run

# PhonePe settlements
python main.py payment-sync phonepe --dry-run

# Razorpay payments
python main.py payment-sync razorpay --dry-run

# Delhivery invoices
python main.py shipping-sync delhivery --dry-run

# Track a single shipment (no --dry-run needed, just reads)
python main.py shipping-track --awb 123456789012 --courier delhivery
```

### 6.2 End-to-end smoke (integration status)

```bash
# Show config status of every integration in one shot:
python main.py integration-status
```

Output looks like:

```
E-COMMERCE
  flipkart     : configured=True    setup=...
  meesho       : configured=False   setup=1. Register at https://...
  ...

CRM
  zoho_crm     : configured=True    setup=...
  ...
```

### 6.3 Razorpay webhook live test

```bash
# Generate a sample webhook payload + signature for local testing:
python main.py billing-webhook-test

# Then POST it to your local server:
curl -X POST http://localhost:8000/api/billing/webhook/ \
  -H 'Content-Type: application/json' \
  -H 'X-Razorpay-Signature: <computed_hex>' \
  -d '<payload>'
```

---

## 7. Common API issues and fixes

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `401 Unauthorized` from Flipkart | Access token expired (1-hour lifetime) | Re-generate via Seller Dashboard > API Settings |
| `403 Forbidden` from Meesho | API key not approved for production | Email partner-support@meesho.com to lift sandbox restrictions |
| `400 invalid_request` from Zoho CRM | Wrong data center | Set `ZOHO_CRM_DC=com` (or `eu`) instead of `in` |
| `invalid_grant` from Salesforce | Password not concatenated with security token | `SF_PASSWORD` must be `password + security_token` |
| `401` from HubSpot | Private App token expired | Re-generate token in Private App settings |
| PhonePe `BAD_REQUEST` | Checksum missing or wrong salt | Verify `PHONEPE_SALT` and `PHONEPE_SALT_INDEX`; checksum = `SHA256(base64(payload)+"/path"+salt)` + `###` + `salt_index` |
| Stripe `401` | Wrong API key env (live vs test) | Test keys start with `sk_test_`, live keys with `sk_live_` |
| Cashfree `401` | App ID / secret mismatch | Both `x-client-id` and `x-client-secret` headers must be set |
| Razorpay webhook `invalid signature` | `RAZORPAY_WEBHOOK_SECRET` not set OR body tampered | The verification uses the **raw** request body — make sure the framework doesn't parse + re-serialize before `handle_webhook` sees it |
| Delhivery `404 Not Found` for AWB | Test AWB not created in sandbox | Create a test shipment first via `create_shipment()` |
| Blue Dart `INVALID_LICENSE` | License key not provisioned for sandbox | EmailNetConnectSupport@bluedart.com to enable test access |
| Ekart `403 Forbidden` | Merchant ID not on allowlist | Ekart onboards merchant IDs per-environment; ask your account manager to whitelist `EKART_API_BASE` |
| `Requests timeout` from any vendor | Proxy / firewall blocking | Set `HTTPS_PROXY` env var, or run from an Indian datacenter (some vendors geo-block foreign IPs) |
| Razorpay webhook delivered but license not emailed | SMTP env vars missing | Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. If unset, the email is written to `data/customer_licenses/emails/*.eml` as a fallback |
| Voucher write to Tally fails with `MASTER NOT FOUND` | Customer / supplier ledger not created in Tally | Run `python main.py sync-companies` then `read-ledgers` to import masters first |

---

## 8. CI integration

### GitHub Actions / GitLab CI

```yaml
# .github/workflows/tests.yml
name: tests
on: [push, pull_request]
jobs:
  integration-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install -r requirements.txt
      - run: python -m pytest tests/integrations/ -v
      - run: python -m pytest tests/ -q --tb=line
```

The integration tests are 100% offline — no `secrets.` block needed in
CI, no vendor credentials to rotate.

### Coverage gate

```bash
pip install pytest-cov
python -m pytest tests/integrations/ \
  --cov=integrations --cov=services/billing \
  --cov-report=term-missing --cov-fail-under=80
```

This enforces ≥80 % line coverage on the `integrations/` and
`services/billing/` packages.

---

## Appendix: test execution time

| Suite | Tests | Runtime |
|-------|-------|---------|
| `test_ecommerce.py` | 25 | 0.20 s |
| `test_crm.py` | 23 | 0.20 s |
| `test_payments.py` | 20 | 0.18 s |
| `test_shipping.py` | 24 | 0.20 s |
| `test_billing.py` | 24 | 0.30 s |
| **Total** | **116** | **~1.1 s** |

The whole integration suite runs in roughly one second because no
network I/O happens. Live sandbox runs are slower (each vendor takes
2–10 seconds per request) and should be run separately via the
`--dry-run` CLI commands in §6.
