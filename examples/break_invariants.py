"""Check two shipping properties, and show annealing find a boundary bug that random sampling misses.

This file is also the adapter for break-invariants. The property under test is chosen by
the MUTANTQA_PROPERTY environment variable so one file can demonstrate several runs.
"""
import json
import os
from common import invoke, require
from shipping import shipping

PROPERTY = os.environ.get("MUTANTQA_PROPERTY", "monotonic")


def buggy(cents):
    """A plausible regression: the threshold became strict."""
    return 0 if cents > 5000 else 500


def generate(rng):
    if PROPERTY == "monotonic":
        return [rng.choice([0, 4999, 5000, 5001, rng.randrange(100000)]), rng.randrange(1, 1000)]
    return [rng.randrange(100000)]


def check(case):
    if PROPERTY == "monotonic":
        cents, extra = case
        return 0 <= shipping(cents + extra) <= shipping(cents) <= 500
    fee = shipping if PROPERTY == "threshold" else buggy
    cents = case[0]
    return fee(cents) == (0 if cents >= 5000 else 500)


def score(case):
    """Distance to the documented $50 threshold: orders near it are the interesting ones."""
    return abs(case[0] - 5000)


def mutate(case, rng):
    return [max(0, case[0] + rng.choice((-1, 1)) * rng.choice((1, 10, 100, 1000)))]


def prop(name, search, cases=200):
    os.environ["MUTANTQA_PROPERTY"] = name
    try:
        return invoke("break-invariants", "properties.py", __file__, "--seed", 42, "--cases", cases,
                      "--search", search, allowed=(0, 1))
    finally:
        os.environ.pop("MUTANTQA_PROPERTY", None)


def run():
    monotonic = prop("monotonic", "random")
    require(monotonic["executed"] == 200 and monotonic["status"] == "PASS", "Incomplete property check")
    threshold = prop("threshold", "anneal")
    require(threshold["status"] == "PASS", "The real rule should respect the threshold")
    random_bug, annealed_bug = prop("buggy", "random"), prop("buggy", "anneal")
    require(random_bug["status"] == "PASS", "Random sampling is not expected to hit exactly 5000")
    require(annealed_bug["status"] == "FAIL" and annealed_bug["reduced_case"] == [5000],
            "Annealing should find the broken boundary")
    return dict(monotonic=monotonic, threshold=threshold,
                buggy_variant=dict(random_search=random_bug, simulated_annealing=annealed_bug))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
