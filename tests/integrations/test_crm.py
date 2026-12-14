"""
Integration tests for CRM clients.

Covers: ZohoCRMClient, SalesforceClient, HubSpotClient, PipedriveClient.
"""

import json
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.integrations.base_test import IntegrationTestCase

# CRM env keys
_CRM_ENV_KEYS = (
    "ZOHO_CRM_CLIENT_ID", "ZOHO_CRM_CLIENT_SECRET", "ZOHO_CRM_REFRESH_TOKEN",
    "ZOHO_CRM_DC",
    "SF_CLIENT_ID", "SF_CLIENT_SECRET", "SF_USERNAME", "SF_PASSWORD",
    "SF_SECURITY_TOKEN", "SF_LOGIN_URL",
    "HUBSPOT_ACCESS_TOKEN",
    "PIPEDRIVE_API_TOKEN", "PIPEDRIVE_COMPANY_DOMAIN",
)


# ---------------------------------------------------------------------------
# Zoho CRM
# ---------------------------------------------------------------------------


class TestZohoCRMClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_CRM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.crm import ZohoCRMClient
        self.assertFalse(ZohoCRMClient().configured)

    def test_configured_with_credentials(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            self.assertTrue(client.configured)
            self.assertEqual(client.dc, "in")

    def test_token_refresh_succeeds(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            with self.mock_post(
                url="https://accounts.zoho.in/oauth/v2/token",
                json_data={"access_token": "tok-abc", "expires_in": 3600},
            ):
                token = client._get_access_token()
        self.assertEqual(token, "tok-abc")
        # Token should be cached
        self.assertEqual(client._access_token, "tok-abc")
        self.assertIsNotNone(client._token_expiry)

    def test_token_refresh_failure_raises(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            with self.mock_post(
                url="https://accounts.zoho.in/oauth/v2/token",
                status_code=401,
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    client._get_access_token()
        self.assertIn("auth failed", str(ctx.exception).lower())

    def test_list_contacts_parses_data(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            # Mock token refresh + contact list call
            with self.mock_post(
                url="https://accounts.zoho.in/oauth/v2/token",
                json_data={"access_token": "tok-abc", "expires_in": 3600},
            ):
                with self.mock_get(
                    url="https://www.zohoapis.in/crm/v8/Contacts",
                    fixture_file="zoho_crm_contacts.json",
                ):
                    contacts = client.list_contacts()
        self.assertEqual(len(contacts), 2)
        self.assertEqual(contacts[0]["Full_Name"], "Arjun Krishnan")
        self.assertEqual(contacts[0]["GST_No"], "33ABCDE1234F1Z5")
        self.assertEqual(
            contacts[0]["Account_Name"]["name"], "Krishnan Traders"
        )

    def test_sync_to_tally_returns_formatted_contacts(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            with self.mock_post(
                url="https://accounts.zoho.in/oauth/v2/token",
                json_data={"access_token": "tok-abc", "expires_in": 3600},
            ):
                with self.mock_get(
                    url="https://www.zohoapis.in/crm/v8/Contacts",
                    fixture_file="zoho_crm_contacts.json",
                ):
                    result = client.sync_to_tally(write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertEqual(len(result["contacts"]), 2)
        self.assertEqual(result["contacts"][0]["name"], "Arjun Krishnan")
        self.assertEqual(result["contacts"][0]["gstin"], "33ABCDE1234F1Z5")

    def test_list_contacts_handles_500(self):
        from integrations.crm import ZohoCRMClient
        with self.env(ZOHO_CRM_CLIENT_ID="cid",
                      ZOHO_CRM_CLIENT_SECRET="sec",
                      ZOHO_CRM_REFRESH_TOKEN="rtok",
                      ZOHO_CRM_DC="in"):
            client = ZohoCRMClient()
            with self.mock_post(
                url="https://accounts.zoho.in/oauth/v2/token",
                json_data={"access_token": "tok-abc", "expires_in": 3600},
            ):
                with self.mock_get(
                    url="https://www.zohoapis.in/crm/v8/Contacts",
                    status_code=500,
                ):
                    self.assertEqual(client.list_contacts(), [])


# ---------------------------------------------------------------------------
# Salesforce
# ---------------------------------------------------------------------------


class TestSalesforceClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_CRM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.crm import SalesforceClient
        self.assertFalse(SalesforceClient().configured)

    def test_configured(self):
        from integrations.crm import SalesforceClient
        with self.env(SF_CLIENT_ID="cid", SF_CLIENT_SECRET="sec",
                      SF_USERNAME="u", SF_PASSWORD="p",
                      SF_SECURITY_TOKEN="tok"):
            client = SalesforceClient()
            self.assertTrue(client.configured)

    def test_authenticate_sets_token_and_instance(self):
        from integrations.crm import SalesforceClient
        with self.env(SF_CLIENT_ID="cid", SF_CLIENT_SECRET="sec",
                      SF_USERNAME="u", SF_PASSWORD="p",
                      SF_SECURITY_TOKEN="tok"):
            client = SalesforceClient()
            with self.mock_post(
                url="https://login.salesforce.com/services/oauth2/token",
                json_data={
                    "access_token": "tok-abc",
                    "instance_url": "https://acme.my.salesforce.com",
                },
            ):
                client._authenticate()
        self.assertEqual(client._access_token, "tok-abc")
        self.assertEqual(client._instance_url,
                         "https://acme.my.salesforce.com")

    def test_query_parses_records(self):
        from integrations.crm import SalesforceClient
        with self.env(SF_CLIENT_ID="cid", SF_CLIENT_SECRET="sec",
                      SF_USERNAME="u", SF_PASSWORD="p",
                      SF_SECURITY_TOKEN="tok"):
            client = SalesforceClient()
            with self.mock_post(
                url="https://login.salesforce.com/services/oauth2/token",
                json_data={
                    "access_token": "tok-abc",
                    "instance_url": "https://acme.my.salesforce.com",
                },
            ):
                # Authenticate first so client._instance_url is set
                # before query() builds the SOQL URL from it.
                client._authenticate()
                with self.mock_get(
                    url="https://acme.my.salesforce.com/services/data/v57.0/query",
                    fixture_file="salesforce_contacts.json",
                ):
                    records = client.query("SELECT Id FROM Contact")
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["Name"], "Vikram Desai")
        self.assertEqual(records[0]["Account"]["Name"], "Desai Distributors")

    def test_list_contacts_uses_soql(self):
        from integrations.crm import SalesforceClient
        with self.env(SF_CLIENT_ID="cid", SF_CLIENT_SECRET="sec",
                      SF_USERNAME="u", SF_PASSWORD="p",
                      SF_SECURITY_TOKEN="tok"):
            client = SalesforceClient()
            with self.mock_post(
                url="https://login.salesforce.com/services/oauth2/token",
                json_data={
                    "access_token": "tok-abc",
                    "instance_url": "https://acme.my.salesforce.com",
                },
            ):
                client._authenticate()
                with self.mock_get(
                    url="https://acme.my.salesforce.com/services/data/v57.0/query",
                    fixture_file="salesforce_contacts.json",
                ):
                    contacts = client.list_contacts()
        self.assertEqual(len(contacts), 2)

    def test_sync_to_tally_returns_formatted(self):
        from integrations.crm import SalesforceClient
        with self.env(SF_CLIENT_ID="cid", SF_CLIENT_SECRET="sec",
                      SF_USERNAME="u", SF_PASSWORD="p",
                      SF_SECURITY_TOKEN="tok"):
            client = SalesforceClient()
            with self.mock_post(
                url="https://login.salesforce.com/services/oauth2/token",
                json_data={
                    "access_token": "tok-abc",
                    "instance_url": "https://acme.my.salesforce.com",
                },
            ):
                client._authenticate()
                with self.mock_get(
                    url="https://acme.my.salesforce.com/services/data/v57.0/query",
                    fixture_file="salesforce_contacts.json",
                ):
                    result = client.sync_to_tally(write_to_tally=False)
        self.assertEqual(result["found"], 2)
        self.assertEqual(result["contacts"][0]["name"], "Vikram Desai")
        self.assertEqual(result["contacts"][0]["company"], "Desai Distributors")


# ---------------------------------------------------------------------------
# HubSpot
# ---------------------------------------------------------------------------


class TestHubSpotClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_CRM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.crm import HubSpotClient
        self.assertFalse(HubSpotClient().configured)

    def test_list_contacts_parses_results(self):
        from integrations.crm import HubSpotClient
        with self.env(HUBSPOT_ACCESS_TOKEN="tok"):
            client = HubSpotClient()
            with self.mock_get(
                url="https://api.hubapi.com/crm/v3/objects/contacts",
                fixture_file="hubspot_contacts.json",
            ):
                contacts = client.list_contacts()
        self.assertEqual(len(contacts), 2)
        # HubSpot wraps fields in "properties"
        self.assertEqual(contacts[0]["properties"]["firstname"], "Riya")
        self.assertEqual(contacts[0]["properties"]["email"],
                         "riya.shah@example.com")

    def test_sync_to_tally_flattens_properties(self):
        from integrations.crm import HubSpotClient
        with self.env(HUBSPOT_ACCESS_TOKEN="tok"):
            client = HubSpotClient()
            with self.mock_get(
                url="https://api.hubapi.com/crm/v3/objects/contacts",
                fixture_file="hubspot_contacts.json",
            ):
                result = client.sync_to_tally(write_to_tally=False)
        self.assertEqual(result["found"], 2)
        # sync_to_tally flattens properties into name/email/phone/company/city/state
        self.assertEqual(result["contacts"][0]["name"], "Riya Shah")
        self.assertEqual(result["contacts"][0]["company"], "Shah & Sons")
        self.assertEqual(result["contacts"][0]["city"], "Mumbai")

    def test_list_contacts_handles_500(self):
        from integrations.crm import HubSpotClient
        with self.env(HUBSPOT_ACCESS_TOKEN="tok"):
            client = HubSpotClient()
            with self.mock_get(
                url="https://api.hubapi.com/crm/v3/objects/contacts",
                status_code=500,
            ):
                self.assertEqual(client.list_contacts(), [])


# ---------------------------------------------------------------------------
# Pipedrive
# ---------------------------------------------------------------------------


class TestPipedriveClient(IntegrationTestCase):

    def setUp(self):
        self.clear_env(*_CRM_ENV_KEYS)

    def test_unconfigured(self):
        from integrations.crm import PipedriveClient
        self.assertFalse(PipedriveClient().configured)

    def test_base_url_uses_company_domain(self):
        from integrations.crm import PipedriveClient
        with self.env(PIPEDRIVE_API_TOKEN="tok",
                      PIPEDRIVE_COMPANY_DOMAIN="acmecorp"):
            client = PipedriveClient()
            self.assertEqual(
                client._base_url(),
                "https://acmecorp.pipedrive.com/api/v1",
            )

    def test_list_persons_parses_data(self):
        from integrations.crm import PipedriveClient
        with self.env(PIPEDRIVE_API_TOKEN="tok",
                      PIPEDRIVE_COMPANY_DOMAIN="acmecorp"):
            client = PipedriveClient()
            with self.mock_get(
                url="https://acmecorp.pipedrive.com/api/v1/persons",
                json_data={
                    "data": [
                        {"id": 1, "name": "Asha Kumar",
                         "email": [{"value": "asha@example.com"}],
                         "phone": [{"value": "+919876543210"}],
                         "org_id": {"name": "Kumar Industries"}},
                        {"id": 2, "name": "Vivek Anand",
                         "email": [{"value": "vivek@example.com"}],
                         "phone": [{"value": "+919876511234"}],
                         "org_id": {"name": "Anand Traders"}},
                    ],
                    "additional_data": {"pagination": {"more_items_in_collection": False}},
                },
            ):
                persons = client.list_persons()
        self.assertEqual(len(persons), 2)
        self.assertEqual(persons[0]["name"], "Asha Kumar")

    def test_sync_to_tally_returns_formatted(self):
        from integrations.crm import PipedriveClient
        with self.env(PIPEDRIVE_API_TOKEN="tok",
                      PIPEDRIVE_COMPANY_DOMAIN="acmecorp"):
            client = PipedriveClient()
            with self.mock_get(
                url="https://acmecorp.pipedrive.com/api/v1/persons",
                json_data={
                    "data": [
                        {"id": 1, "name": "Asha Kumar",
                         "email": [{"value": "asha@example.com"}],
                         "phone": [{"value": "+919876543210"}],
                         "org_id": {"name": "Kumar Industries"}},
                    ],
                },
            ):
                result = client.sync_to_tally(write_to_tally=False)
        self.assertEqual(result["found"], 1)
        self.assertEqual(result["contacts"][0]["name"], "Asha Kumar")
        # Pipedrive returns email/phone as a list of label-value dicts;
        # the client forwards the first entry as-is.
        self.assertEqual(result["contacts"][0]["email"],
                         {"value": "asha@example.com"})
        self.assertEqual(result["contacts"][0]["org"], "Kumar Industries")


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class TestCRMRegistry(unittest.TestCase):

    def test_registry_has_four_clients(self):
        from integrations.crm import CRM_CLIENTS
        self.assertEqual(
            set(CRM_CLIENTS.keys()),
            {"zoho_crm", "salesforce", "hubspot", "pipedrive"},
        )

    def test_get_status_includes_setup(self):
        from integrations.crm import get_crm_status
        status = get_crm_status()
        self.assertEqual(len(status), 4)
        for name, info in status.items():
            self.assertIn("configured", info)
            self.assertIn("setup", info)


if __name__ == "__main__":
    unittest.main()
