"""Connectors package — Universal Accounting Bridge."""
from connectors.base import (
    AccountingConnector, CompanyInfo, LedgerInfo, VoucherInfo,
    register_connector, get_connector, list_connectors,
    get_active_connector,
)

# Auto-register all connectors (import triggers registration)
from connectors.tally_connector import TallyConnector
from connectors.zoho_books.client import ZohoBooksConnector
from connectors.busy.client import BusyConnector
from connectors.marg.client import MargConnector
from connectors.sap_b1.client import SAPB1Connector
from connectors.odoo.client import OdooConnector
from connectors.quickbooks.client import QuickBooksConnector
