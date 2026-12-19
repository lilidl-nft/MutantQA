"""Track 1: Internal Control & Ablation on examples/agentic/checkout.py.

Compares pinned revisions:
  - B0: 338e2b7a49704c163949d4903b71df6de3c4abdb
  - B1: 0c225981a5e7bf9ee3c33e126b1e19f834c9e383
  - CURRENT: 0473a803e3ec859b6d35e9d6555602f11396a16e

Measures wall time, CPU time, peak child RSS, kills, generated tests,
evaluations, cache hits, and witness-sharing skips across paired seeds 42-44.
"""

import io
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

REPO = Path("/home/antigravity/lilidl-nft/MutantQA")
OUT_DIR = Path(__file__).resolve().parent / "results"
SEEDS = (42, 43, 44)
BUDGET = 500

REVISIONS = {
    "B0": "338e2b7a49704c163949d4903b71df6de3c4abdb",
    "B1": "0c225981a5e7bf9ee3c33e126b1e19f834c9e383",
    "CURRENT": "0473a803e3ec859b6d35e9d6555602f11396a16e",
}


def extract_rev(rev: str, dest: Path) -> None:
    raw = subprocess.check_output(["git", "-C", str(REPO), "archive", "--format=zip", rev])
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        zf.extractall(dest)


def run_timed(cmd: list[str], cwd: Path, timeout: int = 120) -> dict:
    start = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Use os.wait4 to get exact child resource usage
    stdout_chunks = []
    stderr_chunks = []
    try:
        out, err = proc.communicate(timeout=timeout)
        elapsed = time.perf_counter() - start
        return {
            "returncode": proc.returncode,
            "wall_s": round(elapsed, 4),
            "stdout": out,
            "stderr": err,
        }
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return {
            "returncode": None,
            "wall_s": round(time.perf_counter() - start, 4),
            "stdout": out,
            "stderr": err,
        }


def run_timed_with_rusage(cmd: list[str], cwd: Path, timeout: int = 120) -> dict:
    # Wrap with /usr/bin/time -f if available, else plain Popen
    time_bin = "/usr/bin/time"
    use_time = os.path.exists(time_bin)
    if use_time:
        with tempfile.NamedTemporaryFile("w+", delete=False) as tf:
            tfile = tf.name
        full_cmd = [time_bin, "-o", tfile, "-f", "%U %S %M", *cmd]
    else:
        tfile = None
        full_cmd = cmd
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            full_cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed = time.perf_counter() - start
        cpu_user = cpu_sys = max_rss_kb = None
        if tfile and os.path.exists(tfile):
            txt = Path(tfile).read_text().strip().splitlines()
            if txt:
                parts = txt[-1].split()
                if len(parts) == 3:
                    cpu_user, cpu_sys, max_rss_kb = float(parts[0]), float(parts[1]), int(parts[2])
            os.unlink(tfile)
        return {
            "returncode": proc.returncode,
            "wall_s": round(elapsed, 4),
            "cpu_s": round((cpu_user or 0.0) + (cpu_sys or 0.0), 4) if cpu_user is not None else None,
            "max_rss_kb": max_rss_kb,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except subprocess.TimeoutExpired:
        if tfile and os.path.exists(tfile):
            os.unlink(tfile)
        return {
            "returncode": None,
            "wall_s": round(time.perf_counter() - start, 4),
            "cpu_s": None,
            "max_rss_kb": None,
            "stdout": "",
            "stderr": "TIMEOUT",
        }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    arms = [
        # (label, rev_key, search, extra_args)
        ("B0_none", "B0", "none", ["--jobs", "1"]),
        ("B0_random", "B0", "random", ["--jobs", "1"]),
        ("B0_anneal", "B0", "anneal", ["--jobs", "1"]),
        ("B0_genetic", "B0", "genetic", ["--jobs", "1"]),
        ("B1_none", "B1", "none", ["--jobs", "1"]),
        ("B1_random", "B1", "random", ["--jobs", "1"]),
        ("B1_anneal", "B1", "anneal", ["--jobs", "1"]),
        ("B1_genetic", "B1", "genetic", ["--jobs", "1"]),
        ("CUR_none", "CURRENT", "none", ["--jobs", "1"]),
        ("CUR_random", "CURRENT", "random", ["--jobs", "1"]),
        ("CUR_anneal", "CURRENT", "anneal", ["--jobs", "1"]),
        ("CUR_genetic", "CURRENT", "genetic", ["--jobs", "1"]),
        ("CUR_anneal_isolate", "CURRENT", "anneal", ["--jobs", "1", "--isolate-process"]),
        ("CUR_anneal_no_cache", "CURRENT", "anneal", ["--jobs", "1", "--no-cache"]),
        ("CUR_anneal_no_share", "CURRENT", "anneal", ["--jobs", "1", "--no-witness-sharing"]),
        ("CUR_anneal_pool_only", "CURRENT", "anneal", ["--jobs", "1", "--no-cache", "--no-witness-sharing"]),
        ("CUR_anneal_sup_novel", "CURRENT", "anneal", ["--jobs", "1", "--supplemental", "novel"]),
        ("CUR_anneal_sup_random", "CURRENT", "anneal", ["--jobs", "1", "--supplemental", "random"]),
        ("CUR_anneal_ops_all", "CURRENT", "anneal", ["--jobs", "1", "--operators", "all"]),
        ("CUR_anneal_jobs4", "CURRENT", "anneal", ["--jobs", "4"]),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        trees = {}
        for k, sha in REVISIONS.items():
            d = tmp_path / k
            d.mkdir()
            extract_rev(sha, d)
            trees[k] = d

        # Warmup once on CURRENT so OS filesystem cache is warm before timing
        run_timed_with_rusage(
            [
                sys.executable, "-B",
                str(trees["CURRENT"] / "skills/kill-mutants/scripts/hunt.py"),
                str(trees["CURRENT"] / "examples/agentic/kill_checkout.py"),
                "--search", "none", "--jobs", "1", "--seed", "42",
            ],
            trees["CURRENT"],
        )

        rows = []
        for seed in SEEDS:
            order = list(arms)
            random.Random(seed * 997).shuffle(order)
            for label, rev_key, search, extra in order:
                tree = trees[rev_key]
                cmd = [
                    sys.executable, "-B",
                    str(tree / "skills/kill-mutants/scripts/hunt.py"),
                    str(tree / "examples/agentic/kill_checkout.py"),
                    "--search", search,
                    "--budget", str(BUDGET),
                    "--seed", str(seed),
                    *extra,
                ]
                res = run_timed_with_rusage(cmd, tree, timeout=120)
                if res["returncode"] not in (0, 1):
                    raise RuntimeError(f"Failed {label} seed={seed}: {res['stderr']}")
                data = json.loads(res["stdout"])
                results_list = data.get("results", [])
                evals = sum(r.get("evaluations", 0) for r in results_list)
                cache_hits = sum(r.get("cache_hits", 0) for r in results_list)
                witness_skips = sum(1 for r in results_list if r.get("killed_by_witness") or r.get("search") == "witness")
                gen_tests = data.get("generated_tests", [])
                sup_tests = data.get("supplemental_tests", [])
                row = {
                    "label": label,
                    "revision_key": rev_key,
                    "revision_sha": REVISIONS[rev_key],
                    "search": search,
                    "extra_args": extra,
                    "seed": seed,
                    "wall_s": res["wall_s"],
                    "cpu_s": res["cpu_s"],
                    "max_rss_kb": res["max_rss_kb"],
                    "mutants": data.get("mutants"),
                    "killed_before": data.get("killed_before"),
                    "killed_after": data.get("killed_after"),
                    "score_before": data.get("score_before"),
                    "score_after": data.get("score_after"),
                    "generated_count": len(gen_tests),
                    "supplemental_count": len(sup_tests),
                    "evaluations": evals,
                    "cache_hits": cache_hits,
                    "witness_skips": witness_skips,
                    "incomplete": bool(data.get("incomplete", False)),
                }
                rows.append(row)
                print(
                    f"[seed={seed}] {label:24s} wall={row['wall_s']:6.3f}s "
                    f"kills={row['killed_after']}/{row['mutants']} "
                    f"gen={row['generated_count']} sup={row['supplemental_count']} "
                    f"evals={row['evaluations']} cache={row['cache_hits']} skips={row['witness_skips']}",
                    flush=True,
                )

        # Aggregate summary by label
        summary = {}
        for label, *_ in arms:
            sub = [r for r in rows if r["label"] == label]
            walls = [r["wall_s"] for r in sub]
            cpus = [r["cpu_s"] for r in sub if r["cpu_s"] is not None]
            rss = [r["max_rss_kb"] for r in sub if r["max_rss_kb"] is not None]
            summary[label] = {
                "n": len(sub),
                "median_wall_s": round(statistics.median(walls), 4),
                "min_wall_s": round(min(walls), 4),
                "max_wall_s": round(max(walls), 4),
                "median_cpu_s": round(statistics.median(cpus), 4) if cpus else None,
                "max_rss_kb": max(rss) if rss else None,
                "mutants": sub[0]["mutants"],
                "median_killed_after": statistics.median(r["killed_after"] for r in sub),
                "median_generated": statistics.median(r["generated_count"] for r in sub),
                "median_supplemental": statistics.median(r["supplemental_count"] for r in sub),
                "median_evaluations": statistics.median(r["evaluations"] for r in sub),
                "median_cache_hits": statistics.median(r["cache_hits"] for r in sub),
                "median_witness_skips": statistics.median(r["witness_skips"] for r in sub),
            }

        out = {
            "track": "T1_checkout_control_ablation",
            "python": sys.version,
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "revisions": REVISIONS,
            "seeds": list(SEEDS),
            "budget": BUDGET,
            "summary": summary,
            "rows": rows,
        }
        out_file = OUT_DIR / "exp1_checkout.json"
        out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nSaved {out_file}")


if __name__ == "__main__":
    main()
