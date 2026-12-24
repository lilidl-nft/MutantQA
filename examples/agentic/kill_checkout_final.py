"""Final adapter: the second draft plus the agent's equivalence claim for the last survivor.

After the second run only m034 survives, with the diagnosis "not_propagated": the mutated
expression changes, but the output never does. The agent proves why instead of searching
longer, and records the proof. kill-mutants keeps hunting m034 anyway, so if a future change
makes it killable, the claim is refuted instead of hiding a real gap.
"""
from kill_checkout_v2 import COUPONS, SUBJECT, FUNCTION, TESTS, crossover, generate, mutate  # noqa: F401

EQUIVALENT = {
    "m034": {
        "mutated": "return max(result, -1)",
        "evidence": (
            "result is never negative. Validation rejects a negative subtotal; the bulk "
            "discount removes at most 10%, so result >= 0.9 * subtotal >= 0; the coupon "
            "subtracts 500 only when subtotal >= 3000, leaving at least 2200. Since result >= 0, "
            "max(result, 0) and max(result, -1) both return result: the mutant is equivalent, "
            "and the max() call in checkout.py is dead code."
        ),
    },
}
