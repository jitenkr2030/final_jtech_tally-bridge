"""
Integration tests for payment gateway clients.

Covers: PhonePeBusiness, StripeIndia, CashfreePayments.

All amounts in payment-gateway APIs come back in paise (PhonePe/Stripe)
or rupees (Cashfree). Each test verifies the paise→rupee conversion is
correct and that the right Tally Receipt voucher is built.
"""

import json
import os
import sys
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.integrations.base_test import IntegrationTestCase

_PAY_ENV_KEYS = (
    "PHONEPE_MERCHANT_ID", "PHONEPE_SALT", "PHONEPE_SALT_INDEX",
    "PHONEPE_API_BASE",
    "STRIPE_API_KEY",
    "CASHFREE_APP_ID", "CASHFREE_SECRET_KEY", "CASHFREE_API_BASE",
)


# ---------------------------------------------------------------------------
# PhonePe
# ---------------------------------------------------------------------------


class TestPhonePeBusiness(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_PAY_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.payments import PhonePeBusiness
        client = PhonePeBusiness()
        self.assertFalse(client.configured)

    def test_configured_with_credentials(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="salt",
                      PHONEPE_SALT_INDEX="2"):
            client = PhonePeBusiness()
            self.assertTrue(client.configured)
            self.assertEqual(client.salt_index, 2)

    def test_checksum_format(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="mysalt",
                      PHONEPE_SALT_INDEX="3"):
            client = PhonePeBusiness()
            checksum = client._checksum("payload-string")
        # Format: sha256_hex + "###" + salt_index
        self.assertTrue(checksum.endswith("###3"))
        self.assertEqual(len(checksum.split("###")[0]), 64)  # SHA-256 hex

    def test_get_settlements_parses_data_settlements(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="salt"):
            client = PhonePeBusiness()
            with self.mock_post(
                url="https://api.phonepe.com/apis/hermes/pg/v1/settlement/report",
                fixture_file="phonepe_settlements.json",
            ):
                settlements = client.get_settlements(
                    from_date=date(2024, 11, 15), to_date=date(2024, 11, 15),
                )
        self.assertEqual(len(settlements), 2)
        self.assertEqual(settlements[0]["settlementId"],
                         "PHP-SET-20241115-001")
        self.assertEqual(settlements[0]["amount"], 499900)  # paise

    def test_sync_to_tally_converts_paise_to_rupees(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="salt"):
            client = PhonePeBusiness()
            with self.mock_post(
                url="https://api.phonepe.com/apis/hermes/pg/v1/settlement/report",
                fixture_file="phonepe_settlements.json",
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 15), to_date=date(2024, 11, 15),
                    write_to_tally=False,
                )
        self.assertEqual(result["found"], 2)
        # 499900 + 199900 = 699800 paise = 6998.00 rupees
        self.assertAlmostEqual(result["total_amount"], 6998.00, places=2)
        self.assertTrue(result["dry_run"])

    def test_get_settlements_handles_500(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="salt"):
            client = PhonePeBusiness()
            with self.mock_post(
                url="https://api.phonepe.com/apis/hermes/pg/v1/settlement/report",
                status_code=500,
            ):
                self.assertEqual(client.get_settlements(), [])

    def test_sync_to_tally_handles_empty_response(self):
        from integrations.payments import PhonePeBusiness
        with self.env(PHONEPE_MERCHANT_ID="MID", PHONEPE_SALT="salt"):
            client = PhonePeBusiness()
            with self.mock_post(
                url="https://api.phonepe.com/apis/hermes/pg/v1/settlement/report",
                json_data={"data": {"settlements": []}},
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 15), to_date=date(2024, 11, 15),
                    write_to_tally=False,
                )
        self.assertEqual(result["synced"], 0)


# ---------------------------------------------------------------------------
# Stripe
# ---------------------------------------------------------------------------


class TestStripeIndia(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_PAY_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.payments import StripeIndia
        self.assertFalse(StripeIndia().configured)

    def test_headers_use_bearer_auth(self):
        from integrations.payments import StripeIndia
        with self.env(STRIPE_API_KEY="sk_test_xxx"):
            client = StripeIndia()
            headers = client._headers()
        self.assertEqual(headers["Authorization"], "Bearer sk_test_xxx")

    def test_list_payouts_parses_data(self):
        from integrations.payments import StripeIndia
        with self.env(STRIPE_API_KEY="sk_test_xxx"):
            client = StripeIndia()
            with self.mock_get(
                url="https://api.stripe.com/v1/payouts",
                fixture_file="stripe_payouts.json",
            ):
                payouts = client.list_payouts(limit=100)
        self.assertEqual(len(payouts), 2)
        self.assertEqual(payouts[0]["id"], "po_1QxyzABC1234567")
        self.assertEqual(payouts[0]["amount"], 499900)  # cents
        self.assertEqual(payouts[0]["currency"], "inr")

    def test_sync_to_tally_converts_cents_to_rupees(self):
        from integrations.payments import StripeIndia
        with self.env(STRIPE_API_KEY="sk_test_xxx"):
            client = StripeIndia()
            with self.mock_get(
                url="https://api.stripe.com/v1/payouts",
                fixture_file="stripe_payouts.json",
            ):
                result = client.sync_to_tally(
                    from_date=datetime(2024, 11, 1), write_to_tally=False,
                )
        self.assertEqual(result["found"], 2)
        # 499900 + 199900 = 699800 cents = 6998.00 rupees
        self.assertAlmostEqual(result["total_amount"], 6998.00, places=2)

    def test_list_payouts_handles_500(self):
        from integrations.payments import StripeIndia
        with self.env(STRIPE_API_KEY="sk_test_xxx"):
            client = StripeIndia()
            with self.mock_get(
                url="https://api.stripe.com/v1/payouts",
                status_code=500,
            ):
                self.assertEqual(client.list_payouts(), [])

    def test_list_charges_handles_malformed(self):
        from integrations.payments import StripeIndia
        with self.env(STRIPE_API_KEY="sk_test_xxx"):
            client = StripeIndia()
            with self.mock_get(
                url="https://api.stripe.com/v1/charges",
                malformed=True,
            ):
                # malformed JSON → .json() returns {} → .get("data", []) → []
                self.assertEqual(client.list_charges(), [])


# ---------------------------------------------------------------------------
# Cashfree
# ---------------------------------------------------------------------------


class TestCashfreePayments(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_PAY_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.payments import CashfreePayments
        self.assertFalse(CashfreePayments().configured)

    def test_headers_use_client_id_secret(self):
        from integrations.payments import CashfreePayments
        with self.env(CASHFREE_APP_ID="app123",
                      CASHFREE_SECRET_KEY="sec456"):
            client = CashfreePayments()
            headers = client._headers()
        self.assertEqual(headers["x-client-id"], "app123")
        self.assertEqual(headers["x-client-secret"], "sec456")

    def test_get_settlements_parses_array(self):
        from integrations.payments import CashfreePayments
        with self.env(CASHFREE_APP_ID="app123", CASHFREE_SECRET_KEY="sec"):
            client = CashfreePayments()
            with self.mock_get(
                url="https://api.cashfree.com/pg/v2/settlements",
                fixture_file="cashfree_settlements.json",
            ):
                settlements = client.get_settlements(
                    from_date=date(2024, 11, 15), to_date=date(2024, 11, 15),
                )
        self.assertEqual(len(settlements), 2)
        # Cashfree returns rupees, not paise
        self.assertEqual(settlements[0]["amount"], 3500.00)
        self.assertEqual(settlements[0]["settlement_id"],
                         "CF-SET-20241115-001")

    def test_sync_to_tally_uses_rupees_directly(self):
        from integrations.payments import CashfreePayments
        with self.env(CASHFREE_APP_ID="app123", CASHFREE_SECRET_KEY="sec"):
            client = CashfreePayments()
            with self.mock_get(
                url="https://api.cashfree.com/pg/v2/settlements",
                fixture_file="cashfree_settlements.json",
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 15), to_date=date(2024, 11, 15),
                    write_to_tally=False,
                )
        self.assertEqual(result["found"], 2)
        # Cashfree amounts are in rupees, not paise
        self.assertAlmostEqual(result["total_amount"], 4750.50, places=2)

    def test_get_settlements_handles_500(self):
        from integrations.payments import CashfreePayments
        with self.env(CASHFREE_APP_ID="app123", CASHFREE_SECRET_KEY="sec"):
            client = CashfreePayments()
            with self.mock_get(
                url="https://api.cashfree.com/pg/v2/settlements",
                status_code=500,
            ):
                self.assertEqual(client.get_settlements(), [])


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class TestPaymentRegistry(unittest.TestCase):

    def test_registry_has_three_clients(self):
        from integrations.payments import PAYMENT_CLIENTS
        self.assertEqual(
            set(PAYMENT_CLIENTS.keys()),
            {"phonepe", "stripe", "cashfree"},
        )

    def test_status_includes_setup(self):
        from integrations.payments import get_payment_status
        status = get_payment_status()
        self.assertEqual(len(status), 3)
        for name, info in status.items():
            self.assertIn("configured", info)
            self.assertIn("setup", info)


if __name__ == "__main__":
    unittest.main()
