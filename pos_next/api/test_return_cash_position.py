import unittest

from pos_next.api.invoices import net_cash_held


class TestNetCashHeld(unittest.TestCase):
	def test_pos_payment_only(self):
		self.assertEqual(net_cash_held(20000, 0, 0, 0, 0), {"total_received": 20000, "refundable_balance": 20000})

	def test_later_payment_entry_counts(self):
		result = net_cash_held(20000, 0, 3652, 0, 0)
		self.assertEqual(result["total_received"], 23652)
		self.assertEqual(result["refundable_balance"], 23652)

	def test_change_given_is_not_held(self):
		self.assertEqual(net_cash_held(3200, 200, 0, 0, 0)["refundable_balance"], 3000)

	def test_prior_refunds_and_payments_out_reduce_balance(self):
		self.assertEqual(net_cash_held(500, 0, 0, 0, 200)["refundable_balance"], 300)
		self.assertEqual(net_cash_held(500, 0, 100, 50, 0)["refundable_balance"], 550)

	def test_never_negative(self):
		self.assertEqual(net_cash_held(100, 0, 0, 0, 300)["refundable_balance"], 0)

	def test_payment_counted_twice_is_capped_by_settled_amount(self):
		result = net_cash_held(20000, 0, 23652, 0, 0, settled=23652)
		self.assertEqual(result, {"total_received": 23652, "refundable_balance": 23652})

	def test_settled_above_received_does_not_inflate(self):
		self.assertEqual(net_cash_held(500, 0, 0, 0, 0, settled=3000)["total_received"], 500)
