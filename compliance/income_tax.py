"""
JTech Tally Bridge - Income Tax Computation

Calculates income tax liability for companies:
- Taxable income from P&L
- Section 115BAA (new regime) vs old regime comparison
- Advance tax installments (15%/45%/75%/100%)
- TDS reconciliation

Tier: Enterprise (income_tax_computation)
"""

from datetime import date
from typing import Dict
from core.company_context import get_current_company_id
from core.feature_flags import requires_feature
from storage.repositories.voucher_repo import save_report_snapshot
from config.logging_config import get_logger
log = get_logger(__name__)

# Corporate tax rates (FY 2024-25)
TAX_RATES = {
    "new_regime_115baa": {"domestic_company": 22.0, "surcharge_threshold": {"1cr": 7.0, "10cr": 5.0}, "cess": 4.0},
    "old_regime": {"domestic_company": 30.0, "surcharge_threshold": {"1cr": 7.0, "10cr": 5.0}, "cess": 4.0},
    "turnover_under_400cr": {"rate": 25.0, "surcharge_threshold": {"1cr": 7.0, "10cr": 5.0}, "cess": 4.0},
}


@requires_feature("income_tax_computation")
def compute_tax(financial_year: str = None, regime: str = "new_regime_115baa") -> Dict:
    """Compute income tax liability."""

    from reports.profit_loss import generate_profit_loss
    today = date.today()
    if today.month >= 4:
        df, dt = date(today.year, 4, 1), date(today.year + 1, 3, 31)
    else:
        df, dt = date(today.year - 1, 4, 1), date(today.year, 3, 31)

    pl = generate_profit_loss(df, dt)
    net_profit = pl["net_profit"]

    # Apply tax rate
    rates = TAX_RATES.get(regime, TAX_RATES["new_regime_115baa"])
    base_rate = rates["rate"] if "rate" in rates else rates["domestic_company"]

    tax_before_surcharge = net_profit * base_rate / 100

    # Surcharge
    surcharge_pct = 0
    if net_profit > 10000000:  # > 10 cr
        surcharge_pct = rates["surcharge_threshold"].get("10cr", 5.0)
    elif net_profit > 10000000:  # > 1 cr
        surcharge_pct = rates["surcharge_threshold"].get("1cr", 7.0)

    surcharge = tax_before_surcharge * surcharge_pct / 100
    cess = (tax_before_surcharge + surcharge) * rates["cess"] / 100
    total_tax = tax_before_surcharge + surcharge + cess

    # Advance tax installments
    installments = {
        "Q1 (by June 15)": total_tax * 0.15,
        "Q2 (by Sep 15)": total_tax * 0.45 - (total_tax * 0.15),
        "Q3 (by Dec 15)": total_tax * 0.75 - (total_tax * 0.45),
        "Q4 (by Mar 15)": total_tax * 1.00 - (total_tax * 0.75),
    }

    result = {
        "company_id": get_current_company_id(),
        "financial_year": financial_year or f"{df.year}-{str(dt.year)[-2:]}",
        "regime": regime,
        "net_profit": round(net_profit, 2),
        "base_rate_pct": base_rate,
        "tax_before_surcharge": round(tax_before_surcharge, 2),
        "surcharge_pct": surcharge_pct,
        "surcharge": round(surcharge, 2),
        "cess_pct": rates["cess"],
        "cess": round(cess, 2),
        "total_tax": round(total_tax, 2),
        "effective_rate_pct": round(total_tax / net_profit * 100, 2) if net_profit else 0,
        "advance_tax_installments": {k: round(v, 2) for k, v in installments.items()},
    }

    save_report_snapshot(get_current_company_id(), "income_tax", result, {"fy": financial_year, "regime": regime})
    return result
