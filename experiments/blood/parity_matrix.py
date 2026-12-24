"""Compare `matrix` and `shrink-suite` with the Python scripts on random kill matrices.

    python3 parity_matrix.py mutantqa [--seconds 50]

Reports must match byte for byte and exit codes must match. Error messages may differ in wording.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

SKILLS = Path(__file__).resolve().parents[2] / "skills"
sys.path[:0] = [str(SKILLS / "kill-mutants/scripts"), str(SKILLS / "shrink-suite/scripts")]
import matrix  # noqa: E402
import minimize  # noqa: E402


def random_matrix(rng):
    tests = [rng.choice(["t", "test ", "ñ", "日本", 'q"\\'] ) + str(i) for i in range(rng.choice([1, 2, 5, 20, 70]))]
    rng.shuffle(tests)
    density = rng.choice([0.02, 0.1, 0.3, 0.7])
    rows = {}
    for i in range(rng.choice([1, 3, 20, 70, 150])):
        kills = [t for t in tests if rng.random() < density]
        rng.shuffle(kills)
        rows[f"{rng.choice(['M', 'm', 'é', '😀'])}{i}"] = dict(status="killed" if kills else "survived", kills=kills)
    names = list(rows)
    if rng.random() < 0.3:
        rows[rng.choice(names)] = dict(status="equivalent", evidence="proof", n=[1, 2.5, 1e30, None, True, {}, []])
    if rng.random() < 0.15:
        rows[rng.choice(names)] = dict(status=rng.choice(["timeout", "equivalent", "error"]))
    data = dict(baseline_ok=True, tests=tests, rows=rows)
    broken = rng.random()
    if broken < 0.02:
        data["baseline_ok"] = rng.choice([False, 1, "true"])
    elif broken < 0.04:
        tests.append(rng.choice([tests[0], " ", 3]))
    elif broken < 0.06:
        rows["bad"] = rng.choice([{}, [], dict(status="killed", kills=[]), dict(status="survived", kills=[tests[0]]),
                                  dict(status="killed", kills=["nobody"]), dict(status="killed", kills=tests[:1] * 2)])
    elif broken < 0.07:
        data["rows"] = rng.choice([{}, [], None])
    elif broken < 0.10:
        data["baseline"] = data.pop("tests")
    if rng.random() < 0.2:
        data = dict(before=dict(baseline_ok=True, tests=["x"], rows={"y": dict(status="killed", kills=["x"])}), after=data)
    text = json.dumps(data, ensure_ascii=rng.random() < 0.5)
    if broken > 0.99:
        text = rng.choice([text[:-1], "", '{"a": 1, "a": 2}', "[]", "NaN"])
    return text


def python(module, args):
    out = io.StringIO()
    argv, sys.argv = sys.argv, ["x", *args]
    try:
        with contextlib.redirect_stdout(out):
            code = module.main()
    except SystemExit as exc:
        code = exc.code
    finally:
        sys.argv = argv
    return code, out.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("binary", type=lambda b: str(Path(b).resolve()))
    p.add_argument("--seconds", type=float, default=50)
    a = p.parse_args()
    rng, tally, different = random.Random(7), {}, 0
    stop = time.monotonic() + a.seconds
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "matrix.json"
        while time.monotonic() < stop and different < 5:
            path.write_text(random_matrix(rng), encoding="utf-8")
            jobs = [("matrix", matrix, ["--budget", str(rng.choice([0, 1, 7, 50]))]),
                    ("shrink-suite", minimize, ["--seed", str(rng.choice([42, 0, -3, 2**40 + 5, rng.randrange(10**6)])),
                                                "--population", str(rng.choice([1, 2, 3, 12, 30])),
                                                "--generations", str(rng.choice([-1, 0, 1, 8]))])]
            for name, module, options in jobs:
                code, expected = python(module, [str(path), *options])
                got = subprocess.run([a.binary, name, str(path), *options], capture_output=True, text=True,
                                     encoding="utf-8")
                same = got.returncode == code and (got.stdout == expected or code == 3)
                key = f"{name} exit {code} {'same' if same else 'DIFFERS'}"
                tally[key] = tally.get(key, 0) + 1
                if not same:
                    different += 1
                    keep = Path(f"{tempfile.gettempdir()}/parity-{different}.json")
                    keep.write_bytes(path.read_bytes())
                    print(name, options, keep, "python", code, expected[:300], "blood", got.returncode,
                          got.stdout[:300], got.stderr[:300])
    print(json.dumps(tally, indent=2, sort_keys=True))
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
