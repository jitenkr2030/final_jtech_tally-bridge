#!/usr/bin/env python
"""
JTech Tally Bridge - Customer Interview Scoring Sheet
=====================================================

Walks a founder/customer-success rep through the 15-question customer
discovery interview defined in `docs/CUSTOMER_VALIDATION_PLAYBOOK.md`
(Section 3). Records a 1-5 score per question, computes the overall
fit score (/75), buckets the prospect (A/B/C/D), suggests the next
action, and emits a PDF report.

Modes
-----
Interactive (default):
    python scripts/interview_scoring.py
    # -> prompts for prospect metadata + each of 15 scores + free-text notes

Non-interactive (for batch logging):
    python scripts/interview_scoring.py \\
        --prospect "Rajesh Sharma" \\
        --firm "Sharma & Associates" \\
        --segment "CA" \\
        --scores 5,4,5,4,5,5,4,4,5,4,5,5,3,4,5 \\
        --notes "8 hours saved/month expected; willing to pay Rs 3k/mo"

JSON dump (no PDF):
    python scripts/interview_scoring.py --scores 4,4,4,4,4,4,4,4,4,4,4,4,4,4,4 --json

The PDF is written to `data/interview_reports/<prospect>_<date>.pdf`
(falling back to stdout if reportlab is missing).

Exit codes: 0 = success, 1 = bad input, 2 = PDF generation failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import List, Optional


# ---------------------------------------------------------------------------
# Question bank — mirrors Section 3 of CUSTOMER_VALIDATION_PLAYBOOK.md
# ---------------------------------------------------------------------------

QUESTIONS: List[dict] = [
    # Section 3.2 — Context (Q1-Q5)
    {"n": 1, "section": "Context", "text": "Tell me about your firm — how many companies, how many people on your team?"},
    {"n": 2, "section": "Context", "text": "Which Tally version are you on? Single-user or multi-user?"},
    {"n": 3, "section": "Context", "text": "What's your role in the monthly GST filing cycle — doer or reviewer?"},
    {"n": 4, "section": "Context", "text": "Outside of Tally, what other accounting tools do you use day-to-day?"},
    {"n": 5, "section": "Context", "text": "On a scale of 1-10, how painful is your monthly compliance cycle right now?"},
    # Section 3.3 — Problem validation (Q6-Q10)
    {"n": 6, "section": "Problem", "text": "Walk me through your last GSTR-3B filing — what was the hardest part?"},
    {"n": 7, "section": "Problem", "text": "How do you reconcile GSTR-2B with your purchase register today?"},
    {"n": 8, "section": "Problem", "text": "How long does e-invoice generation take per invoice, and who does it?"},
    {"n": 9, "section": "Problem", "text": "Tell me about the last time a reconciliation error caused a problem — what was the impact?"},
    {"n": 10, "section": "Problem", "text": "If you had a magic wand and could fix one accounting task forever, what would it be?"},
    # Section 3.4 — Solution validation (Q11-Q14)
    {"n": 11, "section": "Solution", "text": "(After 3-min demo) Did the product make sense? What stood out?"},
    {"n": 12, "section": "Solution", "text": "Would this save you time? How much, roughly in hours per month?"},
    {"n": 13, "section": "Solution", "text": "What would stop you from adopting this — what's the biggest worry?"},
    {"n": 14, "section": "Solution", "text": "If we sorted that worry out, what would you pay per month — Rs 500 / 1,500 / 3,000+?"},
    # Section 3.5 — Closing (Q15)
    {"n": 15, "section": "Closing", "text": "Can I follow up in 2 weeks? Do you know 3 others who'd benefit? Will you beta test?"},
]

# Scoring rubric (1-5) — per Section 3.6 of the playbook
RUBRIC = {
    1: "Refused / 'I don't know' / vague non-answer",
    2: "Generic answer, no concrete verbs, no numbers",
    3: "Concrete answer, no emotional intensity",
    4: "Concrete + numbers + some intensity ('yeah that really wastes our time')",
    5: "Concrete + numbers + unprompted pain story + offers to introduce peers",
}

# Bucket thresholds — per Section 3.6
BUCKETS = [
    (60, "A", "Hot — send demo link same day, target trial within 7 days"),
    (45, "B", "Warm — add to nurture sequence, trial in 14 days"),
    (30, "C", "Cool — quarterly check-in, Free tier only"),
    (0,  "D", "Not a fit — archive, do not pursue"),
]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class InterviewResult:
    prospect: str = ""
    firm: str = ""
    segment: str = ""
    source: str = ""
    interviewer: str = ""
    interview_date: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    scores: List[int] = field(default_factory=list)
    notes: str = ""
    total: int = 0
    bucket: str = ""
    recommendation: str = ""

    def compute(self) -> None:
        self.total = sum(self.scores)
        for threshold, label, rec in BUCKETS:
            if self.total >= threshold:
                self.bucket = label
                self.recommendation = rec
                break


# ---------------------------------------------------------------------------
# Interactive prompt loop
# ---------------------------------------------------------------------------

def _ask(prompt: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default else ""
    val = input(f"{prompt}{suffix}: ").strip()
    return val or (default or "")


def _ask_score(q: dict) -> int:
    while True:
        raw = input(f"  Q{q['n']:>2} [{q['section']:<8}] score 1-5 (h=help, s=skip): ").strip().lower()
        if raw == "h":
            print("    Rubric:")
            for k, v in RUBRIC.items():
                print(f"      {k}: {v}")
            continue
        if raw == "s":
            print("    -> skipped, scored 1")
            return 1
        if raw.isdigit() and 1 <= int(raw) <= 5:
            return int(raw)
        print("    ! enter a digit 1-5, 'h' for rubric, or 's' to skip")


def run_interactive() -> InterviewResult:
    print("=" * 70)
    print("  JTech Tally Bridge - Customer Interview Scoring")
    print("  15 questions, 30-min call, scores 1-5 each (75 max)")
    print("=" * 70)
    print()

    res = InterviewResult(
        prospect=_ask("Prospect name"),
        firm=_ask("Firm / Company name"),
        segment=_ask("Segment (CA / SME / Pharma / Retail / RE)", "CA"),
        source=_ask("Source (ICAI / LinkedIn / Referral / WhatsApp)"),
        interviewer=_ask("Interviewer", os.environ.get("USER", "founder")),
    )

    print()
    print("Enter score for each question. Type 'h' for rubric, 's' to skip (=1).")
    print()

    current_section = None
    for q in QUESTIONS:
        if q["section"] != current_section:
            current_section = q["section"]
            print(f"\n--- {current_section.upper()} ---")
        print(f"  Q{q['n']:>2}: {q['text']}")
        score = _ask_score(q)
        res.scores.append(score)

    res.notes = _ask("\nFree-text notes (top quote, objections, follow-up date)")
    res.compute()
    return res


# ---------------------------------------------------------------------------
# Non-interactive parsing
# ---------------------------------------------------------------------------

def parse_scores(raw: str) -> List[int]:
    parts = re.split(r"[,\s]+", raw.strip())
    nums = []
    for p in parts:
        if not p:
            continue
        if not p.isdigit() or not (1 <= int(p) <= 5):
            raise ValueError(f"Invalid score '{p}' — must be integer 1-5")
        nums.append(int(p))
    if len(nums) != len(QUESTIONS):
        raise ValueError(
            f"Expected {len(QUESTIONS)} scores, got {len(nums)}"
        )
    return nums


# ---------------------------------------------------------------------------
# Console + JSON output
# ---------------------------------------------------------------------------

def render_console(res: InterviewResult) -> str:
    lines = [
        "",
        "=" * 70,
        "  INTERVIEW SCORECARD",
        "=" * 70,
        f"  Prospect    : {res.prospect}",
        f"  Firm        : {res.firm}",
        f"  Segment     : {res.segment}",
        f"  Source      : {res.source}",
        f"  Interviewer : {res.interviewer}",
        f"  Date        : {res.interview_date}",
        "-" * 70,
    ]
    current_section = None
    for q, s in zip(QUESTIONS, res.scores):
        if q["section"] != current_section:
            current_section = q["section"]
            lines.append(f"  [{current_section.upper()}]")
        lines.append(f"    Q{q['n']:>2}: {s}/5  {q['text'][:60]}")
    lines += [
        "-" * 70,
        f"  TOTAL       : {res.total} / 75",
        f"  BUCKET      : {res.bucket}",
        f"  RECOMMEND   : {res.recommendation}",
    ]
    if res.notes:
        lines.append(f"  NOTES       : {res.notes}")
    lines.append("=" * 70)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# PDF report (reportlab)
# ---------------------------------------------------------------------------

def render_pdf(res: InterviewResult, out_path: Path) -> Optional[Path]:
    """Write a one-page PDF scorecard. Returns path on success, None on failure."""

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.lib import colors
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        )
    except ImportError:
        print("WARNING: reportlab not installed — PDF skipped, console output only.",
              file=sys.stderr)
        return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"Interview Scorecard - {res.prospect}",
    )
    styles = getSampleStyleSheet()
    h1 = styles["Heading1"]
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], spaceBefore=6, spaceAfter=4)
    body = styles["BodyText"]
    small = ParagraphStyle("small", parent=body, fontSize=8, textColor=colors.grey)

    bucket_color = {
        "A": colors.HexColor("#10b981"),
        "B": colors.HexColor("#0ea5e9"),
        "C": colors.HexColor("#f59e0b"),
        "D": colors.HexColor("#ef4444"),
    }[res.bucket]

    elements = []
    elements.append(Paragraph("JTech Tally Bridge — Customer Interview Scorecard", h1))
    elements.append(Spacer(1, 6 * mm))

    meta = [
        ["Prospect", res.prospect, "Segment", res.segment],
        ["Firm", res.firm, "Source", res.source],
        ["Interviewer", res.interviewer, "Date", res.interview_date],
        ["TOTAL", f"{res.total} / 75", "Bucket", res.bucket],
    ]
    t = Table(meta, colWidths=[28 * mm, 60 * mm, 28 * mm, 60 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (3, 3), (3, 3), bucket_color),
        ("TEXTCOLOR", (3, 3), (3, 3), colors.white),
        ("FONTNAME", (3, 3), (3, 3), "Helvetica-Bold"),
        ("BACKGROUND", (0, 3), (1, 3), colors.HexColor("#f3f4f6")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 6 * mm))

    elements.append(Paragraph("Recommendation", h2))
    elements.append(Paragraph(res.recommendation, body))
    elements.append(Spacer(1, 4 * mm))

    # Per-question scores table
    elements.append(Paragraph("Question-by-question scores", h2))
    rows = [["#", "Section", "Question", "Score"]]
    for q, s in zip(QUESTIONS, res.scores):
        rows.append([str(q["n"]), q["section"], q["text"][:70], f"{s}/5"])
    qt = Table(rows, colWidths=[8 * mm, 22 * mm, 110 * mm, 18 * mm], repeatRows=1)
    qt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563eb")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d1d5db")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f9fafb")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    elements.append(qt)

    if res.notes:
        elements.append(Spacer(1, 5 * mm))
        elements.append(Paragraph("Notes", h2))
        elements.append(Paragraph(res.notes, body))

    elements.append(Spacer(1, 8 * mm))
    elements.append(Paragraph(
        f"Generated by scripts/interview_scoring.py at "
        f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}. "
        f"Rubric and buckets per docs/CUSTOMER_VALIDATION_PLAYBOOK.md §3.6.",
        small,
    ))

    try:
        doc.build(elements)
    except Exception as exc:
        print(f"ERROR: PDF build failed: {exc}", file=sys.stderr)
        return None
    return out_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="interview_scoring",
        description="Score a customer discovery interview (15 questions, 1-5 each) "
                    "and emit a PDF scorecard.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="See docs/CUSTOMER_VALIDATION_PLAYBOOK.md §3 for the full script.",
    )
    p.add_argument("--prospect", help="Prospect name")
    p.add_argument("--firm", help="Firm / company name")
    p.add_argument("--segment", default="CA",
                   choices=["CA", "SME", "Pharma", "Retail", "RE"],
                   help="Segment (default: CA)")
    p.add_argument("--source", default="",
                   help="How the prospect was sourced (ICAI / LinkedIn / Referral / WhatsApp)")
    p.add_argument("--interviewer", default=os.environ.get("USER", "founder"),
                   help="Who conducted the interview")
    p.add_argument("--scores",
                   help="Comma/space separated list of 15 scores (1-5). "
                        "If omitted, interactive mode is used.")
    p.add_argument("--notes", default="", help="Free-text notes / top quote")
    p.add_argument("--json", action="store_true",
                   help="Emit JSON to stdout instead of console + PDF")
    p.add_argument("--no-pdf", action="store_true",
                   help="Skip PDF generation, console output only")
    p.add_argument("--out-dir", default="data/interview_reports",
                   help="Where to write the PDF (default: data/interview_reports)")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.scores:
        try:
            scores = parse_scores(args.scores)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not args.prospect:
            print("ERROR: --prospect is required when --scores is given", file=sys.stderr)
            return 1
        res = InterviewResult(
            prospect=args.prospect,
            firm=args.firm or "",
            segment=args.segment,
            source=args.source,
            interviewer=args.interviewer,
            scores=scores,
            notes=args.notes,
        )
    else:
        # Interactive
        if any([args.prospect, args.firm, args.source, args.notes]):
            print("ERROR: --prospect/--firm/--source/--notes require --scores",
                  file=sys.stderr)
            return 1
        try:
            res = run_interactive()
        except (EOFError, KeyboardInterrupt):
            print("\nAborted.", file=sys.stderr)
            return 1

    res.compute()

    if args.json:
        # Dataclass → dict, ensure all keys present
        payload = asdict(res)
        print(json.dumps(payload, indent=2, default=str))
        return 0

    print(render_console(res))

    if not args.no_pdf:
        slug = re.sub(r"[^A-Za-z0-9]+", "_", res.prospect).strip("_") or "prospect"
        date_slug = datetime.now().strftime("%Y%m%d")
        out_path = Path(args.out_dir) / f"{slug}_{date_slug}.pdf"
        written = render_pdf(res, out_path)
        if written:
            print(f"\nPDF written: {written}")
        else:
            print("\n(PDF generation skipped.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
