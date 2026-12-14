"""
JTech Tally Bridge - E-way bill generation (NIC API)

Generates e-way bills via NIC (National Informatics Centre) API
for goods movement > ₹50,000.

ENVIRONMENT VARIABLES NEEDED:
- EWB_USERNAME: NIC e-way bill portal username
- EWB_PASSWORD: NIC e-way bill portal password
- EWB_GSTIN: Supplier GSTIN

API ENDPOINTS:
- Auth: https://api.nic.in/einvoice/v1.04/auth
- Generate EWB: https://api.nic.in/einvoice/v1.04/ewaybill/ewayapi
- Cancel EWB: https://api.nic.in/einvoice/v1.04/ewayapi/Cancel
- Extend EWB: https://api.nic.in/einvoice/v1.04/ewayapi/ExtendVLD

Tier: Enterprise (eway_bill_generation)
"""

import os
from datetime import datetime
from typing import Optional

import requests

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)

NIC_BASE_URL = "https://api.nic.in/einvoice/v1.04"


def is_configured() -> bool:
    return bool(
        os.environ.get("EWB_USERNAME") and
        os.environ.get("EWB_PASSWORD") and
        os.environ.get("EWB_GSTIN")
    )


def get_config_status() -> dict:
    return {
        "configured": is_configured(),
        "has_username": bool(os.environ.get("EWB_USERNAME")),
        "has_password": bool(os.environ.get("EWB_PASSWORD")),
        "has_gstin": bool(os.environ.get("EWB_GSTIN")),
        "setup_instructions": (
            "1. Register at https://ewaybill1.gst.gov.in  \n"
            "2. Navigate to Registration > API Registration  \n"
            "3. Get username and password  \n"
            "4. Set env vars: EWB_USERNAME, EWB_PASSWORD, EWB_GSTIN"
        ),
    }


_ewb_token = None
_ewb_token_expiry = None


@requires_feature("eway_bill_generation")
def get_auth_token() -> str:
    """Get auth token from NIC API."""

    global _ewb_token, _ewb_token_expiry

    if _ewb_token and _ewb_token_expiry:
        if datetime.utcnow() < _ewb_token_expiry:
            return _ewb_token

    if not is_configured():
        raise RuntimeError("NIC API not configured")

    url = f"{NIC_BASE_URL}/auth"
    headers = {
        "Content-Type": "application/json",
        "gstin": os.environ["EWB_GSTIN"],
    }
    body = {
        "UserName": os.environ["EWB_USERNAME"],
        "Password": os.environ["EWB_PASSWORD"],
        "AppKey": os.environ.get("EWB_APP_KEY", ""),
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()
        _ewb_token = data.get("data") or data.get("access_token")

        from datetime import timedelta
        _ewb_token_expiry = datetime.utcnow() + timedelta(minutes=25)
        return _ewb_token
    except requests.RequestException as exc:
        raise RuntimeError(f"NIC auth failed: {exc}") from exc


def _build_ewb_payload(voucher: dict, transport_data: dict) -> dict:
    """Build e-way bill payload."""

    vdate = str(voucher.get("voucher_date", ""))
    if len(vdate) == 8:
        formatted_date = f"{vdate[:4]}-{vdate[4:6]}-{vdate[6:8]}"
    else:
        formatted_date = vdate

    # Calculate total invoice value
    total_value = voucher.get("amount", 0)
    for inv in voucher.get("inventory_allocations", []):
        total_value += (inv.get("cgst_amount") or 0) +                        (inv.get("sgst_amount") or 0) +                        (inv.get("igst_amount") or 0)

    # Get first inventory item for HSN
    first_item = voucher.get("inventory_allocations", [{}])[0] if voucher.get("inventory_allocations") else {}

    payload = {
        "userGstin": os.environ.get("EWB_GSTIN", ""),
        "supplyType": "O",  # Outward
        "subSupplyType": 1,  # Supply
        "docType": "INV",
        "docNo": voucher.get("voucher_number", ""),
        "docDate": formatted_date,
        "transactionType": 1,  # Regular
        "fromTrdName": "",  # Seller name from company master
        "fromGstin": os.environ.get("EWB_GSTIN", ""),
        "fromAddr1": "",
        "fromPlace": "",
        "fromPincode": 0,
        "fromStateCode": int(os.environ.get("EWB_GSTIN", "00")[:2] or "00"),
        "toTrdName": voucher.get("party", ""),
        "toGstin": voucher.get("party_gstin", ""),
        "toAddr1": "",
        "toPlace": "",
        "toPincode": 0,
        "toStateCode": int(voucher.get("party_gstin", "00")[:2] or "00"),
        "totalValue": total_value,
        "cgstValue": sum(i.get("cgst_amount", 0) or 0 for i in voucher.get("inventory_allocations", [])),
        "sgstValue": sum(i.get("sgst_amount", 0) or 0 for i in voucher.get("inventory_allocations", [])),
        "igstValue": sum(i.get("igst_amount", 0) or 0 for i in voucher.get("inventory_allocations", [])),
        "cessValue": sum(i.get("cess_amount", 0) or 0 for i in voucher.get("inventory_allocations", [])),
        "transporterId": transport_data.get("transporter_id", ""),
        "transporterName": transport_data.get("transporter_name", ""),
        "transDocNo": transport_data.get("transport_doc_no", ""),
        "transDocDate": transport_data.get("transport_doc_date", ""),
        "vehicleNo": transport_data.get("vehicle_no", ""),
        "vehicleType": "R",  # Regular
        "itemList": [
            {
                "itemNo": i + 1,
                "productName": inv.get("stock_item", ""),
                "productDesc": inv.get("stock_item", ""),
                "hsnCode": inv.get("hsn_code", ""),
                "quantity": int(inv.get("qty", 0) or 0),
                "unit": "NOS",
                "taxableAmount": inv.get("amount", 0),
                "sgstRate": inv.get("gst_rate", 0) / 2 if inv.get("gst_rate") else 0,
                "cgstRate": inv.get("gst_rate", 0) / 2 if inv.get("gst_rate") else 0,
                "igstRate": inv.get("gst_rate", 0) if inv.get("gst_rate") else 0,
            }
            for i, inv in enumerate(voucher.get("inventory_allocations", []))
        ],
    }
    return payload


@requires_feature("eway_bill_generation")
def generate_eway_bill(voucher_id: int, transport_data: dict = None) -> dict:
    """Generate e-way bill for a Sales voucher."""

    if not is_configured():
        return {
            "success": False,
            "configured": False,
            "error": "NIC API not configured",
            "setup": get_config_status()["setup_instructions"],
        }

    transport_data = transport_data or {}

    from storage.repositories.voucher_repo import get_voucher_with_allocations
    voucher = get_voucher_with_allocations(voucher_id)
    if not voucher:
        return {"success": False, "error": f"Voucher {voucher_id} not found"}

    payload = _build_ewb_payload(voucher, transport_data)

    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    url = f"{NIC_BASE_URL}/ewaybill/ewayapi"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "gstin": os.environ["EWB_GSTIN"],
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=60)
        response.raise_for_status()
        data = response.json()

        ewb_no = data.get("ewayBillNo") or data.get("EwbNo")
        ewb_date = data.get("ewayBillDate") or data.get("EwbDt")
        valid_until = data.get("validUpto") or data.get("VldUpto")

        if ewb_no:
            log.info("E-way bill generated: %s", ewb_no)

            from storage.database import get_connection
            with get_connection() as conn:
                conn.execute(
                    "UPDATE vouchers SET eway_bill_no = ?, eway_bill_date = ? WHERE id = ?",
                    (str(ewb_no), ewb_date, voucher_id),
                )

            return {
                "success": True,
                "eway_bill_no": str(ewb_no),
                "eway_bill_date": ewb_date,
                "valid_until": valid_until,
            }
        else:
            return {"success": False, "errors": data.get("error", str(data))}
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}


@requires_feature("eway_bill_generation")
def cancel_eway_bill(ewb_no: str, reason_code: int = 1,
                      reason_text: str = "Wrong entry") -> dict:
    """Cancel an e-way bill."""

    if not is_configured():
        return {"success": False, "error": "NIC not configured"}

    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    url = f"{NIC_BASE_URL}/ewaybill/ewayapi/Cancel"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "gstin": os.environ["EWB_GSTIN"],
    }
    body = {
        "ewbNo": int(ewb_no),
        "cancelRsnCode": reason_code,
        "cancelRmrk": reason_text,
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()
        return {"success": True, "cancel_date": data.get("cancelDate", "")}
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}


@requires_feature("eway_bill_generation")
def extend_validity(ewb_no: str, new_vehicle_no: str,
                     reason: str = "Vehicle breakdown") -> dict:
    """Extend e-way bill validity with new vehicle."""

    if not is_configured():
        return {"success": False, "error": "NIC not configured"}

    try:
        token = get_auth_token()
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    url = f"{NIC_BASE_URL}/ewaybill/ewayapi/ExtendVLD"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "gstin": os.environ["EWB_GSTIN"],
    }
    body = {
        "ewbNo": int(ewb_no),
        "vehicleNo": new_vehicle_no,
        "fromPlace": "",
        "fromState": 0,
        "reasonRem": reason,
        "transDocNo": "",
        "transDocDate": "",
    }

    try:
        response = requests.post(url, json=body, headers=headers, timeout=30)
        response.raise_for_status()
        return {"success": True, "data": response.json()}
    except requests.RequestException as exc:
        return {"success": False, "error": str(exc)}
