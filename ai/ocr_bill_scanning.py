"""
JTech Tally Bridge - OCR Bill Scanning

Extracts invoice data from PDF/image bills and creates vouchers in TallyPrime.

Supported formats:
- PDF (via pdfplumber)
- Images: PNG, JPG, TIFF (via pytesseract + Tesseract OCR)

Extracted fields:
- Invoice number
- Invoice date
- Party (supplier/customer) name
- GSTIN
- Total amount
- Line items (if detectable)

Then builds a Purchase/Sales voucher and writes to Tally via tally_writer.

Tier: Enterprise (ocr_bill_scanning + tally_writeback)
"""

import re
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from config.logging_config import get_logger

log = get_logger(__name__)


# Regex patterns for invoice field extraction
INVOICE_NUMBER_PATTERNS = [
    re.compile(r'(?:Invoice|Bill|Receipt)\s*(?:No|Number|#)\s*[:.\-]?\s*([A-Z0-9\-/]+)', re.IGNORECASE),
    re.compile(r'\bInv\.?\s*(?:No|Number)?\s*[:.\-]?\s*([A-Z0-9\-/]+)', re.IGNORECASE),
    re.compile(r'\b([A-Z]{2,4}[-/]?\d{2,6})\b'),  # Generic invoice number format
]

DATE_PATTERNS = [
    re.compile(r'(?:Date|Dt)\s*[:.\-]?\s*(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})', re.IGNORECASE),
    re.compile(r'\b(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})\b'),
]

GSTIN_PATTERN = re.compile(r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)\b')

AMOUNT_PATTERNS = [
    re.compile(r'(?:Total|Grand Total|Amount|Net Amount)\s*[:.\-]?\s*₹?\s*([\d,]+\.?\d*)', re.IGNORECASE),
    re.compile(r'(?:Total|Amount)\s*[:.\-]?\s*Rs\.?\s*([\d,]+\.?\d*)', re.IGNORECASE),
    re.compile(r'₹\s*([\d,]+\.?\d*)'),
    re.compile(r'Rs\.?\s*([\d,]+\.?\d*)'),
]

PARTY_PATTERNS = [
    re.compile(r'(?:Bill\s*To|Sold\s*To|Ship\s*To|To|Party|Customer|Supplier|Vendor)\s*[:.\-]?\s*\n?\s*([A-Za-z][A-Za-z\s&\.]{2,40})', re.IGNORECASE),
    re.compile(r'(?:From|Supplier|Vendor)\s*[:.\-]?\s*\n?\s*([A-Za-z][A-Za-z\s&\.]{2,40})', re.IGNORECASE),
]


def extract_text_from_pdf(file_path: str) -> str:
    """Extract text from a PDF file using pdfplumber."""

    import pdfplumber

    text = ""
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as exc:
        log.error("PDF text extraction failed: %s", exc)
        # Fallback: try PyMuPDF
        try:
            import fitz
            doc = fitz.open(file_path)
            for page in doc:
                text += page.get_text() + "\n"
            doc.close()
        except Exception:
            log.error("PyMuPDF fallback also failed")
    return text


def extract_text_from_image(file_path: str) -> str:
    """Extract text from an image file using Tesseract OCR."""

    try:
        import pytesseract
        from PIL import Image

        image = Image.open(file_path)
        text = pytesseract.image_to_string(image)
        return text
    except Exception as exc:
        log.error("Image OCR failed: %s", exc)
        return ""


def extract_text(file_path: str) -> str:
    """Extract text from PDF or image file."""

    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return extract_text_from_pdf(str(path))
    elif suffix in (".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".gif"):
        return extract_text_from_image(str(path))
    else:
        log.warning("Unsupported file type: %s", suffix)
        return ""


def _find_first(patterns, text):
    """Try multiple regex patterns and return first match."""

    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return match.group(1).strip()
    return None


def _parse_date(date_str: str) -> str:
    """Parse various date formats to YYYYMMDD."""

    if not date_str:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
                "%m/%d/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y"):
        try:
            d = datetime.strptime(date_str.strip(), fmt)
            return d.strftime("%Y%m%d")
        except ValueError:
            continue
    return None


def _parse_amount(amount_str: str) -> float:
    """Parse amount string to float."""

    if not amount_str:
        return None
    cleaned = amount_str.replace(",", "").replace(" ", "").replace("₹", "").replace("Rs.", "").replace("Rs", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


# Line item patterns
LINE_ITEM_PATTERNS = [
    # Pattern: qty x rate = amount OR qty rate amount
    re.compile(r'(\d+(?:\.\d+)?)\s*[xX*]\s*(\d+(?:\.\d+)?)\s*=?\s*([\d,]+\.?\d*)'),
    # Pattern: item_name qty rate amount (tab/space separated)
    re.compile(r'(.+?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.?\d*)'),
]

# HSN pattern
HSN_LINE_PATTERN = re.compile(r'HSN\s*[:.]?\s*(\d{4,8})', re.IGNORECASE)

# GST rate pattern
GST_RATE_PATTERN = re.compile(r'(\d+(?:\.\d+)?)\s*%\s*(?:GST|CGST|SGST|IGST)', re.IGNORECASE)


def extract_line_items(text: str) -> list:
    """
    Extract line items from OCR text.

    Returns: [{description, qty, rate, amount, hsn, gst_rate}]
    """

    lines = text.split("\n")
    items = []

    for line in lines:
        line = line.strip()
        if not line or len(line) < 5:
            continue

        # Skip header lines
        if any(skip in line.lower() for skip in ["total", "subtotal", "grand total",
                                                   "amount in words", "tax invoice",
                                                   "bill to", "ship to"]):
            continue

        # Try qty x rate = amount pattern
        for pattern in LINE_ITEM_PATTERNS:
            match = pattern.search(line)
            if match:
                groups = match.groups()
                if len(groups) == 3:
                    qty = float(groups[0].replace(",", ""))
                    rate = float(groups[1].replace(",", ""))
                    amount = _parse_amount(groups[2])
                    description = line[:match.start()].strip() or f"Item {len(items)+1}"
                elif len(groups) == 4:
                    description = groups[0].strip()
                    qty = float(groups[1].replace(",", ""))
                    rate = float(groups[2].replace(",", ""))
                    amount = _parse_amount(groups[3])
                else:
                    continue

                if qty > 0 and amount and amount > 0:
                    # Try to extract HSN from the line
                    hsn_match = HSN_LINE_PATTERN.search(line)
                    hsn = hsn_match.group(1) if hsn_match else None

                    # Try GST rate
                    gst_match = GST_RATE_PATTERN.search(line)
                    gst_rate = float(gst_match.group(1)) if gst_match else None

                    items.append({
                        "description": description[:80],
                        "qty": qty,
                        "rate": rate,
                        "amount": amount,
                        "hsn_code": hsn,
                        "gst_rate": gst_rate,
                    })
                    break

    return items


def extract_bill_data(file_path) -> dict:
    """
    Extract structured invoice data from a bill/invoice file.

    Returns:
        {
            "invoice_number": str,
            "date": str (YYYYMMDD),
            "party": str,
            "gstin": str,
            "amount": float,
            "raw_text": str (first 500 chars for debugging),
            "file": str,
        }
    """

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Bill file not found: {file_path}")

    text = extract_text(str(path))

    if not text.strip():
        return {
            "file": str(path),
            "error": "Could not extract any text from file",
            "invoice_number": None,
            "date": None,
            "party": None,
            "gstin": None,
            "amount": None,
        }

    # Extract fields
    invoice_number = _find_first(INVOICE_NUMBER_PATTERNS, text)
    date_str = _find_first(DATE_PATTERNS, text)
    parsed_date = _parse_date(date_str)
    party = _find_first(PARTY_PATTERNS, text)

    gstin_match = GSTIN_PATTERN.search(text)
    gstin = gstin_match.group(1) if gstin_match else None

    amount_str = _find_first(AMOUNT_PATTERNS, text)
    amount = _parse_amount(amount_str)

    result = {
        "file": str(path),
        "invoice_number": invoice_number,
        "date": parsed_date,
        "date_raw": date_str,
        "party": party,
        "gstin": gstin,
        "amount": amount,
        "raw_text_preview": text[:500],
    }

    log.info(
        "OCR extraction: file=%s invoice=%s date=%s party=%s amount=%s gstin=%s",
        path.name, invoice_number, parsed_date, party, amount, gstin,
    )

    return result


def extract_and_create_voucher(file_path, write_to_tally=False,
                               confirm_tally_write=True,
                               voucher_type="Purchase") -> dict:
    """
    Extract data from a bill/invoice and optionally create a voucher in Tally.

    Args:
        file_path: path to PDF/image file
        write_to_tally: if True, create voucher in TallyPrime
        confirm_tally_write: ask confirmation before writing
        voucher_type: 'Purchase' (for supplier bills) or 'Sales' (for customer invoices)

    Returns:
        {
            "file": str,
            "extracted": dict,
            "voucher": dict (if built),
            "tally_result": dict (if write_to_tally=True)
        }
    """

    extracted = extract_bill_data(file_path)

    if extracted.get("error"):
        return {
            "file": str(file_path),
            "extracted": extracted,
            "message": extracted["error"],
        }

    if not extracted.get("party") or not extracted.get("amount"):
        return {
            "file": str(file_path),
            "extracted": extracted,
            "message": "Could not extract party name or amount. Manual review needed.",
            "needs_manual_review": True,
        }

    # Build voucher from extracted data
    from core.tally_writer import (
        build_purchase_voucher, build_sales_voucher,
    )

    invoice_number = extracted.get("invoice_number") or f"OCR-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    invoice_date = extracted.get("date") or datetime.now().strftime("%Y%m%d")
    party = extracted["party"]
    amount = extracted["amount"]

    if voucher_type == "Sales":
        voucher = build_sales_voucher(
            voucher_number=invoice_number,
            voucher_date=invoice_date,
            customer_name=party,
            amount=amount,
            narration=f"Auto-extracted from {Path(file_path).name}",
        )
    else:
        voucher = build_purchase_voucher(
            voucher_number=invoice_number,
            voucher_date=invoice_date,
            supplier_name=party,
            amount=amount,
            narration=f"Auto-extracted from {Path(file_path).name}",
        )

    if write_to_tally:
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from core.tally_writer import create_voucher
        result = create_voucher(voucher, dry_run=False, confirm=confirm_tally_write)
        return {
            "file": str(file_path),
            "extracted": extracted,
            "voucher": voucher,
            "tally_result": result,
        }

    return {
        "file": str(file_path),
        "extracted": extracted,
        "voucher_preview": voucher,
        "dry_run": True,
    }


def batch_scan_and_create(file_paths: list, write_to_tally=False,
                          confirm_tally_write=True,
                          voucher_type="Purchase") -> dict:
    """
    Scan multiple bills and create vouchers.

    Args:
        file_paths: list of file paths
        write_to_tally: if True, write all to Tally
        confirm_tally_write: ask confirmation

    Returns: summary + per-file results
    """

    results = []
    successful = 0
    failed = 0

    for fp in file_paths:
        try:
            result = extract_and_create_voucher(
                fp, write_to_tally=write_to_tally,
                confirm_tally_write=confirm_tally_write,
                voucher_type=voucher_type,
            )
            results.append({
                "file": fp,
                "success": result.get("tally_result", {}).get("success", False)
                           if write_to_tally else True,
                "extracted": result.get("extracted"),
                "message": result.get("message", "OK"),
            })
            if result.get("tally_result", {}).get("success"):
                successful += 1
            elif write_to_tally:
                failed += 1
            else:
                successful += 1
        except Exception as exc:
            results.append({
                "file": fp,
                "success": False,
                "error": str(exc),
            })
            failed += 1

    return {
        "total_files": len(file_paths),
        "successful": successful,
        "failed": failed,
        "results": results,
    }
