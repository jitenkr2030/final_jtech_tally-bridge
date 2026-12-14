"""
JTech Tally Bridge - Barcode printing

Generates barcodes for stock items as printable PDF.

Supports:
- Code 128 (default, alphanumeric, for internal stock codes)
- EAN-13 (13-digit, for retail products with GS1 prefix)
- ISBN (for books)

Output: PDF with grid of barcodes, item name below each.
Useful for printing stickers/labels for physical inventory.

Tier: Pro
Feature flag: barcode_printing
"""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import List, Optional

import barcode
from barcode import Code128, EAN13
from barcode.writer import ImageWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.settings import BASE_DIR
from config.logging_config import get_logger

log = get_logger(__name__)


SUPPORTED_TYPES = ("code128", "ean13", "isbn")


def _generate_barcode_image(code: str, barcode_type: str = "code128") -> bytes:
    """Generate a PNG barcode image as bytes."""

    barcode_type = barcode_type.lower()

    if barcode_type == "ean13":
        # EAN-13 requires exactly 12 or 13 digits
        code_digits = "".join(c for c in code if c.isdigit())
        if len(code_digits) < 12:
            code_digits = code_digits.ljust(12, "0")[:12]
        elif len(code_digits) > 12:
            code_digits = code_digits[:12]
        # EAN13 auto-calculates checksum from 12 digits
        barcode_class = EAN13
        code_to_use = code_digits
    else:
        # Code 128 — alphanumeric
        barcode_class = Code128
        code_to_use = code or "000000"

    try:
        buf = BytesIO()
        rv = barcode_class(code_to_use, writer=ImageWriter())
        rv.write(buf, options={"module_width": 0.4, "module_height": 12.0,
                               "write_text": True, "text_distance": 5})
        return buf.getvalue()
    except Exception as exc:
        log.error("Barcode generation failed for '%s': %s", code, exc)
        # Fallback: use code 128
        buf = BytesIO()
        rv = Code128(str(code or "000000"), writer=ImageWriter())
        rv.write(buf, options={"module_width": 0.4, "module_height": 12.0,
                               "write_text": True, "text_distance": 5})
        return buf.getvalue()


def generate_barcodes_pdf(stock_items: List[dict] = None,
                          barcode_type: str = "code128",
                          code_field: str = "name",
                          columns: int = 3,
                          rows: int = 8,
                          output_path: Path = None,
                          label_width_mm: float = 60,
                          label_height_mm: float = 25,
                          gap_mm: float = 5) -> Path:
    """
    Generate a PDF of barcodes for given stock items.

    Args:
        stock_items: list of dicts with 'name' (and optionally other fields).
                     If None, fetches all stock items from DB.
        barcode_type: 'code128' or 'ean13'
        code_field: which field to encode ('name' or 'hsn_code')
        columns: barcodes per row
        rows: rows per page
        output_path: where to save PDF

    Returns: Path to PDF
    """

    if stock_items is None:
        company_id = get_current_company_id()
        with get_connection() as conn:
            stock_items = [dict(r) for r in conn.execute(
                """
                SELECT name, hsn_code, uom
                FROM stock_items
                WHERE company_id = ?
                ORDER BY name
                """,
                (company_id,),
            ).fetchall()]

    if not stock_items:
        raise ValueError("No stock items to generate barcodes for")

    if output_path is None:
        output_dir = BASE_DIR / "data" / "exports"
        output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        output_path = output_dir / f"barcodes_{timestamp}.pdf"

    page_width, page_height = A4

    pdf = canvas.Canvas(str(output_path), pagesize=A4)
    pdf.setTitle("JTech Tally Bridge - Barcodes")
    pdf.setAuthor("JTech Tally Bridge")

    items_per_page = columns * rows
    margin_x = 10 * mm
    margin_y = 15 * mm

    for page_start in range(0, len(stock_items), items_per_page):
        page_items = stock_items[page_start:page_start + items_per_page]

        for idx, item in enumerate(page_items):
            col = idx % columns
            row = idx // columns

            # Calculate position
            x = margin_x + col * (label_width_mm + gap_mm) * mm / mm
            y_from_top = margin_y + row * (label_height_mm + gap_mm)
            y = page_height - y_from_top * mm - label_height_mm * mm

            # Get code to barcode
            code = str(item.get(code_field) or item.get("name") or "000000")

            try:
                barcode_png = _generate_barcode_image(code, barcode_type)
                from reportlab.lib.utils import ImageReader
                img = ImageReader(BytesIO(barcode_png))

                # Draw barcode scaled to fit
                img_width = label_width_mm * mm * 0.95
                img_height = label_height_mm * mm * 0.65
                img_x = x + (label_width_mm * mm - img_width) / 2
                img_y = y + label_height_mm * mm * 0.15
                pdf.drawImage(img, img_x, img_y,
                              width=img_width, height=img_height,
                              preserveAspectRatio=True, mask='auto')
            except Exception as exc:
                log.warning("Failed barcode for %s: %s", code, exc)

            # Item name below barcode
            pdf.setFont("Helvetica", 7)
            name = item.get("name", "")[:30]
            text_width = pdf.stringWidth(name, "Helvetica", 7)
            text_x = x + (label_width_mm * mm - text_width) / 2
            pdf.drawString(text_x, y, name)

        pdf.showPage()

    pdf.save()

    log.info(
        "Barcode PDF generated: %d items, type=%s -> %s",
        len(stock_items), barcode_type, output_path,
    )
    return output_path


def generate_single_barcode(code: str, barcode_type: str = "code128",
                            output_path: Path = None) -> Path:
    """Generate a single barcode as PNG file."""

    if output_path is None:
        output_dir = BASE_DIR / "data" / "exports"
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_code = "".join(c if c.isalnum() else "_" for c in str(code)[:20])
        output_path = output_dir / f"barcode_{safe_code}.png"

    barcode_png = _generate_barcode_image(code, barcode_type)
    output_path.write_bytes(barcode_png)
    return output_path
