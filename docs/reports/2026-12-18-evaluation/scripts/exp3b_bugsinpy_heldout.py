"""Track 3B: BugsInPy Held-Out Unseen Projects (httpie, cookiecutter, thefuck).

Strict anti-leakage protocol:
  - Adapters and generators authored ONLY from fixed function signatures,
    docstrings, and types without inspecting bug diffs or faulty revisions.
  - Adapter source SHA-256 frozen and logged prior to running any arm.
  - Mutants generated strictly on the real upstream function/class AST via
    `--function <target>`, never on the thin JSON-bridging wrapper.
  - Double-replay grading in fresh subprocesses against fixed and buggy
    revisions extracted from upstream Git archives.
"""

import ast
import hashlib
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
OUT_DIR = EVAL_DIR / "results"
BUGSINPY_SHA = "11c5f1eea954a42132cfd06bf257766a7963e0fd"

REVISIONS = {
    "B1": "0c225981a5e7bf9ee3c33e126b1e19f834c9e383",
    "CURRENT": "0473a803e3ec859b6d35e9d6555602f11396a16e",
}

SEEDS = (42, 43, 44)
BUDGET = 150

# Held-out unseen bugs across 3 projects never seen during MutantQA development.
# Each entry specifies: project, bug_id, source_file, target_ast_name, mutate_locality
HELDOUT_TASKS = [
    {
        "id": "httpie#1:trim_filename",
        "project": "httpie",
        "bug_id": 1,
        "repo": "httpie.git",
        "file": "httpie/downloads.py",
        "target_ast": "trim_filename",
        "mutate_locality": "local",
    },
    {
        "id": "httpie#3:Session.update_headers",
        "project": "httpie",
        "bug_id": 3,
        "repo": "httpie.git",
        "file": "httpie/sessions.py",
        "target_ast": "Session",
        "mutate_locality": "local",
    },
    {
        "id": "httpie#5:KeyValueType",
        "project": "httpie",
        "bug_id": 5,
        "repo": "httpie.git",
        "file": "httpie/cli.py",
        "target_ast": "KeyValueType",
        "mutate_locality": "local",
    },
    {
        "id": "cookiecutter#1:generate_context",
        "project": "cookiecutter",
        "bug_id": 1,
        "repo": "cookiecutter.git",
        "file": "cookiecutter/generate.py",
        "target_ast": "generate_context",
        "mutate_locality": "local",
    },
    {
        "id": "thefuck#1:pip_unknown_command",
        "project": "thefuck",
        "bug_id": 1,
        "repo": "thefuck.git",
        "file": "thefuck/rules/pip_unknown_command.py",
        "target_ast": "get_new_command",
        "mutate_locality": "local",
    },
    {
        "id": "thefuck#7:php_s",
        "project": "thefuck",
        "bug_id": 7,
        "repo": "thefuck.git",
        "file": "thefuck/rules/php_s.py",
        "target_ast": "match",
        "mutate_locality": "local",
    },
    {
        "id": "thefuck#9:git_push",
        "project": "thefuck",
        "bug_id": 9,
        "repo": "thefuck.git",
        "file": "thefuck/rules/git_push.py",
        "target_ast": "get_new_command",
        "mutate_locality": "local",
    },
    {
        "id": "thefuck#10:man",
        "project": "thefuck",
        "bug_id": 10,
        "repo": "thefuck.git",
        "file": "thefuck/rules/man.py",
        "target_ast": "get_new_command",
        "mutate_locality": "local",
    },
]

# Frozen generic adapters derived strictly from fixed signatures/docstrings (SHA-256 logged).
HELDOUT_ADAPTER = textwrap.dedent('''\
"""Frozen anti-leakage adapters for held-out BugsInPy targets."""
TASK_ID = {task_id!r}
SUBJECT = "subject.py"
FUNCTION = "entry"
TESTS = {{}}
MUTATE_LOCALITY = "local"


def generate(rng):
    if TASK_ID == "httpie#1:trim_filename":
        stems = ["a", "file", "report_2026", "very_long_archive_name_example", "noext", "a.b.c"]
        exts = ["", ".txt", ".tar.gz", ".html", ".json", ".py"]
        fn = rng.choice(stems) + rng.choice(exts)
        max_len = rng.randint(1, 20)
        return [fn, max_len]
    if TASK_ID == "httpie#3:Session.update_headers":
        names = ["Accept", "User-Agent", "Content-Type", "If-None-Match", "Cookie", "X-Custom", "Host", "Authorization"]
        vals = [None, "HTTPie/0.9.2", "Mozilla/5.0", "application/json", "text/plain", "secret", "example.com"]
        k = rng.randint(1, 4)
        d = {{rng.choice(names): rng.choice(vals) for _ in range(k)}}
        return [d]
    if TASK_ID == "httpie#5:KeyValueType":
        keys = ["foo", "a", "Content-Type", "x\\\\=y", "a\\\\:b", "k1", ""]
        seps = ["=", ":", "==", ":=", "@"]
        vals = ["bar", "123", "a=b", "c:d", "x\\\\=y", ""]
        return [rng.choice(keys) + rng.choice(seps) + rng.choice(vals)]
    if TASK_ID == "cookiecutter#1:generate_context":
        base = {{"project_name": "Demo", "version": "0.1", "license": ["MIT", "BSD", "GPL"]}}
        ov_keys = ["project_name", "version", "license", "unknown_var"]
        ov_vals = ["MyApp", "2.0", "BSD", "Apache", "MIT", 123, ["a", "b"]]
        d_ctx = {{rng.choice(ov_keys): rng.choice(ov_vals)}} if rng.random() < 0.7 else {{}}
        e_ctx = {{rng.choice(ov_keys): rng.choice(ov_vals)}} if rng.random() < 0.7 else {{}}
        return [base, d_ctx, e_ctx]
    if TASK_ID == "thefuck#1:pip_unknown_command":
        bad = rng.choice(["instll", "uninstll", "frez", "serch", "shw"])
        good = rng.choice(["install", "uninstall", "freeze", "search", "show"])
        exe = rng.choice(["pip", "pip3", "sudo pip"])
        extra = rng.choice(["", " requests", " -r req.txt"])
        script = f"{{exe}} {{bad}}{{extra}}"
        out = f'ERROR: unknown command "{{bad}}" - maybe you meant "{{good}}"'
        return [script, out]
    if TASK_ID == "thefuck#7:php_s":
        flags = rng.choice(["-s", "-S", "-v", "-s localhost:8000", "index.php -s", "-f file.php"])
        exe = rng.choice(["php", "php7", "python"])
        return [f"{{exe}} {{flags}}"]
    if TASK_ID == "thefuck#9:git_push":
        branch = rng.choice(["master", "main", "feature", "dev"])
        opt = rng.choice(["", " -u", " -u origin", " --set-upstream origin", " --tags", " -f"])
        script = f"git push{{opt}}"
        stderr = (
            f"fatal: The current branch {{branch}} has no upstream branch.\\n"
            f"To push the current branch and set the remote as upstream, use\\n\\n"
            f"    git push --set-upstream origin {{branch}}\\n\\n"
        )
        return [script, stderr]
    if TASK_ID == "thefuck#10:man":
        sec = rng.choice(["", " 2", " 3", " 1"])
        page = rng.choice(["printf", "open", "read", "ls", "foobar"])
        script = f"man{{sec}} {{page}}"
        stderr = rng.choice([f"No manual entry for {{page}}\\n", "No manual entry for printf in section 3\\n", ""])
        return [script, stderr]
    raise ValueError(TASK_ID)


def mutate(case, rng):
    if rng.random() < 0.25:
        return generate(rng)
    if TASK_ID == "httpie#1:trim_filename":
        fn, ml = case[0], case[1]
        if rng.random() < 0.5:
            return [fn, max(1, min(30, ml + rng.choice([-3, -1, 1, 3])))]
        return [fn + rng.choice(["a", ".x", "_1"]), ml]
    if TASK_ID == "httpie#3:Session.update_headers":
        d = dict(case[0])
        k = rng.choice(["Accept", "User-Agent", "Content-Type", "If-Match", "Cookie", "X-Test"])
        d[k] = rng.choice([None, "HTTPie/1.0", "curl/7.0", "text/html"])
        return [d]
    if TASK_ID == "httpie#5:KeyValueType":
        s = case[0]
        if rng.random() < 0.5:
            return [rng.choice(["\\\\", ":", "=", "@", "a"]) + s]
        return [s + rng.choice(["=1", ":2", "\\\\=", ""])]
    if TASK_ID == "cookiecutter#1:generate_context":
        base, d_ctx, e_ctx = dict(case[0]), dict(case[1]), dict(case[2])
        target = d_ctx if rng.random() < 0.5 else e_ctx
        k = rng.choice(["project_name", "license", "version", "extra"])
        target[k] = rng.choice(["App2", "GPL", "InvalidChoice", None, ["x"]])
        return [base, d_ctx, e_ctx]
    if TASK_ID == "thefuck#1:pip_unknown_command":
        sc, out = case[0], case[1]
        if rng.random() < 0.5:
            return [sc + " --user", out]
        return [sc, out.replace("ERROR: ", "")]
    if TASK_ID == "thefuck#7:php_s":
        s = case[0]
        return [rng.choice([s + " -s", s.replace("-s", "-S"), "php -s", s + " foo"])]
    if TASK_ID == "thefuck#9:git_push":
        sc, err = case[0], case[1]
        return [rng.choice(["git push -u", "git push --set-upstream", sc + " origin", "git push"]), err]
    if TASK_ID == "thefuck#10:man":
        sc, err = case[0], case[1]
        if rng.random() < 0.5:
            return [sc.replace("2", "3") if "2" in sc else sc + " -a", err]
        return [sc, ""]
    return generate(rng)
''')


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def extract_rev(repo: Path, rev: str, dest: Path) -> None:
    raw = git(repo, "archive", "--format=zip", rev)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        zf.extractall(dest)


def get_revs(project: str, bug_id: int) -> tuple[str, str]:
    info = git(BUGSINPY_REPO, "show", f"{BUGSINPY_SHA}:projects/{project}/bugs/{bug_id}/bug.info").decode()
    fixed = re.search(r'fixed_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
    buggy = re.search(r'buggy_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
    return fixed, buggy


def extract_ast_node(source: str, name: str) -> str:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == name:
            return ast.get_source_segment(source, node)
    raise ValueError(f"Could not find {name} in source")


def build_subject_source(task: dict, raw_file_src: str) -> str:
    """Build a standalone Python 3.12-runnable subject embedding the EXACT upstream AST + thin JSON entry()."""
    tid = task["id"]
    if tid == "httpie#1:trim_filename":
        fn_src = extract_ast_node(raw_file_src, "trim_filename")
        return textwrap.dedent("""\
            import os
        """) + "\n" + fn_src + "\n\ndef entry(filename, max_len):\n    return trim_filename(filename, max_len)\n"

    if tid == "httpie#3:Session.update_headers":
        cls_src = extract_ast_node(raw_file_src, "Session")
        # Extract SESSION_IGNORED_HEADER_PREFIXES constant if defined in file
        m = re.search(r"SESSION_IGNORED_HEADER_PREFIXES\s*=\s*\[.*?\]", raw_file_src, re.S)
        prefixes = m.group(0) if m else "SESSION_IGNORED_HEADER_PREFIXES = ['Content-', 'If-']"
        return textwrap.dedent(f"""\
            import os
            {prefixes}
            class BaseConfigDict(dict):
                def __init__(self, path=None):
                    super().__init__()
                    self.path = path
            class RequestsCookieJar(dict): pass
            def parse_version(x): return x
        """) + "\n" + cls_src + textwrap.dedent("""

            def entry(headers_dict):
                s = Session.__new__(Session)
                dict.__init__(s, {"headers": {}, "cookies": {}, "auth": {"type": None, "username": None, "password": None}})
                encoded = {k: (v.encode("utf-8") if isinstance(v, str) else v) for k, v in headers_dict.items()}
                s.update_headers(encoded)
                return dict(sorted(s["headers"].items()))
        """)

    if tid == "httpie#5:KeyValueType":
        cls_src = extract_ast_node(raw_file_src, "KeyValueType")
        return textwrap.dedent("""\
            import argparse, re
            from collections import namedtuple
            KeyValue = namedtuple('KeyValue', ['key', 'value', 'sep', 'orig'])
        """) + "\n" + cls_src + textwrap.dedent("""

            def entry(s):
                kv = KeyValueType('==', ':=', '@', '=', ':')(s)
                return [kv.key, kv.value, kv.sep, kv.orig]
        """)

    if tid == "cookiecutter#1:generate_context":
        apply_src = extract_ast_node(raw_file_src, "apply_overwrites_to_context")
        gen_src = extract_ast_node(raw_file_src, "generate_context")
        return textwrap.dedent("""\
            import json, logging, os, tempfile
            from collections import OrderedDict
            logger = logging.getLogger(__name__)
            class ContextDecodingException(Exception): pass
        """) + "\n" + apply_src + "\n\n" + gen_src + textwrap.dedent("""

            def entry(base_dict, default_ctx, extra_ctx):
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
                    json.dump(base_dict, tf)
                    path = tf.name
                try:
                    res = generate_context(context_file=path, default_context=default_ctx or None, extra_context=extra_ctx or None)
                    stem = os.path.splitext(os.path.basename(path))[0]
                    return json.loads(json.dumps(res[stem]))
                finally:
                    os.unlink(path)
        """)

    if tid.startswith("thefuck#"):
        # Provide minimal faithful thefuck helpers so upstream rule AST runs unmodified on Python 3.12
        # Strip decorators that depend on external shell/git mocks if needed? No — provide faithful pure decorators!
        fn_src = extract_ast_node(raw_file_src, task["target_ast"])
        # Remove decorator lines ONLY? No, keep decorators and define faithful no-op/pure implementations!
        helper = textwrap.dedent("""\
            import re
            from types import SimpleNamespace

            def replace_argument(script, from_, to):
                replaced_in_the_end = re.sub(u' {}$'.format(re.escape(from_)), u' {}'.format(to), script, count=1)
                if replaced_in_the_end != script:
                    return replaced_in_the_end
                return script.replace(u' {} '.format(from_), u' {} '.format(to), 1)

            def for_app(*app_names, **kwargs):
                at_least = kwargs.pop('at_least', 0)
                def wrapper(fn):
                    def inner(command):
                        if len(command.script_parts) > at_least and command.script_parts[0] in app_names:
                            return fn(command)
                        return False
                    return inner
                return wrapper

            def sudo_support(fn):
                return fn

            def git_support(fn):
                return fn

            def _make_cmd(script, stderr=""):
                parts = script.split()
                return SimpleNamespace(script=script, script_parts=parts, stderr=stderr, output=stderr)
        """)
        if tid == "thefuck#7:php_s":
            entry_code = "\ndef entry(script):\n    return bool(match(_make_cmd(script)))\n"
        else:
            entry_code = "\ndef entry(script, stderr):\n    return get_new_command(_make_cmd(script, stderr))\n"
        return helper + "\n" + fn_src + entry_code

    raise ValueError(tid)


REPLAY_HELPER = textwrap.dedent("""\
import json, subject
arms = json.load(open("inputs.json"))
def call(args):
    try:
        return ["value", subject.entry(*args)]
    except Exception as exc:
        return ["exception", type(exc).__name__]
print(json.dumps({k: [call(a) for a in v] for k, v in arms.items()}, allow_nan=False))
""")


def double_replay_subject(subject_src: str, arms: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "subject.py").write_text(subject_src)
        (d / "inputs.json").write_text(json.dumps(arms))
        r1 = json.loads(subprocess.check_output([sys.executable, "-B", "-c", REPLAY_HELPER], cwd=str(d), timeout=30))
        r2 = json.loads(subprocess.check_output([sys.executable, "-B", "-c", REPLAY_HELPER], cwd=str(d), timeout=30))
        if r1 != r2:
            raise RuntimeError("Unstable replay")
        return r1


def generate_hypothesis_heldout(task_id: str, seed: int, n_examples: int) -> tuple[list[list], float]:
    from hypothesis import HealthCheck, given, seed as hyp_seed, settings, strategies as st

    if task_id == "httpie#1:trim_filename":
        strat = st.tuples(
            st.sampled_from(["a", "file", "report_2026", "very_long_archive_name_example", "noext", "a.b.c"]).flatmap(
                lambda s: st.sampled_from(["", ".txt", ".tar.gz", ".html", ".json", ".py"]).map(lambda e: s + e)
            ),
            st.integers(1, 20),
        )
    elif task_id == "httpie#3:Session.update_headers":
        strat = st.tuples(
            st.dictionaries(
                st.sampled_from(["Accept", "User-Agent", "Content-Type", "If-None-Match", "Cookie", "X-Custom", "Host", "Authorization"]),
                st.sampled_from([None, "HTTPie/0.9.2", "Mozilla/5.0", "application/json", "text/plain", "secret", "example.com"]),
                min_size=1, max_size=4,
            )
        )
    elif task_id == "httpie#5:KeyValueType":
        strat = st.tuples(
            st.tuples(
                st.sampled_from(["foo", "a", "Content-Type", "x\\=y", "a\\:b", "k1", ""]),
                st.sampled_from(["=", ":", "==", ":=", "@"]),
                st.sampled_from(["bar", "123", "a=b", "c:d", "x\\=y", ""]),
            ).map(lambda t: t[0] + t[1] + t[2])
        )
    elif task_id == "cookiecutter#1:generate_context":
        base = {"project_name": "Demo", "version": "0.1", "license": ["MIT", "BSD", "GPL"]}
        ov_st = st.dictionaries(
            st.sampled_from(["project_name", "version", "license", "unknown_var"]),
            st.sampled_from(["MyApp", "2.0", "BSD", "Apache", "MIT", 123, ["a", "b"]]),
            min_size=0, max_size=2,
        )
        strat = st.tuples(st.just(base), ov_st, ov_st)
    elif task_id == "thefuck#1:pip_unknown_command":
        strat = st.tuples(
            st.sampled_from(["pip", "pip3", "sudo pip"]),
            st.sampled_from(["instll", "uninstll", "frez", "serch", "shw"]),
            st.sampled_from(["install", "uninstall", "freeze", "search", "show"]),
            st.sampled_from(["", " requests", " -r req.txt"]),
        ).map(lambda t: (f"{t[0]} {t[1]}{t[3]}", f'ERROR: unknown command "{t[1]}" - maybe you meant "{t[2]}"'))
    elif task_id == "thefuck#7:php_s":
        strat = st.tuples(
            st.sampled_from(["php", "php7", "python"]),
            st.sampled_from(["-s", "-S", "-v", "-s localhost:8000", "index.php -s", "-f file.php"]),
        ).map(lambda t: (f"{t[0]} {t[1]}",))
    elif task_id == "thefuck#9:git_push":
        strat = st.tuples(
            st.sampled_from(["master", "main", "feature", "dev"]),
            st.sampled_from(["", " -u", " -u origin", " --set-upstream origin", " --tags", " -f"]),
        ).map(lambda t: (
            f"git push{t[1]}",
            f"fatal: The current branch {t[0]} has no upstream branch.\nTo push the current branch and set the remote as upstream, use\n\n    git push --set-upstream origin {t[0]}\n\n",
        ))
    elif task_id == "thefuck#10:man":
        strat = st.tuples(
            st.sampled_from(["", " 2", " 3", " 1"]),
            st.sampled_from(["printf", "open", "read", "ls", "foobar"]),
            st.integers(0, 2),
        ).map(lambda t: (
            f"man{t[0]} {t[1]}",
            [f"No manual entry for {t[1]}\n", "No manual entry for printf in section 3\n", ""][t[2]],
        ))
    else:
        raise ValueError(task_id)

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
        k = json.dumps(lst, sort_keys=True)
        if k not in seen:
            seen.add(k)
            collected.append(lst)

    collect()
    return collected, round(time.perf_counter() - t0, 4)


def run_hunt(engine_tree: Path, work_dir: Path, target_ast: str, seed: int, extra_args: list[str]) -> dict:
    cmd = [
        sys.executable, "-B",
        str(engine_tree / "skills/kill-mutants/scripts/hunt.py"),
        "adapter.py",
        "--function", target_ast,
        "--jobs", "4",
        "--budget", str(BUDGET),
        "--seed", str(seed),
        "--timeout", "1",
        *extra_args,
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, timeout=120)
    wall_s = round(time.perf_counter() - t0, 4)
    if proc.returncode not in (0, 1, 2):
        return {"ok": False, "wall_s": wall_s, "cases": [], "error": proc.stderr[-300:], "generated_count": 0, "supplemental_count": 0}
    data = json.loads(proc.stdout)
    gen = [g["case"] for g in data.get("generated_tests", [])]
    sup = [s["case"] for s in data.get("supplemental_tests", [])]
    return {
        "ok": True,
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
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    adapter_sha = hashlib.sha256(HELDOUT_ADAPTER.encode()).hexdigest()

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
        eligible_tasks = []
        excluded_tasks = []

        for task in HELDOUT_TASKS:
            tid = task["id"]
            repo = EVAL_DIR / "repos" / task["repo"]
            fixed_rev, buggy_rev = get_revs(task["project"], task["bug_id"])
            try:
                f_raw = git(repo, "show", f"{fixed_rev}:{task['file']}").decode()
                b_raw = git(repo, "show", f"{buggy_rev}:{task['file']}").decode()
                fixed_sub = build_subject_source(task, f_raw)
                buggy_sub = build_subject_source(task, b_raw)
                compile(fixed_sub, "fixed.py", "exec")
                compile(buggy_sub, "buggy.py", "exec")
            except Exception as exc:
                excluded_tasks.append({"id": tid, "reason": f"extract_error: {exc}"})
                print(f"[EXCLUDED {tid}] {exc}", flush=True)
                continue

            eligible_tasks.append(tid)
            arm_cases = {}
            arm_meta = {}

            with tempfile.TemporaryDirectory() as work:
                w = Path(work)
                (w / "subject.py").write_text(fixed_sub)
                (w / "adapter.py").write_text(HELDOUT_ADAPTER.format(task_id=tid))
                ns = {}
                exec(HELDOUT_ADAPTER.format(task_id=tid), ns)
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
                        res = run_hunt(eng, w, task["target_ast"], seed, extra)
                        key = f"{arm_name}|{seed}"
                        arm_cases[key] = res["cases"]
                        arm_meta[key] = res
                        if arm_name == "MutantQA_CUR_anneal" and res["ok"]:
                            cur_count = max(1, len(res["cases"]))

                    rng = random.Random(seed)
                    t0 = time.perf_counter()
                    draws = [gen_fn(rng) for _ in range(max(10, cur_count))]
                    dt = round(time.perf_counter() - t0, 4)
                    arm_cases[f"Random10|{seed}"] = draws[:10]
                    arm_meta[f"Random10|{seed}"] = {"ok": True, "wall_s": dt, "generated_count": 10, "supplemental_count": 0}
                    arm_cases[f"Matched|{seed}"] = draws[:cur_count]
                    arm_meta[f"Matched|{seed}"] = {"ok": True, "wall_s": dt, "generated_count": cur_count, "supplemental_count": 0}

                    for h_label, n_ex in (("Hypothesis_10", 10), ("Hypothesis_50", 50)):
                        hc, ht = generate_hypothesis_heldout(tid, seed, n_ex)
                        arm_cases[f"{h_label}|{seed}"] = hc
                        arm_meta[f"{h_label}|{seed}"] = {"ok": True, "wall_s": ht, "generated_count": len(hc), "supplemental_count": 0}

            fixed_out = double_replay_subject(fixed_sub, arm_cases)
            buggy_out = double_replay_subject(buggy_sub, arm_cases)

            for seed in SEEDS:
                bits = []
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
                        "project": task["project"],
                        "bug_id": task["bug_id"],
                        "task": tid,
                        "seed": seed,
                        "arm": arm_name,
                        "ok": meta.get("ok", True),
                        "hit": bool(hits),
                        "cases_count": len(cases),
                        "unique_cases": len({json.dumps(c, sort_keys=True) for c in cases}),
                        "supplemental_count": meta.get("supplemental_count", 0),
                        "wall_s": meta["wall_s"],
                        "mutants": meta.get("mutants"),
                        "killed_after": meta.get("killed_after"),
                        "example_hit": hits[:1],
                        "error": meta.get("error"),
                    })
                    bits.append(f"{arm_name.replace('MutantQA_', 'M_')}={'ERR' if not meta.get('ok', True) else int(bool(hits))}")
                print(f"[{tid:34s} s={seed}] " + " ".join(bits), flush=True)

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
                "total_defects": len(eligible_tasks),
                "unique_defect_list": u_tasks,
                "errors": sum(1 for r in sub if not r["ok"]),
                "median_wall_s": round(statistics.median(walls), 4) if walls else None,
                "p95_wall_s": round(walls[min(len(walls) - 1, int(0.95 * len(walls)))], 4) if walls else None,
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
            "track": "T3B_bugsinpy_heldout_unseen",
            "python": sys.version,
            "platform": platform.platform(),
            "bugsinpy_sha": BUGSINPY_SHA,
            "revisions": REVISIONS,
            "adapter_sha256": adapter_sha,
            "eligible_tasks": eligible_tasks,
            "excluded_tasks": excluded_tasks,
            "summary": summary,
            "jaccard_trials": jaccard,
            "rows": rows,
        }
        out_file = OUT_DIR / "exp3b_bugsinpy_heldout.json"
        out_file.write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nSaved {out_file}")
        for arm in arm_names:
            s = summary[arm]
            print(
                f"  {arm:26s} unique={s['unique_defects']}/{s['total_defects']} "
                f"trials={s['trial_hits']:2d}/{s['trials']} cases={s['total_cases']:3d} "
                f"sup={s['total_supplemental']:2d} errs={s['errors']} med_t={s['median_wall_s']}s"
            )


if __name__ == "__main__":
    main()
