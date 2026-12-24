"""Time the Python scripts, the same scripts with their slow step fixed, and the Blood binary.

    python3 bench.py mutantqa

The fixes go into a temporary copy; skills/ stays as it is. Every variant must give the same
report before its time counts. Times are the median of whole processes, startup included.
"""
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]

# mutate.py compiles the whole file once per mutant. Only the statement around it can break.
VALIDATE_OLD = '''    for m in mutants:
        try:
            compile(apply(source, m), str(a.subject), "exec", dont_inherit=True)
            m["valid"] = True
        except SyntaxError:
            m["valid"] = False
'''
VALIDATE_NEW = '''    text = Text(source)
    spans = sorted((text.span(n) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.stmt)),
                   key=lambda s: s[1] - s[0])
    for m in mutants:
        start, end = m["span"]
        low, high = next(s for s in spans if s[0] <= start and end <= s[1])
        line = source.rfind("\\n", 0, low) + 1
        part = source[low:start] + m["replacement"] + source[end:high]
        part = part[2:] if part.startswith("elif") else part
        indent = source[line:low]
        try:
            ast.parse("if 1:\\n" + indent + part if indent.isspace() else part)
            m["valid"] = True
        except SyntaxError:
            m["valid"] = False
'''
# Random("text") imports _sha2 late, so every worker looks changed after its first mutant.
WORKER_OLD = "    clean_modules = set(sys.modules)\n"
WORKER_NEW = '    random.Random("warm up")\n' + WORKER_OLD
# minimize.py joins sets of names. Integers used as bit sets do the same work, as in the Blood version.
BITS = [
    ("def greedy(", "def union(masks):\n    total = 0\n    for m in masks:\n        total |= m\n    return total\n\n\ndef greedy("),
    ("(len(kills[t] - covered), -", "((kills[t] & ~covered).bit_count(), -"),
    ("chosen, covered = [], set()", "chosen, covered = [], 0"),
    ("(len(kills[t]), order", "(kills[t].bit_count(), order"),
    ("set().union(*(kills[x] for x in rest)) >= target", "union(kills[x] for x in rest) == target"),
    ("covered = set().union(*(kills[t] for t in chosen))", "covered = union(kills[t] for t in chosen)"),
    ("max(len(kills[t] - covered) for", "max((kills[t] & ~covered).bit_count() for"),
    ("if len(kills[t] - covered) == gain", "if (kills[t] & ~covered).bit_count() == gain"),
    ("    baseline = greedy(tests, kills, target)\n", "    bit = {m: 1 << i for i, m in enumerate(sorted(target))}\n"
     "    masks, full = {t: sum(bit[m] for m in kills[t]) for t in tests}, (1 << len(bit)) - 1\n"
     "    baseline = greedy(tests, masks, full)\n"),
    ("keep = evolve(tests, kills, target,", "keep = evolve(tests, masks, full,"),
]


def patch(path, *changes):
    text = path.read_text(encoding="utf-8")
    for old, new in changes:
        assert text.count(old) == 1, f"{path.name} changed; update the patch: {old}"
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def measure(command, times):
    took = []
    for _ in range(times):
        start = time.perf_counter()
        proc = subprocess.run([str(c) for c in command], capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE=""))
        took.append(time.perf_counter() - start)
    return statistics.median(took) * 1000, proc.stdout


def write_matrix(path, tests, mutants):
    rng = random.Random(5)
    ids = [f"test_{i}" for i in range(tests)]
    rows = {}
    for i in range(mutants):
        kills = [t for t in ids if rng.random() < 0.08]
        rows[f"m{i:04}"] = dict(status="killed" if kills else "survived", kills=kills)
    path.write_text(json.dumps(dict(baseline_ok=True, tests=ids, rows=rows)))


def main():
    binary = Path(sys.argv[1]).resolve()
    old = ROOT / "skills"
    table = []
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        new = folder / "skills"
        shutil.copytree(old, new)
        patch(new / "create-mutants/scripts/mutate.py", (VALIDATE_OLD, VALIDATE_NEW))
        patch(new / "kill-mutants/scripts/hunt.py", (WORKER_OLD, WORKER_NEW))
        patch(new / "shrink-suite/scripts/minimize.py", *BITS)
        for tests, mutants in ((20, 50), (200, 1000)):
            write_matrix(folder / f"{tests}x{mutants}.json", tests, mutants)

        def compare(label, script, name, args, times=9, slow=None):
            before, a = measure([sys.executable, old / script, *args], slow or times)
            fixed, b = measure([sys.executable, new / script, *args], times) if not script.endswith("matrix.py") else (None, a)
            blood, c = measure([binary, name, *args], times)
            assert a == b == c, f"{label}: the reports differ"
            table.append((label, before, fixed, blood))

        create = "create-mutants/scripts/mutate.py"
        compare("create-mutants, shipping.py", create, "create-mutants", [ROOT / "examples/shipping.py"])
        compare("create-mutants, minimize.py", create, "create-mutants", [old / "shrink-suite/scripts/minimize.py"])
        compare("create-mutants, mutate.py", create, "create-mutants", [old / create], 5, 3)
        compare("create-mutants, hunt.py", create, "create-mutants", [old / "kill-mutants/scripts/hunt.py"], 5, 1)
        compare("matrix, 20 tests x 50 mutants", "kill-mutants/scripts/matrix.py", "matrix", [folder / "20x50.json"])
        compare("matrix, 200 x 1000", "kill-mutants/scripts/matrix.py", "matrix", [folder / "200x1000.json"], 3, 1)
        compare("shrink-suite, 20 x 50", "shrink-suite/scripts/minimize.py", "shrink-suite", [folder / "20x50.json"], 5)
        compare("shrink-suite, 200 x 1000, 2 generations", "shrink-suite/scripts/minimize.py", "shrink-suite",
                [folder / "200x1000.json", "--generations", "2"], 3, 1)
        hunt = [ROOT / "examples/kill_mutants.py", "--jobs"]
        for jobs in ("1", "4"):
            before, a = measure([sys.executable, old / "kill-mutants/scripts/hunt.py", *hunt, jobs], 5)
            fixed, b = measure([sys.executable, new / "kill-mutants/scripts/hunt.py", *hunt, jobs], 5)
            a, b = json.loads(a), json.loads(b)
            assert a["survivors_after"] == b["survivors_after"] and a["generated_tests"] == b["generated_tests"]
            table.append((f"kill-mutants hunt, shipping, {jobs} jobs", before, fixed, None))
    print(f"{'milliseconds':44}{'Python':>10}{'fixed':>10}{'Blood':>10}")
    for label, before, fixed, blood in table:
        print(f"{label:44}{before:10.1f}{'' if fixed is None else format(fixed, '.1f'):>10}{'not ported' if blood is None else format(blood, '.1f'):>10}")


if __name__ == "__main__":
    main()
