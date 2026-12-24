"""Measure learn.py without a model. Run from a folder with hard_tasks.py, repos/ and a venv with pytest.

Each project keeps only the existing tests that miss the bug, so the baseline for all three ideas is 0."""
import ast, contextlib, io, json, random, subprocess, sys, tempfile, warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path[:0] = [str(Path.cwd()), str(Path(__file__).resolve().parent)]
import hard_tasks, learn, probe_diff
LEARN = Path(__file__).resolve().parent / "learn.py"
warnings.simplefilter("ignore")

def quix():
    root = Path("repos/QuixBugs")
    for cases in sorted((root / "json_testcases").glob("*.json")):
        name = cases.stem
        fixed, buggy = ((root / d / f"{name}.py").read_text() for d in ("correct_python_programs", "python_programs"))
        seeds = [json.loads(x)[0] for x in cases.read_text().splitlines() if x.strip()]
        yield dict(id=f"quixbugs:{name}", entry_fn=name, target_ast=name, fixed_src=fixed, buggy_src=buggy,
                   seeds=[s if isinstance(s, list) else [s] for s in seeds])

def job(args):
    t, seed = args
    warnings.simplefilter("ignore")
    row = dict(id=t["id"], seed=seed)
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        d = Path(tmp)
        for name, key in (("fixed", "fixed_src"), ("buggy", "buggy_src")):
            (d / name).mkdir(); (d / name / "subject.py").write_text(t[key])
        fixed, buggy = (learn.load(d / k / "subject.py", t["entry_fn"]) for k in ("fixed", "buggy"))
        agree = [s for s in json.loads(json.dumps(t["seeds"])) if learn.outcome(fixed, s)[:2] == learn.outcome(buggy, s)[:2]
                 and learn.outcome(fixed, s)[0] != "does not finish"]
        row["tests"] = len(agree)
        if not agree: return row
        def test(i, s):
            kind, detail = learn.outcome(fixed, s)[:2]
            call = f"subject.{t['entry_fn']}(*{s!r})"
            if kind == "raises": return f"def test_{i}():\n    try: {call}\n    except Exception as e: assert type(e).__name__ == {detail!r}\n    else: assert False\n"
            return f"def test_{i}():\n    value = {call}\n    value = list(value) if hasattr(value, '__next__') else value\n    assert repr(value)[:300] == {detail!r}\n"
        suite = "import subject\n" + "\n".join(test(i, s) for i, s in enumerate(agree))
        for k in ("fixed", "buggy"): (d / k / "test_subject.py").write_text(suite)
        def run(mode, where, *extra):
            r = subprocess.run([sys.executable, "-W", "ignore", LEARN, mode, "subject.py", "--function", t["entry_fn"], "--tests",
                                "test_subject.py", "--seed", str(seed), "--jobs", "1", *extra], cwd=d / where, capture_output=True, text=True)
            try: return json.loads(r.stdout)
            except ValueError: return dict(error=(r.stdout + r.stderr)[-300:])
        row["changes"] = run("changes", "buggy", "--before", "../fixed/subject.py")
        (d / "same").mkdir(); (d / "same/subject.py").write_text(ast.unparse(ast.parse(t["fixed_src"])))
        (d / "same/test_subject.py").write_text(suite)
        row["false_alarm"] = run("changes", "same", "--before", "../fixed/subject.py").get("status") != "NO_CHANGE_FOUND"
        row["questions"] = q = run("questions", "buggy")
        row["question_hits"] = [learn.outcome(fixed, x["input"])[:2] != learn.outcome(buggy, x["input"])[:2] for x in q.get("questions", [])]
        row["complete"] = run("complete", "fixed", "--mutate", t["target_ast"])
        extra = d / "fixed/test_subject_extra.py"
        if extra.exists():
            (d / "buggy/test_subject_extra.py").write_text(extra.read_text())
            code = lambda k: subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_subject_extra.py"], cwd=d / k, capture_output=True, timeout=60).returncode
            try: row["extra_ok"], row["extra_catches"] = code("fixed") == 0, code("buggy") == 1
            except subprocess.TimeoutExpired: row["extra_ok"], row["extra_catches"] = True, True
    return row

if __name__ == "__main__":
    which, reps = sys.argv[1], int(sys.argv[2])
    tasks = list(quix()) if which == "quix" else [dict(t, seeds=probe_diff.seeds(t)) for t in hard_tasks.load_tasks()]
    if len(sys.argv) > 3: tasks = [t for t in tasks if any(x in t["id"] for x in sys.argv[3].split(","))]
    with ProcessPoolExecutor(4) as pool: rows = list(pool.map(job, [(t, s) for s in range(1, reps + 1) for t in tasks]))
    Path(f"learn-{which}.json").write_text(json.dumps(rows, indent=1))
    ok = [r for r in rows if r["tests"]]
    for r in ok:
        c, q, x = r["changes"], r["questions"], r["complete"]
        top = (c.get("differences") or [{}])[0]
        print(r["id"][:34], r["tests"], "| CH", c.get("status", c.get("error")), str(top.get("input"))[:60], "->", str(top.get("before"))[:25], "/", str(top.get("after"))[:25],
              "| Q", r["question_hits"], q.get("error", ""), "| CO", x.get("missed_before"), x.get("caught_now"), x.get("new_tests"), r.get("extra_ok"), r.get("extra_catches"), x.get("error", ""))
    n = len(ok)
    print("false alarms on a rewritten but equal version:", sum(r["false_alarm"] for r in ok), "of", n)
    for name, hit in (("changes", lambda r: r["changes"].get("status") == "CHANGED"), ("questions", lambda r: any(r["question_hits"])),
                      ("complete", lambda r: bool(r.get("extra_catches") and r.get("extra_ok")))):
        ids = {r["id"] for r in ok}
        print(name, "bugs in every seed:", sum(all(hit(r) for r in ok if r["id"] == i) for i in ids), "of", len(ids))
    x = [r["complete"] for r in ok]
    print("mutants missed by the tests", sum(c.get("missed_before") or 0 for c in x), "caught by the extra tests", sum(c.get("caught_now") or 0 for c in x))
    print("tests added, median of files written", sorted(c["new_tests"] for c in x if c.get("file"))[sum(bool(c.get("file")) for c in x) // 2])
    print("usable", n, "of", len(rows), "| changes", sum(r["changes"].get("status") == "CHANGED" for r in ok),
          "| questions top3", sum(any(r["question_hits"]) for r in ok), "| complete", sum(bool(r.get("extra_catches") and r.get("extra_ok")) for r in ok))
