"""
JTech Tally Bridge - Bank statement → Tally receipts

Imports bank statement CSV/Excel and creates Receipt vouchers
in TallyPrime for each credit transaction.

Flow:
1. Parse bank statement (CSV/Excel)
2. Match each credit to a customer ledger (by party name)
3. Create Receipt voucher in Tally:
   - Dr Bank Account
   - Cr Customer Ledger
4. Dry-run mode shows what would be created

Tier: Enterprise (tally_write_bank_statement feature)
"""

from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from config.logging_config import get_logger
from core.tally_writer import create_vouchers_batch
from integrations.bank_statement.importer import import_bank_statement

log = get_logger(__name__)


def bank_statement_to_tally(file_path: Path,
                            bank_ledger: str = "Bank A/C",
                            default_party: str = "Sundry Debtors",
                            dry_run: bool = False,
                            user: str = "cli") -> dict:
    """
    Import bank statement and create Receipt vouchers in Tally.

    Args:
        file_path: CSV/Excel bank statement
        bank_ledger: name of the bank ledger in Tally
        default_party: default party ledger if match not found
        dry_run: preview without writing
        user: who triggered the write

    Returns:
        {
            "statement_lines": N,
            "vouchers_to_create": N,
            "created": N,
            "failed": N,
            "dry_run": bool,
            "errors": [...],
        }
    """

    from core.feature_flags import check_feature
    check_feature("tally_write_bank_statement")

    # Import bank statement
    statement = import_bank_statement(file_path)
    lines = statement.get("lines", [])

    if not lines:
        return {
            "statement_lines": 0,
            "vouchers_to_create": 0,
            "created": 0,
            "failed": 0,
            "errors": ["No credit lines found in statement"],
            "dry_run": dry_run,
        }

    # Build Receipt vouchers for credit lines
    vouchers = []
    for line in lines:
        amount = line.get("amount", 0)
        if amount <= 0:
            continue  # skip debits (payments out)

        # Parse date
        line_date = line.get("date", "")
        voucher_date = _parse_statement_date(line_date)

        # Party name from description (best-effort)
        party = _extract_party_from_description(
            line.get("description", ""), default_party
        )

        voucher = {
            "voucher_type": "Receipt",
            "voucher_number": f"BNK-{line_date.replace('/', '')}",
            "voucher_date": voucher_date,
            "party": party,
            "narration": line.get("description", ""),
            "ledger_allocations": [
                {
                    "ledger": bank_ledger,
                    "amount": amount,  # Dr Bank
                },
                {
                    "ledger": party,
                    "amount": -amount,  # Cr Party
                },
            ],
            "inventory_allocations": [],
        }
        vouchers.append(voucher)

    if not vouchers:
        return {
            "statement_lines": len(lines),
            "vouchers_to_create": 0,
            "created": 0,
            "failed": 0,
            "dry_run": dry_run,
            "errors": ["No credit transactions found to create receipts for"],
        }

    # Create in Tally
    result = create_vouchers_batch(
        vouchers, dry_run=dry_run, user=user
    )

    result["statement_lines"] = len(lines)
    result["vouchers_to_create"] = len(vouchers)
    result["dry_run"] = dry_run

    log.info(
        "Bank statement → Tally: %d lines → %d vouchers (created=%d, failed=%d, dry_run=%s)",
        len(lines), len(vouchers),
        result.get("created_count", 0),
        result.get("failed_count", 0),
        dry_run,
    )

    return result


def _parse_statement_date(date_str: str) -> str:
    """Parse various date formats to YYYYMMDD."""

    if not date_str:
        return datetime.now().strftime("%Y%m%d")

    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d",
                "%d-%b-%Y", "%d %b %Y"):
        try:
            d = datetime.strptime(str(date_str).strip(), fmt)
            return d.strftime("%Y%m%d")
        except ValueError:
            continue

    return str(date_str).replace("-", "").replace("/", "")


def _extract_party_from_description(description: str,
                                     default: str) -> str:
    """
    Try to extract party name from bank statement description.
    Falls back to default if no match found.
    """

    if not description:
        return default

    text = str(description).strip()

    # Common patterns in bank statements:
    # "NEFT-ABC TRADERS-123456789012"
    # "UPI/Payment/abc@paytm/John Doe"
    # "TRF from ABC CORP"

    import re

    # NEFT/RTGS pattern: "NEFT-SUPPLIER NAME-ref"
    neft_match = re.search(
        r'(?:NEFT|RTGS|IMPS)[\s\-/]+([A-Za-z][A-Za-z\s&]+?)[\s\-/]',
        text, re.IGNORECASE
    )
    if neft_match:
        return neft_match.group(1).strip()

    # UPI pattern: "UPI/.../name@vpa"
    upi_match = re.search(
        r'UPI[/\-].*?[/\-]([^/@]+?)(?:@|/|$)',
        text, re.IGNORECASE
    )
    if upi_match:
        return upi_match.group(1).strip()

    # "TRF from NAME" or "TRF to NAME"
    trf_match = re.search(
        r'TRF\s+(?:from|to)\s+([A-Za-z][A-Za-z\s&]+)',
        text, re.IGNORECASE
    )
    if trf_match:
        return trf_match.group(1).strip()

    return default
