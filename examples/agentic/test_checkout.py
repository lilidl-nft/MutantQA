"""The tests an agent hands back after kill-mutants: the three originals plus one per rule edge.

Every new test comes from a killing input the search found. The agent replaced the random
values with the smallest round numbers that still sit on the same boundary, and named each
test after the rule it protects. Run with: python -m unittest test_checkout
"""
import unittest

from checkout import total


class ExistingTests(unittest.TestCase):
    def test_plain_order(self):
        self.assertEqual(total(5000, 1), 5000)

    def test_bulk_discount(self):
        self.assertEqual(total(5000, 12), 4500)

    def test_coupon(self):
        self.assertEqual(total(4000, 1, "SAVE5"), 3500)


class GeneratedFromSurvivingMutants(unittest.TestCase):
    def test_bulk_discount_starts_at_exactly_ten_items(self):  # kills m011 and m013
        self.assertEqual(total(10000, 10), 9000)

    def test_nine_items_pay_full_price(self):  # kills m014
        self.assertEqual(total(10000, 9), 10000)

    def test_coupon_applies_at_exactly_thirty_dollars(self):  # kills m027 and m029
        self.assertEqual(total(3000, 1, "SAVE5"), 2500)

    def test_coupon_needs_thirty_dollars(self):  # kills m030
        self.assertEqual(total(2999, 1, "SAVE5"), 2999)

    def test_empty_order_is_free(self):  # kills m003, m005 and m033
        self.assertEqual(total(0, 1), 0)

    def test_negative_subtotal_is_rejected(self):  # kills m002 and m006
        with self.assertRaises(ValueError):
            total(-1, 1)

    def test_zero_items_are_rejected(self):  # kills m010
        with self.assertRaises(ValueError):
            total(1000, 0)


if __name__ == "__main__":
    unittest.main()
