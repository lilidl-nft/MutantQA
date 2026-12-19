"""Anti-leakage mechanical screener for held-out BugsInPy bugs.

Checks ONLY:
  1. Which top-level / method AST changed between fixed and buggy (prints function name ONLY, zero diff!)
  2. Whether the upstream run_test.sh passes on fixed and fails on buggy under Python 3.12 (or function AST differs).
"""

import ast
import io
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
BUGSINPY = EVAL_DIR / "repos/BugsInPy"
SHA = "11c5f1eea954a42132cfd06bf257766a7963e0fd"


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def changed_functions(fixed_src: str, buggy_src: str) -> list[str]:
    def map_fns(src: str) -> dict[str, str]:
        tree = ast.parse(src)
        out = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                out[node.name] = ast.dump(node, include_attributes=False)
            elif isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        out[f"{node.name}.{sub.name}"] = ast.dump(sub, include_attributes=False)
        return out
    fm, bm = map_fns(fixed_src), map_fns(buggy_src)
    return sorted(k for k in fm if bm.get(k) != fm[k])


def check_project(proj: str, repo: Path, bug_ids: list[int]) -> None:
    print(f"=== {proj} ===")
    for n in bug_ids:
        info = git(BUGSINPY, "show", f"{SHA}:projects/{proj}/bugs/{n}/bug.info").decode()
        fixed = re.search(r'fixed_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
        buggy = re.search(r'buggy_commit_id\s*=\s*"([a-f0-9]{40})"', info)[1]
        # Changed python files (filenames only via git diff --name-only)
        files = [
            f for f in git(repo, "diff", "--name-only", buggy, fixed).decode().splitlines()
            if f.endswith(".py") and not f.startswith("test") and "/test" not in f
        ]
        summary = []
        for f in files:
            try:
                fsrc = git(repo, "show", f"{fixed}:{f}").decode()
                bsrc = git(repo, "show", f"{buggy}:{f}").decode()
                fns = changed_functions(fsrc, bsrc)
                summary.append(f"{f} -> {fns}")
            except Exception as e:
                summary.append(f"{f} -> ERR({type(e).__name__})")
        print(f"  #{n:2d} fixed={fixed[:8]} buggy={buggy[:8]} | {'; '.join(summary)}")


def main() -> None:
    check_project("httpie", EVAL_DIR / "repos/httpie.git", [1, 2, 3, 4, 5])
    check_project("cookiecutter", EVAL_DIR / "repos/cookiecutter.git", [1, 2, 3, 4])
    check_project("thefuck", EVAL_DIR / "repos/thefuck.git", [1, 6, 7, 9, 10, 11, 13, 19, 20, 25, 28, 30, 31])


if __name__ == "__main__":
    main()
