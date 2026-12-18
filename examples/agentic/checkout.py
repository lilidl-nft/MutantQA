"""A small checkout rule, the kind of module an agent is asked to harden.

Bulk orders of 10 or more items get 10% off. The SAVE5 coupon takes $5 off
orders whose subtotal is at least $30. The total is never negative.
"""


def total(subtotal_cents, items, coupon=None):
    if type(subtotal_cents) is not int or subtotal_cents < 0 or items < 1:
        raise ValueError("Expected a nonnegative subtotal and at least one item")
    percent = 10 if items >= 10 else 0
    result = subtotal_cents - subtotal_cents * percent // 100
    if coupon == "SAVE5" and subtotal_cents >= 3000:
        result -= 500
    return max(result, 0)
