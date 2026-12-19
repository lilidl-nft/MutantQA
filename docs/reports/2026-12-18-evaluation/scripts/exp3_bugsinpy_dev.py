"""Track 3A: BugsInPy Development Panel (8 real defects x 3 seeds = 24 trials) + tqdm #9 Locality Control.

Reproduces and extends the 8-bug BugsInPy panel (tqdm #2, #9; youtube-dl #11, #13, #27, #29, #33, #35)
against full upstream Git archives using double-replay in fresh subprocesses.
Tests LIVE end-to-end ADR-011..014 flags on CURRENT (0473a80) vs B1 (0c22598), Random10, Matched,
Hypothesis_10, and Hypothesis_50.
"""

import ast
import hashlib
import importlib.metadata
import io
import json
import platform
import random
import re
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
BUGSINPY_REPO = EVAL_DIR / "repos/BugsInPy"
TQDM_REPO = EVAL_DIR / "repos/tqdm.git"
YTDL_REPO = EVAL_DIR / "repos/youtube-dl.git"
OUT_DIR = EVAL_DIR / "results"
BUGSINPY_SHA = "11c5f1eea954a42132cfd06bf257766a7963e0fd"

REVISIONS = {
    "B1": "0c225981a5e7bf9ee3c33e126b1e19f834c9e383",
    "CURRENT": "0473a803e3ec859b6d35e9d6555602f11396a16e",
}

SEEDS = (42, 43, 44)
DEV_TASKS = [
    ("tqdm", 2, "tqdm.std", "format_meter", True),
    ("tqdm", 9, "tqdm._tqdm", "format_sizeof", False),
    ("youtube-dl", 11, "youtube_dl.utils", "str_to_int", False),
    ("youtube-dl", 13, "youtube_dl.utils", "urljoin", False),
    ("youtube-dl", 27, "youtube_dl.utils", "parse_dfxp_time_expr", False),
    ("youtube-dl", 29, "youtube_dl.utils", "unified_strdate", False),
    ("youtube-dl", 33, "youtube_dl.utils", "parse_iso8601", False),
    ("youtube-dl", 35, "youtube_dl.utils", "unified_strdate", False),
]

# Exact prior dev-set adapter (resampling mutate, matching validation/panel.py & history_adapter.py)
DEV_ADAPTER = textwrap.dedent('''\
FUNCTION = {fn!r}
SUBJECT = "subject.py"
TESTS = {{}}
MUTATE_LOCALITY = "resampling"


def generate(rng):
    if FUNCTION == "format_meter":
        total = rng.randint(1, 500)
        return [rng.randint(0, total), total, rng.randint(1, 500), rng.choice([None, 0, 60, 80])]
    if FUNCTION == "format_sizeof":
        return [rng.randint(1, 10000)]
    if FUNCTION == "str_to_int":
        n = rng.randrange(1000000)
        return [rng.choice([str(n), f"{{n:,}}", f"{{n:,}}".replace(",", "."), n])]
    if FUNCTION == "urljoin":
        base = rng.choice(["https://example.org/", "//example.org/", None, ""])
        path = rng.choice(["a", "/a", "//example.net", "https://example.net", "../a", "http://example.net", "ftp://example.net", ""])
        return [base, path]
    if FUNCTION == "parse_dfxp_time_expr":
        n = rng.randrange(1000000)
        clock = f"{{n % 24:02}}:{{n % 60:02}}:{{n // 60 % 60:02}}"
        return [rng.choice([None, "", str(n), str(n) + "s", clock, clock + ".50", clock + ":50"])]
    y, m, d = rng.randint(1990, 2021), rng.randint(1, 12), rng.randint(1, 28)
    clock = f"{{rng.randrange(24):02}}:{{rng.randrange(60):02}}:{{rng.randrange(60):02}}"
    date = f"{{y}}-{{m:02}}-{{d:02}}"
    if FUNCTION == "parse_iso8601":
        return [date + "T" + clock + rng.choice(["", ".501", ".1234"]) + rng.choice(["Z", "+01:00", "-0500"])]
    short = f"{{d:02}}/{{m:02}}/{{y}}"
    return [rng.choice(["unknown", date, short, short + " " + clock, short + " " + clock + " +0100", date + "T" + clock + "Z", date + " " + clock])]


def mutate(case, rng):
    return generate(rng)
''')

TQDM9_LOCAL_ADAPTER = textwrap.dedent('''\
FUNCTION = "format_sizeof"
SUBJECT = "subject.py"
TESTS = {}
MUTATE_LOCALITY = "local"

def generate(rng):
    return [rng.randint(1, 10000)]

def mutate(case, rng):
    step = rng.choice([-1000, -100, -10, -1, 1, 10, 100, 1000])
    return [max(1, min(10000, case[0] + step))]
''')

REPLAY_DRIVER = textwrap.dedent('''\
import importlib, json
module, fn_name, is_tqdm_method, arms = json.load(open("inputs.json"))
mod = importlib.import_module(module)
fn = getattr(mod.tqdm, fn_name) if is_tqdm_method else getattr(mod, fn_name)

def outcome(args):
    try:
        return ["value", fn(*args)]
    except Exception as exc:
        return ["exception", type(exc).__name__]

print(json.dumps({k: [outcome(a) for a in v] for k, v in arms.items()}, allow_nan=False))
''')


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def extract_rev(repo: Path, rev: str, dest: Path) -> None:
    raw = git(repo, "archive", "--format=zip", rev)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        zf.extractall(dest)


def get_bug_revs(project: str, n: int) -> tuple[str, str]:
    info = git(BUGSINPY_REPO, "show", f"{BUGSINPY_SHA}:projects/{project}/bugs/{n}/bug.info").decode()
    fixed = re.search(r'fixed_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
    buggy = re.search(r'buggy_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
    return fixed, buggy


def prepare_subject(tree: Path, project: str, n: int, module: str, fn_name: str) -> str:
    path = tree / (module.replace(".", "/") + ".py")
    src = path.read_text()
    (node,) = [v for v in ast.walk(ast.parse(src)) if isinstance(v, ast.FunctionDef) and v.name == fn_name]
    source = ast.get_source_segment(src, node) + "\n"
    if n == 2:
        source = (
            "from tqdm.std import tqdm, FormatReplace, _unicode, Bar, disp_len, _is_ascii, disp_trim\n"
            + source
        )
    elif project == "youtube-dl":
        source = (
            "import calendar, datetime, email.utils, re, urllib.parse as compat_urlparse\n"
            "compat_str = str\n"
            + source
        )
    return source


def replay_full_archive(repo: Path, rev: str, module: str, fn_name: str, is_tqdm_method: bool, arms: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        extract_rev(repo, rev, d)
        (d / "inputs.json").write_text(json.dumps([module, fn_name, is_tqdm_method, arms]))
        r1 = json.loads(subprocess.check_output([sys.executable, "-B", "-W", "ignore", "-c", REPLAY_DRIVER], cwd=str(d), timeout=30))
        r2 = json.loads(subprocess.check_output([sys.executable, "-B", "-W", "ignore", "-c", REPLAY_DRIVER], cwd=str(d), timeout=30))
        if r1 != r2:
            raise RuntimeError(f"Unstable replay on {rev} {fn_name}")
        return r1


def generate_hypothesis_dev(fn_name: str, seed: int, n_examples: int) -> tuple[list[list], float]:
    from hypothesis import HealthCheck, given, seed as hyp_seed, settings, strategies as st

    if fn_name == "format_meter":
        strat = st.integers(min_value=1, max_value=500).flatmap(
            lambda total: st.tuples(
                st.integers(min_value=0, max_value=total),
                st.just(total),
                st.integers(min_value=1, max_value=500),
                st.sampled_from([None, 0, 60, 80]),
            )
        )
    elif fn_name == "format_sizeof":
        strat = st.tuples(st.integers(min_value=1, max_value=10000))
    elif fn_name == "str_to_int":
        strat = st.tuples(
            st.one_of(
                st.integers(min_value=0, max_value=999999),
                st.integers(min_value=0, max_value=999999).map(str),
                st.integers(min_value=0, max_value=999999).map(lambda n: f"{n:,}"),
                st.integers(min_value=0, max_value=999999).map(lambda n: f"{n:,}".replace(",", ".")),
            )
        )
    elif fn_name == "urljoin":
        strat = st.tuples(
            st.sampled_from(["https://example.org/", "//example.org/", None, ""]),
            st.sampled_from(["a", "/a", "//example.net", "https://example.net", "../a", "http://example.net", "ftp://example.net", ""]),
        )
    elif fn_name == "parse_dfxp_time_expr":
        clock_st = st.tuples(st.integers(0, 23), st.integers(0, 59), st.integers(0, 59)).map(
            lambda t: f"{t[0]:02}:{t[1]:02}:{t[2]:02}"
        )
        strat = st.tuples(
            st.one_of(
                st.sampled_from([None, ""]),
                st.integers(0, 999999).map(str),
                st.integers(0, 999999).map(lambda n: f"{n}s"),
                clock_st,
                clock_st.map(lambda c: c + ".50"),
                clock_st.map(lambda c: c + ":50"),
            )
        )
    elif fn_name == "parse_iso8601":
        strat = st.tuples(
            st.integers(1990, 2021), st.integers(1, 12), st.integers(1, 28),
            st.integers(0, 23), st.integers(0, 59), st.integers(0, 59),
            st.sampled_from(["", ".501", ".1234"]),
            st.sampled_from(["Z", "+01:00", "-0500"]),
        ).map(lambda t: (f"{t[0]}-{t[1]:02}-{t[2]:02}T{t[3]:02}:{t[4]:02}:{t[5]:02}{t[6]}{t[7]}",))
    elif fn_name == "unified_strdate":
        strat = st.tuples(
            st.integers(1990, 2021), st.integers(1, 12), st.integers(1, 28),
            st.integers(0, 23), st.integers(0, 59), st.integers(0, 59),
            st.integers(0, 6),
        ).map(lambda t: (
            [
                "unknown",
                f"{t[0]}-{t[1]:02}-{t[2]:02}",
                f"{t[2]:02}/{t[1]:02}/{t[0]}",
                f"{t[2]:02}/{t[1]:02}/{t[0]} {t[3]:02}:{t[4]:02}:{t[5]:02}",
                f"{t[2]:02}/{t[1]:02}/{t[0]} {t[3]:02}:{t[4]:02}:{t[5]:02} +0100",
                f"{t[0]}-{t[1]:02}-{t[2]:02}T{t[3]:02}:{t[4]:02}:{t[5]:02}Z",
                f"{t[0]}-{t[1]:02}-{t[2]:02} {t[3]:02}:{t[4]:02}:{t[5]:02}",
            ][t[6]],
        ))
    else:
        raise ValueError(fn_name)

    collected = []
    seen = set()
    t0 = time.perf_counter()

    @hyp_seed(seed)
    @settings(max_examples=n_examples * 3, database=None, deadline=None, suppress_health_check=list(HealthCheck))
    @given(strat)
    def collect(vals):
        if len(collected) >= n_examples:
            return
        lst = list(vals)
        k = json.dumps(lst)
        if k not in seen:
            seen.add(k)
            collected.append(lst)

    collect()
    return collected, round(time.perf_counter() - t0, 4)


def run_hunt(engine_tree: Path, work_dir: Path, seed: int, budget: int, extra_args: list[str]) -> dict:
    cmd = [
        sys.executable, "-B",
        str(engine_tree / "skills/kill-mutants/scripts/hunt.py"),
        "adapter.py",
        "--jobs", "4",
        "--budget", str(budget),
        "--seed", str(seed),
        "--timeout", "1",
        *extra_args,
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, timeout=120)
    wall_s = round(time.perf_counter() - t0, 4)
    if proc.returncode not in (0, 1, 2):
        raise RuntimeError(f"hunt failed {extra_args}: {proc.stderr[-300:]}")
    data = json.loads(proc.stdout)
    gen = [g["case"] for g in data.get("generated_tests", [])]
    sup = [s["case"] for s in data.get("supplemental_tests", [])]
    return {
        "wall_s": wall_s,
        "cases": gen + sup,
        "generated_count": len(gen),
        "supplemental_count": len(sup),
        "mutants": data.get("mutants"),
        "killed_after": data.get("killed_after"),
        "incomplete": bool(data.get("incomplete")),
        "incomplete_mutants": len(data.get("incomplete") or []),
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("fast", "tqdm2", "all"), default="all")
    cli = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    adapter_sha = hashlib.sha256(DEV_ADAPTER.encode()).hexdigest()
    partial_path = OUT_DIR / "exp3a_bugsinpy_dev.partial.json"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        engines = {}
        d = tmp_path / "CURRENT"
        d.mkdir()
        extract_rev(REPO, REVISIONS["CURRENT"], d)
        engines["CURRENT"] = d

        arm_names = [
            "MutantQA_CUR_anneal",
            "MutantQA_CUR_no_share",
            "MutantQA_CUR_sup_novel",
            "MutantQA_CUR_sup_novel_noshare",
            "MutantQA_CUR_sup_random",
            "MutantQA_CUR_ops_all",
            "Random10",
            "Matched",
            "Hypothesis_10",
            "Hypothesis_50",
        ]

        rows = []
        done_keys = set()
        if partial_path.exists():
            rows = json.loads(partial_path.read_text()).get("rows", [])
            done_keys = {(r["project"], r["bug_id"]) for r in rows}
            print(f"Resuming Track 3A with {len(rows)} rows ({len(done_keys)} bugs done)", flush=True)

        for project, n, module, fn_name, is_tqdm_method in DEV_TASKS:
            if (project, n) in done_keys:
                continue
            if cli.mode == "fast" and (project, n) == ("tqdm", 2):
                continue
            if cli.mode == "tqdm2" and (project, n) != ("tqdm", 2):
                continue
            repo = TQDM_REPO if project == "tqdm" else YTDL_REPO
            fixed_rev, buggy_rev = get_bug_revs(project, n)
            arm_cases = {}
            arm_meta = {}

            with tempfile.TemporaryDirectory() as work:
                w = Path(work)
                extract_rev(repo, fixed_rev, w)
                src = prepare_subject(w, project, n, module, fn_name)
                (w / "subject.py").write_text(src)
                (w / "adapter.py").write_text(DEV_ADAPTER.format(fn=fn_name))
                ns = {}
                exec(DEV_ADAPTER.format(fn=fn_name), ns)
                gen_fn = ns["generate"]

                for seed in SEEDS:
                    spec = [
                        ("MutantQA_CUR_anneal", engines["CURRENT"], ["--search", "anneal"]),
                        ("MutantQA_CUR_no_share", engines["CURRENT"], ["--search", "anneal", "--no-witness-sharing"]),
                        ("MutantQA_CUR_sup_novel", engines["CURRENT"], ["--search", "anneal", "--supplemental", "novel"]),
                        ("MutantQA_CUR_sup_novel_noshare", engines["CURRENT"], ["--search", "anneal", "--no-witness-sharing", "--supplemental", "novel"]),
                        ("MutantQA_CUR_sup_random", engines["CURRENT"], ["--search", "anneal", "--supplemental", "random"]),
                        ("MutantQA_CUR_ops_all", engines["CURRENT"], ["--search", "anneal", "--operators", "all"]),
                    ]
                    cur_count = 1
                    for arm_name, eng, extra in spec:
                        res = run_hunt(eng, w, seed, budget=100, extra_args=extra)
                        key = f"{arm_name}|{seed}"
                        arm_cases[key] = res["cases"]
                        arm_meta[key] = res
                        if arm_name == "MutantQA_CUR_anneal":
                            cur_count = max(1, len(res["cases"]))

                    rng = random.Random(seed)
                    t0 = time.perf_counter()
                    draws = [gen_fn(rng) for _ in range(max(10, cur_count))]
                    dt = round(time.perf_counter() - t0, 4)
                    arm_cases[f"Random10|{seed}"] = draws[:10]
                    arm_meta[f"Random10|{seed}"] = {"wall_s": dt, "generated_count": 10, "supplemental_count": 0}
                    arm_cases[f"Matched|{seed}"] = draws[:cur_count]
                    arm_meta[f"Matched|{seed}"] = {"wall_s": dt, "generated_count": cur_count, "supplemental_count": 0}

                    for h_label, n_ex in (("Hypothesis_10", 10), ("Hypothesis_50", 50)):
                        hc, ht = generate_hypothesis_dev(fn_name, seed, n_ex)
                        arm_cases[f"{h_label}|{seed}"] = hc
                        arm_meta[f"{h_label}|{seed}"] = {"wall_s": ht, "generated_count": len(hc), "supplemental_count": 0}

            # Replay all arms twice on FULL fixed & buggy archives
            fixed_out = replay_full_archive(repo, fixed_rev, module, fn_name, is_tqdm_method, arm_cases)
            buggy_out = replay_full_archive(repo, buggy_rev, module, fn_name, is_tqdm_method, arm_cases)

            for seed in SEEDS:
                line_bits = []
                for arm_name in arm_names:
                    key = f"{arm_name}|{seed}"
                    cases = arm_cases[key]
                    f_res, b_res = fixed_out[key], buggy_out[key]
                    hits = [
                        {"args": c, "fixed": f, "buggy": b}
                        for c, f, b in zip(cases, f_res, b_res)
                        if f[0] == "value" and f != b
                    ]
                    meta = arm_meta[key]
                    rows.append({
                        "project": project,
                        "bug_id": n,
                        "task": f"{project}#{n}:{fn_name}",
                        "seed": seed,
                        "arm": arm_name,
                        "hit": bool(hits),
                        "cases_count": len(cases),
                        "unique_cases": len({json.dumps(c) for c in cases}),
                        "supplemental_count": meta.get("supplemental_count", 0),
                        "wall_s": meta["wall_s"],
                        "mutants": meta.get("mutants"),
                        "killed_after": meta.get("killed_after"),
                        "example_hit": hits[:1],
                    })
                    line_bits.append(f"{arm_name.replace('MutantQA_', 'M_')}={int(bool(hits))}")
                print(f"[{project}#{n:2d} {fn_name:20s} s={seed}] " + " ".join(line_bits), flush=True)
            partial_path.write_text(json.dumps({"rows": rows}, indent=2) + "\n")

        if len({(r["project"], r["bug_id"]) for r in rows}) < len(DEV_TASKS):
            print("Saved partial Track 3A checkpoint; run remaining mode to finalize.", flush=True)
            return

        # Locality control on tqdm #9 (budget=500, local vs resampling mutate)
        print("\n=== tqdm #9 Locality Control (budget=500, local step vs resampling) ===", flush=True)
        fixed9, buggy9 = get_bug_revs("tqdm", 9)
        loc_cases = {}
        loc_meta = {}
        with tempfile.TemporaryDirectory() as work:
            w = Path(work)
            extract_rev(TQDM_REPO, fixed9, w)
            (w / "subject.py").write_text(prepare_subject(w, "tqdm", 9, "tqdm._tqdm", "format_sizeof"))
            for loc_name, adapter_src in (("resampling", DEV_ADAPTER.format(fn="format_sizeof")), ("local", TQDM9_LOCAL_ADAPTER)):
                (w / "adapter.py").write_text(adapter_src)
                for mode in ("random", "anneal", "genetic"):
                    for seed in SEEDS:
                        res = run_hunt(engines["CURRENT"], w, seed, budget=500, extra_args=["--search", mode])
                        k = f"{loc_name}_{mode}|{seed}"
                        loc_cases[k] = res["cases"]
                        loc_meta[k] = res
        f9 = replay_full_archive(TQDM_REPO, fixed9, "tqdm._tqdm", "format_sizeof", False, loc_cases)
        b9 = replay_full_archive(TQDM_REPO, buggy9, "tqdm._tqdm", "format_sizeof", False, loc_cases)
        locality_rows = []
        for k, cases in loc_cases.items():
            arm, seed = k.split("|")
            hits = [c for c, f, b in zip(cases, f9[k], b9[k]) if f[0] == "value" and f != b]
            locality_rows.append({
                "arm": arm,
                "seed": int(seed),
                "hit": bool(hits),
                "cases_count": len(cases),
                "wall_s": loc_meta[k]["wall_s"],
                "killed_after": loc_meta[k]["killed_after"],
                "mutants": loc_meta[k]["mutants"],
            })
        for arm in ("resampling_random", "resampling_anneal", "resampling_genetic", "local_random", "local_anneal", "local_genetic"):
            sub = [r for r in locality_rows if r["arm"] == arm]
            print(f"  {arm:20s}: {sum(r['hit'] for r in sub)}/3 hits | med_wall={statistics.median(r['wall_s'] for r in sub):.3f}s", flush=True)

        # Summary & Jaccard
        summary = {}
        trial_sets = {}
        for arm in arm_names:
            sub = [r for r in rows if r["arm"] == arm]
            hits = [r for r in sub if r["hit"]]
            u_tasks = sorted({r["task"] for r in hits})
            trial_sets[arm] = {(r["task"], r["seed"]) for r in hits}
            walls = sorted(r["wall_s"] for r in sub)
            summary[arm] = {
                "trials": len(sub),
                "trial_hits": len(hits),
                "unique_defects": len(u_tasks),
                "total_defects": len(DEV_TASKS),
                "unique_defect_list": u_tasks,
                "median_wall_s": round(statistics.median(walls), 4),
                "p95_wall_s": round(walls[min(len(walls) - 1, int(0.95 * len(walls)))], 4),
                "total_cases": sum(r["cases_count"] for r in sub),
                "total_supplemental": sum(r["supplemental_count"] for r in sub),
            }

        jaccard = {}
        for a in arm_names:
            jaccard[a] = {}
            for b in arm_names:
                u = trial_sets[a] | trial_sets[b]
                jaccard[a][b] = round(len(trial_sets[a] & trial_sets[b]) / len(u), 4) if u else None

        out = {
            "track": "T3A_bugsinpy_dev_8",
            "python": sys.version,
            "platform": platform.platform(),
            "bugsinpy_sha": BUGSINPY_SHA,
            "revisions": REVISIONS,
            "adapter_sha256": adapter_sha,
            "summary": summary,
            "jaccard_trials": jaccard,
            "locality_control_tqdm9": locality_rows,
            "rows": rows,
        }
        out_file = OUT_DIR / "exp3a_bugsinpy_dev.json"
        out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nSaved {out_file}")
        for arm in arm_names:
            s = summary[arm]
            print(
                f"  {arm:32s} unique={s['unique_defects']}/{s['total_defects']} "
                f"trials={s['trial_hits']:2d}/{s['trials']} cases={s['total_cases']:3d} "
                f"sup={s['total_supplemental']:2d} med_t={s['median_wall_s']:.3f}s"
            )


if __name__ == "__main__":
    main()
