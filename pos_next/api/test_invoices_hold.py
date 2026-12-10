# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from pos_next.api.invoices import save_pos_draft


class TestSavePosDraftIdempotency(FrappeTestCase):
    def setUp(self):
        self.created_invoices = []
        self.pos_profile = frappe.db.get_value("POS Profile", {"disabled": 0}, "name")
        self.customer = frappe.db.get_value("Customer", {"disabled": 0}, "name")
        self.item = frappe.db.get_value(
            "Item", {"disabled": 0, "is_sales_item": 1}, ["name", "stock_uom"], as_dict=True
        )
        if not (self.pos_profile and self.customer and self.item):
            self.skipTest("POS Profile, Customer, or Item missing on this site")

        if not frappe.db.has_column("Sales Invoice", "posa_hold_request_id"):
            self.skipTest("Sales Invoice.posa_hold_request_id column not migrated on this site")

    def tearDown(self):
        for name in self.created_invoices:
            if frappe.db.exists("Sales Invoice", name):
                frappe.delete_doc("Sales Invoice", name, force=True, ignore_permissions=True)
        frappe.db.commit()

    def test_same_client_request_id_twice_creates_one_invoice_with_latest_cart(self):
        request_id = f"test-hold-{frappe.generate_hash(length=10)}"

        def build_payload(qty):
            return {
                "pos_profile": self.pos_profile,
                "customer": self.customer,
                "client_request_id": request_id,
                "items": [
                    {
                        "item_code": self.item.name,
                        "qty": qty,
                        "uom": self.item.stock_uom,
                        "rate": 100,
                    }
                ],
            }

        with patch("pos_next.api.invoices.is_server_side_draft_enabled", return_value=True):
            first = save_pos_draft(json.dumps(build_payload(1)))
            self.created_invoices.append(first["invoice_name"])

            second = save_pos_draft(json.dumps(build_payload(3)))
            if second["invoice_name"] not in self.created_invoices:
                self.created_invoices.append(second["invoice_name"])

        self.assertEqual(first["invoice_name"], second["invoice_name"])

        matching = frappe.get_all(
            "Sales Invoice",
            filters={"posa_hold_request_id": request_id, "docstatus": 0},
            pluck="name",
        )
        self.assertEqual(len(matching), 1)
        self.assertEqual(second["items"][0]["qty"], 3)
