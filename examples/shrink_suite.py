"""Shrink the suite that kill-mutants produced, keeping every mutant killed."""
import json
from pathlib import Path
import tempfile
from common import invoke, require


def run():
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / "kill-mutants.json"
        here = Path(__file__).resolve().parent
        invoke("kill-mutants", "hunt.py", here / "kill_mutants.py", "--out", report)
        result = invoke("shrink-suite", "minimize.py", report)
    require(result["status"] == "MINIMIZED" and result["mutants_killed"] == 13, "Kill set not preserved")
    require(result["tests_after"] < result["tests_before"], "Expected redundant tests")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
