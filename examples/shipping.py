"""An order qualifies for free shipping at exactly 5,000 cents."""
def shipping(cents):
    if type(cents) is not int or cents < 0:
        raise ValueError("Expected a nonnegative integer")
    return 0 if cents >= 5000 else 500


def record_quote(cents, save):
    fee = shipping(cents)
    save(fee)
    return fee
