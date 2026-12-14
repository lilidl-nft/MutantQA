"""Run the eight-stage demo and save receipts in a fresh local directory."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from common import HERE, SKILLS, invoke, require
import fault_injection
import mutation_analysis as mutation
import property_based_testing as properties
import resource_profiling as resources
from shipping import record_quote, shipping


def run(budget):
    folder = Path(tempfile.mkdtemp(prefix="mutantqa-", dir=Path.cwd()))
    receipt = folder / "gate.json"
    sources = sorted(HERE.glob("*.py")) + sorted(SKILLS.glob("*/scripts/*.py"))
    digest = hashlib.sha256()
    for path in sources:
        digest.update(path.relative_to(HERE.parent).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    revision = digest.hexdigest()

    def gate(action, *args):
        return invoke("quality-gate", "gate.py", action, receipt, "--revision", revision,
                      *args, allowed=(0, 1, 2))

    gate("init", "--scope", "Shipping demo")

    def record(name, criterion, metrics, evidence=None, status="PASS"):
        data = json.loads(receipt.read_text(encoding="utf8"))
        row = next(r for r in data["steps"] if r["status"] == "PENDING")
        require(row["name"] == name, "Unexpected step order")
        path = folder / (name + ".json")
        path.write_text(json.dumps(evidence or metrics, indent=2), encoding="utf8")
        row.update(status=status, command=f"python examples/quality_gate.py --peak-budget {budget}",
                   criterion=criterion, evidence=path.name, metrics=metrics)
        receipt.write_text(json.dumps(data, indent=2), encoding="utf8")
        gate("seal")

    for path in sources:
        compile(path.read_bytes(), path.name, "exec")
    record("preflight", "All demo and helper sources compile", {"compiled": len(sources)})
    require(not mutation.failures(shipping, mutation.BASE), "Baseline failed")
    record("baseline", "Both ordinary orders pass", {"passed": 2})
    prop = properties.run()
    record("property-based-testing", "Fee never increases", {"cases": prop["executed"]}, prop)
    fault = fault_injection.run()
    record("fault-injection", "One saved quote after a retry", {"attempts": 2}, fault)
    changes = mutation.run()
    record("mutation-analysis", "All three mutants detected after adding the boundary",
           {"before": changes["before"]["killed"], "after": changes["after"]["killed"]}, changes)
    saved = []
    record_quote(5000, saved.append)
    try:
        record_quote(-1, saved.append)
    except ValueError:
        pass
    else:
        raise RuntimeError("Invalid order accepted")
    require(saved == [0], "Unexpected saved quote")
    record("integration", "Only valid orders are saved", {"saved": saved})
    profile = resources.run()
    peak = profile["traced_peak_bytes"]
    record("resource-profiling", f"Demo traced peak at most {budget} bytes",
           {"peak_bytes": peak, "p95_ns": profile["p95_ns"]}, profile,
           "PASS" if peak <= budget else "FAIL")
    require(not mutation.failures(shipping, mutation.EXTENDED), "Regression failed")
    record("regression", "All three price checks pass", {"passed": 3})
    result = gate("check")
    print(json.dumps(dict(verdict=result["verdict"], failed=result["failed"],
                          report=str(receipt.with_suffix(".report.md")), receipt=str(receipt)), indent=2))
    return {"GO": 0, "NO-GO": 1, "BLOCKED": 2}[result["verdict"]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--peak-budget", type=int, default=1048576, help="Demo only, in bytes")
    sys.exit(run(parser.parse_args().peak_budget))
