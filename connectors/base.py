"""
JTech Tally Bridge - Universal Accounting Connector Base

Abstract base class that ALL accounting software connectors implement.
This enables the bridge to work with ANY accounting system — not just Tally.

Architecture:
    JTech Bridge Core (reports, licensing, dashboard, AI)
         ↕
    Connector Base (abstract interface)
         ↕
    Tally | Zoho | Busy | Marg | SAP | Odoo | QuickBooks

Each connector implements the same interface:
- discover_companies()
- read_ledgers()
- read_groups()
- read_vouchers()
- write_voucher()
- test_connection()

The bridge's reports, AI, dashboard, etc. don't care which accounting
software is connected — they work with the standardized data format.

Tier: Enterprise (multi_accounting_connectors)
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from config.logging_config import get_logger

log = get_logger(__name__)


@dataclass
class CompanyInfo:
    """Standardized company info across all connectors."""
    name: str
    reserved_name: str = ""
    starting_from: str = ""
    books_from: str = ""
    fiscal_year: str = ""
    currency: str = "INR"
    gstin: str = ""


@dataclass
class LedgerInfo:
    """Standardized ledger/master info."""
    name: str
    reserved_name: str = ""
    parent_group: str = ""
    opening_balance: float = 0.0
    closing_balance: float = 0.0
    gstin: str = ""
    pan: str = ""
    email: str = ""
    phone: str = ""


@dataclass
class VoucherInfo:
    """Standardized voucher info."""
    voucher_type: str
    voucher_number: str
    voucher_date: str  # YYYYMMDD
    party: str = ""
    narration: str = ""
    amount: float = 0.0
    party_gstin: str = ""
    ledger_allocations: List[Dict] = field(default_factory=list)
    inventory_allocations: List[Dict] = field(default_factory=list)


class AccountingConnector(ABC):
    """
    Abstract base class for all accounting software connectors.

    Every connector (Tally, Zoho, Busy, etc.) must implement these methods.
    The bridge calls these methods — it doesn't know which software is connected.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Connector name (e.g. 'TallyPrime', 'Zoho Books')."""

    @property
    @abstractmethod
    def connector_type(self) -> str:
        """Connector type code (e.g. 'tally', 'zoho', 'busy')."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Check if this connector has valid credentials."""

    @abstractmethod
    def get_config_status(self) -> Dict:
        """Return configuration status for dashboard."""

    @abstractmethod
    def test_connection(self) -> Dict:
        """Test connection to the accounting software."""

    @abstractmethod
    def discover_companies(self) -> List[CompanyInfo]:
        """Discover available companies/entities."""

    @abstractmethod
    def read_ledgers(self, company_id: str) -> List[LedgerInfo]:
        """Read ledger master data."""

    @abstractmethod
    def read_groups(self, company_id: str) -> List[Dict]:
        """Read group master data."""

    @abstractmethod
    def read_vouchers(self, company_id: str, date_from: str,
                      date_to: str, voucher_type: str = None) -> List[VoucherInfo]:
        """Read vouchers for a date range."""

    @abstractmethod
    def write_voucher(self, company_id: str, voucher: VoucherInfo) -> Dict:
        """Create a voucher in the accounting software."""

    @abstractmethod
    def read_stock_items(self, company_id: str) -> List[Dict]:
        """Read stock item master."""

    @abstractmethod
    def read_voucher_types(self, company_id: str) -> List[Dict]:
        """Read voucher type master."""


# ============================================================================
# Connector Registry
# ============================================================================

_REGISTRY: Dict[str, type] = {}


def register_connector(connector_class: type):
    """Register a connector class."""

    # Get type code by instantiating (without calling __init__)
    # We use a class attribute instead
    type_code = getattr(connector_class, '_type_code', connector_class.__name__.lower())
    _REGISTRY[type_code] = connector_class
    log.info("Connector registered: %s (%s)", connector_class.__name__, type_code)
    return connector_class


def get_connector(connector_type: str) -> Optional[AccountingConnector]:
    """
    Get an instance of a connector by type.

    Args:
        connector_type: 'tally', 'zoho', 'busy', 'marg', 'sap', 'odoo', 'quickbooks'

    Returns: connector instance or None
    """

    cls = _REGISTRY.get(connector_type.lower())
    if cls:
        return cls()
    return None


def list_connectors() -> List[Dict]:
    """List all registered connectors."""

    result = []
    for type_code, cls in _REGISTRY.items():
        instance = cls()
        result.append({
            "type": type_code,
            "name": instance.name,
            "configured": instance.is_configured(),
            "config_status": instance.get_config_status(),
        })
    return result


def get_active_connector() -> Optional[AccountingConnector]:
    """
    Auto-detect the active accounting connector.

    Checks environment variables and returns the first configured connector.

    Priority order:
    1. ACCOUNTING_SOFTWARE env var (explicit)
    2. TallyPrime (if TALLY_HOST is set)
    3. Zoho Books (if ZOHO_REFRESH_TOKEN is set)
    4. Busy (if BUSY_API_KEY is set)
    5. Marg (if MARG_API_KEY is set)
    6. SAP B1 (if SAP_SERVER is set)
    7. Odoo (if ODOO_URL is set)
    8. QuickBooks (if QB_CLIENT_ID is set)
    """

    import os

    # Explicit override
    explicit = os.environ.get("ACCOUNTING_SOFTWARE", "").lower()
    if explicit:
        connector = get_connector(explicit)
        if connector and connector.is_configured():
            return connector

    # Auto-detect
    detection_order = [
        ("tally", ["TALLY_HOST", "TALLY_PORT"]),
        ("zoho", ["ZOHO_REFRESH_TOKEN"]),
        ("busy", ["BUSY_API_KEY"]),
        ("marg", ["MARG_API_KEY"]),
        ("sap_b1", ["SAP_SERVER"]),
        ("odoo", ["ODOO_URL"]),
        ("quickbooks", ["QB_CLIENT_ID"]),
    ]

    for connector_type, env_vars in detection_order:
        if all(os.environ.get(v) for v in env_vars):
            connector = get_connector(connector_type)
            if connector and connector.is_configured():
                log.info("Auto-detected connector: %s", connector_type)
                return connector

    # Default: Tally (existing behavior)
    from connectors.tally_connector import TallyConnector
    return TallyConnector()
