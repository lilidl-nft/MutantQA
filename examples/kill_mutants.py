"""Create mutants of the shipping rule, then hunt the survivors with simulated annealing.

This file is also the adapter that kill-mutants loads: SUBJECT, FUNCTION, TESTS,
generate and mutate describe how to call the rule and how to move between inputs.
"""
import json
from pathlib import Path
import sys
from common import invoke, require

SUBJECT = "shipping.py"
FUNCTION = "shipping"
# The hand-written suite: one order below the threshold and one above it.
TESTS = {
    "below": lambda shipping: shipping(4999) == 500,
    "above": lambda shipping: shipping(5001) == 0,
}


def generate(rng):
    """Any order from -$10.00 to $1,000.00, in cents."""
    return [rng.randrange(-1000, 100000)]


def mutate(case, rng):
    """A nearby order: small and large steps, so the search can both explore and refine."""
    return [case[0] + rng.choice((-1, 1)) * rng.choice((1, 2, 5, 10, 100, 1000, 10000))]


def hunt(search, budget=500):
    return invoke("kill-mutants", "hunt.py", __file__, "--search", search, "--budget", budget,
                  allowed=(0, 1))


def summary(report):
    return dict(found_by_search=report["found_by_search"], killed_after=report["killed_after"],
                still_alive=report["survivors_after"])


def run():
    subject = Path(__file__).resolve().parent / SUBJECT
    created = invoke("create-mutants", "mutate.py", subject)
    annealed, genetic, random_search = hunt("anneal"), hunt("genetic"), hunt("random")
    require(created["count"] == annealed["mutants"] == 14, "Unexpected mutant count")
    require(annealed["killed_before"] == 8, "The hand-written tests should kill 8 of 14 mutants")
    require(annealed["survivors_after"] == [], "Annealing should kill every survivor")
    require(random_search["found_by_search"] < annealed["found_by_search"], "Annealing should beat random search")
    return dict(
        mutants=created["count"],
        killed_by_hand_written_tests=annealed["killed_before"],
        simulated_annealing=dict(summary(annealed),
                                 generated_tests=sorted({g["suggested_test"] for g in annealed["generated_tests"]})),
        genetic_algorithm=summary(genetic),
        random_search=summary(random_search),
        report=annealed,
    )


if __name__ == "__main__":
    result = run()
    if "--full" not in sys.argv:
        result.pop("report")
    print(json.dumps(result, indent=2))
