"""Measure the time and traced Python memory of a twelve-quote batch."""
import json
from common import invoke, require
from shipping import shipping


def operation():
    return sum(shipping(n) for n in range(4994, 5006))


def run():
    require(operation() == 3000, "Unexpected total")
    data = invoke("resource-profiling", "profile_operation.py", __file__)
    require(data["samples"] == 500, "Incomplete profile")
    return data


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
