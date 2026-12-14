"""Inject a local timeout before saving a quote, then retry once."""
import json
from common import evaluate, require
from shipping import record_quote


def run():
    control, saved, calls = [], [], []
    record_quote(4999, control.append)

    def save(fee):
        calls.append(fee)
        if len(calls) == 1:
            raise TimeoutError("Synthetic timeout")
        saved.append(fee)

    actual = "no_error"
    try:
        record_quote(4999, save)
    except TimeoutError as exc:
        actual = type(exc).__name__
    intact = not saved
    fee = record_quote(4999, save)
    row = dict(id="timeout_before_save", injected=actual == "TimeoutError",
               expected="TimeoutError", actual=actual, state_ok=intact,
               recovered=saved == [500] and fee == 500, attempts=len(calls), limit=2)
    data = dict(baseline_ok=control == [500], plan=[row["id"]], observations=[row])
    report = evaluate("fault-injection", "check_faults.py", data)
    require(report["status"] == "PASS", "Recovery failed")
    return dict(report, observation=row)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
