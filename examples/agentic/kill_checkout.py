"""The adapter an agent writes for kill-mutants after reading checkout.py and its tests."""
SUBJECT = "checkout.py"
FUNCTION = "total"

# The project's existing tests, translated one to one.
TESTS = {
    "plain_order": lambda total: total(5000, 1) == 5000,
    "bulk_discount": lambda total: total(5000, 12) == 4500,
    "coupon": lambda total: total(4000, 1, "SAVE5") == 3500,
}

COUPONS = (None, "SAVE5", "save5", "")


def generate(rng):
    return [rng.randrange(0, 20000), rng.randrange(1, 30), rng.choice(COUPONS)]


def mutate(case, rng):
    """Change one argument: nudge the subtotal or item count, or swap the coupon."""
    subtotal, items, coupon = case
    field = rng.randrange(3)
    if field == 0:
        subtotal = max(0, subtotal + rng.choice((-1, 1)) * rng.choice((1, 10, 100, 1000)))
    elif field == 1:
        items = max(1, items + rng.choice((-1, 1)) * rng.choice((1, 2, 5)))
    else:
        coupon = rng.choice(COUPONS)
    return [subtotal, items, coupon]


def crossover(a, b, rng):
    return [x if rng.random() < 0.5 else y for x, y in zip(a, b)]
