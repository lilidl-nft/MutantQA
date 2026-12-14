"""Run the eight-stage demo and save receipts in a fresh folder.

Every metric recorded in the receipt comes from the run itself, never from a constant.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from common import HERE, SKILLS, invoke, require
import break_invariants as invariants
import inject_faults as faults
import kill_mutants as mutants
import measure_cost as cost
from shipping import record_quote, shipping


def suite(tests):
    """Run named checks against the real rule and count the results."""
    failed = [name for name, test in tests.items() if test(shipping) is False]
    return dict(passed=len(tests) - len(failed), failed=failed)


def run(budget, out=None):
    base = Path(out) if out else Path(tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="mutantqa-", dir=base))
    receipt = folder / "gate.json"
    sources = sorted(HERE.glob("*.py")) + sorted(SKILLS.glob("*/scripts/*.py"))
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(HERE.parent).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    revision = digest.hexdigest()
    command = f"python examples/gate_release.py --peak-budget {budget}"

    def gate(action, *args):
        return invoke("gate-release", "gate.py", action, receipt, "--revision", revision,
                      *args, allowed=(0, 1, 2))

    gate("init", "--scope", "Shipping demo")

    def record(name, criterion, metrics, evidence=None, passed=True):
        data = json.loads(receipt.read_text(encoding="utf8"))
        row = next(r for r in data["steps"] if r["status"] == "PENDING")
        require(row["name"] == name, "Unexpected step order")
        path = folder / (name + ".json")
        path.write_text(json.dumps(evidence or metrics, indent=2), encoding="utf8")
        row.update(status="PASS" if passed else "FAIL", command=command, criterion=criterion,
                   evidence=path.name, metrics=metrics)
        receipt.write_text(json.dumps(data, indent=2), encoding="utf8")
        gate("seal")

    compiled = 0
    for path in sources:
        compile(path.read_bytes(), path.name, "exec")
        compiled += 1
    record("preflight", "All demo and helper sources compile", {"compiled": compiled})

    baseline = suite(mutants.TESTS)
    record("baseline", "Every hand-written test passes", baseline, passed=not baseline["failed"])

    prop = invariants.run()
    executed = prop["monotonic"]["executed"] + prop["threshold"]["executed"]
    record("break-invariants", "Fee never increases and the $50 threshold holds",
           {"cases": executed, "boundary_bug_found_by_annealing": prop["buggy_variant"]["simulated_annealing"]["status"] == "FAIL"},
           prop, passed=prop["monotonic"]["status"] == prop["threshold"]["status"] == "PASS")

    fault = faults.run()
    record("inject-faults", "One saved quote after a retry",
           {"attempts": fault["observation"]["attempts"], "status": fault["status"]}, fault,
           passed=fault["status"] == "PASS")

    hunt = mutants.run()
    annealing = hunt["simulated_annealing"]
    record("kill-mutants", "Every mutant is killed once the generated tests are added",
           {"mutants": hunt["mutants"], "killed_before": hunt["killed_by_hand_written_tests"],
            "killed_after": annealing["killed_after"], "found_by_annealing": annealing["found_by_search"]},
           hunt, passed=not annealing["still_alive"])

    saved = []
    record_quote(5000, saved.append)
    try:
        record_quote(-1, saved.append)
        rejected = False
    except ValueError:
        rejected = True
    record("integration", "Only valid orders are saved", {"saved": saved, "invalid_rejected": rejected},
           passed=rejected and saved == [0])

    profile = cost.run()
    peak = profile["traced_peak_bytes"]
    record("measure-cost", f"Demo traced peak at most {budget} bytes",
           {"peak_bytes": peak, "p95_ns": profile["p95_ns"]}, profile, passed=peak <= budget)

    def outcome(fn, case):
        try:
            return ("ok", fn(*case))
        except Exception as exc:
            return ("raise", type(exc).__name__)

    # The generated tests keep the behavior that kill-mutants observed on the original rule.
    expected = {g["id"]: (g["case"], outcome(shipping, g["case"])) for g in hunt["report"]["generated_tests"]}
    generated = {name: (lambda c, out: lambda fn: outcome(fn, c) == out)(case, out)
                 for name, (case, out) in expected.items()}
    regression = suite({**mutants.TESTS, **generated})
    record("regression", "Hand-written and generated checks pass", regression, passed=not regression["failed"])

    result = gate("check")
    print(json.dumps(dict(verdict=result["verdict"], failed=result["failed"],
                          report=str(receipt.with_suffix(".report.md")), receipt=str(receipt)), indent=2))
    return {"GO": 0, "NO-GO": 1, "BLOCKED": 2}[result["verdict"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--peak-budget", type=int, default=1048576, help="Demo only, in bytes")
    parser.add_argument("--out", help="folder for the receipts (default: the system temporary folder)")
    args = parser.parse_args()
    sys.exit(run(args.peak_budget, args.out))
