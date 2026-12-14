"""
JTech Tally Bridge - GST Return Filing via API

Pushes GSTR-1 and GSTR-3B data to GST portal via GST Suvidha Provider (GSP) API.

ENVIRONMENT VARIABLES:
- GSP_CLIENT_ID: GSP client ID
- GSP_CLIENT_SECRET: GSP client secret
- GSP_GSTIN: Taxpayer GSTIN
- GSP_USERNAME: GST portal username
- GSP_PASSWORD: GST portal password
- GSP_PROVIDER: GSP provider code (e.g. 'einvoice', 'mastersindia')

SETUP:
1. Register with a GSP (GST Suvidha Provider)
2. Get client_id, client_secret
3. Set env vars

Tier: Enterprise (gst_return_filing)
"""

import os
import json
import requests
from datetime import date, datetime
from typing import Dict, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)

GSP_URLS = {
    "einvoice": "https://einvoice.gst.gov.in",
    "mastersindia": "https://api.mastersindia.co",
    "cleartax": "https://api.cleartax.co",
    "spice": "https://api.spicegst.com",
}


def is_configured() -> bool:
    return bool(
        os.environ.get("GSP_CLIENT_ID") and
        os.environ.get("GSP_CLIENT_SECRET") and
        os.environ.get("GSP_GSTIN")
    )


def get_config_status() -> Dict:
    return {
        "configured": is_configured(),
        "provider": os.environ.get("GSP_PROVIDER", "not set"),
        "gstin": os.environ.get("GSP_GSTIN", ""),
        "setup": "Register with a GSP at https://www.gst.gov.in/gsp",
    }


_token = None
_token_expiry = None


def _get_auth_token() -> str:
    """Get OTP-based auth token from GST portal via GSP."""

    global _token, _token_expiry

    if _token and _token_expiry and datetime.utcnow() < _token_expiry:
        return _token

    provider = os.environ.get("GSP_PROVIDER", "mastersindia")
    base_url = GSP_URLS.get(provider, GSP_URLS["mastersindia"])

    url = f"{base_url}/v1.0/auth/token"
    body = {
        "client_id": os.environ["GSP_CLIENT_ID"],
        "client_secret": os.environ["GSP_CLIENT_SECRET"],
        "gstin": os.environ["GSP_GSTIN"],
        "username": os.environ.get("GSP_USERNAME", ""),
        "password": os.environ.get("GSP_PASSWORD", ""),
    }

    r = requests.post(url, json=body, timeout=30)
    data = r.json()

    if data.get("status") == 1:
        _token = data.get("data", {}).get("auth_token")
        from datetime import timedelta
        _token_expiry = datetime.utcnow() + timedelta(hours=1)
        return _token

    raise RuntimeError(f"GSP auth failed: {data}")


@requires_feature("gst_return_filing")
def file_gstr1(financial_period: str = None) -> Dict:
    """
    File GSTR-1 return via GSP API.

    Args:
        financial_period: e.g. "112024" (Nov 2024)
    """

    if not is_configured():
        return {
            "success": False,
            "error": "GSP not configured",
            "setup": get_config_status()["setup"],
        }

    from core.company_context import get_current_company_id
    company_id = get_current_company_id()

    # Generate GSTR-1 data from bridge
    from reports.gstr1 import generate_gstr1
    today = date.today()
    if not financial_period:
        financial_period = today.strftime("%m%Y")

    gstr1_data = generate_gstr1()

    # Convert to GST portal JSON format
    filing_payload = _convert_gstr1_to_filing_format(gstr1_data, financial_period)

    # Submit to GSP
    try:
        token = _get_auth_token()
        provider = os.environ.get("GSP_PROVIDER", "mastersindia")
        base_url = GSP_URLS.get(provider, GSP_URLS["mastersindia"])

        url = f"{base_url}/v1.0/taxpayerapi/gstr1/save"
        headers = {
            "auth-token": token,
            "gstin": os.environ["GSP_GSTIN"],
            "Content-Type": "application/json",
        }

        r = requests.post(url, json=filing_payload, headers=headers, timeout=60)
        data = r.json()

        if data.get("status") == 1:
            # File the return
            url_file = f"{base_url}/v1.0/taxpayerapi/gstr1/retsubmit"
            file_body = {
                "action": "RETDETUBMIT",
                "data": json.dumps({"ret_period": financial_period}),
                "st": "",
            }
            r2 = requests.post(url_file, json=file_body, headers=headers, timeout=60)
            file_data = r2.json()

            return {
                "success": file_data.get("status") == 1,
                "reference_id": file_data.get("data", {}).get("ref_id"),
                "arn": file_data.get("data", {}).get("arn"),
                "message": "GSTR-1 filed successfully" if file_data.get("status") == 1 else "Filing failed",
            }

        return {"success": False, "error": "Save failed", "data": data}

    except Exception as exc:
        log.error("GSTR-1 filing failed: %s", exc)
        return {"success": False, "error": str(exc)}


@requires_feature("gst_return_filing")
def file_gstr3b(financial_period: str = None) -> Dict:
    """File GSTR-3B return via GSP API."""

    if not is_configured():
        return {"success": False, "error": "GSP not configured"}

    from reports.gstr3b import generate_gstr3b
    gstr3b_data = generate_gstr3b()

    filing_payload = {
        "ret_period": financial_period or date.today().strftime("%m%Y"),
        "osup_det": {
            "txval": gstr3b_data["section_3_1_outward_supplies"]["taxable_value"],
            "iamt": gstr3b_data["section_3_1_outward_supplies"]["igst"],
            "camt": gstr3b_data["section_3_1_outward_supplies"]["cgst"],
            "samt": gstr3b_data["section_3_1_outward_supplies"]["sgst"],
        },
        "itc_elg": {
            "itc_avl": {
                "iamt": gstr3b_data["section_3_2_itc"]["igst"],
                "camt": gstr3b_data["section_3_2_itc"]["cgst"],
                "samt": gstr3b_data["section_3_2_itc"]["sgst"],
            },
        },
    }

    try:
        token = _get_auth_token()
        provider = os.environ.get("GSP_PROVIDER", "mastersindia")
        base_url = GSP_URLS.get(provider, GSP_URLS["mastersindia"])

        url = f"{base_url}/v1.0/taxpayerapi/gstr3b/save"
        headers = {"auth-token": token, "gstin": os.environ["GSP_GSTIN"]}

        r = requests.post(url, json=filing_payload, headers=headers, timeout=60)

        return {
            "success": r.json().get("status") == 1,
            "message": "GSTR-3B filed",
            "data": r.json(),
        }

    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _convert_gstr1_to_filing_format(gstr1_data, period):
    """Convert bridge GSTR-1 to GST portal format."""

    b2b_invoices = []
    for inv in gstr1_data.get("sections", {}).get("b2b", []):
        b2b_invoices.append({
            "inum": inv.get("voucher_number"),
            "idt": inv.get("voucher_date", "")[:4] + "-" + inv.get("voucher_date", "")[4:6] + "-" + inv.get("voucher_date", "")[6:8],
            "val": inv.get("total_invoice"),
            "ctin": inv.get("party_gstin"),
        })

    return {
        "gstin": os.environ.get("GSP_GSTIN", ""),
        "fp": period,
        "b2b": [{"ctin": inv["ctin"], "in": [{"inum": inv["inum"], "idt": inv["idt"], "val": inv["val"]}]} for inv in b2b_invoices],
    }


@requires_feature("gst_return_filing")
def get_filing_status(financial_period: str) -> Dict:
    """Check filing status for a period."""

    if not is_configured():
        return {"error": "GSP not configured"}

    try:
        token = _get_auth_token()
        provider = os.environ.get("GSP_PROVIDER", "mastersindia")
        base_url = GSP_URLS.get(provider, GSP_URLS["mastersindia"])

        url = f"{base_url}/v1.0/taxpayerapi/filingstatus"
        headers = {"auth-token": token, "gstin": os.environ["GSP_GSTIN"]}
        params = {"ret_period": financial_period}

        r = requests.get(url, headers=headers, params=params, timeout=30)
        return r.json()

    except Exception as exc:
        return {"error": str(exc)}
