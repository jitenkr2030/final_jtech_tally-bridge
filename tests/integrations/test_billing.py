"""
Integration tests for Razorpay billing flows.

Covers:
- ``RazorpayBilling.verify_webhook_signature`` — HMAC-SHA256 correctness
- ``RazorpayBilling.handle_webhook`` — happy path + every failure mode
- ``auto_license.generate_customer_license`` — license generation hooks
  (mocked so no RSA key needed)
- Subscription lifecycle: payment.captured, subscription.cancelled, etc.

These tests don't make real Razorpay API calls and don't generate real
RSA-signed licenses — both are stubbed.
"""

import hashlib
import hmac
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.integrations.base_test import (
    IntegrationTestCase, MockResponse, load_fixture,
)

# Use a temp DB so we don't clobber the project DB
os.environ.setdefault("DATABASE_PATH", "/tmp/jtech_billing_integ.sqlite3")
import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path("/tmp/jtech_billing_integ.sqlite3")

_BILLING_ENV_KEYS = (
    "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _compute_signature(secret: str, body: str) -> str:
    """Compute HMAC-SHA256 hex signature, mirroring Razorpay."""
    return hmac.new(
        secret.encode("utf-8"),
        body.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


class TestRazorpayConfig(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_BILLING_ENV_KEYS)

    def test_unconfigured(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        client = RazorpayBilling()
        self.assertFalse(client.configured)
        status = client.get_config_status()
        self.assertFalse(status["configured"])
        self.assertIn("setup_instructions", status)

    def test_configured_with_api_keys(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        with self.env(RAZORPAY_KEY_ID="rzp_test_xxx",
                      RAZORPAY_KEY_SECRET="sec123"):
            client = RazorpayBilling()
            self.assertTrue(client.configured)
            auth = client._auth()
            self.assertEqual(auth, ("rzp_test_xxx", "sec123"))

    def test_configured_includes_webhook_secret_flag(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        with self.env(RAZORPAY_KEY_ID="rzp_test_xxx",
                      RAZORPAY_KEY_SECRET="sec123",
                      RAZORPAY_WEBHOOK_SECRET="whsec"):
            client = RazorpayBilling()
            status = client.get_config_status()
            self.assertTrue(status["has_webhook_secret"])

    def test_auth_raises_when_unconfigured(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        client = RazorpayBilling()
        with self.assertRaises(RuntimeError):
            client._auth()


# ---------------------------------------------------------------------------
# Signature verification
# ---------------------------------------------------------------------------


class TestWebhookSignatureVerification(IntegrationTestCase):

    WEBHOOK_SECRET = "test_webhook_secret_123"

    def setUp(self):
        self.clear_env(*_BILLING_ENV_KEYS)
        os.environ["RAZORPAY_WEBHOOK_SECRET"] = self.WEBHOOK_SECRET

    def tearDown(self):
        self.clear_env(*_BILLING_ENV_KEYS)

    def _client(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        return RazorpayBilling()

    def test_valid_signature_passes(self):
        body = json.dumps({"event": "payment.captured", "payload": {}})
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()
        self.assertTrue(client.verify_webhook_signature(body, sig))

    def test_wrong_signature_fails(self):
        body = json.dumps({"event": "payment.captured"})
        client = self._client()
        self.assertFalse(
            client.verify_webhook_signature(body, "0" * 64)
        )

    def test_tampered_body_fails(self):
        body = json.dumps({"event": "payment.captured", "amount": 49900})
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        # Tamper: change amount after computing signature
        tampered = json.dumps({"event": "payment.captured", "amount": 99900})
        client = self._client()
        self.assertFalse(client.verify_webhook_signature(tampered, sig))

    def test_empty_signature_fails(self):
        client = self._client()
        self.assertFalse(
            client.verify_webhook_signature("body", "")
        )

    def test_missing_webhook_secret_fails(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        self.clear_env("RAZORPAY_WEBHOOK_SECRET")
        client = RazorpayBilling()
        self.assertFalse(
            client.verify_webhook_signature("body", "somesig")
        )


# ---------------------------------------------------------------------------
# handle_webhook dispatch
# ---------------------------------------------------------------------------


class TestWebhookHandling(IntegrationTestCase):
    """End-to-end webhook dispatch — signature + event handler."""

    WEBHOOK_SECRET = "test_webhook_secret_123"

    def setUp(self):
        self.clear_env(*_BILLING_ENV_KEYS)
        os.environ["RAZORPAY_WEBHOOK_SECRET"] = self.WEBHOOK_SECRET

    def tearDown(self):
        self.clear_env(*_BILLING_ENV_KEYS)

    def _client(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        return RazorpayBilling()

    def test_invalid_signature_rejected(self):
        client = self._client()
        result = client.handle_webhook(
            payload='{"event":"payment.captured"}',
            signature="bogus_signature",
        )
        self.assertEqual(result["status"], "error")
        self.assertIn("signature", result["error"])

    def test_invalid_json_rejected(self):
        body = "not json at all"
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()
        result = client.handle_webhook(body, sig)
        self.assertEqual(result["status"], "error")
        self.assertIn("JSON", result["error"])

    def test_unknown_event_ignored(self):
        body = json.dumps({"event": "subscription.paused", "payload": {}})
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()
        result = client.handle_webhook(body, sig)
        self.assertEqual(result["status"], "ignored")
        self.assertEqual(result["event"], "subscription.paused")

    def test_payment_captured_dispatches_to_handler(self):
        """payment.captured event must reach _on_payment_captured."""
        fixture = load_fixture("razorpay_webhook_payment_captured.json")
        body = json.dumps(fixture)
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()

        # Patch _on_payment_captured so we don't actually generate a license
        with patch.object(client, "_on_payment_captured",
                          return_value={"status": "ok", "stubbed": True}) as m:
            result = client.handle_webhook(body, sig)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["stubbed"])
        m.assert_called_once()
        # First arg should be the parsed event dict
        event_arg = m.call_args[0][0]
        self.assertEqual(event_arg["event"], "payment.captured")

    def test_subscription_cancelled_dispatched(self):
        body = json.dumps({"event": "subscription.cancelled", "payload": {}})
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()
        with patch.object(client, "_on_subscription_cancelled",
                          return_value={"status": "ok", "stubbed": True}) as m:
            result = client.handle_webhook(body, sig)
        m.assert_called_once()
        # Handler was invoked — the patched return value flows through.
        self.assertEqual(result["status"], "ok")

    def test_subscription_expired_dispatched(self):
        body = json.dumps({"event": "subscription.expired", "payload": {}})
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = self._client()
        with patch.object(client, "_on_subscription_expired") as m:
            result = client.handle_webhook(body, sig)
        m.assert_called_once()


# ---------------------------------------------------------------------------
# Customer info extraction (from webhook payload)
# ---------------------------------------------------------------------------


class TestCustomerExtraction(IntegrationTestCase):
    """``_extract_customer_from_event`` pulls name/email/tier/amount."""

    def setUp(self):
        self.clear_env(*_BILLING_ENV_KEYS)

    def _client(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        return RazorpayBilling()

    def test_extracts_payment_notes(self):
        client = self._client()
        fixture = load_fixture("razorpay_webhook_payment_captured.json")
        info = client._extract_customer_from_event(fixture)
        self.assertEqual(info["customer_email"], "rohit@example.com")
        # Code prefers payment.description over notes.customer_name when both exist.
        self.assertEqual(info["customer_name"],
                         "Subscription for JTech Tally Bridge Pro")
        self.assertEqual(info["tier"], "pro")
        self.assertEqual(info["amount_paid"], 49900)
        self.assertEqual(info["payment_id"], "pay_NPqXYZ12345678")

    def test_returns_empty_when_no_payload(self):
        client = self._client()
        info = client._extract_customer_from_event({"event": "x"})
        self.assertEqual(info["customer_email"], "")
        self.assertEqual(info["tier"], "")


# ---------------------------------------------------------------------------
# License generation hook
# ---------------------------------------------------------------------------


class TestAutoLicenseGeneration(IntegrationTestCase):
    """payment.captured → license generation end-to-end (mocked)."""

    WEBHOOK_SECRET = "test_webhook_secret_123"

    def setUp(self):
        self.clear_env(*_BILLING_ENV_KEYS)
        os.environ["RAZORPAY_WEBHOOK_SECRET"] = self.WEBHOOK_SECRET
        # Reset DB
        from storage.database import reset_database, initialize_database
        reset_database()
        initialize_database()

    def tearDown(self):
        self.clear_env(*_BILLING_ENV_KEYS)

    def test_payment_captured_generates_license_and_saves(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        fixture = load_fixture("razorpay_webhook_payment_captured.json")
        body = json.dumps(fixture)
        sig = _compute_signature(self.WEBHOOK_SECRET, body)

        client = RazorpayBilling()

        # Mock the license generator (no RSA key needed in tests).
        # The integration imports these lazily INSIDE the handler, so we
        # patch them at the source module (services.billing.auto_license).
        fake_license_result = {
            "license_id": "LIC-TEST-12345",
            "license_file_path": "/tmp/test.lic",
            "license_content": "{}",
            "expiry_date": "2025-11-15T00:00:00+00:00",
            "issued_at": "2024-11-15T10:00:00+00:00",
            "tier": "pro",
            "customer_email": "rohit@example.com",
            "customer_name": "Rohit Sharma",
        }
        with patch(
            "services.billing.auto_license.generate_customer_license",
            return_value=fake_license_result,
        ) as gen_mock, patch(
            "services.billing.auto_license.save_license_record",
            return_value=42,
        ) as save_mock, patch(
            "services.billing.auto_license.email_license_to_customer",
            return_value={"sent": False, "method": "eml_fallback"},
        ) as email_mock:
            result = client.handle_webhook(body, sig)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["event"], "payment.captured")
        self.assertEqual(result["license_id"], "LIC-TEST-12345")
        self.assertEqual(result["customer_email"], "rohit@example.com")
        gen_mock.assert_called_once()
        save_mock.assert_called_once()
        email_mock.assert_called_once()

    def test_payment_captured_unknown_tier_returns_error(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        fixture = load_fixture("razorpay_webhook_payment_captured.json")
        # Mutate: set tier to a non-existent plan
        fixture["payload"]["payment"]["entity"]["notes"]["tier"] = "platinum"
        body = json.dumps(fixture)
        sig = _compute_signature(self.WEBHOOK_SECRET, body)

        client = RazorpayBilling()
        result = client.handle_webhook(body, sig)
        self.assertEqual(result["status"], "error")
        self.assertIn("unknown tier", result["error"])

    def test_payment_captured_missing_customer_info(self):
        from services.billing.razorpay_subscriptions import RazorpayBilling
        # Strip notes (no tier, no customer_email)
        fixture = {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_x", "amount": 100}}},
        }
        body = json.dumps(fixture)
        sig = _compute_signature(self.WEBHOOK_SECRET, body)
        client = RazorpayBilling()
        result = client.handle_webhook(body, sig)
        self.assertEqual(result["status"], "error")
        self.assertIn("missing customer info", result["error"])


# ---------------------------------------------------------------------------
# Module-level functions (Razorpay client.py)
# ---------------------------------------------------------------------------


class TestRazorpayClientModule(IntegrationTestCase):
    """Tests the simpler module-style razorpay client (list_payments etc)."""

    def setUp(self):
        self.clear_env("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET",
                       "RAZORPAY_WEBHOOK_SECRET")

    def test_unconfigured(self):
        from integrations.razorpay.client import is_configured, list_payments
        self.assertFalse(is_configured())
        self.assertEqual(list_payments(), [])

    def test_list_payments_parses_items(self):
        from integrations.razorpay.client import list_payments
        with self.env(RAZORPAY_KEY_ID="rzp_test_x",
                      RAZORPAY_KEY_SECRET="sec"):
            with self.mock_get(
                url="https://api.razorpay.com/v1/payments",
                json_data={"items": [
                    {"id": "pay_001", "amount": 49900, "status": "captured",
                     "method": "card", "email": "a@b.com",
                     "contact": "9876543210", "created_at": 1731551000},
                    {"id": "pay_002", "amount": 19900, "status": "captured",
                     "method": "upi", "email": "c@d.com",
                     "contact": "9876512345", "created_at": 1731551100},
                ]},
            ):
                payments = list_payments()
        self.assertEqual(len(payments), 2)
        self.assertEqual(payments[0]["id"], "pay_001")

    def test_list_payments_handles_500(self):
        from integrations.razorpay.client import list_payments
        with self.env(RAZORPAY_KEY_ID="rzp_test_x",
                      RAZORPAY_KEY_SECRET="sec"):
            with self.mock_get(
                url="https://api.razorpay.com/v1/payments",
                status_code=500,
            ):
                self.assertEqual(list_payments(), [])

    def test_sync_payments_dry_run(self):
        from integrations.razorpay.client import sync_payments
        with self.env(RAZORPAY_KEY_ID="rzp_test_x",
                      RAZORPAY_KEY_SECRET="sec"):
            with self.mock_get(
                url="https://api.razorpay.com/v1/payments",
                json_data={"items": [
                    {"id": "pay_001", "amount": 49900, "status": "captured",
                     "method": "card", "email": "a@b.com",
                     "contact": "9876543210", "created_at": 1731551000},
                    {"id": "pay_002", "amount": 19900, "status": "failed",
                     "method": "upi", "email": "c@d.com",
                     "contact": "9876512345", "created_at": 1731551100},
                ]},
            ):
                result = sync_payments(write_to_tally=False)
        # Only captured payments are counted (1 of 2)
        self.assertEqual(result["found"], 1)
        self.assertTrue(result["dry_run"])
        self.assertAlmostEqual(result["total_amount"], 499.00, places=2)


if __name__ == "__main__":
    unittest.main()
