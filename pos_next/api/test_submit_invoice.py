"""Unit coverage for the merger's stock and stale-draft checks."""

from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from pos_next.api import invoices


class TestMergerInvoiceGuards(TestCase):
    def test_stock_is_counted_across_cart_lines_for_the_same_batch(self):
        rows = [
            {"item_code": "STU19AA", "warehouse": "GUIN - G", "batch_no": "BATCH-1",
             "qty": 2, "is_stock_item": 1},
            {"item_code": "STU19AA", "warehouse": "GUIN - G", "batch_no": "BATCH-1",
             "qty": 3, "is_stock_item": 1},
        ]

        with patch.object(invoices, "_get_available_stock", return_value=4):
            errors = invoices._collect_stock_errors(rows)

        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["item_code"], "STU19AA")
        self.assertEqual(errors[0]["warehouse"], "GUIN - G")
        self.assertEqual(errors[0]["requested_qty"], 5)
        self.assertEqual(errors[0]["available_qty"], 4)

    def test_staff_cannot_overwrite_a_newer_draft(self):
        current = frappe._dict(modified=datetime(2026, 12, 22, 10, 0, 1), modified_by="cashier")
        mocked_db = Mock()
        mocked_db.get_value.return_value = current
        with (
            patch.object(frappe, "db", mocked_db, create=True),
            patch.object(frappe, "throw", Mock(side_effect=frappe.TimestampMismatchError)),
            patch.object(invoices, "_", lambda text: text),
            patch.object(invoices, "get_fullname", return_value="Cashier"),
            patch.object(invoices, "format_datetime", return_value="10:00:01"),
        ):
            with self.assertRaises(frappe.TimestampMismatchError):
                invoices._assert_not_stale("Sales Invoice", "SINV-1", "2026-12-22 10:00:00")

    def test_current_draft_is_accepted_without_writes(self):
        modified = datetime(2026, 12, 22, 10, 0, 1)
        mocked_db = Mock()
        mocked_db.get_value.return_value = frappe._dict(modified=modified, modified_by="cashier")

        with patch.object(frappe, "db", mocked_db, create=True):
            invoices._assert_not_stale("Sales Invoice", "SINV-1", modified)

        mocked_db.set_value.assert_not_called()
        mocked_db.commit.assert_not_called()
