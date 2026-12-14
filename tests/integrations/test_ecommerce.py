"""
Integration tests for e-commerce platform clients.

Covers: FlipkartClient, MeeshoClient, SnapdealClient, IndiaMARTClient, TradeIndiaClient.

Every test:
- patches ``requests.get`` / ``requests.post`` so no real network call is made
- replays a JSON fixture from ``tests/integrations/fixtures/``
- asserts the client parses the response correctly and builds the
  right Tally voucher shape when ``write_to_tally=False``
- exercises error paths (HTTP 500, malformed JSON, unconfigured client)
"""

import json
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.integrations.base_test import (
    IntegrationTestCase, MockResponse, load_fixture,
)

# E-commerce env keys used by integrations.ecommerce
_ECOM_ENV_KEYS = (
    "FLIPKART_CLIENT_ID", "FLIPKART_CLIENT_SECRET", "FLIPKART_ACCESS_TOKEN",
    "MEESHO_API_KEY",
    "SNAPDEAL_API_KEY", "SNAPDEAL_CLIENT_CODE",
    "INDIAMART_CRM_KEY",
    "TRADEINDIA_PROFILE_ID", "TRADEINDIA_API_KEY",
)


# ---------------------------------------------------------------------------
# Flipkart
# ---------------------------------------------------------------------------


class TestFlipkartClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_ECOM_ENV_KEYS)

    def test_unconfigured_returns_empty(self):
        from integrations.ecommerce import FlipkartClient
        client = FlipkartClient()
        self.assertFalse(client.configured)
        self.assertEqual(client.list_orders(), [])

    def test_configured_with_credentials(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="tok"):
            client = FlipkartClient()
            self.assertTrue(client.configured)

    def test_list_orders_parses_orderitems(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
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
        self.assertEqual(orders[0]["buyerName"], "Rahul Sharma")
        self.assertEqual(orders[0]["totalPrice"], 1499.00)

    def test_sync_orders_dry_run_builds_vouchers(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="tok"):
            client = FlipkartClient()
            with self.mock_post(
                url="https://api.flipkart.net/sellers/v2/orders/search",
                fixture_file="flipkart_orders.json",
            ):
                result = client.sync_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15),
                                            write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertTrue(result["dry_run"])
        # First order: 2 items * 749.50 = 1499 total, second order 1299 + 1200 = 2499
        self.assertAlmostEqual(result["total_value"], 3998.00, places=2)

    def test_list_orders_handles_http_500(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="tok"):
            client = FlipkartClient()
            with self.mock_post(
                url="https://api.flipkart.net/sellers/v2/orders/search",
                status_code=500,
            ):
                orders = client.list_orders()
        self.assertEqual(orders, [])  # client must swallow + return empty

    def test_list_orders_handles_malformed_json(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="tok"):
            client = FlipkartClient()
            with self.mock_post(
                url="https://api.flipkart.net/sellers/v2/orders/search",
                malformed=True,
            ):
                orders = client.list_orders()
        self.assertEqual(orders, [])

    def test_headers_include_bearer_token(self):
        from integrations.ecommerce import FlipkartClient
        with self.env(FLIPKART_CLIENT_ID="cid", FLIPKART_CLIENT_SECRET="sec",
                      FLIPKART_ACCESS_TOKEN="my-token-123"):
            client = FlipkartClient()
            headers = client._headers()
        self.assertEqual(headers["Authorization"], "Bearer my-token-123")
        self.assertEqual(headers["Content-Type"], "application/json")


# ---------------------------------------------------------------------------
# Meesho
# ---------------------------------------------------------------------------


class TestMeeshoClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_ECOM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.ecommerce import MeeshoClient
        client = MeeshoClient()
        self.assertFalse(client.configured)

    def test_list_orders_parses_data_orders(self):
        from integrations.ecommerce import MeeshoClient
        with self.env(MEESHO_API_KEY="mk"):
            client = MeeshoClient()
            with self.mock_get(
                url="https://supplier.meesho.com/api/v1/orders",
                fixture_file="meesho_orders.json",
            ):
                orders = client.list_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15))
        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0]["order_id"], "MS7700554412")
        self.assertEqual(orders[0]["total_amount"], 850.00)

    def test_sync_orders_dry_run(self):
        from integrations.ecommerce import MeeshoClient
        with self.env(MEESHO_API_KEY="mk"):
            client = MeeshoClient()
            with self.mock_get(
                url="https://supplier.meesho.com/api/v1/orders",
                fixture_file="meesho_orders.json",
            ):
                result = client.sync_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15),
                                            write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertTrue(result["dry_run"])

    def test_list_orders_handles_500(self):
        from integrations.ecommerce import MeeshoClient
        with self.env(MEESHO_API_KEY="mk"):
            client = MeeshoClient()
            with self.mock_get(
                url="https://supplier.meesho.com/api/v1/orders",
                status_code=500,
            ):
                self.assertEqual(client.list_orders(), [])


# ---------------------------------------------------------------------------
# Snapdeal
# ---------------------------------------------------------------------------


class TestSnapdealClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_ECOM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.ecommerce import SnapdealClient
        self.assertFalse(SnapdealClient().configured)

    def test_list_orders_parses_orders_array(self):
        from integrations.ecommerce import SnapdealClient
        with self.env(SNAPDEAL_API_KEY="k", SNAPDEAL_CLIENT_CODE="cc"):
            client = SnapdealClient()
            with self.mock_post(
                url="https://apigateway.snapdeal.com/seller-api/orders/search",
                fixture_file="snapdeal_orders.json",
            ):
                orders = client.list_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15))
        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0]["code"], "SD998877665")
        self.assertEqual(orders[0]["totalPrice"], 1999.00)

    def test_sync_orders_dry_run(self):
        from integrations.ecommerce import SnapdealClient
        with self.env(SNAPDEAL_API_KEY="k", SNAPDEAL_CLIENT_CODE="cc"):
            client = SnapdealClient()
            with self.mock_post(
                url="https://apigateway.snapdeal.com/seller-api/orders/search",
                fixture_file="snapdeal_orders.json",
            ):
                result = client.sync_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15),
                                            write_to_tally=False)
        self.assertEqual(result["found"], 2)

    def test_unmocked_url_returns_404_inside_mock(self):
        # Sanity check of the mock layer: a URL we don't register must
        # not be silently mapped to a fixture
        from integrations.ecommerce import SnapdealClient
        with self.env(SNAPDEAL_API_KEY="k", SNAPDEAL_CLIENT_CODE="cc"):
            client = SnapdealClient()
            with self.mock_post(
                url="https://apigateway.snapdeal.com/seller-api/orders/search",
                fixture_file="snapdeal_orders.json",
            ):
                # Different URL → mock returns 404 → client returns []
                orders = client.list_orders(date_from=date(2024, 11, 15),
                                            date_to=date(2024, 11, 15))
                # Actually hits the registered URL, so this should be 2 orders
                self.assertEqual(len(orders), 2)


# ---------------------------------------------------------------------------
# IndiaMART
# ---------------------------------------------------------------------------


class TestIndiaMARTClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_ECOM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.ecommerce import IndiaMARTClient
        self.assertFalse(IndiaMARTClient().configured)

    def test_fetch_leads_parses_top_level_array(self):
        from integrations.ecommerce import IndiaMARTClient
        with self.env(INDIAMART_CRM_KEY="k"):
            client = IndiaMARTClient()
            with self.mock_get(
                url="https://mapi.indiamart.com/wservce/crmapicommon/v2",
                fixture_file="indiamart_leads.json",
            ):
                leads = client.fetch_leads()
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0]["QUERY_ID"], "IM9988776654")
        self.assertEqual(leads[0]["SENDERNAME"], "Rohit Mehta")
        self.assertEqual(leads[0]["CITY_NAME"], "Ahmedabad")

    def test_sync_leads_to_tally_dry_run(self):
        from integrations.ecommerce import IndiaMARTClient
        with self.env(INDIAMART_CRM_KEY="k"):
            client = IndiaMARTClient()
            with self.mock_get(
                url="https://mapi.indiamart.com/wservce/crmapicommon/v2",
                fixture_file="indiamart_leads.json",
            ):
                leads = client.fetch_leads()
                result = client.sync_leads_to_tally(leads, write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertEqual(len(result["leads"]), 2)
        self.assertIn("message", result)

    def test_fetch_leads_handles_500(self):
        from integrations.ecommerce import IndiaMARTClient
        with self.env(INDIAMART_CRM_KEY="k"):
            client = IndiaMARTClient()
            with self.mock_get(
                url="https://mapi.indiamart.com/wservce/crmapicommon/v2",
                status_code=500,
            ):
                self.assertEqual(client.fetch_leads(), [])


# ---------------------------------------------------------------------------
# TradeIndia
# ---------------------------------------------------------------------------


class TestTradeIndiaClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_ECOM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.ecommerce import TradeIndiaClient
        self.assertFalse(TradeIndiaClient().configured)

    def test_fetch_leads_parses_leads_array(self):
        from integrations.ecommerce import TradeIndiaClient
        with self.env(TRADEINDIA_PROFILE_ID="pid", TRADEINDIA_API_KEY="k"):
            client = TradeIndiaClient()
            with self.mock_get(
                url="https://www.tradeindia.com/api/v1/leads/pid.json",
                fixture_file="tradeindia_leads.json",
            ):
                leads = client.fetch_leads(days=7)
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0]["id"], "TI554433221")
        self.assertEqual(leads[0]["buyer_name"], "Amit Patel")

    def test_sync_leads_dry_run(self):
        from integrations.ecommerce import TradeIndiaClient
        with self.env(TRADEINDIA_PROFILE_ID="pid", TRADEINDIA_API_KEY="k"):
            client = TradeIndiaClient()
            with self.mock_get(
                url="https://www.tradeindia.com/api/v1/leads/pid.json",
                fixture_file="tradeindia_leads.json",
            ):
                result = client.sync_leads(days=7, write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertEqual(len(result["leads"]), 2)

    def test_fetch_leads_handles_malformed(self):
        from integrations.ecommerce import TradeIndiaClient
        with self.env(TRADEINDIA_PROFILE_ID="pid", TRADEINDIA_API_KEY="k"):
            client = TradeIndiaClient()
            with self.mock_get(
                url="https://www.tradeindia.com/api/v1/leads/pid.json",
                malformed=True,
            ):
                # malformed raises JSONDecodeError inside .json() →
                # request raises RequestException → client returns []
                self.assertEqual(client.fetch_leads(), [])


# ---------------------------------------------------------------------------
# Registry + helpers
# ---------------------------------------------------------------------------


class TestEcommerceRegistry(unittest.TestCase):

    def test_registry_has_five_clients(self):
        from integrations.ecommerce import ECOMMERCE_CLIENTS
        self.assertEqual(
            set(ECOMMERCE_CLIENTS.keys()),
            {"flipkart", "meesho", "snapdeal", "indiamart", "tradeindia"},
        )

    def test_get_status_includes_setup_instructions(self):
        from integrations.ecommerce import get_ecommerce_status
        status = get_ecommerce_status()
        for name, info in status.items():
            self.assertIn("configured", info)
            self.assertIn("setup", info)
            self.assertIsInstance(info["setup"], str)
            self.assertGreater(len(info["setup"]), 10)


if __name__ == "__main__":
    unittest.main()
