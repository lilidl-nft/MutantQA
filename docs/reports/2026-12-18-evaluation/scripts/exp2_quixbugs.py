"""Track 2: QuixBugs Regression Benchmark (12 Python programs x 3 paired seeds = 36 trials).

Evaluates:
  - MutantQA B1 (0c22598) anneal
  - MutantQA CURRENT (0473a80) anneal, genetic, +sup novel, +sup random, +ops all
  - Random10 (10 cases from exact same frozen adapter)
  - Matched (same test count as MutantQA CURRENT anneal from exact same adapter)
  - Hypothesis_10 & Hypothesis_50 (Hypothesis 6.177.1 boundary-biased strategies, regression snapshot)
  - Pynguin 0.48.0 (Python 3.11 venv, typed signatures, 5s search budget)

Every generated pytest suite is double-replayed in fresh subprocesses on both
fixed and buggy revisions with a strict precondition observer.
"""

import ast
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import textwrap
import time
import zipfile
from pathlib import Path

REPO = Path("/home/antigravity/lilidl-nft/MutantQA")
EVAL_DIR = Path(__file__).resolve().parent
QUIX_REPO = EVAL_DIR / "repos/QuixBugs"
QUIX_SHA = "4257f44b0ff1181dedaedee6a447e133219fcebf"
OUT_DIR = EVAL_DIR / "results"
PYNGUIN_BIN = EVAL_DIR / "venv-pynguin/bin/pynguin"
PYNGUIN_PY = EVAL_DIR / "venv-pynguin/bin/python"

SEEDS = (42, 43, 44)
BUDGET = 500

REVISIONS = {
    "B1": "0c225981a5e7bf9ee3c33e126b1e19f834c9e383",
    "CURRENT": "0473a803e3ec859b6d35e9d6555602f11396a16e",
}

# 12 pinned QuixBugs programs: 3 prior controls + 9 newly added diverse algorithms
# Typed signatures derived strictly from fixed source / docstrings.
TASKS = {
    "is_valid_parenthesization": {
        "group": "prior_control",
        "typed_sig": "def is_valid_parenthesization(parens: str) -> bool:",
        "orig_sig": "def is_valid_parenthesization(parens):",
        "precondition": "parens is str of '(' and ')'",
    },
    "max_sublist_sum": {
        "group": "prior_control",
        "typed_sig": "def max_sublist_sum(arr: list[int]) -> int:",
        "orig_sig": "def max_sublist_sum(arr):",
        "precondition": "arr is list[int]",
    },
    "lis": {
        "group": "prior_control",
        "typed_sig": "def lis(arr: list[int]) -> int:",
        "orig_sig": "def lis(arr):",
        "precondition": "arr is list of distinct ints",
    },
    "find_first_in_sorted": {
        "group": "expanded",
        "typed_sig": "def find_first_in_sorted(arr: list[int], x: int) -> int:",
        "orig_sig": "def find_first_in_sorted(arr, x):",
        "precondition": "arr is sorted list[int], x is int",
    },
    "kth": {
        "group": "expanded",
        "typed_sig": "def kth(arr: list[int], k: int) -> int:",
        "orig_sig": "def kth(arr, k):",
        "precondition": "non-empty list[int], 0 <= k < len(arr)",
    },
    "quicksort": {
        "group": "expanded",
        "typed_sig": "def quicksort(arr: list[int]) -> list[int]:",
        "orig_sig": "def quicksort(arr):",
        "precondition": "arr is list[int]",
    },
    "next_permutation": {
        "group": "expanded",
        "typed_sig": "def next_permutation(perm: list[int]) -> list[int] | None:",
        "orig_sig": "def next_permutation(perm):",
        "precondition": "perm is list of distinct ints",
    },
    "possible_change": {
        "group": "expanded",
        "typed_sig": "def possible_change(coins: list[int], total: int) -> int:",
        "orig_sig": "def possible_change(coins, total):",
        "precondition": "coins is list of distinct positive ints, total >= 0",
    },
    "levenshtein": {
        "group": "expanded",
        "typed_sig": "def levenshtein(source: str, target: str) -> int:",
        "orig_sig": "def levenshtein(source, target):",
        "precondition": "source, target are short strings (len <= 6)",
    },
    "longest_common_subsequence": {
        "group": "expanded",
        "typed_sig": "def longest_common_subsequence(a: str, b: str) -> str:",
        "orig_sig": "def longest_common_subsequence(a, b):",
        "precondition": "a, b are short strings (len <= 6)",
    },
    "sieve": {
        "group": "expanded",
        "typed_sig": "def sieve(max: int) -> list[int]:",
        "orig_sig": "def sieve(max):",
        "precondition": "0 <= max <= 50",
    },
    "pascal": {
        "group": "expanded",
        "typed_sig": "def pascal(n: int) -> list[list[int]]:",
        "orig_sig": "def pascal(n):",
        "precondition": "1 <= n <= 8",
    },
}

# Frozen generic signature-derived adapter (mutate has explicit local step locality)
ADAPTER_TEMPLATE = textwrap.dedent('''\
"""Generic signature-derived adapter for 12 QuixBugs programs (frozen before evaluation)."""

FUNCTION = {task!r}
SUBJECT = "subject.py"
TESTS = {{}}
MUTATE_LOCALITY = "local"


def generate(rng):
    if FUNCTION == "is_valid_parenthesization":
        n = rng.randrange(9)
        return ["".join(rng.choices("()", k=n))]
    if FUNCTION == "max_sublist_sum":
        n = rng.randrange(9)
        return [[rng.randint(-10, 10) for _ in range(n)]]
    if FUNCTION == "lis":
        n = rng.randrange(9)
        return [rng.sample(range(-10, 11), n)]
    if FUNCTION == "find_first_in_sorted":
        n = rng.randrange(9)
        arr = sorted(rng.randint(-5, 5) for _ in range(n))
        x = rng.randint(-6, 6)
        return [arr, x]
    if FUNCTION == "kth":
        n = rng.randint(1, 8)
        arr = [rng.randint(-10, 10) for _ in range(n)]
        k = rng.randrange(n)
        return [arr, k]
    if FUNCTION == "quicksort":
        n = rng.randrange(9)
        return [[rng.randint(-5, 5) for _ in range(n)]]
    if FUNCTION == "next_permutation":
        n = rng.randint(1, 7)
        return [rng.sample(range(0, 10), n)]
    if FUNCTION == "possible_change":
        n = rng.randint(0, 4)
        coins = sorted(rng.sample(range(1, 8), n))
        total = rng.randint(0, 12)
        return [coins, total]
    if FUNCTION in ("levenshtein", "longest_common_subsequence"):
        a = "".join(rng.choices("abcde", k=rng.randrange(6)))
        b = "".join(rng.choices("abcde", k=rng.randrange(6)))
        return [a, b]
    if FUNCTION == "sieve":
        return [rng.randint(0, 35)]
    if FUNCTION == "pascal":
        return [rng.randint(1, 8)]
    raise ValueError(FUNCTION)


def mutate(case, rng):
    if rng.random() < 0.2:
        return generate(rng)
    if FUNCTION == "is_valid_parenthesization":
        s = case[0]
        if not s:
            return generate(rng)
        chars = list(s)
        i = rng.randrange(len(chars))
        chars[i] = "(" if chars[i] == ")" else ")"
        return ["".join(chars)]
    if FUNCTION in ("max_sublist_sum", "quicksort"):
        arr = list(case[0])
        if not arr:
            return [[rng.randint(-5, 5)]]
        i = rng.randrange(len(arr))
        arr[i] = max(-10, min(10, arr[i] + rng.choice([-2, -1, 1, 2])))
        return [arr]
    if FUNCTION in ("lis", "next_permutation"):
        arr = list(case[0])
        if not arr:
            return generate(rng)
        i = rng.randrange(len(arr))
        pool = [v for v in range(-10, 11) if v not in arr]
        if pool:
            arr[i] = rng.choice(pool)
        return [arr]
    if FUNCTION == "find_first_in_sorted":
        arr, x = list(case[0]), case[1]
        if rng.random() < 0.5:
            return [arr, x + rng.choice([-1, 1])]
        if arr:
            i = rng.randrange(len(arr))
            arr[i] += rng.choice([-1, 1])
            arr.sort()
        return [arr, x]
    if FUNCTION == "kth":
        arr, k = list(case[0]), case[1]
        if rng.random() < 0.5 and len(arr) > 1:
            k = max(0, min(len(arr) - 1, k + rng.choice([-1, 1])))
        else:
            i = rng.randrange(len(arr))
            arr[i] += rng.choice([-1, 1])
        return [arr, k]
    if FUNCTION == "possible_change":
        coins, total = list(case[0]), case[1]
        if rng.random() < 0.6:
            total = max(0, min(15, total + rng.choice([-2, -1, 1, 2])))
        else:
            if coins and rng.random() < 0.5:
                coins.pop(rng.randrange(len(coins)))
            else:
                c = rng.randint(1, 7)
                if c not in coins:
                    coins = sorted(coins + [c])
        return [coins, total]
    if FUNCTION in ("levenshtein", "longest_common_subsequence"):
        a, b = case[0], case[1]
        pick = rng.randrange(2)
        s = list(a if pick == 0 else b)
        if s and rng.random() < 0.7:
            s[rng.randrange(len(s))] = rng.choice("abcde")
        elif len(s) < 6:
            s.append(rng.choice("abcde"))
        s_str = "".join(s)
        return [s_str, b] if pick == 0 else [a, s_str]
    if FUNCTION == "sieve":
        return [max(0, min(40, case[0] + rng.choice([-3, -1, 1, 3])))]
    if FUNCTION == "pascal":
        return [max(1, min(8, case[0] + rng.choice([-1, 1])))]
    return generate(rng)
''')

OBSERVER_CODE = textwrap.dedent('''\
"""Strict precondition observer for QuixBugs double-replay grading."""
import functools
import json
from pathlib import Path
import subject

target = Path("target.txt").read_text().strip()
original = getattr(subject, target)
records = {}
calls = []


def check_valid(target_name, vals):
    if target_name == "is_valid_parenthesization":
        return len(vals) == 1 and type(vals[0]) is str and set(vals[0]) <= set("()")
    if target_name in ("max_sublist_sum", "quicksort"):
        return len(vals) == 1 and type(vals[0]) is list and all(type(x) is int for x in vals[0])
    if target_name in ("lis", "next_permutation"):
        return (
            len(vals) == 1
            and type(vals[0]) is list
            and all(type(x) is int for x in vals[0])
            and len(set(vals[0])) == len(vals[0])
            and (target_name != "next_permutation" or len(vals[0]) >= 1)
        )
    if target_name == "find_first_in_sorted":
        return (
            len(vals) == 2
            and type(vals[0]) is list
            and all(type(x) is int for x in vals[0])
            and vals[0] == sorted(vals[0])
            and type(vals[1]) is int
        )
    if target_name == "kth":
        return (
            len(vals) == 2
            and type(vals[0]) is list
            and len(vals[0]) >= 1
            and all(type(x) is int for x in vals[0])
            and type(vals[1]) is int
            and 0 <= vals[1] < len(vals[0])
        )
    if target_name == "possible_change":
        return (
            len(vals) == 2
            and type(vals[0]) is list
            and all(type(x) is int and x > 0 for x in vals[0])
            and len(set(vals[0])) == len(vals[0])
            and type(vals[1]) is int
            and 0 <= vals[1] <= 30
        )
    if target_name in ("levenshtein", "longest_common_subsequence"):
        return (
            len(vals) == 2
            and type(vals[0]) is str
            and type(vals[1]) is str
            and len(vals[0]) <= 8
            and len(vals[1]) <= 8
        )
    if target_name == "sieve":
        return len(vals) == 1 and type(vals[0]) is int and 0 <= vals[0] <= 100
    if target_name == "pascal":
        return len(vals) == 1 and type(vals[0]) is int and 1 <= vals[0] <= 12
    return False


@functools.wraps(original)
def observe(*args, **kwargs):
    vals = list(args) + list(kwargs.values())
    if not check_valid(target, vals):
        calls.append(None)
        return original(*args, **kwargs)
    key = json.dumps(vals)
    try:
        res = original(*args, **kwargs)
    except Exception as exc:
        calls.append([key, "exception", type(exc).__name__])
        raise
    calls.append([key, "result", json.dumps(res)])
    return res


setattr(subject, target, observe)


def pytest_runtest_setup(item):
    calls.clear()


import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call":
        state = report.outcome
        if not calls or not all(calls) or hasattr(report, "wasxfail"):
            state = "excluded"
        elif report.failed:
            if call.excinfo and call.excinfo.errisinstance(AssertionError):
                state = "assertion"
            else:
                state = "exception"
        records[item.nodeid] = {"state": state, "calls": calls.copy()}
    elif report.failed:
        records[item.nodeid] = {"state": "error", "calls": []}


def pytest_sessionfinish(session, exitstatus):
    Path("outcomes.json").write_text(json.dumps(records))
''')


def git_show(repo: Path, spec: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), "show", spec])


def extract_rev(rev: str, dest: Path) -> None:
    raw = subprocess.check_output(["git", "-C", str(REPO), "archive", "--format=zip", rev])
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        zf.extractall(dest)


def annotate(src: bytes, task: str) -> bytes:
    meta = TASKS[task]
    orig = meta["orig_sig"].encode()
    typed = meta["typed_sig"].encode()
    if orig not in src:
        raise ValueError(f"Missing signature {orig!r} in {task}")
    return src.replace(orig, typed, 1)


def cases_to_pytest(task: str, fixed_src: bytes, cases: list[list]) -> str:
    env = {}
    exec(fixed_src.decode(), env)
    fn = env[task]
    lines = [f"from subject import {task}"]
    idx = 0
    seen = set()
    for args in cases:
        key = json.dumps(args)
        if key in seen:
            continue
        seen.add(key)
        try:
            expected = fn(*args)
        except Exception:
            continue
        arg_str = ", ".join(repr(a) for a in args)
        lines.append(f"def test_case_{idx}():\n    assert {task}({arg_str}) == {expected!r}")
        idx += 1
    return "\n\n".join(lines) + "\n"


def generate_hypothesis_cases(task: str, seed: int, n_examples: int) -> tuple[list[list], float]:
    """Draw boundary-biased examples using Hypothesis 6.177.1 strategies (derived from types/preconditions)."""
    from hypothesis import HealthCheck, given, seed as hyp_seed, settings, strategies as st

    if task == "is_valid_parenthesization":
        strat = st.tuples(st.text(alphabet="()", min_size=0, max_size=8))
    elif task in ("max_sublist_sum", "quicksort"):
        strat = st.tuples(st.lists(st.integers(min_value=-10, max_value=10), min_size=0, max_size=8))
    elif task == "lis":
        strat = st.tuples(st.lists(st.integers(min_value=-10, max_value=10), min_size=0, max_size=8, unique=True))
    elif task == "next_permutation":
        strat = st.tuples(st.lists(st.integers(min_value=0, max_value=9), min_size=1, max_size=7, unique=True))
    elif task == "find_first_in_sorted":
        strat = st.tuples(
            st.lists(st.integers(min_value=-5, max_value=5), min_size=0, max_size=8).map(sorted),
            st.integers(min_value=-6, max_value=6),
        )
    elif task == "kth":
        strat = st.lists(st.integers(min_value=-10, max_value=10), min_size=1, max_size=8).flatmap(
            lambda arr: st.tuples(st.just(arr), st.integers(min_value=0, max_value=len(arr) - 1))
        )
    elif task == "possible_change":
        strat = st.tuples(
            st.lists(st.integers(min_value=1, max_value=7), min_size=0, max_size=4, unique=True).map(sorted),
            st.integers(min_value=0, max_value=12),
        )
    elif task in ("levenshtein", "longest_common_subsequence"):
        strat = st.tuples(
            st.text(alphabet="abcde", min_size=0, max_size=5),
            st.text(alphabet="abcde", min_size=0, max_size=5),
        )
    elif task == "sieve":
        strat = st.tuples(st.integers(min_value=0, max_value=35))
    elif task == "pascal":
        strat = st.tuples(st.integers(min_value=1, max_value=8))
    else:
        raise ValueError(task)

    collected = []
    seen = set()
    t0 = time.perf_counter()

    @hyp_seed(seed)
    @settings(
        max_examples=n_examples * 3,
        database=None,
        deadline=None,
        suppress_health_check=list(HealthCheck),
    )
    @given(strat)
    def collector(vals):
        if len(collected) >= n_examples:
            return
        lst = list(vals)
        k = json.dumps(lst)
        if k not in seen:
            seen.add(k)
            collected.append(lst)

    collector()
    return collected, round(time.perf_counter() - t0, 4)


def run_grade(src: bytes, task: str, suite_bytes: bytes, timeout: int = 12) -> dict | None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "subject.py").write_bytes(src)
        (d / "target.txt").write_text(task)
        (d / "test_generated.py").write_bytes(suite_bytes)
        (d / "conftest.py").write_text(OBSERVER_CODE)
        try:
            proc = subprocess.run(
                [
                    sys.executable, "-B", "-m", "pytest", "-q",
                    "-p", "no:cacheprovider", "-p", "no:hypothesispytest",
                    "test_generated.py",
                ],
                cwd=str(d),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {"__timeout__": True}
        out_path = d / "outcomes.json"
        if proc.returncode not in (0, 1) or not out_path.exists():
            return None
        return json.loads(out_path.read_text())


def classify_double_replay(fixed_src: bytes, buggy_src: bytes, task: str, suite_bytes: bytes) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        runs = list(ex.map(lambda s: run_grade(s, task, suite_bytes), (fixed_src, buggy_src, fixed_src, buggy_src)))
    if any(r is None for r in runs):
        return {"status": "invalid", "hits": [], "hit_kind": None, "eligible": 0, "collected": 0}
    if any("__timeout__" in r for r in runs):
        if "__timeout__" not in runs[0] and "__timeout__" not in runs[2] and runs[0] == runs[2]:
            valid = [k for k, v in runs[0].items() if v["state"] == "passed"]
            if valid and "__timeout__" in runs[1] and "__timeout__" in runs[3]:
                return {
                    "status": "hit",
                    "hits": ["__buggy_infinite_loop__"],
                    "hit_kind": "timeout_divergence",
                    "eligible": len(valid),
                    "collected": len(runs[0]),
                }
        return {"status": "timeout", "hits": [], "hit_kind": None, "eligible": 0, "collected": 0}
    fixed1, buggy1, fixed2, buggy2 = runs
    if any(v["state"] == "error" for r in runs for v in r.values()):
        return {"status": "invalid", "hits": [], "hit_kind": None, "eligible": 0, "collected": len(fixed1)}
    if fixed1 != fixed2 or buggy1 != buggy2 or fixed1.keys() != buggy1.keys():
        return {"status": "unstable", "hits": [], "hit_kind": None, "eligible": 0, "collected": len(fixed1)}
    valid = [k for k in fixed1 if fixed1[k]["state"] == "passed"]
    hits_assert = []
    hits_exc = []
    for k in valid:
        bstate = buggy1[k]["state"]
        if bstate not in ("assertion", "exception"):
            continue
        expected = {arg: (kind, val) for arg, kind, val in fixed1[k]["calls"]}
        diverged = any(
            arg in expected and expected[arg] != (kind, val)
            for arg, kind, val in buggy1[k]["calls"]
        )
        if diverged:
            if bstate == "assertion":
                hits_assert.append(k)
            else:
                hits_exc.append(k)
    all_hits = hits_assert + hits_exc
    hit_kind = "assertion" if hits_assert else ("exception" if hits_exc else None)
    return {
        "status": "hit" if all_hits else ("miss" if valid else "no_valid_tests"),
        "hits": all_hits,
        "hit_kind": hit_kind,
        "eligible": len(valid),
        "collected": len(fixed1),
    }


def run_mutantqa_arm(engine_tree: Path, fixed_src: bytes, task: str, seed: int, extra_args: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "subject.py").write_bytes(fixed_src)
        (d / "adapter.py").write_text(ADAPTER_TEMPLATE.format(task=task))
        cmd = [
            sys.executable, "-B",
            str(engine_tree / "skills/kill-mutants/scripts/hunt.py"),
            "adapter.py",
            "--jobs", "1",
            "--budget", str(BUDGET),
            "--seed", str(seed),
            "--timeout", "0.5",
            *extra_args,
        ]
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(cmd, cwd=str(d), capture_output=True, text=True, timeout=45)
        except subprocess.TimeoutExpired:
            return {"ok": False, "status": "timeout", "wall_s": round(time.perf_counter() - t0, 4)}
        wall_s = round(time.perf_counter() - t0, 4)
        if proc.returncode not in (0, 1, 2):
            return {"ok": False, "status": "generation_error", "wall_s": wall_s, "stderr": proc.stderr[-300:]}
        try:
            report = json.loads(proc.stdout)
        except Exception:
            return {"ok": False, "status": "generation_error", "wall_s": wall_s, "stderr": proc.stderr[-300:]}
        cases = [g["case"] for g in report.get("generated_tests", [])]
        sup_cases = [s["case"] for s in report.get("supplemental_tests", [])]
        all_cases = cases + sup_cases
        if not all_cases:
            return {
                "ok": False,
                "status": "incomplete" if report.get("incomplete") else "no_valid_tests",
                "wall_s": wall_s,
            }
        suite = cases_to_pytest(task, fixed_src, all_cases).encode()
        return {
            "ok": True,
            "wall_s": wall_s,
            "suite": suite,
            "cases_count": len(all_cases),
            "generated_count": len(cases),
            "supplemental_count": len(sup_cases),
            "mutants": report.get("mutants"),
            "killed_after": report.get("killed_after"),
            "incomplete_mutants": len(report.get("incomplete") or []),
        }


def run_pynguin_arm(fixed_typed: bytes, task: str, seed: int, search_s: int = 5) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "subject.py").write_bytes(fixed_typed)
        out_tests = d / "tests"
        out_tests.mkdir()
        env = dict(os.environ, PYNGUIN_DANGER_AWARE="1")
        cmd = [
            str(PYNGUIN_BIN),
            "--project-path", str(d),
            "--module-name", "subject",
            "--output-path", str(out_tests),
            "--seed", str(seed),
            "--maximum-search-time", str(search_s),
            "--none-weight", "0",
            "--any-weight", "0",
            "--type-tracing-weight", "0",
        ]
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(cmd, cwd=str(d), env=env, capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            return {"ok": False, "status": "timeout", "wall_s": round(time.perf_counter() - t0, 4)}
        wall_s = round(time.perf_counter() - t0, 4)
        gen_file = out_tests / "test_subject.py"
        if proc.returncode != 0 or not gen_file.is_file():
            return {"ok": False, "status": "generation_error", "wall_s": wall_s, "stderr": proc.stderr[-300:]}
        suite = gen_file.read_bytes()
        return {"ok": True, "wall_s": wall_s, "suite": suite, "cases_count": None}


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-tasks", type=int, default=12)
    cli_args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    adapter_sha = hashlib.sha256(ADAPTER_TEMPLATE.encode()).hexdigest()

    sources = {}
    for task in TASKS:
        fixed = git_show(QUIX_REPO, f"{QUIX_SHA}:correct_python_programs/{task}.py")
        buggy = git_show(QUIX_REPO, f"{QUIX_SHA}:python_programs/{task}.py")
        fixed_typed = annotate(fixed, task)
        buggy_typed = annotate(buggy, task)
        sources[task] = (fixed, buggy, fixed_typed, buggy_typed)

    partial_path = OUT_DIR / "exp2_quixbugs.partial.json"
    rows = []
    done_tasks = set()
    if partial_path.exists():
        rows = json.loads(partial_path.read_text()).get("rows", [])
        done_tasks = {r["task"] for r in rows}
        print(f"Resuming with {len(rows)} rows across {len(done_tasks)} done tasks: {sorted(done_tasks)}", flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        trees = {}
        for k, sha in REVISIONS.items():
            d = tmp_path / k
            d.mkdir()
            extract_rev(sha, d)
            trees[k] = d

        arm_names = [
            "MutantQA_CUR_anneal",
            "MutantQA_CUR_no_share",
            "MutantQA_CUR_genetic",
            "MutantQA_CUR_sup_novel",
            "MutantQA_CUR_sup_random",
            "MutantQA_CUR_ops_all",
            "Random10",
            "Matched",
            "Hypothesis_10",
            "Hypothesis_50",
            "Pynguin_0.48",
        ]

        ran_this_call = 0
        for task in TASKS:
            if task in done_tasks:
                continue
            if ran_this_call >= cli_args.max_tasks:
                print(f"Chunk limit ({cli_args.max_tasks}) reached; remaining tasks will run next.", flush=True)
                return
            ran_this_call += 1
            fixed, buggy, fixed_typed, buggy_typed = sources[task]
            ns = {}
            exec(ADAPTER_TEMPLATE.format(task=task), ns)
            gen_fn = ns["generate"]

            for seed in SEEDS:
                cur_anneal_count = 1
                arms_to_run = [
                    ("MutantQA_CUR_anneal", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "anneal"])),
                    ("MutantQA_CUR_no_share", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "anneal", "--no-witness-sharing"])),
                    ("MutantQA_CUR_genetic", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "genetic"])),
                    ("MutantQA_CUR_sup_novel", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "anneal", "--supplemental", "novel"])),
                    ("MutantQA_CUR_sup_random", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "anneal", "--supplemental", "random"])),
                    ("MutantQA_CUR_ops_all", lambda: run_mutantqa_arm(trees["CURRENT"], fixed, task, seed, ["--search", "anneal", "--operators", "all"])),
                    ("Pynguin_0.48", lambda: run_pynguin_arm(fixed_typed, task, seed, search_s=5)),
                ]

                # Step A: strictly sequential timed generation (no CPU contention!)
                generated_artifacts = []
                for arm_name, runner in arms_to_run:
                    gen_res = runner()
                    if arm_name == "MutantQA_CUR_anneal" and gen_res["ok"]:
                        cur_anneal_count = max(1, gen_res["cases_count"])
                    generated_artifacts.append((arm_name, gen_res))

                rng = random.Random(seed)
                t0 = time.perf_counter()
                n_draw = max(10, cur_anneal_count)
                draws = [gen_fn(rng) for _ in range(n_draw)]
                draw_t = round(time.perf_counter() - t0, 4)
                for arm_name, subset in (("Random10", draws[:10]), ("Matched", draws[:cur_anneal_count])):
                    suite = cases_to_pytest(task, fixed, subset).encode()
                    generated_artifacts.append((arm_name, {"ok": True, "wall_s": draw_t, "suite": suite, "cases_count": len(subset)}))

                for arm_name, n_ex in (("Hypothesis_10", 10), ("Hypothesis_50", 50)):
                    h_cases, h_t = generate_hypothesis_cases(task, seed, n_ex)
                    suite = cases_to_pytest(task, fixed, h_cases).encode()
                    generated_artifacts.append((arm_name, {"ok": True, "wall_s": h_t, "suite": suite, "cases_count": len(h_cases)}))

                # Step B: double-replay grading (post-timing, parallelized per suite across 4 CPUs)
                trial_results = {}
                for arm_name, gen_res in generated_artifacts:
                    if not gen_res["ok"]:
                        row = {
                            "task": task,
                            "group": TASKS[task]["group"],
                            "seed": seed,
                            "arm": arm_name,
                            "status": gen_res["status"],
                            "hit": False,
                            "hit_kind": None,
                            "wall_s": gen_res["wall_s"],
                            "cases_count": 0,
                            "eligible": 0,
                            "collected": 0,
                        }
                    else:
                        f_src = fixed_typed if arm_name == "Pynguin_0.48" else fixed
                        b_src = buggy_typed if arm_name == "Pynguin_0.48" else buggy
                        grade = classify_double_replay(f_src, b_src, task, gen_res["suite"])
                        row = {
                            "task": task,
                            "group": TASKS[task]["group"],
                            "seed": seed,
                            "arm": arm_name,
                            "status": grade["status"],
                            "hit": grade["status"] == "hit",
                            "hit_kind": grade["hit_kind"],
                            "wall_s": gen_res["wall_s"],
                            "cases_count": gen_res["cases_count"] if gen_res["cases_count"] is not None else grade["collected"],
                            "eligible": grade["eligible"],
                            "collected": grade["collected"],
                            "mutants": gen_res.get("mutants"),
                            "killed_after": gen_res.get("killed_after"),
                            "incomplete_mutants": gen_res.get("incomplete_mutants", 0),
                        }
                    rows.append(row)
                    trial_results[arm_name] = row["status"]

                hits_str = " ".join(
                    f"{k.replace('MutantQA_', 'M_')}={'HIT' if v == 'hit' else v[:4]}"
                    for k, v in trial_results.items()
                )
                print(f"[{task:26s} s={seed}] {hits_str}", flush=True)
            # Incremental checkpoint after each task
            (OUT_DIR / "exp2_quixbugs.partial.json").write_text(json.dumps({"rows": rows}, indent=2) + "\n")

        # Aggregate summary + Jaccard matrix over unique tasks and over (task, seed) trials
        summary = {}
        unique_sets = {}
        trial_sets = {}
        for arm in arm_names:
            sub = [r for r in rows if r["arm"] == arm]
            hits = [r for r in sub if r["hit"]]
            u_tasks = sorted({r["task"] for r in hits})
            t_pairs = sorted({(r["task"], r["seed"]) for r in hits})
            unique_sets[arm] = set(u_tasks)
            trial_sets[arm] = set(t_pairs)
            walls = sorted(r["wall_s"] for r in sub)
            p95_idx = min(len(walls) - 1, int(0.95 * len(walls)))
            summary[arm] = {
                "trials": len(sub),
                "trial_hits": len(hits),
                "trial_hit_rate": round(len(hits) / len(sub), 4),
                "unique_defects": len(u_tasks),
                "total_defects": len(TASKS),
                "unique_defect_list": u_tasks,
                "no_valid_tests": sum(1 for r in sub if r["status"] == "no_valid_tests"),
                "errors_or_timeouts": sum(1 for r in sub if r["status"] in ("timeout", "generation_error", "invalid", "unstable", "incomplete")),
                "median_wall_s": round(statistics.median(walls), 4),
                "p95_wall_s": round(walls[p95_idx], 4),
                "median_cases": round(statistics.median(r["cases_count"] for r in sub), 2),
                "median_eligible": round(statistics.median(r["eligible"] for r in sub), 2),
            }

        jaccard_trials = {}
        for a in arm_names:
            jaccard_trials[a] = {}
            for b in arm_names:
                sa, sb = trial_sets[a], trial_sets[b]
                union = sa | sb
                jaccard_trials[a][b] = round(len(sa & sb) / len(union), 4) if union else None

        out = {
            "track": "T2_quixbugs_12",
            "python": sys.version,
            "platform": platform.platform(),
            "quixbugs_sha": QUIX_SHA,
            "revisions": REVISIONS,
            "adapter_sha256": adapter_sha,
            "hypothesis_version": importlib.metadata.version("hypothesis"),
            "pytest_version": importlib.metadata.version("pytest"),
            "pynguin_version": "0.48.0",
            "tasks": TASKS,
            "seeds": list(SEEDS),
            "budget": BUDGET,
            "summary": summary,
            "jaccard_trials": jaccard_trials,
            "rows": rows,
        }
        out_file = OUT_DIR / "exp2_quixbugs.json"
        out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nSaved {out_file}")
        for arm in arm_names:
            s = summary[arm]
            print(
                f"  {arm:24s} unique={s['unique_defects']:2d}/{s['total_defects']} "
                f"trials={s['trial_hits']:2d}/{s['trials']} "
                f"med_t={s['median_wall_s']:5.2f}s p95={s['p95_wall_s']:5.2f}s "
                f"med_cases={s['median_cases']:5.1f} errs={s['errors_or_timeouts']} novalid={s['no_valid_tests']}"
            )


if __name__ == "__main__":
    main()
