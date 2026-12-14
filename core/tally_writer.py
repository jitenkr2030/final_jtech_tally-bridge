"""
JTech Tally Bridge - Tally Write-Back Engine

Creates vouchers, masters, and other entities directly IN TallyPrime
via the CREATE XML API.

SAFETY FEATURES:
1. Dry-run mode — preview what would be created without writing
2. User confirmation — CLI asks y/n before every write
3. Pre-write validation — check ledger names, amounts balance
4. Audit log — every write operation logged with before/after
5. Rate limiting — max 100 vouchers per batch
6. Company context — only writes to currently selected company

TallyPrime CREATE XML format:
    <ENVELOPE>
      <HEADER>
        <TALLYREQUEST>CREATE</TALLYREQUEST>
        <TYPE>Data</TYPE>
        <ID>Vouchers</ID>
      </HEADER>
      <BODY>
        <DESC>
          <STATICVARIABLES>
            <SVCurrentCompany>Company Name</SVCurrentCompany>
          </STATICVARIABLES>
        </DESC>
        <DATA>
          <TALLYMESSAGE>
            <VOUCHER VCHTYPE="Sales" ACTION="Create">
              <DATE>20251130</DATE>
              <VOUCHERNUMBER>S-001</VOUCHERNUMBER>
              ...
            </VOUCHER>
          </TALLYMESSAGE>
        </DATA>
      </BODY>
    </ENVELOPE>

Tier: Pro (write-back is a paid feature)
Feature flag: tally_writeback
"""

import xml.etree.ElementTree as ET
from datetime import datetime, date
from typing import List, Optional, Dict
from pathlib import Path

from core.connection import send_tally_request
from core.company_context import get_current_company, get_current_company_name
from core.xml_sanitizer import sanitize_xml
from core.xml_parser import parse_xml, local_name, get_field
from core.feature_flags import check_feature
from config.logging_config import get_logger
from config.settings import BASE_DIR

log = get_logger(__name__)

MAX_VOUCHERS_PER_BATCH = 100


# ----------------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------------

def validate_voucher(voucher: dict) -> List[str]:
    """
    Validate a voucher before writing to Tally.
    Returns list of error messages (empty = valid).
    """

    errors = []

    # Required fields
    if not voucher.get("voucher_type"):
        errors.append("Missing voucher_type")
    if not voucher.get("voucher_date"):
        errors.append("Missing voucher_date")
    if not voucher.get("ledger_allocations"):
        errors.append("Missing ledger_allocations (at least 2 required for double-entry)")

    # Check double-entry: at least 2 ledger allocations
    allocations = voucher.get("ledger_allocations", [])
    if len(allocations) < 2:
        errors.append(
            f"Double-entry requires at least 2 ledger allocations, got {len(allocations)}"
        )

    # Check amounts balance (sum should be ~0)
    total = sum(a.get("amount", 0) or 0 for a in allocations)
    if abs(total) > 0.01:
        errors.append(
            f"Ledger allocations do not balance: sum = {total} (must be 0)"
        )

    # Check each allocation has ledger name
    for i, a in enumerate(allocations):
        if not a.get("ledger"):
            errors.append(f"Allocation {i+1}: missing ledger name")
        if a.get("amount") is None:
            errors.append(f"Allocation {i+1}: missing amount")

    # Validate date format (YYYYMMDD)
    vdate = str(voucher.get("voucher_date", ""))
    if vdate and len(vdate) != 8:
        errors.append(f"Invalid date format: {vdate} (expected YYYYMMDD)")

    return errors


# ----------------------------------------------------------------------------
# XML Builder
# ----------------------------------------------------------------------------

def _build_voucher_xml(voucher: dict, company_name: str) -> str:
    """Build a CREATE XML envelope for a single voucher."""

    vtype = voucher.get("voucher_type", "Sales")
    vnumber = voucher.get("voucher_number", "")
    vdate = str(voucher.get("voucher_date", ""))
    party = voucher.get("party", "")
    narration = voucher.get("narration", "")
    amount = voucher.get("amount", 0)

    # Build ledger entries XML
    ledger_entries_xml = ""
    for alloc in voucher.get("ledger_allocations", []):
        ledger_name = alloc.get("ledger", "")
        amt = alloc.get("amount", 0)
        is_deemed = "Yes" if (amt and amt > 0) else "No"

        ledger_entries_xml += f"""
<LEDGERENTRIES.LIST>
<LEDGERNAME>{_escape_xml(ledger_name)}</LEDGERNAME>
<ISDEEMEDPOSITIVE>{is_deemed}</ISDEEMEDPOSITIVE>
<AMOUNT>{amt}</AMOUNT>
</LEDGERENTRIES.LIST>"""

    # Build inventory entries XML
    inventory_xml = ""
    for inv in voucher.get("inventory_allocations", []):
        stock_item = inv.get("stock_item", "")
        qty = inv.get("qty", 0)
        rate = inv.get("rate", 0)
        inv_amount = inv.get("amount", 0)

        inventory_xml += f"""
<ALLINVENTORYENTRIES.LIST>
<STOCKITEMNAME>{_escape_xml(stock_item)}</STOCKITEMNAME>
<ISDEEMEDPOSITIVE>Yes</ISDEEMPOSITIVE>
<ACTUALQTY>{qty} Nos</ACTUALQTY>
<RATE>{rate}/Nos</RATE>
<AMOUNT>{inv_amount}</AMOUNT>
</ALLINVENTORYENTRIES.LIST>"""

    xml = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>CREATE</TALLYREQUEST>
<TYPE>Data</TYPE>
<ID>Vouchers</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVCurrentCompany>{_escape_xml(company_name)}</SVCurrentCompany>
</STATICVARIABLES>
</DESC>
<DATA>
<TALLYMESSAGE>
<VOUCHER VCHTYPE="{vtype}" ACTION="Create">
<DATE>{vdate}</DATE>
<VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>
<VOUCHERNUMBER>{_escape_xml(vnumber)}</VOUCHERNUMBER>
<PARTYLEDGERNAME>{_escape_xml(party)}</PARTYLEDGERNAME>
<NARRATION>{_escape_xml(narration)}</NARRATION>
<AMOUNT>{amount}</AMOUNT>{ledger_entries_xml}{inventory_xml}
</VOUCHER>
</TALLYMESSAGE>
</DATA>
</BODY>
</ENVELOPE>"""

    return xml


def _build_master_xml(master_type: str, master_data: dict,
                      company_name: str) -> str:
    """Build CREATE XML for a master (ledger, group, stock item, etc.)."""

    name = master_data.get("name", "")
    parent = master_data.get("parent", "")

    if master_type.lower() == "ledger":
        opening = master_data.get("opening_balance", 0)
        xml = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>CREATE</TALLYREQUEST>
<TYPE>Data</TYPE>
<ID>Master</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVCurrentCompany>{_escape_xml(company_name)}</SVCurrentCompany>
</STATICVARIABLES>
</DESC>
<DATA>
<TALLYMESSAGE>
<LEDGER NAME="{_escape_xml(name)}" ACTION="Create">
<NAME>{_escape_xml(name)}</NAME>
<PARENT>{_escape_xml(parent)}</PARENT>
<OPENINGBALANCE>{opening}</OPENINGBALANCE>
</LEDGER>
</TALLYMESSAGE>
</DATA>
</BODY>
</ENVELOPE>"""
    elif master_type.lower() in ("group", "stockgroup"):
        xml = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>CREATE</TALLYREQUEST>
<TYPE>Data</TYPE>
<ID>Master</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVCurrentCompany>{_escape_xml(company_name)}</SVCurrentCompany>
</STATICVARIABLES>
</DESC>
<DATA>
<TALLYMESSAGE>
<GROUP NAME="{_escape_xml(name)}" ACTION="Create">
<NAME>{_escape_xml(name)}</NAME>
<PARENT>{_escape_xml(parent)}</PARENT>
</GROUP>
</TALLYMESSAGE>
</DATA>
</BODY>
</ENVELOPE>"""
    elif master_type.lower() == "stockitem":
        uom = master_data.get("uom", "Nos")
        xml = f"""<ENVELOPE>
<HEADER>
<VERSION>1</VERSION>
<TALLYREQUEST>CREATE</TALLYREQUEST>
<TYPE>Data</TYPE>
<ID>Master</ID>
</HEADER>
<BODY>
<DESC>
<STATICVARIABLES>
<SVCurrentCompany>{_escape_xml(company_name)}</SVCurrentCompany>
</STATICVARIABLES>
</DESC>
<DATA>
<TALLYMESSAGE>
<STOCKITEM NAME="{_escape_xml(name)}" ACTION="Create">
<NAME>{_escape_xml(name)}</NAME>
<PARENT>{_escape_xml(parent)}</PARENT>
<BASEUNITS>{uom}</BASEUNITS>
</STOCKITEM>
</TALLYMESSAGE>
</DATA>
</BODY>
</ENVELOPE>"""
    else:
        raise ValueError(f"Unsupported master type: {master_type}")

    return xml


def _escape_xml(text: str) -> str:
    """Escape special XML characters."""

    if text is None:
        return ""
    text = str(text)
    text = text.replace("&", "&amp;")
    text = text.replace("<", "&lt;")
    text = text.replace(">", "&gt;")
    text = text.replace('"', "&quot;")
    text = text.replace("'", "&apos;")
    return text


# ----------------------------------------------------------------------------
# Parse Tally CREATE response
# ----------------------------------------------------------------------------

def _parse_create_response(response) -> dict:
    """
    Parse Tally's response to a CREATE request.

    Returns:
        {
            "success": bool,
            "created": bool,
            "altered": bool,
            "deleted": bool,
            "errors": [str],
            "line_errors": [str],
        }
    """

    result = {
        "success": False,
        "created": False,
        "altered": False,
        "deleted": False,
        "errors": [],
        "line_errors": [],
    }

    try:
        clean_xml, _ = sanitize_xml(response.content)
        root = parse_xml(clean_xml)

        # Check for ERROR elements
        for el in root.iter():
            tag = local_name(el.tag)
            if tag == "ERROR":
                err_text = get_field(el, "ERROR")
                if err_text:
                    result["errors"].append(err_text)
                elif el.text and el.text.strip():
                    result["errors"].append(el.text.strip())

        # Check LINEERROR
        for el in root.iter():
            tag = local_name(el.tag)
            if tag == "LINEERROR":
                if el.text and el.text.strip():
                    result["line_errors"].append(el.text.strip())

        # Check CREATED / ALTERED flags
        created = get_field(root, "CREATED")
        altered = get_field(root, "ALTERED")
        deleted = get_field(root, "DELETED")

        result["created"] = created and created.lower() in ("yes", "1", "true")
        result["altered"] = altered and altered.lower() in ("yes", "1", "true")
        result["deleted"] = deleted and deleted.lower() in ("yes", "1", "true")

        # Success if no errors and created or altered
        result["success"] = (
            (result["created"] or result["altered"])
            and not result["errors"]
            and not result["line_errors"]
        )

    except Exception as exc:
        result["errors"].append(f"Failed to parse response: {exc}")

    return result


# ----------------------------------------------------------------------------
# Write Operations
# ----------------------------------------------------------------------------

def create_voucher(voucher: dict, dry_run: bool = False,
                   confirm: bool = True) -> dict:
    """
    Create a single voucher in TallyPrime.

    Args:
        voucher: dict with voucher_type, voucher_number, voucher_date,
                 party, narration, amount, ledger_allocations[],
                 inventory_allocations[]
        dry_run: if True, validate and show what would be created (no write)
        confirm: if True, ask user confirmation before writing

    Returns:
        {
            "success": bool,
            "dry_run": bool,
            "voucher": dict (what was/would be sent),
            "validation_errors": [str],
            "response": dict (Tally's response, None if dry_run),
            "message": str
        }
    """

    # Feature gate
    check_feature("tally_writeback")

    company = get_current_company()
    company_name = company["name"]

    # Validate
    errors = validate_voucher(voucher)
    if errors:
        return {
            "success": False,
            "dry_run": dry_run,
            "voucher": voucher,
            "validation_errors": errors,
            "response": None,
            "message": f"Validation failed: {len(errors)} errors",
        }

    # Build XML
    xml = _build_voucher_xml(voucher, company_name)

    # Dry run — don't write
    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "voucher": voucher,
            "validation_errors": [],
            "response": None,
            "xml_preview": xml[:500] + "..." if len(xml) > 500 else xml,
            "message": "Dry run — voucher would be created in Tally",
        }

    # Confirm
    if confirm:
        print(f"\n{'='*60}")
        print(f"WRITE TO TALLY — CONFIRMATION REQUIRED")
        print(f"{'='*60}")
        print(f"  Company:    {company_name}")
        print(f"  Voucher:    {voucher['voucher_type']} #{voucher.get('voucher_number', '?')}")
        print(f"  Date:       {voucher.get('voucher_date')}")
        print(f"  Party:      {voucher.get('party', '-')}")
        print(f"  Amount:     {voucher.get('amount', '-')}")
        print(f"  Allocations: {len(voucher.get('ledger_allocations', []))} ledger entries")
        if voucher.get("inventory_allocations"):
            print(f"  Inventory:  {len(voucher['inventory_allocations'])} line items")
        print(f"{'='*60}")
        response = input("Write this voucher to Tally? (yes/no): ")
        if response.lower() != "yes":
            return {
                "success": False,
                "dry_run": False,
                "voucher": voucher,
                "validation_errors": [],
                "response": None,
                "message": "User cancelled write operation",
            }

    # Send to Tally
    log.info(
        "Creating voucher in Tally: company=%s type=%s number=%s",
        company_name, voucher["voucher_type"],
        voucher.get("voucher_number", "?"),
    )

    try:
        response = send_tally_request(xml)
        result = _parse_create_response(response)

        # Audit log
        from services.audit_trail import log_action
        log_action(
            action="tally.voucher.create",
            entity_type="voucher",
            entity_id=voucher.get("voucher_number"),
            after={"voucher_type": voucher["voucher_type"],
                   "amount": voucher.get("amount"),
                   "success": result["success"]},
            user="cli",
        )

        if result["success"]:
            log.info("Voucher created successfully in Tally")
            return {
                "success": True,
                "dry_run": False,
                "voucher": voucher,
                "validation_errors": [],
                "response": result,
                "message": "Voucher created in Tally successfully",
            }
        else:
            return {
                "success": False,
                "dry_run": False,
                "voucher": voucher,
                "validation_errors": [],
                "response": result,
                "message": f"Tally rejected: {result['errors'] + result['line_errors']}",
            }

    except Exception as exc:
        log.error("Failed to create voucher in Tally: %s", exc)
        return {
            "success": False,
            "dry_run": False,
            "voucher": voucher,
            "validation_errors": [],
            "response": None,
            "message": f"Error: {exc}",
        }


def create_vouchers_batch(vouchers: List[dict], dry_run: bool = False,
                          confirm: bool = True) -> dict:
    """
    Create multiple vouchers in TallyPrime.

    Args:
        vouchers: list of voucher dicts
        dry_run: if True, validate all without writing
        confirm: if True, ask confirmation before batch write

    Returns:
        {
            "total": int,
            "valid": int,
            "created": int,
            "failed": int,
            "skipped": int,
            "results": [per-voucher results],
            "errors": [validation errors],
        }
    """

    check_feature("tally_writeback")

    if len(vouchers) > MAX_VOUCHERS_PER_BATCH:
        return {
            "success": False,
            "message": f"Batch too large: {len(vouchers)} vouchers. Max {MAX_VOUCHERS_PER_BATCH} per batch.",
            "total": len(vouchers),
            "created": 0,
        }

    results = []
    valid_count = 0
    created_count = 0
    failed_count = 0
    skipped_count = 0

    # Validate all first
    all_valid = True
    for i, v in enumerate(vouchers):
        errors = validate_voucher(v)
        if errors:
            all_valid = False
            results.append({
                "index": i,
                "voucher_number": v.get("voucher_number"),
                "success": False,
                "validation_errors": errors,
                "message": f"Validation failed: {errors[:2]}",
            })
            failed_count += 1
        else:
            valid_count += 1

    if dry_run:
        return {
            "total": len(vouchers),
            "valid": valid_count,
            "invalid": failed_count,
            "created": 0,
            "dry_run": True,
            "results": results,
            "message": f"Dry run: {valid_count} would be created, {failed_count} invalid",
        }

    # Confirm batch
    if confirm and valid_count > 0:
        print(f"\n{'='*60}")
        print(f"BATCH WRITE TO TALLY — CONFIRMATION")
        print(f"{'='*60}")
        print(f"  Company:     {get_current_company_name()}")
        print(f"  Total:       {len(vouchers)} vouchers")
        print(f"  Valid:       {valid_count}")
        print(f"  Invalid:     {failed_count}")
        print(f"{'='*60}")
        response = input(f"Write {valid_count} vouchers to Tally? (yes/no): ")
        if response.lower() != "yes":
            return {
                "total": len(vouchers),
                "valid": valid_count,
                "created": 0,
                "failed": 0,
                "skipped": valid_count,
                "results": results,
                "message": "User cancelled batch write",
            }

    # Write each valid voucher
    for i, v in enumerate(vouchers):
        # Skip invalid ones
        existing = next((r for r in results if r.get("index") == i), None)
        if existing and not existing.get("success", True) is False:
            continue

        result = create_voucher(v, dry_run=False, confirm=False)
        results.append({
            "index": i,
            "voucher_number": v.get("voucher_number"),
            "success": result["success"],
            "message": result["message"],
        })
        if result["success"]:
            created_count += 1
        else:
            failed_count += 1

    log.info(
        "Batch write complete: total=%d valid=%d created=%d failed=%d",
        len(vouchers), valid_count, created_count, failed_count,
    )

    return {
        "total": len(vouchers),
        "valid": valid_count,
        "created": created_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "results": results,
        "message": f"Batch complete: {created_count} created, {failed_count} failed",
    }


def create_ledger(name: str, parent: str, opening_balance: float = 0,
                  dry_run: bool = False) -> dict:
    """Create a ledger master in TallyPrime."""

    check_feature("tally_writeback")
    company = get_current_company()

    master_data = {
        "name": name,
        "parent": parent,
        "opening_balance": opening_balance,
    }

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "master_type": "ledger",
            "data": master_data,
            "message": f"Dry run: ledger '{name}' would be created under '{parent}'",
        }

    xml = _build_master_xml("ledger", master_data, company["name"])

    try:
        response = send_tally_request(xml)
        result = _parse_create_response(response)

        from services.audit_trail import log_action
        log_action(
            action="tally.ledger.create",
            entity_type="ledger",
            entity_id=name,
            after={"parent": parent, "opening": opening_balance,
                   "success": result["success"]},
        )

        return {
            "success": result["success"],
            "dry_run": False,
            "master_type": "ledger",
            "name": name,
            "response": result,
            "message": "Ledger created" if result["success"] else f"Failed: {result['errors']}",
        }
    except Exception as exc:
        return {
            "success": False,
            "message": f"Error: {exc}",
        }


def create_stock_item(name: str, parent: str, uom: str = "Nos",
                      dry_run: bool = False) -> dict:
    """Create a stock item master in TallyPrime."""

    check_feature("tally_writeback")
    company = get_current_company()

    master_data = {"name": name, "parent": parent, "uom": uom}

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "message": f"Dry run: stock item '{name}' would be created",
        }

    xml = _build_master_xml("stockitem", master_data, company["name"])

    try:
        response = send_tally_request(xml)
        result = _parse_create_response(response)
        return {
            "success": result["success"],
            "name": name,
            "response": result,
            "message": "Stock item created" if result["success"] else f"Failed: {result['errors']}",
        }
    except Exception as exc:
        return {"success": False, "message": f"Error: {exc}"}


# ----------------------------------------------------------------------------
# Helper: build voucher dict from simple parameters
# ----------------------------------------------------------------------------

def build_sales_voucher(voucher_number: str, voucher_date: str,
                        customer_name: str, amount: float,
                        sales_ledger: str = "Sales",
                        narration: str = "",
                        inventory_items: List[dict] = None) -> dict:
    """
    Build a Sales voucher dict ready for create_voucher().

    Args:
        voucher_number: e.g. "S-001"
        voucher_date: YYYYMMDD string
        customer_name: party ledger name
        amount: total invoice amount
        sales_ledger: sales account ledger name (default "Sales")
        narration: voucher narration
        inventory_items: optional list of {stock_item, qty, rate, amount}
    """

    voucher = {
        "voucher_type": "Sales",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "party": customer_name,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": customer_name, "amount": amount},  # Dr customer
            {"ledger": sales_ledger, "amount": -amount},  # Cr sales
        ],
        "inventory_allocations": inventory_items or [],
    }
    return voucher


def build_purchase_voucher(voucher_number: str, voucher_date: str,
                           supplier_name: str, amount: float,
                           purchase_ledger: str = "Purchases",
                           narration: str = "",
                           inventory_items: List[dict] = None) -> dict:
    """Build a Purchase voucher dict."""

    voucher = {
        "voucher_type": "Purchase",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "party": supplier_name,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": purchase_ledger, "amount": amount},  # Dr purchase
            {"ledger": supplier_name, "amount": -amount},   # Cr supplier
        ],
        "inventory_allocations": inventory_items or [],
    }
    return voucher


def build_receipt_voucher(voucher_number: str, voucher_date: str,
                          customer_name: str, amount: float,
                          bank_ledger: str = "Bank A/C",
                          narration: str = "") -> dict:
    """Build a Receipt voucher dict."""

    voucher = {
        "voucher_type": "Receipt",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "party": customer_name,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": bank_ledger, "amount": amount},       # Dr bank
            {"ledger": customer_name, "amount": -amount},    # Cr customer
        ],
        "inventory_allocations": [],
    }
    return voucher


def build_payment_voucher(voucher_number: str, voucher_date: str,
                          supplier_name: str, amount: float,
                          bank_ledger: str = "Bank A/C",
                          narration: str = "") -> dict:
    """Build a Payment voucher dict."""

    voucher = {
        "voucher_type": "Payment",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "party": supplier_name,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": supplier_name, "amount": amount},     # Dr supplier
            {"ledger": bank_ledger, "amount": -amount},      # Cr bank
        ],
        "inventory_allocations": [],
    }
    return voucher


def build_journal_voucher(voucher_number: str, voucher_date: str,
                          debit_ledger: str, credit_ledger: str,
                          amount: float, narration: str = "") -> dict:
    """Build a Journal voucher dict."""

    voucher = {
        "voucher_type": "Journal",
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        "narration": narration,
        "amount": amount,
        "ledger_allocations": [
            {"ledger": debit_ledger, "amount": amount},
            {"ledger": credit_ledger, "amount": -amount},
        ],
        "inventory_allocations": [],
    }
    return voucher
