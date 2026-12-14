"""
JTech Tally Bridge - Tests for new integrations

Tests config status helpers and basic non-network functionality
of e-commerce, CRM, communication, banking, payment, cloud,
BI, government, HR/payroll, and shipping integrations.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# === E-commerce ===

def test_ecommerce_registry():
    from integrations.ecommerce import ECOMMERCE_CLIENTS, get_ecommerce_status

    assert "flipkart" in ECOMMERCE_CLIENTS
    assert "meesho" in ECOMMERCE_CLIENTS
    assert "snapdeal" in ECOMMERCE_CLIENTS
    assert "indiamart" in ECOMMERCE_CLIENTS
    assert "tradeindia" in ECOMMERCE_CLIENTS
    assert len(ECOMMERCE_CLIENTS) == 5

    status = get_ecommerce_status()
    for name in ECOMMERCE_CLIENTS:
        assert name in status
        assert "configured" in status[name]
        assert "setup" in status[name]


def test_ecommerce_flipkart_unconfigured():
    from integrations.ecommerce import FlipkartClient

    # Clear env to ensure unconfigured state
    for key in ("FLIPKART_CLIENT_ID", "FLIPKART_CLIENT_SECRET", "FLIPKART_ACCESS_TOKEN"):
        os.environ.pop(key, None)
    client = FlipkartClient()
    assert client.configured is False
    status = client.get_config_status()
    assert "setup_instructions" in status


# === CRM ===

def test_crm_registry():
    from integrations.crm import CRM_CLIENTS

    assert "zoho_crm" in CRM_CLIENTS
    assert "salesforce" in CRM_CLIENTS
    assert "hubspot" in CRM_CLIENTS
    assert "pipedrive" in CRM_CLIENTS
    assert len(CRM_CLIENTS) == 4


# === Communication ===

def test_communication_registry():
    from integrations.communication import COMMUNICATION_CLIENTS

    assert "telegram" in COMMUNICATION_CLIENTS
    assert "ms_teams" in COMMUNICATION_CLIENTS
    assert "slack" in COMMUNICATION_CLIENTS
    assert "email_smtp" in COMMUNICATION_CLIENTS
    assert len(COMMUNICATION_CLIENTS) == 4


def test_email_smtp_unconfigured():
    from integrations.communication import EmailSMTP

    for key in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"):
        os.environ.pop(key, None)
    client = EmailSMTP()
    assert client.configured is False
    assert client.host == "smtp.gmail.com"  # default
    assert client.port == 587


# === Banking ===

def test_banking_registry():
    from integrations.banking import BANKING_CLIENTS

    assert "rbi_aa" in BANKING_CLIENTS
    assert "hdfc_api" in BANKING_CLIENTS
    assert "icici_api" in BANKING_CLIENTS
    assert len(BANKING_CLIENTS) == 3


def test_rbi_aa_supported_fips():
    from integrations.banking import RBIAccountAggregator

    client = RBIAccountAggregator()
    assert "hdfc" in client.SUPPORTED_FIPS
    assert "icici" in client.SUPPORTED_FIPS
    assert "sbi" in client.SUPPORTED_FIPS
    assert client.SUPPORTED_FIPS["hdfc"] == "HDFC Bank"


def test_rbi_aa_supported_aas():
    from integrations.banking import RBIAccountAggregator

    client = RBIAccountAggregator()
    assert "finvu" in client.SUPPORTED_AAS
    assert "onemoney" in client.SUPPORTED_AAS
    assert client.SUPPORTED_AAS["finvu"].startswith("https://")


# === Payments ===

def test_payment_registry():
    from integrations.payments import PAYMENT_CLIENTS

    assert "phonepe" in PAYMENT_CLIENTS
    assert "stripe" in PAYMENT_CLIENTS
    assert "cashfree" in PAYMENT_CLIENTS
    assert len(PAYMENT_CLIENTS) == 3


def test_phonepe_unconfigured():
    from integrations.payments import PhonePeBusiness

    for key in ("PHONEPE_MERCHANT_ID", "PHONEPE_SALT"):
        os.environ.pop(key, None)
    client = PhonePeBusiness()
    assert client.configured is False
    assert client.salt_index == 1  # default


# === Cloud ===

def test_cloud_registry():
    from integrations.cloud_storage import CLOUD_CLIENTS

    assert "aws_s3" in CLOUD_CLIENTS
    assert "onedrive" in CLOUD_CLIENTS
    assert "dropbox" in CLOUD_CLIENTS
    assert len(CLOUD_CLIENTS) == 3


def test_aws_s3_unconfigured():
    from integrations.cloud_storage import AWSS3Backup

    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_S3_BUCKET"):
        os.environ.pop(key, None)
    client = AWSS3Backup()
    assert client.configured is False
    assert client.region == "ap-south-1"  # default Mumbai
    assert client.bucket == "jtech-tally-backup"


# === BI ===

def test_bi_registry():
    from integrations.bi_tools import BI_CLIENTS

    assert "tableau" in BI_CLIENTS
    assert "grafana" in BI_CLIENTS
    assert "looker" in BI_CLIENTS
    assert len(BI_CLIENTS) == 3


# === Government ===

def test_govt_registry():
    from integrations.government import GOVT_CLIENTS

    assert "gst_portal" in GOVT_CLIENTS
    assert "it_portal" in GOVT_CLIENTS
    assert "mca_portal" in GOVT_CLIENTS
    assert "epfo" in GOVT_CLIENTS
    assert len(GOVT_CLIENTS) == 4


def test_pan_verification_valid():
    from integrations.government import IncomeTaxPortal

    client = IncomeTaxPortal()
    # Valid format: 5 letters + 4 digits + 1 letter, 4th char indicates type
    result = client.verify_pan("ABCDE1234F")
    assert result["format_valid"] is True
    assert result["pan"] == "ABCDE1234F"


def test_pan_verification_invalid():
    from integrations.government import IncomeTaxPortal

    client = IncomeTaxPortal()
    # Too short
    result = client.verify_pan("INVALID")
    assert "error" in result


def test_pan_holder_types():
    from integrations.government import IncomeTaxPortal

    client = IncomeTaxPortal()
    # 4th character (index 3) determines holder type
    # PAN format: 5 letters + 4 digits + 1 letter (total 10 chars)
    # P = Individual
    result = client.verify_pan("AAAPX1234F")
    assert result["holder_type"] == "Individual"

    # C = Company
    result = client.verify_pan("AAACX1234F")
    assert result["holder_type"] == "Company"

    # H = HUF
    result = client.verify_pan("AAAHX1234F")
    assert result["holder_type"] == "HUF (Hindu Undivided Family)"


def test_cin_validation():
    from integrations.government import MCAPortal

    client = MCAPortal()
    result = client.validate_cin("U12345MH2022PTC123456")
    assert result["valid"] is True
    assert result["state"] == "Maharashtra"
    assert result["listing_status"] == "Unlisted Public"

    # Invalid length
    result = client.validate_cin("TOO_SHORT")
    assert result["valid"] is False


def test_mca_filings_due():
    from integrations.government import MCAPortal

    client = MCAPortal()
    filings = client.check_filings_due("U12345MH2022PTC123456")
    assert "annual_filings" in filings
    assert "event_based_filings" in filings
    form_names = [f["form"] for f in filings["annual_filings"]]
    assert "AOC-4" in form_names
    assert "MGT-7" in form_names
    assert "ADT-1" in form_names


def test_epfo_ecr_generation():
    from integrations.government import EPFOPortal

    client = EPFOPortal()
    employees = [
        {"uan": "100000000001", "member_name": "Rahul",
         "gross_wages": 30000, "epf_wages": 30000, "eps_wages": 15000,
         "edli_wages": 15000, "ee_share": 3600, "ee_eps_share": 1250,
         "er_share": 3600, "eps_share": 1250, "edli_share": 75,
         "nc_days": "0"},
    ]
    result = client.generate_ecr_file(employees, "122024", "/tmp/test_ecr.txt")
    assert result["status"] == "generated"
    assert result["employee_count"] == 1
    assert os.path.exists("/tmp/test_ecr.txt")
    # Cleanup
    os.remove("/tmp/test_ecr.txt")


# === HR/Payroll ===

def test_hr_registry():
    from integrations.hr_payroll import HR_CLIENTS

    assert "keka" in HR_CLIENTS
    assert "zoho_people" in HR_CLIENTS
    assert "greythr" in HR_CLIENTS
    assert len(HR_CLIENTS) == 3


# === Shipping ===

def test_shipping_registry():
    from integrations.shipping import SHIPPING_CLIENTS

    assert "delhivery" in SHIPPING_CLIENTS
    assert "bluedart" in SHIPPING_CLIENTS
    assert "ekart" in SHIPPING_CLIENTS
    assert len(SHIPPING_CLIENTS) == 3


def test_shipping_auto_detect():
    from integrations.shipping import track_shipment_any

    # Without configuration - should return error, not crash
    result = track_shipment_any("12345678901", courier="delhivery")
    assert "error" in result
    assert "not configured" in result["error"]


# === Cross-module tests ===

def test_all_status_helpers():
    """Verify all status helpers return well-formed dicts."""
    from integrations.ecommerce import get_ecommerce_status
    from integrations.crm import get_crm_status
    from integrations.communication import get_communication_status
    from integrations.banking import get_banking_status
    from integrations.payments import get_payment_status
    from integrations.cloud_storage import get_cloud_status
    from integrations.bi_tools import get_bi_status
    from integrations.government import get_govt_status
    from integrations.hr_payroll import get_hr_status
    from integrations.shipping import get_shipping_status

    helpers = [
        get_ecommerce_status, get_crm_status, get_communication_status,
        get_banking_status, get_payment_status, get_cloud_status,
        get_bi_status, get_govt_status, get_hr_status, get_shipping_status,
    ]
    for helper in helpers:
        result = helper()
        assert isinstance(result, dict)
        assert len(result) > 0
        for name, status in result.items():
            assert "configured" in status
            assert "setup" in status


def test_industries_list():
    """Verify industries registry."""
    from industries import list_industries, get_industry

    industries = list_industries()
    assert len(industries) == 8
    for key, meta in industries.items():
        assert "name" in meta
        assert "feature_flag" in meta
        assert "min_tier" in meta
        assert "market_size" in meta
        assert "modules" in meta
        assert len(meta["modules"]) >= 4

    # Test get_industry
    pharma = get_industry("pharma")
    assert pharma["name"] == "Pharmaceutical Retail & Distribution"

    # Test unknown
    assert get_industry("nonexistent") is None
