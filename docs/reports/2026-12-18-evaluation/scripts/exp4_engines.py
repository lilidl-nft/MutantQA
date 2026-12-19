"""Track 4: Mutation Engine Concordance & Independent Cosmic Ray Hidden Oracle.

Part A — Engine concordance & speed on examples/agentic/checkout.py:
  - MutantQA CURRENT (default operators & --operators all)
  - mutmut 3.10.0 (native score, wall time, AST-matched concordance vs MutantQA)
  - Cosmic Ray (native score, wall time)

Part B — Independent hidden-oracle mutation scoring (Cosmic Ray + coverage.py):
  Scores every generator's suite against the exact same frozen Cosmic Ray mutant
  session DB (completely independent AST operators & runner) on:
    1. checkout.py (baseline 3 tests vs MutantQA vs Random10 vs Matched vs Hypothesis)
    2. Four diverse QuixBugs targets (MutantQA vs Random10 vs Matched vs Hypothesis vs Pynguin)
"""

import ast
import copy
import importlib.metadata
import json
import os
import platform
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

REPO = Path("/home/antigravity/lilidl-nft/MutantQA")
EVAL_DIR = Path(__file__).resolve().parent
OUT_DIR = EVAL_DIR / "results"
QUIX_REPO = EVAL_DIR / "repos/QuixBugs"
QUIX_SHA = "4257f44b0ff1181dedaedee6a447e133219fcebf"
VENV_BIN = EVAL_DIR / "venv/bin"
COSMIC_RAY = VENV_BIN / "cosmic-ray"
MUTMUT = VENV_BIN / "mutmut"
PYNGUIN_BIN = EVAL_DIR / "venv-pynguin/bin/pynguin"


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 120, env: dict | None = None) -> dict:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)
        return {
            "returncode": proc.returncode,
            "wall_s": round(time.perf_counter() - t0, 4),
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired:
        return {
            "returncode": None,
            "wall_s": round(time.perf_counter() - t0, 4),
            "stdout": "",
            "stderr": "TIMEOUT",
        }


def measure_coverage(work_dir: Path, module_file: str, test_file: str) -> dict:
    cov_json = work_dir / "cov.json"
    res = run_cmd(
        [
            sys.executable, "-B", "-m", "coverage", "run", "--branch",
            f"--include={module_file}", "-m", "pytest", "-q", "-p", "no:cacheprovider", test_file,
        ],
        work_dir,
        timeout=30,
    )
    if res["returncode"] != 0:
        return {"ok": False, "line_pct": None, "branch_pct": None}
    run_cmd([sys.executable, "-B", "-m", "coverage", "json", "-o", str(cov_json)], work_dir, timeout=15)
    if not cov_json.exists():
        return {"ok": False, "line_pct": None, "branch_pct": None}
    data = json.loads(cov_json.read_text())
    totals = data.get("totals", {})
    num_stmts = totals.get("num_statements", 0)
    cov_lines = totals.get("covered_lines", 0)
    num_branches = totals.get("num_branches", 0)
    cov_branches = totals.get("covered_branches", 0)
    return {
        "ok": True,
        "line_pct": round(100.0 * cov_lines / num_stmts, 2) if num_stmts else 100.0,
        "branch_pct": round(100.0 * cov_branches / num_branches, 2) if num_branches else 100.0,
        "covered_lines": cov_lines,
        "total_lines": num_stmts,
        "covered_branches": cov_branches,
        "total_branches": num_branches,
    }


CR_RUNNER_PY = textwrap.dedent("""\
import importlib, sys
mod = importlib.import_module(sys.argv[1])
for name in sorted(dir(mod)):
    if name.startswith("test_"):
        fn = getattr(mod, name)
        if callable(fn):
            fn()
""")


def init_cosmic_ray_session(work_dir: Path, module_name: str, test_file: str, use_pytest: bool = False) -> tuple[Path, int]:
    (work_dir / "_run_cr.py").write_text(CR_RUNNER_PY)
    test_mod = Path(test_file).stem
    tcmd = (
        f"{sys.executable} -B -m pytest -q -p no:cacheprovider -p no:hypothesispytest {test_file}"
        if use_pytest
        else f"{sys.executable} -B _run_cr.py {test_mod}"
    )
    cfg = work_dir / "cr.toml"
    cfg.write_text(textwrap.dedent(f"""\
        [cosmic-ray]
        module-path = "{module_name}.py"
        timeout = 2.0
        excluded-modules = []
        test-command = "{tcmd}"

        [cosmic-ray.distributor]
        name = "local"
    """))
    session = work_dir / "base_session.sqlite"
    res = run_cmd([str(COSMIC_RAY), "init", str(cfg), str(session)], work_dir, timeout=30)
    if res["returncode"] != 0:
        raise RuntimeError(f"cosmic-ray init failed: {res['stdout']}\n{res['stderr']}")
    conn = sqlite3.connect(str(session))
    total = conn.execute("SELECT COUNT(*) FROM work_items").fetchone()[0]
    conn.close()
    return session, total


def score_cosmic_ray(module_src: bytes, module_name: str, base_session: Path, suite_src: bytes, test_file: str = "test_suite.py", use_pytest: bool = False) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / f"{module_name}.py").write_bytes(module_src)
        (d / test_file).write_bytes(suite_src)
        (d / "_run_cr.py").write_text(CR_RUNNER_PY)
        cov = measure_coverage(d, f"{module_name}.py", test_file)
        if not cov["ok"]:
            return {"ok": False, "error": "baseline_pytest_failed", "coverage": cov}
        session = d / "session.sqlite"
        shutil.copyfile(base_session, session)
        test_mod = Path(test_file).stem
        tcmd = (
            f"{sys.executable} -B -m pytest -q -p no:cacheprovider -p no:hypothesispytest {test_file}"
            if use_pytest
            else f"{sys.executable} -B _run_cr.py {test_mod}"
        )
        cfg = d / "cr.toml"
        cfg.write_text(textwrap.dedent(f"""\
            [cosmic-ray]
            module-path = "{module_name}.py"
            timeout = 2.0
            excluded-modules = []
            test-command = "{tcmd}"

            [cosmic-ray.distributor]
            name = "local"
        """))
        res = run_cmd([str(COSMIC_RAY), "exec", str(cfg), str(session)], d, timeout=180)
        if res["returncode"] != 0:
            return {"ok": False, "error": f"cr_exec_failed: {res['stderr'][-200:]}", "coverage": cov}
        conn = sqlite3.connect(str(session))
        rows = conn.execute("SELECT test_outcome, worker_outcome FROM work_results").fetchall()
        conn.close()
        total = len(rows)
        killed = sum(1 for to, wo in rows if (to or "").lower() == "killed")
        survived = sum(1 for to, wo in rows if (to or "").lower() == "survived")
        incompetent = sum(1 for to, wo in rows if (to or "").lower() == "incompetent")
        return {
            "ok": True,
            "wall_s": res["wall_s"],
            "total": total,
            "killed": killed,
            "survived": survived,
            "incompetent": incompetent,
            "score_pct": round(100.0 * killed / (killed + survived), 2) if (killed + survived) else 0.0,
            "coverage": cov,
        }


def run_mutmut_checkout(checkout_src: str, test_src: str) -> dict:
    """Run mutmut 3.10.0 on checkout.py and extract per-mutant ASTs & kill status."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "src").mkdir()
        (d / "tests").mkdir()
        (d / "src" / "checkout.py").write_text(checkout_src)
        (d / "tests" / "test_checkout.py").write_text(test_src)
        (d / "pyproject.toml").write_text(textwrap.dedent("""\
            [tool.mutmut]
            paths_to_mutate = ["src/checkout.py"]
            tests_dir = ["tests"]
            also_copy = []
            max_children = 1
        """))
        env = dict(os.environ, PYTHONPATH=str(d / "src"))
        res = run_cmd([str(MUTMUT), "run"], d, timeout=120, env=env)
        # Inspect mutmut results via `mutmut results --all true`
        res_list = run_cmd([str(MUTMUT), "results", "--all", "true"], d, timeout=30, env=env)
        mutants_out = {}
        for line in res_list["stdout"].splitlines():
            line = line.strip()
            if ":" in line and ("checkout." in line or "x_" in line):
                name, status = [p.strip() for p in line.split(":", 1)]
                mutants_out[name] = status
        # Also extract mutated function ASTs from mutants/src/checkout.py if generated
        ast_map = {}
        mut_file = d / "mutants/src/checkout.py"
        if mut_file.exists():
            tree = ast.parse(mut_file.read_text())
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and "mutmut_" in node.name:
                    norm = copy.deepcopy(node)
                    norm.name = "total"
                    ast_dump = ast.dump(norm, include_attributes=False)
                    for k, st in mutants_out.items():
                        if k.endswith("." + node.name) or k == node.name:
                            ast_map[k] = {"status": st, "ast": ast_dump}
                            break
        killed = sum(1 for st in mutants_out.values() if st == "killed")
        survived = sum(1 for st in mutants_out.values() if st == "survived")
        other = len(mutants_out) - killed - survived
        return {
            "wall_s": res["wall_s"],
            "returncode": res["returncode"],
            "total": len(mutants_out),
            "killed": killed,
            "survived": survived,
            "other": other,
            "mutants": mutants_out,
            "ast_map": ast_map,
            "stdout_tail": res["stdout"][-400:],
            "stderr_tail": res["stderr"][-400:],
        }


def get_mutantqa_checkout_asts(checkout_src: str, extra_args: list[str]) -> dict:
    """Build MutantQA mutants for checkout.py and get AST dumps + kill statuses."""
    sys.path.insert(0, str(REPO / "skills/create-mutants/scripts"))
    import mutate as mut_mod
    mutants, *_ = mut_mod.build(checkout_src, "total")
    ast_by_id = {}
    for m in mutants:
        tree = ast.parse(mut_mod.apply(checkout_src, m))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "total":
                ast_by_id[m["id"]] = ast.dump(node, include_attributes=False)
                break
    return ast_by_id


def _format_total_test(fn, idx: int, prefix: str, args: list) -> str:
    arg_str = ", ".join(repr(a) for a in args)
    try:
        exp = fn(*args)
        return f"def test_{prefix}_{idx}():\n    assert total({arg_str}) == {exp!r}"
    except ValueError:
        return f"def test_{prefix}_{idx}():\n    with pytest.raises(ValueError):\n        total({arg_str})"


def build_checkout_suites() -> tuple[str, dict[str, bytes], dict]:
    """Generate suites for checkout.py across all comparators (seed 42)."""
    checkout_path = REPO / "examples/agentic/checkout.py"
    checkout_src = checkout_path.read_text()
    adapter_path = REPO / "examples/agentic/kill_checkout.py"

    base_pytest = textwrap.dedent("""\
        import pytest
        from checkout import total

        def test_plain_order():
            assert total(5000, 1) == 5000

        def test_bulk_discount():
            assert total(5000, 12) == 4500

        def test_coupon():
            assert total(4000, 1, "SAVE5") == 3500
    """)

    suites = {"Baseline_3": base_pytest.encode()}
    mqa_meta = {}
    env = {}
    exec(checkout_src, env)
    fn = env["total"]

    for label, extra in (
        ("MutantQA_anneal", ["--search", "anneal"]),
        ("MutantQA_no_share", ["--search", "anneal", "--no-witness-sharing"]),
        ("MutantQA_ops_all", ["--search", "anneal", "--operators", "all"]),
        ("MutantQA_sup_novel", ["--search", "anneal", "--supplemental", "novel"]),
    ):
        res = run_cmd(
            [
                sys.executable, "-B",
                str(REPO / "skills/kill-mutants/scripts/hunt.py"),
                str(adapter_path),
                "--jobs", "1", "--seed", "42", "--budget", "500",
                *extra,
            ],
            REPO,
            timeout=60,
        )
        data = json.loads(res["stdout"])
        surv_after = set(data.get("survivors_after", []))
        mqa_meta[label] = {
            "wall_s": res["wall_s"],
            "mutants": data["mutants"],
            "killed_before": data["killed_before"],
            "killed_after": data["killed_after"],
            "generated_count": len(data["generated_tests"]),
            "supplemental_count": len(data.get("supplemental_tests", [])),
            "before_statuses": {r["id"]: r["status"] for r in data["results"]},
            "after_statuses": {
                r["id"]: ("survived" if r["id"] in surv_after else "killed")
                for r in data["results"]
            },
        }
        lines = [base_pytest.rstrip()]
        for i, g in enumerate(data["generated_tests"]):
            lines.append(_format_total_test(fn, i, g["id"], g["case"]))
        for i, s in enumerate(data.get("supplemental_tests", [])):
            lines.append(_format_total_test(fn, i, s["id"], s["case"]))
        suites[label] = ("\n\n".join(lines) + "\n").encode()

    # Random10 & Matched using kill_checkout.py's generate()
    ns = {}
    exec(adapter_path.read_text(), ns)
    gen_fn = ns["generate"]
    rng = random.Random(42)
    mqa_count = mqa_meta["MutantQA_anneal"]["generated_count"]
    draws = [gen_fn(rng) for _ in range(max(10, mqa_count))]
    for label, sub in (("Random10", draws[:10]), ("Matched", draws[:mqa_count])):
        lines = [base_pytest.rstrip()]
        for i, args in enumerate(sub):
            lines.append(_format_total_test(fn, i, "rand", args))
        suites[label] = ("\n\n".join(lines) + "\n").encode()

    # Hypothesis_10 & Hypothesis_50
    from hypothesis import HealthCheck, given, seed as hyp_seed, settings, strategies as st
    strat = st.tuples(
        st.integers(min_value=-500, max_value=10000),
        st.integers(min_value=0, max_value=20),
        st.sampled_from([None, "SAVE5", "OTHER"]),
    )
    for label, n_ex in (("Hypothesis_10", 10), ("Hypothesis_50", 50)):
        collected = []
        seen = set()

        @hyp_seed(42)
        @settings(max_examples=n_ex * 3, database=None, deadline=None, suppress_health_check=list(HealthCheck))
        @given(strat)
        def collect(vals):
            if len(collected) >= n_ex:
                return
            lst = list(vals)
            k = json.dumps(lst)
            if k not in seen:
                seen.add(k)
                collected.append(lst)

        collect()
        lines = [base_pytest.rstrip()]
        for i, args in enumerate(collected):
            lines.append(_format_total_test(fn, i, "hyp", args))
        suites[label] = ("\n\n".join(lines) + "\n").encode()

    return checkout_src, suites, mqa_meta


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=("A", "B", "all"), default="all")
    cli = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUT_DIR / "exp4_engines.json"
    out = json.loads(out_file.read_text()) if out_file.exists() else {
        "track": "T4_engines_concordance_hidden_oracle",
        "python": sys.version,
        "platform": platform.platform(),
        "mutmut_version": importlib.metadata.version("mutmut"),
        "cosmic_ray_version": importlib.metadata.version("cosmic-ray"),
        "coverage_version": importlib.metadata.version("coverage"),
    }

    if cli.part in ("A", "all"):
        print("=== Track 4A: Checkout Engine Concordance & Independent Cosmic Ray Oracle ===", flush=True)
        checkout_src, suites, mqa_meta = build_checkout_suites()

        mutmut_base = run_mutmut_checkout(checkout_src, suites["Baseline_3"].decode())
        mutmut_mqa = run_mutmut_checkout(checkout_src, suites["MutantQA_anneal"].decode())
        mqa_asts = get_mutantqa_checkout_asts(checkout_src, [])

        mqa_by_ast = {ast_str: mid for mid, ast_str in mqa_asts.items()}
        shared = []
        for mm_name, info in mutmut_base["ast_map"].items():
            if info["ast"] in mqa_by_ast:
                mid = mqa_by_ast[info["ast"]]
                mm_before = mutmut_base["mutants"].get(mm_name)
                mm_after = mutmut_mqa["mutants"].get(mm_name)
                mqa_before = mqa_meta["MutantQA_anneal"]["before_statuses"].get(mid)
                mqa_after = mqa_meta["MutantQA_anneal"]["after_statuses"].get(mid)
                shared.append({
                    "mutmut_id": mm_name,
                    "mutantqa_id": mid,
                    "mutmut_before": mm_before,
                    "mutantqa_before": mqa_before,
                    "agree_before": mm_before == mqa_before,
                    "mutmut_after": mm_after,
                    "mutantqa_after": mqa_after,
                    "agree_after": mm_after == mqa_after,
                })

        concordance = {
            "shared_ast_mutants": len(shared),
            "agree_before": sum(1 for x in shared if x["agree_before"]),
            "agree_after": sum(1 for x in shared if x["agree_after"]),
            "total_classifications": 2 * len(shared),
            "total_agreements": sum(int(x["agree_before"]) + int(x["agree_after"]) for x in shared),
            "mutmut_baseline": {k: v for k, v in mutmut_base.items() if k not in ("mutants", "ast_map")},
            "mutmut_expanded": {k: v for k, v in mutmut_mqa.items() if k not in ("mutants", "ast_map")},
            "mutantqa_default": {k: v for k, v in mqa_meta["MutantQA_anneal"].items() if not k.endswith("_statuses")},
            "mutantqa_ops_all": {k: v for k, v in mqa_meta["MutantQA_ops_all"].items() if not k.endswith("_statuses")},
            "pairs": shared,
        }
        print(
            f"  Concordance: {concordance['total_agreements']}/{concordance['total_classifications']} "
            f"on {concordance['shared_ast_mutants']} AST-identical mutants | "
            f"mutmut base={mutmut_base['killed']}/{mutmut_base['total']} ({mutmut_base['wall_s']}s) -> "
            f"exp={mutmut_mqa['killed']}/{mutmut_mqa['total']} ({mutmut_mqa['wall_s']}s)",
            flush=True,
        )

        checkout_cr_scores = {}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "checkout.py").write_text(checkout_src)
            (d / "test_suite.py").write_bytes(suites["Baseline_3"])
            base_session, total_cr = init_cosmic_ray_session(d, "checkout", "test_suite.py")
            print(f"  Cosmic Ray initialized on checkout.py: {total_cr} hidden mutants", flush=True)
            for label, s_bytes in suites.items():
                sc = score_cosmic_ray(checkout_src.encode(), "checkout", base_session, s_bytes)
                checkout_cr_scores[label] = sc
                print(
                    f"    {label:20s}: CR={sc.get('killed')}/{sc.get('total')} ({sc.get('score_pct')}%) "
                    f"line={sc['coverage'].get('line_pct')}% branch={sc['coverage'].get('branch_pct')}% "
                    f"cr_wall={sc.get('wall_s')}s",
                    flush=True,
                )
        out["checkout_concordance"] = concordance
        out["checkout_cosmic_ray_oracle"] = checkout_cr_scores
        out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"Saved Track 4A to {out_file}", flush=True)

    if cli.part in ("B", "all"):
        print("\n=== Track 4B: Independent Cosmic Ray Hidden Oracle on 4 QuixBugs Targets ===", flush=True)
        sys.path.insert(0, str(EVAL_DIR))
        import exp2_quixbugs as q2

        quix_targets = ["is_valid_parenthesization", "max_sublist_sum", "find_first_in_sorted", "quicksort"]
        quix_cr = out.get("quixbugs_cosmic_ray_oracle", {})
        for task in quix_targets:
            if task in quix_cr:
                continue
            fixed = q2.git_show(QUIX_REPO, f"{QUIX_SHA}:correct_python_programs/{task}.py")
            fixed_typed = q2.annotate(fixed, task)
            ns = {}
            exec(q2.ADAPTER_TEMPLATE.format(task=task), ns)
            gen_fn = ns["generate"]

            task_suites = {}
            mqa_anneal_res = q2.run_mutantqa_arm(REPO, fixed, task, 42, ["--search", "anneal"])
            mqa_noshare_res = q2.run_mutantqa_arm(REPO, fixed, task, 42, ["--search", "anneal", "--no-witness-sharing"])
            mqa_ops_res = q2.run_mutantqa_arm(REPO, fixed, task, 42, ["--search", "anneal", "--operators", "all"])
            pyn_res = q2.run_pynguin_arm(fixed_typed, task, 42, search_s=5)

            if mqa_anneal_res["ok"]:
                task_suites["MutantQA_anneal"] = (fixed, mqa_anneal_res["suite"])
            if mqa_noshare_res["ok"]:
                task_suites["MutantQA_no_share"] = (fixed, mqa_noshare_res["suite"])
            if mqa_ops_res["ok"]:
                task_suites["MutantQA_ops_all"] = (fixed, mqa_ops_res["suite"])
            mqa_n = max(1, mqa_anneal_res.get("cases_count", 1))
            rng = random.Random(42)
            draws = [gen_fn(rng) for _ in range(max(10, mqa_n))]
            task_suites["Random10"] = (fixed, q2.cases_to_pytest(task, fixed, draws[:10]).encode())
            task_suites["Matched"] = (fixed, q2.cases_to_pytest(task, fixed, draws[:mqa_n]).encode())
            for h_label, n_ex in (("Hypothesis_10", 10), ("Hypothesis_50", 50)):
                hc, _ = q2.generate_hypothesis_cases(task, 42, n_ex)
                task_suites[h_label] = (fixed, q2.cases_to_pytest(task, fixed, hc).encode())
            if pyn_res["ok"]:
                task_suites["Pynguin_0.48"] = (fixed_typed, pyn_res["suite"])

            with tempfile.TemporaryDirectory() as tmp:
                d = Path(tmp)
                (d / "subject.py").write_bytes(fixed)
                (d / "test_suite.py").write_bytes(task_suites["Random10"][1])
                base_session, total_cr = init_cosmic_ray_session(d, "subject", "test_suite.py")
                quix_cr[task] = {"cosmic_ray_mutants": total_cr, "arms": {}}
                print(f"  [{task}] Cosmic Ray hidden pool: {total_cr} mutants", flush=True)
                for label, (src_bytes, s_bytes) in task_suites.items():
                    if label == "Pynguin_0.48":
                        with tempfile.TemporaryDirectory() as tp:
                            dp = Path(tp)
                            (dp / "subject.py").write_bytes(fixed_typed)
                            (dp / "test_suite.py").write_bytes(s_bytes)
                            p_sess, _ = init_cosmic_ray_session(dp, "subject", "test_suite.py", use_pytest=True)
                            sc = score_cosmic_ray(fixed_typed, "subject", p_sess, s_bytes, use_pytest=True)
                    else:
                        sc = score_cosmic_ray(src_bytes, "subject", base_session, s_bytes)
                    quix_cr[task]["arms"][label] = sc
                    print(
                        f"    {label:18s}: CR={sc.get('killed')}/{sc.get('total')} ({sc.get('score_pct')}%) "
                        f"line={sc.get('coverage', {}).get('line_pct')}% branch={sc.get('coverage', {}).get('branch_pct')}%",
                        flush=True,
                    )
            out["quixbugs_cosmic_ray_oracle"] = quix_cr
            out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nSaved complete {out_file}")


if __name__ == "__main__":
    main()
