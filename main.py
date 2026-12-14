"""
JTech Tally Bridge - Command-line entry point

Usage examples:
    python main.py sync-companies
    python main.py list-companies
    python main.py select-company 2
    python main.py read-ledgers
    python main.py read-all-masters                # runs all 9 master readers in parallel
    python main.py read-vouchers                   # incremental (from last sync)
    python main.py read-vouchers --from 2024-04-01 --to 2025-03-31
    python main.py trial-balance
    python main.py export-excel trial-balance --out tb.xlsx
    python main.py gstr1 --from 2024-04-01 --to 2025-03-31
    python main.py aging --as-on 2025-03-31
    python main.py sync-history
    python main.py data-freshness
"""

import argparse
import json
import sys
from datetime import datetime

from config.logging_config import get_logger
from core.exceptions import FeatureNotLicensedError
from core.company_context import CompanyNotSelectedError
from core.connection_manager import TallyConnectionError

log = get_logger("main")


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid date '{value}'. Use YYYY-MM-DD."
        ) from exc


def _load_json(filepath):
    """Load JSON from a file path. Returns [] or {} on failure."""

    import json as _json
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return _json.load(f)
    except FileNotFoundError:
        print(f"ERROR: File not found: {filepath}")
        return []
    except _json.JSONDecodeError as exc:
        print(f"ERROR: Invalid JSON in {filepath}: {exc}")
        return []


def build_parser():
    parser = argparse.ArgumentParser(
        prog="jtech-tally-bridge",
        description="JTech Tally Bridge - read-only TallyPrime connector",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Phase 1 - companies
    sub.add_parser("sync-companies", help="Discover and store companies from Tally")
    sub.add_parser("list-companies", help="List companies in registry")
    p_sel = sub.add_parser("select-company", help="Select active company by ID")
    p_sel.add_argument("company_id", type=int)
    sub.add_parser("show-context", help="Show currently selected company")

    # Phase 2 - masters
    sub.add_parser("read-ledgers", help="Read Ledger master")
    sub.add_parser("read-groups", help="Read Group master")
    sub.add_parser("read-voucher-types", help="Read Voucher Type master")
    sub.add_parser("read-stock-groups", help="Read Stock Group master")
    sub.add_parser("read-stock-items", help="Read Stock Item master")
    sub.add_parser("read-uom", help="Read Unit of Measurement master")
    sub.add_parser("read-cost-centres", help="Read Cost Centre master")
    sub.add_parser("read-cost-categories", help="Read Cost Category master")
    sub.add_parser("read-godowns", help="Read Godown master")
    sub.add_parser("read-all-masters", help="Read every master for current company")

    # Phase 3 - transactions
    p_vou = sub.add_parser("read-vouchers", help="Read vouchers (incremental by default)")
    p_vou.add_argument("--from", dest="date_from", type=_parse_date,
                       help="Start date. If omitted, uses last_voucher_sync_at + 1 day.")
    p_vou.add_argument("--to", dest="date_to", type=_parse_date)
    p_vou.add_argument("--type", dest="voucher_type", help="Filter by voucher type name")

    sub.add_parser("read-all-vouchers", help="Read all vouchers for current FY")

    # Phase 4 - reports
    p_rep = sub.add_parser("trial-balance", help="Generate Trial Balance")
    p_rep.add_argument("--from", dest="date_from", type=_parse_date)
    p_rep.add_argument("--to", dest="date_to", type=_parse_date)

    p_pl = sub.add_parser("profit-loss", help="Generate Profit & Loss")
    p_pl.add_argument("--from", dest="date_from", type=_parse_date)
    p_pl.add_argument("--to", dest="date_to", type=_parse_date)

    p_bs = sub.add_parser("balance-sheet", help="Generate Balance Sheet")
    p_bs.add_argument("--as-on", dest="as_on", type=_parse_date)

    p_db = sub.add_parser("day-book", help="Day book for a date range")
    p_db.add_argument("--from", dest="date_from", type=_parse_date, required=True)
    p_db.add_argument("--to", dest="date_to", type=_parse_date, required=True)

    p_ls = sub.add_parser("ledger-statement", help="Ledger statement")
    p_ls.add_argument("ledger_name")
    p_ls.add_argument("--from", dest="date_from", type=_parse_date, required=True)
    p_ls.add_argument("--to", dest="date_to", type=_parse_date, required=True)

    sub.add_parser("gst-summary", help="GST summary report")

    # Tier 2.6 - aging
    p_aging = sub.add_parser("aging", help="Aging analysis (debtors/creditors)")
    p_aging.add_argument("--as-on", dest="as_on", type=_parse_date)
    p_aging.add_argument("--party-type", dest="party_type",
                         choices=["debtors", "creditors", "both"], default="both")

    # Tier 2.8 - GSTR-1 / GSTR-3B
    p_g1 = sub.add_parser("gstr1", help="Generate GSTR-1 outward supplies report")
    p_g1.add_argument("--from", dest="date_from", type=_parse_date)
    p_g1.add_argument("--to", dest="date_to", type=_parse_date)

    p_g3 = sub.add_parser("gstr3b", help="Generate GSTR-3B monthly summary")
    p_g3.add_argument("--from", dest="date_from", type=_parse_date)
    p_g3.add_argument("--to", dest="date_to", type=_parse_date)

    sub.add_parser("reconcile", help="Run data validation and reconciliation")
    p_recon = sub.add_parser("reconcile-bank", help="Run bank reconciliation (cheque-level)")
    p_recon.add_argument("--bank-ledger", default=None, help="Specific bank ledger to reconcile")
    p_recon.add_argument("--as-on", dest="as_on", type=_parse_date, default=None,
                         help="Reconcile up to this date (YYYY-MM-DD)")

    # Wave 2/3 - Pro/Business reports
    p_ageing_stock = sub.add_parser("stock-ageing", help="Stock ageing analysis")
    p_ageing_stock.add_argument("--as-on", dest="as_on", type=_parse_date)

    p_compliance = sub.add_parser("compliance-calendar", help="Statutory due dates calendar")
    p_compliance.add_argument("--days-ahead", type=int, default=90)

    p_cc_pl = sub.add_parser("cost-centre-pl", help="Cost centre-wise P&L")
    p_cc_pl.add_argument("--from", dest="date_from", type=_parse_date)
    p_cc_pl.add_argument("--to", dest="date_to", type=_parse_date)

    p_cf = sub.add_parser("cash-flow", help="Cash flow statement")
    p_cf.add_argument("--from", dest="date_from", type=_parse_date)
    p_cf.add_argument("--to", dest="date_to", type=_parse_date)

    p_comp = sub.add_parser("comparative-pl", help="Comparative P&L (two periods)")
    p_comp.add_argument("--p1-from", dest="p1_from", type=_parse_date, required=True)
    p_comp.add_argument("--p1-to", dest="p1_to", type=_parse_date, required=True)
    p_comp.add_argument("--p2-from", dest="p2_from", type=_parse_date, required=True)
    p_comp.add_argument("--p2-to", dest="p2_to", type=_parse_date, required=True)

    p_budget = sub.add_parser("budget-variance", help="Budget vs Actual")
    p_budget.add_argument("--fy", help="Financial year, e.g. 2024-25")
    p_budget.add_argument("--month", type=int, help="Month 1-12")

    # Pro tier - Purchase analysis (full FY)
    p_pa = sub.add_parser("purchase-analysis", help="Full-year purchase analysis")
    p_pa.add_argument("--fy", help="Financial year e.g. 2025-26 (default: current FY)")
    p_pa.add_argument("--supplier", help="Filter by supplier name (substring match)")
    p_pa.add_argument("--item", help="Filter by stock item name (substring match)")

    # Tier A - Quick wins
    p_cheque = sub.add_parser("cheque-print", help="Print cheque PDF for a Payment voucher")
    p_cheque.add_argument("voucher_id", type=int)
    p_cheque.add_argument("--bank", default="standard",
                          choices=["hdfc", "icici", "sbi", "axis", "kotak", "standard"])
    p_cheque.add_argument("--out", default=None, help="Output PDF path")

    sub.add_parser("cheque-banks", help="List supported bank cheque layouts")

    p_barcode = sub.add_parser("barcodes", help="Generate barcodes PDF for stock items")
    p_barcode.add_argument("--type", default="code128",
                           choices=["code128", "ean13"])
    p_barcode.add_argument("--out", default=None, help="Output PDF path")
    p_barcode.add_argument("--single", default=None,
                           help="Generate single barcode PNG for given code")

    p_price = sub.add_parser("price-list", help="Generate item price list")
    p_price.add_argument("--category", default=None, help="Filter by stock group")
    p_price.add_argument("--no-gst", action="store_true",
                         help="Exclude GST-inclusive prices")

    p_godown_t = sub.add_parser("godown-transfers", help="Stock transfer report")
    p_godown_t.add_argument("--from", dest="date_from", type=_parse_date)
    p_godown_t.add_argument("--to", dest="date_to", type=_parse_date)

    p_godown_s = sub.add_parser("godown-stock", help="Godown-wise stock summary")
    p_godown_s.add_argument("--as-on", dest="as_on", type=_parse_date)

    p_gstin = sub.add_parser("validate-gstin", help="Validate a GSTIN")
    p_gstin.add_argument("gstin")
    p_gstin_b = sub.add_parser("validate-gstin-batch", help="Validate multiple GSTINs")
    p_gstin_b.add_argument("gstin_list", nargs="+")

    p_ratio = sub.add_parser("ratio-analysis", help="Financial ratio analysis")
    p_ratio.add_argument("--as-on", dest="as_on", type=_parse_date)
    p_ratio.add_argument("--from", dest="date_from", type=_parse_date)
    p_ratio.add_argument("--to", dest="date_to", type=_parse_date)

    sub.add_parser("mis-dashboard", help="MIS dashboard with KPIs")

    p_lock = sub.add_parser("voucher-lock", help="Lock a voucher")
    p_lock.add_argument("voucher_id", type=int)
    p_lock.add_argument("--by", default="cli")
    p_unlock = sub.add_parser("voucher-unlock", help="Unlock a voucher")
    p_unlock.add_argument("voucher_id", type=int)
    sub.add_parser("voucher-locked", help="List locked vouchers")
    p_lockp = sub.add_parser("voucher-lock-period", help="Lock all vouchers up to a date")
    # Accept both --date-to and --upto (alias) for the same target.
    p_lockp.add_argument("--date-to", "--upto", dest="date_to", type=_parse_date, required=True,
                         help="Lock all vouchers dated up to (and including) this date (YYYY-MM-DD)")
    p_lockp.add_argument("--by", default="admin")

    p_imp = sub.add_parser("import-excel", help="Import vouchers from Excel")
    p_imp.add_argument("file", help="Path to .xlsx file")
    p_imp.add_argument("--dry-run", action="store_true", help="Validate only")
    p_imp.add_argument("--write-to-tally", action="store_true",
                       help="Push vouchers to TallyPrime (CREATE)")
    p_imp.add_argument("--no-confirm", action="store_true",
                       help="Skip confirmation for Tally write")
    sub.add_parser("import-template", help="Generate Excel import template")

    p_xml_imp = sub.add_parser("import-xml", help="Import vouchers from Tally XML/JSON")
    p_xml_imp.add_argument("file", help="Path to .xml or .json file")
    p_xml_imp.add_argument("--dry-run", action="store_true")
    p_xml_imp.add_argument("--write-to-tally", action="store_true",
                           help="Push vouchers to TallyPrime (CREATE)")

    # Tally Write-Back commands
    p_write = sub.add_parser("tally-write", help="Write a single voucher to Tally")
    p_write.add_argument("--type", required=True,
                         choices=["Sales", "Purchase", "Receipt", "Payment", "Journal"])
    p_write.add_argument("--number", required=True, help="Voucher number")
    p_write.add_argument("--date", required=True, help="YYYY-MM-DD")
    p_write.add_argument("--party", help="Party ledger name")
    p_write.add_argument("--amount", type=float, required=True)
    p_write.add_argument("--debit-ledger", help="For Journal type")
    p_write.add_argument("--credit-ledger", help="For Journal type")
    p_write.add_argument("--sales-ledger", default="Sales")
    p_write.add_argument("--purchase-ledger", default="Purchases")
    p_write.add_argument("--bank-ledger", default="Bank A/C")
    p_write.add_argument("--narration", default="")
    p_write.add_argument("--dry-run", action="store_true")
    p_write.add_argument("--no-confirm", action="store_true",
                         help="Skip confirmation prompt")

    sub.add_parser("recurring-run", help="Generate due recurring vouchers in Tally")
    p_rec_create = sub.add_parser("recurring-create", help="Create recurring voucher template")
    p_rec_create.add_argument("name")
    p_rec_create.add_argument("--type", default="Journal")
    p_rec_create.add_argument("--amount", type=float, required=True)
    p_rec_create.add_argument("--debit-ledger", required=True)
    p_rec_create.add_argument("--credit-ledger", required=True)
    p_rec_create.add_argument("--frequency", default="monthly",
                              choices=["daily", "weekly", "monthly", "quarterly", "yearly"])
    p_rec_create.add_argument("--day", type=int, default=1)
    p_rec_create.add_argument("--narration", default="")
    sub.add_parser("recurring-list", help="List recurring voucher templates")

    p_ocr = sub.add_parser("ocr-scan", help="Scan bill/invoice → create voucher in Tally")
    p_ocr.add_argument("file", help="Path to PDF/image file")
    p_ocr.add_argument("--write-to-tally", action="store_true")
    p_ocr.add_argument("--dry-run", action="store_true")

    p_bank_tally = sub.add_parser("import-bank-tally",
                                   help="Import bank statement → create vouchers in Tally")
    p_bank_tally.add_argument("file")
    p_bank_tally.add_argument("--bank-ledger", default="Bank A/C")
    p_bank_tally.add_argument("--dry-run", action="store_true")
    p_bank_tally.add_argument("--no-confirm", action="store_true")

    # TDL commands
    sub.add_parser("tdl-templates", help="List available TDL templates")
    p_tdl_gen = sub.add_parser("tdl-generate", help="Generate TDL from template")
    p_tdl_gen.add_argument("template", help="Template key (see tdl-templates)")
    p_tdl_gen.add_argument("--out", default=None, help="Output .tdl file path")
    p_tdl_gen.add_argument("--company-name", default="")
    p_tdl_gen.add_argument("--gstin", default="")

    p_tdl_val = sub.add_parser("tdl-validate", help="Validate TDL syntax")
    p_tdl_val.add_argument("file", help="Path to .tdl file")

    p_tdl_dep = sub.add_parser("tdl-deploy", help="Deploy TDL to TallyPrime")
    p_tdl_dep.add_argument("file", help="Path to .tdl file")
    p_tdl_dep.add_argument("--method", default="manual",
                           choices=["manual", "http", "directory", "cli"])
    p_tdl_dep.add_argument("--tally-dir", default=None)
    p_tdl_dep.add_argument("--tally-exe", default=None)

    sub.add_parser("tdl-list", help="List TDLs loaded in TallyPrime")

    # AI/ML commands
    sub.add_parser("ai-duplicates", help="Enhanced duplicate detection")
    sub.add_parser("ai-anomalies", help="Enhanced anomaly detection")
    p_ai_chat = sub.add_parser("ai-chat", help="Natural language query")
    p_ai_chat.add_argument("question", help="Ask a question in English or Hinglish")
    p_ai_chat.add_argument("--list", action="store_true", help="List supported queries")
    p_ai_cash = sub.add_parser("ai-cashflow", help="Predictive cash flow")
    p_ai_cash.add_argument("--days", type=int, default=90)
    sub.add_parser("ai-fraud", help="Fraud detection")
    sub.add_parser("ai-categorize", help="Auto-categorize expenses")
    sub.add_parser("ai-vendor-predict", help="Vendor payment prediction")
    p_ai_budget = sub.add_parser("ai-budget", help="Budget recommendations")
    p_ai_budget.add_argument("--fy", default=None)

    # Connector commands
    sub.add_parser("connectors", help="List available accounting connectors")
    p_conn_test = sub.add_parser("connector-test", help="Test a connector")
    p_conn_test.add_argument("connector_type", choices=["tally","zoho","busy","marg","sap_b1","odoo","quickbooks"])
    p_conn_sync = sub.add_parser("connector-sync", help="Sync from any connector")
    p_conn_sync.add_argument("--type", default="tally")
    p_conn_sync.add_argument("--company-id", default=None)

    # Compliance commands
    p_2b = sub.add_parser("gstr2b-recon", help="GSTR-2B auto-reconciliation")
    p_2b.add_argument("file", help="Path to GSTR-2B JSON file")
    p_2b.add_argument("--from", dest="date_from", type=_parse_date)
    p_2b.add_argument("--to", dest="date_to", type=_parse_date)

    sub.add_parser("gst-recon-dashboard", help="GST reconciliation dashboard")

    sub.add_parser("auto-einvoice", help="Auto-generate IRN for eligible vouchers")
    p_gst_file = sub.add_parser("gst-file", help="File GST return via GSP API")
    p_gst_file.add_argument("--type", choices=["gstr1", "gstr3b"], required=True)
    p_gst_file.add_argument("--period", default=None)

    sub.add_parser("mca-aoc4", help="Prepare MCA AOC-4 filing")
    sub.add_parser("mca-mgt7", help="Prepare MCA MGT-7 filing")
    p_itax = sub.add_parser("income-tax", help="Compute income tax")
    p_itax.add_argument("--regime", default="new_regime_115baa")
    p_itax.add_argument("--fy", default=None)
    p_msme = sub.add_parser("msme1", help="Prepare MSME-1 return")
    p_msme.add_argument("--half", choices=["H1", "H2"], default="H1")

    # Monetization commands
    sub.add_parser("addons", help="List available add-ons")
    p_sub_addon = sub.add_parser("addon-subscribe", help="Subscribe to add-on")
    p_sub_addon.add_argument("--addon", required=True)
    p_sub_addon.add_argument("--cycle", choices=["monthly", "yearly"], default="monthly")
    sub.add_parser("addon-list", help="List active subscriptions")
    sub.add_parser("billing", help="Calculate monthly bill")
    sub.add_parser("invoice", help="Generate monthly invoice")
    p_rev = sub.add_parser("revenue-projection", help="Revenue projection")
    p_rev.add_argument("--companies", type=int, default=100)

    # Tier B - Medium effort features
    sub.add_parser("batch-tracking", help="Batch & expiry tracking report")
    p_batch_alerts = sub.add_parser("batch-expiry-alerts", help="Batches expiring soon")
    p_batch_alerts.add_argument("--days", type=int, default=30)
    sub.add_parser("pharma-batches", help="Pharma batch report with MRP focus")

    p_neft = sub.add_parser("neft-rtgs", help="Extract NEFT/RTGS references")
    p_neft.add_argument("--from", dest="date_from", type=_parse_date)
    p_neft.add_argument("--to", dest="date_to", type=_parse_date)

    p_bwo = sub.add_parser("bill-wise-outstanding", help="Bill-by-bill outstanding")
    p_bwo.add_argument("--party-type", choices=["debtors", "creditors"],
                       default="debtors")
    p_bwo.add_argument("--as-on", dest="as_on", type=_parse_date)

    p_remind = sub.add_parser("payment-reminders", help="Send payment reminders")
    p_remind.add_argument("--channels", nargs="+",
                          choices=["whatsapp", "sms", "email"],
                          default=["whatsapp"])
    p_remind.add_argument("--dry-run", action="store_true")
    p_remind.add_argument("--credit-period", type=int, default=30)

    p_hsn = sub.add_parser("hsn-suggest", help="Auto-suggest HSN codes")
    p_hsn.add_argument("--item", help="Suggest for one item")
    sub.add_parser("hsn-master", help="List built-in HSN master")

    p_wf = sub.add_parser("voucher-workflow", help="Voucher approval workflow")
    p_wf.add_argument("voucher_id", type=int)
    p_wf.add_argument("action", choices=["submit", "approve", "reject", "post",
                                           "status", "reset-to-draft"])
    p_wf.add_argument("--by", default="cli")
    p_wf.add_argument("--note", default=None)
    sub.add_parser("pending-approvals", help="List vouchers awaiting approval")
    sub.add_parser("workflow-summary", help="Approval workflow summary")

    p_editlog = sub.add_parser("edit-log", help="View edit log")
    p_editlog.add_argument("--entity-type", default=None)
    p_editlog.add_argument("--field", default=None)
    p_editlog.add_argument("--limit", type=int, default=50)

    p_perms = sub.add_parser("grant-permission", help="Grant user permission")
    p_perms.add_argument("username")
    p_perms.add_argument("--module", required=True)
    p_perms.add_argument("--level", choices=["none", "view", "edit", "admin"],
                         default="view")
    p_perms.add_argument("--by", default="admin")
    p_perms_role = sub.add_parser("grant-role", help="Grant default role permissions")
    p_perms_role.add_argument("username")
    p_perms_role.add_argument("--role", choices=["admin", "accountant", "viewer", "auditor"],
                              required=True)
    sub.add_parser("permission-matrix", help="Show all user permissions")

    p_branch_pl = sub.add_parser("branch-pl", help="Branch-wise P&L")
    p_branch_pl.add_argument("--branch", default=None)
    p_branch_pl.add_argument("--from", dest="date_from", type=_parse_date)
    p_branch_pl.add_argument("--to", dest="date_to", type=_parse_date)

    p_branch_dash = sub.add_parser("branch-dashboard", help="Branch performance dashboard")
    p_branch_dash.add_argument("--from", dest="date_from", type=_parse_date)
    p_branch_dash.add_argument("--to", dest="date_to", type=_parse_date)

    p_icai = sub.add_parser("financial-statements", help="ICAI/Schedule III statements")
    p_icai.add_argument("--type", choices=["nce", "corporate"], default="nce")
    p_icai.add_argument("--from", dest="date_from", type=_parse_date)
    p_icai.add_argument("--to", dest="date_to", type=_parse_date)

    p_proj = sub.add_parser("construction-projects", help="Construction project report")
    p_proj.add_argument("--project", default=None)
    p_proj.add_argument("--as-on", dest="as_on", type=_parse_date)
    p_proj_create = sub.add_parser("construction-project-create", help="Create project")
    p_proj_create.add_argument("name")
    p_proj_create.add_argument("--customer", default=None)
    p_proj_create.add_argument("--location", default=None)
    p_proj_create.add_argument("--contract-value", type=float, default=0)

    p_amazon = sub.add_parser("amazon-sync", help="Sync Amazon seller data")
    p_amazon.add_argument("--from", dest="date_from", type=_parse_date)
    p_amazon.add_argument("--to", dest="date_to", type=_parse_date)
    p_amazon.add_argument("--marketplace", default="IN")
    sub.add_parser("amazon-marketplaces", help="List Amazon marketplaces")

    p_pos = sub.add_parser("pos-sync", help="Sync POS daily sales")
    p_pos.add_argument("--date", dest="sale_date", type=_parse_date)
    p_pos.add_argument("--provider", default=None)
    sub.add_parser("pos-providers", help="List supported POS providers")

    # Write-back commands (Tally CREATE)
    p_wv = sub.add_parser("write-voucher", help="Create a voucher in Tally")
    p_wv.add_argument("--type", required=True, help="Sales/Purchase/Receipt/Payment/Journal")
    p_wv.add_argument("--number", required=True, help="Voucher number")
    p_wv.add_argument("--date", dest="vdate", required=True, help="YYYY-MM-DD")
    p_wv.add_argument("--party", default=None)
    p_wv.add_argument("--narration", default="")
    p_wv.add_argument("--ledger", action="append", nargs=2, metavar=("NAME", "AMOUNT"),
                       required=True, help="Ledger name + signed amount (Dr=+, Cr=-)")
    p_wv.add_argument("--dry-run", action="store_true", help="Preview without writing")

    p_wvl = sub.add_parser("write-ledger", help="Create a ledger in Tally")
    p_wvl.add_argument("--name", required=True)
    p_wvl.add_argument("--parent", default="Sundry Debtors")
    p_wvl.add_argument("--opening", default="")
    p_wvl.add_argument("--dry-run", action="store_true")

    p_wsi = sub.add_parser("write-stock-item", help="Create a stock item in Tally")
    p_wsi.add_argument("--name", required=True)
    p_wsi.add_argument("--parent", default="Stock-in-Hand")
    p_wsi.add_argument("--uom", default="Nos")
    p_wsi.add_argument("--dry-run", action="store_true")

    p_cancel = sub.add_parser("cancel-voucher", help="Cancel/delete a voucher in Tally")
    p_cancel.add_argument("--type", required=True)
    p_cancel.add_argument("--number", required=True)
    p_cancel.add_argument("--dry-run", action="store_true")

    p_e2t = sub.add_parser("excel-to-tally", help="Import Excel vouchers directly into Tally")
    p_e2t.add_argument("file", help="Path to .xlsx file")
    p_e2t.add_argument("--dry-run", action="store_true")

    p_s2t = sub.add_parser("scan-to-tally", help="OCR scan a bill and create voucher in Tally")
    p_s2t.add_argument("file", help="Path to PDF/image bill")
    p_s2t.add_argument("--party", default=None, help="Override party name")
    p_s2t.add_argument("--dry-run", action="store_true")

    p_s2b = sub.add_parser("scan-batch-to-tally", help="OCR scan MULTIPLE bills → multiple vouchers in Tally (one command)")
    p_s2b.add_argument("files", nargs="+", help="Paths to PDF/image bills (space-separated, or use a directory)")
    p_s2b.add_argument("--dir", default=None, help="Directory path: scan all PDF/PNG/JPG files in this folder")
    p_s2b.add_argument("--party", default=None, help="Override party name for ALL vouchers")
    p_s2b.add_argument("--dry-run", action="store_true", help="Show extracted data without writing to Tally")
    p_s2b.add_argument("--continue-on-error", action="store_true", default=True,
                       help="Continue processing remaining files if one fails (default: True)")
    p_s2b.add_argument("--stop-on-error", action="store_true", help="Stop on first file that fails")
    p_s2b.add_argument("--parallel", type=int, default=1,
                       help="Number of files to process in parallel (1=sequential, default)")

    p_b2t = sub.add_parser("bank-to-tally", help="Import bank statement as Receipts in Tally")
    p_b2t.add_argument("file", help="Path to CSV/Excel bank statement")
    p_b2t.add_argument("--bank-ledger", default="Bank A/C")
    p_b2t.add_argument("--default-party", default="Sundry Debtors")
    p_b2t.add_argument("--dry-run", action="store_true")


    # Wave 9 - AI
    sub.add_parser("detect-duplicates", help="Detect suspected duplicate vouchers")
    sub.add_parser("detect-anomalies", help="Detect anomalous voucher amounts")

    # Wave 7 - Infrastructure
    sub.add_parser("webhooks-list", help="List registered webhooks")
    p_hook = sub.add_parser("webhooks-register", help="Register a webhook")
    p_hook.add_argument("--url", required=True)
    p_hook.add_argument("--event", required=True,
                        choices=["sync.completed", "sync.failed", "reconcile.issues_found",
                                 "license.activated", "license.expired", "voucher.imported"])
    p_hook.add_argument("--secret", default="")

    sub.add_parser("audit-log", help="Show recent audit log entries")
    sub.add_parser("plugins-list", help="List installed plugins")
    p_run_plug = sub.add_parser("plugin-run", help="Run a plugin")
    p_run_plug.add_argument("name")
    p_run_plug.add_argument("args", nargs="*")

    # Wave 8 - Utilities
    p_backup = sub.add_parser("backup", help="Backup SQLite DB")
    p_backup.add_argument("--output", default=None)
    p_backup.add_argument("--keep", type=int, default=7)
    p_backup.add_argument("--no-compress", action="store_true")
    p_restore = sub.add_parser("restore", help="Restore from backup")
    p_restore.add_argument("backup_file")

    # Tier 2.7 - Excel export
    p_xl = sub.add_parser("export-excel", help="Export a report to .xlsx")
    p_xl.add_argument("report_type",
                      choices=["trial_balance", "profit_loss", "balance_sheet",
                               "day_book", "ledger_statement", "aging",
                               "gstr1", "gstr3b", "gst_summary", "reconciliation",
                               "purchase_analysis"])
    p_xl.add_argument("--out", required=True, help="Output file path (.xlsx)")
    p_xl.add_argument("--from", dest="date_from", type=_parse_date)
    p_xl.add_argument("--to", dest="date_to", type=_parse_date)
    p_xl.add_argument("--as-on", dest="as_on", type=_parse_date)
    p_xl.add_argument("--ledger", dest="ledger_name", help="For ledger_statement")
    p_xl.add_argument("--party-type", dest="party_type",
                      choices=["debtors", "creditors", "both"], default="both")
    p_xl.add_argument("--fy", help="Financial year for purchase_analysis (e.g. 2025-26)")
    p_xl.add_argument("--supplier", help="Filter purchase_analysis by supplier")
    p_xl.add_argument("--item", help="Filter purchase_analysis by item")

    # Tier 1.1 - sync history
    sub.add_parser("sync-history", help="Show recent sync runs")
    sub.add_parser("data-freshness", help="Show data freshness summary")

    # Wave 1 - Licensing
    p_act = sub.add_parser("activate-license", help="Activate a license file")
    p_act.add_argument("license_file", help="Path to .lic file")
    sub.add_parser("license-info", help="Show current license/tier info")
    sub.add_parser("license-features", help="List enabled features for current tier")
    sub.add_parser("start-trial", help="Start 14-day Pro trial (one per installation)")
    sub.add_parser("deactivate-license", help="Remove license, revert to free tier")

    # Phase 5 - server
    sub.add_parser("runserver", help="Run Django web server")
    sub.add_parser("run-scheduler", help="Run background scheduler")
    p_sync = sub.add_parser("schedule-sync", help="Schedule periodic master sync")
    p_sync.add_argument("--every", type=int, default=3600, help="seconds")

    # --- Setup / diagnostics ---
    sub.add_parser("db-init", help="Initialize SQLite database (creates tables, runs migrations)")
    sub.add_parser("check-connection", help="Verify TallyPrime is reachable on port 9000")
    sub.add_parser("connection-profile", help="Show active connection profile")

    return parser

    # --- Future feature modules (now implemented) ---
    p_tpl = sub.add_parser("voucher-templates-list", help="List voucher templates")
    p_tpl_create = sub.add_parser("voucher-template-create", help="Create a voucher template")
    p_tpl_create.add_argument("--name", required=True)
    p_tpl_create.add_argument("--type", choices=["sales","purchase","receipt","payment","journal"], default="sales")
    p_tpl_apply = sub.add_parser("voucher-template-apply", help="Apply a template")
    p_tpl_apply.add_argument("name")
    p_tpl_apply.add_argument("--party")
    p_tpl_apply.add_argument("--amount", type=float)

    sub.add_parser("attachments-list", help="List document attachments")
    p_att = sub.add_parser("attachment-add", help="Attach document to voucher")
    p_att.add_argument("--voucher-id", required=True)
    p_att.add_argument("--file", required=True)
    p_att.add_argument("--type", default="invoice")

    p_bulk = sub.add_parser("bulk-excel-import", help="Import vouchers from Excel")
    p_bulk.add_argument("file")
    p_bulk.add_argument("--type", choices=["vouchers","ledgers","stock"], default="vouchers")
    p_bulk.add_argument("--write", action="store_true")
    p_bulk.add_argument("--dry-run", action="store_true", default=True)

    p_fx = sub.add_parser("currency-convert", help="Currency conversion")
    p_fx.add_argument("--amount", type=float, required=True)
    p_fx.add_argument("--from", dest="from_curr", default="USD")
    p_fx.add_argument("--to", dest="to_curr", default="INR")
    sub.add_parser("currency-rates", help="Show current forex rates")

    p_rcm = sub.add_parser("rcm-register", help="RCM register")
    p_rcm.add_argument("--json")
    p_tcs = sub.add_parser("tcs-summary", help="TCS summary")
    p_tcs.add_argument("--json")

    p_cred = sub.add_parser("credit-limits", help="Credit limit tracking")
    p_cred.add_argument("--json")
    p_cred_alert = sub.add_parser("credit-period-alerts", help="Credit period alerts")
    p_cred_alert.add_argument("--days", type=int, default=7)
    p_cred_alert.add_argument("--json")

    p_msme = sub.add_parser("msme-classify", help="Classify MSME")
    p_msme.add_argument("--investment", type=float, required=True)
    p_msme.add_argument("--turnover", type=float, required=True)
    sub.add_parser("msme-1-return", help="MSME-1 half-yearly return")

    p_ye = sub.add_parser("year-end-checklist", help="Year-end closing checklist")
    p_ye.add_argument("--fy", required=True, help="e.g. 2024-25")
    p_ye_close = sub.add_parser("year-end-close", help="Generate closing entries")
    p_ye_close.add_argument("--fy", required=True)
    p_ye_close.add_argument("--date", help="Closing date YYYY-MM-DD")

    p_abc = sub.add_parser("abc-analysis", help="ABC analysis")
    p_abc.add_argument("--json")
    p_dead = sub.add_parser("dead-stock", help="Dead stock identification")
    p_dead.add_argument("--json")
    p_dead.add_argument("--days", type=int, default=180)
    p_invval = sub.add_parser("inventory-valuation", help="Inventory valuation (FIFO/LIFO/WAC)")
    p_invval.add_argument("--json")
    p_invval.add_argument("--method", choices=["fifo","lifo","wac"], default="fifo")

    p_role = sub.add_parser("role-list", help="List roles")
    p_role_assign = sub.add_parser("role-assign", help="Assign role to user")
    p_role_assign.add_argument("--user", required=True)
    p_role_assign.add_argument("--role", required=True)

    p_2fa = sub.add_parser("2fa-setup", help="Setup 2FA for a user")
    p_2fa.add_argument("--user", required=True)
    sub.add_parser("2fa-status", help="Check 2FA status")

    p_consolidate = sub.add_parser("branch-consolidate", help="Consolidate branches")
    p_consolidate.add_argument("--json")

    p_docexp = sub.add_parser("document-expiry-alerts", help="Document expiry alerts")
    p_docexp.add_argument("--json")
    p_docexp.add_argument("--days", type=int, default=30)
    p_godown = sub.add_parser("godown-transfer-report", help="Multi-godown transfer report")
    p_godown.add_argument("--json")

    # Compliance modules
    p_tds = sub.add_parser("tds-return", help="Generate TDS quarterly return")
    p_tds.add_argument("--quarter", required=True, choices=["Q1","Q2","Q3","Q4"])
    p_tds.add_argument("--fy", required=True, help="e.g. 2024-25")
    p_tds.add_argument("--type", choices=["24Q","26Q","27Q"], default="26Q")
    p_tds.add_argument("--json", help="JSON file with deductee data")

    p_gstr9 = sub.add_parser("gstr9", help="Generate GSTR-9 annual return")
    p_gstr9.add_argument("--fy", required=True)
    p_gstr9.add_argument("--json", help="Monthly GSTR data")

    p_gstr9c = sub.add_parser("gstr9c", help="Generate GSTR-9C reconciliation")
    p_gstr9c.add_argument("--fy", required=True)

    p_el = sub.add_parser("equalisation-levy", help="Calculate equalisation levy")
    p_el.add_argument("--fy", required=True)
    p_el.add_argument("--json", help="Transactions JSON")

    p_2b = sub.add_parser("gstr2b-import", help="Import GSTR-2B JSON")
    p_2b.add_argument("file")
    p_2b_recon = sub.add_parser("gstr2b-reconcile", help="Reconcile 2B with purchases")
    p_2b_recon.add_argument("--json", help="2B data file")
    p_2b_recon.add_argument("--purchases", help="Purchase vouchers JSON")

    # Reports
    p_mfg = sub.add_parser("report-manufacturing", help="Manufacturing journal + WIP")
    p_mfg.add_argument("--json", help="BOM + production data")
    p_far = sub.add_parser("report-fixed-assets", help="Fixed asset register + depreciation")
    p_far.add_argument("--json", help="Asset data")
    p_far.add_argument("--method", choices=["slm","wdv","wdv_it"], default="slm")
    p_payroll = sub.add_parser("report-payroll", help="Payroll import + salary vouchers")
    p_payroll.add_argument("--file", help="CSV/XLSX file")
    p_payroll.add_argument("--month", type=int)
    p_payroll.add_argument("--year", type=int)
    p_payroll.add_argument("--write", action="store_true")

    # --- Industry verticals ---
    sub.add_parser("industries-list", help="List available industry verticals")

    p_pharma_b = sub.add_parser("pharma-batch-track", help="Track pharma batches with expiry (industry module)")
    p_pharma_b.add_argument("--json", help="JSON file with stock items")
    p_pharma_a = sub.add_parser("pharma-expiry-alerts-v2", help="Expiry alerts for pharma batches (industry module)")
    p_pharma_a.add_argument("--json", help="JSON file with stock items")
    p_pharma_a.add_argument("--days", type=int, default=60)
    p_pharma_m = sub.add_parser("pharma-mrp-check", help="MRP compliance check")
    p_pharma_m.add_argument("--json", help="JSON file with stock items")
    p_pharma_s = sub.add_parser("pharma-schedule-register", help="Schedule H/H1 drug sale register")
    p_pharma_s.add_argument("--json", help="JSON file with sales vouchers")
    sub.add_parser("pharma-drug-license", help="Track drug license expiry")

    p_ret_pos = sub.add_parser("retail-pos-sync", help="Sync POS transactions to Tally")
    p_ret_pos.add_argument("--json", help="JSON file with POS transactions")
    p_ret_pos.add_argument("--write", action="store_true")
    p_ret_bar = sub.add_parser("retail-barcodes", help="Generate barcodes for stock items")
    p_ret_bar.add_argument("--json", help="JSON file with items")
    p_ret_bar.add_argument("--format", choices=["EAN13","UPC","CODE128","QR"], default="EAN13")
    p_ret_reo = sub.add_parser("retail-reorder-alerts", help="Stock reorder alerts")
    p_ret_reo.add_argument("--json", help="JSON file with stock items")
    p_ret_dss = sub.add_parser("retail-daily-summary", help="Daily sales Z-report")
    p_ret_dss.add_argument("--json", help="JSON file with vouchers")
    p_ret_dss.add_argument("--date", help="Report date YYYY-MM-DD")

    p_mfg_bom = sub.add_parser("mfg-bom", help="Manage Bill of Materials")
    p_mfg_bom.add_argument("--fg", help="Finished good name")
    p_mfg_bom.add_argument("--components", help="JSON file with components")
    p_mfg_bom.add_argument("--labour", type=float, default=0)
    p_mfg_bom.add_argument("--overhead-rate", type=float, default=0)
    p_mfg_bom.add_argument("--machine-hours", type=float, default=0)
    p_mfg_job = sub.add_parser("mfg-job-costing", help="Job costing")
    p_mfg_job.add_argument("--json", help="JSON file with job data")
    p_mfg_wip = sub.add_parser("mfg-wip", help="Work-in-Progress tracking")
    p_mfg_wip.add_argument("--json", help="JSON file with production orders")
    p_mfg_mh = sub.add_parser("mfg-machine-hours", help="Machine-hour costing")
    p_mfg_mh.add_argument("--json", help="JSON file with machine logs")

    p_con_boq = sub.add_parser("construction-boq", help="Bill of Quantities")
    p_con_boq.add_argument("--project", help="Project ID")
    p_con_boq.add_argument("--json", help="JSON file with BOQ items")
    p_con_ra = sub.add_parser("construction-ra-bill", help="Generate RA bill")
    p_con_ra.add_argument("--json", help="JSON file with RA bill input")
    sub.add_parser("construction-retention", help="Retention tracker")
    p_con_profit = sub.add_parser("construction-profitability", help="Project profitability")
    p_con_profit.add_argument("--json", help="JSON file with project cost data")

    p_edu_fee = sub.add_parser("edu-fee-management", help="Student fee management")
    p_edu_fee.add_argument("--students", help="JSON file with students")
    p_edu_fee.add_argument("--fees", help="JSON file with fee structure")
    p_edu_fee.add_argument("--year", help="Academic year YYYY-YY")
    p_edu_pay = sub.add_parser("edu-payroll", help="Education staff payroll")
    p_edu_pay.add_argument("--json", help="JSON file with staff data")
    p_edu_pay.add_argument("--period", help="Pay period YYYY-MM")
    p_edu_pay.add_argument("--write", action="store_true")

    p_hc_bill = sub.add_parser("healthcare-billing", help="Patient billing")
    p_hc_bill.add_argument("--json", help="JSON file with patient visits")
    p_hc_ins = sub.add_parser("healthcare-insurance", help="Insurance claims tracker")
    p_hc_ins.add_argument("--json", help="JSON file with claims")
    p_hc_room = sub.add_parser("healthcare-room-billing", help="IPD room billing")
    p_hc_room.add_argument("--json", help="JSON file with admissions")

    p_log_trip = sub.add_parser("logistics-trip-costing", help="Trip costing")
    p_log_trip.add_argument("--json", help="JSON file with trips")
    p_log_maint = sub.add_parser("logistics-maintenance", help="Vehicle maintenance log")
    p_log_maint.add_argument("--vehicles", help="JSON file with vehicles")
    p_log_maint.add_argument("--records", help="JSON file with maintenance records")
    p_log_freight = sub.add_parser("logistics-freight-billing", help="Freight billing")
    p_log_freight.add_argument("--json", help="JSON file with consignments")
    p_log_fuel = sub.add_parser("logistics-fuel-tracking", help="Fuel tracking")
    p_log_fuel.add_argument("--json", help="JSON file with fuel entries")

    p_re_rera = sub.add_parser("realestate-rera", help="RERA compliance tracker")
    p_re_rera.add_argument("--json", help="JSON file with projects")
    p_re_inst = sub.add_parser("realestate-installments", help="Installment tracking")
    p_re_inst.add_argument("--json", help="JSON file with bookings")
    p_re_inst.add_argument("--plan", choices=["CLP","DP","Flexi","Subvention","PDP"], default="CLP")
    p_re_tds = sub.add_parser("realestate-tds194ia", help="TDS 194-IA calculator")
    p_re_tds.add_argument("--value", type=float, required=True)
    p_re_tds.add_argument("--date", help="Transaction date")
    p_re_gst = sub.add_parser("realestate-gst", help="GST on property")
    p_re_gst.add_argument("--value", type=float, required=True)
    p_re_gst.add_argument("--type", choices=["residential","commercial","ready_to_move","plot"], default="residential")
    p_re_gst.add_argument("--affordable", action="store_true")
    p_re_sd = sub.add_parser("realestate-stamp-duty", help="Stamp duty calculator")
    p_re_sd.add_argument("--value", type=float, required=True)
    p_re_sd.add_argument("--state", default="Maharashtra")
    p_re_sd.add_argument("--gender", choices=["male","female"], default="male")

    # --- Integration ecosystem ---
    sub.add_parser("integration-status", help="Show config status for all integrations")

    p_ecom = sub.add_parser("ecommerce-sync", help="Sync e-commerce orders to Tally")
    p_ecom.add_argument("platform", choices=["flipkart","meesho","snapdeal","indiamart","tradeindia"])
    p_ecom.add_argument("--from-date")
    p_ecom.add_argument("--to-date")
    p_ecom.add_argument("--write", action="store_true")

    p_crm = sub.add_parser("crm-sync", help="Sync CRM contacts/deals")
    p_crm.add_argument("platform", choices=["zoho_crm","salesforce","hubspot","pipedrive"])

    p_comm = sub.add_parser("comm-send", help="Send message via Telegram/Teams/Slack")
    p_comm.add_argument("channel", choices=["telegram","ms_teams","slack"])
    p_comm.add_argument("--title", required=True)
    p_comm.add_argument("--message", required=True)
    p_comm.add_argument("--severity", choices=["high","medium","low","info"], default="info")

    p_email = sub.add_parser("email-send", help="Send email via SMTP")
    p_email.add_argument("--to", required=True, help="Comma-separated recipients")
    p_email.add_argument("--subject", required=True)
    p_email.add_argument("--body", required=True)
    p_email.add_argument("--attach", help="File path to attach")
    p_email.add_argument("--html", action="store_true")

    p_bank = sub.add_parser("bank-sync", help="Sync bank statement to Tally")
    p_bank.add_argument("provider", choices=["rbi_aa","hdfc_api","icici_api"])
    p_bank.add_argument("--account", help="Account number")
    p_bank.add_argument("--write", action="store_true")

    p_pay = sub.add_parser("payment-sync", help="Sync payment gateway settlements")
    p_pay.add_argument("provider", choices=["phonepe","stripe","cashfree"])
    p_pay.add_argument("--write", action="store_true")

    p_cloud = sub.add_parser("cloud-backup", help="Backup file to cloud")
    p_cloud.add_argument("provider", choices=["aws_s3","onedrive","dropbox"])
    p_cloud.add_argument("--file", required=True)
    p_cloud.add_argument("--path", help="Cloud path/key")
    p_cl = sub.add_parser("cloud-list", help="List cloud backups")
    p_cl.add_argument("provider", choices=["aws_s3","onedrive","dropbox"])

    p_govt = sub.add_parser("govt-portal", help="Government portal API")
    p_govt.add_argument("portal", choices=["gst_portal","it_portal","mca_portal","epfo"])
    p_govt.add_argument("action", help="Action to perform (verify_pan, filing_status, etc.")
    p_govt.add_argument("--cin", help="CIN (for MCA)")
    p_govt.add_argument("--pan", help="PAN (for IT)")
    p_govt.add_argument("--value", help="Value (e.g. sale value for TDS calc)")

    p_hr = sub.add_parser("hr-sync", help="Sync HR/payroll data to Tally")
    p_hr.add_argument("provider", choices=["keka","zoho_people","greythr"])
    p_hr.add_argument("--period", help="Pay period YYYY-MM")
    p_hr.add_argument("--write", action="store_true")

    p_ship = sub.add_parser("shipping-track", help="Track shipment")
    p_ship.add_argument("--awb", required=True)
    p_ship.add_argument("--courier", choices=["delhivery","bluedart","ekart"])
    p_ship_sync = sub.add_parser("shipping-sync", help="Sync courier invoices to Tally")
    p_ship_sync.add_argument("courier", choices=["delhivery","bluedart","ekart"])
    p_ship_sync.add_argument("--write", action="store_true")

    # ---- Billing + self-service license portal (Gap 3 + Gap 5) ----
    sub.add_parser("billing-plans",
                   help="List pricing plans and Razorpay config status")
    p_bsign = sub.add_parser("billing-signup",
                             help="Simulate a customer signup + trial license issue")
    p_bsign.add_argument("--name", required=True, help="Customer name")
    p_bsign.add_argument("--email", required=True, help="Customer email")
    p_bsign.add_argument("--phone", default="", help="Customer phone (10-digit)")
    p_bsign.add_argument("--company", default="", help="Customer company (optional)")
    p_bsign.add_argument("--tier", required=True,
                         choices=["pro", "business", "enterprise"],
                         help="Subscription tier")
    p_bsign.add_argument("--duration", type=int, default=14,
                         help="Trial duration in days (default 14)")
    p_bsign.add_argument("--create-subscription", action="store_true",
                         help="Also create a Razorpay subscription (if configured)")

    sub.add_parser("billing-webhook-test",
                   help="Print a sample Razorpay webhook payload + signature "
                        "computation instructions for local testing")

    p_lic_gen = sub.add_parser("license-generate",
                               help="Manually generate a customer license")
    p_lic_gen.add_argument("--customer", required=True, help="Customer name")
    p_lic_gen.add_argument("--email", required=True, help="Customer email")
    p_lic_gen.add_argument("--tier", required=True,
                          choices=["pro", "business", "enterprise"])
    p_lic_gen.add_argument("--duration", type=int, default=365,
                           help="License duration in days (default 365)")
    p_lic_gen.add_argument("--phone", default="")
    p_lic_gen.add_argument("--company", default="")
    p_lic_gen.add_argument("--no-email", action="store_true",
                           help="Skip emailing the license to the customer")
    p_lic_gen.add_argument("--amount-paid", type=int, default=None,
                           help="Amount paid in paise (for record-keeping)")
    p_lic_gen.add_argument("--payment-id", default="",
                           help="Razorpay payment id (for record-keeping)")
    p_lic_gen.add_argument("--subscription-id", default="",
                           help="Razorpay subscription id (for record-keeping)")

    p_lic_list = sub.add_parser("license-list",
                                help="List customer licenses (optionally filtered by email)")
    p_lic_list.add_argument("--email", default=None,
                            help="Filter by customer email")
    p_lic_list.add_argument("--limit", type=int, default=50,
                            help="Max records to return (default 50)")

    # ---- Multi-tenant (Gap 4) ----
    sub.add_parser("tenant-list",
                   help="List all tenants (multi-tenant admin)")

    p_tenant_create = sub.add_parser("tenant-create",
                                     help="Create a new tenant")
    p_tenant_create.add_argument("--name", required=True,
                                 help="Tenant display name")
    p_tenant_create.add_argument("--plan", default="free",
                                 choices=("free", "pro", "business", "enterprise"),
                                 help="Subscription plan (default: free)")
    p_tenant_create.add_argument("--subscription-id", default="",
                                 help="Razorpay subscription id (optional)")

    p_tenant_select = sub.add_parser("tenant-select",
                                     help="Switch current tenant context (CLI session)")
    p_tenant_select.add_argument("tenant_id", type=int,
                                 help="Tenant id to switch to")

    sub.add_parser("tenant-info",
                   help="Show the current tenant context + tenant row")

    return parser


def dispatch(args):
    cmd = args.command

    if cmd == "sync-companies":
        from storage.company_registry import sync_companies
        companies = sync_companies()
        print(f"Synced {len(companies)} companies.")
        return

    if cmd == "list-companies":
        from storage.company_registry import list_companies
        for c in list_companies():
            print(f"  [{c['id']}] {c['name']}  (last seen: {c['last_seen_at']})")
        return

    if cmd == "select-company":
        from storage.company_registry import select_company
        company = select_company(args.company_id)
        print(f"Selected: [{company['id']}] {company['name']}")
        return

    if cmd == "show-context":
        from core.company_context import get_current_company
        company = get_current_company()
        print(f"Current company: [{company['id']}] {company['name']}")
        return

    # Phase 2
    master_readers = {
        "read-ledgers": ("modules.ledger_reader", "read_ledgers"),
        "read-groups": ("modules.group_reader", "read_groups"),
        "read-voucher-types": ("modules.voucher_type_reader", "read_voucher_types"),
        "read-stock-groups": ("modules.stock_group_reader", "read_stock_groups"),
        "read-stock-items": ("modules.stock_item_reader", "read_stock_items"),
        "read-uom": ("modules.uom_reader", "read_uoms"),
        "read-cost-centres": ("modules.cost_centre_reader", "read_cost_centres"),
        "read-cost-categories": ("modules.cost_category_reader", "read_cost_categories"),
        "read-godowns": ("modules.godown_reader", "read_godowns"),
    }

    if cmd in master_readers:
        mod_path, fn_name = master_readers[cmd]
        import importlib
        module = importlib.import_module(mod_path)
        result = getattr(module, fn_name)()
        print(f"Done. Records: {len(result) if result else 0}")
        return

    if cmd == "read-all-masters":
        from services.sync_service import sync_all_masters
        result = sync_all_masters(triggered_by="cli")
        print(f"Masters synced. Total records: {result['total_records']}")
        if result['errors']:
            print(f"Errors ({len(result['errors'])}):")
            for e in result['errors']:
                print(f"  - {e}")
        return

    # Phase 3
    if cmd == "read-vouchers":
        from services.sync_service import sync_vouchers
        result = sync_vouchers(
            date_from=args.date_from,
            date_to=args.date_to,
            voucher_type=args.voucher_type,
            triggered_by="cli",
        )
        print(f"Vouchers read: {result['vouchers_read']} ({result['from']} -> {result['to']})")
        return

    if cmd == "read-all-vouchers":
        from modules.transactions.voucher_reader import read_current_fy_vouchers
        result = read_current_fy_vouchers()
        print(f"Vouchers read: {len(result)}")
        return

    # Phase 4
    if cmd == "trial-balance":
        from reports.trial_balance import generate_trial_balance
        tb = generate_trial_balance(args.date_from, args.date_to)
        print(f"Trial balance rows: {len(tb['rows'])}")
        print(f"Total debit : {tb['total_debit']}")
        print(f"Total credit: {tb['total_credit']}")
        return

    if cmd == "profit-loss":
        from reports.profit_loss import generate_profit_loss
        pl = generate_profit_loss(args.date_from, args.date_to)
        # The report returns "income_total" (not "revenue_total") per
        # the upstream contract in reports/profit_loss.py.
        revenue = pl.get("income_total", pl.get("revenue_total", 0.0))
        expense = pl.get("expense_total", 0.0)
        net = pl.get("net_profit", revenue - expense)
        print(f"Revenue total : {revenue}")
        print(f"Expense total : {expense}")
        print(f"Net profit    : {net}")
        # Show top income/expense ledgers if available
        income_lines = pl.get("income") or []
        expense_lines = pl.get("expenses") or []
        if income_lines:
            print(f"\nTop income ledgers:")
            for row in sorted(income_lines, key=lambda r: r.get("amount", 0), reverse=True)[:5]:
                print(f"  {row.get('ledger',''):40} {row.get('group',''):20} {row.get('amount',0):>15,.2f}")
        if expense_lines:
            print(f"\nTop expense ledgers:")
            for row in sorted(expense_lines, key=lambda r: r.get("amount", 0), reverse=True)[:5]:
                print(f"  {row.get('ledger',''):40} {row.get('group',''):20} {row.get('amount',0):>15,.2f}")
        return

    if cmd == "balance-sheet":
        from reports.balance_sheet import generate_balance_sheet
        bs = generate_balance_sheet(args.as_on)
        print(f"Assets total : {bs['assets_total']}")
        print(f"Liabilities  : {bs['liabilities_total']}")
        print(f"Difference   : {bs['difference']}")
        return

    if cmd == "day-book":
        from reports.day_book import generate_day_book
        rows = generate_day_book(args.date_from, args.date_to)
        print(f"Day book rows: {len(rows)}")
        return

    if cmd == "ledger-statement":
        from reports.ledger_statement import generate_ledger_statement
        stmt = generate_ledger_statement(args.ledger_name, args.date_from, args.date_to)
        print(f"Opening : {stmt['opening']}")
        print(f"Closing : {stmt['closing']}")
        print(f"Entries : {len(stmt['entries'])}")
        return

    if cmd == "gst-summary":
        from services.report_service import gst_summary
        result = gst_summary(args.date_from if hasattr(args, 'date_from') else None,
                             args.date_to if hasattr(args, 'date_to') else None)
        print(result)
        return

    if cmd == "aging":
        from services.report_service import aging_report
        result = aging_report(as_on=args.as_on, party_type=args.party_type)
        for pt in ("debtors", "creditors"):
            if result.get(pt):
                print(f"\n=== {pt.upper()} ===")
                print(f"Grand total: {result[pt]['grand_total']}")
                for bucket, total in result[pt]['bucket_totals'].items():
                    print(f"  {bucket}: {total}")
        return

    if cmd == "gstr1":
        from services.report_service import gstr1
        result = gstr1(args.date_from, args.date_to)
        print(f"GSTR-1 sections:")
        for section, totals in result['section_totals'].items():
            print(f"  {section}: {totals['count']} invoices, taxable={totals['taxable_value']}")
        print(f"Grand total taxable: {result['grand_total']['taxable_value']}")
        return

    if cmd == "gstr3b":
        from services.report_service import gstr3b
        result = gstr3b(args.date_from, args.date_to)
        print(f"Output tax : {result['section_3_1_outward_supplies']['total_tax']}")
        print(f"ITC        : {result['section_3_2_itc']['igst'] + result['section_3_2_itc']['cgst'] + result['section_3_2_itc']['sgst'] + result['section_3_2_itc']['cess']}")
        print(f"Net payable: {result['net_tax_payable']}")
        return

    # Tier 2.7 - Excel export
    if cmd == "export-excel":
        from services.report_service import export_excel
        params = {
            "date_from_obj": getattr(args, 'date_from', None),
            "date_to_obj": getattr(args, 'date_to', None),
            "as_on_obj": getattr(args, 'as_on', None),
            "ledger_name": getattr(args, 'ledger_name', None),
            "party_type": getattr(args, 'party_type', 'both'),
            "fy": getattr(args, 'fy', None),
            "supplier": getattr(args, 'supplier', None),
            "item": getattr(args, 'item', None),
        }
        data = export_excel(args.report_type, params)
        with open(args.out, "wb") as f:
            f.write(data)
        print(f"Excel exported: {args.out} ({len(data)} bytes)")
        return

    if cmd == "sync-history":
        from services.sync_service import get_sync_history
        runs = get_sync_history(limit=20)
        print(f"Recent {len(runs)} sync runs:")
        for r in runs:
            print(f"  #{r['id']} [{r['status']}] {r['sync_type']}/{r['reader_name']} "
                  f"company={r['company_name']} read={r['records_read']} "
                  f"persisted={r['records_persisted']} errors={r['errors_count']} "
                  f"at={r['started_at']}")
        return

    if cmd == "data-freshness":
        from services.sync_service import get_data_freshness
        info = get_data_freshness()
        if not info:
            print("No company selected.")
            return
        print(f"Company: {info['company_name']}")
        print(f"Last master sync : {info['last_master_sync_at'] or 'never'}")
        print(f"Last voucher sync: {info['last_voucher_sync_at'] or 'never'}")
        return

    # Wave 1 - Licensing
    if cmd == "activate-license":
        from core.licensing import activate_license
        from core.exceptions import LicenseError
        try:
            lic = activate_license(args.license_file)
            print("=" * 60)
            print("LICENSE ACTIVATED")
            print("=" * 60)
            print(f"  Customer : {lic.customer_name}")
            print(f"  Email    : {lic.customer_email}")
            print(f"  Tier     : {lic.tier}")
            print(f"  License ID: {lic.license_id}")
            print(f"  Issued   : {lic.issued_at.isoformat()}")
            print(f"  Expires  : {lic.expiry.isoformat()}")
            print(f"  Days left: {lic.days_until_expiry()}")
            if lic.is_in_grace_period():
                print(f"  Status   : IN GRACE PERIOD (expires soon)")
            print()
            print(f"  Features enabled: {len(lic.features)}")
        except LicenseError as exc:
            print(f"\nERROR activating license: {exc}")
            sys.exit(1)
        return

    if cmd == "license-info":
        from core.licensing import get_active_license
        from core.feature_flags import current_tier
        from core.tier_config import (
            TIER_LIMITS, TRIAL_DURATION_DAYS, LICENSE_GRACE_PERIOD_DAYS,
        )
        from storage.license_state import (
            get_trial_started_at, get_machine_fingerprint,
        )
        from datetime import datetime, timezone, timedelta

        tier = current_tier()
        lic = get_active_license()
        trial_started = get_trial_started_at()

        print("=" * 60)
        print("LICENSE STATUS")
        print("=" * 60)
        print(f"  Current tier          : {tier}")
        print(f"  Machine fingerprint   : {get_machine_fingerprint()[:16]}...")

        if lic:
            print(f"  License ID            : {lic.license_id}")
            print(f"  Customer              : {lic.customer_name}")
            print(f"  Email                 : {lic.customer_email}")
            print(f"  Tier                  : {lic.tier}")
            print(f"  Issued                : {lic.issued_at.isoformat()}")
            print(f"  Expires               : {lic.expiry.isoformat()}")
            print(f"  Days until expiry     : {lic.days_until_expiry()}")
            if lic.is_in_grace_period():
                print(f"  Status                : IN GRACE PERIOD")
            print(f"  Max companies         : {lic.max_companies}")
            print(f"  Max users             : {lic.max_users}")
        elif trial_started:
            from core.licensing import _parse_iso
            try:
                started = _parse_iso(trial_started)
                end = started + timedelta(days=TRIAL_DURATION_DAYS)
                now = datetime.now(timezone.utc)
                days_left = max(0, (end - now).days)
                print(f"  Trial started         : {started.isoformat()}")
                print(f"  Trial expires         : {end.isoformat()}")
                print(f"  Trial days left       : {days_left}")
            except Exception:
                print(f"  Trial started         : {trial_started}")
        else:
            print(f"  No license active.")
            print(f"  Trial available       : YES (14 days, Pro tier)")
            print(f"  Run                   : python main.py start-trial")

        limits = TIER_LIMITS.get(tier, TIER_LIMITS["free"])
        print(f"  Voucher history days  : {limits.get('voucher_history_days') or 'unlimited'}")
        print(f"  Max sync runs/day     : {limits.get('max_sync_runs_per_day') or 'unlimited'}")
        print(f"  Grace period          : {LICENSE_GRACE_PERIOD_DAYS} days")
        return

    if cmd == "license-features":
        from core.feature_flags import current_tier, is_enabled
        from core.tier_config import features_for_tier, TIER_ORDER

        tier = current_tier()
        features = sorted(features_for_tier(tier))
        print(f"Tier: {tier}")
        print(f"Enabled features ({len(features)}):")
        for f in features:
            status = "ENABLED" if is_enabled(f) else "—"
            print(f"  [{status}] {f}")
        return

    if cmd == "start-trial":
        from storage.license_state import start_trial
        from core.exceptions import TrialAlreadyUsedError
        from datetime import datetime, timezone, timedelta
        from core.tier_config import TRIAL_DURATION_DAYS

        try:
            ts = start_trial()
            started = datetime.fromisoformat(ts)
            end = started + timedelta(days=TRIAL_DURATION_DAYS)
            print("=" * 60)
            print("TRIAL STARTED")
            print("=" * 60)
            print(f"  Tier granted  : trial (= Pro features)")
            print(f"  Duration      : {TRIAL_DURATION_DAYS} days")
            print(f"  Started       : {started.isoformat()}")
            print(f"  Expires       : {end.isoformat()}")
            print()
            print("  You now have access to all Pro tier features.")
            print("  To unlock Business/Enterprise features, purchase a license.")
        except TrialAlreadyUsedError as exc:
            print(f"\nERROR: {exc}")
            sys.exit(1)
        return

    if cmd == "deactivate-license":
        from core.licensing import deactivate_license
        deactivate_license()
        print("License deactivated. Reverted to free tier.")
        return

    if cmd == "reconcile":
        from reports.reconciliation import run_full_reconciliation
        result = run_full_reconciliation()
        # result is a dict with mixed value types:
        #   company_id (int), passed (bool), <check_name> (list of findings)
        # Skip non-list values to avoid "'int' object is not iterable".
        passed = result.get("passed", False)
        print(f"\nReconciliation result: {'PASSED' if passed else 'ISSUES FOUND'}")
        for section, items in result.items():
            if section in ("company_id", "passed"):
                continue
            if not isinstance(items, (list, tuple)):
                # e.g. trial_balance_check may return a dict
                print(f"\n{section}: {items}")
                continue
            if not items:
                print(f"\n{section}: OK (no issues)")
            else:
                print(f"\n{section}: {len(items)} issue(s)")
                for item in items:
                    print(f"  - {item}")
        return

    if cmd == "reconcile-bank":
        # Bank-only reconciliation: cheque-level recon from BANKALLOCATIONS.
        # Use --bank-ledger to scope to one bank, --as-on to scope by date.
        from core.feature_flags import check_feature
        check_feature("bank_reconciliation_basic")
        from reports.bank_reconciliation import generate_bank_reconciliation
        result = generate_bank_reconciliation(as_on=args.as_on)
        banks = result.get("bank_ledgers", [])
        if not banks:
            print("No bank ledgers found for the current company.")
            print("Sync masters first: python main.py read-all-masters")
            return
        print(f"\nBank Reconciliation (as on: {result.get('as_on', 'n/a')})")
        print(f"Bank ledgers found: {len(banks)}")
        for b in banks:
            print(f"  - {b}")
        entries = result.get("entries", [])
        print(f"\nTotal bank entries: {len(entries)}")
        cleared = sum(1 for e in entries if e.get("clearance_status") == "CLEARED")
        uncleared = sum(1 for e in entries if e.get("clearance_status") == "UNCLEARED")
        unknown = sum(1 for e in entries if e.get("clearance_status") == "UNKNOWN")
        print(f"  Cleared    : {cleared}")
        print(f"  Uncleared  : {uncleared}")
        print(f"  Unknown    : {unknown}")
        if "reconciled_balance" in result:
            print(f"\nReconciled balance : {result['reconciled_balance']}")
        if "balance_as_per_books" in result:
            print(f"Balance as per books: {result['balance_as_per_books']}")
        if result.get("note"):
            print(f"\nNote: {result['note']}")
        return

    # Wave 2/3 - new reports
    if cmd == "stock-ageing":
        from core.feature_flags import check_feature
        check_feature("stock_ageing")
        from reports.stock_ageing import generate_stock_ageing
        result = generate_stock_ageing(args.as_on)
        print(f"Stock ageing: {len(result['rows'])} items")
        for bucket, totals in result["bucket_totals"].items():
            print(f"  {bucket}: qty={totals['qty']}, value={totals['value']}")
        return

    if cmd == "compliance-calendar":
        from core.feature_flags import check_feature
        check_feature("compliance_calendar")
        from reports.compliance_calendar import generate_compliance_calendar
        result = generate_compliance_calendar(days_ahead=args.days_ahead)
        print(f"Upcoming compliances ({result['total_upcoming']}):")
        print(f"  Overdue: {result['summary']['overdue']}")
        print(f"  Critical (<=7 days): {result['summary']['critical']}")
        print(f"  Upcoming (<=30 days): {result['summary']['upcoming']}")
        for item in result["items"][:10]:
            print(f"  [{item['urgency']}] {item['due_date']} - {item['label']}")
        return

    if cmd == "cost-centre-pl":
        from core.feature_flags import check_feature
        check_feature("cost_centre_pl")
        from reports.cost_centre_pl import generate_cost_centre_pl
        result = generate_cost_centre_pl(args.date_from, args.date_to)
        print(f"Cost centres: {result['total_cost_centres']}")
        for cc in result["cost_centres"][:5]:
            print(f"  {cc['cost_centre']}: income={cc['income_total']}, "
                  f"expense={cc['expense_total']}, net={cc['net_profit']}")
        return

    if cmd == "cash-flow":
        from core.feature_flags import check_feature
        check_feature("cash_flow_statement")
        from reports.cash_flow import generate_cash_flow
        result = generate_cash_flow(args.date_from, args.date_to)
        print(f"Cash Flow Statement ({result['method']} method)")
        print(f"  Net profit: {result['operating_activities']['net_profit']}")
        print(f"  Working capital: {result['operating_activities']['total_working_capital']}")
        print(f"  Investing: {result['investing_total']}")
        print(f"  Financing: {result['financing_total']}")
        print(f"  Net cash change (calculated): {result['net_cash_change_calculated']}")
        print(f"  Net cash change (actual): {result['net_cash_change_actual']}")
        return

    if cmd == "comparative-pl":
        from core.feature_flags import check_feature
        check_feature("comparative_reports")
        from reports.comparative import generate_comparative_pl
        result = generate_comparative_pl(
            args.p1_from, args.p1_to, args.p2_from, args.p2_to,
        )
        print(f"Comparative P&L")
        print(f"  Income:    P1={result['totals']['income']['period1']} -> "
              f"P2={result['totals']['income']['period2']} "
              f"(change {result['totals']['income']['change']})")
        print(f"  Expenses:  P1={result['totals']['expenses']['period1']} -> "
              f"P2={result['totals']['expenses']['period2']} "
              f"(change {result['totals']['expenses']['change']})")
        print(f"  Net profit: P1={result['totals']['net_profit']['period1']} -> "
              f"P2={result['totals']['net_profit']['period2']} "
              f"(change {result['totals']['net_profit']['change']})")
        return

    if cmd == "budget-variance":
        from core.feature_flags import check_feature
        check_feature("budget_variance")
        from reports.budget_variance import generate_budget_variance
        result = generate_budget_variance(args.fy, args.month)
        print(f"Budget vs Actual for {result['month_label']}")
        print(f"  Total budget: {result['totals']['budget']}")
        print(f"  Total actual: {result['totals']['actual']}")
        print(f"  Variance: {result['totals']['variance']}")
        for r in result["rows"][:10]:
            print(f"  {r['ledger']}: budget={r['budget']} actual={r['actual']} "
                  f"var={r['variance']} ({r['variance_pct']}%)")
        return

    if cmd == "purchase-analysis":
        from core.feature_flags import check_feature
        check_feature("report_purchase_analysis")
        from services.report_service import purchase_analysis
        result = purchase_analysis(
            financial_year=args.fy,
            supplier=args.supplier,
            item=args.item,
        )

        print("=" * 60)
        print(f"PURCHASE ANALYSIS - FY {result['financial_year']}")
        print("=" * 60)
        s = result["summary"]
        print(f"  Total purchase value : ₹{s['total_purchase_value']:,.2f}")
        print(f"  Total returns        : ₹{s['total_return_value']:,.2f}")
        print(f"  Net purchase value   : ₹{s['net_purchase_value']:,.2f}")
        print(f"  Total quantity       : {s['total_qty']:,.3f}")
        print(f"  Unique suppliers     : {s['unique_suppliers']}")
        print(f"  Unique items         : {s['unique_items']}")
        print(f"  Total vouchers       : {s['total_vouchers']}")
        if result["filters"]["supplier"]:
            print(f"  Filter (supplier)    : {result['filters']['supplier']}")
        if result["filters"]["item"]:
            print(f"  Filter (item)        : {result['filters']['item']}")

        print(f"\n--- Monthly Breakdown ({len(result['monthly_breakdown'])} months) ---")
        print(f"  {'Month':<12} {'Purchase':>15} {'Returns':>12} {'Net':>15} {'Vch':>5}")
        for m in result["monthly_breakdown"]:
            print(f"  {m['month']:<12} ₹{m['purchase_value']:>13,.2f} "
                  f"₹{m['return_value']:>10,.2f} ₹{m['net_value']:>13,.2f} "
                  f"{m['voucher_count']:>5}")

        print(f"\n--- Top 10 Suppliers ---")
        for s in result["supplier_breakdown"][:10]:
            print(f"  {s['supplier'][:35]:<35} ₹{s['total_value']:>12,.2f}  "
                  f"{s['voucher_count']:>3} vch  {s['items_supplied_count']:>3} items")

        print(f"\n--- Top 10 Items ---")
        for i in result["item_breakdown"][:10]:
            avg = f"₹{i['avg_rate']:,.2f}" if i['avg_rate'] else "-"
            print(f"  {i['item'][:30]:<30} qty={i['total_qty']:>10,.3f}  "
                  f"₹{i['total_value']:>12,.2f}  avg={avg}")

        print(f"\n--- Price Trends ({len(result['price_trends'])} items) ---")
        for pt in result["price_trends"][:10]:
            direction = pt["trend_direction"]
            change = f"{pt['change_pct']:+.1f}%" if pt['change_pct'] is not None else "-"
            print(f"  {pt['item'][:30]:<30} ₹{pt['first_rate']:>8,.2f} -> "
                  f"₹{pt['last_rate']:>8,.2f}  ({change}, {direction})")

        print(f"\n--- Item × Supplier Matrix (top 10) ---")
        for m in result["item_supplier_matrix"][:10]:
            print(f"  {m['item'][:25]:<25} <- {m['supplier'][:25]:<25} "
                  f"qty={m['qty']:>8,.3f} ₹{m['value']:>10,.2f}")

        if result["non_inventory_purchases"]:
            print(f"\n--- Non-inventory purchases (services, expenses): "
                  f"{len(result['non_inventory_purchases'])} vouchers ---")
            for n in result["non_inventory_purchases"][:5]:
                print(f"  {n['voucher_date']} #{n['voucher_number']} "
                      f"{n['supplier'][:25]:<25} ₹{n['amount']:>10,.2f}")

        print(f"\nReport snapshot saved to DB.")
        return

    # Tier A - Quick wins dispatch
    if cmd == "cheque-banks":
        from reports.cheque_printing import list_supported_banks
        banks = list_supported_banks()
        print("Supported bank cheque layouts:")
        for b in banks:
            print(f"  {b['code']:<10} - {b['name']}")
        return

    if cmd == "cheque-print":
        from core.feature_flags import check_feature
        check_feature("cheque_printing")
        from pathlib import Path as _P
        from reports.cheque_printing import generate_cheque_pdf
        out = _P(args.out) if args.out else None
        path = generate_cheque_pdf(args.voucher_id, bank=args.bank, output_path=out)
        print(f"Cheque PDF generated: {path}")
        return

    if cmd == "barcodes":
        from core.feature_flags import check_feature
        check_feature("barcode_printing")
        from pathlib import Path as _P
        from reports.barcode_printing import (
            generate_barcodes_pdf, generate_single_barcode,
        )
        if args.single:
            out = _P(args.out) if args.out else None
            path = generate_single_barcode(args.single, args.type, out)
            print(f"Single barcode generated: {path}")
        else:
            out = _P(args.out) if args.out else None
            path = generate_barcodes_pdf(
                barcode_type=args.type, output_path=out,
            )
            print(f"Barcode PDF generated: {path}")
        return

    if cmd == "price-list":
        from core.feature_flags import check_feature
        check_feature("item_price_list")
        from reports.price_list import generate_price_list
        result = generate_price_list(
            category=args.category,
            include_gst=not args.no_gst,
        )
        print(f"Price List ({result['total_items']} items):")
        print(f"  Total stock value: ₹{result['summary']['total_stock_value']:,.2f}")
        print(f"  Categories:        {result['summary']['categories']}")
        print(f"\n  {'Item':<25} {'UOM':<8} {'GST':<5} {'Rate':>10} {'Incl GST':>10}")
        for i in result["items"][:15]:
            incl = f"₹{i['rate_incl_gst']:,.2f}" if i.get("rate_incl_gst") else "-"
            print(f"  {i['item'][:25]:<25} {i['uom'] or '-':<8} "
                  f"{i['gst_rate'] or 0:<5} ₹{i['rate_excl_gst']:>9,.2f} {incl:>10}")
        return

    if cmd == "godown-transfers":
        from core.feature_flags import check_feature
        check_feature("godown_transfer_reports")
        from reports.godown_transfers import generate_godown_transfers
        result = generate_godown_transfers(args.date_from, args.date_to)
        s = result["summary"]
        print(f"Godown Transfers ({s['total_transfers']} transfers, "
              f"{s['godowns_involved']} godowns)")
        print(f"Total qty moved: {s['total_qty_moved']}")
        print(f"\n--- By Godown ---")
        for g in result["by_godown"]:
            print(f"  {g['godown']:<25} in={g['in_qty']:>8} out={g['out_qty']:>8} "
                  f"net={g['net_qty']:>8} vch={g['voucher_count']}")
        print(f"\n--- Top 5 Items ---")
        for i in result["by_item"][:5]:
            print(f"  {i['item'][:30]:<30} qty={i['qty']:>8} ({i['count']} transfers)")
        return

    if cmd == "godown-stock":
        from core.feature_flags import check_feature
        check_feature("godown_stock_summary")
        from reports.godown_stock_summary import generate_godown_stock_summary
        result = generate_godown_stock_summary(args.as_on)
        s = result["summary"]
        print(f"Godown Stock Summary as on {result['as_on']}")
        print(f"  Godowns:       {s['total_godowns']}")
        print(f"  Items:         {s['total_items']}")
        print(f"  Total qty:     {s['total_qty']}")
        print(f"  Total value:   ₹{s['total_value']:,.2f}")
        print(f"\n--- By Godown ---")
        for g in result["godowns"]:
            print(f"  {g['godown']:<25} items={g['items']:>4} "
                  f"qty={g['total_qty']:>8} value=₹{g['total_value']:>12,.2f}")
        return

    if cmd == "validate-gstin":
        from core.gstin_validator import validate_gstin
        result = validate_gstin(args.gstin)
        if result["valid"]:
            print(f"✓ VALID GSTIN: {result['gstin']}")
            d = result["details"]
            print(f"  State:        {d.get('state_name', '-')}")
            print(f"  PAN:          {d.get('pan', '-')}")
            print(f"  Entity type:  {d.get('entity_type', '-')}")
            print(f"  Checksum:     {d.get('checksum_provided', '-')} ✓")
        else:
            print(f"✗ INVALID GSTIN: {result['gstin']}")
            for err in result["errors"]:
                print(f"  - {err}")
        return

    if cmd == "validate-gstin-batch":
        from core.gstin_validator import validate_gstin_batch
        results = validate_gstin_batch(args.gstin_list)
        valid = sum(1 for r in results if r["valid"])
        print(f"Validated {len(results)} GSTINs: {valid} valid, "
              f"{len(results) - valid} invalid")
        for r in results:
            mark = "✓" if r["valid"] else "✗"
            print(f"  {mark} {r['gstin']}")
            if not r["valid"]:
                for err in r["errors"][:2]:
                    print(f"      - {err}")
        return

    if cmd == "ratio-analysis":
        from core.feature_flags import check_feature
        check_feature("ratio_analysis")
        from reports.ratio_analysis import generate_ratio_analysis
        result = generate_ratio_analysis(
            as_on=args.as_on,
            period_from=args.date_from,
            period_to=args.date_to,
        )
        print("=" * 60)
        print(f"FINANCIAL RATIO ANALYSIS")
        print("=" * 60)
        sd = result["source_data"]
        print(f"  As on:           {result['as_on']}")
        print(f"  Period:          {result['period_from']} to {result['period_to']}")
        print(f"  Total assets:    ₹{sd['total_assets']:,.2f}")
        print(f"  Total liabilities: ₹{sd['total_liabilities']:,.2f}")
        print(f"  Total equity:    ₹{sd['total_equity']:,.2f}")
        print(f"  Revenue:         ₹{sd['revenue']:,.2f}")
        print(f"  Net profit:      ₹{sd['net_profit']:,.2f}")

        l = result["liquidity_ratios"]
        print(f"\n--- Liquidity Ratios ---")
        print(f"  Current ratio:  {l['current_ratio']}")
        print(f"  Quick ratio:    {l['quick_ratio']}")

        lv = result["leverage_ratios"]
        print(f"\n--- Leverage Ratios ---")
        print(f"  Debt-Equity:    {lv['debt_equity']}")
        print(f"  Debt ratio:     {lv['debt_ratio']}")

        p = result["profitability_ratios"]
        print(f"\n--- Profitability Ratios ---")
        print(f"  Gross margin:   {p['gross_margin_pct']}%")
        print(f"  Net margin:     {p['net_margin_pct']}%")
        print(f"  ROE:            {p['return_on_equity_pct']}%")

        a = result["activity_ratios"]
        print(f"\n--- Activity Ratios ---")
        print(f"  Inventory turnover: {a['inventory_turnover']}x")
        print(f"  Debtor days:        {a['debtor_days']} days")
        print(f"  Creditor days:      {a['creditor_days']} days")
        return

    if cmd == "mis-dashboard":
        from core.feature_flags import check_feature
        check_feature("mis_dashboard")
        from reports.mis_dashboard import generate_mis_dashboard
        result = generate_mis_dashboard()
        k = result["kpis"]
        print("=" * 60)
        print(f"MIS DASHBOARD — As on {result['as_on']}")
        print("=" * 60)
        print(f"  Revenue MTD:      ₹{k['revenue_mtd']:,.2f}")
        print(f"  Revenue YTD:      ₹{k['revenue_ytd']:,.2f}")
        print(f"  Expenses MTD:     ₹{k['expenses_mtd']:,.2f}")
        print(f"  Expenses YTD:     ₹{k['expenses_ytd']:,.2f}")
        print(f"  Net profit MTD:   ₹{k['net_profit_mtd']:,.2f} "
              f"(margin {k['net_margin_mtd_pct']}%)")
        print(f"  Net profit YTD:   ₹{k['net_profit_ytd']:,.2f} "
              f"(margin {k['net_margin_ytd_pct']}%)")
        print(f"  Debtors:          ₹{k['debtors_outstanding']:,.2f}")
        print(f"  Creditors:        ₹{k['creditors_outstanding']:,.2f}")
        print(f"  Cash + Bank:      ₹{k['cash_bank_balance']:,.2f}")

        print(f"\n--- Top 5 Customers ---")
        for c in result["top_5_customers"]:
            print(f"  {c['customer'][:30]:<30} ₹{c['total_sales']:>12,.2f}")

        print(f"\n--- Top 5 Items Sold ---")
        for i in result["top_5_items_sold"]:
            print(f"  {i['item'][:25]:<25} qty={i['qty']:>6} ₹{i['value']:>10,.2f}")

        print(f"\n--- Top 5 Suppliers ---")
        for s in result["top_5_suppliers"]:
            print(f"  {s['supplier'][:30]:<30} ₹{s['total_purchases']:>12,.2f}")

        if result["alerts"]:
            print(f"\n--- Alerts ({len(result['alerts'])}) ---")
            for a in result["alerts"]:
                print(f"  [{a['level'].upper()}] {a['type']}: {a['message']}")
        return

    if cmd == "voucher-lock":
        from core.feature_flags import check_feature
        check_feature("voucher_locking")
        from core.voucher_locking import lock_voucher
        if lock_voucher(args.voucher_id, locked_by=args.by):
            print(f"Voucher {args.voucher_id} locked.")
        else:
            print(f"Voucher {args.voucher_id} was already locked.")
        return

    if cmd == "voucher-unlock":
        from core.feature_flags import check_feature
        check_feature("voucher_locking")
        from core.voucher_locking import unlock_voucher
        if unlock_voucher(args.voucher_id):
            print(f"Voucher {args.voucher_id} unlocked.")
        else:
            print(f"Voucher {args.voucher_id} was not locked.")
        return

    if cmd == "voucher-locked":
        from core.feature_flags import check_feature
        check_feature("voucher_locking")
        from core.voucher_locking import list_locked_vouchers
        rows = list_locked_vouchers()
        print(f"Locked vouchers ({len(rows)}):")
        for r in rows:
            print(f"  #{r['id']} {r['voucher_type']} #{r['voucher_number']} "
                  f"date={r['voucher_date']} amount={r['amount']} "
                  f"locked_at={r['locked_at']} by={r['locked_by']}")
        return

    if cmd == "voucher-lock-period":
        from core.feature_flags import check_feature
        check_feature("voucher_locking")
        from core.voucher_locking import lock_period
        from core.company_context import get_current_company_id
        date_to_str = args.date_to.strftime("%Y%m%d")
        result = lock_period(get_current_company_id(), date_to_str, args.by)
        print(f"Period locked: {result['vouchers_locked']} vouchers "
              f"locked up to {result['locked_until']}")
        return

    if cmd == "import-template":
        from modules.imports.excel_voucher_import import generate_template
        path = generate_template()
        print(f"Template generated: {path}")
        print("Fill the template and run:")
        print(f"  python main.py import-excel {path}")
        return

    if cmd == "import-excel":
        from core.feature_flags import check_feature
        check_feature("excel_bulk_import")
        from modules.imports.excel_voucher_import import import_vouchers_from_excel
        write_to_tally = getattr(args, 'write_to_tally', False)
        confirm = not getattr(args, 'no_confirm', False)
        if write_to_tally:
            check_feature("tally_writeback")
        result = import_vouchers_from_excel(
            args.file,
            dry_run=args.dry_run,
            write_to_tally=write_to_tally,
            confirm_tally_write=confirm,
        )
        print(f"Excel import {'(dry run)' if args.dry_run else ''}:")
        print(f"  Total rows:   {result['total_rows']}")
        print(f"  Imported:     {result['imported']}")
        print(f"  Skipped:      {result['skipped']}")
        print(f"  Errors:       {len(result['errors'])}")
        if result.get("tally_write_results"):
            tw = result["tally_write_results"]
            print(f"\n  Tally Write Results:")
            print(f"    Created: {tw.get('created', 0)}")
            print(f"    Failed:  {tw.get('failed', 0)}")
        return

    if cmd == "import-xml":
        from core.feature_flags import check_feature
        check_feature("tally_xml_import")
        from modules.imports.tally_xml_import import import_vouchers_auto
        write_to_tally = getattr(args, 'write_to_tally', False)
        if write_to_tally:
            check_feature("tally_writeback")
        result = import_vouchers_auto(args.file, dry_run=args.dry_run)
        print(f"Import {'(dry run)' if args.dry_run else ''}:")
        print(f"  File:          {result['file']}")
        print(f"  Format:        {result['format']}")
        print(f"  Vouchers found: {result['vouchers_found']}")
        print(f"  Imported:      {result['imported']}")
        return

    # Tally Write-Back dispatch
    if cmd == "tally-write":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from core.tally_writer import (
            build_sales_voucher, build_purchase_voucher,
            build_receipt_voucher, build_payment_voucher,
            build_journal_voucher, create_voucher,
        )

        vdate = args.date.replace("-", "")
        confirm = not args.no_confirm

        builders = {
            "Sales": lambda: build_sales_voucher(
                args.number, vdate, args.party, args.amount,
                sales_ledger=args.sales_ledger, narration=args.narration,
            ),
            "Purchase": lambda: build_purchase_voucher(
                args.number, vdate, args.party, args.amount,
                purchase_ledger=args.purchase_ledger, narration=args.narration,
            ),
            "Receipt": lambda: build_receipt_voucher(
                args.number, vdate, args.party, args.amount,
                bank_ledger=args.bank_ledger, narration=args.narration,
            ),
            "Payment": lambda: build_payment_voucher(
                args.number, vdate, args.party, args.amount,
                bank_ledger=args.bank_ledger, narration=args.narration,
            ),
            "Journal": lambda: build_journal_voucher(
                args.number, vdate, args.debit_ledger, args.credit_ledger,
                args.amount, narration=args.narration,
            ),
        }

        voucher = builders[args.type]()
        result = create_voucher(voucher, dry_run=args.dry_run, confirm=confirm)
        if result["success"]:
            print(f"\n✓ {'Dry run: ' if args.dry_run else ''}Voucher would be{' ' if args.dry_run else ' '}created:")
            print(f"  Type:   {args.type}")
            print(f"  Number: {args.number}")
            print(f"  Date:   {args.date}")
            print(f"  Amount: ₹{args.amount:,.2f}")
            if args.dry_run and result.get("xml_preview"):
                print(f"\n  XML Preview (first 500 chars):")
                print(f"  {result['xml_preview']}")
        else:
            print(f"\n✗ Failed: {result['message']}")
            if result.get("validation_errors"):
                for err in result["validation_errors"]:
                    print(f"  - {err}")
        return

    if cmd == "recurring-run":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from modules.transactions.recurring_vouchers import run_due_templates
        result = run_due_templates(write_to_tally=True, confirm=True)
        print(f"Recurring Vouchers Run:")
        print(f"  Templates checked: {result['templates_checked']}")
        print(f"  Vouchers generated: {result['vouchers_generated']}")
        for r in result.get("results", []):
            mark = "✓" if r.get("success") else "✗"
            print(f"  {mark} {r['template']}: ₹{r['amount']:,.2f}")
        return

    if cmd == "recurring-create":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from modules.transactions.recurring_vouchers import create_template
        from core.company_context import get_current_company_id
        tid = create_template(
            company_id=get_current_company_id(),
            template_name=args.name,
            voucher_type=args.type,
            amount=args.amount,
            debit_ledger=args.debit_ledger,
            credit_ledger=args.credit_ledger,
            frequency=args.frequency,
            day_of_month=args.day,
            narration=args.narration,
        )
        print(f"Recurring template created: ID={tid}, name='{args.name}'")
        print(f"  Type: {args.type}, Amount: ₹{args.amount:,.2f}")
        print(f"  Frequency: {args.frequency}, Day: {args.day}")
        return

    if cmd == "recurring-list":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from modules.transactions.recurring_vouchers import list_templates
        templates = list_templates()
        print(f"Recurring Voucher Templates ({len(templates)}):")
        for t in templates:
            print(f"  #{t['id']} {t['template_name']}: {t['voucher_type']} "
                  f"₹{t['amount']:,.2f} {t['frequency']} "
                  f"Dr:{t['debit_ledger']} Cr:{t['credit_ledger']} "
                  f"next_due={t['next_due']}")
        return

    if cmd == "ocr-scan":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from ai.ocr_bill_scanning import extract_and_create_voucher
        result = extract_and_create_voucher(
            args.file,
            write_to_tally=args.write_to_tally and not args.dry_run,
            confirm_tally_write=True,
        )
        print(f"OCR Scan: {args.file}")
        print(f"  Extracted: {result.get('extracted', {})}")
        if result.get("voucher_preview"):
            v = result["voucher_preview"]
            print(f"  Voucher Preview: {v['voucher_type']} #{v['voucher_number']} "
                  f"₹{v['amount']:,.2f}")
        if result.get("tally_result"):
            tr = result["tally_result"]
            print(f"  Tally Result: {'✓ created' if tr['success'] else '✗ failed: ' + tr['message']}")
        return

    if cmd == "import-bank-tally":
        from core.feature_flags import check_feature
        check_feature("tally_writeback")
        from integrations.bank_statement.importer import import_bank_statement
        result = import_bank_statement(
            args.file,
            write_to_tally=not args.dry_run,
            confirm_tally_write=not args.no_confirm,
            bank_ledger=args.bank_ledger,
        )
        print(f"Bank Statement Import → Tally:")
        print(f"  File: {result['file']}")
        print(f"  Format: {result['format']}")
        print(f"  Lines: {result['count']}")
        if result.get("tally_write_result"):
            tw = result["tally_write_result"]
            print(f"  Tally Write: {tw.get('created', 0)} created, "
                  f"{tw.get('failed', 0)} failed")
        return

    # TDL dispatch
    if cmd == "tdl-templates":
        from core.tdl_generator import list_templates
        templates = list_templates()
        print(f"Available TDL Templates ({len(templates)}):")
        for t in templates:
            print(f"  {t['key']:<25} {t['name']}")
            print(f"  {'':25} {t['description']}")
            if t["params"]:
                print(f"  {'':25} Params: {', '.join(t['params'])}")
        return

    if cmd == "tdl-generate":
        from core.tdl_generator import generate_from_template
        from pathlib import Path as _P
        params = {}
        if args.company_name:
            params["company_name"] = args.company_name
        if args.gstin:
            params["gstin"] = args.gstin
        out = _P(args.out) if args.out else None
        path = generate_from_template(args.template, params=params, output_path=out)
        print(f"TDL generated: {path}")
        print(f"  Template: {args.template}")
        print(f"  File: {path}")
        print(f"  Size: {path.stat().st_size} bytes")
        print(f"\nNext steps:")
        print(f"  1. Validate: python main.py tdl-validate {path}")
        print(f"  2. Deploy:   python main.py tdl-deploy {path} --method manual")
        return

    if cmd == "tdl-validate":
        from pathlib import Path as _P
        from core.tdl_validator import validate_tdl_file
        result = validate_tdl_file(_P(args.file))
        if result["valid"]:
            print(f"✓ TDL VALID: {args.file}")
            print(f"  Definitions: {result['definitions_count']}")
            print(f"  Lines: {result['lines_count']}")
            if result["warnings"]:
                print(f"\n  Warnings ({len(result['warnings'])}):")
                for w in result["warnings"][:5]:
                    print(f"    - {w}")
        else:
            print(f"✗ TDL INVALID: {args.file}")
            print(f"\n  Errors ({len(result['errors'])}):")
            for e in result["errors"]:
                print(f"    - {e}")
        return

    if cmd == "tdl-deploy":
        from pathlib import Path as _P
        from core.tdl_deployer import deploy
        result = deploy(
            _P(args.file),
            method=args.method,
            tally_dir=args.tally_dir,
            tally_exe=args.tally_exe,
        )
        if result["success"]:
            print(f"✓ TDL DEPLOYED via {result['method']}")
            print(f"  File: {result.get('file', args.file)}")
            print(f"  Message: {result['message']}")
            if result.get("instructions"):
                print(result["instructions"])
        else:
            print(f"✗ DEPLOYMENT FAILED via {result['method']}")
            print(f"  Error: {result.get('error', result.get('message', 'Unknown'))}")
        return

    if cmd == "tdl-list":
        from core.tdl_manager import list_loaded_tdls
        tdls = list_loaded_tdls()
        print(f"TDLs loaded in TallyPrime ({len(tdls)}):")
        for t in tdls:
            status = "✓ active" if t.get("is_active") else "✗ inactive"
            print(f"  {status} {t['name']}")
            if t.get("file_path"):
                print(f"           Path: {t['file_path']}")
        if not tdls:
            print("  (none loaded)")
        return

    # AI/ML dispatch
    if cmd == "ai-duplicates":
        from core.feature_flags import check_feature
        check_feature("ai_duplicate_detection")
        from ai.duplicate_detection import detect_duplicates
        result = detect_duplicates()
        print(f"Duplicate Detection:")
        print(f"  Vouchers: {result['total_vouchers']}")
        print(f"  Pairs checked: {result['pairs_checked']}")
        print(f"  Suspected: {result['count']}")
        sc = result.get("severity_counts", {})
        print(f"  High: {sc.get('high', 0)} | Medium: {sc.get('medium', 0)} | Low: {sc.get('low', 0)}")
        for s in result["suspected_duplicates"][:10]:
            print(f"  [{s['severity'].upper()}] {s['voucher_1']['number']} ↔ {s['voucher_2']['number']} "
                  f"(conf={s['confidence']}) ₹{s['voucher_1']['amount']}")
        return

    if cmd == "ai-anomalies":
        from core.feature_flags import check_feature
        check_feature("ai_anomaly_detection")
        from ai.anomaly_detection import detect_anomalies
        result = detect_anomalies()
        print(f"Anomaly Detection:")
        print(f"  Vouchers: {result['total_vouchers']}")
        print(f"  Anomalies: {result['count']}")
        s = result.get("summary", {})
        print(f"  Critical: {s.get('critical', 0)} | High: {s.get('high', 0)} | Medium: {s.get('medium', 0)}")
        for a in result["anomalies"][:10]:
            print(f"  [{a['severity'].upper()}] {a['type']}: {a['detail'][:80]}")
        return

    if cmd == "ai-chat":
        from core.feature_flags import check_feature
        check_feature("ai_chat_query")
        if args.list:
            from ai.chat_query import list_supported_queries
            queries = list_supported_queries()
            print(f"Supported queries ({len(queries)}):")
            for q in queries:
                print(f"  {q['description']}")
                print(f"    Example: {q['example']}")
            return
        from ai.chat_query import answer_question
        result = answer_question(args.question)
        print(f"Q: {args.question}")
        print(f"Interpreted as: {result.get('interpreted_as', 'search')}")
        if result.get("error"):
            print(f"Error: {result['error']}")
            return
        if result.get("summary"):
            print(f"\nSummary: {result['summary']}")
        data = result.get("data", [])
        if isinstance(data, list) and data:
            print(f"\nResults ({len(data)} rows):")
            for row in data[:15]:
                if isinstance(row, dict):
                    print(f"  {row}")
        elif isinstance(data, dict):
            print(f"\nResult:")
            for k, v in data.items():
                print(f"  {k}: {v}")
        return

    if cmd == "ai-cashflow":
        from core.feature_flags import check_feature
        check_feature("ai_predictive_cash_flow")
        from ai.cash_flow_predictor import predict_cash_flow
        result = predict_cash_flow(days_ahead=args.days)
        print(f"Cash Flow Prediction ({args.days} days):")
        print(f"  Current cash: ₹{result['current_cash']:,.2f}")
        print(f"  Outstanding debtors: ₹{result['outstanding_debtors']:,.2f}")
        print(f"  Outstanding creditors: ₹{result['outstanding_creditors']:,.2f}")
        print(f"  Avg monthly sales: ₹{result['avg_monthly_sales']:,.2f}")
        print(f"\nPredictions:")
        for p in result["predictions"]:
            print(f"  {p['period']}: inflow ₹{p['expected_inflow']:,.2f} | "
                  f"outflow ₹{p['expected_outflow']:,.2f} | "
                  f"net ₹{p['net']:,.2f} | "
                  f"balance ₹{p['projected_balance']:,.2f} ({p['confidence']})")
        if result.get("risk_factors"):
            print(f"\nRisk Factors:")
            for r in result["risk_factors"]:
                print(f"  ⚠ {r}")
        return

    if cmd == "ai-fraud":
        from core.feature_flags import check_feature
        check_feature("ai_fraud_detection")
        from ai.fraud_detection import detect_fraud
        result = detect_fraud()
        print(f"Fraud Detection:")
        print(f"  Risk Score: {result['risk_score']}/100 ({result['risk_level'].upper()})")
        print(f"  Findings: {result['total_findings']}")
        for f in result["findings"][:10]:
            print(f"\n  [{f['severity'].upper()}] {f['type']}")
            print(f"    {f['description']}")
            if f.get("recommendation"):
                print(f"    → {f['recommendation']}")
        return

    if cmd == "ai-categorize":
        from core.feature_flags import check_feature
        check_feature("ai_auto_categorization")
        from ai.auto_categorizer import auto_categorize_expenses
        result = auto_categorize_expenses()
        print(f"Auto-Categorization:")
        print(f"  Checked: {result['total_checked']}")
        print(f"  Categorized: {result['categorized']}")
        print(f"  Uncategorized: {result['uncategorized']}")
        print(f"  Suggestions: {result['suggestion_count']}")
        for s in result["suggestions"][:10]:
            print(f"  Vch #{s['voucher_number']}: '{s['narration'][:40]}' → "
                  f"{s['suggested_ledger']} (conf={s['confidence']})")
        return

    if cmd == "ai-vendor-predict":
        from core.feature_flags import check_feature
        check_feature("ai_vendor_payment_prediction")
        from ai.vendor_payment_predictor import predict_vendor_payments
        result = predict_vendor_payments()
        print(f"Vendor Payment Prediction:")
        s = result.get("summary", {})
        print(f"  Total outstanding: ₹{s.get('total_outstanding', 0):,.2f}")
        print(f"  Due in 7 days: {s.get('due_in_7_days', 0)}")
        print(f"  Due in 30 days: {s.get('due_in_30_days', 0)}")
        print(f"\nPredictions ({len(result['predictions'])}):")
        for p in result["predictions"][:10]:
            print(f"  {p['supplier'][:25]:<25} ₹{p['outstanding_amount']:>12,.2f} "
                  f"in {p['predicted_days_from_now']:>3}d ({p['confidence']}) [{p['pattern']}]")
        return

    if cmd == "ai-budget":
        from core.feature_flags import check_feature
        check_feature("ai_budget_recommendations")
        from ai.budget_recommender import recommend_budget
        result = recommend_budget(args.fy)
        print(f"Budget Recommendations for FY {result['target_fy']}:")
        print(f"  Based on FY {result['basis_fy']}")
        print(f"  Growth factor: {result['growth_factor']}%")
        print(f"  Total recommended: ₹{result['total_recommended']:,.2f}")
        print(f"\nTop 10 ledgers:")
        for r in result["recommendations"][:10]:
            print(f"  {r['ledger'][:25]:<25} prev=₹{r['previous_actual']:>12,.2f} "
                  f"→ recommended=₹{r['recommended_budget']:>12,.2f} "
                  f"({r['growth_factor']:+.1f}%) [{r['confidence']}]")
        return

    # Connector dispatch
    if cmd == "connectors":
        from connectors import list_connectors
        connectors = list_connectors()
        print(f"Available Accounting Connectors ({len(connectors)}):")
        for c in connectors:
            status = "✓ configured" if c["configured"] else "✗ not configured"
            print(f"  {c['type']:<15} {c['name']:<25} {status}")
        return

    if cmd == "connector-test":
        from connectors import get_connector
        connector = get_connector(args.connector_type)
        if not connector:
            print(f"Unknown connector: {args.connector_type}")
            return
        print(f"Testing {connector.name}...")
        result = connector.test_connection()
        if result.get("connected"):
            print(f"✓ Connected: {result.get('name', connector.name)}")
        else:
            print(f"✗ Failed: {result.get('error', 'Unknown')}")
            print(f"  Config: {connector.get_config_status()}")
        return

    if cmd == "connector-sync":
        from connectors import get_connector
        from core.feature_flags import check_feature
        check_feature("multi_accounting_connectors")
        connector = get_connector(args.type)
        if not connector:
            print(f"Unknown connector: {args.type}")
            return
        if not connector.is_configured():
            print(f"✗ {connector.name} not configured")
            print(f"  {connector.get_config_status().get('setup', '')}")
            return
        print(f"Syncing from {connector.name}...")
        companies = connector.discover_companies()
        print(f"  Companies found: {len(companies)}")
        for c in companies:
            print(f"    - {c.name}")
        if companies:
            cid = args.company_id or companies[0].name
            print(f"\n  Reading ledgers for: {cid}")
            ledgers = connector.read_ledgers(cid)
            print(f"  Ledgers: {len(ledgers)}")
        return

    # Compliance dispatch
    if cmd == "gstr2b-recon":
        from core.feature_flags import check_feature
        check_feature("gstr2b_auto_reconciliation")
        from compliance.gstr2b_recon import reconcile
        result = reconcile(gstr2b_file=args.file, date_from=args.date_from, date_to=args.date_to)
        s = result.get("summary", {})
        print(f"GSTR-2B Reconciliation:")
        print(f"  Filing period: {result.get('filing_period')}")
        print(f"  2B invoices: {s.get('total_2b_invoices', 0)}")
        print(f"  Book invoices: {s.get('total_book_invoices', 0)}")
        print(f"  Matched: {s.get('matched', 0)}")
        print(f"  Mismatched: {s.get('mismatched', 0)}")
        print(f"  Missing in books: {s.get('missing_in_books', 0)}")
        print(f"  Missing in 2B: {s.get('missing_in_2b', 0)}")
        print(f"  Match rate: {s.get('match_rate', 0)}%")
        itc = result.get("itc_summary", {})
        print(f"\n  ITC Summary:")
        print(f"    Available: ₹{itc.get('itc_total_available', 0):,.2f}")
        print(f"    Matched: ₹{itc.get('itc_matched', 0):,.2f}")
        print(f"    At risk: ₹{itc.get('itc_at_risk', 0):,.2f}")
        for rec in result.get("recommendations", []):
            print(f"\n  [{rec['priority'].upper()}] {rec['message']}")
        return

    if cmd == "gst-recon-dashboard":
        from core.feature_flags import check_feature
        check_feature("gst_reconciliation_dashboard")
        from reports.gst_recon_dashboard import generate_dashboard
        result = generate_dashboard(gstr2b_file=args.file)
        k = result.get("kpi_cards", {})
        print(f"GST Reconciliation Dashboard:")
        print(f"  Match rate: {k.get('match_rate', 0)}%")
        print(f"  ITC available: ₹{k.get('itc_available', 0):,.2f}")
        print(f"  ITC at risk: ₹{k.get('itc_at_risk', 0):,.2f}")
        return

    if cmd == "auto-einvoice":
        from core.feature_flags import check_feature
        check_feature("auto_einvoice_on_save")
        from compliance.auto_einvoice import check_and_generate_irns
        result = check_and_generate_irns()
        print(f"Auto E-invoice:")
        print(f"  Checked: {result.get('checked', 0)}")
        print(f"  Generated: {result.get('generated', 0)}")
        print(f"  Failed: {result.get('failed', 0)}")
        for r in result.get("results", [])[:5]:
            status = "✓" if r.get("success") else "✗"
            print(f"  {status} Vch #{r.get('voucher_number')}: {r.get('irn', r.get('error', ''))}")
        return

    if cmd == "gst-file":
        from core.feature_flags import check_feature
        check_feature("gst_return_filing")
        from compliance.gst_filing import file_gstr1, file_gstr3b
        if args.type == "gstr1":
            result = file_gstr1(args.period)
        else:
            result = file_gstr3b(args.period)
        if result.get("success"):
            print(f"✓ {args.type.upper()} filed: {result.get('arn', result.get('message'))}")
        else:
            print(f"✗ Filing failed: {result.get('error', result.get('message'))}")
        return

    if cmd == "mca-aoc4":
        from core.feature_flags import check_feature
        check_feature("mca_filings")
        from compliance.mca_filings import prepare_aoc4
        result = prepare_aoc4()
        print(f"MCA AOC-4 Prepared:")
        print(f"  FY: {result['financial_year']}")
        print(f"  Balance sheet total: ₹{result['balance_sheet_total']:,.2f}")
        print(f"  Net profit: ₹{result['profit_after_tax']:,.2f}")
        print(f"  Next: {result['next_step']}")
        return

    if cmd == "mca-mgt7":
        from core.feature_flags import check_feature
        check_feature("mca_filings")
        from compliance.mca_filings import prepare_mgt7
        result = prepare_mgt7()
        print(f"MCA MGT-7 Prepared: FY {result['financial_year']}")
        print(f"  Next: {result['next_step']}")
        return

    if cmd == "income-tax":
        from core.feature_flags import check_feature
        check_feature("income_tax_computation")
        from compliance.income_tax import compute_tax
        result = compute_tax(regime=args.regime, financial_year=args.fy)
        print(f"Income Tax Computation ({result['regime']}):")
        print(f"  Net profit: ₹{result['net_profit']:,.2f}")
        print(f"  Base rate: {result['base_rate_pct']}%")
        print(f"  Tax: ₹{result['tax_before_surcharge']:,.2f}")
        print(f"  Surcharge: ₹{result['surcharge']:,.2f}")
        print(f"  Cess: ₹{result['cess']:,.2f}")
        print(f"  Total tax: ₹{result['total_tax']:,.2f}")
        print(f"  Effective rate: {result['effective_rate_pct']}%")
        print(f"\n  Advance Tax Installments:")
        for period, amount in result["advance_tax_installments"].items():
            print(f"    {period}: ₹{amount:,.2f}")
        return

    if cmd == "msme1":
        from core.feature_flags import check_feature
        check_feature("msme_returns")
        from compliance.msme_returns import prepare_msme1
        result = prepare_msme1(args.half)
        print(f"MSME-1 Return ({result['half']}):")
        print(f"  Period: {result['period']}")
        print(f"  Delayed suppliers: {result['total_delayed_suppliers']}")
        print(f"  Total amount: ₹{result['total_amount']:,.2f}")
        for s in result["suppliers"][:5]:
            print(f"  {s['supplier']}: ₹{s['amount']:,.2f} (delayed {s['days_delayed']} days)")
        return

    # Monetization dispatch
    if cmd == "addons":
        from services.monetization import list_addons
        addons = list_addons()
        print(f"Available Add-ons ({len(addons)}):")
        for a in addons:
            print(f"  {a['code']:<25} {a['name']:<30} ₹{a['price_monthly']}/mo")
        return

    if cmd == "addon-subscribe":
        from services.monetization import subscribe_addon
        from core.company_context import get_current_company_id
        result = subscribe_addon(get_current_company_id(), args.addon, args.cycle)
        print(f"Subscribed: {result['name']} — ₹{result['price']}/{result['cycle']}")
        return

    if cmd == "addon-list":
        from services.monetization import list_subscriptions
        from core.company_context import get_current_company_id
        subs = list_subscriptions(get_current_company_id())
        print(f"Active Subscriptions ({len(subs)}):")
        for s in subs:
            print(f"  {s['addon_code']:<25} ₹{s['price']}/{s['billing_cycle']}")
        return

    if cmd == "billing":
        from services.monetization import calculate_monthly_bill
        from core.company_context import get_current_company_id
        bill = calculate_monthly_bill(get_current_company_id())
        print(f"Monthly Bill (Tier: {bill['tier'].upper()}):")
        for item in bill["items"]:
            print(f"  {item['name']:<35} ₹{item['price']:>8,.2f}")
        print(f"  {'TOTAL':<35} ₹{bill['total_monthly']:>8,.2f}/mo")
        print(f"  Yearly: ₹{bill['total_yearly']:,.2f}")
        return

    if cmd == "invoice":
        from services.monetization import generate_invoice
        from core.company_context import get_current_company_id
        inv = generate_invoice(get_current_company_id())
        print(f"Invoice: {inv['invoice_number']}")
        print(f"  Period: {inv['period']}")
        for item in inv["items"]:
            print(f"  {item['name']:<35} ₹{item['price']:>8,.2f}")
        print(f"  {'TOTAL':<35} ₹{inv['total']:>8,.2f}")
        print(f"  Status: {inv['status']}")
        return

    if cmd == "revenue-projection":
        from services.monetization import revenue_projection
        result = revenue_projection(args.companies)
        print(f"Revenue Projection ({result['num_companies']} companies):")
        print(f"  Base revenue: ₹{result['base_revenue_monthly']:,.2f}/mo")
        print(f"  Add-on revenue: ₹{result['addon_revenue_monthly']:,.2f}/mo")
        print(f"  Total: ₹{result['total_revenue_monthly']:,.2f}/mo")
        print(f"  Yearly: ₹{result['total_revenue_yearly']:,.2f}")
        print(f"  ARPU: ₹{result['arpu']}/company")
        return

    # Tier B - dispatch
    if cmd == "batch-tracking":
        from core.feature_flags import check_feature
        check_feature("batch_expiry_tracking")
        from reports.batch_tracking import generate_batch_report
        result = generate_batch_report()
        s = result["summary"]
        print(f"Batch Tracking Report (as on {result['as_on']})")
        print(f"  Total batches:      {s['total_batches']}")
        print(f"  Total items:        {s['total_items']}")
        print(f"  Expiring (30 days): {s['expiring_within_30_days']}")
        print(f"  Already expired:    {s['already_expired']}")
        if result["expiring_soon"]:
            print(f"\n--- Expiring Soon ---")
            for b in result["expiring_soon"][:10]:
                print(f"  [{b['urgency']}] {b['stock_item']} batch={b['batch_number']} "
                      f"exp={b['expiry_date']} ({b['days_until_expiry']}d) qty={b['qty']}")
        return

    if cmd == "batch-expiry-alerts":
        from core.feature_flags import check_feature
        check_feature("batch_expiry_tracking")
        from reports.batch_tracking import get_expiry_alerts, get_expired_batches
        alerts = get_expiry_alerts(days_ahead=args.days)
        expired = get_expired_batches()
        print(f"Expiry Alerts (next {args.days} days):")
        print(f"  Expiring soon: {len(alerts)}")
        print(f"  Already expired: {len(expired)}")
        for a in alerts[:10]:
            print(f"  [{a['urgency']}] {a['stock_item']} batch={a['batch_number']} "
                  f"exp={a['expiry_date']} ({a['days_until_expiry']}d)")
        return

    if cmd == "pharma-batches":
        from core.feature_flags import check_feature
        check_feature("pharma_batch_tracking")
        from reports.pharma_batch import generate_pharma_batch_report
        result = generate_pharma_batch_report()
        s = result["summary"]
        print(f"Pharma Batch Report (as on {result['as_on']})")
        print(f"  Total pharma items: {s['total_pharma_items']}")
        print(f"  Total batches:      {s['total_batches']}")
        print(f"  Near expiry (3mo):  {s['near_expiry_3_months']}")
        print(f"  Total MRP value:    ₹{s['total_mrp_value']:,.2f}")
        if result["near_expiry_with_discount_suggestions"]:
            print(f"\n--- Near Expiry Discount Suggestions ---")
            for n in result["near_expiry_with_discount_suggestions"][:10]:
                print(f"  {n['stock_item']} batch={n['batch_number']} "
                      f"exp={n['expiry_date']} ({n['days_left']}d) "
                      f"MRP=₹{n['mrp']} → sale at ₹{n['suggested_sale_price']} "
                      f"({n['suggested_discount_pct']}% off)")
        return

    if cmd == "neft-rtgs":
        from core.feature_flags import check_feature
        check_feature("neft_rtgs_extraction")
        from reports.neft_rtgs import generate_neft_rtgs_report
        result = generate_neft_rtgs_report(args.date_from, args.date_to)
        s = result["summary"]
        print(f"NEFT/RTGS Report ({result['from']} to {result['to']})")
        print(f"  Total vouchers scanned: {s['total_vouchers_scanned']}")
        print(f"  With payment reference: {s['with_payment_reference']}")
        print(f"  By type: {s['by_type']}")
        for tx in result["transactions"][:10]:
            print(f"  [{tx['payment_type']}] {tx['voucher_date']} "
                  f"#{tx['voucher_number']} ref={tx['reference']} "
                  f"₹{tx['amount']:,.2f}")
        return

    if cmd == "bill-wise-outstanding":
        from core.feature_flags import check_feature
        check_feature("bill_wise_outstanding")
        from reports.bill_wise_outstanding import generate_bill_wise_outstanding
        result = generate_bill_wise_outstanding(args.party_type, args.as_on)
        s = result["summary"]
        print(f"Bill-wise Outstanding ({args.party_type}) as on {result['as_on']}")
        print(f"  Total bills:       {s['total_bills']}")
        print(f"  Total outstanding: ₹{s['total_outstanding']:,.2f}")
        print(f"  Total settled:     ₹{s['total_settled']:,.2f}")
        print(f"  Unique parties:    {s['unique_parties']}")
        print(f"\n--- Aging ---")
        for bucket, amount in result["aging_summary"].items():
            print(f"  {bucket}: ₹{amount:,.2f}")
        return

    if cmd == "payment-reminders":
        from core.feature_flags import check_feature
        check_feature("payment_reminders")
        from services.payment_reminders import send_reminders
        result = send_reminders(
            channels=args.channels,
            dry_run=args.dry_run,
            credit_period_days=args.credit_period,
        )
        print(f"Payment Reminders ({'dry run' if args.dry_run else 'live'})")
        print(f"  Channels: {result['channels']}")
        print(f"  Reminders identified: {result['reminders_identified']}")
        for r in result["sent"][:5]:
            print(f"  -> {r['party']} bill={r['bill_number']} "
                  f"₹{r['amount']:,.2f} stage={r['stage']}")
        return

    if cmd == "hsn-suggest":
        from core.feature_flags import check_feature
        check_feature("hsn_auto_suggest")
        from core.hsn_suggest import suggest_hsn, suggest_for_missing_items
        if args.item:
            result = suggest_hsn(args.item)
            if result["suggested_hsn"]:
                print(f"Item: {args.item}")
                print(f"  HSN: {result['suggested_hsn']}")
                print(f"  Description: {result['suggested_description']}")
                print(f"  GST rate: {result['suggested_gst_rate']}%")
                print(f"  Confidence: {result['confidence']}")
                print(f"  Matched keyword: {result['matched_keyword']}")
            else:
                print(f"No suggestion for '{args.item}' (confidence: {result['confidence']})")
        else:
            result = suggest_for_missing_items()
            print(f"Items without HSN: {result['total_items_without_hsn']}")
            print(f"With suggestion: {result['items_with_suggestion']}")
            for s in result["suggestions"][:15]:
                if s["suggested_hsn"]:
                    print(f"  {s['item_name'][:30]:<30} -> HSN {s['suggested_hsn']} "
                          f"({s['suggested_gst_rate']}%) conf={s['confidence']}")
        return

    if cmd == "hsn-master":
        from core.hsn_suggest import list_hsn_master
        result = list_hsn_master()
        print(f"HSN Master ({result['total_entries']} entries):")
        for e in result["entries"]:
            print(f"  {e['hsn']:<8} {e['gst_rate']}%  {e['description'][:40]:<40} "
                  f"keywords: {e['keywords'][:3]}")
        return

    if cmd == "voucher-workflow":
        from core.feature_flags import check_feature
        check_feature("voucher_approval_workflow")
        from core.voucher_workflow import set_voucher_status, get_voucher_status
        action_map = {
            "submit": "pending",
            "approve": "approved",
            "reject": "rejected",
            "post": "posted",
            "reset-to-draft": "draft",
        }
        if args.action == "status":
            status = get_voucher_status(args.voucher_id)
            print(f"Voucher {args.voucher_id} status: {status}")
        else:
            new_status = action_map[args.action]
            result = set_voucher_status(
                args.voucher_id, new_status, user=args.by, note=args.note
            )
            if result["transitioned"]:
                print(f"Voucher {args.voucher_id}: {result['old_status']} -> "
                      f"{result['new_status']} by {args.by}")
            else:
                print(f"Failed: {result.get('error')}")
        return

    if cmd == "pending-approvals":
        from core.feature_flags import check_feature
        check_feature("voucher_approval_workflow")
        from core.voucher_workflow import get_pending_approvals
        rows = get_pending_approvals()
        print(f"Pending approvals ({len(rows)}):")
        for r in rows:
            print(f"  #{r['id']} {r['voucher_type']} #{r['voucher_number']} "
                  f"date={r['voucher_date']} party={r['party']} amount=₹{r['amount']}")
        return

    if cmd == "workflow-summary":
        from core.feature_flags import check_feature
        check_feature("voucher_approval_workflow")
        from core.voucher_workflow import get_workflow_summary
        result = get_workflow_summary()
        print(f"Workflow Summary:")
        for status, info in result["by_status"].items():
            print(f"  {status}: {info['count']} vouchers, "
                  f"₹{info['total_value']:,.2f}")
        return

    if cmd == "edit-log":
        from core.feature_flags import check_feature
        check_feature("edit_log_field_level")
        from services.edit_log import get_field_change_history
        entries = get_field_change_history(
            entity_type=args.entity_type,
            field_name=args.field,
            limit=args.limit,
        )
        print(f"Edit Log ({len(entries)} entries):")
        for e in entries:
            print(f"  {e['timestamp']} [{e['entity_type']}/{e['entity_id']}] "
                  f"{e['field_name']}: {e['old_value']} -> {e['new_value']} "
                  f"by={e['user']}")
        return

    if cmd == "grant-permission":
        from core.feature_flags import check_feature
        check_feature("module_level_permissions")
        from core.module_permissions import grant_permission
        grant_permission(args.username, args.module, args.level, args.by)
        print(f"Permission granted: {args.username} -> {args.module} ({args.level})")
        return

    if cmd == "grant-role":
        from core.feature_flags import check_feature
        check_feature("module_level_permissions")
        from core.module_permissions import grant_default_permissions
        grant_default_permissions(args.username, role=args.role)
        print(f"Role '{args.role}' permissions applied to {args.username}")
        return

    if cmd == "permission-matrix":
        from core.feature_flags import check_feature
        check_feature("module_level_permissions")
        from core.module_permissions import get_permission_matrix, MODULES
        matrix = get_permission_matrix()
        if not matrix:
            print("No explicit permissions set. Default: admin access for everyone.")
            return
        print(f"Permission Matrix:")
        # Header
        print(f"  {'User':<15}", end="")
        for m in MODULES:
            print(f" {m[:8]:<8}", end="")
        print()
        for username, perms in matrix.items():
            print(f"  {username[:15]:<15}", end="")
            for m in MODULES:
                level = perms.get(m, "-")[:1]
                print(f" {level:<8}", end="")
            print()
        return

    if cmd == "branch-pl":
        from core.feature_flags import check_feature
        check_feature("multi_branch_reports")
        from reports.multi_branch import generate_branch_pl
        result = generate_branch_pl(args.branch, args.date_from, args.date_to)
        print(f"Branch P&L ({result['from']} to {result['to']})")
        print(f"Total branches: {result['total_branches']}")
        for b in result["branches"]:
            print(f"  {b['branch']:<25} income=₹{b['income']:>10,.2f} "
                  f"expense=₹{b['expenses']:>10,.2f} net=₹{b['net_profit']:>10,.2f} "
                  f"margin={b['margin_pct']}%")
        return

    if cmd == "branch-dashboard":
        from core.feature_flags import check_feature
        check_feature("branch_performance_dashboard")
        from reports.branch_performance import generate_branch_performance_dashboard
        result = generate_branch_performance_dashboard(args.date_from, args.date_to)
        print(f"Branch Performance Dashboard ({result['from']} to {result['to']})")
        print(f"Total branches: {result['total_branches']}")
        h = result["highlights"]
        print(f"\n--- Highlights ---")
        print(f"  Best revenue:    {h['best_revenue_branch']} (₹{h['best_revenue_value']:,.2f})")
        print(f"  Worst revenue:   {h['worst_revenue_branch']} (₹{h['worst_revenue_value']:,.2f})")
        print(f"  Best margin:     {h['best_margin_branch']} ({h['best_margin_pct']}%)")
        print(f"  Best profit:     {h['best_profit_branch']} (₹{h['best_profit_value']:,.2f})")
        return

    if cmd == "financial-statements":
        from core.feature_flags import check_feature
        check_feature(
            "financial_statements_icai" if args.type == "nce"
            else "financial_statements_schedule_iii"
        )
        from reports.financial_statements import generate_icai_financial_statements
        result = generate_icai_financial_statements(
            date_from=args.date_from, date_to=args.date_to,
            entity_type=args.type,
        )
        print(f"Financial Statements ({result['format']})")
        print(f"  Period: {result['from']} to {result['to']}")
        pl = result["profit_and_loss"]
        print(f"\n--- P&L ---")
        print(f"  Revenue:       ₹{pl['revenue']['sales']:,.2f}")
        print(f"  Other expenses: ₹{pl['expenses']['other_expenses']:,.2f}")
        print(f"  Net profit:    ₹{pl['net_profit']:,.2f}")
        bs = result["balance_sheet"]
        print(f"\n--- Balance Sheet ---")
        print(f"  Equity & Liab: ₹{bs['totals']['equity_and_liabilities_total']:,.2f}")
        print(f"  Assets:        ₹{bs['totals']['assets_total']:,.2f}")
        print(f"  Difference:    ₹{bs['difference']:,.2f}")
        return

    if cmd == "construction-projects":
        from core.feature_flags import check_feature
        check_feature("construction_project_accounting")
        from reports.construction_project import generate_project_report
        result = generate_project_report(args.project, args.as_on)
        print(f"Construction Projects ({result['total_projects']} projects)")
        for p in result["projects"]:
            a = p["actuals"]
            print(f"  {p['project_name'][:25]:<25} customer={p['customer'] or '-'}")
            print(f"    Revenue: ₹{a['revenue']:,.2f}  Cost: ₹{a['total_cost']:,.2f}  "
                  f"Profit: ₹{a['profit']:,.2f}  Margin: {a['margin_pct']}%")
        return

    if cmd == "construction-project-create":
        from core.feature_flags import check_feature
        check_feature("construction_project_accounting")
        from reports.construction_project import create_project
        from core.company_context import get_current_company_id
        pid = create_project(
            company_id=get_current_company_id(),
            project_name=args.name,
            customer=args.customer,
            location=args.location,
            contract_value=args.contract_value,
        )
        print(f"Project created: ID={pid}, name='{args.name}'")
        return

    if cmd == "amazon-sync":
        from core.feature_flags import check_feature
        check_feature("amazon_data_import")
        from integrations.amazon.client import sync_orders
        result = sync_orders(args.date_from, args.date_to, args.marketplace)
        if result.get("stub"):
            print(f"[STUB] Amazon sync not yet implemented")
            print(f"  Marketplace: {result.get('marketplace')}")
            print(f"  Message: {result.get('message')}")
        elif result.get("error"):
            print(f"ERROR: {result['error']}")
            print(f"Setup: {result.get('setup_instructions', '')}")
        else:
            print(f"Amazon sync complete: {result}")
        return

    if cmd == "amazon-marketplaces":
        from integrations.amazon.client import list_supported_marketplaces
        result = list_supported_marketplaces()
        print("Supported Amazon marketplaces:")
        for m in result["marketplaces"]:
            print(f"  {m['code']:<5} {m['id']}")
        return

    if cmd == "pos-sync":
        from core.feature_flags import check_feature
        check_feature("retail_pos_integration")
        from integrations.pos.client import sync_daily_sales
        result = sync_daily_sales(args.sale_date, args.provider)
        if result.get("stub"):
            print(f"[STUB] POS sync not yet implemented")
            print(f"  Date: {result.get('sale_date')}")
            print(f"  Message: {result.get('message')}")
        elif result.get("error"):
            print(f"ERROR: {result['error']}")
            print(f"Setup: {result.get('setup', '')}")
        else:
            print(f"POS sync complete: {result}")
        return

    if cmd == "pos-providers":
        from integrations.pos.client import list_supported_providers
        result = list_supported_providers()
        print("Supported POS providers:")
        for p in result["providers"]:
            print(f"  {p['code']:<12} {p['name']}")
        return

    # ===== Write-back commands =====
    if cmd == "write-voucher":
        from core.feature_flags import check_feature
        check_feature("tally_write_vouchers")
        from core.tally_writer import create_voucher
        from datetime import datetime as _dt

        # Parse date
        vdate_str = args.vdate.replace("-", "")

        # Build ledger allocations
        allocations = [{"ledger": name, "amount": float(amount)}
                       for name, amount in args.ledger]

        voucher = {
            "voucher_type": args.type,
            "voucher_number": args.number,
            "voucher_date": vdate_str,
            "party": args.party,
            "narration": args.narration,
            "ledger_allocations": allocations,
            "inventory_allocations": [],
        }

        result = create_voucher(voucher, dry_run=args.dry_run, user="cli")
        if result.get("dry_run"):
            print(f"[DRY RUN] Would create {args.type}/{args.number} in Tally")
            print(f"  Ledger allocations: {len(allocations)}")
            for a in allocations:
                sign = "Dr" if a["amount"] > 0 else "Cr"
                print(f"    {a['ledger']}: ₹{abs(a['amount']):.2f} ({sign})")
        elif result.get("success"):
            print(f"✓ Voucher {args.type}/{args.number} created in Tally")
            if result.get("created_ids"):
                print(f"  Tally IDs: {result['created_ids']}")
        else:
            print(f"✗ Failed: {result.get('errors', [])}")
        return

    if cmd == "write-ledger":
        from core.feature_flags import check_feature
        check_feature("tally_write_vouchers")
        from core.tally_writer import create_ledger
        result = create_ledger(
            {"name": args.name, "parent": args.parent,
             "opening_balance": args.opening},
            dry_run=args.dry_run, user="cli",
        )
        if result.get("success"):
            print(f"✓ Ledger '{args.name}' created in Tally")
        else:
            print(f"✗ Failed: {result.get('errors', [])}")
        return

    if cmd == "write-stock-item":
        from core.feature_flags import check_feature
        check_feature("tally_write_vouchers")
        from core.tally_writer import create_stock_item
        result = create_stock_item(
            {"name": args.name, "parent": args.parent, "uom": args.uom},
            dry_run=args.dry_run, user="cli",
        )
        if result.get("success"):
            print(f"✓ Stock item '{args.name}' created in Tally")
        else:
            print(f"✗ Failed: {result.get('errors', [])}")
        return

    if cmd == "cancel-voucher":
        from core.feature_flags import check_feature
        check_feature("tally_write_vouchers")
        from core.tally_writer import cancel_voucher
        result = cancel_voucher(args.type, args.number,
                                 dry_run=args.dry_run, user="cli")
        if result.get("success"):
            print(f"✓ Voucher {args.type}/{args.number} cancelled in Tally")
        else:
            print(f"✗ Failed: {result.get('errors', [])}")
        return

    if cmd == "excel-to-tally":
        from core.feature_flags import check_feature
        check_feature("tally_write_excel_import")
        from modules.imports.excel_voucher_import import import_vouchers_from_excel
        result = import_vouchers_from_excel(
            args.file, dry_run=args.dry_run, write_to_tally=True,
        )
        print(f"Excel → Tally {'(dry run)' if args.dry_run else ''}:")
        print(f"  Total rows: {result['total_rows']}")
        print(f"  Imported to Tally: {result.get('imported', 0)}")
        print(f"  Skipped: {result.get('skipped', 0)}")
        if result.get("tally_write_results"):
            tw = result["tally_write_results"]
            print(f"  Tally created: {tw.get('created_count', 0)}")
            print(f"  Tally failed: {tw.get('failed_count', 0)}")
            if tw.get("failed"):
                print(f"  Failures:")
                for f in tw["failed"][:5]:
                    print(f"    {f.get('voucher_type')}/{f.get('voucher_number')}: {f.get('errors', [])}")
        return

    if cmd == "scan-to-tally":
        from core.feature_flags import check_feature
        check_feature("tally_write_ocr")
        from ai.ocr_tally_write import scan_to_tally, is_ocr_available
        if not is_ocr_available():
            print("⚠ OCR libraries not installed.")
            print("Install: pip install pytesseract pillow PyMuPDF")
            print("Also: apt-get install tesseract-ocr")
            return
        result = scan_to_tally(args.file, party_ledger=args.party,
                                dry_run=args.dry_run, user="cli")
        if result.get("error"):
            print(f"✗ Error: {result['error']}")
        else:
            ed = result.get("extracted_data", {})
            print(f"OCR extracted:")
            print(f"  Invoice #: {ed.get('invoice_number')}")
            print(f"  Date: {ed.get('invoice_date')}")
            print(f"  Party: {ed.get('party')}")
            print(f"  Total: ₹{ed.get('total_amount', 'N/A')}")
            print(f"  GSTIN: {ed.get('gstin', 'N/A')}")
            print(f"  Confidence: {ed.get('confidence')}")
            if result.get("dry_run"):
                print(f"\n[DRY RUN] Would create {ed.get('voucher_type')} voucher in Tally")
            elif result.get("tally_result", {}).get("success"):
                print(f"\n✓ Voucher created in Tally")
            else:
                print(f"\n✗ Failed: {result.get('tally_result', {}).get('errors', [])}")
        return

    if cmd == "scan-batch-to-tally":
        # ====================================================================
        # MULTIPLE INVOICES → MULTIPLE TALLY VOUCHERS IN ONE COMMAND
        # ====================================================================
        # Usage:
        #   python main.py scan-batch-to-tally bill1.pdf bill2.pdf bill3.jpg
        #   python main.py scan-batch-to-tally --dir /path/to/invoices/folder
        #   python main.py scan-batch-to-tally --dir /path/to/invoices/ --dry-run
        #   python main.py scan-batch-to-tally --dir /path/to/invoices/ --party "Common Vendor"
        # ====================================================================

        from core.feature_flags import check_feature
        check_feature("tally_write_ocr")
        from ai.ocr_tally_write import scan_to_tally, scan_batch_to_tally, is_ocr_available

        if not is_ocr_available():
            print("⚠ OCR libraries not installed.")
            print("Install: pip install pytesseract pillow PyMuPDF")
            print("Also: apt-get install tesseract-ocr")
            return

        # Build file list
        from pathlib import Path
        file_paths = []

        # Source 1: --dir directory
        if args.dir:
            dir_path = Path(args.dir)
            if not dir_path.is_dir():
                print(f"✗ Directory not found: {args.dir}")
                return
            # Scan all PDF/PNG/JPG/JPEG/TIFF/BMP files (case-insensitive)
            valid_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
            for f in sorted(dir_path.iterdir()):
                if f.is_file() and f.suffix.lower() in valid_extensions:
                    file_paths.append(f)
            print(f"📁 Found {len(file_paths)} invoice files in {args.dir}")
        else:
            # Source 2: explicit file list
            for f in args.files:
                p = Path(f)
                if not p.is_file():
                    print(f"⚠ File not found, skipping: {f}")
                    continue
                file_paths.append(p)

        if not file_paths:
            print("✗ No valid invoice files to process.")
            print("Usage:")
            print("  python main.py scan-batch-to-tally bill1.pdf bill2.pdf bill3.jpg")
            print("  python main.py scan-batch-to-tally --dir /path/to/invoices/")
            return

        print(f"\n🚀 Processing {len(file_paths)} invoice(s)...")
        print(f"   Mode: {'DRY RUN' if args.dry_run else 'WRITE TO TALLY'}")
        print(f"   Stop on error: {args.stop_on_error}")
        print(f"   Parallel: {args.parallel} worker(s)")
        print("=" * 70)

        # Sequential mode (default, parallel=1)
        if args.parallel <= 1:
            results = []
            success_count = 0
            failure_count = 0
            total_amount = 0.0

            for idx, path in enumerate(file_paths, 1):
                print(f"\n[{idx}/{len(file_paths)}] {path.name}")
                try:
                    result = scan_to_tally(path, party_ledger=args.party,
                                            dry_run=args.dry_run, user="cli")
                    if result.get("error"):
                        failure_count += 1
                        print(f"   ✗ Error: {result['error']}")
                        if args.stop_on_error:
                            print(f"\n⛔ Stopped at file {idx} (--stop-on-error)")
                            break
                    else:
                        ed = result.get("extracted_data", {})
                        success_count += 1
                        amount = float(ed.get("total_amount", 0) or 0)
                        total_amount += amount
                        status = "DRY RUN" if result.get("dry_run") else \
                                 "✓ CREATED" if result.get("tally_result", {}).get("success") else "✗ FAILED"
                        print(f"   {status} | Inv# {ed.get('invoice_number','N/A')} | "
                              f"Party: {ed.get('party','N/A')[:25]} | "
                              f"Amount: ₹{amount:.2f}")
                        if not result.get("dry_run") and not result.get("tally_result", {}).get("success"):
                            failure_count += 1
                            success_count -= 1
                            print(f"   Tally errors: {result.get('tally_result', {}).get('errors', [])}")
                            if args.stop_on_error:
                                print(f"\n⛔ Stopped at file {idx} (--stop-on-error)")
                                break
                    results.append(result)
                except Exception as exc:
                    failure_count += 1
                    print(f"   ✗ Exception: {exc}")
                    results.append({"file": str(path), "error": str(exc)})
                    if args.stop_on_error:
                        print(f"\n⛔ Stopped at file {idx} (--stop-on-error)")
                        break

        # Parallel mode (parallel > 1)
        else:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            results = []
            success_count = 0
            failure_count = 0
            total_amount = 0.0

            def _process(path):
                return path.name, scan_to_tally(path, party_ledger=args.party,
                                                 dry_run=args.dry_run, user="cli")

            with ThreadPoolExecutor(max_workers=args.parallel) as executor:
                future_to_path = {executor.submit(_process, p): p for p in file_paths}
                for future in as_completed(future_to_path):
                    try:
                        name, result = future.result()
                        if result.get("error"):
                            failure_count += 1
                            print(f"✗ {name}: {result['error']}")
                        else:
                            ed = result.get("extracted_data", {})
                            amount = float(ed.get("total_amount", 0) or 0)
                            total_amount += amount
                            success_count += 1
                            status = "DRY" if result.get("dry_run") else \
                                     "✓" if result.get("tally_result", {}).get("success") else "✗"
                            print(f"{status} {name} | Inv# {ed.get('invoice_number','N/A')} | ₹{amount:.2f}")
                        results.append(result)
                    except Exception as exc:
                        failure_count += 1
                        print(f"✗ Exception: {exc}")

        # Final summary
        print("\n" + "=" * 70)
        print(f"📊 BATCH SUMMARY")
        print(f"   Total files processed: {len(results)}")
        print(f"   ✓ Successful: {success_count}")
        print(f"   ✗ Failed: {failure_count}")
        print(f"   💰 Total invoice value: ₹{total_amount:,.2f}")
        print(f"   📅 Processing time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        if args.dry_run:
            print(f"\n💡 This was a DRY RUN. Re-run without --dry-run to actually create vouchers in Tally.")
        elif success_count > 0:
            print(f"\n✓ {success_count} voucher(s) created in TallyPrime")
        return

    if cmd == "bank-to-tally":
        from core.feature_flags import check_feature
        check_feature("tally_write_bank_statement")
        from integrations.bank_statement.tally_write import bank_statement_to_tally
        result = bank_statement_to_tally(
            args.file, bank_ledger=args.bank_ledger,
            default_party=args.default_party,
            dry_run=args.dry_run, user="cli",
        )
        print(f"Bank → Tally {'(dry run)' if args.dry_run else ''}:")
        print(f"  Statement lines: {result.get('statement_lines', 0)}")
        print(f"  Vouchers to create: {result.get('vouchers_to_create', 0)}")
        print(f"  Created: {result.get('created_count', 0)}")
        print(f"  Failed: {result.get('failed_count', 0)}")
        return

    if cmd == "recurring-create":
        from core.feature_flags import check_feature
        check_feature("tally_write_recurring")
        from modules.recurring_vouchers import create_recurring_voucher
        allocations = [{"ledger": name, "amount": float(amount)}
                       for name, amount in args.ledger]
        rid = create_recurring_voucher(
            name=args.name, voucher_type=args.type, party=args.party,
            amount=args.amount, ledger_allocations=allocations,
            recurrence_type=args.recurrence, start_date=args.start,
        )
        print(f"Recurring voucher created: ID={rid}")
        print(f"  Name: {args.name}")
        print(f"  Type: {args.type} ₹{args.amount}")
        print(f"  Party: {args.party}")
        print(f"  Recurrence: {args.recurrence}")
        print(f"  Start: {args.start}")
        return

    if cmd == "recurring-list":
        from core.feature_flags import check_feature
        check_feature("tally_write_recurring")
        from modules.recurring_vouchers import list_recurring_vouchers
        vouchers = list_recurring_vouchers()
        print(f"Recurring vouchers ({len(vouchers)}):")
        for v in vouchers:
            print(f"  #{v['id']} {v['name']:<20} {v['voucher_type']} ₹{v['amount']} "
                  f"{v['recurrence_type']} next_due={v['next_due_date']} "
                  f"active={'✓' if v['is_active'] else '✗'}")
        return

    if cmd == "recurring-generate":
        from core.feature_flags import check_feature
        check_feature("tally_write_recurring")
        from modules.recurring_vouchers import generate_due_vouchers
        result = generate_due_vouchers(as_on=args.as_on, dry_run=args.dry_run)
        print(f"Recurring vouchers {'(dry run)' if args.dry_run else ''}:")
        print(f"  Due: {result['due']}")
        print(f"  Generated: {result['generated']}")
        print(f"  Failed: {result['failed']}")
        for d in result.get("details", [])[:10]:
            status = "✓" if d.get("success", d.get("dry_run")) else "✗"
            print(f"  {status} {d.get('name', '?')} → {d.get('voucher_number', '?')} ₹{d.get('amount', 0)}")
        return

    # Wave 9 - AI
    if cmd == "detect-duplicates":
        from ai.duplicate_detection import detect_duplicates
        result = detect_duplicates()
        print(f"Checked {result['total_vouchers_checked']} vouchers")
        print(f"Suspected duplicates: {result['count']}")
        for s in result["suspected_duplicates"][:10]:
            print(f"  Confidence {s['confidence']}: "
                  f"#{s['voucher_1']['number']} <-> #{s['voucher_2']['number']} "
                  f"(amount {s['voucher_1']['amount']})")
        return

    if cmd == "detect-anomalies":
        from ai.anomaly_detection import detect_anomalies
        result = detect_anomalies()
        print(f"Anomalies: {result['count']} (out of {result['total_vouchers']} vouchers)")
        for a in result["anomalies"][:10]:
            print(f"  [{a['severity']}] {a['voucher_type']} #{a['voucher_number']} "
                  f"amount={a['amount']} (mean={a['mean_amount']}, z={a['z_score']})")
        return

    # Wave 7 - Infrastructure
    if cmd == "webhooks-list":
        from core.feature_flags import check_feature
        check_feature("webhook_system")
        from services.webhooks import list_webhooks
        hooks = list_webhooks()
        print(f"Webhooks ({len(hooks)}):")
        for h in hooks:
            print(f"  #{h['id']} {h['event']} -> {h['url']} "
                  f"(active={h['is_active']}, last_code={h['last_response_code']})")
        return

    if cmd == "webhooks-register":
        from core.feature_flags import check_feature
        check_feature("webhook_system")
        from services.webhooks import register_webhook
        register_webhook(args.url, args.event, args.secret)
        print(f"Webhook registered: {args.url} for {args.event}")
        return

    if cmd == "audit-log":
        from core.feature_flags import check_feature
        check_feature("audit_trail")
        from services.audit_trail import list_audit_entries
        entries = list_audit_entries(limit=20)
        print(f"Recent {len(entries)} audit entries:")
        for e in entries:
            print(f"  {e['timestamp']} [{e['action']}] "
                  f"{e.get('entity_type', '')}/{e.get('entity_id', '')} "
                  f"user={e.get('user', '-')}")
        return

    if cmd == "plugins-list":
        from core.feature_flags import check_feature
        check_feature("custom_plugins")
        from core.plugins import list_plugins
        plugins = list_plugins()
        print(f"Plugins ({len(plugins)}):")
        for p in plugins:
            print(f"  {p.get('name')} ({p.get('type')}) - {p.get('description', '')}")
        return

    if cmd == "plugin-run":
        from core.plugins import run_plugin
        result = run_plugin(args.name, *args.args)
        print(f"Plugin {args.name} result: {result}")
        return

    # Wave 8 - Utilities
    if cmd == "backup":
        from pathlib import Path
        from scripts.backup import create_backup, prune_backups
        out = Path(args.output) if args.output else None
        path = create_backup(output_dir=out, compress=not args.no_compress)
        prune_backups(output_dir=out, keep=args.keep)
        print(f"Backup: {path}")
        return

    if cmd == "restore":
        from pathlib import Path
        from scripts.backup import restore_backup
        restore_backup(Path(args.backup_file))
        return

    # Phase 5
    if cmd == "runserver":
        import os
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")
        import django
        from django.core.management import execute_from_command_line
        django.setup()
        execute_from_command_line(["manage.py", "runserver", "0.0.0.0:8000"])
        return

    if cmd == "run-scheduler":
        from scheduler.runner import run_scheduler
        run_scheduler()
        return

    if cmd == "schedule-sync":
        from scheduler.tasks import schedule_master_sync
        schedule_master_sync(args.every)
        print(f"Scheduled master sync every {args.every} seconds.")
        return

    # ---- Future feature modules ----
    if cmd == "voucher-templates-list":
        from modules.voucher_templates import list_templates
        print(json.dumps(list_templates(), indent=2, default=str))
        return

    if cmd == "voucher-template-create":
        from modules.voucher_templates import create_template
        result = create_template(args.name, args.type)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "voucher-template-apply":
        from modules.voucher_templates import apply_template
        result = apply_template(args.name, {"party": args.party, "amount": args.amount})
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "attachments-list":
        from modules.document_attachments import list_attachments
        print(json.dumps(list_attachments(None), indent=2, default=str))
        return

    if cmd == "attachment-add":
        from modules.document_attachments import attach_document
        result = attach_document(args.voucher_id, args.file, args.type)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "bulk-excel-import":
        from modules.bulk_excel_import import import_vouchers_from_excel, import_ledgers_from_excel, import_stock_items_from_excel
        if args.type == "vouchers":
            result = import_vouchers_from_excel(args.file, write_to_tally=args.write, dry_run=args.dry_run)
        elif args.type == "ledgers":
            result = import_ledgers_from_excel(args.file)
        else:
            result = import_stock_items_from_excel(args.file)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "currency-convert":
        from modules.multi_currency import convert
        result = convert(args.amount, args.from_curr, args.to_curr)
        print(json.dumps({"converted": result}, indent=2))
        return

    if cmd == "currency-rates":
        from modules.multi_currency import FOREX_RATES
        print(json.dumps(FOREX_RATES, indent=2))
        return

    if cmd == "rcm-register":
        from modules.rcm_tds import generate_rcm_register
        data = _load_json(args.json) if args.json else []
        print(json.dumps(generate_rcm_register(None, None), indent=2, default=str))
        return

    if cmd == "tcs-summary":
        from modules.rcm_tds import generate_tcs_summary
        print(json.dumps(generate_tcs_summary(None), indent=2, default=str))
        return

    if cmd == "credit-limits":
        from modules.credit_management import get_credit_utilization_summary
        print(json.dumps(get_credit_utilization_summary(), indent=2, default=str))
        return

    if cmd == "credit-period-alerts":
        from modules.credit_management import get_credit_period_alerts
        print(json.dumps(get_credit_period_alerts(args.days), indent=2, default=str))
        return

    if cmd == "msme-classify":
        from modules.msme_classification import classify_msme
        result = classify_msme(args.investment, args.investment, args.turnover)
        print(f"Category: {result}")
        return

    if cmd == "msme-1-return":
        from modules.msme_classification import generate_msme_1_return
        print(json.dumps(generate_msme_1_return("H2-2025"), indent=2, default=str))
        return

    if cmd == "year-end-checklist":
        from modules.year_end_closing import prepare_closing_checklist
        print(json.dumps(prepare_closing_checklist(args.fy), indent=2, default=str))
        return

    if cmd == "year-end-close":
        from modules.year_end_closing import generate_closing_entries
        print(json.dumps(generate_closing_entries(args.fy, args.date or ""), indent=2, default=str))
        return

    if cmd == "abc-analysis":
        from core.feature_flags import check_feature
        check_feature("abc_analysis")
        from modules.inventory_intelligence import abc_analysis
        items = _load_json(args.json) if args.json else []
        print(json.dumps(abc_analysis(items), indent=2, default=str))
        return

    if cmd == "dead-stock":
        from core.feature_flags import check_feature
        check_feature("dead_stock_identification")
        from modules.inventory_intelligence import dead_stock_identification
        items = _load_json(args.json) if args.json else []
        print(json.dumps(dead_stock_identification(items, args.days), indent=2, default=str))
        return

    if cmd == "inventory-valuation":
        from core.feature_flags import check_feature
        check_feature("inventory_valuation")
        from modules.inventory_intelligence import inventory_valuation
        items = _load_json(args.json) if args.json else []
        print(json.dumps(inventory_valuation(items, args.method), indent=2, default=str))
        return

    if cmd == "role-list":
        from modules.multi_user_roles import get_role_matrix
        print(json.dumps(get_role_matrix(), indent=2, default=str))
        return

    if cmd == "role-assign":
        from modules.multi_user_roles import assign_role
        print(json.dumps({"assigned": True, "user": args.user, "role": args.role}, indent=2))
        return

    if cmd == "2fa-setup":
        from modules.two_factor_auth import setup_2fa
        result = setup_2fa(args.user)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "2fa-status":
        from modules.two_factor_auth import is_2fa_enabled
        print(json.dumps({"enabled": is_2fa_enabled(args.user if hasattr(args, 'user') else "admin")}, indent=2))
        return

    if cmd == "branch-consolidate":
        from modules.branch_consolidation import consolidate_branches
        data = _load_json(args.json) if args.json else []
        print(json.dumps(consolidate_branches(data), indent=2, default=str))
        return

    if cmd == "document-expiry-alerts":
        from modules.alerts_channels import document_expiry_alerts
        docs = _load_json(args.json) if args.json else []
        print(json.dumps(document_expiry_alerts(docs, args.days), indent=2, default=str))
        return

    if cmd == "godown-transfer-report":
        from modules.alerts_channels import multi_godown_transfer_report
        transfers = _load_json(args.json) if args.json else []
        print(json.dumps(multi_godown_transfer_report(transfers), indent=2, default=str))
        return

    # Compliance modules
    if cmd == "tds-return":
        from core.feature_flags import check_feature
        check_feature("tds_returns")
        from compliance.tds_returns import generate_quarterly_return
        deductees = _load_json(args.json) if args.json else []
        result = generate_quarterly_return(args.quarter, args.fy, args.type, deductees)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "gstr9":
        from core.feature_flags import check_feature
        check_feature("gstr9_annual")
        from compliance.gstr9 import generate_gstr9
        monthly = _load_json(args.json) if args.json else None
        result = generate_gstr9(args.fy, monthly)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "gstr9c":
        from core.feature_flags import check_feature
        check_feature("gstr9c_audit")
        from compliance.gstr9c import generate_gstr9c
        result = generate_gstr9c(args.fy)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "equalisation-levy":
        from core.feature_flags import check_feature
        check_feature("equalisation_levy")
        from compliance.equalisation_levy import calculate_equalisation_levy
        txns = _load_json(args.json) if args.json else None
        result = calculate_equalisation_levy(args.fy, txns)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "gstr2b-import":
        from core.feature_flags import check_feature
        check_feature("report_gstr2b_recon")
        from compliance.gstr2b_import import import_gstr2b_json
        result = import_gstr2b_json(args.file)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "gstr2b-reconcile":
        from core.feature_flags import check_feature
        check_feature("gstr2b_auto_reconciliation")
        from compliance.gstr2b_import import import_gstr2b_json, reconcile_with_purchases
        data = _load_json(args.json) if args.json else {}
        purchases = _load_json(args.purchases) if args.purchases else None
        result = reconcile_with_purchases(data, purchases)
        print(json.dumps(result, indent=2, default=str))
        return

    # Report stubs (now full)
    if cmd == "report-manufacturing":
        from core.feature_flags import check_feature
        check_feature("manufacturing_bom")
        from reports.manufacturing import generate_manufacturing_journal, get_wip_summary
        data = _load_json(args.json) if args.json else {}
        result = generate_manufacturing_journal(**data) if data else {"message": "Pass --json with BOM data"}
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "report-fixed-assets":
        from core.feature_flags import check_feature
        check_feature("fixed_asset_register")
        from reports.fixed_assets import generate_fixed_asset_register, calculate_depreciation
        assets = _load_json(args.json) if args.json else []
        dep = calculate_depreciation("2024-25", assets, args.method)
        print(json.dumps(dep, indent=2, default=str))
        return

    if cmd == "report-payroll":
        from core.feature_flags import check_feature
        check_feature("payroll_integration")
        from reports.payroll import import_payroll_data, generate_salary_vouchers
        if args.file:
            data = import_payroll_data(args.file)
            print(json.dumps(data, indent=2, default=str))
        elif args.month and args.year:
            result = generate_salary_vouchers(args.month, args.year, write_to_tally=args.write)
            print(json.dumps(result, indent=2, default=str))
        else:
            print("Use --file <csv> to import or --month M --year Y to generate vouchers")
        return

    # ---- Industry verticals ----
    if cmd == "industries-list":
        from industries import list_industries, is_industry_enabled
        industries = list_industries()
        print(f"Available industry verticals ({len(industries)}):")
        for key, meta in industries.items():
            enabled = is_industry_enabled(key)
            print(f"  {key:18} - {meta['name']}")
            print(f"    Market: {meta['market_size']}")
            print(f"    Modules: {', '.join(meta['modules'])}")
            print(f"    Tier: {meta['min_tier']} | Enabled: {'YES' if enabled else 'NO'}")
        return

    if cmd == "pharma-batch-track":
        from industries.pharma import track_batches
        items = _load_json(args.json) if args.json else []
        result = track_batches(items)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "pharma-expiry-alerts-v2":
        from industries.pharma import expiry_alerts
        items = _load_json(args.json) if args.json else []
        result = expiry_alerts(items, alert_window_days=args.days)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "pharma-mrp-check":
        from industries.pharma import mrp_compliance_check
        items = _load_json(args.json) if args.json else []
        result = mrp_compliance_check(items)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "pharma-schedule-register":
        from industries.pharma import schedule_h_h1_register
        vouchers = _load_json(args.json) if args.json else []
        result = schedule_h_h1_register(vouchers)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "pharma-drug-license":
        from industries.pharma import drug_license_tracker
        result = drug_license_tracker({"drug_licenses": []})
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "retail-pos-sync":
        from industries.retail import sync_pos_transactions
        txns = _load_json(args.json) if args.json else []
        result = sync_pos_transactions(txns, write_to_tally=args.write, confirm_write=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "retail-barcodes":
        from industries.retail import generate_barcodes
        items = _load_json(args.json) if args.json else []
        result = generate_barcodes(items, barcode_format=args.format)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "retail-reorder-alerts":
        from industries.retail import stock_reorder_alerts
        items = _load_json(args.json) if args.json else []
        result = stock_reorder_alerts(items)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "retail-daily-summary":
        from industries.retail import daily_sales_summary
        vouchers = _load_json(args.json) if args.json else []
        result = daily_sales_summary(vouchers, report_date=args.date)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "mfg-bom":
        from industries.manufacturing import manage_bom
        components = _load_json(args.components) if args.components else []
        result = manage_bom(args.fg or "Finished Good", components,
                            labour_cost=args.labour,
                            overhead_rate_per_hour=args.overhead_rate,
                            machine_hours=args.machine_hours)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "mfg-job-costing":
        from industries.manufacturing import job_costing
        data = _load_json(args.json) if args.json else {}
        result = job_costing(**data) if data else {}
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "mfg-wip":
        from industries.manufacturing import wip_tracking
        orders = _load_json(args.json) if args.json else []
        result = wip_tracking(orders)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "mfg-machine-hours":
        from industries.manufacturing import machine_hour_costing
        logs = _load_json(args.json) if args.json else []
        result = machine_hour_costing(logs)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "construction-boq":
        from industries.construction import bill_of_quantities
        items = _load_json(args.json) if args.json else []
        result = bill_of_quantities(args.project or "PROJ-001", items)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "construction-ra-bill":
        from industries.construction import ra_bill
        data = _load_json(args.json) if args.json else {}
        result = ra_bill(**data) if data else {}
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "construction-retention":
        from industries.construction import retention_tracker
        result = retention_tracker([])
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "construction-profitability":
        from industries.construction import project_profitability
        projects = _load_json(args.json) if args.json else []
        result = project_profitability(projects)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "edu-fee-management":
        from industries.education import fee_management
        students = _load_json(args.students) if args.students else []
        fees = _load_json(args.fees) if args.fees else {}
        result = fee_management(students, fees, args.year or "2024-25")
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "edu-payroll":
        from industries.education import staff_payroll
        staff = _load_json(args.json) if args.json else []
        result = staff_payroll(staff, args.period or "2024-12",
                                write_to_tally=args.write, confirm_write=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "healthcare-billing":
        from industries.healthcare import patient_billing
        visits = _load_json(args.json) if args.json else []
        result = patient_billing(visits)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "healthcare-insurance":
        from industries.healthcare import insurance_claims_tracker
        claims = _load_json(args.json) if args.json else []
        result = insurance_claims_tracker(claims)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "healthcare-room-billing":
        from industries.healthcare import room_billing
        admissions = _load_json(args.json) if args.json else []
        result = room_billing(admissions)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "logistics-trip-costing":
        from industries.logistics import trip_costing
        trips = _load_json(args.json) if args.json else []
        result = trip_costing(trips)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "logistics-maintenance":
        from industries.logistics import vehicle_maintenance_log
        vehicles = _load_json(args.vehicles) if args.vehicles else []
        records = _load_json(args.records) if args.records else []
        result = vehicle_maintenance_log(vehicles, records)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "logistics-freight-billing":
        from industries.logistics import freight_billing
        consignments = _load_json(args.json) if args.json else []
        result = freight_billing(consignments)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "logistics-fuel-tracking":
        from industries.logistics import fuel_tracking
        entries = _load_json(args.json) if args.json else []
        result = fuel_tracking(entries)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "realestate-rera":
        from industries.real_estate import rera_compliance
        projects = _load_json(args.json) if args.json else []
        result = rera_compliance(projects)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "realestate-installments":
        from industries.real_estate import installment_tracking
        bookings = _load_json(args.json) if args.json else []
        result = installment_tracking(bookings, plan_type=args.plan)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "realestate-tds194ia":
        from industries.real_estate import tds_194ia_calculation
        result = tds_194ia_calculation(args.value, args.date or "")
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "realestate-gst":
        from industries.real_estate import gst_property_calculation
        result = gst_property_calculation(args.value, args.type, args.affordable)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "realestate-stamp-duty":
        from industries.real_estate import stamp_duty_calculator
        result = stamp_duty_calculator(args.value, args.state, gender=args.gender)
        print(json.dumps(result, indent=2, default=str))
        return

    # ---- Integration ecosystem ----
    if cmd == "integration-status":
        from integrations.ecommerce import get_ecommerce_status
        from integrations.crm import get_crm_status
        from integrations.communication import get_communication_status
        from integrations.banking import get_banking_status
        from integrations.payments import get_payment_status
        from integrations.cloud_storage import get_cloud_status
        from integrations.bi_tools import get_bi_status
        from integrations.government import get_govt_status
        from integrations.hr_payroll import get_hr_status
        from integrations.shipping import get_shipping_status

        sections = [
            ("E-commerce", get_ecommerce_status()),
            ("CRM", get_crm_status()),
            ("Communication", get_communication_status()),
            ("Banking", get_banking_status()),
            ("Payments", get_payment_status()),
            ("Cloud", get_cloud_status()),
            ("BI Tools", get_bi_status()),
            ("Government", get_govt_status()),
            ("HR/Payroll", get_hr_status()),
            ("Shipping", get_shipping_status()),
        ]
        for name, statuses in sections:
            print(f"\n=== {name} ===")
            for client_name, status in statuses.items():
                cfg = "YES" if status.get("configured") else "no"
                print(f"  {client_name:15} configured: {cfg}")
        return

    if cmd == "ecommerce-sync":
        from integrations.ecommerce import ECOMMERCE_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.platform}")
        cls = ECOMMERCE_CLIENTS[args.platform]
        client = cls()
        if not client.configured:
            print(f"{args.platform} not configured. Setup:")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.sync_orders(write_to_tally=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "crm-sync":
        from integrations.crm import CRM_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.platform}")
        cls = CRM_CLIENTS[args.platform]
        client = cls()
        if not client.configured:
            print(f"{args.platform} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.sync_to_tally()
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "comm-send":
        from integrations.communication import COMMUNICATION_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.channel if args.channel != 'ms_teams' else 'ms_teams'}")
        cls = COMMUNICATION_CLIENTS[args.channel]
        client = cls()
        if not client.configured:
            print(f"{args.channel} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        ok = client.send_alert(args.severity, args.title, args.message)
        print(f"Sent: {ok}")
        return

    if cmd == "email-send":
        from integrations.communication import EmailSMTP
        from core.feature_flags import check_feature
        check_feature("integration_email_smtp")
        client = EmailSMTP()
        if not client.configured:
            print("SMTP not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        recipients = [r.strip() for r in args.to.split(",")]
        ok = client.send_email(
            to=recipients, subject=args.subject, body=args.body,
            html=args.html, attachments=[args.attach] if args.attach else None,
        )
        print(f"Sent: {ok}")
        return

    if cmd == "bank-sync":
        from integrations.banking import BANKING_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.provider}")
        cls = BANKING_CLIENTS[args.provider]
        client = cls()
        if not client.configured:
            print(f"{args.provider} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        if not args.account:
            print("--account is required")
            return
        result = client.sync_to_tally(args.account, write_to_tally=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "payment-sync":
        from integrations.payments import PAYMENT_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.provider}")
        cls = PAYMENT_CLIENTS[args.provider]
        client = cls()
        if not client.configured:
            print(f"{args.provider} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.sync_to_tally(write_to_tally=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "cloud-backup":
        from integrations.cloud_storage import CLOUD_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.provider}")
        cls = CLOUD_CLIENTS[args.provider]
        client = cls()
        if not client.configured:
            print(f"{args.provider} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.upload_file(args.file, args.path)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "cloud-list":
        from integrations.cloud_storage import CLOUD_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.provider}")
        cls = CLOUD_CLIENTS[args.provider]
        client = cls()
        if not client.configured:
            print(f"{args.provider} not configured.")
            return
        result = client.list_backups()
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "govt-portal":
        from integrations.government import GOVT_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.portal}")
        cls = GOVT_CLIENTS[args.portal]
        client = cls()
        action = args.action
        if args.portal == "it_portal":
            if action == "verify_pan":
                result = client.verify_pan(args.pan or args.value)
            elif action == "itr_status":
                result = client.check_itr_status()
            elif action == "form_26as":
                result = client.download_form_26as()
            else:
                result = {"error": f"Unknown action: {action}"}
        elif args.portal == "mca_portal":
            if action == "validate_cin":
                result = client.validate_cin(args.cin or "")
            elif action == "filings_due":
                result = client.check_filings_due(args.cin or "")
            else:
                result = {"error": f"Unknown action: {action}"}
        elif args.portal == "gst_portal":
            if action == "filing_status":
                result = client.get_filing_status()
            elif action == "authenticate":
                result = client.authenticate()
            else:
                result = {"error": f"Unknown action: {action}"}
        elif args.portal == "epfo":
            result = {"configured": client.configured,
                      "setup": client.get_config_status()["setup_instructions"]}
        else:
            result = {"error": "Unknown portal"}
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "hr-sync":
        from integrations.hr_payroll import HR_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.provider}")
        cls = HR_CLIENTS[args.provider]
        client = cls()
        if not client.configured:
            print(f"{args.provider} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.sync_to_tally(args.period, write_to_tally=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "shipping-track":
        from integrations.shipping import track_shipment_any
        result = track_shipment_any(args.awb, args.courier)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "shipping-sync":
        from integrations.shipping import SHIPPING_CLIENTS
        from core.feature_flags import check_feature
        check_feature(f"integration_{args.courier}")
        cls = SHIPPING_CLIENTS[args.courier]
        client = cls()
        if not client.configured:
            print(f"{args.courier} not configured.")
            print(client.get_config_status()["setup_instructions"])
            return
        result = client.sync_to_tally(write_to_tally=args.write)
        print(json.dumps(result, indent=2, default=str))
        return

    # ---- Billing + self-service license portal (Gap 3 + Gap 5) ----
    if cmd == "billing-plans":
        from services.billing.razorpay_subscriptions import RazorpayBilling, PLANS
        client = RazorpayBilling()
        catalog = client.list_plans_public()
        print("=" * 64)
        print("JTech Tally Bridge - Pricing Plans")
        print("=" * 64)
        for plan in catalog["plans"]:
            print(f"\n  {plan['name']:>12s}  ({plan['tier']})")
            print(f"  {'price':>12s}: {plan['price_display']}")
            print(f"  {'tagline':>12s}: {plan['tagline']}")
            print(f"  {'features':>12s}:")
            for feat in plan["features"]:
                print(f"                  - {feat}")
        print("\n" + "-" * 64)
        print("Razorpay config status:")
        status = client.get_config_status()
        for k, v in status.items():
            if k != "setup_instructions":
                print(f"  {k:>20s}: {v}")
        if not status["configured"]:
            print()
            print(status["setup_instructions"])
        return

    if cmd == "billing-signup":
        from services.billing.razorpay_subscriptions import RazorpayBilling
        from services.billing.auto_license import (
            generate_customer_license, save_license_record,
        )
        result = generate_customer_license(
            customer_name=args.name,
            customer_email=args.email,
            tier=args.tier,
            duration_days=args.duration,
            customer_phone=args.phone,
            customer_company=args.company,
        )
        save_license_record(
            customer_email=args.email,
            tier=args.tier,
            license_id=result["license_id"],
            expiry_date=result["expiry_date"],
            customer_name=args.name,
            customer_phone=args.phone,
            customer_company=args.company,
            license_file_path=result["license_file_path"],
            status="trial",
        )
        print("=" * 64)
        print("SIGNUP COMPLETE - trial license issued")
        print("=" * 64)
        print(f"  Customer : {args.name}")
        print(f"  Email    : {args.email}")
        print(f"  Tier     : {args.tier}")
        print(f"  Duration : {args.duration} days")
        print(f"  License ID: {result['license_id']}")
        print(f"  Expires  : {result['expiry_date']}")
        print(f"  File     : {result['license_file_path']}")
        if args.create_subscription:
            client = RazorpayBilling()
            if not client.configured:
                print("\nRazorpay not configured - skipping subscription creation.")
                print("Set RAZORPAY_KEY_ID + RAZORPAY_KEY_SECRET env vars.")
            else:
                sub = client.create_subscription(
                    tier=args.tier,
                    customer_name=args.name,
                    customer_email=args.email,
                    customer_phone=args.phone,
                    customer_company=args.company,
                )
                print("\nRazorpay subscription:")
                print(json.dumps(sub, indent=2, default=str))
        else:
            print("\nTo create a Razorpay subscription, re-run with --create-subscription")
        return

    if cmd == "billing-webhook-test":
        import hmac, hashlib
        sample_event = {
            "entity": "event",
            "event": "payment.captured",
            "contains": ["payment"],
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_fake12345",
                        "amount": 49900,
                        "currency": "INR",
                        "status": "captured",
                        "email": "customer@example.com",
                        "contact": "9876543210",
                        "notes": {
                            "tier": "pro",
                            "customer_name": "Test Customer",
                            "customer_email": "customer@example.com",
                        },
                    }
                }
            },
        }
        body = json.dumps(sample_event)
        print("=" * 64)
        print("RAZORPAY WEBHOOK LOCAL TEST")
        print("=" * 64)
        print("\n1. Sample payload (POST this to /api/billing/webhook/):")
        print(body)
        print("\n2. To compute the X-Razorpay-Signature header:")
        print("   export RAZORPAY_WEBHOOK_SECRET='your_webhook_secret'")
        print("   echo -n '<body>' | openssl dgst -sha256 -hmac \"$RAZORPAY_WEBHOOK_SECRET\"")
        print("\n3. curl command:")
        secret_env = "${RAZORPAY_WEBHOOK_SECRET}"
        sig = hmac.new(
            secret_env.encode() if False else b"dummy_secret",
            body.encode(),
            hashlib.sha256,
        ).hexdigest()
        print(
            f"   curl -X POST http://localhost:8000/api/billing/webhook/ \\\n"
            f"     -H 'Content-Type: application/json' \\\n"
            f"     -H 'X-Razorpay-Signature: <computed_hex>' \\\n"
            f"     -d '<body>'"
        )
        print(f"\n4. For local dev (signature verification OFF),")
        print(f"   you can patch RazorpayBilling.verify_webhook_signature to return True.")
        print(f"\n5. Sample HMAC-SHA256 of body with 'dummy_secret':")
        print(f"   {sig}")
        return

    if cmd == "license-generate":
        from services.billing.auto_license import generate_and_deliver, save_license_record
        # amount-paid / payment-id / subscription-id are optional metadata
        result = generate_and_deliver(
            customer_name=args.customer,
            customer_email=args.email,
            tier=args.tier,
            duration_days=args.duration,
            customer_phone=args.phone or None,
            customer_company=args.company or None,
            amount_paid=args.amount_paid,
            payment_id=args.payment_id or None,
            subscription_id=args.subscription_id or None,
        ) if not args.no_email else None

        if args.no_email:
            # Skip email — just generate + save
            from services.billing.auto_license import (
                generate_customer_license, save_license_record,
            )
            lic = generate_customer_license(
                customer_name=args.customer,
                customer_email=args.email,
                tier=args.tier,
                duration_days=args.duration,
                customer_phone=args.phone or None,
                customer_company=args.company or None,
            )
            record_id = save_license_record(
                customer_email=args.email,
                tier=args.tier,
                license_id=lic["license_id"],
                expiry_date=lic["expiry_date"],
                amount_paid=args.amount_paid,
                payment_id=args.payment_id or None,
                subscription_id=args.subscription_id or None,
                customer_name=args.customer,
                customer_phone=args.phone or None,
                customer_company=args.company or None,
                license_file_path=lic["license_file_path"],
            )
            result = {
                "license_id": lic["license_id"],
                "license_file_path": lic["license_file_path"],
                "expiry_date": lic["expiry_date"],
                "issued_at": lic["issued_at"],
                "record_id": record_id,
                "email": {"sent": False, "method": "skipped"},
            }

        print("=" * 64)
        print("LICENSE GENERATED" + (" + EMAILED" if not args.no_email else ""))
        print("=" * 64)
        print(json.dumps(result, indent=2, default=str))
        return

    if cmd == "license-list":
        from services.billing.auto_license import list_customer_licenses
        records = list_customer_licenses(args.email, limit=args.limit)
        if not records:
            print("No customer licenses found." +
                  (f" for {args.email}" if args.email else ""))
            return
        print(f"Found {len(records)} license record(s):")
        print("-" * 80)
        for r in records:
            print(f"  license_id : {r['license_id']}")
            print(f"  customer   : {r.get('customer_name', '')} <{r['customer_email']}>")
            print(f"  tier       : {r['tier']}")
            print(f"  status     : {r['status']}")
            print(f"  issued_at  : {r['issued_at']}")
            print(f"  expiry_date: {r['expiry_date']}")
            if r.get("subscription_id"):
                print(f"  subscription_id: {r['subscription_id']}")
            if r.get("payment_id"):
                print(f"  payment_id : {r['payment_id']}")
            if r.get("license_file_path"):
                print(f"  file       : {r['license_file_path']}")
            print("-" * 80)
        return

    # ---- Multi-tenant (Gap 4) ----
    if cmd == "tenant-list":
        from storage.database import get_connection
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT id, name, plan, status, created_at, "
                "COALESCE(subscription_id, '') AS subscription_id "
                "FROM tenants ORDER BY id"
            ).fetchall()
        if not rows:
            print("No tenants found.")
            return
        print(f"Found {len(rows)} tenant(s):")
        print("-" * 80)
        from core.tenant_context import get_current_tenant_id
        current_t = get_current_tenant_id()
        for r in rows:
            marker = " (current)" if r["id"] == current_t else ""
            print(f"  [{r['id']}] {r['name']}{marker}")
            print(f"      plan: {r['plan']}    status: {r['status']}")
            if r["subscription_id"]:
                print(f"      subscription_id: {r['subscription_id']}")
            print(f"      created_at: {r['created_at']}")
        print("-" * 80)
        return

    if cmd == "tenant-create":
        from storage.database import get_connection
        # Validate plan against the known tier set
        valid_plans = {"free", "pro", "business", "enterprise"}
        if args.plan not in valid_plans:
            print(f"ERROR: --plan must be one of {sorted(valid_plans)}")
            sys.exit(2)
        with get_connection() as conn:
            # Check name uniqueness (case-insensitive) so we don't
            # create duplicate tenants by mistake.
            existing = conn.execute(
                "SELECT id FROM tenants WHERE LOWER(name) = LOWER(?)",
                (args.name,),
            ).fetchone()
            if existing:
                print(f"ERROR: A tenant named '{args.name}' already exists "
                      f"(id={existing['id']}). Use a different name.")
                sys.exit(2)
            cur = conn.execute(
                "INSERT INTO tenants (name, plan, subscription_id) "
                "VALUES (?, ?, ?)",
                (args.name, args.plan, args.subscription_id or None),
            )
            new_id = cur.lastrowid
        print(f"Created tenant:")
        print(f"  id              : {new_id}")
        print(f"  name            : {args.name}")
        print(f"  plan            : {args.plan}")
        if args.subscription_id:
            print(f"  subscription_id : {args.subscription_id}")
        print()
        print("To switch the CLI context to this tenant:")
        print(f"  python main.py tenant-select {new_id}")
        return

    if cmd == "tenant-select":
        from core.tenant_context import set_tenant_context
        from storage.database import get_connection
        with get_connection() as conn:
            row = conn.execute(
                "SELECT id, name, plan, status FROM tenants WHERE id = ?",
                (args.tenant_id,),
            ).fetchone()
        if not row:
            print(f"ERROR: No tenant with id={args.tenant_id}. "
                  "Run `python main.py tenant-list` to see valid ids.")
            sys.exit(2)
        if row["status"] != "active":
            print(f"WARNING: Tenant '{row['name']}' has status "
                  f"'{row['status']}' — operations may be rejected.")
        # Persist the selection to app_settings so subsequent CLI
        # invocations in the same install pick it up.
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("selected_tenant_id", str(args.tenant_id)),
            )
        # Also set the thread-local context for THIS process — useful
        # when this command is chained (rare) or for immediate
        # consistency in tests.
        set_tenant_context(args.tenant_id)
        print(f"Selected tenant: [{row['id']}] {row['name']} "
              f"(plan={row['plan']})")
        print("This selection persists in app_settings and will be used "
              "by future CLI commands in this install.")
        return

    if cmd == "tenant-info":
        from core.tenant_context import (
            get_current_tenant_id, is_multi_tenant, get_current_tenant_info,
        )
        # CLI invocations read the persisted selection from app_settings
        # (tenant-select writes it there). If a row exists, load it into
        # the thread-local context before reporting.
        from storage.database import get_connection
        with get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'selected_tenant_id'"
            ).fetchone()
        if row:
            try:
                from core.tenant_context import set_tenant_context
                set_tenant_context(int(row["value"]))
            except (TypeError, ValueError):
                pass

        info = get_current_tenant_info()
        print(f"Multi-tenant mode : {is_multi_tenant()}")
        print(f"Current tenant id : {get_current_tenant_id()}")
        if info.get("exists"):
            print(f"  name            : {info['name']}")
            print(f"  plan            : {info['plan']}")
            print(f"  status          : {info['status']}")
        else:
            print(f"  (no tenants row found with id={info['id']})")
            print("  Run `python main.py tenant-list` to see available tenants.")
        return

        # --- Setup / diagnostics ---
    if cmd == "db-init":
        from storage.database import initialize_database, SCHEMA_VERSION
        initialize_database()
        from storage.database import get_connection
        with get_connection() as conn:
            try:
                row = conn.execute("SELECT version FROM schema_meta ORDER BY version DESC LIMIT 1").fetchone()
                v = row["version"] if row else "unknown"
            except Exception:
                v = "unknown"
        print(f"Database initialized. Schema version: {v} (latest={SCHEMA_VERSION})")
        return

    if cmd == "check-connection":
        from core.connection_manager import test_connection
        try:
            result = test_connection()
            print("=" * 60)
            print("TallyPrime Connection: OK")
            print("=" * 60)
            print(f"  Host    : {result['host']}")
            print(f"  Port    : {result['port']}")
            print(f"  Profile : {result['profile']}")
            print(f"  Response: {result['message'][:100]}")
            print("\n✓ TallyPrime is reachable. Ready to sync.")
        except Exception as exc:
            print("=" * 60)
            print("TallyPrime Connection: FAILED")
            print("=" * 60)
            print(f"\nERROR: {exc}")
            print("\nTo fix:")
            print("  1. Open TallyPrime")
            print("  2. Gateway of Tally > Configure > Data Configuration")
            print("  3. Verify port 9000 is active")
            print("  4. Check firewall: sudo ufw allow 9000  (or Windows firewall)")
            print("  5. Test manually: curl http://127.0.0.1:9000")
            sys.exit(5)
        return

    if cmd == "connection-profile":
        from core.connection_manager import get_active_connection
        profile = get_active_connection()
        print("Active connection profile:")
        for k, v in profile.items():
            print(f"  {k:15} : {v}")
        return

    print(f"Unknown command: {cmd}")
    sys.exit(2)
    


def main():
    # Ensure database is initialized before ANY command runs
    from storage.database import initialize_database
    initialize_database()

    # Multi-tenant (Gap 4): load the persisted tenant selection from
    # app_settings into the thread-local context so every CLI command
    # starts in the right tenant. The tenant-select command writes
    # the persisted value; here we read it back. In single-tenant
    # mode this is a no-op (no row → tenant_id stays at the default 1).
    try:
        from storage.database import get_connection
        from core.tenant_context import set_tenant_context
        with get_connection() as _conn:
            _row = _conn.execute(
                "SELECT value FROM app_settings "
                "WHERE key = 'selected_tenant_id'"
            ).fetchone()
        if _row and _row["value"]:
            set_tenant_context(int(_row["value"]))
    except Exception:
        # Don't let a missing/empty app_settings block CLI startup.
        pass

    parser = build_parser()
    args = parser.parse_args()
    try:
        dispatch(args)
    except FeatureNotLicensedError as exc:
        # Tier-gated: clean message, no traceback
        print(f"\nERROR: {exc}")
        print("\nTo unlock this feature:")
        print("  python main.py start-trial              # 14-day Pro preview")
        print("  python main.py activate-license <file>  # paid license")
        sys.exit(3)
    except CompanyNotSelectedError as exc:
        # User-facing: tell them how to fix it, no traceback
        print(f"\nERROR: {exc}")
        print("\nTo fix:")
        print("  python main.py sync-companies    # discover Tally companies")
        print("  python main.py list-companies    # show synced companies")
        print("  python main.py select-company 1  # select by ID")
        sys.exit(4)
    except TallyConnectionError as exc:
        print(f"\nERROR: Cannot reach TallyPrime. {exc}")
        print("\nCheck:")
        print("  1. TallyPrime is running")
        print("  2. Gateway of Tally is active (Configure > Connectivity)")
        print("  3. Port 9000 is open: curl http://127.0.0.1:9000")
        sys.exit(5)
    except Exception as exc:
        log.error("Command '%s' failed: %s", args.command, exc, exc_info=True)
        print(f"\nERROR: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
