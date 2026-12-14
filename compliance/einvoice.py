"""
JTech Tally Bridge - E-invoice generation (IRP API)

Generates IRN (Invoice Reference Number) and QR code for B2B invoices
by calling the IRP (Invoice Registration Portal) API.

ENVIRONMENT VARIABLES NEEDED:
- IRP_CLIENT_ID: LWA client ID from IRP registration
- IRP_CLIENT_SECRET: LWA client secret
- IRP_GSTIN: Supplier GSTIN
- IRP_USERNAME: IRP portal username
- IRP_PASSWORD: IRP portal password
- IRP_ENVIRONMENT: 'production' or 'sandbox' (default: sandbox)

API ENDPOINTS:
- Auth: https://api.einvoice.nic.in/v1.04/auth
- Generate IRN: https://api.einvoice.nic.in/v1.04/eicore/irn
- Cancel IRN: https://api.einvoice.nic.in/v1.04/eicore/irn/cancel
- Get IRN: https://api.einvoice.nic.in/v1.04/eicore/irn/{irn}

Tier: Enterprise (einvoice_generation)
"""

import os
import json
import base64
from datetime import datetime, date
from typing import Optional

import requests

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# API base URLs
SANDBOX_URL = "https://api.einvoice.nic.in/v1.04"
PRODUCTION_URL = "https://api.einvoice.nic.in/v1.04"


def _get_base_url():
    env = os.environ.get("IRP_ENVIRONMENT", "sandbox").lower()
    return PRODUCTION_URL  # Both same currently; IRP handles sandbox via auth


def is_configured() -> bool:
    return bool(
        os.environ.get("IRP_CLIENT_ID") and
        os.environ.get("IRP_CLIENT_SECRET") and
        os.environ.get("IRP_GSTIN")
    )


def get_config_status() -> dict:
    """Return configuration status for dashboard display."""

    return {
        "configured": is_configured(),
        "environment": os.environ.get("IRP_ENVIRONMENT", "not set"),
        "has_client_id": bool(os.environ.get("IRP_CLIENT_ID")),
        "has_client_secret": bool(os.environ.get("IRP_CLIENT_SECRET")),
        "has_gstin": bool(os.environ.get("IRP_GSTIN")),
        "has_username": bool(os.environ.get("IRP_USERNAME")),
        "has_password": bool(os.environ.get("IRP_PASSWORD")),
        "setup_instructions": (
            "1. Register at https://einvoice1.gst.gov.in  \n"
            "2. Navigate to Registration > API Registration  \n"
            "3. Create API user and get client_id, client_secret  \n"
            "4. Set env vars: IRP_CLIENT_ID, IRP_CLIENT_SECRET,  \n"
            "   IRP_GSTIN, IRP_USERNAME, IRP_PASSWORD  \n"
            "5. Set IRP_ENVIRONMENT=sandbox for testing"
        ),
    }


# --- Authentication ---

_auth_token = None
_auth_token_expiry = None


@requires_feature("einvoice_generation")
def get_auth_token() -> str:
    """
    Get OAuth token from IRP API.
    Token is valid for 30 minutes. Cached in memory.
    """

    global _auth_token, _auth_token_expiry

    # Check cache
    if _auth_token and _auth_token_expiry:
        if datetime.utcnow() < _auth_token_expiry:
            return _auth_token

    if not is_configured():
        raise RuntimeError(
            "IRP API not configured. Set IRP_CLIENT_ID, IRP_CLIENT_SECRET, "
            "IRP_GSTIN, IRP_USERNAME, IRP_PASSWORD env vars."
        )

    client_id = os.environ["IRP_CLIENT_ID"]
    client_secret = os.environ["IRP_CLIENT_SECRET"]
    gstin = os.environ["IRP_GSTIN"]
    username = os.environ.get("IRP_USERNAME", "")
    password = os.environ.get("IRP_PASSWORD", "")

    # IRP uses a custom auth: base64(client_id:client_secret) in header
    # + encrypted username/password in body
    auth_header = base64.b64encode(
        f"{client_id}:{client_secret}".encode()
    ).decode()

    url = f"{_get_base_url()}/auth"

    headers = {
        "Authorization": auth_header,
        "Content-Type": "application/json",
        "gstin": gstin,
    }

    # Note: IRP requires password to be RSA-encrypted with their public key
    # For now, we send plain text (sandbox may accept)
    # Production needs proper RSA encryption
    body = {
        "UserName": username,
        "Password": password,
        "AppKey": client_secret[:32],  # Simplified
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()

        _auth_token = data.get("data") or data.get("access_token")
        # Token valid for 30 min, refresh at 25 min
        from datetime import timedelta
        _auth_token_expiry = datetime.utcnow() + timedelta(minutes=25)

        log.info("IRP auth token obtained, valid until %s", _auth_token_expiry)
        return _auth_token

    except requests.RequestException as exc:
        log.error("IRP auth failed: %s", exc)
        raise RuntimeError(f"IRP authentication failed: {exc}") from exc


# --- Build IRN payload ---

def _build_irn_payload(voucher: dict, company_gstin: str) -> dict:
    """Build the JSON payload for IRN generation per IRP schema."""

    vdate = str(voucher.get("voucher_date", ""))
    if len(vdate) == 8:
        formatted_date = f"{vdate[:4]}-{vdate[4:6]}-{vdate[6:8]}"
    else:
        formatted_date = vdate

    # Extract party GSTIN from voucher
    party_gstin = voucher.get("party_gstin", "")

    # Build line items from inventory allocations
    items = []
    for inv in voucher.get("inventory_allocations", []):
        items.append({
            "SlNo": str(len(items) + 1),
            "PrdDesc": inv.get("stock_item", ""),
            "HsnCd": inv.get("hsn_code", ""),
            "Qty": int(inv.get("qty", 1) or 1),
            "Unit": "NOS",
            "UnitPrice": inv.get("rate", 0),
            "TotAmt": inv.get("amount", 0),
            "AssAmt": inv.get("amount", 0),
            "GstRt": inv.get("gst_rate", 0),
            "IgstAmt": inv.get("igst_amount", 0),
            "CgstAmt": inv.get("cgst_amount", 0),
            "SgstAmt": inv.get("sgst_amount", 0),
        })

    # Calculate totals
    total_amount = sum(i["TotAmt"] for i in items) or voucher.get("amount", 0)
    total_igst = sum(i["IgstAmt"] for i in items)
    total_cgst = sum(i["CgstAmt"] for i in items)
    total_sgst = sum(i["SgstAmt"] for i in items)

    payload = {
        "Irn": "",
        "AckNo": "",
        "AckDt": "",
        "TranType": "Sale",
        "Typ": "Invoice",
        "DocDtls": {
            "Typ": "INV",
            "No": voucher.get("voucher_number", ""),
            "Dt": formatted_date,
        },
        "SellerDtls": {
            "Gstin": company_gstin,
            "LglNm": "",  # Fill from company master
            "Addr1": "",
            "Loc": "",
            "Pin": 0,
            "Stcd": company_gstin[:2],
        },
        "BuyerDtls": {
            "Gstin": party_gstin,
            "LglNm": voucher.get("party", ""),
            "Addr1": "",
            "Loc": "",
            "Pin": 0,
            "Stcd": party_gstin[:2] if party_gstin else "",
        },
        "ItemList": items,
        "ValDtls": {
            "AssVal": total_amount,
            "IgstVal": total_igst,
            "CgstVal": total_cgst,
            "SgstVal": total_sgst,
            "TotInvVal": total_amount + total_igst + total_cgst + total_sgst,
        },
    }

    return payload


# --- Generate IRN ---

@requires_feature("einvoice_generation")
def generate_irn(voucher_id: int) -> dict:
    """
    Generate IRN for a Sales voucher.

    Args:
        voucher_id: voucher ID from DB

    Returns:
        {
            "success": bool,
            "irn": str,
            "ack_no": str,
            "ack_date": str,
            "qr_code": str (base64 PNG),
            "signed_invoice": str,
            "errors": [str]
        }
    """

    if not is_configured():
        return {
            "success": False,
            "configured": False,
            "error": "IRP API not configured. Run get_config_status() for setup instructions.",
            "setup": get_config_status()["setup_instructions"],
        }

    # Load voucher from DB
    from storage.repositories.voucher_repo import get_voucher_with_allocations
    from core.company_context import get_current_company_id

    voucher = get_voucher_with_allocations(voucher_id)
    if not voucher:
        return {"success": False, "error": f"Voucher {voucher_id} not found"}

    if voucher["voucher_type"] != "Sales":
        return {"success": False, "error": "IRN can only be generated for Sales vouchers"}

    company_gstin = os.environ["IRP_GSTIN"]

    # Build payload
    payload = _build_irn_payload(voucher, company_gstin)

    # Get auth token
    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    # Call IRP API
    url = f"{_get_base_url()}/eicore/irn"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "gstin": company_gstin,
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        response.raise_for_status()
        data = response.json()

        if data.get("status") == 1 or data.get("Irn"):
            irn = data.get("Irn", "")
            ack_no = data.get("AckNo", "")
            ack_date = data.get("AckDt", "")
            qr_code = data.get("SignedQRCode", "")
            signed_invoice = data.get("SignedInvoice", "")

            log.info("IRN generated: %s, ack_no=%s", irn, ack_no)

            # Write IRN back to voucher in DB
            from storage.database import get_connection
            with get_connection() as conn:
                conn.execute(
                    "UPDATE vouchers SET irn = ?, ack_no = ?, ack_date = ? WHERE id = ?",
                    (irn, ack_no, ack_date, voucher_id),
                )

            # Audit log
            from services.audit_trail import log_action
            log_action(
                action="einvoice.irn.generated",
                entity_type="voucher",
                entity_id=str(voucher_id),
                after={"irn": irn, "ack_no": ack_no},
            )

            return {
                "success": True,
                "irn": irn,
                "ack_no": ack_no,
                "ack_date": ack_date,
                "qr_code": qr_code,
                "signed_invoice": signed_invoice,
            }
        else:
            error_msgs = data.get("ErrorDtls", {}).get("ErrorMessage", [])
            return {
                "success": False,
                "errors": error_msgs if isinstance(error_msgs, list) else [str(error_msgs)],
                "raw_response": data,
            }

    except requests.RequestException as exc:
        log.error("IRN generation API call failed: %s", exc)
        return {"success": False, "error": f"API call failed: {exc}"}


@requires_feature("einvoice_generation")
def cancel_irn(irn: str, reason_code: int = 1, reason_text: str = "Wrong entry") -> dict:
    """Cancel an already-generated IRN."""

    if not is_configured():
        return {"success": False, "error": "IRP not configured"}

    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    url = f"{_get_base_url()}/eicore/irn/cancel"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "gstin": os.environ["IRP_GSTIN"],
    }
    body = {
        "Irn": irn,
        "CnlRsn": reason_code,
        "CnlRem": reason_text,
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()

        return {
            "success": data.get("status") == 1,
            "irn": irn,
            "cancel_date": data.get("CancelDate", ""),
            "raw_response": data,
        }
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}


@requires_feature("einvoice_generation")
def get_irn_details(irn: str) -> dict:
    """Fetch IRN details from IRP."""

    if not is_configured():
        return {"success": False, "error": "IRP not configured"}

    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    url = f"{_get_base_url()}/eicore/irn/{irn}"
    headers = {
        "Authorization": f"Bearer {token}",
        "gstin": os.environ["IRP_GSTIN"],
    }

    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        return {"success": True, "data": response.json()}
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}
