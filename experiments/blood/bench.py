"""Time the Python scripts before and after their slow steps were fixed, and the Blood binary.

    python3 bench.py mutantqa

"Before" comes from the git history, so a shallow clone needs that commit. Every variant must give
the same report before its time counts. Times are the median of whole processes, startup included.
"""
import io
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]

# The last commit before the slow steps in skills/ were fixed.
BEFORE = "fa64ea6"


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
    new = ROOT / "skills"
    table = []
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        old = folder / "skills"
        archive = subprocess.run(["git", "-C", ROOT, "archive", BEFORE, "skills"], check=True, capture_output=True)
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(folder, filter="data")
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
        compare("create-mutants, minimize.py", create, "create-mutants", [new / "shrink-suite/scripts/minimize.py"])
        compare("create-mutants, mutate.py", create, "create-mutants", [new / create], 5, 3)
        compare("create-mutants, hunt.py", create, "create-mutants", [new / "kill-mutants/scripts/hunt.py"], 5, 1)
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
    print(f"{'milliseconds':44}{'before':>10}{'after':>10}{'Blood':>10}")
    for label, before, fixed, blood in table:
        print(f"{label:44}{before:10.1f}{'' if fixed is None else format(fixed, '.1f'):>10}{'not ported' if blood is None else format(blood, '.1f'):>10}")


if __name__ == "__main__":
    main()
