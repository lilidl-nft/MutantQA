"""Compare the Blood engine with the Python one on every file below a folder.

    python3 parity.py mutantqa /usr/lib/python3.13 [--seconds 50]

Every field of every mutant must match, for all operators. `valid` is checked against Python's
compiler for a few random mutants of each file, because checking all of them takes hours.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys
import time
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/create-mutants/scripts"))
import mutate  # noqa: E402

FIELDS = ("operator", "line", "column", "scope", "original", "mutated", "source_line", "mutated_line", "id")


def compare(job):
    binary, path = job
    warnings.simplefilter("ignore")
    try:
        source = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return "unreadable", path, 0, 0
    start = time.perf_counter()
    try:
        expected, _, _ = mutate.build(source, None, operators=mutate.ALL_OPERATORS)
    except (SyntaxError, ValueError, RecursionError) as exc:
        expected = None
        reason = f"{type(exc).__name__}: {exc}"
    middle = time.perf_counter()
    proc = subprocess.run([binary, "create-mutants", str(path), "--operators", "all"], capture_output=True, timeout=60)
    end = time.perf_counter()
    if proc.returncode not in (0, 3):
        return f"CRASH {proc.returncode} {proc.stderr[-200:]!r}", path, 0, 0
    got = json.loads(proc.stdout)
    if expected is None:
        return "both refuse" if got["status"] == "ERROR" else f"only Python refuses ({reason})", path, 0, 0
    if got["status"] == "ERROR":
        return f"ONLY BLOOD REFUSES {got['error']}", path, 0, 0
    for a, b in zip(expected, got["mutants"]):
        for key in FIELDS:
            if a[key] != b[key]:
                kind = "form feed" if any(c in source for c in "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029") else "DIFFERS"
                return f"{kind} at {a['id']} line {b['line']} {key}: {a[key]!r} / {b[key]!r}", path, 0, 0
    if len(expected) != got["count"]:
        return f"DIFFERS count {len(expected)} / {got['count']}", path, 0, 0
    for i in random.Random(0).sample(range(len(expected)), min(3, len(expected))):
        try:
            compile(mutate.apply(source, expected[i]), str(path), "exec", dont_inherit=True)
            valid = True
        except SyntaxError:
            valid = False
        if valid != got["mutants"][i]["valid"]:
            return f"DIFFERS valid {expected[i]['mutated_line']!r}", path, 0, 0
    return "same", path, len(expected), (middle - start, end - middle)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("binary", type=lambda b: str(Path(b).resolve()))
    p.add_argument("folder", type=Path)
    p.add_argument("--seconds", type=float, default=50)
    a = p.parse_args()
    files = sorted(a.folder.rglob("*.py"))
    random.Random(1).shuffle(files)
    stop = time.monotonic() + a.seconds
    tally, mutants, python, blood, shown, done = {}, 0, 0.0, 0.0, 0, 0
    with ProcessPoolExecutor(4) as pool:
        for at in range(0, len(files), 64):
            if time.monotonic() > stop:
                break
            for verdict, path, count, times in pool.map(compare, [(a.binary, f) for f in files[at:at + 64]]):
                done += 1
                label = " ".join(verdict.split()[:3]) if verdict != "same" else "same"
                tally[label] = tally.get(label, 0) + 1
                if times:
                    mutants += count
                    python += times[0]
                    blood += times[1]
                elif shown < 25 and verdict not in ("both refuse", "unreadable"):
                    shown += 1
                    print(path, verdict)
    print(json.dumps(dict(files=len(files), compared=done, verdicts=tally, mutants=mutants,
                          python_build_s=round(python, 2), blood_total_s=round(blood, 2)), indent=2))


if __name__ == "__main__":
    main()
