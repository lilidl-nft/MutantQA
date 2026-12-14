"""Run three small shipping mutants against two suites and analyze both matrices."""
import json
from common import evaluate, require
from shipping import shipping

# These explicit variants keep the demo self-contained and never edit the source.
MUTANTS = {
    "strict_threshold": lambda n: 0 if n > 5000 else 500,
    "always_free": lambda n: 0,
    "never_free": lambda n: 500,
}
BASE = {"below": (4999, 500), "above": (5001, 0)}
EXTENDED = {**BASE, "exact": (5000, 0)}


def failures(fn, tests):
    return [name for name, (n, expected) in tests.items() if fn(n) != expected]


def analyze(tests):
    require(not failures(shipping, tests), "Baseline failed")
    rows = {}
    for name, mutant in MUTANTS.items():
        kills = failures(mutant, tests)
        rows[name] = dict(status="killed" if kills else "survived", kills=kills)
    data = dict(tests=list(tests), rows=rows, baseline_ok=True)
    return dict(matrix=rows, **evaluate("mutation-analysis", "matrix.py", data, "--budget", 2))


def run():
    before, after = analyze(BASE), analyze(EXTENDED)
    require(before["survived"] == ["strict_threshold"], "Expected a missing boundary test")
    require(after["killed"] == 3 and after["complete"], "Boundary regression failed")
    return dict(before=before, after=after)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
