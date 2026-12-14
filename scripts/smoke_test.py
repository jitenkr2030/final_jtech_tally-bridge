"""
End-to-end smoke test for the bridge.

Verifies the full pipeline after Tier 1/2 improvements:
  - sync_runs audit logging
  - bulk voucher insert
  - incremental sync defaults
  - GST field extraction
  - aging report
  - GSTR-1 report
  - Excel export
"""

import os
import sys
import json
import zipfile
import io
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import date, datetime

# Ensure project root on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Use a temp DB
TEST_DB = "/tmp/jtech_smoke2.sqlite3"
os.environ["DATABASE_PATH"] = TEST_DB
if Path(TEST_DB).exists():
    os.unlink(TEST_DB)

import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path(TEST_DB)
from config.settings import BASE_DIR
settings_mod.EXPORTS_DIR = BASE_DIR / "data" / "exports_smoke2"

from storage.database import reset_database
reset_database()


def make_response(content: bytes, status=200):
    r = MagicMock()
    r.status_code = status
    r.content = content
    r.text = content.decode("utf-8", errors="ignore")
    return r


COMPANIES_XML = b"""<?xml version="1.0"?>
<ENVELOPE><BODY><DATA>
<COMPANY NAME="Smoke Co" RESERVEDNAME="">
<STARTINGFROM>2024-04-01</STARTINGFROM>
<BOOKSFROM>2024-04-01</BOOKSFROM>
</COMPANY>
</DATA></BODY></ENVELOPE>"""


LEDGERS_XML = b"""<?xml version="1.0"?>
<ENVELOPE><BODY><DATA>
<LEDGER NAME="Cash" RESERVEDNAME="">
<PARENT>Cash-in-Hand</PARENT>
<OPENINGBALANCE>5000</OPENINGBALANCE>
<CLOSINGBALANCE>5000 Dr</CLOSINGBALANCE>
</LEDGER>
<LEDGER NAME="Bank A/C">
<PARENT>Bank Accounts</PARENT>
<OPENINGBALANCE>-1000 Dr</OPENINGBALANCE>
<CLOSINGBALANCE>-1000 Dr</CLOSINGBALANCE>
</LEDGER>
<LEDGER NAME="Sales">
<PARENT>Sales Accounts</PARENT>
<OPENINGBALANCE>0</OPENINGBALANCE>
<CLOSINGBALANCE>0</CLOSINGBALANCE>
</LEDGER>
<LEDGER NAME="Customer A">
<PARENT>Sundry Debtors</PARENT>
<OPENINGBALANCE>0</OPENINGBALANCE>
<CLOSINGBALANCE>0</CLOSINGBALANCE>
</LEDGER>
<LEDGER NAME="CGST">
<PARENT>Duties &amp; Taxes</PARENT>
<OPENINGBALANCE>0</OPENINGBALANCE>
<CLOSINGBALANCE>0</CLOSINGBALANCE>
</LEDGER>
<LEDGER NAME="SGST">
<PARENT>Duties &amp; Taxes</PARENT>
<OPENINGBALANCE>0</OPENINGBALANCE>
<CLOSINGBALANCE>0</CLOSINGBALANCE>
</LEDGER>
</DATA></BODY></ENVELOPE>"""


GROUPS_XML = b"""<?xml version="1.0"?>
<ENVELOPE><BODY><DATA>
<GROUP NAME="Cash-in-Hand" RESERVEDNAME=""><PARENT>Primary</PARENT></GROUP>
<GROUP NAME="Bank Accounts" RESERVEDNAME=""><PARENT>Primary</PARENT></GROUP>
<GROUP NAME="Sales Accounts" RESERVEDNAME=""><PARENT>Primary</PARENT></GROUP>
<GROUP NAME="Sundry Debtors" RESERVEDNAME=""><PARENT>Primary</PARENT></GROUP>
<GROUP NAME="Duties &amp; Taxes" RESERVEDNAME=""><PARENT>Primary</PARENT></GROUP>
</DATA></BODY></ENVELOPE>"""


# A Sales voucher with GST breakdown inside inventory allocations
VOUCHERS_XML = b"""<?xml version="1.0"?>
<ENVELOPE><BODY><DATA>
<VOUCHER REMOTEID="1" VCHTYPE="Sales">
<DATE>20240415</DATE>
<VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
<VOUCHERNUMBER>S-001</VOUCHERNUMBER>
<PARTYLEDGERNAME>Customer A</PARTYLEDGERNAME>
<PARTYGSTIN>27ABCDE1234F1Z5</PARTYGSTIN>
<PLACEOFSUPPLY>Maharashtra</PLACEOFSUPPLY>
<NARRATION>Test sale with GST</NARRATION>
<AMOUNT>1180</AMOUNT>
<ISGSTAPPLICABLE>Applicable</ISGSTAPPLICABLE>
<GSTREGISTRATIONTYPE>Regular</GSTREGISTRATIONTYPE>
<LEDGERENTRIES>
<LEDGERNAME>Customer A</LEDGERNAME>
<AMOUNT>-1180</AMOUNT>
<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>Sales</LEDGERNAME>
<AMOUNT>1000</AMOUNT>
<ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
</LEDGERENTRIES>
<ALLINVENTORYENTRIES>
<STOCKITEMNAME>Widget</STOCKITEMNAME>
<ACTUALQTY>10 Nos</ACTUALQTY>
<RATE>100 /Nos</RATE>
<AMOUNT>1000</AMOUNT>
<HSNCODE>1234</HSNCODE>
<GSTRATE>18</GSTRATE>
<LEDGERENTRIES>
<LEDGERNAME>CGST</LEDGERNAME>
<AMOUNT>90</AMOUNT>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>SGST</LEDGERNAME>
<AMOUNT>90</AMOUNT>
</LEDGERENTRIES>
</ALLINVENTORYENTRIES>
</VOUCHER>
<VOUCHER REMOTEID="2" VCHTYPE="Sales">
<DATE>20240520</DATE>
<VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
<VOUCHERNUMBER>S-002</VOUCHERNUMBER>
<PARTYLEDGERNAME>Customer A</PARTYLEDGERNAME>
<AMOUNT>500</AMOUNT>
<LEDGERENTRIES>
<LEDGERNAME>Customer A</LEDGERNAME>
<AMOUNT>-500</AMOUNT>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>Sales</LEDGERNAME>
<AMOUNT>500</AMOUNT>
</LEDGERENTRIES>
</VOUCHER>

<!-- Purchase voucher from Supplier XYZ -->
<VOUCHER REMOTEID="3" VCHTYPE="Purchase">
<DATE>20240418</DATE>
<VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
<VOUCHERNUMBER>P-001</VOUCHERNUMBER>
<PARTYLEDGERNAME>Supplier XYZ</PARTYLEDGERNAME>
<AMOUNT>5000</AMOUNT>
<LEDGERENTRIES>
<LEDGERNAME>Supplier XYZ</LEDGERNAME>
<AMOUNT>-5000</AMOUNT>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>Purchases</LEDGERNAME>
<AMOUNT>5000</AMOUNT>
</LEDGERENTRIES>
<ALLINVENTORYENTRIES>
<STOCKITEMNAME>Raw Material A</STOCKITEMNAME>
<ACTUALQTY>50 Nos</ACTUALQTY>
<RATE>100 /Nos</RATE>
<AMOUNT>5000</AMOUNT>
<HSNCODE>5678</HSNCODE>
</ALLINVENTORYENTRIES>
</VOUCHER>

<!-- Another purchase in May from different supplier -->
<VOUCHER REMOTEID="4" VCHTYPE="Purchase">
<DATE>20240510</DATE>
<VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
<VOUCHERNUMBER>P-002</VOUCHERNUMBER>
<PARTYLEDGERNAME>Supplier ABC</PARTYLEDGERNAME>
<AMOUNT>8000</AMOUNT>
<LEDGERENTRIES>
<LEDGERNAME>Supplier ABC</LEDGERNAME>
<AMOUNT>-8000</AMOUNT>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>Purchases</LEDGERNAME>
<AMOUNT>8000</AMOUNT>
</LEDGERENTRIES>
<ALLINVENTORYENTRIES>
<STOCKITEMNAME>Raw Material A</STOCKITEMNAME>
<ACTUALQTY>80 Nos</ACTUALQTY>
<RATE>100 /Nos</RATE>
<AMOUNT>8000</AMOUNT>
<HSNCODE>5678</HSNCODE>
</ALLINVENTORYENTRIES>
</VOUCHER>

<!-- Purchase in June with higher rate (price trend test) -->
<VOUCHER REMOTEID="5" VCHTYPE="Purchase">
<DATE>20240615</DATE>
<VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
<VOUCHERNUMBER>P-003</VOUCHERNUMBER>
<PARTYLEDGERNAME>Supplier XYZ</PARTYLEDGERNAME>
<AMOUNT>6600</AMOUNT>
<LEDGERENTRIES>
<LEDGERNAME>Supplier XYZ</LEDGERNAME>
<AMOUNT>-6600</AMOUNT>
</LEDGERENTRIES>
<LEDGERENTRIES>
<LEDGERNAME>Purchases</LEDGERNAME>
<AMOUNT>6600</AMOUNT>
</LEDGERENTRIES>
<ALLINVENTORYENTRIES>
<STOCKITEMNAME>Raw Material A</STOCKITEMNAME>
<ACTUALQTY>60 Nos</ACTUALQTY>
<RATE>110 /Nos</RATE>
<AMOUNT>6600</AMOUNT>
<HSNCODE>5678</HSNCODE>
</ALLINVENTORYENTRIES>
</VOUCHER>

</DATA></BODY></ENVELOPE>"""


def fake_send(xml):
    xml_str = xml if isinstance(xml, str) else xml.decode("utf-8", errors="ignore")
    if "Company List" in xml_str:
        return make_response(COMPANIES_XML)
    if "Ledger Fields" in xml_str:
        return make_response(LEDGERS_XML)
    if "Group Fields" in xml_str:
        return make_response(GROUPS_XML)
    if "JTech Vouchers" in xml_str:
        return make_response(VOUCHERS_XML)
    return make_response(b"<ENVELOPE></ENVELOPE>")


def main():
    # 0. Activate a Business tier test license (signed with test key)
    #    so all gated features (GSTR-1, GSTR-3B, Excel, etc.) work
    from scripts.issue_license import issue_license
    license_path = issue_license(
        customer_name="Smoke Test Co",
        customer_email="smoke@test.com",
        tier="business",
        use_test_key=True,
        output_dir=Path("/tmp/jtech_smoke_licenses"),
    )
    from core.licensing import activate_license, reload_license
    activate_license(license_path)
    reload_license()
    print(f"[0] Activated Business-tier test license: {license_path.name}")

    from core.feature_flags import current_tier, is_enabled
    assert current_tier() == "business"
    assert is_enabled("report_gstr1")
    print(f"[0b] Current tier: {current_tier()}, GSTR-1 enabled: {is_enabled('report_gstr1')}")

    # 1. Sync companies
    from storage.company_registry import sync_companies, select_company
    with patch("modules.company_reader.send_tally_request", side_effect=fake_send):
        companies = sync_companies()
    assert len(companies) == 1, f"Expected 1 company, got {len(companies)}"
    select_company(companies[0]["id"])
    print(f"[1] Synced & selected company: {companies[0]['name']}")

    # 2. Read ledgers + groups (should populate sync_runs)
    with patch("core.connection.send_tally_request", side_effect=fake_send):
        from modules.ledger_reader import read_ledgers
        ledgers = read_ledgers()
        from modules.group_reader import read_groups
        groups = read_groups()
    assert len(ledgers) == 6, f"Expected 6 ledgers, got {len(ledgers)}"
    assert len(groups) == 5
    print(f"[2] Read {len(ledgers)} ledgers + {len(groups)} groups")

    # 3. Verify sync_runs audit records were created
    from storage.sync_runs import list_sync_runs
    runs = list_sync_runs()
    assert len(runs) >= 2, f"Expected >=2 sync runs, got {len(runs)}"
    print(f"[3] sync_runs audit log: {len(runs)} entries")
    for r in runs[:3]:
        print(f"    #{r['id']} {r['sync_type']}/{r['reader_name']} status={r['status']} read={r['records_read']}")

    # 4. Read vouchers - exercises bulk insert + GST extraction.
    # Multiple monthly chunks each return the same XML; the reader
    # accumulates them as raw reads, and bulk insert deduplicates.
    with patch("core.connection.send_tally_request", side_effect=fake_send):
        from modules.transactions.voucher_reader import read_vouchers
        vouchers = read_vouchers(date(2024, 4, 1), date(2024, 5, 31))
    # Find the voucher with GST fields populated
    gst_voucher = next(
        (v for v in vouchers if v.get("party_gstin")),
        None,
    )
    assert gst_voucher is not None, "Expected at least one voucher with GST"
    assert gst_voucher["party_gstin"] == "27ABCDE1234F1Z5"
    assert gst_voucher["place_of_supply"] == "Maharashtra"
    assert len(gst_voucher["inventory_allocations"]) == 1
    inv = gst_voucher["inventory_allocations"][0]
    assert inv["hsn_code"] == "1234"
    assert inv["gst_rate"] == 18.0
    assert inv["cgst_amount"] == 90.0
    assert inv["sgst_amount"] == 90.0
    print(f"[4] GST extraction verified: "
          f"party_gstin={gst_voucher['party_gstin']}, "
          f"HSN={inv['hsn_code']}, rate={inv['gst_rate']}%, "
          f"CGST={inv['cgst_amount']} SGST={inv['sgst_amount']}")

    # 5. Verify bulk insert wrote them
    from storage.repositories.voucher_repo import list_vouchers
    stored = list_vouchers(companies[0]["id"])
    assert len(stored) == 5, f"Expected 5 stored vouchers (2 sales + 3 purchases), got {len(stored)}"
    print(f"[5] Bulk insert verified: {len(stored)} vouchers in DB")

    # 6. Trial balance
    from reports.trial_balance import generate_trial_balance
    tb = generate_trial_balance(date(2024, 4, 1), date(2024, 5, 31))
    print(f"[6] Trial balance: {len(tb['rows'])} rows, "
          f"debit={tb['total_debit']} credit={tb['total_credit']}")

    # 7. Aging report
    from reports.aging import generate_aging_report
    aging = generate_aging_report(as_on=date(2024, 6, 1), party_type="debtors")
    assert aging["debtors"] is not None
    print(f"[7] Aging (debtors): grand total = {aging['debtors']['grand_total']}")
    for bucket, total in aging["debtors"]["bucket_totals"].items():
        print(f"    {bucket}: {total}")

    # 8. GSTR-1
    from reports.gstr1 import generate_gstr1
    gstr1 = generate_gstr1(date(2024, 4, 1), date(2024, 5, 31))
    print(f"[8] GSTR-1: sections={list(gstr1['section_totals'].keys())}, "
          f"grand_total_taxable={gstr1['grand_total']['taxable_value']}")
    if gstr1["hsn_summary"]:
        print(f"    HSN rows: {len(gstr1['hsn_summary'])}")

    # 9. Excel export
    from reports.excel_export import export_report
    params = {"date_from_obj": date(2024, 4, 1), "date_to_obj": date(2024, 5, 31)}
    xlsx_bytes = export_report("trial_balance", params)
    assert len(xlsx_bytes) > 1000
    # Verify it's a valid xlsx (zip)
    assert zipfile.is_zipfile(io.BytesIO(xlsx_bytes))
    print(f"[9] Excel export: trial_balance.xlsx = {len(xlsx_bytes)} bytes (valid zip)")

    # Excel export for GSTR-1 too
    xlsx_gstr1 = export_report("gstr1", params)
    assert len(xlsx_gstr1) > 1000
    print(f"[9b] Excel export: gstr1.xlsx = {len(xlsx_gstr1)} bytes")

    # 10. Data freshness
    from services.sync_service import get_data_freshness
    freshness = get_data_freshness()
    assert freshness["last_master_sync_at"] is not None
    assert freshness["last_voucher_sync_at"] is not None
    print(f"[10] Freshness: master={freshness['last_master_sync_at'][:19]}, "
          f"voucher={freshness['last_voucher_sync_at'][:19]}")

    # 11. Purchase analysis (full FY)
    from reports.purchase_analysis import generate_purchase_analysis
    pa = generate_purchase_analysis(financial_year="2024-25")
    assert pa["summary"]["total_purchase_value"] > 0, \
        f"Expected purchases > 0, got {pa['summary']}"
    assert pa["summary"]["unique_suppliers"] == 2, \
        f"Expected 2 suppliers (XYZ + ABC), got {pa['summary']['unique_suppliers']}"
    assert pa["summary"]["unique_items"] == 1, \
        f"Expected 1 item (Raw Material A), got {pa['summary']['unique_items']}"
    print(f"[11] Purchase analysis FY {pa['financial_year']}:")
    print(f"     Total purchases: ₹{pa['summary']['total_purchase_value']:,.2f}")
    print(f"     Net purchases:   ₹{pa['summary']['net_purchase_value']:,.2f}")
    print(f"     Suppliers:       {pa['summary']['unique_suppliers']}")
    print(f"     Items:           {pa['summary']['unique_items']}")
    print(f"     Months covered:  {len(pa['monthly_breakdown'])}")
    for m in pa["monthly_breakdown"]:
        print(f"       {m['month']}: ₹{m['net_value']:,.2f} ({m['voucher_count']} vch)")
    for s in pa["supplier_breakdown"]:
        print(f"     Supplier: {s['supplier']} = ₹{s['total_value']:,.2f}")
    for i in pa["item_breakdown"]:
        print(f"     Item:     {i['item']} qty={i['total_qty']} avg_rate=₹{i['avg_rate']}")
    for pt in pa["price_trends"]:
        print(f"     Trend:    {pt['item']} ₹{pt['first_rate']} -> ₹{pt['last_rate']} "
              f"({pt['change_pct']}%, {pt['trend_direction']})")

    # 12. Purchase analysis Excel export
    xlsx_pa = export_report(
        "purchase_analysis",
        {"fy": "2024-25"},
    )
    assert len(xlsx_pa) > 1000
    assert zipfile.is_zipfile(io.BytesIO(xlsx_pa))
    print(f"[12] Excel export: purchase_analysis.xlsx = {len(xlsx_pa)} bytes (valid zip)")

    # 13. Purchase analysis with supplier filter
    pa_filtered = generate_purchase_analysis(
        financial_year="2024-25",
        supplier="XYZ",
    )
    assert pa_filtered["summary"]["unique_suppliers"] == 1
    print(f"[13] Filtered (supplier=XYZ): "
          f"{pa_filtered['summary']['unique_suppliers']} supplier, "
          f"₹{pa_filtered['summary']['total_purchase_value']:,.2f}")

    # 14. GSTIN validation
    from core.gstin_validator import validate_gstin, get_state_name
    # 27ABCDE1234F1Z5 is a commonly-used sample GSTIN. The format checks
    # pass but checksum may not match (sample only). Verify format.
    gstin_result = validate_gstin("27ABCDE1234F1Z5")
    # Format should pass: 15 chars, state 27=Maharashtra, PAN format, Z at pos 14
    assert gstin_result["details"]["state_name"] == "Maharashtra"
    assert gstin_result["details"]["pan"] == "ABCDE1234F"
    assert gstin_result["details"]["entity_type"] == "1"
    print(f"[14] GSTIN format validation: 27ABCDE1234F1Z5 -> "
          f"state={gstin_result['details']['state_name']}, "
          f"PAN={gstin_result['details']['pan']}")

    invalid_gstin = validate_gstin("INVALID123")
    assert not invalid_gstin["valid"]
    print(f"[14b] Invalid GSTIN correctly rejected: "
          f"{len(invalid_gstin['errors'])} errors")

    # Test state extraction
    assert get_state_name("29AAACR5055K1Z5") == "Karnataka"
    print(f"[14c] State extraction: 29AAACR5055K1Z5 -> Karnataka ✓")

    # 15. Ratio analysis
    from reports.ratio_analysis import generate_ratio_analysis
    ratios = generate_ratio_analysis(
        as_on=date(2024, 6, 30),
        period_from=date(2024, 4, 1),
        period_to=date(2024, 6, 30),
    )
    print(f"[15] Ratio analysis: current={ratios['liquidity_ratios']['current_ratio']}, "
          f"debt-equity={ratios['leverage_ratios']['debt_equity']}")

    # 16. MIS dashboard
    from reports.mis_dashboard import generate_mis_dashboard
    mis = generate_mis_dashboard(as_on=date(2024, 6, 30))
    print(f"[16] MIS Dashboard: revenue_ytd=₹{mis['kpis']['revenue_ytd']:,.2f}, "
          f"alerts={len(mis['alerts'])}")

    # 17. Voucher locking
    from core.voucher_locking import (
        lock_voucher, unlock_voucher, is_voucher_locked, ensure_lock_column,
    )
    ensure_lock_column()
    test_voucher_id = stored[0]["id"]  # first stored voucher
    lock_voucher(test_voucher_id, locked_by="smoke_test")
    assert is_voucher_locked(test_voucher_id)
    print(f"[17] Voucher locking: voucher {test_voucher_id} locked ✓")
    unlock_voucher(test_voucher_id)
    assert not is_voucher_locked(test_voucher_id)
    print(f"[17b] Voucher unlocked ✓")

    # 18. Godown stock summary
    from reports.godown_stock_summary import generate_godown_stock_summary
    gs = generate_godown_stock_summary(as_on=date(2024, 6, 30))
    print(f"[18] Godown stock summary: {gs['summary']['total_godowns']} godowns, "
          f"{gs['summary']['total_items']} items")

    # 19. Cheque printing (mock - no Payment voucher in test data)
    from reports.cheque_printing import list_supported_banks
    banks = list_supported_banks()
    assert len(banks) >= 6
    print(f"[19] Cheque printing: {len(banks)} bank layouts available")

    # 20. Barcode printing
    from reports.barcode_printing import generate_single_barcode
    barcode_path = generate_single_barcode("TEST123", "code128")
    assert barcode_path.exists()
    assert barcode_path.stat().st_size > 100
    print(f"[20] Barcode generated: {barcode_path.name} "
          f"({barcode_path.stat().st_size} bytes)")

    # 21. Excel import template + dry run
    from modules.imports.excel_voucher_import import generate_template
    template_path = generate_template()
    assert template_path.exists()
    print(f"[21] Excel template generated: {template_path.name}")

    # 22. JSON/XML import (round-trip with our own export)
    export_path = Path("/tmp/jtech_smoke_test_vouchers.json")
    with open(export_path, "w") as f:
        json.dump(vouchers, f, default=str)
    from modules.imports.tally_xml_import import import_vouchers_auto
    imp_result = import_vouchers_auto(export_path, dry_run=True)
    assert imp_result["vouchers_found"] > 0
    print(f"[22] JSON import (dry run): {imp_result['vouchers_found']} vouchers found")

    print("\nSMOKE TEST PASSED - all features working end-to-end")


if __name__ == "__main__":
    main()
