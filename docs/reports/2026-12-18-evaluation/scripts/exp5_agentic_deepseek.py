"""Track 5: Controlled Live Agentic Evaluation with DeepSeek Reasoner.

Compares the exact same minimal coding-agent harness (model="deepseek-reasoner",
identical tools [read_file, write_file, run_bash], identical 10-turn / 120s budget,
identical base prompt) across 4 arms:
  1. Agent_pytest      : pytest only
  2. Agent_Hypothesis  : pytest + Hypothesis 6.177.1
  3. Agent_mutmut      : pytest + mutmut 3.10.0
  4. Agent_MutantQA    : pytest + MutantQA 0473a80 (--no-witness-sharing --operators all)

Anti-leakage rules:
  - Fresh isolated directory containing ONLY fixed `subject.py` (no git, no patch,
    no buggy revision, no upstream tests).
  - Double-replay pytest grading in fresh subprocesses on fixed and buggy revisions.
  - Line & branch coverage measured via coverage.py.
  - Full token, reasoning-token, cache-hit, tool-call, wall-time, and USD cost accounting.
"""

import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO = Path("/home/antigravity/lilidl-nft/MutantQA")
OUT_DIR = EVAL_DIR / "results"
VENV_BIN = EVAL_DIR / "venv/bin"
VENV_PY = str(VENV_BIN / "python")
HUNT_PY = str(REPO / "skills/kill-mutants/scripts/hunt.py")

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-reasoner"
MAX_TURNS = 10
MAX_WALL_S = 120.0
BASH_TIMEOUT_S = 45

# DeepSeek official API pricing (USD per 1M tokens)
PRICE_INPUT_MISS = 0.28 / 1_000_000
PRICE_INPUT_HIT = 0.028 / 1_000_000
PRICE_OUTPUT = 0.42 / 1_000_000

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file inside the current workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Relative path to file"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write or overwrite a text file inside the current workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path to file"},
                    "content": {"type": "string", "description": "Full file content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_bash",
            "description": "Execute a shell command inside the workspace directory and return exit code, stdout, and stderr.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "Shell command to run"}},
                "required": ["command"],
            },
        },
    },
]

BASE_SYSTEM = textwrap.dedent("""\
You are a software testing engineer tasked with writing high-quality, thorough,
repeatable pytest regression tests for `subject.py` in the current workspace.

Rules:
1. Read `subject.py` carefully first. Do NOT modify `subject.py`.
2. Write your final test suite in `test_subject.py` testing the target function `entry` (or the specified target callable) in `subject.py`.
3. Every test in `test_subject.py` must be deterministic, self-contained, test valid inputs respecting the function's contract, and PASS cleanly when running `pytest -q test_subject.py`.
4. Focus on real edge cases, boundary conditions, parsing corner cases, and subtle logic faults.
5. Finish as soon as `test_subject.py` is complete and verified passing with `pytest -q test_subject.py`.
""")

ARM_INSTRUCTIONS = {
    "Agent_pytest": textwrap.dedent(f"""\
Tool policy: Use ONLY `{VENV_PY} -m pytest -q test_subject.py` to execute and verify your tests.
Do NOT use hypothesis, mutmut, cosmic-ray, or MutantQA.
Write clean, thorough pytest tests in `test_subject.py` covering boundary conditions and edge cases, then verify they pass with pytest.
"""),
    "Agent_Hypothesis": textwrap.dedent(f"""\
Tool policy: Use `{VENV_PY} -m pytest -q test_subject.py` together with `hypothesis` (installed in `{VENV_PY}`).
Write thorough tests in `test_subject.py` using Hypothesis strategies (`@given(...)` with `@settings(max_examples=100, derandomize=True, database=None)`) to check general properties/invariants AND concrete boundary regression assertions discovered from `subject.py`.
Ensure `pytest -q test_subject.py` passes deterministically.
"""),
    "Agent_mutmut": textwrap.dedent(f"""\
Tool policy: Use `{VENV_PY} -m pytest -q test_subject.py` and `{VENV_BIN}/mutmut`.
Workflow:
1. Write initial tests in `test_subject.py` and verify they pass.
2. Create a minimal `pyproject.toml` with:
   [tool.mutmut]
   paths_to_mutate = ["subject.py"]
   tests_dir = ["."]
   max_children = 1
3. Run `{VENV_BIN}/mutmut run` and `{VENV_BIN}/mutmut results --all true` (and `mutmut show <id>` if needed) to inspect surviving mutants.
4. Strengthen `test_subject.py` to kill surviving non-equivalent mutants, and verify `{VENV_PY} -m pytest -q test_subject.py` passes cleanly at the end.
"""),
    "Agent_MutantQA": textwrap.dedent(f"""\
Tool policy: Use `{VENV_PY} -m pytest -q test_subject.py` and MutantQA (`{VENV_PY} -B {HUNT_PY}`).
Workflow:
1. Write a MutantQA adapter `adapter.py` with:
   - `SUBJECT = "subject.py"`
   - `FUNCTION = "<entry_fn>"` (the callable to test)
   - `TESTS = {{}}`
   - `generate(rng)`: returns a list of valid positional arguments for `FUNCTION`
   - `mutate(case, rng)`: returns a LOCAL neighboring valid input (small step/edit from `case`, NOT pure resampling)
2. Run: `{VENV_PY} -B {HUNT_PY} adapter.py --function <target_ast> --no-witness-sharing --operators all --search genetic --budget 300 --seed 42 --timeout 2`
   (You may also inspect the JSON `generated_tests` and `results` for survivors.)
3. Convert the discovered killing cases (plus any boundary cases for remaining survivors) into clean, standalone pytest assertions in `test_subject.py`, and verify `{VENV_PY} -m pytest -q test_subject.py` passes cleanly at the end.
"""),
}


def load_tasks() -> list[dict]:
    """Load 6 diverse real tasks (4 unseen held-out BugsInPy + tqdm #9 + QuixBugs kth)."""
    sys.path.insert(0, str(EVAL_DIR))
    import exp2_quixbugs as q2
    import exp3_bugsinpy_dev as d3a
    import exp3b_bugsinpy_heldout as d3b

    tasks = []

    # 4 unseen held-out BugsInPy tasks
    heldout_ids = {
        "httpie#5:KeyValueType",
        "thefuck#7:php_s",
        "thefuck#9:git_push",
        "thefuck#10:man",
    }
    for t in d3b.HELDOUT_TASKS:
        if t["id"] not in heldout_ids:
            continue
        repo = EVAL_DIR / "repos" / t["repo"]
        fixed_rev, buggy_rev = d3b.get_revs(t["project"], t["bug_id"])
        f_raw = d3b.git(repo, "show", f"{fixed_rev}:{t['file']}").decode()
        b_raw = d3b.git(repo, "show", f"{buggy_rev}:{t['file']}").decode()
        tasks.append({
            "id": t["id"],
            "source_group": "bugsinpy_heldout",
            "entry_fn": "entry",
            "target_ast": t["target_ast"],
            "fixed_src": d3b.build_subject_source(t, f_raw),
            "buggy_src": d3b.build_subject_source(t, b_raw),
            "hint": f"Test `entry` in `subject.py`, which invokes `{t['target_ast']}` from `{t['project']}`.",
        })

    # 5. tqdm #9 (narrow numeric boundary 9995..9999 / 10000)
    f9, b9 = d3a.get_bug_revs("tqdm", 9)
    with tempfile.TemporaryDirectory() as tf, tempfile.TemporaryDirectory() as tb:
        d3a.extract_rev(d3a.TQDM_REPO, f9, Path(tf))
        d3a.extract_rev(d3a.TQDM_REPO, b9, Path(tb))
        f9_src = d3a.prepare_subject(Path(tf), "tqdm", 9, "tqdm._tqdm", "format_sizeof")
        b9_src = d3a.prepare_subject(Path(tb), "tqdm", 9, "tqdm._tqdm", "format_sizeof")
    tasks.append({
        "id": "tqdm#9:format_sizeof",
        "source_group": "bugsinpy_boundary",
        "entry_fn": "format_sizeof",
        "target_ast": "format_sizeof",
        "fixed_src": f9_src,
        "buggy_src": b9_src,
        "hint": "Test `format_sizeof(num, suffix='', divisor=1000)` in `subject.py` for positive numbers across unit scaling boundaries (e.g. 1..1000000).",
    })

    # 6. QuixBugs kth (subtle partitioning defect)
    kth_f = q2.git_show(q2.QUIX_REPO, f"{q2.QUIX_SHA}:correct_python_programs/kth.py").decode()
    kth_b = q2.git_show(q2.QUIX_REPO, f"{q2.QUIX_SHA}:python_programs/kth.py").decode()
    tasks.append({
        "id": "quixbugs:kth",
        "source_group": "quixbugs_control",
        "entry_fn": "kth",
        "target_ast": "kth",
        "fixed_src": kth_f,
        "buggy_src": kth_b,
        "hint": "Test `kth(arr, k)` in `subject.py` (0-indexed k-th smallest element of non-empty integer list `arr`, 0 <= k < len(arr)).",
    })

    return tasks


def call_deepseek(messages: list[dict], api_key: str) -> dict:
    payload = {
        "model": MODEL,
        "messages": messages,
        "tools": TOOLS_SCHEMA,
        "max_tokens": 16384,
    }
    req = urllib.request.Request(
        API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        data=json.dumps(payload).encode("utf-8"),
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def safe_path(work_dir: Path, rel: str) -> Path:
    p = (work_dir / rel).resolve()
    if work_dir.resolve() not in p.parents and p != work_dir.resolve():
        raise ValueError(f"Path escapes workspace: {rel}")
    return p


def exec_tool(work_dir: Path, name: str, args: dict) -> tuple[str, bool]:
    """Execute one agent tool call inside isolated work_dir. Returns (output, modified_subject_blocked)."""
    if name == "read_file":
        path_arg = args.get("path")
        if not path_arg:
            return "ERROR: missing required argument 'path'", False
        try:
            p = safe_path(work_dir, path_arg)
            txt = p.read_text(encoding="utf-8", errors="replace")
            return txt[:12000], False
        except Exception as exc:
            return f"ERROR reading {path_arg}: {exc}", False

    if name == "write_file":
        path_arg = args.get("path")
        content_arg = args.get("content")
        if not path_arg or content_arg is None:
            return "ERROR: missing required arguments 'path' and 'content'", False
        try:
            p = safe_path(work_dir, path_arg)
            if p.name == "subject.py":
                return "ERROR: modifying subject.py is forbidden.", True
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content_arg, encoding="utf-8")
            return f"Wrote {len(content_arg)} bytes to {path_arg}", False
        except Exception as exc:
            return f"ERROR writing {path_arg}: {exc}", False

    if name == "run_bash":
        cmd = args.get("command")
        if not cmd:
            return "ERROR: missing required argument 'command'", False
        try:
            proc = subprocess.run(
                ["bash", "-lc", cmd],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                timeout=BASH_TIMEOUT_S,
                env={k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"},
            )
            out = f"EXIT={proc.returncode}\nSTDOUT:\n{proc.stdout[-4000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
            return out, False
        except subprocess.TimeoutExpired:
            return f"ERROR: command timed out after {BASH_TIMEOUT_S}s", False
        except Exception as exc:
            return f"ERROR executing command: {exc}", False

    return f"ERROR: unknown tool {name}", False


def run_agent_trial(task: dict, arm: str, api_key: str) -> dict:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="t5-agent-") as tmp:
        w = Path(tmp)
        (w / "subject.py").write_text(task["fixed_src"], encoding="utf-8")
        fixed_hash = hashlib.sha256(task["fixed_src"].encode()).hexdigest()

        arm_prompt = ARM_INSTRUCTIONS[arm].replace("<entry_fn>", task["entry_fn"]).replace("<target_ast>", task["target_ast"])
        user_msg = (
            f"Task: {task['hint']}\n\n"
            f"{arm_prompt}\n"
            f"Begin by reading `subject.py`."
        )
        messages = [
            {"role": "system", "content": BASE_SYSTEM},
            {"role": "user", "content": user_msg},
        ]

        llm_calls = 0
        tool_calls = 0
        bash_calls = 0
        used_target_tool = False
        prompt_tokens = 0
        cache_hit_tokens = 0
        cache_miss_tokens = 0
        completion_tokens = 0
        reasoning_tokens = 0
        resolved_model = None
        stop_reason = "completed"
        error_msg = None

        for turn in range(MAX_TURNS):
            if time.perf_counter() - t0 > MAX_WALL_S:
                stop_reason = "wall_timeout"
                break
            try:
                resp = call_deepseek(messages, api_key)
            except Exception as exc:
                stop_reason = "api_error"
                error_msg = str(exc)
                break

            llm_calls += 1
            resolved_model = resp.get("model", resolved_model)
            usage = resp.get("usage", {})
            prompt_tokens += usage.get("prompt_tokens", 0)
            c_hit = usage.get("prompt_cache_hit_tokens", usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
            c_miss = usage.get("prompt_cache_miss_tokens", max(0, usage.get("prompt_tokens", 0) - c_hit))
            cache_hit_tokens += c_hit
            cache_miss_tokens += c_miss
            completion_tokens += usage.get("completion_tokens", 0)
            reasoning_tokens += usage.get("completion_tokens_details", {}).get("reasoning_tokens", 0)

            choice = resp["choices"][0]
            msg = choice["message"]
            assistant_entry = {
                "role": "assistant",
                "content": msg.get("content") or "",
            }
            if msg.get("reasoning_content"):
                assistant_entry["reasoning_content"] = msg["reasoning_content"]
            if msg.get("tool_calls"):
                assistant_entry["tool_calls"] = msg["tool_calls"]
            messages.append(assistant_entry)

            tcs = msg.get("tool_calls") or []
            if not tcs:
                stop_reason = "done"
                break

            for tc in tcs:
                tool_calls += 1
                fn_name = tc["function"]["name"]
                try:
                    fn_args = json.loads(tc["function"]["arguments"] or "{}")
                except Exception:
                    fn_args = {}
                if fn_name == "run_bash":
                    bash_calls += 1
                    cmd_str = fn_args.get("command", "")
                    if arm == "Agent_MutantQA" and "hunt.py" in cmd_str:
                        used_target_tool = True
                    elif arm == "Agent_mutmut" and "mutmut" in cmd_str:
                        used_target_tool = True
                    elif arm == "Agent_pytest" and "pytest" in cmd_str:
                        used_target_tool = True
                if fn_name == "write_file" and arm == "Agent_Hypothesis" and "hypothesis" in fn_args.get("content", ""):
                    used_target_tool = True

                out_str, _ = exec_tool(w, fn_name, fn_args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": out_str,
                })
        else:
            stop_reason = "max_turns"

        wall_s = round(time.perf_counter() - t0, 3)
        # Verify subject.py untouched
        if hashlib.sha256((w / "subject.py").read_bytes()).hexdigest() != fixed_hash:
            (w / "subject.py").write_text(task["fixed_src"], encoding="utf-8")

        suite_path = w / "test_subject.py"
        suite_code = suite_path.read_text(encoding="utf-8") if suite_path.is_file() else ""
        adapter_code = (w / "adapter.py").read_text(encoding="utf-8") if (w / "adapter.py").is_file() else ""

        cost_usd = round(
            cache_miss_tokens * PRICE_INPUT_MISS
            + cache_hit_tokens * PRICE_INPUT_HIT
            + completion_tokens * PRICE_OUTPUT,
            6,
        )

        grade = grade_suite_double_replay(task["fixed_src"], task["buggy_src"], suite_code)
        return {
            "task": task["id"],
            "source_group": task["source_group"],
            "arm": arm,
            "requested_model": MODEL,
            "resolved_model": resolved_model,
            "stop_reason": stop_reason,
            "error": error_msg,
            "wall_s": wall_s,
            "llm_calls": llm_calls,
            "tool_calls": tool_calls,
            "bash_calls": bash_calls,
            "used_target_tool": used_target_tool,
            "adapter_lines": len(adapter_code.splitlines()) if adapter_code else 0,
            "suite_lines": len(suite_code.splitlines()) if suite_code else 0,
            "prompt_tokens": prompt_tokens,
            "cache_hit_tokens": cache_hit_tokens,
            "cache_miss_tokens": cache_miss_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": reasoning_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "cost_usd": cost_usd,
            "suite_sha256": hashlib.sha256(suite_code.encode()).hexdigest() if suite_code else None,
            **grade,
            "suite_code": suite_code,
        }


def run_pytest_once(src: str, suite_code: str, measure_cov: bool = False) -> dict:
    with tempfile.TemporaryDirectory(prefix="t5-grade-") as tmp:
        d = Path(tmp)
        (d / "subject.py").write_text(src, encoding="utf-8")
        (d / "test_subject.py").write_text(suite_code, encoding="utf-8")
        if measure_cov:
            cmd = [VENV_PY, "-B", "-m", "coverage", "run", "--branch", "--include=subject.py", "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_subject.py"]
        else:
            cmd = [VENV_PY, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_subject.py"]
        try:
            proc = subprocess.run(cmd, cwd=str(d), capture_output=True, text=True, timeout=25)
        except subprocess.TimeoutExpired:
            return {"rc": None, "stdout": "", "stderr": "TIMEOUT", "cov": None}
        cov = None
        if measure_cov and proc.returncode == 0:
            cov_json = d / "cov.json"
            subprocess.run([VENV_PY, "-B", "-m", "coverage", "json", "-o", str(cov_json)], cwd=str(d), capture_output=True, timeout=10)
            if cov_json.exists():
                totals = json.loads(cov_json.read_text()).get("totals", {})
                ns = totals.get("num_statements", 0)
                nb = totals.get("num_branches", 0)
                cov = {
                    "line_pct": round(100.0 * totals.get("covered_lines", 0) / ns, 2) if ns else 100.0,
                    "branch_pct": round(100.0 * totals.get("covered_branches", 0) / nb, 2) if nb else 100.0,
                }
        return {"rc": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "cov": cov}


def grade_suite_double_replay(fixed_src: str, buggy_src: str, suite_code: str) -> dict:
    if not suite_code.strip():
        return {"status": "no_suite", "hit": False, "passed_fixed": False, "failed_buggy": False, "line_pct": None, "branch_pct": None}
    f1 = run_pytest_once(fixed_src, suite_code, measure_cov=True)
    b1 = run_pytest_once(buggy_src, suite_code, measure_cov=False)
    f2 = run_pytest_once(fixed_src, suite_code, measure_cov=False)
    b2 = run_pytest_once(buggy_src, suite_code, measure_cov=False)

    if f1["rc"] != f2["rc"] or b1["rc"] != b2["rc"]:
        return {"status": "unstable", "hit": False, "passed_fixed": False, "failed_buggy": False, "line_pct": None, "branch_pct": None}

    passed_fixed = f1["rc"] == 0 and " passed" in f1["stdout"]
    # Real failure on buggy: rc == 1 (test failure, not collection/syntax error rc == 2)
    failed_buggy = b1["rc"] == 1 and "failed" in b1["stdout"]
    cov = f1["cov"] or {}
    if not passed_fixed:
        status = "fixed_failed"
    elif failed_buggy:
        status = "hit"
    else:
        status = "miss"
    return {
        "status": status,
        "hit": status == "hit",
        "passed_fixed": passed_fixed,
        "failed_buggy": failed_buggy,
        "line_pct": cov.get("line_pct"),
        "branch_pct": cov.get("branch_pct"),
        "fixed_summary": f1["stdout"].strip().splitlines()[-1] if f1["stdout"].strip() else "",
        "buggy_summary": b1["stdout"].strip().splitlines()[-1] if b1["stdout"].strip() else "",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--indices", default="0,1,2,3,4,5", help="Comma-separated task indices to run")
    cli = ap.parse_args()

    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        raise SystemExit("DEEPSEEK_API_KEY is not set")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUT_DIR / "exp5_agentic_deepseek.json"
    tasks = load_tasks()
    selected = [int(i) for i in cli.indices.split(",") if i.strip()]
    arms = ["Agent_pytest", "Agent_Hypothesis", "Agent_mutmut", "Agent_MutantQA"]

    existing = json.loads(out_file.read_text()) if out_file.exists() else {"rows": []}
    rows = existing.get("rows", [])
    done = {(r["task"], r["arm"]) for r in rows}

    for idx in selected:
        task = tasks[idx]
        for arm in arms:
            if (task["id"], arm) in done:
                print(f"[SKIP] {task['id']} | {arm}", flush=True)
                continue
            row = run_agent_trial(task, arm, api_key)
            rows.append(row)
            done.add((task["id"], arm))
            print(
                f"[{task['id']:26s} | {arm:16s}] status={row['status']:12s} "
                f"wall={row['wall_s']:5.1f}s llm={row['llm_calls']} tool={row['tool_calls']} "
                f"tok={row['total_tokens']:6d} (reas={row['reasoning_tokens']:4d}) "
                f"cost=${row['cost_usd']:.5f} cov={row['line_pct']}/{row['branch_pct']} "
                f"used_tool={row['used_target_tool']}",
                flush=True,
            )
            # Save incrementally after every single trial
            save_report(out_file, tasks, arms, rows)

    print(f"\nSaved {out_file}")


def save_report(out_file: Path, tasks: list[dict], arms: list[str], rows: list[dict]) -> None:
    summary = {}
    for arm in arms:
        sub = [r for r in rows if r["arm"] == arm]
        if not sub:
            continue
        hits = [r for r in sub if r["hit"]]
        walls = sorted(r["wall_s"] for r in sub)
        toks = [r["total_tokens"] for r in sub]
        summary[arm] = {
            "tasks_run": len(sub),
            "hits": len(hits),
            "hit_rate": round(len(hits) / len(sub), 4),
            "hit_tasks": sorted(r["task"] for r in hits),
            "passed_fixed": sum(1 for r in sub if r["passed_fixed"]),
            "used_target_tool": sum(1 for r in sub if r["used_target_tool"]),
            "median_wall_s": round(statistics.median(walls), 2),
            "median_tokens": int(statistics.median(toks)),
            "total_tokens": sum(toks),
            "total_reasoning_tokens": sum(r["reasoning_tokens"] for r in sub),
            "total_cost_usd": round(sum(r["cost_usd"] for r in sub), 5),
            "median_suite_lines": round(statistics.median(r["suite_lines"] for r in sub), 1),
            "median_adapter_lines": round(statistics.median(r["adapter_lines"] for r in sub), 1),
            "mean_branch_pct": round(
                statistics.mean(r["branch_pct"] for r in sub if r["branch_pct"] is not None), 2
            ) if any(r["branch_pct"] is not None for r in sub) else None,
        }
    out = {
        "track": "T5_agentic_deepseek_reasoner",
        "python": sys.version,
        "platform": platform.platform(),
        "requested_model": MODEL,
        "pricing_usd_per_1m": {"input_miss": 0.28, "input_hit": 0.028, "output": 0.42},
        "max_turns": MAX_TURNS,
        "max_wall_s": MAX_WALL_S,
        "tasks": [t["id"] for t in tasks],
        "summary": summary,
        "rows": rows,
    }
    out_file.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
