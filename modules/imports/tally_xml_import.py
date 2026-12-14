"""
JTech Tally Bridge - JSON/XML import (Tally format)

Import vouchers from TallyPrime's own export format.

TallyPrime exports vouchers as XML in this structure:

<ENVELOPE>
  <BODY>
    <DATA>
      <VOUCHER ...>
        <DATE>YYYYMMDD</DATE>
        <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
        <VOUCHERNUMBER>S-001</VOUCHERNUMBER>
        <PARTYLEDGERNAME>Customer A</PARTYLEDGERNAME>
        <NARRATION>...</NARRATION>
        <LEDGERENTRIES>
          <LEDGERNAME>...</LEDGERNAME>
          <AMOUNT>...</AMOUNT>
        </LEDGERENTRIES>
        <ALLINVENTORYENTRIES>...</ALLINVENTORYENTRIES>
      </VOUCHER>
    </DATA>
  </BODY>
</ENVELOPE>

This is the SAME format our voucher_reader produces, so we can
re-import our own exports or import from Tally's direct export.

Tier: Pro
Feature flag: tally_xml_import
"""

from datetime import datetime
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET
import json

from core.company_context import get_current_company_id
from core.xml_parser import get_field, get_name, iter_elements
from core.balance_parser import parse_balance
from modules.transactions.voucher_reader import extract_vouchers
from storage.repositories.voucher_repo import save_vouchers
from config.logging_config import get_logger

log = get_logger(__name__)


def import_vouchers_from_xml(file_path: Path,
                             dry_run: bool = False) -> dict:
    """
    Import vouchers from a Tally-format XML file.

    Args:
        file_path: path to .xml file
        dry_run: validate only, don't save

    Returns: import summary
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"XML file not found: {file_path}")

    raw = path.read_bytes()

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc

    vouchers = extract_vouchers(root)

    if not dry_run and vouchers:
        company_id = get_current_company_id()
        save_vouchers(company_id, vouchers)

    log.info(
        "XML import: file=%s vouchers_found=%d imported=%d",
        path, len(vouchers), 0 if dry_run else len(vouchers),
    )

    return {
        "file": str(path),
        "format": "tally_xml",
        "vouchers_found": len(vouchers),
        "imported": 0 if dry_run else len(vouchers),
        "dry_run": dry_run,
        "sample_vouchers": [
            {
                "voucher_type": v["voucher_type"],
                "voucher_number": v["voucher_number"],
                "voucher_date": v["voucher_date"],
                "party": v["party"],
                "amount": v["amount"],
                "ledger_allocations_count": len(v.get("ledger_allocations", [])),
                "inventory_allocations_count": len(v.get("inventory_allocations", [])),
            }
            for v in vouchers[:5]
        ],
    }


def import_vouchers_from_json(file_path: Path,
                              dry_run: bool = False) -> dict:
    """
    Import vouchers from a JSON file (our own export format).

    The JSON should be a list of voucher dicts, each with the same
    structure as `voucher_reader.extract_vouchers()` output.
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"JSON file not found: {file_path}")

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(
            "JSON file must contain a list of voucher objects at the top level"
        )

    vouchers = data

    if not dry_run and vouchers:
        company_id = get_current_company_id()
        save_vouchers(company_id, vouchers)

    log.info(
        "JSON import: file=%s vouchers_found=%d imported=%d",
        path, len(vouchers), 0 if dry_run else len(vouchers),
    )

    return {
        "file": str(path),
        "format": "json",
        "vouchers_found": len(vouchers),
        "imported": 0 if dry_run else len(vouchers),
        "dry_run": dry_run,
        "sample_vouchers": [
            {
                "voucher_type": v.get("voucher_type"),
                "voucher_number": v.get("voucher_number"),
                "voucher_date": v.get("voucher_date"),
                "party": v.get("party"),
                "amount": v.get("amount"),
            }
            for v in vouchers[:5]
        ],
    }


def import_vouchers_auto(file_path: Path, dry_run: bool = False) -> dict:
    """Auto-detect format (XML or JSON) from file extension."""

    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".xml":
        return import_vouchers_from_xml(path, dry_run=dry_run)
    elif suffix == ".json":
        return import_vouchers_from_json(path, dry_run=dry_run)
    else:
        raise ValueError(
            f"Unsupported file extension '{suffix}'. Use .xml or .json"
        )
