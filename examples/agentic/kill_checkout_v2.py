"""Second draft of the adapter, after reading the first run's diagnoses.

m002, m006 and m010 were "not_infected": the first generator never produced a negative
subtotal or zero items, so nothing could tell `< 0` from `< -1`. The agent widens the
input space to include invalid orders, because rejecting them is part of the contract.
"""
from kill_checkout import COUPONS, SUBJECT, FUNCTION, TESTS, crossover  # noqa: F401


def generate(rng):
    return [rng.randrange(-2000, 20000), rng.randrange(-2, 30), rng.choice(COUPONS)]


def mutate(case, rng):
    subtotal, items, coupon = case
    field = rng.randrange(3)
    if field == 0:
        subtotal += rng.choice((-1, 1)) * rng.choice((1, 10, 100, 1000))
    elif field == 1:
        items += rng.choice((-1, 1)) * rng.choice((1, 2, 5))
    else:
        coupon = rng.choice(COUPONS)
    return [subtotal, items, coupon]
