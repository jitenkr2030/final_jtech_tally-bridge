"""
JTech Tally Bridge - OCR Bill Scan → Tally Voucher

Scans PDF/image bills and creates vouchers in TallyPrime.

Flow:
1. User uploads bill (PDF/image)
2. OCR extracts text from the bill
3. Parser extracts: party, invoice number, date, items, amounts, GST
4. Voucher is constructed from extracted data
5. Voucher is created in TallyPrime via tally_writer

Requires:
- pytesseract (OCR engine) OR cloud OCR API (Google Vision, AWS Textract)
- Tesseract installed on system (apt-get install tesseract-ocr)

Tier: Enterprise (tally_write_ocr feature)
"""

import os
import re
from datetime import datetime, date
from pathlib import Path
from typing import Optional, List

from config.logging_config import get_logger
from core.tally_writer import create_voucher, create_vouchers_batch
from core.voucher_validator import validate_voucher

log = get_logger(__name__)


def is_ocr_available() -> bool:
    """Check if OCR engine is available."""

    try:
        import pytesseract
        from PIL import Image
        return True
    except ImportError:
        return False


def extract_text_from_image(image_path: Path) -> str:
    """Extract text from image using Tesseract OCR."""

    try:
        import pytesseract
        from PIL import Image
        img = Image.open(str(image_path))
        text = pytesseract.image_to_string(img)
        return text
    except ImportError:
        log.warning("pytesseract not installed. Install with: pip install pytesseract pillow")
        return ""
    except Exception as exc:
        log.error("OCR failed: %s", exc)
        return ""


def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extract text from PDF."""

    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(pdf_path))
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()
        return text
    except ImportError:
        log.warning("PyMuPDF not installed. Install with: pip install PyMuPDF")
        # Fallback: try pdfplumber
        try:
            import pdfplumber
            text = ""
            with pdfplumber.open(str(pdf_path)) as pdf:
                for page in pdf.pages:
                    text += page.extract_text() or ""
            return text
        except ImportError:
            log.warning("No PDF library available. Install PyMuPDF or pdfplumber.")
            return ""


def parse_invoice_from_text(text: str) -> dict:
    """
    Parse invoice data from OCR-extracted text.

    Extracts:
    - Invoice number
    - Date
    - Party name (supplier/customer)
    - GSTIN
    - Line items (item name, qty, rate, amount)
    - Subtotal
    - GST amounts (CGST, SGST, IGST)
    - Total
    """

    lines = text.split("\n")
    lines = [l.strip() for l in lines if l.strip()]

    # Invoice number
    invoice_number = None
    for pattern in [
        r'Invoice\s*(?:No|Number|#)[:\s]*([A-Z0-9\-/]+)',
        r'Bill\s*(?:No|Number)[:\s]*([A-Z0-9\-/]+)',
        r'Receipt\s*(?:No|Number)[:\s]*([A-Z0-9\-/]+)',
        r'#\s*([A-Z0-9\-/]{3,})',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            invoice_number = match.group(1)
            break

    # Date
    invoice_date = None
    for pattern in [
        r'Date[:\s]*(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})',
        r'Dated[:\s]*(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})',
        r'Invoice\s+Date[:\s]*(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            date_str = match.group(1)
            for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
                try:
                    d = datetime.strptime(date_str, fmt)
                    invoice_date = d.strftime("%Y%m%d")
                    break
                except ValueError:
                    continue
            if invoice_date:
                break

    # GSTIN
    gstin = None
    gstin_match = re.search(r'\b(\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d)\b', text)
    if gstin_match:
        gstin = gstin_match.group(1)

    # Party name (usually near "Bill to" / "Sold to" / "From")
    party = None
    for pattern in [
        r'(?:Bill\s+To|Sold\s+To|Ship\s+To|Customer)[:\s]*\n?\s*([A-Za-z][A-Za-z\s&\.]{2,40})',
        r'(?:From|Supplier|Vendor)[:\s]*\n?\s*([A-Za-z][A-Za-z\s&\.]{2,40})',
        r'(?:M/s|Messrs)[:\s]*([A-Za-z][A-Za-z\s&\.]{2,40})',
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            party = match.group(1).strip()
            break

    # Total amount
    total_amount = None
    for pattern in [
        r'(?:Grand\s+Total|Total\s+Amount|Amount\s+Payable|Net\s+Payable)[:\s]*₹?\s*([\d,]+\.?\d*)',
        r'(?:Total)[:\s]*₹?\s*([\d,]+\.?\d*)\s*$',
    ]:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            total_str = match.group(1).replace(",", "")
            try:
                total_amount = float(total_str)
            except ValueError:
                continue
            break

    # GST breakdown
    cgst = _extract_gst_amount(text, "CGST")
    sgst = _extract_gst_amount(text, "SGST")
    igst = _extract_gst_amount(text, "IGST")

    # Determine voucher type
    # If text contains "Tax Invoice" or "Sale", it's a Sales voucher
    # If it contains "Purchase" or "Bill", it's a Purchase voucher
    if re.search(r'tax\s+invoice|sale', text, re.IGNORECASE):
        voucher_type = "Sales"
    elif re.search(r'purchase|bill', text, re.IGNORECASE):
        voucher_type = "Purchase"
    else:
        voucher_type = "Journal"  # default

    return {
        "invoice_number": invoice_number or f"OCR-{datetime.now().strftime('%Y%m%d%H%M%S')}",
        "invoice_date": invoice_date or datetime.now().strftime("%Y%m%d"),
        "party": party or "(unknown party)",
        "gstin": gstin,
        "total_amount": total_amount,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
        "voucher_type": voucher_type,
        "raw_text_preview": text[:200],
        "confidence": "medium" if party and total_amount else "low",
    }


def _extract_gst_amount(text: str, gst_type: str) -> Optional[float]:
    """Extract CGST/SGST/IGST amount from text."""

    pattern = rf'{gst_type}[:\s]*₹?\s*([\d,]+\.?\d*)'
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        try:
            return float(match.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


def build_voucher_from_invoice(invoice_data: dict,
                                party_ledger: str = None,
                                sales_ledger: str = "Sales",
                                bank_ledger: str = "Bank A/C") -> dict:
    """Build a voucher dict from parsed invoice data."""

    total = invoice_data.get("total_amount") or 0
    cgst = invoice_data.get("cgst") or 0
    sgst = invoice_data.get("sgst") or 0
    igst = invoice_data.get("igst") or 0

    party = party_ledger or invoice_data.get("party", "(unknown)")

    # Taxable = total - GST
    taxable = total - cgst - sgst - igst

    allocations = [
        {"ledger": party, "amount": total},  # Dr party
        {"ledger": sales_ledger, "amount": -taxable},  # Cr sales
    ]

    if cgst:
        allocations.append({"ledger": "CGST", "amount": -cgst})
    if sgst:
        allocations.append({"ledger": "SGST", "amount": -sgst})
    if igst:
        allocations.append({"ledger": "IGST", "amount": -igst})

    return {
        "voucher_type": invoice_data.get("voucher_type", "Sales"),
        "voucher_number": invoice_data.get("invoice_number", ""),
        "voucher_date": invoice_data.get("invoice_date", ""),
        "party": party,
        "narration": f"OCR scanned invoice. GSTIN: {invoice_data.get('gstin', 'N/A')}",
        "ledger_allocations": allocations,
        "inventory_allocations": [],
    }


def scan_to_tally(file_path: Path,
                  party_ledger: str = None,
                  dry_run: bool = False,
                  user: str = "cli") -> dict:
    """
    Scan a bill (PDF/image) and create voucher in Tally.

    Args:
        file_path: path to PDF/image file
        party_ledger: override party name
        dry_run: preview without writing
        user: who triggered

    Returns:
        {
            "file": str,
            "ocr_available": bool,
            "extracted_data": {...},
            "voucher": {...},
            "validation": {...},
            "tally_result": {...} (if not dry_run),
            "dry_run": bool,
        }
    """

    from core.feature_flags import check_feature
    check_feature("tally_write_ocr")

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Bill file not found: {file_path}")

    # Extract text
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = extract_text_from_pdf(path)
    elif suffix in (".jpg", ".jpeg", ".png", ".bmp", ".tiff"):
        text = extract_text_from_image(path)
    else:
        return {
            "file": str(path),
            "error": f"Unsupported file type: {suffix}. Use PDF or image.",
        }

    if not text:
        return {
            "file": str(path),
            "ocr_available": is_ocr_available(),
            "error": "No text extracted. Install OCR libraries.",
            "setup": "pip install pytesseract pillow PyMuPDF && apt-get install tesseract-ocr",
        }

    # Parse invoice data
    invoice_data = parse_invoice_from_text(text)

    # Build voucher
    voucher = build_voucher_from_invoice(invoice_data, party_ledger=party_ledger)

    # Validate
    validation = validate_voucher(voucher)

    result = {
        "file": str(path),
        "ocr_available": is_ocr_available(),
        "extracted_data": invoice_data,
        "voucher": voucher,
        "validation": validation,
        "dry_run": dry_run,
    }

    if not validation["valid"]:
        result["error"] = "Voucher validation failed"
        result["validation_errors"] = validation["errors"]
        return result

    if dry_run:
        result["message"] = "Dry run — voucher would be created in Tally"
        return result

    # Write to Tally
    tally_result = create_voucher(voucher, dry_run=False, user=user)
    result["tally_result"] = tally_result

    return result


def scan_batch_to_tally(file_paths: List[Path],
                        dry_run: bool = False,
                        user: str = "cli") -> dict:
    """Scan multiple bills and create vouchers in Tally."""

    results = []
    for path in file_paths:
        try:
            result = scan_to_tally(path, dry_run=dry_run, user=user)
            results.append(result)
        except Exception as exc:
            results.append({"file": str(path), "error": str(exc)})

    return {
        "total_files": len(file_paths),
        "results": results,
        "dry_run": dry_run,
    }
