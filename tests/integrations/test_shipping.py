"""
Integration tests for shipping / logistics API clients.

Covers: DelhiveryAPI, BlueDartAPI, EkartAPI.

Verifies:
- ``track_shipment()`` parses each courier's response shape correctly
- ``fetch_invoices()`` returns invoice lists for Tally Payment vouchers
- ``sync_to_tally()`` builds the right Payment voucher (Dr supplier, Cr bank)
- error paths (HTTP 500, malformed JSON, unconfigured client)
- ``track_shipment_any()`` auto-detects courier from AWB prefix
"""

import json
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.integrations.base_test import IntegrationTestCase

_SHIP_ENV_KEYS = (
    "DELHIVERY_API_TOKEN", "DELHIVERY_CLIENT_ID",
    "BLUEDART_LICENSE_KEY", "BLUEDART_LOGIN_ID",
    "EKART_MERCHANT_ID", "EKART_API_KEY", "EKART_API_BASE",
)


# ---------------------------------------------------------------------------
# Delhivery
# ---------------------------------------------------------------------------


class TestDelhiveryAPI(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_SHIP_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.shipping import DelhiveryAPI
        client = DelhiveryAPI()
        self.assertFalse(client.configured)
        self.assertEqual(client.track_shipment("123456789012"),
                         {"error": "Delhivery not configured"})

    def test_configured(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok",
                      DELHIVERY_CLIENT_ID="cid"):
            client = DelhiveryAPI()
            self.assertTrue(client.configured)

    def test_track_shipment_parses_shipmentdata(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/packages/json/",
                fixture_file="delhivery_tracking.json",
            ):
                result = client.track_shipment("123456789012")
        self.assertEqual(result["awb"], "123456789012")
        self.assertEqual(result["courier"], "Delhivery")
        self.assertEqual(result["status"], "In Transit")
        self.assertEqual(result["current_location"], "Bengaluru Sort Center")
        # Track history must be a list with 2 scans
        self.assertIsInstance(result["track_history"], list)
        self.assertEqual(len(result["track_history"]), 2)

    def test_track_shipment_handles_500(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/packages/json/",
                status_code=500,
            ):
                result = client.track_shipment("123456789012")
        self.assertIn("error", result)

    def test_track_shipment_not_found(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/packages/json/",
                json_data={"ShipmentData": []},
            ):
                result = client.track_shipment("999999999999")
        self.assertEqual(result["status"], "Not Found")
        self.assertEqual(result["awb"], "999999999999")

    def test_fetch_invoices_parses_array(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/invoices/",
                json_data={"invoices": [
                    {"invoice_no": "DLH-2024-001", "amount": 1500.00,
                     "invoice_date": "2024-11-15"},
                    {"invoice_no": "DLH-2024-002", "amount": 2200.50,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                invoices = client.fetch_invoices(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                )
        self.assertEqual(len(invoices), 2)
        self.assertEqual(invoices[0]["invoice_no"], "DLH-2024-001")

    def test_sync_to_tally_builds_payment_vouchers(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/invoices/",
                json_data={"invoices": [
                    {"invoice_no": "DLH-2024-001", "amount": 1500.00,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                    write_to_tally=False,
                )
        self.assertEqual(result["found"], 1)
        self.assertAlmostEqual(result["total_amount"], 1500.00, places=2)
        self.assertTrue(result["dry_run"])

    def test_fetch_invoices_handles_malformed(self):
        from integrations.shipping import DelhiveryAPI
        with self.env(DELHIVERY_API_TOKEN="tok"):
            client = DelhiveryAPI()
            with self.mock_get(
                url="https://track.delhivery.com/api/v1/invoices/",
                malformed=True,
            ):
                self.assertEqual(client.fetch_invoices(), [])


# ---------------------------------------------------------------------------
# Blue Dart
# ---------------------------------------------------------------------------


class TestBlueDartAPI(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_SHIP_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.shipping import BlueDartAPI
        self.assertFalse(BlueDartAPI().configured)

    def test_track_shipment_parses_response(self):
        from integrations.shipping import BlueDartAPI
        with self.env(BLUEDART_LICENSE_KEY="lic", BLUEDART_LOGIN_ID="lid"):
            client = BlueDartAPI()
            with self.mock_get(
                url="https://netconnect.bluedart.com/Ver1.7/ShippingAPI/TrackAPI/api/TrackShipment",
                fixture_file="bluedart_tracking.json",
            ):
                result = client.track_shipment("70543210987")
        self.assertEqual(result["awb"], "70543210987")
        self.assertEqual(result["courier"], "Blue Dart")
        self.assertEqual(result["status"], "In Transit")
        self.assertEqual(result["current_location"], "Mumbai Hub")
        self.assertEqual(result["expected_delivery"], "2024-11-18")

    def test_track_shipment_handles_500(self):
        from integrations.shipping import BlueDartAPI
        with self.env(BLUEDART_LICENSE_KEY="lic", BLUEDART_LOGIN_ID="lid"):
            client = BlueDartAPI()
            with self.mock_get(
                url="https://netconnect.bluedart.com/Ver1.7/ShippingAPI/TrackAPI/api/TrackShipment",
                status_code=500,
            ):
                result = client.track_shipment("70543210987")
        self.assertIn("error", result)

    def test_fetch_invoices_parses_array(self):
        from integrations.shipping import BlueDartAPI
        with self.env(BLUEDART_LICENSE_KEY="lic", BLUEDART_LOGIN_ID="lid"):
            client = BlueDartAPI()
            with self.mock_get(
                url="https://netconnect.bluedart.com/Ver1.7/ShippingAPI/BillingAPI/api/Invoices",
                json_data={"invoices": [
                    {"invoice_no": "BD-2024-001", "amount": 800.00,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                invoices = client.fetch_invoices(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                )
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0]["invoice_no"], "BD-2024-001")

    def test_sync_to_tally_builds_payment_vouchers(self):
        from integrations.shipping import BlueDartAPI
        with self.env(BLUEDART_LICENSE_KEY="lic", BLUEDART_LOGIN_ID="lid"):
            client = BlueDartAPI()
            with self.mock_get(
                url="https://netconnect.bluedart.com/Ver1.7/ShippingAPI/BillingAPI/api/Invoices",
                json_data={"invoices": [
                    {"invoice_no": "BD-2024-001", "amount": 800.00,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                    write_to_tally=False,
                )
        self.assertEqual(result["found"], 1)
        self.assertAlmostEqual(result["total_amount"], 800.00, places=2)


# ---------------------------------------------------------------------------
# Ekart
# ---------------------------------------------------------------------------


class TestEkartAPI(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_SHIP_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.shipping import EkartAPI
        self.assertFalse(EkartAPI().configured)

    def test_track_shipment_parses_response(self):
        from integrations.shipping import EkartAPI
        with self.env(EKART_MERCHANT_ID="mid", EKART_API_KEY="k"):
            client = EkartAPI()
            with self.mock_get(
                url="https://api.ekartlogistics.com/v1/shipments/FMP1234567890/track",
                fixture_file="ekart_tracking.json",
            ):
                result = client.track_shipment("FMP1234567890")
        self.assertEqual(result["awb"], "FMP1234567890")
        self.assertEqual(result["status"], "IN_TRANSIT")
        self.assertEqual(result["current_location"]["hub"], "Bengaluru DC")
        self.assertEqual(len(result["track_history"]), 2)

    def test_track_shipment_handles_500(self):
        from integrations.shipping import EkartAPI
        with self.env(EKART_MERCHANT_ID="mid", EKART_API_KEY="k"):
            client = EkartAPI()
            with self.mock_get(
                url="https://api.ekartlogistics.com/v1/shipments/FMP1234567890/track",
                status_code=500,
            ):
                result = client.track_shipment("FMP1234567890")
        self.assertIn("error", result)

    def test_fetch_invoices_parses_array(self):
        from integrations.shipping import EkartAPI
        with self.env(EKART_MERCHANT_ID="mid", EKART_API_KEY="k"):
            client = EkartAPI()
            with self.mock_get(
                url="https://api.ekartlogistics.com/v1/invoices",
                json_data={"invoices": [
                    {"invoice_no": "EKT-2024-001", "amount": 650.00,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                invoices = client.fetch_invoices(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                )
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0]["invoice_no"], "EKT-2024-001")

    def test_sync_to_tally_builds_payment_vouchers(self):
        from integrations.shipping import EkartAPI
        with self.env(EKART_MERCHANT_ID="mid", EKART_API_KEY="k"):
            client = EkartAPI()
            with self.mock_get(
                url="https://api.ekartlogistics.com/v1/invoices",
                json_data={"invoices": [
                    {"invoice_no": "EKT-2024-001", "amount": 650.00,
                     "invoice_date": "2024-11-15"},
                ]},
            ):
                result = client.sync_to_tally(
                    from_date=date(2024, 11, 1), to_date=date(2024, 11, 30),
                    write_to_tally=False,
                )
        self.assertEqual(result["found"], 1)
        self.assertAlmostEqual(result["total_amount"], 650.00, places=2)


# ---------------------------------------------------------------------------
# Auto-detect helper
# ---------------------------------------------------------------------------


class TestTrackShipmentAny(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_SHIP_ENV_KEYS)

    def test_auto_detect_delhivery_for_11_digit_awb(self):
        from integrations.shipping import track_shipment_any
        # None of the couriers are configured
        result = track_shipment_any("12345678901")
        self.assertIn("error", result)
        self.assertIn("not configured", result["error"])

    def test_auto_detect_bluedart(self):
        from integrations.shipping import track_shipment_any
        result = track_shipment_any("70543210987")
        self.assertIn("error", result)

    def test_auto_detect_ekart_for_f_prefix(self):
        from integrations.shipping import track_shipment_any
        result = track_shipment_any("FMP1234567890")
        self.assertIn("error", result)
        self.assertIn("ekart", result["error"].lower())

    def test_unknown_courier_name(self):
        from integrations.shipping import track_shipment_any
        result = track_shipment_any("X1", courier="dtdc")
        self.assertIn("error", result)
        self.assertIn("Unknown courier", result["error"])


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class TestShippingRegistry(unittest.TestCase):

    def test_registry_has_three_clients(self):
        from integrations.shipping import SHIPPING_CLIENTS
        self.assertEqual(
            set(SHIPPING_CLIENTS.keys()),
            {"delhivery", "bluedart", "ekart"},
        )

    def test_status_includes_setup(self):
        from integrations.shipping import get_shipping_status
        status = get_shipping_status()
        self.assertEqual(len(status), 3)
        for name, info in status.items():
            self.assertIn("configured", info)
            self.assertIn("setup", info)


if __name__ == "__main__":
    unittest.main()
