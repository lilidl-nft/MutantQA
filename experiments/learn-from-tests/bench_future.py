"""Do tests strengthened with MutantQA catch more future bugs? Usage: bench_future.py bugs | run | summary

Run from the benchmark folder. bugs: another agent writes realistic bugs. run: one agent writes tests on the correct code;
then two agents start from that same suite and strengthen it, one of them with MutantQA. Tests are graded on bugs nobody saw."""
import json, os, random, re, signal, subprocess, sys, tempfile, threading, time, warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT, HERE = Path.cwd(), Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(HERE)]
import bench_omp as b, exp5_agentic_deepseek as e, hard_tasks, learn
from bench_changes import bare
warnings.simplefilter("ignore")
DATA, LOGS, LOCK = ROOT / "future", ROOT / "logs-future", threading.Lock()
MAX_TURNS, MAX_WALL_S, WORKERS, STOP_AT_USD = 10, 300, 4, 0.85
PICK = ("#1:", "#3:", "#5:", "#11:", "#13:", "#15:", "#17:", "#20:", "#27:", "#29:", "#43:", "tornado#9:")
RULES = "Work only inside the current directory and do not edit subject.py. Stop as soon as you are done.\n"
BUGS = """`subject.py` holds correct code. Imagine the mistakes developers could make in future edits of `{fn}` and of the code it uses.
Write `bugs.json`: a JSON list of 14 different bugs, each {"find": "<exact text from subject.py that appears exactly once>", "replace": "<the text with the bug>", "input": [<positional arguments of {fn}>], "why": "<one sentence>"}.
Each bug is one realistic, subtle slip that a code review could overlook and that plain everyday inputs do not reveal. Vary the kind of mistake and the place.
`input` must give a different result, or a different exception, before and after the bug. Check that with a short Python script using `{py}`.
"""
WRITE = """Write pytest tests in `test_subject.py` for `{fn}` in `subject.py`. The code is correct. The tests must protect it: they should fail if a future edit introduces a bug.
Import it with `import subject` and call it as `subject.{fn}(...)`. Cover boundary conditions and edge cases. Verify that all tests pass with `{py} -m pytest -q test_subject.py`.
"""
MORE = """`test_subject.py` holds a colleague's pytest tests for `{fn}` in `subject.py`. The code is correct. Strengthen the tests so that they catch more of the bugs a future edit could introduce.
Keep the existing tests and add new ones to `test_subject.py`. Think about what is still untested. Verify that all tests pass with `{py} -m pytest -q`.
"""
TOOL = """Start with this command. It makes small changes to the code, sees which ones the current tests miss, and writes ready-made tests for them to `test_subject_extra.py`, which counts as part of the suite:
`{py} -W ignore {here}/learn.py complete subject.py --function {fn} --tests test_subject.py --out test_subject_extra.py`
`still_missed` in its output lists changes that no test catches yet; some are harmless. Use it as a hint of what to test next in `test_subject.py`.
"""

def programs():
    out = [t for t in hard_tasks.load_tasks() if any(p in t["id"] for p in PICK)]
    out += [t for t in e.load_tasks() if t["id"].split(":")[0] in ("httpie#5", "thefuck#9", "thefuck#10", "tqdm#9")]
    return [dict(id=re.sub(r"\W+", "-", t["id"]), fn=t["entry_fn"], source=bare(t["fixed_src"]), real=bare(t["buggy_src"])) for t in out]

def spent():
    path = DATA / "runs.jsonl"
    return sum(json.loads(x)["cost_usd"] for x in path.open()) if path.exists() else 0

def agent(name, prompt, w):
    """Run the agent in a folder and record its cost. Return how it stopped."""
    cmd = [b.OMP, "-p", prompt, f"--model={b.MODEL}", f"--cwd={w}", "--mode=json", "--max-time=6m", "--max-cost=0.05",
           "--no-session", "--no-skills", "--no-rules", "--no-context-files", "--no-extensions"]
    start, turns, tokens, cost, stop = time.perf_counter(), 0, 0, 0.0, "done"
    proc = subprocess.Popen(cmd, cwd=w, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    def kill():
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    late = threading.Event(); timer = threading.Timer(MAX_WALL_S, lambda: (late.set(), kill())); timer.start()
    with (LOGS / f"{name}.jsonl").open("w", encoding="utf-8") as sink:
        for line in proc.stdout:
            try: event = json.loads(line)
            except ValueError: sink.write(line); continue
            if not isinstance(event, dict): continue
            if event.get("type") in ("turn_end", "tool_execution_end", "error"): sink.write(line)
            if event.get("type") != "turn_end": continue
            message = event.get("message") or {}; usage = message.get("usage") or {}
            turns += 1; tokens += usage.get("totalTokens") or 0; cost += (usage.get("cost") or {}).get("total") or 0
            if message.get("stopReason") == "error": stop = "api_error"
            if turns >= MAX_TURNS and event.get("toolResults"): stop = "max_turns"; kill(); break
    rc = proc.wait(); timer.cancel(); kill()
    if late.is_set(): stop = "wall_timeout"
    elif stop == "done" and (rc or not turns): stop = "agent_error"
    row = dict(run=name, stop=stop, turns=turns, tokens=tokens, wall_s=round(time.perf_counter() - start, 1), cost_usd=round(cost, 6))
    with LOCK:
        with (DATA / "runs.jsonl").open("a") as f: f.write(json.dumps(row) + "\n")
        print(row, flush=True)
    return stop

def fill(prompt, t):
    for k, v in dict(fn=t["fn"], py=e.VENV_PY, here=str(HERE)).items(): prompt = prompt.replace("{" + k + "}", v)
    return prompt

def bugs(t):
    """Keep the bugs that apply cleanly and whose input really changes the result; add the historical one."""
    out = DATA / f"{t['id']}.bugs.json"
    if out.exists(): return
    raw = []
    with tempfile.TemporaryDirectory(prefix="future-") as tmp:
        w = Path(tmp); (w / "subject.py").write_text(t["source"], encoding="utf-8")
        if agent(f"{t['id']}.bugs", fill(BUGS, t) + RULES, w) in ("api_error", "agent_error"): return
        try: raw = json.loads((w / "bugs.json").read_text())
        except (OSError, ValueError): pass
    code = ("import json,sys,warnings; warnings.simplefilter('ignore'); sys.path.insert(0,sys.argv[1]); import learn; c=json.loads(sys.argv[2]); "
            "f=[learn.outcome(learn.load(p,sys.argv[3]),c,1)[:2] for p in ('a.py','b.py')]; sys.stderr.write('DIFF' if f[0]!=f[1] else 'SAME')")
    kept, seen = [], set()
    for x in raw if isinstance(raw, list) else []:
        try:
            if t["source"].count(x["find"]) != 1: continue
            text = t["source"].replace(x["find"], x["replace"])
            if text in seen: continue
            with tempfile.TemporaryDirectory() as tmp:
                w = Path(tmp); (w / "a.py").write_text(t["source"]); (w / "b.py").write_text(text)
                r = subprocess.run([e.VENV_PY, "-c", code, str(HERE), json.dumps(x["input"]), t["fn"]], cwd=w, capture_output=True, text=True, timeout=30)
            if r.stderr.endswith("DIFF"): seen.add(text); kept.append(dict(source=text, why=x.get("why"), find=x["find"], replace=x["replace"]))
        except (KeyError, TypeError, AttributeError, subprocess.TimeoutExpired): continue
    out.write_text(json.dumps(dict(proposed=len(raw), bugs=kept + [dict(source=t["real"], why="historical bug")]), indent=1))
    print(t["id"], len(raw), "proposed,", len(kept), "valid", flush=True)

def failing(source, suite):
    """Names of failing tests, or None if the suite cannot run."""
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp); (w / "subject.py").write_text(source, encoding="utf-8")
        for name, text in suite.items(): (w / name).write_text(text, encoding="utf-8")
        try: r = subprocess.run([e.VENV_PY, "-W", "ignore", "-m", "pytest", "-q", "--tb=no", "-rfE", "-p", "no:cacheprovider", *suite], cwd=w, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired: return {"timeout"}
    names = set(re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M))
    return names if r.returncode in (0, 1) else names | {"cannot run"}

def grade(t, suite, faults):
    """A bug is caught when a test that passes on the correct code fails on it."""
    if not suite: return dict(caught=[False] * len(faults), broken="no suite")
    healthy = failing(t["source"], suite)
    if "cannot run" in healthy or "timeout" in healthy: return dict(caught=[False] * len(faults), broken="cannot run")
    return dict(caught=[bool(failing(x["source"], suite) - healthy) for x in faults], broken=len(healthy))

def read(w):
    return {n: (w / n).read_text(encoding="utf-8", errors="replace") for n in ("test_subject.py", "test_subject_extra.py") if (w / n).is_file()}

def run(job):
    t, rep = job
    out = DATA / f"{t['id']}.{rep}.json"
    if out.exists() or not (DATA / f"{t['id']}.bugs.json").exists(): return
    if spent() > STOP_AT_USD: return print("BUDGET REACHED, skipped", t["id"], rep, flush=True)
    faults = json.loads((DATA / f"{t['id']}.bugs.json").read_text())["bugs"]
    suites, stops = {}, {}
    def session(arm, prompt, start):
        with tempfile.TemporaryDirectory(prefix="future-") as tmp:
            w = Path(tmp); (w / "subject.py").write_text(t["source"], encoding="utf-8")
            for name, text in start.items(): (w / name).write_text(text, encoding="utf-8")
            stops[arm] = agent(f"{t['id']}.{rep}.{arm}", fill(prompt, t) + RULES, w)
            suites[arm] = read(w)
    session("first", WRITE, {})
    if stops["first"] in ("api_error", "agent_error") or not suites["first"]: return print("no first suite", t["id"], rep, flush=True)
    session("pytest", MORE, suites["first"]); session("mutantqa", MORE + TOOL, suites["first"])
    if {"api_error", "agent_error"} & set(stops.values()): return print("provider error, repeat", t["id"], rep, flush=True)
    with tempfile.TemporaryDirectory() as tmp:  # the command alone, with no second agent
        w = Path(tmp); (w / "subject.py").write_text(t["source"], encoding="utf-8")
        for name, text in suites["first"].items(): (w / name).write_text(text, encoding="utf-8")
        r = subprocess.run([e.VENV_PY, "-W", "ignore", HERE / "learn.py", "complete", "subject.py", "--function", t["fn"], "--tests", "test_subject.py", "--out", "test_subject_extra.py"], cwd=w, capture_output=True, text=True)
        suites["command only"] = read(w)
    result = dict(task=t["id"], rep=rep, stops=stops, command=(r.stdout or r.stderr)[-4000:], arms={k: dict(grade(t, s, faults), lines=sum(len(x.splitlines()) for x in s.values())) for k, s in suites.items()}, suites=suites)
    out.write_text(json.dumps(result, indent=1))
    print(t["id"], rep, {k: f"{sum(v['caught'])}/{len(faults)}" for k, v in result["arms"].items()}, flush=True)

ARMS = ("first", "pytest", "command only", "mutantqa")
def summary():
    data = [json.loads(p.read_text()) for p in sorted(DATA.glob("*.json")) if not p.name.endswith(".bugs.json")]
    if not data: return
    runs = {r["run"]: r for r in map(json.loads, (DATA / "runs.jsonl").open())}
    print(f"\n{len(data)} suites over {len({d['task'] for d in data})} programs")
    print("suite | bugs caught | share | median lines | median turns | hit turn limit | tests failing on correct code | USD")
    for arm in ARMS:
        a = [d["arms"][arm] for d in data]; r = [runs[f"{d['task']}.{d['rep']}.{arm}"] for d in data if arm != "command only"]
        hit, total = sum(sum(x["caught"]) for x in a), sum(len(x["caught"]) for x in a)
        mid = lambda v: sorted(v)[len(v) // 2] if v else 0
        print(arm, "|", f"{hit}/{total}", "|", f"{hit / total:.1%}", "|", mid([x["lines"] for x in a]), "|", mid([x["turns"] for x in r]), "|", sum(x["stop"] == "max_turns" for x in r), "|", [x["broken"] for x in a if x["broken"]], "|", round(sum(x["cost_usd"] for x in r), 4))
    for d in data: print(d["task"], d["rep"], {k: f"{sum(d['arms'][k]['caught'])}/{len(d['arms'][k]['caught'])}" for k in ARMS}, d["stops"])
    share = {arm: {} for arm in ARMS}
    for d in data:
        for arm in ARMS: share[arm].setdefault(d["task"], []).append(sum(d["arms"][arm]["caught"]) / len(d["arms"][arm]["caught"]))
    rng, names = random.Random(1), sorted(share["first"])
    for x, y in (("mutantqa", "pytest"), ("command only", "first"), ("command only", "pytest")):
        gap = [sum(share[x][n]) / len(share[x][n]) - sum(share[y][n]) / len(share[y][n]) for n in names]
        means = sorted(sum(rng.choice(gap) for _ in gap) / len(gap) for _ in range(5000))
        print(f"{x} minus {y}: {sum(gap) / len(gap):+.1%} per program, 95% interval {means[125]:+.1%} to {means[4875]:+.1%}; better in {sum(g > 0 for g in gap)}, worse in {sum(g < 0 for g in gap)}")
    print("total USD", round(spent(), 4))

if __name__ == "__main__":
    DATA.mkdir(exist_ok=True); LOGS.mkdir(exist_ok=True)
    if sys.argv[1] == "summary": summary(); sys.exit()
    todo = programs(); print(len(todo), "programs")
    with ThreadPoolExecutor(WORKERS) as pool:
        if sys.argv[1] == "bugs": list(pool.map(bugs, todo))
        else: list(pool.map(run, [(t, rep) for rep in (0, 1) for t in todo]))
    if sys.argv[1] == "run": summary()
