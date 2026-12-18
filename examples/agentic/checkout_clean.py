"""checkout.py after the agent's cleanup: the dead max(result, 0) is gone.

kill-mutants proved that result can never be negative, so the clamp never changed
anything and its mutant could never be killed. Without it, every mutant is killable.

Bulk orders of 10 or more items get 10% off. The SAVE5 coupon takes $5 off
orders whose subtotal is at least $30.
"""


def total(subtotal_cents, items, coupon=None):
    if type(subtotal_cents) is not int or subtotal_cents < 0 or items < 1:
        raise ValueError("Expected a nonnegative subtotal and at least one item")
    percent = 10 if items >= 10 else 0
    result = subtotal_cents - subtotal_cents * percent // 100
    if coupon == "SAVE5" and subtotal_cents >= 3000:
        result -= 500
    return result
