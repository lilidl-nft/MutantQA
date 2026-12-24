"""Harder-bug benchmark. Usage: bench_hard.py screen | final | summary
screen: pytest alone, 2 runs per candidate. final: only bugs with a screen miss, with 3 fresh runs for both arms."""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import bench_omp as b, exp5_agentic_deepseek as e, hard_tasks
HERE = Path(__file__).resolve().parent
S = HERE / "mq_starter/skills/kill-mutants/scripts"
b.ARMS.clear()
b.ARMS.update({
    "pytest": e.ARM_INSTRUCTIONS["Agent_pytest"],
    "MutantQA_starter": f"""\
Tool policy: Use `{e.VENV_PY} -m pytest -q test_subject.py` and MutantQA.
Workflow:
1. Draft an adapter: `{e.VENV_PY} -B {S}/start_adapter.py subject.py --function <entry_fn> --out adapter.py`
   Its JSON output holds the whole adapter and review notes. Edit `generate` in adapter.py so its inputs respect and cover the function's contract, including realistic inputs for each branch.
2. Run: `{e.VENV_PY} -B {S}/hunt.py adapter.py --function <target_ast> --search genetic --budget 300 --seed 42 --timeout 2 --out report.json --emit-pytest test_generated.py > /dev/null`
   It writes the discovered killing cases to `test_generated.py` as ready-to-run pytest tests. `report.json` lists survivors.
3. Write `test_subject.py` with thorough tests of your own for boundary conditions, edge cases and remaining survivors, and append the content of test_generated.py to it. Verify `{e.VENV_PY} -m pytest -q test_subject.py` passes cleanly at the end.
"""})
BUDGET_USD = 1.5

def rows(path):
    return [json.loads(x) for x in path.open()] if path.exists() else []

def go(phase, tasks, arms, reps):
    b.OUT = HERE / f"results-hard-{phase}.jsonl"; b.LOGS = HERE / f"logs-hard-{phase}"; b.LOGS.mkdir(exist_ok=True)
    done = {(r["task"], r["arm"], r["rep"]) for r in rows(b.OUT)}
    jobs = [(t, a, r) for r in range(reps) for t in tasks for a in arms if (t["id"], a, r) not in done]
    def run(job):
        spent = sum(r["cost_usd"] for p in ("screen", "final") for r in rows(HERE / f"results-hard-{p}.jsonl"))
        if spent > BUDGET_USD: return print("BUDGET REACHED, skipped", job[0]["id"], job[1:], flush=True)
        b.trial(*job)
    with ThreadPoolExecutor(b.WORKERS) as pool: list(pool.map(run, jobs))
    b.summary()

if __name__ == "__main__":
    tasks = hard_tasks.load_tasks()
    screen = rows(HERE / "results-hard-screen.jsonl")
    if sys.argv[1] == "screen": go("screen", tasks, ["pytest"], 2)
    elif sys.argv[1] == "final":
        hard = {r["task"] for r in screen if not r["hit"]}
        print(len(hard), "hard bugs:", sorted(hard))
        go("final", [t for t in tasks if t["id"] in hard], list(b.ARMS), 3)
