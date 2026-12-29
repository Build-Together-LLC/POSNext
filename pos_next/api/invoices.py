# -*- coding: utf-8 -*-
# Copyright (c) 2025, BrainWise and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import json
import time
import frappe
from frappe import _
from frappe.utils import (
    flt,
    cint,
    nowdate,
    nowtime,
    get_datetime,
    cstr,
    format_datetime,
    get_fullname,
)
from erpnext.stock.doctype.batch.batch import get_batch_qty, get_batch_no
from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

try:
    from erpnext.accounts.doctype.pricing_rule.pricing_rule import (
        apply_pricing_rule as erpnext_apply_pricing_rule,
    )
    from erpnext.accounts.doctype.pricing_rule.utils import (
        get_applied_pricing_rules as erpnext_get_applied_pricing_rules,
    )
except Exception:  # pragma: no cover - ERPNext not installed in some environments
    erpnext_apply_pricing_rule = None
    erpnext_get_applied_pricing_rules = None


# Roles allowed to clear held POS drafts that belong to another cashier
# (see delete_all_pos_drafts).
POS_DRAFT_MANAGER_ROLES = ("System Manager", "Sales Manager", "Accounts Manager")
PRICE_MANAGER_ROLE = "Price Manager"


# ==========================================
# Helper Functions
# ==========================================


def get_payment_account(mode_of_payment, company):
    """
    Get account for mode of payment.
    Tries multiple fallback methods to find a suitable account.
    """
    # Try 1: Mode of Payment Account table
    account = frappe.db.get_value(
        "Mode of Payment Account",
        {"parent": mode_of_payment, "company": company},
        "default_account",
    )
    if account:
        return {"account": account}

    # Try 2: POS Payment Method from POS Profile
    account = frappe.db.sql(
        """
		SELECT ppm.default_account
		FROM `tabPOS Payment Method` ppm
		INNER JOIN `tabPOS Profile` pp ON ppm.parent = pp.name
		WHERE ppm.mode_of_payment = %s
		AND pp.company = %s
		AND ppm.default_account IS NOT NULL
		LIMIT 1
	""",
        (mode_of_payment, company),
        as_dict=1,
    )

    if account and account[0].default_account:
        return {"account": account[0].default_account}

    # Try 3: Company default cash account (for cash payments)
    if "cash" in mode_of_payment.lower():
        account = frappe.get_value("Company", company, "default_cash_account")
        if account:
            return {"account": account}

    # Try 4: Company default bank account
    account = frappe.get_value("Company", company, "default_bank_account")
    if account:
        return {"account": account}

    # Try 5: Any Cash/Bank account for the company
    account = frappe.db.get_value(
        "Account",
        {"company": company, "account_type": ["in", ["Cash", "Bank"]], "is_group": 0},
        "name",
    )
    if account:
        return {"account": account}

    # No account found - throw error
    frappe.throw(
        _(
            "Please set default Cash or Bank account in Mode of Payment {0} or set default accounts in Company {1}"
        ).format(mode_of_payment, company),
        title=_("Missing Account"),
    )


def _has_price_manager_role():
    return PRICE_MANAGER_ROLE in frappe.get_roles(frappe.session.user)


def _normalize_applied_pricing_rules(applied_pricing_rules, item_count=0):
    if isinstance(applied_pricing_rules, str):
        applied_pricing_rules = json.loads(applied_pricing_rules or "[]")

    if not isinstance(applied_pricing_rules, list):
        applied_pricing_rules = []

    rows = []
    for row in applied_pricing_rules:
        if isinstance(row, str):
            row = [row]
        if isinstance(row, (list, tuple, set)):
            rows.append([rule for rule in row if rule])
        else:
            rows.append([])

    while len(rows) < item_count:
        rows.append([])

    return rows


def _validate_discount_edit_permission(invoice_doc, applied_pricing_rules=None):
    """Restrict cashier-entered discounts to users with Price Manager role.

    bt-autorider merge: backend enforcement for the POS discount UI restriction.
    Pricing-rule item discounts and coupon invoice discounts are system-driven
    POS discounts, so they stay allowed for regular cashiers.
    """
    if _has_price_manager_role():
        return

    if flt(invoice_doc.get("discount_amount") or 0) and not invoice_doc.get("coupon_code"):
        frappe.throw(
            _("Only users with the Price Manager role can edit discounts in POSNext."),
            frappe.PermissionError,
        )

    items = invoice_doc.get("items", [])
    rule_rows = _normalize_applied_pricing_rules(applied_pricing_rules, len(items))

    for index, item in enumerate(items):
        has_discount = flt(item.get("discount_percentage") or 0) or flt(
            item.get("discount_amount") or 0
        )
        if not has_discount:
            continue

        if rule_rows[index]:
            continue

        frappe.throw(
            _("Only users with the Price Manager role can edit item discounts in POSNext."),
            frappe.PermissionError,
        )


# ==========================================
# Stock Validation Functions
# ==========================================


def _get_available_stock(item):
    """Return available stock qty for an item row."""
    warehouse = item.get("warehouse")
    batch_no = item.get("batch_no")
    item_code = item.get("item_code")

    if not item_code or not warehouse:
        return 0

    if batch_no:
        return get_batch_qty(batch_no, warehouse) or 0

    # Get stock from Bin
    bin_qty = frappe.db.get_value(
        "Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
    )
    return flt(bin_qty) or 0


def _is_stock_item(item_row):
    """Return True when the item row represents a stock item."""
    if item_row.get("is_stock_item") is not None:
        return bool(cint(item_row.get("is_stock_item")))

    item_code = item_row.get("item_code")
    if not item_code:
        return False

    return bool(cint(frappe.db.get_value("Item", item_code, "is_stock_item") or 0))


def _collect_stock_errors(items, default_warehouse=None):
    """Return list of items exceeding available stock, aggregated by item+warehouse+batch."""
    grouped = {}
    order = []

    for d in items or []:
        if flt(d.get("qty")) < 0:
            continue

        item_code = d.get("item_code")
        if not item_code or not _is_stock_item(d):
            continue

        warehouse = d.get("warehouse") or default_warehouse
        batch_no = d.get("batch_no") or None
        requested = flt(
            d.get("stock_qty")
            or (flt(d.get("qty")) * flt(d.get("conversion_factor") or 1))
        )

        key = (item_code, warehouse, batch_no)
        if key not in grouped:
            grouped[key] = {
                "item_code": item_code,
                "item_name": d.get("item_name") or item_code,
                "warehouse": warehouse,
                "batch_no": batch_no,
                "requested_qty": 0.0,
            }
            order.append(key)
        grouped[key]["requested_qty"] += requested

    errors = []
    for key in order:
        entry = grouped[key]
        available = _get_available_stock(entry)
        if entry["requested_qty"] > available:
            errors.append(
                {
                    "item_code": entry["item_code"],
                    "item_name": entry["item_name"],
                    "warehouse": entry["warehouse"],
                    "requested_qty": entry["requested_qty"],
                    "available_qty": available,
                }
            )

    return errors


def _format_stock_error_message(errors):
    """Build a human-readable stock error message naming each item and warehouse."""
    lines = []
    for err in errors:
        item_code = err.get("item_code") or _("Unknown Item")
        item_name = err.get("item_name")
        item_label = (
            f"{item_code} ({item_name})"
            if item_name and item_name != item_code
            else item_code
        )
        warehouse = err.get("warehouse") or _("Unknown Warehouse")
        lines.append(
            _(
                "Insufficient stock for {0} in warehouse {1}: requested {2}, available {3}."
            ).format(
                item_label,
                warehouse,
                flt(err.get("requested_qty")),
                flt(err.get("available_qty")),
            )
        )
    return "\n".join(lines)


def _should_block(pos_profile):
    """Check if sale should be blocked for insufficient stock."""
    # First check global ERPNext Stock Settings
    allow_negative = cint(
        frappe.db.get_single_value("Stock Settings", "allow_negative_stock") or 0
    )
    if allow_negative:
        return False

    # Check POS Settings for the specific profile
    if pos_profile:
        # Check if POS Settings allows negative stock
        pos_settings_allow_negative = cint(
            frappe.db.get_value(
                "POS Settings",
                {"pos_profile": pos_profile},
                "allow_negative_stock"
            ) or 0
        )
        if pos_settings_allow_negative:
            return False

        # Try to get custom field (may not exist in vanilla ERPNext)
        block_sale = cint(
            frappe.db.get_value(
                "POS Profile", pos_profile, "posa_block_sale_beyond_available_qty"
            )
            or 1
        )
        return bool(block_sale)

    # Default to blocking if no profile specified
    return True


def _validate_stock_items(items, pos_profile, default_warehouse=None, update_stock=1):
    """Validate stock availability for a list of item dicts before insert/submit."""
    if not cint(update_stock) or not _should_block(pos_profile):
        return

    errors = _collect_stock_errors(items, default_warehouse=default_warehouse)
    if errors:
        frappe.throw(
            _format_stock_error_message(errors),
            frappe.ValidationError,
            title=_("Insufficient Stock"),
        )


def _validate_stock_on_invoice(invoice_doc):
    """Validate stock availability before submission."""
    if invoice_doc.doctype == "Sales Invoice" and not cint(
        getattr(invoice_doc, "update_stock", 0)
    ):
        return

    # Collect all stock items to check
    items_to_check = [d.as_dict() for d in invoice_doc.items if _is_stock_item(d)]

    # Include packed items if present
    if hasattr(invoice_doc, "packed_items"):
        items_to_check.extend([d.as_dict() for d in invoice_doc.packed_items])

    _validate_stock_items(
        items_to_check,
        invoice_doc.pos_profile,
        default_warehouse=invoice_doc.get("set_warehouse"),
        update_stock=getattr(invoice_doc, "update_stock", 1),
    )


def _auto_set_return_batches(invoice_doc):
    """Assign batch numbers for return invoices without a source invoice.

    When an item requires a batch number, this function allocates the first
    available batch in FIFO order. If no batches exist in the selected
    warehouse, an informative error is raised.
    """
    if not invoice_doc.is_return or invoice_doc.get("return_against"):
        return

    for d in invoice_doc.items:
        if not d.get("item_code") or not d.get("warehouse"):
            continue

        has_batch = frappe.db.get_value("Item", d.item_code, "has_batch_no")
        if has_batch and not d.get("batch_no"):
            batch_list = (
                get_batch_qty(item_code=d.item_code, warehouse=d.warehouse) or []
            )
            batch_list = [b for b in batch_list if flt(b.get("qty")) > 0]

            if batch_list:
                # FIFO: batches are already sorted by posting/expiry in ERPNext
                d.batch_no = batch_list[0].get("batch_no")
            else:
                frappe.throw(
                    _("No batches available in {0} for {1}.").format(
                        d.warehouse, d.item_code
                    )
                )


# ==========================================
# Validation Functions
# ==========================================


@frappe.whitelist()
def validate_cart_items(items, pos_profile=None):
    """Validate cart items for available stock.

    Returns a list of item dicts where requested quantity exceeds availability.
    This can be used on the front-end for pre-submission checks.
    """
    if isinstance(items, str):
        items = json.loads(items)

    if pos_profile and not frappe.db.exists("POS Profile", pos_profile):
        pos_profile = None

    if not _should_block(pos_profile):
        return []

    errors = _collect_stock_errors(items)
    if not errors:
        return []

    return errors


@frappe.whitelist()
def validate_return_items(original_invoice_name, return_items, doctype="Sales Invoice"):
    """Ensure that return items do not exceed the quantity from the original invoice."""
    original_invoice = frappe.get_doc(doctype, original_invoice_name)
    original_item_qty = {}

    for item in original_invoice.items:
        original_item_qty[item.item_code] = (
            original_item_qty.get(item.item_code, 0) + item.qty
        )

    # Get all returned items from this invoice
    returned_items = frappe.get_all(
        doctype,
        filters={
            "return_against": original_invoice_name,
            "docstatus": 1,
            "is_return": 1,
        },
        fields=["name"],
    )

    for returned_invoice in returned_items:
        ret_doc = frappe.get_doc(doctype, returned_invoice.name)
        for item in ret_doc.items:
            if item.item_code in original_item_qty:
                original_item_qty[item.item_code] -= abs(item.qty)

    # Validate new return items
    for item in return_items:
        item_code = item.get("item_code")
        return_qty = abs(item.get("qty", 0))
        if item_code in original_item_qty and return_qty > original_item_qty[item_code]:
            return {
                "valid": False,
                "message": _(
                    "You are trying to return more quantity for item {0} than was sold."
                ).format(item_code),
            }

    return {"valid": True}


# ==========================================
# Invoice Management (Two-Step Flow)
# ==========================================


OFFLINE_ID_FIELD = "posa_offline_id"


def _offline_id_supported(doctype):
    """Whether this site carries the offline-id column. Not every site does."""
    return frappe.db.has_column(doctype, OFFLINE_ID_FIELD)


def _find_by_offline_id(doctype, offline_id):
    """The invoice already booked for this sale, by its offline id.

    The offline id is the sale's identity across a dropped connection: the
    document name may never have reached the till, but the row it names is the
    same sale. The column is unique, so resolving it here is what stops a re-sync
    from inserting a second invoice - and, because a duplicate key aborts the
    whole submit, from stranding the original draft unsubmitted.
    """
    if not offline_id or not _offline_id_supported(doctype):
        return None

    return frappe.db.get_value(
        doctype, {OFFLINE_ID_FIELD: offline_id}, ["name", "docstatus"], as_dict=True
    )


def _get_editable_invoice(doctype, invoice_name, offline_id=None):
    """Load the draft this sale points at, or None if a new document is due.

    A held draft can be resumed on more than one terminal at a time. If the first
    till submits it, the second must not quietly fall through to creating a
    second Sales Invoice for the same sale - that books the goods twice. So a
    name that exists but has left draft state is an error, not a cue to create.

    When the name is unknown here - queued offline, or lost with the connection -
    the offline id is consulted before giving up, so a retry updates the sale it
    already created instead of trying to insert it a second time.

    Returns None only when there is nothing to update: no name and no offline id
    the server has heard of, in which case the caller creates the document.
    """
    if not invoice_name and not offline_id:
        return None

    docstatus = (
        frappe.db.get_value(doctype, invoice_name, "docstatus") if invoice_name else None
    )

    if docstatus is None:
        existing = _find_by_offline_id(doctype, offline_id)
        if not existing:
            return None
        invoice_name, docstatus = existing.name, existing.docstatus

    docstatus = cint(docstatus)

    if docstatus == 1:
        frappe.throw(
            _(
                "Invoice {0} has already been submitted, most likely from another "
                "terminal. Refresh the held invoices before continuing - do not "
                "charge this sale again."
            ).format(invoice_name),
            title=_("Already Submitted"),
        )

    if docstatus == 2:
        frappe.throw(
            _("Invoice {0} has been cancelled and can no longer be edited.").format(
                invoice_name
            ),
            title=_("Invoice Cancelled"),
        )

    return frappe.get_doc(doctype, invoice_name)


def _same_timestamp(left, right):
    """Compare two `modified` values, whatever shape they arrive in."""
    try:
        return get_datetime(left) == get_datetime(right)
    except Exception:
        return cstr(left) == cstr(right)


def _assert_not_stale(doctype, name, client_modified):
    """Refuse a write built from a copy of the document someone has since changed.

    Every POS write posts the whole cart, so the last save wins outright. The
    desk gets this from Document.check_if_latest; nothing in the POS carried
    `modified` to the server, so there was never anything to compare. This is
    the only thing standing between two tills on the same draft - there is no
    claim to wait out. No timestamp (offline flush, older client) is let through.
    """
    if not (name and client_modified):
        return

    current = frappe.db.get_value(
        doctype, name, ["modified", "modified_by"], as_dict=True
    )

    # No row yet: a new sale, or an offline draft the server has not seen.
    if not current:
        return

    if _same_timestamp(current.modified, client_modified):
        return

    frappe.throw(
        _(
            "{0} was changed by {1} at {2}, after this till loaded it. Saving now "
            "would overwrite those changes - reload the draft to pick them up first."
        ).format(
            name,
            get_fullname(current.modified_by),
            format_datetime(current.modified),
        ),
        frappe.TimestampMismatchError,
        title=_("Draft Changed Elsewhere"),
    )


CASHIER_PRICING_FIELDS = (
    "price_list_rate",
    "rate",
    "discount_percentage",
    "discount_amount",
    "pricing_rules",
)

# Fields the server fetched from whoever the invoice was last saved for. Frappe
# refreshes customer_name, tax_id and loyalty_program itself on every save
# (fetch_from without fetch_if_empty), but these are only ever *filled in* -
# ERPNext's set_missing_values uses update_if_missing - so they survive a change
# of customer. Left behind they are at best wrong on the print (another
# customer's address and contact) and at worst booked wrong (debit_to is the
# previous customer's receivable account); the billing address also fails
# validate_party_address outright with "Billing Address does not belong to ...".
PARTY_FETCHED_FIELDS = (
    "customer_address",
    "address_display",
    "shipping_address_name",
    "shipping_address",
    "dispatch_address_name",
    "dispatch_address",
    "contact_person",
    "contact_display",
    "contact_mobile",
    "contact_phone",
    "contact_email",
    "customer_group",
    "territory",
    "tax_withholding_category",
    "language",
    "debit_to",
    "party_account_currency",
)


def _clear_stale_party_details(invoice_doc, previous_customer, data=None):
    """Drop the previous customer's fetched details when a draft changes hands.

    Clearing them is what makes ERPNext re-fetch: set_missing_values only fills
    blanks. Anything the caller sent explicitly is left alone - the POS is
    allowed to pick an address itself.
    """
    if not previous_customer or previous_customer == invoice_doc.get("customer"):
        return

    data = data or {}

    for fieldname in PARTY_FETCHED_FIELDS:
        if data.get(fieldname):
            continue
        if invoice_doc.meta.has_field(fieldname):
            invoice_doc.set(fieldname, None)


@frappe.whitelist()
def update_invoice(data):
    """Create or update invoice draft (Step 1)."""
    try:
        data = json.loads(data) if isinstance(data, str) else data

        pos_profile = data.get("pos_profile")
        doctype = "Sales Invoice"

        applied_pricing_rules = data.pop("applied_pricing_rules", None)

        # Popped, never applied: it only decides the clash (see _assert_not_stale).
        client_modified = data.pop("modified", None)

        # Ensure the document type is set
        data.setdefault("doctype", doctype)

        invoice_name = data.get("name")

        # Refuse write if locked by another user
        if invoice_name:
            from pos_next.api.edit_lock import guard as guard_edit_lock
            guard_edit_lock(doctype, invoice_name)

        # Turn the write away if another till has saved this draft since it was loaded here.
        _assert_not_stale(doctype, invoice_name, client_modified)
        offline_id = data.get(OFFLINE_ID_FIELD)

        # Throws if the name belongs to an invoice that is no longer a draft.
        invoice_doc = _get_editable_invoice(doctype, invoice_name, offline_id)

        if invoice_doc:
            previous_customer = invoice_doc.get("customer")
            # The resolved draft's own name wins. An offline-id match can land on a
            # different name than the till sent, and update() would otherwise carry
            # the stale name across and rename the document.
            data.pop("name", None)
            invoice_doc.update(data)
            _clear_stale_party_details(invoice_doc, previous_customer, data)
        else:
            data.pop("name", None)
            invoice_doc = frappe.get_doc(data)

        pos_profile_doc = None
        if pos_profile:
            try:
                pos_profile_doc = frappe.get_cached_doc("POS Profile", pos_profile)
            except Exception as profile_err:
                frappe.throw(_("Unable to load POS Profile {0}").format(pos_profile))

            invoice_doc.pos_profile = pos_profile

            if pos_profile_doc.company and not invoice_doc.get("company"):
                invoice_doc.company = pos_profile_doc.company
            if pos_profile_doc.currency and not invoice_doc.get("currency"):
                invoice_doc.currency = pos_profile_doc.currency

            # Copy accounting dimensions from POS Profile
            if hasattr(pos_profile_doc, "branch") and pos_profile_doc.branch:
                invoice_doc.branch = pos_profile_doc.branch
                # Also set branch on all items for GL entries
                for item in invoice_doc.get("items", []):
                    item.branch = pos_profile_doc.branch

        company = invoice_doc.get("company") or (
            pos_profile_doc.company if pos_profile_doc else None
        )

        if company and invoice_doc.get("payments"):
            for payment in invoice_doc.payments:
                if payment.mode_of_payment and not payment.get("account"):
                    try:
                        account_info = get_payment_account(
                            payment.mode_of_payment, company
                        )
                        payment.account = account_info.get("account")
                    except Exception:
                        pass  # Will be handled during save

        # Validate return items if this is a return invoice
        if (data.get("is_return") or invoice_doc.is_return) and invoice_doc.get(
            "return_against"
        ):
            validation = validate_return_items(
                invoice_doc.return_against,
                [d.as_dict() for d in invoice_doc.items],
                doctype=invoice_doc.doctype,
            )
            if not validation.get("valid"):
                frappe.throw(validation.get("message"))

        # Ensure customer exists
        customer_name = invoice_doc.get("customer")
        if customer_name and not frappe.db.exists("Customer", customer_name):
            try:
                cust = frappe.get_doc(
                    {
                        "doctype": "Customer",
                        "customer_name": customer_name,
                        "customer_group": "All Customer Groups",
                        "territory": "All Territories",
                        "customer_type": "Individual",
                    }
                )
                cust.flags.ignore_permissions = True
                cust.insert()
                invoice_doc.customer = cust.name
                invoice_doc.customer_name = cust.customer_name
            except Exception as e:
                frappe.log_error(f"Failed to create customer {customer_name}: {e}")

        # Disable automatic pricing rules (we handle discounts manually from POS)
        invoice_doc.ignore_pricing_rule = 1
        invoice_doc.flags.ignore_pricing_rule = True

        _validate_discount_edit_permission(invoice_doc, applied_pricing_rules)

        # ========================================================================
        # DISCOUNT CALCULATION - CRITICAL LOGIC
        # ========================================================================
        # Problem: Frontend sends rate (discounted) and discount_percentage
        # Solution: Reverse-calculate price_list_rate (original price) to avoid double discount
        #
        # Formula: rate = price_list_rate * (1 - discount_percentage/100)
        # Reverse: price_list_rate = rate / (1 - discount_percentage/100)
        # ========================================================================
        for item in invoice_doc.get("items", []):
            item_rate = flt(item.rate or 0)
            discount_pct = flt(item.discount_percentage or 0)
            sent_list_rate = flt(item.get("price_list_rate"))

            if (
                0 < discount_pct < 100
                and sent_list_rate > 0
                and abs(item_rate - sent_list_rate) < 0.005
            ):
                item.rate = item_rate = flt(
                    sent_list_rate * (1 - discount_pct / 100), item.precision("rate")
                )

            # If item has a discount, reverse-calculate the original price_list_rate
            if discount_pct > 0 and discount_pct < 100:
                if item_rate > 0:
                    # Reverse calculation to get original price
                    item.price_list_rate = item_rate / (1 - discount_pct / 100)
                elif not item.get("price_list_rate"):
                    # Fallback: if rate is 0 but discount exists (edge case)
                    item.price_list_rate = item_rate
            elif not item.get("price_list_rate"):
                # No discount or price_list_rate not set - use rate as is
                item.price_list_rate = item_rate

            # Ensure price_list_rate is never less than rate (data integrity)
            if flt(item.price_list_rate) < item_rate:
                item.price_list_rate = item_rate

            # IMPORTANT: Keep the rate from frontend (do NOT set to 0)
            # ERPNext will recalculate if needed, but preserving frontend rate
            # prevents rounding issues and ensures UI matches invoice

        # Set invoice flags BEFORE calculations
        invoice_doc.is_pos = 1
        invoice_doc.update_stock = 1

        # ========================================================================
        # ROUNDING CONFIGURATION
        # ========================================================================
        # Load rounding preference from POS Settings
        # When disabled (0): ERPNext rounds to nearest whole number
        # When enabled (1): Shows exact amount without rounding
        # Check if disable_rounded_total is explicitly passed in invoice data payload,
        # otherwise fall back to POS Settings or default (1).
        if "disable_rounded_total" in data:
            disable_rounded = cint(data.get("disable_rounded_total"))
        else:
            disable_rounded = 1  # Default: disable rounding for POS (show exact amounts)
            if pos_profile:
                try:
                    pos_settings_value = frappe.db.get_value(
                        "POS Settings",
                        {"pos_profile": pos_profile},
                        "disable_rounded_total"
                    )
                    if pos_settings_value is not None:
                        disable_rounded = cint(pos_settings_value)
                except Exception as e:
                    frappe.log_error(f"Error loading rounding setting: {str(e)}", "POS Invoice Creation")

        invoice_doc.disable_rounded_total = disable_rounded

        cashier_pricing = [
            {field: item.get(field) for field in CASHIER_PRICING_FIELDS}
            for item in invoice_doc.get("items", [])
        ]
        # Populate missing fields (company, currency, accounts, etc.)
        invoice_doc.set_missing_values()
        invoice_doc.ignore_pricing_rule = 1
        for item, pricing in zip(invoice_doc.get("items", []), cashier_pricing):
            item.update(pricing)

        # Calculate totals and apply discounts (with rounding disabled)
        invoice_doc.calculate_taxes_and_totals()

        # Set accounts for payment methods before saving
        for payment in invoice_doc.payments:
            if payment.mode_of_payment and not payment.get("account"):
                try:
                    account_info = get_payment_account(
                        payment.mode_of_payment, invoice_doc.company
                    )
                    payment.account = account_info["account"]
                except Exception:
                    pass  # Will be handled during save

        # For return invoices, ensure payments are negative
        if invoice_doc.is_return:
            for payment in invoice_doc.payments:
                payment.amount = -abs(payment.amount)
                if payment.base_amount:
                    payment.base_amount = -abs(payment.base_amount)

            invoice_doc.paid_amount = flt(sum(p.amount for p in invoice_doc.payments))
            invoice_doc.base_paid_amount = flt(
                sum(p.base_amount or 0 for p in invoice_doc.payments)
            )

        # Validate and track POS Coupon if coupon_code is provided
        coupon_code = data.get("coupon_code")
        if coupon_code:
            # Validate POS Coupon exists and is valid
            if frappe.db.table_exists("POS Coupon"):
                from pos_next.pos_next.doctype.pos_coupon.pos_coupon import check_coupon_code

                coupon_result = check_coupon_code(
                    coupon_code,
                    customer=invoice_doc.customer,
                    company=invoice_doc.company
                )

                if not coupon_result.get("valid"):
                    frappe.throw(_(coupon_result.get("msg", "Invalid coupon code")))

                # Store coupon code on invoice for tracking
                invoice_doc.coupon_code = coupon_code

        # Stash applied pricing rules so the validate hook can record them on the
        # invoice's Pricing Rules table (ERPNext resets that table during validate
        # when ignore_pricing_rule is set, so it must be rebuilt afterwards).
        if applied_pricing_rules is not None:
            invoice_doc.flags.pos_applied_pricing_rules = applied_pricing_rules

        # Save as draft
        invoice_doc.flags.ignore_permissions = True
        frappe.flags.ignore_account_permission = True
        invoice_doc.docstatus = 0

        try:
            invoice_doc.save()
        except frappe.UniqueValidationError:
            # Another request booked this same sale between the lookup above and
            # this insert - the offline id is unique precisely so the second one
            # loses. Hand back the invoice that won instead of failing, which is
            # what stranded the first one as an unsubmitted draft.
            existing = _find_by_offline_id(doctype, invoice_doc.get(OFFLINE_ID_FIELD))
            if not existing or existing.name == invoice_doc.get("name"):
                raise
            # Throws if that invoice has already left draft, so a genuine
            # double-charge still surfaces rather than being papered over.
            invoice_doc = _get_editable_invoice(doctype, existing.name)

        return invoice_doc.as_dict()
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Update Invoice Error")
        raise


def _prepare_invoice_for_submit(invoice_doc, invoice, data, pos_profile, applied_pricing_rules):
    """Apply POS submit-time fields and validations to a draft Sales Invoice."""
    invoice_doc.update_stock = 1

    # Copy accounting dimensions from POS Profile if not already set
    if pos_profile and not invoice_doc.get("branch"):
        try:
            pos_profile_doc = frappe.get_cached_doc("POS Profile", pos_profile)
            if hasattr(pos_profile_doc, "branch") and pos_profile_doc.branch:
                invoice_doc.branch = pos_profile_doc.branch
                for item in invoice_doc.get("items", []):
                    if not item.get("branch"):
                        item.branch = pos_profile_doc.branch
        except Exception:
            pass  # Branch is optional, continue without it

    # Set accounts for all payment methods before saving
    for payment in invoice_doc.payments:
        if payment.mode_of_payment:
            account_info = get_payment_account(
                payment.mode_of_payment, invoice_doc.company
            )
            payment.account = account_info["account"]

    # Handle sales team (multiple sales persons)
    sales_team_data = invoice.get("sales_team") or data.get("sales_team")
    if sales_team_data:
        invoice_doc.sales_team = []
        for member in sales_team_data:
            invoice_doc.append("sales_team", {
                "sales_person": member.get("sales_person"),
                "allocated_percentage": member.get("allocated_percentage", 0),
            })

    # Handle POS Coupon if coupon_code is provided
    coupon_code = invoice.get("coupon_code") or data.get("coupon_code")
    if coupon_code:
        if frappe.db.table_exists("POS Coupon"):
            try:
                from pos_next.pos_next.doctype.pos_coupon.pos_coupon import increment_coupon_usage
                increment_coupon_usage(coupon_code)
            except Exception as e:
                frappe.log_error(
                    title="Failed to increment coupon usage",
                    message=f"Coupon: {coupon_code}, Error: {str(e)}"
                )

    # Auto-set batch numbers for returns
    _auto_set_return_batches(invoice_doc)
    for item in invoice_doc.items:
        if item.batch_no or item.serial_no:
            item.use_serial_batch_fields = 1

    _validate_discount_edit_permission(invoice_doc, applied_pricing_rules)

    # Validate stock availability before save/submit when blocking is enabled
    _validate_stock_on_invoice(invoice_doc)

    invoice_doc.ignore_pricing_rule = 1
    invoice_doc.flags.ignore_pricing_rule = True

    # Record which pricing rules the cashier applied. ERPNext resets the
    # Pricing Rules table on every validate while ignore_pricing_rule is set,
    # so the validate hook rebuilds it from this flag on both save and submit.
    if applied_pricing_rules is not None:
        invoice_doc.flags.pos_applied_pricing_rules = applied_pricing_rules

    invoice_doc.flags.ignore_permissions = True
    frappe.flags.ignore_account_permission = True


def _handle_timestamp_mismatch_on_submit(doctype, invoice_name, err):
    """Roll back and turn a concurrent submit into a clear 'Already Submitted' error."""
    frappe.db.rollback()
    docstatus = (
        frappe.db.get_value(doctype, invoice_name, "docstatus")
        if invoice_name
        else None
    )
    if cint(docstatus) == 1:
        frappe.throw(
            _(
                "Invoice {0} has already been submitted, most likely from another "
                "terminal. Refresh the held invoices before continuing - do not "
                "charge this sale again."
            ).format(invoice_name),
            title=_("Already Submitted"),
        )
    if cint(docstatus) == 2:
        frappe.throw(
            _("Invoice {0} has been cancelled and can no longer be edited.").format(
                invoice_name
            ),
            title=_("Invoice Cancelled"),
        )
    raise err


@frappe.whitelist()
def submit_invoice(invoice=None, data=None):
    """Submit the invoice (Step 2)."""
    try:

        # Handle different calling conventions
        if invoice is None:
            if data:
                # Check if data is a JSON string containing both params
                data_parsed = json.loads(data) if isinstance(data, str) else data

                # frappe-ui might send all params nested in data
                if isinstance(data_parsed, dict):
                    if "invoice" in data_parsed:
                        invoice = data_parsed.get("invoice")
                        data = data_parsed.get("data", {})
                    elif "name" in data_parsed or "doctype" in data_parsed:
                        # Data itself might be the invoice
                        invoice = data_parsed
                        data = {}
                    else:
                        frappe.throw(
                            _("Missing invoice parameter. Received data: {0}").format(
                                json.dumps(data_parsed, default=str)
                            )
                        )
                else:
                    frappe.throw(_("Missing invoice parameter"))
            else:
                frappe.throw(_("Both invoice and data parameters are missing"))

        # Parse JSON strings if needed
        if isinstance(data, str):
            data = json.loads(data) if data and data != "{}" else {}
        if isinstance(invoice, str):
            invoice = json.loads(invoice)

        # Applied pricing rule names per item (aligned to items order). Re-sent on
        # the submit step because the persisted draft does not carry it. Recorded
        # on the invoice's Pricing Rules table by the Sales Invoice validate hook.
        applied_pricing_rules = data.get("applied_pricing_rules")
        if applied_pricing_rules is None:
            applied_pricing_rules = invoice.get("applied_pricing_rules")
        # Not a Sales Invoice field: strip so invoice_doc.update(invoice) ignores it.
        invoice.pop("applied_pricing_rules", None)

        # As in update_invoice; step 1 returns the fresh value, so a checkout has it.
        client_modified = invoice.pop("modified", None)

        pos_profile = invoice.get("pos_profile")
        doctype = "Sales Invoice"

        invoice_name = invoice.get("name")
        offline_id = invoice.get(OFFLINE_ID_FIELD)

        # Refuse submit if locked by another user
        if invoice_name:
            from pos_next.api.edit_lock import guard as guard_edit_lock
            guard_edit_lock(doctype, invoice_name)

        # Banking someone else's later changes under this cart's totals would lose them.
        _assert_not_stale(doctype, invoice_name, client_modified)

        # Throws if this sale was already submitted (or cancelled) elsewhere,
        # rather than booking a duplicate for the same cart. The offline id is
        # consulted when the name is unknown here, so a checkout retry updates
        # the draft it already created instead of inserting a second invoice
        # that then fails on the unique key and leaves the first one in Draft.
        invoice_doc = _get_editable_invoice(doctype, invoice_name, offline_id)

        if invoice_doc:
            previous_customer = invoice_doc.get("customer")
            # As in update_invoice: the resolved draft's name wins over whatever
            # name the till sent, which may be stale or unknown to this server.
            invoice.pop("name", None)
            invoice_doc.update(invoice)
            _clear_stale_party_details(invoice_doc, previous_customer, invoice)
            invoice_name = invoice_doc.name
        else:
            # Check stock before inserting a new Sales Invoice so a stock failure
            # never creates a draft or consumes a naming series number.
            _validate_stock_items(
                invoice.get("items") or [],
                pos_profile,
                default_warehouse=invoice.get("set_warehouse"),
                update_stock=invoice.get("update_stock", 1),
            )
            invoice.pop("name", None)
            created = update_invoice(json.dumps(invoice, default=str))
            invoice_name = created.get("name")
            invoice_doc = frappe.get_doc(doctype, invoice_name)

        max_deadlock_retries = 2
        for attempt in range(max_deadlock_retries + 1):
            _prepare_invoice_for_submit(
                invoice_doc, invoice, data, pos_profile, applied_pricing_rules
            )
            try:
                invoice_doc.save()
                invoice_doc.submit()
                break
            except frappe.TimestampMismatchError as ts_error:
                _handle_timestamp_mismatch_on_submit(doctype, invoice_doc.name, ts_error)
            except frappe.QueryDeadlockError:
                frappe.db.rollback()
                if attempt >= max_deadlock_retries:
                    raise
                time.sleep(0.1 * (attempt + 1))
                _assert_not_stale(doctype, invoice_doc.name, client_modified)
                reloaded = _get_editable_invoice(doctype, invoice_doc.name)
                if reloaded is None:
                    raise
                previous_customer = reloaded.get("customer")
                reloaded.update(invoice)
                _clear_stale_party_details(reloaded, previous_customer, invoice)
                invoice_doc = reloaded

        # Settle what this cart could not sell against the sale that came out of
        # it. Only now the invoice has actually submitted; never allowed to fail a
        # banked sale.
        order_loss_session = data.get("order_loss_session") or invoice.get(
            "order_loss_session"
        )
        if order_loss_session:
            try:
                from pos_next.api.order_loss import reconcile_invoice

                reconcile_invoice(invoice_doc.name, order_loss_session)
            except Exception:
                frappe.log_error(
                    frappe.get_traceback(), "POS Order Loss Reconcile Error"
                )

        # Handle credit redemption after successful submission
        customer_credit_dict = data.get("customer_credit_dict") or invoice.get("customer_credit_dict")
        redeemed_customer_credit = data.get("redeemed_customer_credit") or invoice.get("redeemed_customer_credit")

        if redeemed_customer_credit and customer_credit_dict:
            try:
                from pos_next.api.credit_sales import redeem_customer_credit
                redeem_customer_credit(invoice_doc.name, customer_credit_dict)
            except Exception as credit_error:
                frappe.log_error(
                    title="Credit Redemption Error",
                    message=f"Invoice: {invoice_doc.name}, Error: {str(credit_error)}\n{frappe.get_traceback()}"
                )
                # Don't fail the entire transaction, just log the error
                frappe.msgprint(
                    _("Invoice submitted successfully but credit redemption failed. Please contact administrator."),
                    alert=True,
                    indicator="orange"
                )

        # Release any edit lock held on this invoice
        try:
            from pos_next.api.edit_lock import release as release_edit_lock
            release_edit_lock("Sales Invoice", invoice_doc.name)
        except Exception:
            pass

        # Return complete invoice details
        return {
            "name": invoice_doc.name,
            "status": invoice_doc.docstatus,
            "grand_total": invoice_doc.grand_total,
            "total": invoice_doc.total,
            "net_total": invoice_doc.net_total,
            "outstanding_amount": invoice_doc.outstanding_amount,
            "paid_amount": invoice_doc.paid_amount,
            "change_amount": getattr(invoice_doc, "change_amount", 0),
        }
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Submit Invoice Error")
        raise


# ==========================================
# Invoice History Management
# ==========================================


@frappe.whitelist()
def get_invoice(invoice_name):
	"""
	Get a single invoice with all details for POS.

	Args:
		invoice_name: Sales Invoice name

	Returns:
		Complete invoice document with items and payments
	"""
	if not invoice_name:
		frappe.throw(_("Invoice name is required"))

	if not frappe.db.exists("Sales Invoice", invoice_name):
		frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

	# Check permissions
	if not frappe.has_permission("Sales Invoice", "read", invoice_name):
		frappe.throw(_("You don't have permission to view this invoice"))

	# Get invoice document
	invoice = frappe.get_doc("Sales Invoice", invoice_name)
	doc_dict = invoice.as_dict()

	val = doc_dict.get("is_doc_printed")
	if str(val).strip().lower() in ("yes", "1", "true") or doc_dict.get("posa_is_printed") == 1:
		doc_dict["is_doc_printed"] = "Yes"
		doc_dict["doc_print_count"] = cint(doc_dict.get("doc_print_count") or 1)
	else:
		doc_dict["is_doc_printed"] = "No"
		doc_dict["doc_print_count"] = cint(doc_dict.get("doc_print_count") or 0)

	return doc_dict


@frappe.whitelist()
def mark_invoice_printed(invoice_name):
	"""
	Mark an invoice document as printed ("Is Doc Printed" = "Yes").
	Updates only after a successful print operation on submitted invoices.

	Args:
		invoice_name: Sales Invoice (or POS Invoice) name

	Returns:
		dict with status, print count and invoice details
	"""
	if not invoice_name:
		frappe.throw(_("Invoice name is required"))

	doctype = "Sales Invoice"
	if not frappe.db.exists(doctype, invoice_name) and frappe.db.exists("POS Invoice", invoice_name):
		doctype = "POS Invoice"

	if not frappe.db.exists(doctype, invoice_name):
		frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

	docstatus = frappe.db.get_value(doctype, invoice_name, "docstatus")
	if docstatus != 1:
		frappe.throw(_("Only submitted invoices can be marked as printed"))

	if not frappe.has_permission(doctype, "write", invoice_name) and not frappe.has_permission(doctype, "read", invoice_name):
		frappe.throw(_("You don't have permission to update this invoice"))

	updates = {}
	if frappe.db.has_column(doctype, "is_doc_printed"):
		updates["is_doc_printed"] = "Yes"

	has_count_col = frappe.db.has_column(doctype, "doc_print_count")
	current_count = 0
	if has_count_col:
		current_count = cint(frappe.db.get_value(doctype, invoice_name, "doc_print_count") or 0)
		updates["doc_print_count"] = current_count + 1

	if updates:
		frappe.db.set_value(doctype, invoice_name, updates, update_modified=False)
		frappe.db.commit()

	new_count = updates.get("doc_print_count", current_count + 1)
	return {
		"success": True,
		"name": invoice_name,
		"is_doc_printed": "Yes",
		"doc_print_count": new_count,
	}


@frappe.whitelist()
def mark_draft_printed(draft_id=None, invoice_name=None):
	"""
	Mark a draft invoice document as printed ("Is Draft Printed" = "Yes").
	Updates only after a successful draft print operation on draft invoices.

	Args:
		draft_id / invoice_name: Sales Invoice name or draft identifier

	Returns:
		dict with status, draft print count and draft details
	"""
	name = invoice_name or draft_id
	if not name:
		frappe.throw(_("Invoice name is required"))

	doctype = "Sales Invoice"
	if not frappe.db.exists(doctype, name):
		frappe.throw(_("Invoice {0} does not exist").format(name))

	if not frappe.has_permission(doctype, "write", name):
		frappe.throw(_("You don't have permission to update this invoice"))

	docstatus = frappe.db.get_value(doctype, name, "docstatus")
	if docstatus != 0:
		frappe.throw(_("Only draft invoices can be marked as draft printed"))

	updates = {}
	if frappe.db.has_column(doctype, "is_draft_printed"):
		updates["is_draft_printed"] = "Yes"

	has_count = frappe.db.has_column(doctype, "draft_print_count")
	current_count = 0
	if has_count:
		current_count = cint(frappe.db.get_value(doctype, name, "draft_print_count") or 0)
		updates["draft_print_count"] = current_count + 1

	if updates:
		frappe.db.set_value(doctype, name, updates, update_modified=False)
		frappe.db.commit()

	new_count = updates.get("draft_print_count", current_count + 1)
	return {
		"success": True,
		"name": name,
		"is_draft_printed": "Yes",
		"draft_print_count": new_count,
	}


@frappe.whitelist()
def render_draft_receipt(invoice_data):
	"""Render the draft receipt print format from cart data without saving an invoice.

	bt-autorider merge: render POS Profile-driven draft receipt print formats.
	Builds a transient Sales Invoice so taxes/GST/totals are computed by ERPNext,
	then renders the POS Profile print format against it.
	"""
	data = json.loads(invoice_data) if isinstance(invoice_data, str) else invoice_data

	si = frappe.new_doc("Sales Invoice")
	si.is_pos = 1

	pos_profile = data.get("pos_profile")
	pos_profile_doc = frappe.get_cached_doc("POS Profile", pos_profile) if pos_profile else None
	if pos_profile_doc:
		si.pos_profile = pos_profile
		si.company = data.get("company") or pos_profile_doc.company
		si.selling_price_list = pos_profile_doc.selling_price_list
		si.currency = pos_profile_doc.currency
	elif data.get("company"):
		si.company = data.get("company")

	customer = data.get("customer")
	si.customer = customer if (customer and frappe.db.exists("Customer", customer)) else (
		pos_profile_doc.customer if pos_profile_doc else None
	)

	warehouse = pos_profile_doc.warehouse if pos_profile_doc else None
	for row in data.get("items") or []:
		si.append("items", {
			"item_code": row.get("item_code"),
			"qty": flt(row.get("qty") or row.get("quantity") or 0),
			"rate": flt(row.get("rate")),
			"price_list_rate": flt(row.get("price_list_rate") or row.get("rate")),
			"uom": row.get("uom"),
			"warehouse": row.get("warehouse") or warehouse,
			"discount_amount": flt(row.get("discount_amount") or 0),
			"discount_percentage": flt(row.get("discount_percentage") or 0),
		})

	si.set_missing_values()
	si.calculate_taxes_and_totals()
	try:
		si.set_total_in_words()
	except Exception:
		pass

	# Show the real customer on the pick list even when no Customer record was
	# resolved (walk-in / unsaved draft), so the print never renders "None".
	if not si.customer_name and data.get("customer_name"):
		si.customer_name = data.get("customer_name")

	if data.get("name"):
		si.name = data.get("name")

	print_format = data.get("print_format")
	if not print_format and pos_profile_doc:
		print_format = pos_profile_doc.print_format

	if not print_format or not frappe.db.exists("Print Format", print_format):
		print_format = "POS Next Draft Receipt"

	letterhead = data.get("letterhead") or (pos_profile_doc.letter_head if pos_profile_doc else None)
	print_format_doc = frappe.get_cached_doc("Print Format", print_format)

	if print_format_doc.print_format_type == "Jinja":
		html = frappe.render_template(print_format_doc.html or "", {"doc": si})
		css = print_format_doc.css or ""
		return f"""
			<!doctype html>
			<html>
				<head>
					<meta charset="utf-8">
					<style>{css}</style>
				</head>
				<body>
					<div class="print-format">{html}</div>
				</body>
			</html>
		"""

	return frappe.get_print(
		doc=si,
		print_format=print_format,
		no_letterhead=0 if letterhead else 1,
		letterhead=letterhead,
	)


@frappe.whitelist()
def get_invoices(
	pos_profile=None,
	company=None,
	customer=None,
	item_code=None,
	search_term=None,
	from_date=None,
	to_date=None,
	status=None,
	is_return=None,
	limit=100,
	start=0,
):
	"""
	Get list of invoices for a POS Profile with optional ERP search/filtering.

	Args:
		pos_profile: POS Profile name (optional if company specified)
		company: Company name
		customer: Filter by Customer name/ID
		item_code: Filter by Item code
		search_term: Search in invoice name, customer, customer_name
		from_date: Start posting date (YYYY-MM-DD)
		to_date: End posting date (YYYY-MM-DD)
		status: Filter by status ('Paid', 'Unpaid', 'Partly Paid', 'Overdue')
		is_return: Filter by is_return (1 for return invoices, 0 for sales invoices)
		limit: Maximum number of invoices to return (default 100)
		start: Offset for pagination (default 0)

	Returns:
		List of invoices with details and items
	"""
	limit = cint(limit) or 100
	start = cint(start) or 0

	if pos_profile:
		# Check if user has access to this POS Profile
		has_access = frappe.db.exists(
			"POS Profile User",
			{"parent": pos_profile, "user": frappe.session.user}
		)
		if not has_access and not frappe.has_permission("Sales Invoice", "read"):
			frappe.throw(_("You don't have access to this POS Profile"))
	elif not frappe.has_permission("Sales Invoice", "read"):
		frappe.throw(_("You don't have permission to read Sales Invoices"))

	conditions = ["`tabSales Invoice`.docstatus = 1", "`tabSales Invoice`.is_pos = 1"]
	params = {
		"limit": limit,
		"offset": start,
	}

	if pos_profile:
		conditions.append("`tabSales Invoice`.pos_profile = %(pos_profile)s")
		params["pos_profile"] = pos_profile
	elif company:
		conditions.append("`tabSales Invoice`.company = %(company)s")
		params["company"] = company

	if customer and customer.strip():
		conditions.append("(`tabSales Invoice`.customer = %(customer)s OR `tabSales Invoice`.customer_name = %(customer)s)")
		params["customer"] = customer.strip()

	if item_code and item_code.strip():
		conditions.append("""EXISTS (
			SELECT 1 FROM `tabSales Invoice Item` sii
			WHERE sii.parent = `tabSales Invoice`.name
			  AND sii.item_code = %(item_code)s
		)""")
		params["item_code"] = item_code.strip()

	if search_term and search_term.strip():
		st = f"%{search_term.strip()}%"
		conditions.append("""(
			`tabSales Invoice`.name LIKE %(search_term)s
			OR `tabSales Invoice`.customer LIKE %(search_term)s
			OR `tabSales Invoice`.customer_name LIKE %(search_term)s
		)""")
		params["search_term"] = st

	if from_date:
		conditions.append("`tabSales Invoice`.posting_date >= %(from_date)s")
		params["from_date"] = from_date

	if to_date:
		conditions.append("`tabSales Invoice`.posting_date <= %(to_date)s")
		params["to_date"] = to_date

	if status and status.strip():
		conditions.append("`tabSales Invoice`.status = %(status)s")
		params["status"] = status.strip()

	if is_return is not None and is_return != "":
		conditions.append("`tabSales Invoice`.is_return = %(is_return)s")
		params["is_return"] = cint(is_return)

	where_clause = " AND ".join(conditions)

	has_doc_printed_col = frappe.db.has_column("Sales Invoice", "is_doc_printed")
	has_posa_printed_col = frappe.db.has_column("Sales Invoice", "posa_is_printed")
	has_doc_print_count_col = frappe.db.has_column("Sales Invoice", "doc_print_count")
	if has_doc_printed_col:
		doc_printed_field = "IFNULL(NULLIF(`tabSales Invoice`.is_doc_printed, ''), 'No') AS is_doc_printed,"
	elif has_posa_printed_col:
		doc_printed_field = "IF(`tabSales Invoice`.posa_is_printed = 1, 'Yes', 'No') AS is_doc_printed,"
	else:
		doc_printed_field = "'No' AS is_doc_printed,"

	posa_printed_field = "`tabSales Invoice`.posa_is_printed" if has_posa_printed_col else "0 AS posa_is_printed"
	doc_print_count_field = "IFNULL(`tabSales Invoice`.doc_print_count, 0) AS doc_print_count," if has_doc_print_count_col else "0 AS doc_print_count,"

	invoices = frappe.db.sql(f"""
		SELECT
			`tabSales Invoice`.name,
			`tabSales Invoice`.customer,
			`tabSales Invoice`.customer_name,
			`tabSales Invoice`.posting_date,
			`tabSales Invoice`.posting_time,
			`tabSales Invoice`.grand_total,
			`tabSales Invoice`.paid_amount,
			`tabSales Invoice`.outstanding_amount,
			`tabSales Invoice`.status,
			`tabSales Invoice`.docstatus,
			`tabSales Invoice`.is_return,
			`tabSales Invoice`.return_against,
			`tabSales Invoice`.pos_profile,
			{doc_printed_field}
			{doc_print_count_field}
			{posa_printed_field}
		FROM
			`tabSales Invoice`
		WHERE
			{where_clause}
		ORDER BY
			`tabSales Invoice`.posting_date DESC,
			`tabSales Invoice`.posting_time DESC
		LIMIT %(limit)s OFFSET %(offset)s
	""", params, as_dict=True)

	if invoices:
		invoice_names = [inv.name for inv in invoices]
		items = frappe.db.sql("""
			SELECT
				parent,
				item_code,
				item_name,
				qty,
				rate,
				amount
			FROM
				`tabSales Invoice Item`
			WHERE
				parent IN %(invoice_names)s
			ORDER BY
				idx
		""", {"invoice_names": invoice_names}, as_dict=True)

		items_map = {}
		for item in items:
			items_map.setdefault(item.parent, []).append(item)

		for invoice in invoices:
			invoice.items = items_map.get(invoice.name, [])
			raw_val = invoice.get("is_doc_printed")
			if str(raw_val).strip().lower() in ("yes", "1", "true") or invoice.get("posa_is_printed") == 1:
				invoice["is_doc_printed"] = "Yes"
				invoice["doc_print_count"] = cint(invoice.get("doc_print_count") or 1)
			else:
				invoice["is_doc_printed"] = "No"
				invoice["doc_print_count"] = cint(invoice.get("doc_print_count") or 0)

	return invoices


@frappe.whitelist()
def get_erp_customers(search_term="", limit=50):
	"""
	Search and return all customers available in ERP for POS Invoice Management filter.
	"""
	if not frappe.has_permission("Customer", "read"):
		frappe.throw(_("You do not have permission to read Customers"), frappe.PermissionError)

	limit = cint(limit) or 50
	conditions = ["disabled = 0"]
	params = {"limit": limit}

	if search_term and search_term.strip():
		term = f"%{search_term.strip()}%"
		conditions.append(
			"(name LIKE %(term)s OR customer_name LIKE %(term)s OR mobile_no LIKE %(term)s)"
		)
		params["term"] = term

	query = f"""
		SELECT name, customer_name, mobile_no
		FROM `tabCustomer`
		WHERE {" AND ".join(conditions)}
		ORDER BY customer_name ASC
		LIMIT %(limit)s
	"""
	customers = frappe.db.sql(query, params, as_dict=True)
	return [
		{
			"value": c.name,
			"label": c.customer_name or c.name,
			"subtitle": f"{c.name} {('• ' + c.mobile_no) if c.mobile_no else ''}".strip(),
		}
		for c in customers
	]


@frappe.whitelist()
def get_erp_items(search_term="", limit=50):
	"""
	Search and return all items available in ERP for POS Invoice Management filter.
	"""
	if not frappe.has_permission("Item", "read"):
		frappe.throw(_("You do not have permission to read Items"), frappe.PermissionError)

	limit = cint(limit) or 50
	conditions = ["disabled = 0"]
	params = {"limit": limit}

	if search_term and search_term.strip():
		term = f"%{search_term.strip()}%"
		conditions.append(
			"(name LIKE %(term)s OR item_name LIKE %(term)s OR description LIKE %(term)s)"
		)
		params["term"] = term

	query = f"""
		SELECT name, item_name, item_group
		FROM `tabItem`
		WHERE {" AND ".join(conditions)}
		ORDER BY item_name ASC
		LIMIT %(limit)s
	"""
	items = frappe.db.sql(query, params, as_dict=True)
	return [
		{
			"value": item.name,
			"label": item.item_name or item.name,
			"subtitle": f"{item.name} {('• ' + item.item_group) if item.item_group else ''}".strip(),
		}
		for item in items
	]


@frappe.whitelist()
def get_accessible_reports(pos_profile=None, reports=None):
	"""
	Check which reports the current session user has permission to open.
	If pos_profile is supplied, also verifies that reports are enabled in POS Settings.
	"""
	if pos_profile and frappe.db.has_column("POS Settings", "enable_reports_in_posnext"):
		enabled = frappe.db.get_value(
			"POS Settings",
			{"pos_profile": pos_profile, "enabled": 1},
			"enable_reports_in_posnext",
		)
		if not enabled:
			return []

	if not reports:
		report_list = [
			"POS Demand vs Actual",
			"POS Unlisted Item Demand",
			"Sales Register",
			"Item-wise Sales Register",
		]
	elif isinstance(reports, str):
		try:
			report_list = json.loads(reports)
		except Exception:
			report_list = [reports]
	else:
		report_list = list(reports)

	accessible = []
	for report_name in report_list:
		try:
			if not frappe.db.exists("Report", report_name):
				continue
			doc = frappe.get_doc("Report", report_name)
			if not doc.is_permitted():
				continue
			if doc.ref_doctype and not frappe.has_permission(doc.ref_doctype, "report"):
				continue
			accessible.append(report_name)
		except Exception:
			continue

	return accessible


@frappe.whitelist()
def get_fiscal_year_dates(company=None):
	"""Get start and end dates for current fiscal year."""
	try:
		from erpnext.accounts.utils import get_fiscal_year
		fy = get_fiscal_year(date=nowdate(), company=company)
		if fy:
			return {
				"name": fy[0],
				"year_start_date": str(fy[1]),
				"year_end_date": str(fy[2]),
			}
	except Exception:
		pass

	try:
		current_date = nowdate()
		fy = frappe.db.sql("""
			SELECT name, year_start_date, year_end_date
			FROM `tabFiscal Year`
			WHERE %(date)s BETWEEN year_start_date AND year_end_date
			  AND disabled = 0
			ORDER BY year_start_date DESC
			LIMIT 1
		""", {"date": current_date}, as_dict=True)
		if fy:
			return {
				"name": fy[0].name,
				"year_start_date": str(fy[0].year_start_date),
				"year_end_date": str(fy[0].year_end_date),
			}
	except Exception:
		pass

	now = get_datetime()
	return {
		"name": str(now.year),
		"year_start_date": f"{now.year}-01-01",
		"year_end_date": f"{now.year}-12-31",
	}


# ==========================================
# Draft Invoice Management
# ==========================================


@frappe.whitelist()
def get_draft_invoices(pos_opening_shift, doctype="Sales Invoice"):
    """Get all draft invoices for a POS opening shift."""
    filters = {
        "docstatus": 0,
    }

    # Add pos_opening_shift filter if the field exists
    if frappe.db.has_column(doctype, "pos_opening_shift"):
        filters["pos_opening_shift"] = pos_opening_shift

    # Performance: Get all invoice names first
    invoices_list = frappe.get_list(
        doctype,
        filters=filters,
        fields=["name"],
        limit_page_length=0,
        order_by="modified desc",
    )

    # Performance: Batch load all documents at once using get_cached_doc
    # This leverages Frappe's internal caching and is faster than individual queries
    data = []
    for invoice in invoices_list:
        data.append(frappe.get_cached_doc(doctype, invoice["name"]))

    return data


@frappe.whitelist()
def delete_invoice(invoice):
    """Delete draft invoice."""
    doctype = "Sales Invoice"

    if not frappe.db.exists(doctype, invoice):
        frappe.throw(_("Invoice {0} does not exist").format(invoice))

    # Check if it's a draft
    if frappe.db.get_value(doctype, invoice, "docstatus") != 0:
        frappe.throw(_("Cannot delete submitted invoice {0}").format(invoice))

    if not frappe.has_permission(doctype, "delete", invoice):
        frappe.throw(
            _("You don't have permission to delete draft invoices"),
            frappe.PermissionError,
        )

    frappe.delete_doc(doctype, invoice, force=1)
    return _("Invoice {0} Deleted").format(invoice)


@frappe.whitelist()
def cleanup_old_drafts(pos_profile=None, max_age_hours=24):
    """Preserved as a no-op so failed or held drafts are never auto-deleted."""
    return {
        "deleted": 0,
        "message": "Disabled: draft invoices are preserved",
    }




def is_server_side_draft_enabled(pos_profile):
    """Return True when held invoices for this POS Profile are stored server side."""
    if not pos_profile:
        return False

    try:
        return bool(
            cint(
                frappe.db.get_value(
                    "POS Settings",
                    {"pos_profile": pos_profile},
                    "allow_server_side_draft_invoice",
                )
                or 0
            )
        )
    except Exception:
        # Field missing (site not migrated yet) - fall back to browser drafts.
        return False


def _get_draft_item_meta(item_codes):
    """Fetch the Item-master fields the POS cart needs to rehydrate a held draft.

    Returns (meta_by_item_code, alternate_uoms_by_item_code).
    """
    if not item_codes:
        return {}, {}

    item_codes = list(item_codes)

    fields = [
        "name",
        "item_name",
        "item_group",
        "brand",
        "stock_uom",
        "image",
        "has_batch_no",
        "has_serial_no",
        "is_stock_item",
    ]
    if frappe.db.has_column("Item", "custom_sub_brand"):
        fields.append("custom_sub_brand")

    meta = {
        row["name"]: row
        for row in frappe.get_all(
            "Item", filters={"name": ["in", item_codes]}, fields=fields
        )
    }

    uoms = {}
    for row in frappe.get_all(
        "UOM Conversion Detail",
        filters={"parent": ["in", item_codes], "parenttype": "Item"},
        fields=["parent", "uom", "conversion_factor"],
    ):
        # Mirror the item search payload: alternate UOMs only, stock UOM excluded.
        if row["uom"] == (meta.get(row["parent"]) or {}).get("stock_uom"):
            continue
        uoms.setdefault(row["parent"], []).append(
            {
                "uom": row["uom"],
                "conversion_factor": flt(row["conversion_factor"]) or 1,
            }
        )

    return meta, uoms


def _get_applied_rules_by_row(doc):
    """Map each item row name to the Pricing Rules recorded against it."""
    rules_by_row = {}
    for row in doc.get("pricing_rules") or []:
        if not row.get("pricing_rule"):
            continue
        rules_by_row.setdefault(row.get("child_docname"), []).append(row.pricing_rule)

    return rules_by_row


def _serialize_pos_draft(doc):
    """Convert a Sales Invoice draft into the cart shape the POS front-end uses.

    The POS cart works in `quantity` / line-level `discount_amount`, while the
    Sales Invoice stores `qty` / per-unit `discount_amount`. Discounts are handed
    back as a percentage wherever one exists so the cart recomputes the exact
    line values itself (see recalculateItem in useInvoice.js).
    """
    items = doc.get("items") or []
    meta, uoms = _get_draft_item_meta({d.item_code for d in items if d.item_code})
    rules_by_row = _get_applied_rules_by_row(doc)

    cart_items = []
    for row in items:
        item_meta = meta.get(row.item_code) or {}
        qty = flt(row.qty)
        price_list_rate = flt(row.price_list_rate) or flt(row.rate)
        discount_percentage = flt(row.discount_percentage)
        # Per-unit on the invoice -> line total in the cart.
        discount_amount = flt(row.discount_amount) * qty
        pricing_rules = rules_by_row.get(row.name) or []

        cart_items.append(
            {
                "item_code": row.item_code,
                "item_name": row.item_name or item_meta.get("item_name"),
                "qty": qty,
                "quantity": qty,
                "rate": price_list_rate,
                "price_list_rate": price_list_rate,
                "amount": flt(row.amount),
                "discount_percentage": discount_percentage,
                "discount_amount": discount_amount,
                # A discount with no pricing rule behind it was typed in by the
                # cashier - flag it so re-applying offers does not wipe it.
                "manual_discount": bool(
                    (discount_percentage or discount_amount) and not pricing_rules
                ),
                "pricing_rules": pricing_rules,
                "uom": row.uom or item_meta.get("stock_uom"),
                "stock_uom": row.stock_uom or item_meta.get("stock_uom"),
                "conversion_factor": flt(row.conversion_factor) or 1,
                "warehouse": row.warehouse,
                "batch_no": row.get("batch_no"),
                "serial_no": row.get("serial_no"),
                "item_group": item_meta.get("item_group"),
                "brand": item_meta.get("brand"),
                "custom_sub_brand": item_meta.get("custom_sub_brand"),
                "image": item_meta.get("image"),
                "has_batch_no": cint(item_meta.get("has_batch_no")),
                "has_serial_no": cint(item_meta.get("has_serial_no")),
                "is_stock_item": cint(item_meta.get("is_stock_item", 1)),
                "item_uoms": uoms.get(row.item_code) or [],
            }
        )

    applied_rules = sorted({rule for rules in rules_by_row.values() for rule in rules})

    from pos_next.api.edit_lock import _holder
    holder = _holder("Sales Invoice", doc.name)
    is_locked = bool(holder and holder.get("user") != frappe.session.user)
    is_locked_by_me = bool(holder and holder.get("user") == frappe.session.user)
    locked_by = (holder.get("full_name") or holder.get("user")) if holder else None

    val = doc.get("is_draft_printed")
    is_draft_printed = "Yes" if str(val).strip().lower() in ("yes", "1", "true") else "No"
    draft_print_count = cint(doc.get("draft_print_count") or (1 if is_draft_printed == "Yes" else 0))

    return {
        # draft_id keeps the browser-draft contract so the dialogs, the cart's
        # currentDraftId and the delete/print handlers all work unchanged.
        "draft_id": doc.name,
        "invoice_name": doc.name,
        "server_draft": True,
        "is_locked": is_locked,
        "is_locked_by_me": is_locked_by_me,
        "locked_by": locked_by,
        "is_draft_printed": is_draft_printed,
        "draft_print_count": draft_print_count,
        "pos_profile": doc.pos_profile,
        "pos_opening_shift": doc.get("posa_pos_opening_shift"),
        "customer": {
            "name": doc.customer,
            "customer_name": doc.customer_name or doc.customer,
        },
        "items": cart_items,
        "applied_pricing_rules": applied_rules,
        "additional_discount": flt(doc.discount_amount),
        "coupon_code": doc.get("coupon_code"),
        "grand_total": flt(doc.grand_total),
        "created_at": cstr(doc.creation),
        "updated_at": cstr(doc.modified),
        # Sent back on the next write (see _assert_not_stale).
        "modified": cstr(doc.modified),
        "owner": doc.owner,
    }


def _get_pos_draft_doc(invoice_name, ptype="read"):
    """Load a held draft after checking it exists, is unsubmitted and is reachable.

    Access is decided by the POS Profile the ticket was parked on, not by
    record-level permission on the Sales Invoice - a hold has to be resumable
    from any till on that profile, which is the same rule get_pos_drafts lists
    by. Deleting someone else's hold additionally needs a manager role, matching
    delete_all_pos_drafts.
    """
    if not invoice_name:
        frappe.throw(_("Draft invoice name is required"))

    if not frappe.db.exists("Sales Invoice", invoice_name):
        frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

    doc = frappe.get_doc("Sales Invoice", invoice_name)

    # Access first: without this, the docstatus message below would tell any
    # logged-in user whether an arbitrary invoice exists and is still a draft.
    _assert_pos_profile_access(doc.pos_profile)

    if doc.docstatus != 0:
        frappe.throw(_("Invoice {0} is no longer a draft").format(invoice_name))

    if ptype == "delete":
        if not frappe.has_permission("Sales Invoice", "delete", doc):
            frappe.throw(
                _("You don't have permission to delete draft invoices"),
                frappe.PermissionError,
            )

        if doc.owner != frappe.session.user and not _can_delete_others_drafts():
            frappe.throw(
                _("Draft {0} was held by another user and can only be deleted by a manager").format(
                    invoice_name
                ),
                frappe.PermissionError,
            )

    return doc


@frappe.whitelist()
def save_pos_draft(data):
    """Hold the current cart as a server-side Sales Invoice draft (create or update).

    Pass `name` in the payload to update an already held draft, omit it to hold a
    new one. Returns the full draft, in the same shape as get_pos_draft (not the
    summary rows get_pos_drafts lists).
    """
    data = json.loads(data) if isinstance(data, str) else data

    pos_profile = data.get("pos_profile")
    if not is_server_side_draft_enabled(pos_profile):
        frappe.throw(
            _("Server side draft invoices are not enabled for POS Profile {0}").format(
                pos_profile or ""
            )
        )

    if not data.get("items"):
        frappe.throw(_("Cannot hold an invoice with an empty cart"))

    if data.get("name"):
        # Refuse to overwrite something that already left draft state.
        _get_pos_draft_doc(data.get("name"), ptype="write")

    # A held invoice is not paid yet - payment is captured when it is resumed.
    data["payments"] = []
    data.setdefault("doctype", "Sales Invoice")
    data.setdefault("is_pos", 1)
    data.setdefault("update_stock", 1)

    saved = update_invoice(json.dumps(data, default=str))

    return _serialize_pos_draft(frappe.get_doc("Sales Invoice", saved.get("name")))


def _pos_draft_filters(pos_profile=None, pos_opening_shift=None, owner=None):
    """Filters that identify held (unsubmitted) POS invoices."""
    filters = {"docstatus": 0, "is_pos": 1}

    if pos_profile:
        filters["pos_profile"] = pos_profile

    if pos_opening_shift and frappe.db.has_column(
        "Sales Invoice", "posa_pos_opening_shift"
    ):
        filters["posa_pos_opening_shift"] = pos_opening_shift

    if owner:
        filters["owner"] = owner

    return filters


def _assert_pos_profile_access(pos_profile):
    """Gate the held-draft endpoints on the caller being a user of this profile.

    The queries below deliberately run without record-level permission checks so
    that a parked ticket is reachable from any till on the profile - that is the
    whole point of holding one. This is the guard that replaces them: the caller
    must be listed on the POS Profile, or hold blanket read on Sales Invoice.
    """
    if not pos_profile:
        frappe.throw(_("POS Profile is required"))

    if frappe.db.exists(
        "POS Profile User", {"parent": pos_profile, "user": frappe.session.user}
    ):
        return

    if not frappe.has_permission("Sales Invoice", "read"):
        frappe.throw(
            _("You don't have access to POS Profile {0}").format(pos_profile),
            frappe.PermissionError,
        )


def _pos_draft_names(pos_profile=None, pos_opening_shift=None, owner=None, limit=0):
    """Names of held drafts, newest held first, without loading the documents.

    get_all, not get_list: see _assert_pos_profile_access.
    """
    return frappe.get_all(
        "Sales Invoice",
        filters=_pos_draft_filters(pos_profile, pos_opening_shift, owner),
        pluck="name",
        order_by="creation desc",
        # 0 means "every held draft" (Frappe's no-limit convention).
        limit_page_length=cint(limit),
    )


def _can_delete_others_drafts():
    """Whether the session user may clear held drafts parked by other cashiers."""
    return bool(set(POS_DRAFT_MANAGER_ROLES) & set(frappe.get_roles()))


def _serialize_pos_draft_summary(row, item_rows):
    """List-shaped view of a held draft: what the drafts dialog actually renders.

    The dialog shows the customer, the timestamp, the line count, the total and
    the first few item names - none of which need the Item master, the alternate
    UOMs or the applied Pricing Rules that _serialize_pos_draft looks up per
    document. Resuming or printing a draft hydrates the full cart shape through
    get_pos_draft, so `summary` marks this payload as display-only.
    """
    items = [
        {
            "item_code": item.get("item_code"),
            "item_name": item.get("item_name") or item.get("item_code"),
            "qty": flt(item.get("qty")),
            # The cart works in `quantity`; keep both so the dialogs and the
            # local-draft rows stay interchangeable.
            "quantity": flt(item.get("qty")),
            "rate": flt(item.get("rate")),
            "amount": flt(item.get("amount")),
            "uom": item.get("uom"),
        }
        for item in item_rows
    ]

    from pos_next.api.edit_lock import _holder
    holder = _holder("Sales Invoice", row.get("name"))
    is_locked = bool(holder and holder.get("user") != frappe.session.user)
    is_locked_by_me = bool(holder and holder.get("user") == frappe.session.user)
    locked_by = (holder.get("full_name") or holder.get("user")) if holder else None

    val = row.get("is_draft_printed")
    is_draft_printed = "Yes" if str(val).strip().lower() in ("yes", "1", "true") else "No"
    draft_print_count = cint(row.get("draft_print_count") or (1 if is_draft_printed == "Yes" else 0))

    return {
        # draft_id keeps the browser-draft contract (see _serialize_pos_draft).
        "draft_id": row.get("name"),
        "invoice_name": row.get("name"),
        "server_draft": True,
        "summary": True,
        "is_locked": is_locked,
        "is_locked_by_me": is_locked_by_me,
        "locked_by": locked_by,
        "is_draft_printed": is_draft_printed,
        "draft_print_count": draft_print_count,
        "pos_profile": row.get("pos_profile"),
        "pos_opening_shift": row.get("posa_pos_opening_shift"),
        "customer": {
            "name": row.get("customer"),
            "customer_name": row.get("customer_name") or row.get("customer"),
        },
        "items": items,
        "item_count": len(items),
        "additional_discount": flt(row.get("discount_amount")),
        "coupon_code": row.get("coupon_code"),
        "grand_total": flt(row.get("grand_total")),
        "created_at": cstr(row.get("creation")),
        "updated_at": cstr(row.get("modified")),
        "owner": row.get("owner"),
    }


@frappe.whitelist()
def get_pos_drafts(pos_profile=None, pos_opening_shift=None, limit=0, owner=None):
    """List held draft invoices for a POS Profile, newest held first.

    Ordered by `creation`, which is the timestamp the drafts dialog shows and the
    order the POS itself applies once it merges these rows with the drafts held
    in the browser (see sortByCreatedDesc in stores/posDrafts.js).

    Returns summary rows (see _serialize_pos_draft_summary), built from two
    queries no matter how many drafts are listed - the parents and their lines.
    Loading a draft into the cart or printing it goes through get_pos_draft for
    the full cart shape.

    The opening shift is deliberately optional: a held invoice must still be
    reachable after the shift that parked it was closed.

    `limit` defaults to 0 - every held draft. A capped list would silently hide
    parked tickets, and a cashier cannot resume what the list does not show;
    holds are cleared as they are paid, so this set stays small in practice.

    Held drafts stay visible to every cashier on the profile on purpose, so a
    parked ticket can be resumed at any till - hence get_all rather than
    get_list, gated by _assert_pos_profile_access. Pass `owner` to narrow the
    list to a single cashier (delete_all_pos_drafts does this to protect other
    people's drafts).
    """
    _assert_pos_profile_access(pos_profile)

    fields = [
        "name",
        "customer",
        "customer_name",
        "pos_profile",
        "grand_total",
        "discount_amount",
        "coupon_code",
        "creation",
        "modified",
        "owner",
    ]
    if frappe.db.has_column("Sales Invoice", "posa_is_locked"):
        fields.append("posa_is_locked")
    if frappe.db.has_column("Sales Invoice", "posa_pos_opening_shift"):
        fields.append("posa_pos_opening_shift")
    if frappe.db.has_column("Sales Invoice", "is_draft_printed"):
        fields.append("is_draft_printed")
    if frappe.db.has_column("Sales Invoice", "draft_print_count"):
        fields.append("draft_print_count")

    rows = frappe.get_all(
        "Sales Invoice",
        filters=_pos_draft_filters(pos_profile, pos_opening_shift, owner),
        fields=fields,
        order_by="creation desc",
        # 0 means "every held draft" (Frappe's no-limit convention).
        limit_page_length=cint(limit),
    )

    if not rows:
        return []

    # One query for every line of every listed draft.
    items_by_draft = {}
    for item in frappe.get_all(
        "Sales Invoice Item",
        filters={"parent": ["in", [row["name"] for row in rows]]},
        fields=["parent", "item_code", "item_name", "qty", "uom", "rate", "amount"],
        order_by="parent asc, idx asc",
        limit_page_length=0,
    ):
        items_by_draft.setdefault(item["parent"], []).append(item)

    return [
        _serialize_pos_draft_summary(row, items_by_draft.get(row["name"]) or [])
        for row in rows
    ]


@frappe.whitelist()
def get_pos_draft(invoice_name):
    """Read a single held draft in cart shape."""
    return _serialize_pos_draft(_get_pos_draft_doc(invoice_name))


@frappe.whitelist()
def get_pos_draft_states(invoice_names):
    """Docstatus of the given invoices, keyed by name; unknown names are omitted.

    Lets the POS reconcile a hold kept in the browser cache against the Sales
    Invoice it is bound to - a hold whose invoice was submitted elsewhere (or by
    this device's own offline queue) is spent, and one whose invoice was
    cancelled or deleted has nothing left to update. See pruneBoundDrafts in
    stores/posDrafts.js.
    """
    names = json.loads(invoice_names) if isinstance(invoice_names, str) else invoice_names

    if not names:
        return {}

    return {
        row["name"]: cint(row["docstatus"])
        for row in frappe.get_all(
            "Sales Invoice",
            # is_pos scopes this to tickets the POS could have held, so it cannot
            # be used to probe unrelated documents.
            filters={"name": ["in", list(names)], "is_pos": 1},
            fields=["name", "docstatus"],
            limit_page_length=0,
        )
    }


@frappe.whitelist()
def delete_pos_draft(invoice_name):
    """Delete a single held draft."""
    from pos_next.api.edit_lock import guard as guard_edit_lock, release as release_edit_lock

    guard_edit_lock("Sales Invoice", invoice_name)
    doc = _get_pos_draft_doc(invoice_name, ptype="delete")

    frappe.delete_doc("Sales Invoice", doc.name, force=1)
    frappe.db.commit()
    release_edit_lock("Sales Invoice", invoice_name)

    return {"deleted": doc.name}


@frappe.whitelist()
def delete_all_pos_drafts(pos_profile=None, pos_opening_shift=None):
    """Clear held drafts for this profile.

    Held drafts are shared - every cashier on the profile can see and resume one
    (see get_pos_drafts), and the stock POS roles let a cashier read and delete
    invoices raised by colleagues. Clear All must therefore not become a way for
    one cashier to wipe the tickets another cashier parked: it removes only the
    caller's own drafts unless the caller holds one of POS_DRAFT_MANAGER_ROLES.

    Returns the deleted and failed names plus `skipped`, the number of other
    cashiers' drafts that were deliberately left in place, so the POS can tell
    the user why the list did not empty completely.
    """
    _assert_pos_profile_access(pos_profile)

    if not frappe.has_permission("Sales Invoice", "delete"):
        frappe.throw(
            _("You don't have permission to delete draft invoices"),
            frappe.PermissionError,
        )

    owner_only = not _can_delete_others_drafts()

    names = _pos_draft_names(
        pos_profile=pos_profile,
        pos_opening_shift=pos_opening_shift,
        owner=frappe.session.user if owner_only else None,
    )

    skipped = 0
    if owner_only:
        visible = _pos_draft_names(
            pos_profile=pos_profile, pos_opening_shift=pos_opening_shift
        )
        skipped = max(len(visible) - len(names), 0)

    deleted, failed = [], []
    for name in names:
        if not frappe.has_permission("Sales Invoice", "delete", name):
            failed.append(name)
            continue
        try:
            frappe.delete_doc("Sales Invoice", name, force=1)
            deleted.append(name)
        except Exception as e:
            failed.append(name)
            frappe.log_error(
                f"Failed to delete held draft {name}: {e}",
                "POS Draft Delete Error",
            )

    if deleted:
        frappe.db.commit()

    return {"deleted": deleted, "failed": failed, "skipped": skipped}


# ==========================================
# Return Invoice Management
# ==========================================


@frappe.whitelist()
def get_returnable_invoices(limit=0):
    """Get list of invoices that have items available for return.

    """
    # Performance: Use SQL aggregation to calculate returned quantities in one query
    # This eliminates N+1 queries by joining return invoices and aggregating in the database

    query = """
        SELECT
            si.name,
            si.customer,
            si.customer_name,
            si.posting_date,
            si.grand_total,
            si.status,
            COALESCE(SUM(CASE WHEN ret_item.qty IS NOT NULL THEN ABS(ret_item.qty) ELSE 0 END), 0) as total_returned_qty,
            COALESCE(SUM(CASE WHEN si_item.qty IS NOT NULL THEN si_item.qty ELSE 0 END), 0) as total_original_qty,
            GROUP_CONCAT(DISTINCT CONCAT_WS(' ', si_item.item_code, si_item.item_name) SEPARATOR ' ') as items_search
        FROM `tabSales Invoice` si
        LEFT JOIN `tabSales Invoice Item` si_item ON si_item.parent = si.name
        LEFT JOIN `tabSales Invoice` ret_si ON ret_si.return_against = si.name
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        LEFT JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
            AND (ret_item.sales_invoice_item = si_item.name OR ret_item.item_code = si_item.item_code)
        WHERE si.docstatus = 1
            AND si.is_return = 0
            AND si.is_pos = 1
        GROUP BY si.name
        HAVING total_original_qty > total_returned_qty
        ORDER BY si.posting_date DESC, si.creation DESC
    """

    values = []
    if cint(limit) > 0:
        query += " LIMIT %s"
        values.append(cint(limit))

    returnable_invoices = frappe.db.sql(query, values, as_dict=1)

    return returnable_invoices


@frappe.whitelist()
def get_invoice_for_return(invoice_name):
    """Get invoice with return tracking - calculates remaining qty for each item."""
    if not frappe.db.exists("Sales Invoice", invoice_name):
        frappe.throw(_("Invoice {0} does not exist").format(invoice_name))

    # Get the original invoice
    invoice = frappe.get_doc("Sales Invoice", invoice_name)

    # Performance: Use SQL aggregation to calculate returned quantities in one query
    # This eliminates N+1 queries by aggregating all return items at once
    returned_qty_query = """
        SELECT
            COALESCE(ret_item.sales_invoice_item, ret_item.item_code) as key_field,
            SUM(ABS(ret_item.qty)) as returned_qty
        FROM `tabSales Invoice` ret_si
        INNER JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
        WHERE ret_si.return_against = %s
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        GROUP BY key_field
    """

    returned_qty_results = frappe.db.sql(returned_qty_query, [invoice_name], as_dict=1)
    returned_qty = {row["key_field"]: row["returned_qty"] for row in returned_qty_results}

    # Calculate remaining quantities
    invoice_dict = invoice.as_dict()
    updated_items = []

    for item in invoice_dict.get("items", []):
        # Check how much has been returned using the item's name (row ID)
        already_returned = returned_qty.get(item.name, 0)
        remaining_qty = item.qty - already_returned

        if remaining_qty > 0:
            item_copy = item.copy()
            item_copy["original_qty"] = item.qty
            item_copy["qty"] = remaining_qty
            item_copy["already_returned"] = already_returned
            updated_items.append(item_copy)

    invoice_dict["items"] = updated_items
    invoice_dict.update(_cash_position(invoice, invoice_name))
    return invoice_dict


def net_cash_held(pos_paid, change, payment_entries_received, payment_entries_paid, refunded, settled=None):
    """Cash still held against an invoice: money received minus money already paid back.

    settled is the amount the invoice's own outstanding shows as cleared (total - outstanding);
    cash received can never exceed it, which guards against a payment being counted twice.
    """
    received = flt(pos_paid) - flt(change) + flt(payment_entries_received)
    if settled is not None:
        received = min(received, flt(settled))
    held = max(0, received - flt(payment_entries_paid) - flt(refunded))
    return {"total_received": received, "refundable_balance": held}


def _cash_position(invoice, invoice_name):
    """Cash received against an invoice (POS payments and Payment Entries) and what is still refundable."""
    # POS Next mirrors the payments taken at the till as Payment Entries whose reference no is the
    # invoice name; they are already part of paid_amount, so only the other entries are added.
    pe_rows = frappe.db.sql(
        """
        SELECT pe.payment_type, SUM(per.allocated_amount) AS amount
        FROM `tabPayment Entry Reference` per
        INNER JOIN `tabPayment Entry` pe ON pe.name = per.parent
        WHERE per.reference_doctype = %s AND per.reference_name = %s AND pe.docstatus = 1
            AND IFNULL(pe.reference_no, '') != per.reference_name
        GROUP BY pe.payment_type
        """,
        [invoice.doctype, invoice_name],
        as_dict=1,
    )
    pe = {row.payment_type: flt(row.amount) for row in pe_rows}
    refunded = frappe.db.sql(
        """
        SELECT COALESCE(SUM(ABS(paid_amount)), 0)
        FROM `tabSales Invoice`
        WHERE return_against = %s AND is_return = 1 AND docstatus = 1
        """,
        invoice_name,
    )[0][0]
    settled = flt(invoice.rounded_total or invoice.grand_total) - flt(invoice.outstanding_amount)
    return net_cash_held(
        invoice.paid_amount,
        invoice.change_amount,
        pe.get("Receive"),
        pe.get("Pay"),
        refunded,
        settled,
    )


@frappe.whitelist()
def search_invoices_for_return(
    invoice_name=None,
    company=None,
    customer_name=None,
    customer_id=None,
    mobile_no=None,
    from_date=None,
    to_date=None,
    min_amount=None,
    max_amount=None,
    page=1,
    doctype="Sales Invoice",
):
    """Search for invoices that can be returned with pagination."""
    # Start with base filters
    filters = {
        "docstatus": 1,
        "is_return": 0,
    }

    if company:
        filters["company"] = company

    # Convert page to integer
    if page and isinstance(page, str):
        page = int(page)
    else:
        page = 1

    # Items per page
    page_length = 100
    start = (page - 1) * page_length

    # Add invoice name filter
    if invoice_name:
        filters["name"] = ["like", f"%{invoice_name}%"]

    # Add date range filters
    if from_date:
        filters["posting_date"] = [">=", from_date]

    if to_date:
        if "posting_date" in filters:
            filters["posting_date"] = ["between", [from_date, to_date]]
        else:
            filters["posting_date"] = ["<=", to_date]

    # Add amount filters
    if min_amount:
        filters["grand_total"] = [">=", float(min_amount)]

    if max_amount:
        if "grand_total" in filters:
            filters["grand_total"] = ["between", [float(min_amount), float(max_amount)]]
        else:
            filters["grand_total"] = ["<=", float(max_amount)]

    # If any customer search criteria is provided, find matching customers
    customer_ids = []
    if customer_name or customer_id or mobile_no:
        conditions = []
        params = {}

        if customer_name:
            conditions.append("customer_name LIKE %(customer_name)s")
            params["customer_name"] = f"%{customer_name}%"

        if customer_id:
            conditions.append("name LIKE %(customer_id)s")
            params["customer_id"] = f"%{customer_id}%"

        if mobile_no:
            conditions.append("mobile_no LIKE %(mobile_no)s")
            params["mobile_no"] = f"%{mobile_no}%"

        where_clause = " OR ".join(conditions)
        customer_query = f"""
			SELECT name
			FROM `tabCustomer`
			WHERE {where_clause}
			LIMIT 100
		"""

        customers = frappe.db.sql(customer_query, params, as_dict=True)
        customer_ids = [c.name for c in customers]

        if customer_ids:
            filters["customer"] = ["in", customer_ids]
        elif any([customer_name, customer_id, mobile_no]):
            return {"invoices": [], "has_more": False}

    total_count = frappe.db.count(doctype, filters=filters)

    # Get invoices with pagination
    invoices_list = frappe.get_list(
        doctype,
        filters=filters,
        fields=["*"],
        limit_start=start,
        limit_page_length=page_length,
        order_by="posting_date desc, name desc",
    )

    if not invoices_list:
        return {"invoices": [], "has_more": False}

    # Performance: Batch query all returned quantities for all invoices at once
    # This eliminates N+1 queries by aggregating return data in a single SQL call
    invoice_names = [inv["name"] for inv in invoices_list]

    returned_qty_query = """
        SELECT
            ret_si.return_against as invoice_name,
            ret_item.item_code,
            ret_item.sales_invoice_item,
            SUM(ABS(ret_item.qty)) as returned_qty
        FROM `tabSales Invoice` ret_si
        INNER JOIN `tabSales Invoice Item` ret_item ON ret_item.parent = ret_si.name
        WHERE ret_si.return_against IN %s
            AND ret_si.docstatus = 1
            AND ret_si.is_return = 1
        GROUP BY ret_si.return_against, ret_item.item_code, ret_item.sales_invoice_item
    """

    returned_qty_results = frappe.db.sql(returned_qty_query, [invoice_names], as_dict=1)

    # Returns that name the row they came back from are settled against that row.
    # The rest become a per-item pool, drawn down line by line below - an item can
    # be on the invoice more than once, one line per MRP it was sold at, and
    # taking the whole returned quantity off each of them would hide stock that
    # is still returnable.
    returned_by_row = {}
    returned_pool = {}
    invoices_with_returns = set()
    for row in returned_qty_results:
        inv_name = row["invoice_name"]
        invoices_with_returns.add(inv_name)
        if row.get("sales_invoice_item"):
            returned_by_row[row["sales_invoice_item"]] = row["returned_qty"]
        else:
            returned_pool.setdefault(inv_name, {})
            returned_pool[inv_name][row["item_code"]] = (
                returned_pool[inv_name].get(row["item_code"], 0) + row["returned_qty"]
            )

    item_doctype = "Sales Invoice Item" if doctype == "Sales Invoice" else f"{doctype} Item"
    items_by_invoice = {}
    for item in frappe.get_all(
        item_doctype,
        filters={"parent": ["in", invoice_names]},
        fields=["*"],
        order_by="parent asc, idx asc",
        limit_page_length=0,
    ):
        items_by_invoice.setdefault(item.parent, []).append(item)

    # Process and return results
    data = []

    for invoice in invoices_list:
        inv_name = invoice.get("name")
        invoice_items = items_by_invoice.get(inv_name, [])
        has_returns = inv_name in invoices_with_returns

        if has_returns:
            # Filter items with remaining qty
            pool = dict(returned_pool.get(inv_name) or {})
            filtered_items = []
            for item in invoice_items:
                already_returned = flt(returned_by_row.get(item.name, 0))

                # Draw the rest from the item's pool, but never more than this
                # line sold: what is left stays for the item's other lines.
                unsettled = flt(pool.get(item.item_code, 0))
                if unsettled > 0:
                    taken = min(unsettled, max(flt(item.qty) - already_returned, 0))
                    already_returned += taken
                    pool[item.item_code] = unsettled - taken

                remaining_qty = flt(item.qty) - already_returned

                if remaining_qty > 0:
                    new_item = item.as_dict().copy() if hasattr(item, "as_dict") else item.copy()
                    new_item["qty"] = remaining_qty
                    new_item["amount"] = remaining_qty * flt(item.rate)
                    if item.get("stock_qty"):
                        new_item["stock_qty"] = (
                            flt(item.stock_qty) / flt(item.qty) * remaining_qty
                            if item.qty
                            else remaining_qty
                        )
                    filtered_items.append(frappe._dict(new_item))

            if filtered_items:
                filtered_invoice = frappe._dict(invoice.copy())
                filtered_invoice["doctype"] = doctype
                filtered_invoice["items"] = filtered_items
                data.append(filtered_invoice)
        else:
            invoice_dict = frappe._dict(invoice.copy())
            invoice_dict["doctype"] = doctype
            invoice_dict["items"] = invoice_items
            data.append(invoice_dict)

    # Check if there are more results
    has_more = (start + page_length) < total_count

    return {"invoices": data, "has_more": has_more}


# ==========================================
def _brand_has_pricing_rule(brand):
    """Return True if any enabled selling Pricing Rule targets this brand."""
    if not brand:
        return False
    return bool(
        frappe.db.sql(
            """
            SELECT 1
            FROM `tabPricing Rule Brand` prb
            INNER JOIN `tabPricing Rule` pr ON pr.name = prb.parent
            WHERE prb.brand = %s AND pr.disable = 0 AND pr.selling = 1
            LIMIT 1
            """,
            (brand,),
        )
    )


def _get_item_offer_brand(item_code, parent_brand=None):
    """Return the brand to use when matching Brand pricing rules / offers.

    Priority mirrors taraknath/overrides/pricing_rule.py: use the item's
    custom_sub_brand when it has one AND a pricing rule targets that sub-brand;
    otherwise fall back to the item's brand. So a sub-brand only "wins" when it
    actually has an offer - if it has none, brand offers still apply.
    """
    parent = parent_brand
    if parent is None and item_code:
        parent = frappe.get_cached_value("Item", item_code, "brand")

    sub_brand = (
        frappe.db.get_value("Item", item_code, "custom_sub_brand")
        if item_code
        else None
    )

    if sub_brand and _brand_has_pricing_rule(sub_brand):
        return sub_brand

    return parent


def _check_item_matches_rule(item_doc, rule_name):
    try:
        full_rule = frappe.get_cached_doc("Pricing Rule", rule_name)
        if full_rule.disable:
            return False

        apply_on = full_rule.apply_on
        if apply_on == "Transaction":
            return True

        item_code = item_doc.get("item_code")

        if apply_on == "Item Code":
            rule_items = [d.item_code for d in (full_rule.get("items") or []) if d.item_code]
            return item_code in rule_items

        elif apply_on == "Item Group":
            rule_groups = [d.item_group for d in (full_rule.get("item_groups") or []) if d.item_group]
            item_group = item_doc.get("item_group")
            if not item_group and item_code:
                item_group = frappe.get_cached_value("Item", item_code, "item_group")
            if item_group and item_group in rule_groups:
                return True
            if item_group:
                from erpnext.setup.doctype.item_group.item_group import get_parent_item_groups
                parent_groups = get_parent_item_groups(item_group) or []
                if any(g in rule_groups for g in parent_groups):
                    return True

        elif apply_on == "Brand":
            rule_brands = [d.brand for d in (full_rule.get("brands") or []) if d.brand]
            # Guard: match on custom_sub_brand when present, else the item's brand.
            match_brand = _get_item_offer_brand(item_code, item_doc.get("brand"))
            return bool(match_brand and match_brand in rule_brands)
    except Exception:
        pass
    return False


@frappe.whitelist()
def apply_offers(invoice_data, selected_offers=None):
    """Calculate and apply promotional offers using ERPNext Pricing Rules.

    Args:
            invoice_data (str | dict): Sales Invoice payload used for offer evaluation.
            selected_offers (str | list | None): Optional collection of Pricing Rule names.
                    When provided, results are filtered to only include these rules.
                    ERPNext handles all conflict resolution based on priority.
    """
    try:
        if isinstance(invoice_data, str):
            invoice_data = json.loads(invoice_data or "{}")

        invoice = frappe._dict(invoice_data or {})
        items = invoice.get("items") or []

        if isinstance(selected_offers, str):
            try:
                selected_offers = json.loads(selected_offers)
            except ValueError:
                selected_offers = [selected_offers]

        if isinstance(selected_offers, (list, tuple, set)):
            selected_offer_names = {
                cstr(name) for name in selected_offers if cstr(name)
            }
        else:
            selected_offer_names = set()

        if not items:
            return {"items": []}

        if not invoice.get("pos_profile") or not erpnext_apply_pricing_rule:
            # Either no POS profile supplied or ERPNext promotional engine unavailable
            return {"items": items}

        profile = frappe.get_doc("POS Profile", invoice.get("pos_profile"))

        pricing_items = []
        index_map = []
        prepared_items = [frappe._dict(row) for row in items]

        for idx, item in enumerate(prepared_items):
            item_code = item.get("item_code")
            qty = flt(item.get("qty") or item.get("quantity") or 0)

            if not item_code or qty <= 0:
                continue

            try:
                cached = frappe.get_cached_value(
                    "Item",
                    item_code,
                    ["item_name", "item_group", "brand", "stock_uom"],
                    as_dict=1,
                )
            except frappe.DoesNotExistError:
                cached = None

            conversion_factor = flt(item.get("conversion_factor") or 1) or 1
            price_list_rate = flt(item.get("price_list_rate") or item.get("rate") or 0)

            pricing_items.append(
                frappe._dict(
                    {
                        "doctype": "Sales Invoice Item",
                        "name": item.get("name") or f"POS-{idx}",
                        "item_code": item_code,
                        "item_name": (
                            cached.item_name if cached else item.get("item_name")
                        ),
                        "item_group": (
                            cached.item_group if cached else item.get("item_group")
                        ),
                        # Pass the item's brand as-is. taraknath's _get_pricing_rules
                        # override resolves Brand rules against custom_sub_brand first
                        # and falls back to the brand when the sub-brand has no rule.
                        "brand": (cached.brand if cached else item.get("brand")),
                        "qty": qty,
                        "stock_qty": qty * conversion_factor,
                        "conversion_factor": conversion_factor,
                        "uom": item.get("uom")
                        or item.get("stock_uom")
                        or (cached.stock_uom if cached else None),
                        "stock_uom": item.get("stock_uom")
                        or (cached.stock_uom if cached else None),
                        "price_list_rate": price_list_rate,
                        "base_price_list_rate": price_list_rate,
                        "rate": flt(item.get("rate") or price_list_rate),
                        "base_rate": flt(item.get("rate") or price_list_rate),
                        "discount_percentage": 0,
                        "discount_amount": 0,
                        "warehouse": item.get("warehouse") or profile.warehouse,
                        "parenttype": invoice.get("doctype") or "Sales Invoice",
                    }
                )
            )
            index_map.append(idx)

            # Clear previously applied promotional metadata if the
            # current quantity can no longer satisfy the rule.
            item.discount_percentage = 0
            item.discount_amount = 0
            item.pricing_rules = []
            item.applied_promotional_schemes = []

        if not pricing_items:
            return {"items": items}

        company_currency = frappe.get_cached_value(
            "Company", profile.company, "default_currency"
        )

        # Get customer details if customer is provided
        customer = invoice.get("customer")
        customer_group = invoice.get("customer_group")
        territory = invoice.get("territory")

        if customer and not customer_group:
            # Fetch customer_group from customer
            try:
                customer_data = frappe.get_cached_value(
                    "Customer", customer, ["customer_group", "territory"], as_dict=1
                )
                if customer_data:
                    customer_group = customer_data.get("customer_group")
                    if not territory:
                        territory = customer_data.get("territory")
            except Exception:
                pass

        # If still no customer_group, use default
        if not customer_group:
            customer_group = "All Customer Groups"

        pricing_args = frappe._dict(
            {
                "doctype": invoice.get("doctype") or "Sales Invoice",
                "name": invoice.get("name") or "POS-INVOICE",
                "company": profile.company,
                "transaction_date": invoice.get("posting_date") or nowdate(),
                "posting_date": invoice.get("posting_date") or nowdate(),
                "currency": invoice.get("currency")
                or profile.get("currency")
                or company_currency,
                "conversion_rate": flt(invoice.get("conversion_rate") or 1) or 1,
                "plc_conversion_rate": flt(invoice.get("plc_conversion_rate") or 1)
                or 1,
                "price_list": invoice.get("price_list")
                or profile.get("selling_price_list"),
                "customer": customer,
                "customer_group": customer_group,
                "territory": territory,
                "items": pricing_items,
            }
        )

        # Call ERPNext pricing engine - it handles all conflicts based on priority
        pricing_results = erpnext_apply_pricing_rule(pricing_args) or []

        if not pricing_results:
            return {"items": items}

        raw_rule_names = set()
        for result in pricing_results:
            if not result:
                continue
            rules = []
            if erpnext_get_applied_pricing_rules:
                rules = erpnext_get_applied_pricing_rules(result.get("pricing_rules"))
            else:
                raw_rules = result.get("pricing_rules") or []
                if isinstance(raw_rules, str):
                    if raw_rules.startswith("["):
                        rules = json.loads(raw_rules)
                    else:
                        rules = [r.strip() for r in raw_rules.split(",") if r.strip()]
                elif isinstance(raw_rules, (list, tuple, set)):
                    rules = list(raw_rules)
            raw_rule_names.update(rules)

        all_target_rule_names = set(raw_rule_names) | set(selected_offer_names)

        rule_map = {}
        if all_target_rule_names:
            rule_records = frappe.get_all(
                "Pricing Rule",
                filters={"name": ["in", list(all_target_rule_names)]},
                fields=[
                    "name",
                    "title",
                    "promotional_scheme",
                    "coupon_code_based",
                    "promotional_scheme_id",
                    "price_or_product_discount",
                    "apply_on",
                    "rate_or_discount",
                    "discount_percentage",
                    "discount_amount",
                    "rate",
                    "applicable_for",
                    "customer",
                    "customer_group",
                    "territory",
                ],
            )

            # A Pricing Rule can be restricted via "Applicable For"
            # (Customer / Customer Group / Territory). Drop rules that do not
            # target this customer, otherwise the selected-offer fallback below
            # (_check_item_matches_rule) - which only matches on item/brand -
            # could apply another customer group's discount.
            allowed_customer_groups = []
            allowed_territories = []
            if customer:
                from pos_next.api.offers import (
                    _get_tree_lineage,
                    _offer_matches_customer,
                )

                customer_details = (
                    frappe.db.get_value(
                        "Customer",
                        customer,
                        ["customer_group", "territory"],
                        as_dict=True,
                    )
                    or {}
                )
                allowed_customer_groups = _get_tree_lineage(
                    "Customer Group",
                    customer_group or customer_details.get("customer_group"),
                )
                allowed_territories = _get_tree_lineage(
                    "Territory", territory or customer_details.get("territory")
                )

            for record in rule_records:
                if record.coupon_code_based:
                    continue
                if customer and not _offer_matches_customer(
                    record, customer, allowed_customer_groups, allowed_territories
                ):
                    continue
                rule_map[record.name] = record

        if selected_offer_names:
            # Restrict available rules to the ones explicitly selected from the UI.
            rule_map = {
                name: details
                for name, details in rule_map.items()
                if name in selected_offer_names
                or (details.get("promotional_scheme") and details.get("promotional_scheme") in selected_offer_names)
                or (details.get("promotional_scheme_id") and details.get("promotional_scheme_id") in selected_offer_names)
            }

        if not rule_map:
            return {"items": items}

        applied_rules = set()
        free_items = []

        for item_index in range(len(prepared_items)):
            item_doc = prepared_items[item_index]
            result = pricing_results[item_index] if item_index < len(pricing_results) else {}

            rule_names = []
            if result:
                if erpnext_get_applied_pricing_rules:
                    rule_names = erpnext_get_applied_pricing_rules(
                        result.get("pricing_rules")
                    )
                else:
                    raw_rules = result.get("pricing_rules") or []
                    if isinstance(raw_rules, str):
                        if raw_rules.startswith("["):
                            rule_names = json.loads(raw_rules)
                        else:
                            rule_names = [
                                r.strip() for r in raw_rules.split(",") if r.strip()
                            ]
                    elif isinstance(raw_rules, (list, tuple, set)):
                        rule_names = list(raw_rules)

            applicable_rule_names = [
                name for name in rule_names or [] if name in rule_map
            ]

            if selected_offer_names and not applicable_rule_names:
                for sel_name in rule_map.keys():
                    if _check_item_matches_rule(item_doc, sel_name):
                        applicable_rule_names.append(sel_name)

            if not applicable_rule_names:
                continue

            applied_rules.update(applicable_rule_names)

            qty = flt(item_doc.get("qty") or item_doc.get("quantity") or 0)
            price_list_rate = flt(
                (result and result.get("price_list_rate"))
                or item_doc.get("price_list_rate")
                or item_doc.get("rate")
                or 0
            )

            # Get discount from result or fetch from pricing rule
            discount_percentage = flt((result and result.get("discount_percentage")) or 0)
            per_unit_discount = flt((result and result.get("discount_amount")) or 0)

            if (
                not discount_percentage
                and not per_unit_discount
                and applicable_rule_names
            ):
                for rule_name in applicable_rule_names:
                    rule_doc = rule_map.get(rule_name)
                    if not rule_doc:
                        continue

                    # Fetch full pricing rule to get discount values
                    full_rule = frappe.get_cached_doc("Pricing Rule", rule_name)

                    if (
                        full_rule.rate_or_discount == "Discount Percentage"
                        and full_rule.discount_percentage
                    ):
                        discount_percentage += flt(full_rule.discount_percentage)
                    elif (
                        full_rule.rate_or_discount == "Discount Amount"
                        and full_rule.discount_amount
                    ):
                        per_unit_discount += flt(full_rule.discount_amount)
                    elif full_rule.rate_or_discount == "Rate" and full_rule.rate:
                        # Apply fixed rate
                        price_list_rate = flt(full_rule.rate)

            line_discount_amount = 0
            if discount_percentage and qty and price_list_rate:
                line_discount_amount = price_list_rate * qty * discount_percentage / 100
            elif per_unit_discount and qty:
                line_discount_amount = per_unit_discount * qty
            else:
                line_discount_amount = per_unit_discount

            if (
                not discount_percentage
                and line_discount_amount
                and qty
                and price_list_rate
            ):
                base_amount = price_list_rate * qty
                if base_amount:
                    discount_percentage = (line_discount_amount / base_amount) * 100

            item_doc.discount_percentage = discount_percentage
            item_doc.discount_amount = line_discount_amount
            item_doc.price_list_rate = price_list_rate
            item_doc.rate = flt(item_doc.get("rate") or price_list_rate)
            item_doc.pricing_rules = applicable_rule_names

            item_doc.applied_promotional_schemes = list(
                {
                    rule_map[name].promotional_scheme
                    for name in applicable_rule_names
                    if rule_map[name].promotional_scheme
                }
            )

            for free_item in (result and result.get("free_item_data")) or []:
                rule_name = free_item.get("pricing_rules")
                if not rule_name or rule_name not in rule_map:
                    continue
                free_item_doc = frappe._dict(free_item)
                free_item_doc.applied_promotional_scheme = rule_map[
                    rule_name
                ].promotional_scheme
                free_items.append(free_item_doc)

        return {
            "items": [dict(item) for item in prepared_items],
            "free_items": [dict(item) for item in free_items],
            "applied_pricing_rules": sorted(applied_rules),
        }
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), "Apply Offers Error")
        frappe.throw(_("Error applying offers: {0}").format(str(e)))
