"""Check that increasing an order cannot increase the shipping fee."""
import json
from common import invoke, require
from shipping import shipping


def generate(rng):
    n = rng.choice([0, 4999, 5000, 5001, rng.randrange(100000)])
    return [n, rng.randrange(1, 1000)]


def check(case):
    cents, extra = case
    return 0 <= shipping(cents + extra) <= shipping(cents) <= 500


def run():
    result = invoke("property-based-testing", "properties.py", __file__,
                    "--seed", 42, "--cases", 200)
    require(result["executed"] == 200 and result["status"] == "PASS", "Incomplete property check")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
