"""
JTech Tally Bridge - Cheque printing

Generates printable cheques from Payment vouchers. Supports
configurable layouts for major Indian banks:

- HDFC Bank
- ICICI Bank
- SBI (State Bank of India)
- Axis Bank
- Kotak Mahindra
- Standard (generic CTS-2010 layout)

Each bank has different field positions (date, payee, amount in
words, amount in figures). Configurations are stored in
CHEQUE_LAYOUTS below.

Tier: Pro
Feature flag: cheque_printing
"""

from datetime import date, datetime
from pathlib import Path
from typing import Optional

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm, cm
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black

from core.company_context import get_current_company_id
from storage.database import get_connection
from config.settings import BASE_DIR
from config.logging_config import get_logger

log = get_logger(__name__)


# Bank cheque layouts — coordinates in mm from top-left of A4 page.
# Each tuple: (x_mm, y_mm_from_top, field_width_mm)
# CTS-2010 standard leaves ~30mm top margin, cheque area is ~170mm wide.
CHEQUE_LAYOUTS = {
    "hdfc": {
        "name": "HDFC Bank",
        "date": (160, 12),
        "payee": (30, 30),
        "amount_words_line1": (30, 45),
        "amount_words_line2": (30, 55),
        "amount_figures": (165, 50),
        "account_no": (30, 70),
        "signature": (130, 65),
    },
    "icici": {
        "name": "ICICI Bank",
        "date": (155, 10),
        "payee": (28, 28),
        "amount_words_line1": (28, 42),
        "amount_words_line2": (28, 52),
        "amount_figures": (160, 48),
        "account_no": (28, 68),
        "signature": (125, 63),
    },
    "sbi": {
        "name": "State Bank of India",
        "date": (160, 12),
        "payee": (30, 32),
        "amount_words_line1": (30, 47),
        "amount_words_line2": (30, 57),
        "amount_figures": (165, 52),
        "account_no": (30, 72),
        "signature": (130, 67),
    },
    "axis": {
        "name": "Axis Bank",
        "date": (158, 11),
        "payee": (29, 29),
        "amount_words_line1": (29, 43),
        "amount_words_line2": (29, 53),
        "amount_figures": (162, 49),
        "account_no": (29, 69),
        "signature": (128, 64),
    },
    "kotak": {
        "name": "Kotak Mahindra",
        "date": (157, 10),
        "payee": (28, 28),
        "amount_words_line1": (28, 42),
        "amount_words_line2": (28, 52),
        "amount_figures": (161, 48),
        "account_no": (28, 68),
        "signature": (127, 63),
    },
    "standard": {
        "name": "Standard CTS-2010",
        "date": (160, 12),
        "payee": (30, 30),
        "amount_words_line1": (30, 45),
        "amount_words_line2": (30, 55),
        "amount_figures": (165, 50),
        "account_no": (30, 70),
        "signature": (130, 65),
    },
}


def list_supported_banks():
    """Return list of supported bank cheque layouts."""

    return [
        {"code": code, "name": layout["name"]}
        for code, layout in CHEQUE_LAYOUTS.items()
    ]


def _amount_to_words(amount: float) -> str:
    """Convert number to Indian-style amount in words."""

    if amount is None:
        return ""

    amount = abs(amount)
    integer_part = int(amount)
    paise = int(round((amount - integer_part) * 100))

    ones = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven",
            "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
            "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen",
            "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty",
            "Sixty", "Seventy", "Eighty", "Ninety"]

    def two_digit(n):
        if n < 20:
            return ones[n]
        return tens[n // 10] + (" " + ones[n % 10] if n % 10 else "")

    def three_digit(n):
        if n < 100:
            return two_digit(n)
        return ones[n // 100] + " Hundred" + (
            " " + two_digit(n % 100) if n % 100 else ""
        )

    def indian_format(n):
        if n == 0:
            return ""
        parts = []
        crore = n // 10000000
        n %= 10000000
        lakh = n // 100000
        n %= 100000
        thousand = n // 1000
        n %= 1000
        if crore:
            parts.append(two_digit(crore) + " Crore")
        if lakh:
            parts.append(two_digit(lakh) + " Lakh")
        if thousand:
            parts.append(two_digit(thousand) + " Thousand")
        if n:
            parts.append(three_digit(n))
        return " ".join(parts)

    words = indian_format(integer_part)
    if not words:
        words = "Zero"
    if paise:
        words += f" and {two_digit(paise)} Paise"
    return words + " Only"


def _split_amount_words(words: str, max_chars: int = 50):
    """Split amount-in-words string into 2 lines."""

    if len(words) <= max_chars:
        return words, ""
    # Try to break at a space near the middle
    mid = max_chars
    while mid > 0 and words[mid] != " ":
        mid -= 1
    if mid == 0:
        return words[:max_chars], words[max_chars:]
    return words[:mid], words[mid + 1:]


def generate_cheque_pdf(voucher_id: int, bank: str = "standard",
                        output_path: Path = None) -> Path:
    """
    Generate a PDF cheque for a Payment voucher.

    Args:
        voucher_id: voucher ID from DB
        bank: bank code (hdfc/icici/sbi/axis/kotak/standard)
        output_path: where to write the PDF (default: data/exports/)

    Returns:
        Path to the generated PDF
    """

    company_id = get_current_company_id()
    bank_code = bank.lower()
    if bank_code not in CHEQUE_LAYOUTS:
        raise ValueError(
            f"Unsupported bank '{bank}'. Supported: {list(CHEQUE_LAYOUTS.keys())}"
        )
    layout = CHEQUE_LAYOUTS[bank_code]

    with get_connection() as conn:
        voucher = conn.execute(
            """
            SELECT v.id, v.voucher_type, v.voucher_number, v.voucher_date,
                   v.party, v.amount, v.narration,
                   vla.ledger AS bank_ledger
            FROM vouchers v
            LEFT JOIN voucher_ledger_allocations vla
                   ON vla.voucher_id = v.id
            WHERE v.id = ? AND v.company_id = ?
              AND v.voucher_type = 'Payment'
            LIMIT 1
            """,
            (voucher_id, company_id),
        ).fetchone()

    if not voucher:
        raise ValueError(
            f"Payment voucher {voucher_id} not found in company {company_id}"
        )

    voucher = dict(voucher)
    amount = abs(voucher["amount"] or 0)
    amount_words = _amount_to_words(amount)
    words_line1, words_line2 = _split_amount_words(amount_words)

    # Parse date
    vdate = str(voucher["voucher_date"] or "")
    try:
        d = datetime.strptime(vdate, "%Y%m%d")
        date_str = d.strftime("%d/%m/%Y")
    except ValueError:
        date_str = vdate

    # Output path
    if output_path is None:
        output_dir = BASE_DIR / "data" / "exports"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"cheque_{voucher_id}_{bank_code}.pdf"

    # Generate PDF
    page_width, page_height = A4  # 595.27 x 841.89 pts
    pdf = canvas.Canvas(str(output_path), pagesize=A4)

    # Optional: draw a faint border around cheque area
    # pdf.rect(10*mm, page_height - 90*mm, 190*mm, 80*mm, stroke=1, fill=0)

    # Date
    pdf.setFont("Helvetica", 11)
    dx, dy = layout["date"]
    pdf.drawString(dx * mm, page_height - dy * mm, date_str)

    # Payee name
    pdf.setFont("Helvetica", 12)
    px, py = layout["payee"]
    payee = voucher["party"] or ""
    pdf.drawString(px * mm, page_height - py * mm, payee)

    # Amount in words (two lines)
    pdf.setFont("Helvetica", 11)
    w1x, w1y = layout["amount_words_line1"]
    pdf.drawString(w1x * mm, page_height - w1y * mm, words_line1)
    if words_line2:
        w2x, w2y = layout["amount_words_line2"]
        pdf.drawString(w2x * mm, page_height - w2y * mm, words_line2)

    # Amount in figures
    pdf.setFont("Helvetica-Bold", 12)
    ax, ay = layout["amount_figures"]
    pdf.drawString(ax * mm, page_height - ay * mm, f"₹ {amount:,.2f}")

    # Account number (if narration contains it)
    an_x, an_y = layout["account_no"]
    pdf.setFont("Helvetica", 9)
    pdf.drawString(an_x * mm, page_height - an_y * mm,
                   "A/C No: ____________________")

    # Signature line
    sx, sy = layout["signature"]
    pdf.setFont("Helvetica", 9)
    pdf.drawString(sx * mm, page_height - sy * mm, "Signature")

    # Voucher reference (small, at bottom)
    pdf.setFont("Helvetica", 7)
    pdf.drawString(10 * mm, page_height - 95 * mm,
                   f"Voucher: {voucher['voucher_type']} #{voucher['voucher_number']} "
                   f"| Bank: {layout['name']} "
                   f"| Generated: {datetime.utcnow().isoformat()[:19]}")

    pdf.showPage()
    pdf.save()

    log.info(
        "Cheque PDF generated: voucher=%s bank=%s amount=%s payee=%s -> %s",
        voucher_id, bank_code, amount, payee, output_path,
    )
    return output_path


def generate_cheques_batch(voucher_ids: list, bank: str = "standard",
                           output_dir: Path = None) -> list:
    """Generate cheques for multiple vouchers. Returns list of paths."""

    paths = []
    for vid in voucher_ids:
        try:
            if output_dir is None:
                output_dir = BASE_DIR / "data" / "exports"
            output_dir.mkdir(parents=True, exist_ok=True)
            path = generate_cheque_pdf(vid, bank=bank,
                                       output_path=output_dir / f"cheque_{vid}_{bank}.pdf")
            paths.append({"voucher_id": vid, "path": str(path), "status": "ok"})
        except Exception as exc:
            paths.append({"voucher_id": vid, "error": str(exc), "status": "failed"})
            log.error("Cheque generation failed for voucher %s: %s", vid, exc)
    return paths
