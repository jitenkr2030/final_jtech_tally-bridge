"""
JTech Tally Bridge - Voucher template management

Reusable voucher templates for common business transactions. Each template
encodes the voucher type, default party/ledger, narration pattern, inventory
items, and amount calculation logic. Applying a template produces a fully
formed voucher dict ready to be passed to
`core.tally_writer.build_*_voucher()` followed by `create_voucher()`.

Examples of built-in templates (auto-seeded on import):
  - Cash Sale Template
  - Credit Sale with 18% GST
  - Rent Payment Template
  - Salary Payment Template
  - Purchase Order Template

Storage: in-memory `_templates` dict (keyed by template name). No DB
schema changes required.

Tier: Pro
Feature flag: voucher_templates
"""

from __future__ import annotations

import copy
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from config.logging_config import get_logger
from core.feature_flags import requires_feature

log = get_logger(__name__)


# Allowed voucher types (mirror core.tally_writer build_* helpers)
SUPPORTED_TEMPLATE_TYPES = {
    "sales", "purchase", "receipt", "payment", "journal",
}


# ----------------------------------------------------------------------------
# In-memory registry
# ----------------------------------------------------------------------------

_templates: Dict[str, Dict[str, Any]] = {}


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def _coerce_amount(value: Any) -> float:
    """Parse amount-ish input to float; defaults to 0.0."""

    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        cleaned = re.sub(r"[^0-9.\-]", "", str(value))
        return float(cleaned) if cleaned else 0.0
    except (TypeError, ValueError):
        return 0.0


def _render_narration(template_text: str, context: Dict[str, Any]) -> str:
    """
    Render a narration template by substituting {placeholders}.

    Unknown placeholders are left untouched (so the user sees them
    rather than getting a silent empty string).
    """

    if not template_text:
        return ""

    try:
        return template_text.format(**context)
    except (KeyError, IndexError):
        # Fall back to manual substitution that ignores missing keys
        def _replace(match):
            key = match.group(1)
            return str(context.get(key, match.group(0)))

        return re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", _replace, template_text)


def _compute_amount(amount_calc: Any, context: Dict[str, Any]) -> float:
    """
    Resolve the voucher amount.

    `amount_calc` may be:
      - A number (int/float) → returned as-is
      - A string starting with "=" → simple formula evaluated against context
        e.g. "= qty * rate + gst_amount"
      - A callable → invoked with the context dict
      - A dict {"qty": .., "rate": .., "gst": ..} → sum of products
    """

    if amount_calc is None:
        # Sum inventory item amounts
        items = context.get("inventory_items") or []
        return sum(_coerce_amount(i.get("amount")) for i in items)

    if isinstance(amount_calc, (int, float)):
        return float(amount_calc)

    if callable(amount_calc):
        try:
            return float(amount_calc(context))
        except Exception as exc:  # pragma: no cover - defensive
            log.warning("amount_calc callable failed: %s", exc)
            return 0.0

    if isinstance(amount_calc, dict):
        total = 0.0
        for key, multiplier in amount_calc.items():
            total += _coerce_amount(context.get(key)) * _coerce_amount(multiplier)
        return total

    if isinstance(amount_calc, str):
        formula = amount_calc.strip()
        if formula.startswith("="):
            expr = formula[1:].strip()
            # Sanitize: only allow digits, operators, names, whitespace, dots
            if not re.fullmatch(r"[a-zA-Z0-9_\.\+\-\*\/\(\)\s]+", expr):
                log.warning("Unsafe amount formula rejected: %r", expr)
                return 0.0
            try:
                # Build a restricted namespace
                safe_ctx = {k: _coerce_amount(v) for k, v in context.items()}
                return float(eval(expr, {"__builtins__": {}}, safe_ctx))  # noqa: S307
            except Exception as exc:  # pragma: no cover - defensive
                log.warning("amount formula eval failed: %r → %s", expr, exc)
                return 0.0
        # Numeric string
        return _coerce_amount(formula)

    return 0.0


def _build_inventory_items(template_items: List[Dict], overrides: Dict[str, Any]) -> List[Dict]:
    """
    Materialize inventory items from the template, applying override items.

    `overrides["inventory_items"]` (if provided) replaces the template's items
    entirely; otherwise each template item is copied and any matching override
    fields are merged in.
    """

    override_items = overrides.get("inventory_items")
    if override_items is not None:
        return [
            {
                "stock_item": it.get("stock_item", ""),
                "qty": _coerce_amount(it.get("qty")),
                "rate": _coerce_amount(it.get("rate")),
                "amount": _coerce_amount(
                    it.get("amount", _coerce_amount(it.get("qty")) * _coerce_amount(it.get("rate"))
                    ),
                ),
            }
            for it in override_items
        ]

    items = []
    for it in template_items or []:
        copy_item = copy.deepcopy(it)
        copy_item["qty"] = _coerce_amount(copy_item.get("qty"))
        copy_item["rate"] = _coerce_amount(copy_item.get("rate"))
        if copy_item.get("amount") is None:
            copy_item["amount"] = copy_item["qty"] * copy_item["rate"]
        else:
            copy_item["amount"] = _coerce_amount(copy_item["amount"])
        items.append(copy_item)
    return items


# ----------------------------------------------------------------------------
# CRUD
# ----------------------------------------------------------------------------

def _register_template(name: str, template_type: str, fields: Dict[str, Any],
                       default_values: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Internal (non-tier-gated) template registration used for seeding."""

    if not name or not isinstance(name, str):
        raise ValueError("Template name must be a non-empty string")

    template_type = (template_type or "").lower().strip()
    if template_type not in SUPPORTED_TEMPLATE_TYPES:
        raise ValueError(
            f"Unsupported template_type: {template_type!r}. "
            f"Must be one of {sorted(SUPPORTED_TEMPLATE_TYPES)}"
        )

    if not isinstance(fields, dict):
        raise ValueError("fields must be a dict")

    template = {
        "name": name.strip(),
        "type": template_type,
        "party_default": fields.get("party_default", ""),
        "sales_ledger_default": fields.get("sales_ledger_default", "Sales"),
        "purchase_ledger_default": fields.get("purchase_ledger_default", "Purchases"),
        "bank_ledger_default": fields.get("bank_ledger_default", "Bank A/C"),
        "debit_ledger_default": fields.get("debit_ledger_default", ""),
        "credit_ledger_default": fields.get("credit_ledger_default", ""),
        "narration_template": fields.get("narration_template", ""),
        "inventory_items_template": list(fields.get("inventory_items_template", []) or []),
        "amount_calc": fields.get("amount_calc"),
        "default_values": dict(default_values or {}),
        "created_at": datetime.utcnow().isoformat(timespec="seconds"),
    }

    _templates[template["name"]] = template
    return template


@requires_feature("voucher_templates")
def create_template(name: str, template_type: str, fields: Dict[str, Any],
                    default_values: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Create and register a voucher template.

    Args:
        name: unique template name
        template_type: one of SUPPORTED_TEMPLATE_TYPES
        fields: dict of template attributes. Recognised keys:
            - party_default (str)
            - sales_ledger_default (str)
            - purchase_ledger_default (str)
            - bank_ledger_default (str)
            - debit_ledger_default / credit_ledger_default (for journal)
            - narration_template (str with {placeholders})
            - inventory_items_template (list of {stock_item, qty, rate, amount?})
            - amount_calc (number / "=formula" / callable / dict)
        default_values: optional override of defaults when applying template
            (e.g. {"party": "Walk-in Customer"})

    Returns:
        The stored template dict.
    """

    template = _register_template(name, template_type, fields, default_values)
    log.info("Voucher template created: %s (%s)", template["name"], template_type)
    return template


def list_templates() -> List[Dict[str, Any]]:
    """Return all registered templates as a list (sorted by name)."""

    return sorted(_templates.values(), key=lambda t: t["name"])


def get_template(name: str) -> Optional[Dict[str, Any]]:
    """Return a single template by name, or None if not found."""

    return _templates.get(name)


def delete_template(name: str) -> bool:
    """Remove a template by name. Returns True if deleted, False if missing."""

    if name in _templates:
        del _templates[name]
        log.info("Voucher template deleted: %s", name)
        return True
    return False


# ----------------------------------------------------------------------------
# Apply
# ----------------------------------------------------------------------------

def apply_template(name: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Instantiate a voucher from a template plus caller overrides.

    Args:
        name: template name
        overrides: optional dict overriding any of:
            - voucher_number (required in practice)
            - voucher_date (YYYYMMDD or date/datetime object)
            - party
            - sales_ledger / purchase_ledger / bank_ledger
            - debit_ledger / credit_ledger (journal)
            - narration (string) or narration_context (dict for placeholder fill)
            - inventory_items (list — replaces template items)
            - amount (overrides formula)
            - extra_amount_context (dict merged into formula context)

    Returns:
        Voucher dict ready for `core.tally_writer.build_*_voucher()`.
        Always includes a `voucher_type` key matching the template type.
    """

    template = _templates.get(name)
    if not template:
        raise KeyError(f"Voucher template not found: {name!r}")

    overrides = overrides or {}
    defaults = template.get("default_values", {}) or {}
    merged = {**defaults, **overrides}

    vtype = template["type"]
    voucher_number = merged.get("voucher_number", "")
    voucher_date = merged.get("voucher_date", date.today().strftime("%Y%m%d"))
    if isinstance(voucher_date, (date, datetime)):
        voucher_date = voucher_date.strftime("%Y%m%d")

    party = merged.get("party") or template.get("party_default", "")
    sales_ledger = merged.get("sales_ledger") or template.get("sales_ledger_default", "Sales")
    purchase_ledger = (merged.get("purchase_ledger")
                       or template.get("purchase_ledger_default", "Purchases"))
    bank_ledger = merged.get("bank_ledger") or template.get("bank_ledger_default", "Bank A/C")
    debit_ledger = merged.get("debit_ledger") or template.get("debit_ledger_default", "")
    credit_ledger = merged.get("credit_ledger") or template.get("credit_ledger_default", "")

    inventory_items = _build_inventory_items(
        template.get("inventory_items_template", []), merged,
    )

    # Compute amount
    amount_context = {
        "party": party,
        "inventory_items": inventory_items,
        "qty": sum(_coerce_amount(i.get("qty")) for i in inventory_items),
        "rate": (_coerce_amount(inventory_items[0].get("rate")) if inventory_items else 0),
    }
    amount_context.update(merged.get("extra_amount_context", {}))
    amount = (merged.get("amount")
              if merged.get("amount") is not None
              else _compute_amount(template.get("amount_calc"), amount_context))
    amount = round(_coerce_amount(amount), 2)

    # Narration
    narration_template = template.get("narration_template", "")
    narration_context = {
        "party": party,
        "amount": amount,
        "voucher_number": voucher_number,
        "voucher_date": voucher_date,
        **(merged.get("narration_context", {})),
    }
    if merged.get("narration"):
        narration = str(merged["narration"])
    else:
        narration = _render_narration(narration_template, narration_context)

    # Build the voucher dict in a shape compatible with core.tally_writer
    voucher = {
        "voucher_type": vtype.capitalize() if vtype != "sales" else "Sales",
        "voucher_number": voucher_number,
        "voucher_date": str(voucher_date),
        "party": party,
        "narration": narration,
        "amount": amount,
        "inventory_allocations": inventory_items,
        "ledger_allocations": [],  # populated by build_*_voucher helper downstream
        "template_name": template["name"],
    }

    # Normalise voucher_type to TallyPrime casing
    _TYPE_CASE = {
        "sales": "Sales", "purchase": "Purchase",
        "receipt": "Receipt", "payment": "Payment", "journal": "Journal",
    }
    voucher["voucher_type"] = _TYPE_CASE.get(vtype, vtype.capitalize())

    # Stash defaults on the voucher so callers can pass to the right build_* helper
    voucher["_template_defaults"] = {
        "sales_ledger": sales_ledger,
        "purchase_ledger": purchase_ledger,
        "bank_ledger": bank_ledger,
        "debit_ledger": debit_ledger,
        "credit_ledger": credit_ledger,
    }
    return voucher


# ----------------------------------------------------------------------------
# Convenience: convert applied voucher to tally_writer voucher
# ----------------------------------------------------------------------------

def apply_and_build(name: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Apply a template and immediately build the concrete voucher dict using
    the matching `core.tally_writer.build_*_voucher()` helper.

    Returns the voucher dict ready for `create_voucher()`.
    """

    from core.tally_writer import (
        build_sales_voucher, build_purchase_voucher,
        build_receipt_voucher, build_payment_voucher,
        build_journal_voucher,
    )

    applied = apply_template(name, overrides)
    tdef = applied.pop("_template_defaults", {})
    vtype = applied["voucher_type"]
    common = {
        "voucher_number": applied["voucher_number"],
        "voucher_date": applied["voucher_date"],
        "narration": applied["narration"],
    }

    if vtype == "Sales":
        return build_sales_voucher(
            customer_name=applied["party"], amount=applied["amount"],
            sales_ledger=tdef["sales_ledger"],
            inventory_items=applied["inventory_allocations"], **common,
        )
    if vtype == "Purchase":
        return build_purchase_voucher(
            supplier_name=applied["party"], amount=applied["amount"],
            purchase_ledger=tdef["purchase_ledger"],
            inventory_items=applied["inventory_allocations"], **common,
        )
    if vtype == "Receipt":
        return build_receipt_voucher(
            customer_name=applied["party"], amount=applied["amount"],
            bank_ledger=tdef["bank_ledger"], **common,
        )
    if vtype == "Payment":
        return build_payment_voucher(
            supplier_name=applied["party"], amount=applied["amount"],
            bank_ledger=tdef["bank_ledger"], **common,
        )
    if vtype == "Journal":
        return build_journal_voucher(
            debit_ledger=tdef["debit_ledger"], credit_ledger=tdef["credit_ledger"],
            amount=applied["amount"], **common,
        )

    raise ValueError(f"Unsupported voucher type for build helper: {vtype!r}")


# ----------------------------------------------------------------------------
# Seed built-in templates (auto-registered on import)
# ----------------------------------------------------------------------------

def _seed_builtin_templates() -> None:
    """Register a handful of example templates if the registry is empty.

    Uses the internal `_register_template` helper so seeding works
    regardless of the current tier (templates themselves are inert data;
    only *applying* a template requires the feature flag).
    """

    if _templates:
        return

    # 1. Cash Sale Template
    _register_template(
        name="Cash Sale Template",
        template_type="sales",
        fields={
            "party_default": "Cash Customer",
            "sales_ledger_default": "Sales",
            "bank_ledger_default": "Cash in Hand",
            "narration_template": "Cash sale to {party} for {amount} (bill {voucher_number})",
            "inventory_items_template": [],
            "amount_calc": None,  # sum of inventory items
        },
    )

    # 2. Credit Sale with 18% GST
    _register_template(
        name="Credit Sale with 18% GST",
        template_type="sales",
        fields={
            "party_default": "Credit Customer",
            "sales_ledger_default": "Sales",
            "narration_template": "Credit sale {voucher_number} to {party}; GST @18%",
            "inventory_items_template": [],
            "amount_calc": "= taxable * 1.18",
        },
        default_values={"extra_amount_context": {"taxable": 1000}},
    )

    # 3. Rent Payment Template
    _register_template(
        name="Rent Payment Template",
        template_type="payment",
        fields={
            "party_default": "Landlord",
            "bank_ledger_default": "Bank A/C",
            "narration_template": "Monthly rent paid to {party} for bill {voucher_number}",
            "amount_calc": 25000,
        },
    )

    # 4. Salary Payment Template
    _register_template(
        name="Salary Payment Template",
        template_type="payment",
        fields={
            "party_default": "Employee Salary Account",
            "bank_ledger_default": "Bank A/C",
            "narration_template": "Salary for {voucher_date} paid to {party}",
            "amount_calc": None,  # caller provides amount
        },
    )

    # 5. Purchase Order Template
    _register_template(
        name="Purchase Order Template",
        template_type="purchase",
        fields={
            "party_default": "Supplier",
            "purchase_ledger_default": "Purchases",
            "narration_template": "Purchase from {party} (PO {voucher_number})",
            "inventory_items_template": [],
            "amount_calc": None,
        },
    )

    log.info("Seeded %d built-in voucher templates", len(_templates))


# Auto-seed on import (best effort — failure is logged, not raised)
try:
    _seed_builtin_templates()
except Exception as exc:  # pragma: no cover - defensive
    log.warning("Built-in voucher template seeding skipped: %s", exc)
