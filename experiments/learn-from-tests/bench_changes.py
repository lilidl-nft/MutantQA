"""Does an agent notice that a "harmless" refactor changed behavior? Usage: bench_changes.py run | summary | check

Run from the benchmark folder (hard_tasks.py, bench_omp.py, exp5_agentic_deepseek.py, repos/, venv/).
check needs no model: it confirms every task is well formed and runs the tool alone on it."""
import ast, contextlib, io, json, os, random, signal, subprocess, sys, tempfile, threading, time, warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT, HERE = Path.cwd(), Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(HERE)]
import bench_omp as b, exp5_agentic_deepseek as e, evaluate, hard_tasks, learn, probe_diff
warnings.simplefilter("ignore")
OUT, LOGS, LOCK = ROOT / "results-changes.jsonl", ROOT / "logs-changes", threading.Lock()
MAX_TURNS, MAX_WALL_S, WORKERS, STOP_AT_USD = 10, 300, 4, 0.85
TASK = """You review a change made by a colleague. The current directory has:
- `before.py`: the code before the change
- `subject.py`: the code after the change
- `test_subject.py`: the project's existing tests, which pass on both versions
The change was meant to be a refactor of the file with NO change in the behavior of `{fn}`.
Decide whether `{fn}` behaves differently after the change for some plausible input. Rewritten code that behaves the same is not a problem.
Finish by writing `verdict.json` with exactly one of:
{{"changed": true, "input": [<positional arguments of {fn}>], "why": "<one sentence>"}}   where before.{fn}(*input) and subject.{fn}(*input) differ
{{"changed": false, "input": null, "why": "<one sentence>"}}
Do not edit before.py, subject.py or test_subject.py. Work only inside the current directory. Stop as soon as verdict.json is written.
"""
ARMS = {
    "pytest": f"Tools: your own reading, plain Python and pytest, run with `{e.VENV_PY}`. Do not use MutantQA, hypothesis or other testing tools.\n",
    "changes": f"""Tools: your own reading, plain Python and pytest, run with `{e.VENV_PY}`, and this command, which runs both versions on variations of the tested inputs and prints the differences as JSON:
`{e.VENV_PY} -W ignore {HERE}/learn.py changes subject.py --function {{fn}} --tests test_subject.py --before before.py`
Run it first. NO_CHANGE_FOUND is not proof that nothing changed.
""",
}

class Tidy(ast.NodeTransformer):
    """The refactor: rename one-letter and short locals; ast.unparse then drops comments and reformats every line."""
    def visit_FunctionDef(self, node):
        args = {a.arg for x in ast.walk(node) if isinstance(x, ast.arguments) for a in x.args + x.posonlyargs + x.kwonlyargs}
        outer = {n for x in ast.walk(node) if isinstance(x, (ast.Global, ast.Nonlocal)) for n in x.names}
        inner = {x.name for x in ast.walk(node) if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and x is not node}
        local = {x.id for x in ast.walk(node) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)} - args - outer - inner
        for x in ast.walk(node):
            if isinstance(x, ast.Name) and x.id in local: x.id = x.id + "_value"
        return node

def tidy(source):
    return ast.unparse(Tidy().visit(ast.parse(source))) + "\n"

def bare(source):
    """Drop loose top-level strings: QuixBugs puts notes there that differ between the correct and the faulty file."""
    lines = source.splitlines()
    for node in ast.parse(source).body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            for i in range(node.lineno - 1, node.end_lineno): lines[i] = ""
    return "\n".join(lines).strip() + "\n"

def tasks():
    """24 bugs drawn at random, half from each source, and 8 harmless refactors of the same programs."""
    rng, out = random.Random(20261224), []
    groups = [[dict(t, seeds=probe_diff.seeds(t)) for t in hard_tasks.load_tasks()], list(evaluate.quix())]
    for group in groups:
        usable = []
        for t in group:
            t = dict(t, fixed_src=bare(t["fixed_src"]), buggy_src=bare(t["buggy_src"]))
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
                made = {}
                for k, src in (("before", t["fixed_src"]), ("bug", tidy(t["buggy_src"])), ("same", tidy(t["fixed_src"]))):
                    p = Path(d) / f"{k}.py"; p.write_text(src); made[k] = (src, learn.load(p, t["entry_fn"]))
                seen = lambda k, s: learn.outcome(made[k][1], s)[:2]
                seeds = [s for s in json.loads(json.dumps(t["seeds"])) if seen("before", s) == seen("bug", s) == seen("same", s) and seen("before", s)[0] == "returns"]
                if not seeds: continue
                tests = f"import subject\n\n" + "\n".join(
                    f"def test_{i}():\n    value = subject.{t['entry_fn']}(*{s!r})\n    value = list(value) if hasattr(value, '__next__') else value\n    assert repr(value)[:300] == {seen('before', s)[1]!r}\n"
                    for i, s in enumerate(seeds))
                usable.append(dict(id=t["id"], fn=t["entry_fn"], before=t["fixed_src"], tests=tests, bug=made["bug"][0], same=made["same"][0]))
        rng.shuffle(usable)
        out += [dict(id=t["id"], fn=t["fn"], before=t["before"], after=t["bug"], tests=t["tests"], changed=True) for t in usable[:12]]
        out += [dict(id=t["id"] + "=", fn=t["fn"], before=t["before"], after=t["same"], tests=t["tests"], changed=False) for t in usable[12:16] or usable[:4]]
    rng.shuffle(out)
    return out

def grade(task, folder):
    """right needs a correct verdict and, for a real change, an input that shows it."""
    try: verdict = json.loads((folder / "verdict.json").read_text())
    except (OSError, ValueError): return dict(status="no_verdict", right=False)
    says = verdict.get("changed") if isinstance(verdict, dict) else None
    if not task["changed"]: return dict(status="ok" if says is False else "false_alarm", right=says is False, verdict=verdict)
    if says is not True: return dict(status="missed", right=False, verdict=verdict)
    code = ("import json,sys,warnings; warnings.simplefilter('ignore'); sys.path.insert(0,sys.argv[1]); import learn; c=json.loads(sys.argv[2]); "
            "f=[learn.outcome(learn.load(p, sys.argv[3]), c, 1)[:2] for p in ('b_.py','a_.py')]; sys.stderr.write('DIFF' if f[0]!=f[1] else 'SAME')")
    (folder / "b_.py").write_text(task["before"]); (folder / "a_.py").write_text(task["after"])
    try: r = subprocess.run([e.VENV_PY, "-c", code, str(HERE), json.dumps(verdict.get("input")), task["fn"]], cwd=folder, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired: return dict(status="bad_input", right=False, verdict=verdict)
    good = r.stderr.endswith("DIFF")
    return dict(status="ok" if good else "bad_input", right=good, verdict=verdict)

def fill(task, w):
    for name, key in (("before.py", "before"), ("subject.py", "after"), ("test_subject.py", "tests")): (w / name).write_text(task[key], encoding="utf-8")

def trial(task, arm):
    log = LOGS / (f"{task['id']}-{arm}.jsonl".replace("#", "_").replace(":", "_"))
    with tempfile.TemporaryDirectory(prefix="review-") as tmp:
        w = Path(tmp); fill(task, w)
        cmd = [b.OMP, "-p", (TASK + ARMS[arm]).replace("{{", "{").replace("}}", "}").replace("{fn}", task["fn"]), f"--model={b.MODEL}", f"--cwd={w}", "--mode=json",
               "--max-time=6m", "--max-cost=0.05", "--no-session", "--no-skills", "--no-rules", "--no-context-files", "--no-extensions"]
        start, turns, tokens, cost, stop = time.perf_counter(), 0, 0, 0.0, "done"
        proc = subprocess.Popen(cmd, cwd=w, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        def kill():
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        late = threading.Event(); timer = threading.Timer(MAX_WALL_S, lambda: (late.set(), kill())); timer.start()
        with log.open("w", encoding="utf-8") as sink:
            for line in proc.stdout:
                try: event = json.loads(line)
                except ValueError: sink.write(line); continue
                if not isinstance(event, dict): continue
                if event.get("type") in ("turn_end", "message_end", "tool_execution_end", "error"): sink.write(line)
                if event.get("type") != "turn_end": continue
                message = event.get("message") or {}; usage = message.get("usage") or {}
                turns += 1; tokens += usage.get("totalTokens") or 0; cost += (usage.get("cost") or {}).get("total") or 0
                if message.get("stopReason") == "error": stop = "api_error"
                if turns >= MAX_TURNS and event.get("toolResults"): stop = "max_turns"; kill(); break
        rc = proc.wait(); timer.cancel(); kill()
        if late.is_set(): stop = "wall_timeout"
        elif stop == "done" and (rc or not turns): stop = "agent_error"
        wall = round(time.perf_counter() - start, 1)
        text = log.read_text(encoding="utf-8")
        row = dict(task=task["id"], arm=arm, changed=task["changed"], stop=stop, turns=turns, wall_s=wall, tokens=tokens, cost_usd=round(cost, 6),
                   used_tool="learn.py" in text, possible_leak=any(x in text for x in ("mutantqa-bench/repos", "bug.info", "QuixBugs", "BugsInPy")), **grade(task, w))
    with LOCK:
        with (OUT if stop not in ("api_error", "agent_error") else ROOT / "discarded-changes.jsonl").open("a") as f: f.write(json.dumps(row) + "\n")
        print({k: row[k] for k in ("task", "arm", "status", "stop", "turns", "wall_s", "cost_usd")}, flush=True)

def rows(path):
    return [json.loads(x) for x in path.open()] if path.exists() else []

def summary():
    data = rows(OUT); both = {r["task"] for r in data if r["arm"] == "pytest"} & {r["task"] for r in data if r["arm"] == "changes"}
    print(f"\n{len(both)} tasks finished by both agents")
    print("arm | real changes shown | harmless refactors cleared | false alarms | median turns | median seconds | no verdict | USD")
    for arm in ARMS:
        r = [x for x in data if x["arm"] == arm and x["task"] in both]
        if not r: continue
        real, same = [x for x in r if x["changed"]], [x for x in r if not x["changed"]]
        mid = lambda k: sorted(x[k] for x in r)[len(r) // 2]
        print(arm, "|", f"{sum(x['right'] for x in real)}/{len(real)}", "|", f"{sum(x['right'] for x in same)}/{len(same)}", "|", sum(x["status"] == "false_alarm" for x in same),
              "|", mid("turns"), "|", mid("wall_s"), "|", sum(x["status"] == "no_verdict" for x in r), "|", round(sum(x["cost_usd"] for x in r), 4))
    for t in sorted(both): print(t, {x["arm"]: (x["status"], x["turns"]) for x in data if x["task"] == t})
    print("total USD", round(sum(x["cost_usd"] for p in (OUT, ROOT / "discarded-changes.jsonl") for x in rows(p)), 4))

def check(task):
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp); fill(task, w)
        r = subprocess.run([e.VENV_PY, "-W", "ignore", HERE / "learn.py", "changes", "subject.py", "--function", task["fn"], "--tests", "test_subject.py", "--before", "before.py"], cwd=w, capture_output=True, text=True)
        try: out = json.loads(r.stdout)
        except ValueError: return task["id"], "ERROR", (r.stdout + r.stderr)[-300:]
        top = (out.get("differences") or [{}])[0]
        (w / "verdict.json").write_text(json.dumps(dict(changed=bool(top), input=top.get("input"))))
        return task["id"], out["status"], grade(task, w)["status"], len(out.get("differences", []))

if __name__ == "__main__":
    if sys.argv[1] == "summary": summary(); sys.exit()
    todo = tasks()
    print(len(todo), "tasks,", sum(t["changed"] for t in todo), "with a real change")
    if sys.argv[1] == "check":
        with ThreadPoolExecutor(4) as pool: [print(*x) for x in pool.map(check, todo)]
        sys.exit()
    LOGS.mkdir(exist_ok=True)
    def both_arms(task):
        """Both agents get a task or neither does, so a budget stop does not favor one."""
        spent = sum(r["cost_usd"] for p in (OUT, ROOT / "discarded-changes.jsonl") for r in rows(p))
        if spent > STOP_AT_USD: return print("BUDGET REACHED, skipped", task["id"], flush=True)
        done = {(r["task"], r["arm"]) for r in rows(OUT)}
        for arm in ARMS:
            if (task["id"], arm) not in done: trial(task, arm)
    with ThreadPoolExecutor(WORKERS) as pool: list(pool.map(both_arms, todo))
    summary()
