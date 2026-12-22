import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


def _install_frappe_stubs():
    """Install lightweight frappe and erpnext stubs so pos_next.api.invoices imports cleanly."""
    if "frappe" in sys.modules:
        return

    frappe = types.ModuleType("frappe")

    class ValidationError(Exception):
        pass

    class TimestampMismatchError(Exception):
        pass

    class QueryDeadlockError(Exception):
        pass

    class DoesNotExistError(Exception):
        pass

    class PermissionError(Exception):
        pass

    frappe.ValidationError = ValidationError
    frappe.TimestampMismatchError = TimestampMismatchError
    frappe.QueryDeadlockError = QueryDeadlockError
    frappe.DoesNotExistError = DoesNotExistError
    frappe.PermissionError = PermissionError
    frappe._ = lambda msg, *args, **kwargs: msg
    frappe.whitelist = lambda *args, **kwargs: (lambda fn: fn)
    frappe.as_json = lambda obj: json.dumps(obj)
    frappe.get_traceback = lambda: "traceback"
    frappe.log_error = MagicMock()
    frappe.msgprint = MagicMock()
    frappe.flags = types.SimpleNamespace(ignore_account_permission=False, in_test=True)
    frappe.db = MagicMock()
    frappe.get_doc = MagicMock()
    frappe.get_cached_doc = MagicMock()
    frappe.delete_doc = MagicMock()

    def _throw(msg, exc=None, title=None):
        err_cls = exc or ValidationError
        raise err_cls(msg)

    frappe.throw = MagicMock(side_effect=_throw)

    frappe_utils = types.ModuleType("frappe.utils")
    frappe_utils.flt = lambda v, precision=None: float(v or 0)
    frappe_utils.cint = lambda v: int(v or 0)
    frappe_utils.cstr = lambda v: "" if v is None else str(v)
    frappe_utils.nowdate = lambda: "2026-11-28"
    frappe_utils.nowtime = lambda: "12:00:00"
    frappe_utils.get_datetime = lambda v: v
    frappe_utils.format_datetime = lambda v: str(v)
    frappe_utils.get_fullname = lambda v: str(v)

    sys.modules["frappe"] = frappe
    sys.modules["frappe.utils"] = frappe_utils

    erpnext = types.ModuleType("erpnext")
    erpnext_stock = types.ModuleType("erpnext.stock")
    erpnext_stock_doctype = types.ModuleType("erpnext.stock.doctype")
    erpnext_batch = types.ModuleType("erpnext.stock.doctype.batch")
    erpnext_batch_batch = types.ModuleType("erpnext.stock.doctype.batch.batch")
    erpnext_batch_batch.get_batch_qty = MagicMock(return_value=[])
    erpnext_batch_batch.get_batch_no = MagicMock(return_value=None)

    erpnext_accounts = types.ModuleType("erpnext.accounts")
    erpnext_accounts_doctype = types.ModuleType("erpnext.accounts.doctype")
    erpnext_si = types.ModuleType("erpnext.accounts.doctype.sales_invoice")
    erpnext_si_si = types.ModuleType("erpnext.accounts.doctype.sales_invoice.sales_invoice")
    erpnext_si_si.get_bank_cash_account = MagicMock()

    sys.modules["erpnext"] = erpnext
    sys.modules["erpnext.stock"] = erpnext_stock
    sys.modules["erpnext.stock.doctype"] = erpnext_stock_doctype
    sys.modules["erpnext.stock.doctype.batch"] = erpnext_batch
    sys.modules["erpnext.stock.doctype.batch.batch"] = erpnext_batch_batch
    sys.modules["erpnext.accounts"] = erpnext_accounts
    sys.modules["erpnext.accounts.doctype"] = erpnext_accounts_doctype
    sys.modules["erpnext.accounts.doctype.sales_invoice"] = erpnext_si
    sys.modules["erpnext.accounts.doctype.sales_invoice.sales_invoice"] = erpnext_si_si


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_install_frappe_stubs()

import frappe

# Load pos_next.api.invoices directly without triggering pos_next/api/__init__.py
for _pkg_name, _pkg_path in [
    ("pos_next", str(ROOT / "pos_next")),
    ("pos_next.api", str(ROOT / "pos_next" / "api")),
]:
    if _pkg_name not in sys.modules:
        _pkg = types.ModuleType(_pkg_name)
        _pkg.__path__ = [_pkg_path]
        sys.modules[_pkg_name] = _pkg

_spec = importlib.util.spec_from_file_location(
    "pos_next.api.invoices", ROOT / "pos_next" / "api" / "invoices.py"
)
invoices_api = importlib.util.module_from_spec(_spec)
sys.modules["pos_next.api.invoices"] = invoices_api
_spec.loader.exec_module(invoices_api)


class _FakeItem(dict):
    def as_dict(self):
        return dict(self)


class _FakeInvoiceDoc:
    def __init__(self, name="SINV-26-00001", docstatus=0, items=None, pos_profile="Main POS"):
        self.doctype = "Sales Invoice"
        self.name = name
        self.docstatus = docstatus
        self.pos_profile = pos_profile
        self.update_stock = 1
        self.is_return = 0
        self.company = "Guin"
        self.customer = "Test Customer"
        self.grand_total = 100.0
        self.total = 100.0
        self.net_total = 100.0
        self.outstanding_amount = 0.0
        self.paid_amount = 100.0
        self.change_amount = 0.0
        self.payments = []
        self.sales_team = []
        self.items = items or []
        self.flags = types.SimpleNamespace(
            ignore_permissions=False,
            ignore_pricing_rule=False,
            pos_applied_pricing_rules=None,
        )
        self.save = MagicMock()
        self.submit = MagicMock()
        self.cancel = MagicMock()
        self.update = MagicMock()
        self.append = MagicMock()

    def get(self, key, default=None):
        return getattr(self, key, default)


class TestSubmitInvoiceSafety(unittest.TestCase):
    def setUp(self):
        frappe.delete_doc.reset_mock()
        frappe.db.reset_mock()
        frappe.db.get_value.side_effect = None
        frappe.db.get_value.return_value = None
        frappe.log_error.reset_mock()
        frappe.get_doc.reset_mock()
        frappe.throw.reset_mock()

    def test_failed_submit_never_cancels_or_deletes_invoice(self):
        draft_doc = _FakeInvoiceDoc(
            name="SINV-26-06387",
            items=[_FakeItem(item_code="STU19AA", warehouse="GUIN - G", qty=1, is_stock_item=1)],
        )
        draft_doc.submit.side_effect = frappe.ValidationError("1.0 units of Item STU19AA needed in Warehouse GUIN - G")

        edit_lock_mod = types.ModuleType("pos_next.api.edit_lock")
        edit_lock_mod.guard = MagicMock()
        edit_lock_mod.release = MagicMock()

        with patch.dict(sys.modules, {"pos_next.api.edit_lock": edit_lock_mod}), \
             patch.object(invoices_api, "_assert_not_stale"), \
             patch.object(invoices_api, "_get_editable_invoice", return_value=draft_doc), \
             patch.object(invoices_api, "_validate_stock_on_invoice"):
            with self.assertRaises(frappe.ValidationError):
                invoices_api.submit_invoice(
                    invoice=json.dumps({"name": "SINV-26-06387", "pos_profile": "Main POS"}),
                    data=json.dumps({}),
                )

        draft_doc.cancel.assert_not_called()
        frappe.delete_doc.assert_not_called()
        frappe.db.commit.assert_not_called()

    def test_insufficient_stock_blocks_before_insert_and_names_item_and_warehouse(self):
        def _db_get_value(doctype, filters=None, fieldname=None, as_dict=False):
            if doctype == "Item":
                return 1
            if doctype == "Bin":
                return 1.0
            if doctype == "POS Settings":
                return 0
            if doctype == "POS Profile":
                return 1
            return None

        frappe.db.get_value.side_effect = _db_get_value
        frappe.db.get_single_value.return_value = 0

        with patch.object(invoices_api, "_assert_not_stale"), \
             patch.object(invoices_api, "_get_editable_invoice", return_value=None), \
             patch.object(invoices_api, "update_invoice") as mock_update_invoice:
            with self.assertRaises(frappe.ValidationError) as ctx:
                invoices_api.submit_invoice(
                    invoice=json.dumps({
                        "pos_profile": "Main POS",
                        "set_warehouse": "GUIN - G",
                        "items": [
                            {"item_code": "TVNF223060", "item_name": "TVN Filter", "qty": 3},
                            {"item_code": "TVNF223060", "item_name": "TVN Filter", "qty": 2},
                        ],
                    }),
                    data=json.dumps({}),
                )

        mock_update_invoice.assert_not_called()
        frappe.delete_doc.assert_not_called()
        msg = str(ctx.exception)
        self.assertIn("TVNF223060", msg)
        self.assertIn("GUIN - G", msg)
        self.assertIn("5.0", msg)
        self.assertIn("1.0", msg)

    def test_timestamp_mismatch_when_already_submitted_returns_already_submitted_without_delete(self):
        draft_doc = _FakeInvoiceDoc(name="SINV-26-07164")
        draft_doc.submit.side_effect = frappe.TimestampMismatchError("modified mismatch")
        frappe.db.get_value.return_value = 1

        edit_lock_mod = types.ModuleType("pos_next.api.edit_lock")
        edit_lock_mod.guard = MagicMock()
        edit_lock_mod.release = MagicMock()

        with patch.dict(sys.modules, {"pos_next.api.edit_lock": edit_lock_mod}), \
             patch.object(invoices_api, "_assert_not_stale"), \
             patch.object(invoices_api, "_get_editable_invoice", return_value=draft_doc), \
             patch.object(invoices_api, "_validate_stock_on_invoice"):
            with self.assertRaises(frappe.ValidationError) as ctx:
                invoices_api.submit_invoice(
                    invoice=json.dumps({"name": "SINV-26-07164", "pos_profile": "Main POS"}),
                    data=json.dumps({}),
                )

        frappe.db.rollback.assert_called_once()
        draft_doc.cancel.assert_not_called()
        frappe.delete_doc.assert_not_called()
        self.assertIn("already been submitted", str(ctx.exception))

    def test_deadlock_retries_and_succeeds_without_deleting(self):
        first_doc = _FakeInvoiceDoc(name="SINV-26-09999")
        first_doc.submit.side_effect = frappe.QueryDeadlockError("deadlock")

        retry_doc = _FakeInvoiceDoc(name="SINV-26-09999")

        edit_lock_mod = types.ModuleType("pos_next.api.edit_lock")
        edit_lock_mod.guard = MagicMock()
        edit_lock_mod.release = MagicMock()

        with patch.dict(sys.modules, {"pos_next.api.edit_lock": edit_lock_mod}), \
             patch.object(invoices_api, "_assert_not_stale"), \
             patch.object(invoices_api, "_get_editable_invoice", side_effect=[first_doc, retry_doc]), \
             patch.object(invoices_api, "_validate_stock_on_invoice"), \
             patch.object(invoices_api.time, "sleep"):
            result = invoices_api.submit_invoice(
                invoice=json.dumps({"name": "SINV-26-09999", "pos_profile": "Main POS"}),
                data=json.dumps({}),
            )

        frappe.db.rollback.assert_called_once()
        frappe.delete_doc.assert_not_called()
        first_doc.cancel.assert_not_called()
        retry_doc.submit.assert_called_once()
        self.assertEqual(result["name"], "SINV-26-09999")

    def test_deadlock_retry_checks_stale_before_overwriting(self):
        first_doc = _FakeInvoiceDoc(name="SINV-26-09998")
        first_doc.submit.side_effect = frappe.QueryDeadlockError("deadlock")

        edit_lock_mod = types.ModuleType("pos_next.api.edit_lock")
        edit_lock_mod.guard = MagicMock()
        edit_lock_mod.release = MagicMock()

        with patch.dict(sys.modules, {"pos_next.api.edit_lock": edit_lock_mod}), \
             patch.object(
                 invoices_api,
                 "_assert_not_stale",
                 side_effect=[None, frappe.TimestampMismatchError("changed elsewhere")],
             ) as mock_stale, \
             patch.object(invoices_api, "_get_editable_invoice", return_value=first_doc) as mock_get_editable, \
             patch.object(invoices_api, "_validate_stock_on_invoice"), \
             patch.object(invoices_api.time, "sleep"):
            with self.assertRaises(frappe.TimestampMismatchError):
                invoices_api.submit_invoice(
                    invoice=json.dumps({
                        "name": "SINV-26-09998",
                        "pos_profile": "Main POS",
                        "modified": "2026-12-01 10:00:00",
                    }),
                    data=json.dumps({}),
                )

        self.assertEqual(mock_stale.call_count, 2)
        self.assertEqual(mock_get_editable.call_count, 1)
        frappe.db.rollback.assert_called_once()
        frappe.delete_doc.assert_not_called()

    def test_cleanup_old_drafts_preserves_drafts_when_server_drafts_off(self):
        result = invoices_api.cleanup_old_drafts(pos_profile="Main POS", max_age_hours=1)
        self.assertEqual(result["deleted"], 0)
        frappe.delete_doc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
