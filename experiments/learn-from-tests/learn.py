"""Prototype: use a project's existing pytest tests as the description of its valid inputs. No adapter.

changes    run the code before and after an edit on variations of the tested inputs; show what changed
complete   write extra pytest tests for mutants that the existing tests miss
questions  show the three most doubtful behaviors of the current code, for a person to judge

The subject and its tests are trusted code and run with the permissions of this process.
"""
import argparse
import ast
import difflib
import importlib.util
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUNT = HERE.parents[1] / "skills/kill-mutants/scripts/hunt.py"
EDGE = (None, True, False, 0, 1, -1, "", " ")
RECORDER = '''
import json, os, sys
seen = []
def watch(frame, event, arg):
    code = frame.f_code
    if event == "call" and code.co_qualname == os.environ["LEARN_FUNCTION"] and os.path.realpath(code.co_filename) == os.environ["LEARN_FILE"]:
        names = code.co_varnames[:code.co_argcount]
        try:
            case = [frame.f_locals[n] for n in names]
            if json.loads(json.dumps(case, allow_nan=False)) == case and case not in seen:
                seen.append(json.loads(json.dumps(case)))
        except (TypeError, ValueError, RecursionError):
            pass
def pytest_configure(config): sys.setprofile(watch)
def pytest_unconfigure(config):
    sys.setprofile(None)
    with open(os.environ["LEARN_OUT"], "w") as sink: json.dump(seen, sink)
'''


class Slow(BaseException):
    pass


def ring(*_):
    raise Slow


def record(subject, function, tests):
    """Run the tests once and keep every JSON-compatible call to the function."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "learn_recorder.py").write_text(RECORDER)
        out = Path(tmp) / "calls.json"
        path = os.pathsep.join([tmp, str(subject.resolve().parent), os.environ.get("PYTHONPATH", "")])
        env = dict(os.environ, PYTHONPATH=path, LEARN_FUNCTION=function, LEARN_FILE=os.path.realpath(subject),
                   LEARN_OUT=str(out), PYTHONDONTWRITEBYTECODE="1")
        run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "learn_recorder", "-p", "no:cacheprovider",
                              str(tests)], env=env, capture_output=True, text=True)
        calls = json.loads(out.read_text()) if out.exists() else []
    if run.returncode or not calls:
        sys.exit(json.dumps(dict(status="ERROR", error="the tests must pass and call the function with plain values",
                                 pytest=run.stdout[-500:])))
    return calls


def load(path, function):
    spec = importlib.util.spec_from_file_location("subject_" + str(abs(hash(str(path)))), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = module
    for part in function.split("."):
        target = getattr(target, part)
    return target


def outcome(function, case, seconds=0.2):
    """Return (kind, detail, value, deliberate)."""
    if hasattr(signal, "setitimer"):
        signal.signal(signal.SIGALRM, ring)
        signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        value = function(*json.loads(json.dumps(case)))
        if hasattr(value, "__next__"):
            value = [x for x, _ in zip(value, range(1000))]
        return "returns", repr(value)[:300], value, False
    except Slow:
        return "does not finish", "", None, False
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        deliberate = (frames[-1].line or "").startswith(("raise", "assert"))
        return "raises", type(exc).__name__, frames[-1].lineno, deliberate
    finally:
        if hasattr(signal, "setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0)


def pool(*paths):
    """Short constants from the code. Constants on lines that only one version has count more."""
    texts = [Path(p).read_text(encoding="utf-8-sig") for p in paths]
    found = []
    for i, text in enumerate(texts):
        other = set(texts[1 - i].splitlines()) if len(texts) == 2 else None
        lines = text.splitlines()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Constant) and type(node.value) in (int, float, str) and len(str(node.value)) <= 20:
                changed = other is not None and lines[node.lineno - 1] not in other
                found += [node.value] * (5 if changed else 1)
    return found or [0, ""]


def vary(value, rng, seeds, constants):
    """One small change to a value, borrowing pieces from other tested inputs and from the code."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        numbers = [c for c in constants if type(c) in (int, float)] or [0]
        step = rng.choice((1, 1, 2, 10)) if isinstance(value, int) else rng.choice((0.01, 0.5, 1, 10))
        return rng.choice((value + step, value - step, value + step, value - step, -value, value * 10,
                           rng.choice(numbers)))
    if isinstance(value, str):
        a = rng.randint(0, len(value))
        b = min(len(value), a + rng.choice((1, 1, 2, 4, 8)))
        action = rng.randrange(6)
        if action == 0:
            return value[:a] + value[b:]
        if action == 1:
            return value[:b] + value[a:b] + value[b:]
        if action == 2 and value:
            near = {"0": "0123456789", "a": "abcxyzeEfF_", " ": " \t\n"}
            old = value[min(a, len(value) - 1)]
            group = "0" if old.isdigit() else "a" if old.isalpha() else " " if old.isspace() else None
            new = rng.choice(near[group] if group else "\"'/\\:;,.&#?=+-_()[]{}")
            return value[:a] + new + value[a + 1:]
        if action == 3:
            return value[:a] + str(rng.choice(constants)) + value[a:]
        others = [s for s in strings(seeds) if s] or [value]
        other = rng.choice(others)
        p = rng.randint(0, max(0, len(other) - 1))
        piece = other[p:p + rng.randint(1, 12)]
        return value[:a] + piece + value[a if action == 4 else b:]
    if isinstance(value, list):
        value = list(value)
        action = rng.randrange(5)
        if not value or action == 0:
            others = [x for s in seeds for x in s if isinstance(x, list) and x]
            if others:
                value.insert(rng.randint(0, len(value)), rng.choice(rng.choice(others)))
            return value
        at = rng.randrange(len(value))
        if action == 1:
            del value[at]
        elif action == 2:
            value.insert(at, value[at])
        elif action == 3:
            other = rng.randrange(len(value))
            value[at], value[other] = value[other], value[at]
        else:
            value[at] = vary(value[at], rng, seeds, constants)
        return value
    if isinstance(value, dict) and value:
        key = rng.choice(sorted(value))
        action = rng.randrange(4)
        if action == 0:
            return {k: v for k, v in value.items() if k != key}
        if action == 1:
            return {**value, key: rng.choice(EDGE)}
        return {**value, key: vary(value[key], rng, seeds, constants)}
    return value


def strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = [*value, *value.values()]
    return [s for x in value for s in strings(x)] if isinstance(value, list) else []


def neighbor(seeds, constants, rng):
    """Return (tested call, a call close to it)."""
    seed = rng.choice(seeds)
    case = json.loads(json.dumps(seed))
    for _ in range(rng.choice((1, 1, 1, 2, 3))):
        at = rng.randrange(len(case))
        swap = rng.random() < 0.15
        case[at] = rng.choice(seeds)[at] if swap else vary(case[at], rng, seeds, constants)
    return seed, case


def undo(case, seed):
    """Yield versions of the case with one of its differences from the tested call reverted."""
    if case == seed:
        return
    if isinstance(case, str) and isinstance(seed, str):
        for tag, i, j, p, q in difflib.SequenceMatcher(None, case, seed, autojunk=False).get_opcodes():
            if tag != "equal":
                yield case[:i] + seed[p:q] + case[j:]
    elif isinstance(case, list) and isinstance(seed, list) and len(case) == len(seed):
        for i, (a, b) in enumerate(zip(case, seed)):
            for smaller in undo(a, b):
                yield case[:i] + [smaller] + case[i + 1:]
    elif isinstance(case, dict) and isinstance(seed, dict) and case.keys() == seed.keys():
        for k in case:
            for smaller in undo(case[k], seed[k]):
                yield {**case, k: smaller}
    yield seed


def shorten(value):
    """Yield smaller versions of a value."""
    if isinstance(value, str):
        size = len(value) // 2
        while size:
            for i in range(0, len(value), size):
                yield value[:i] + value[i + size:]
            size //= 2
    elif isinstance(value, list):
        for i in range(len(value)):
            yield value[:i] + value[i + 1:]
        for i, x in enumerate(value):
            for smaller in shorten(x):
                yield value[:i] + [smaller] + value[i + 1:]
    elif isinstance(value, dict):
        for k in value:
            yield {j: v for j, v in value.items() if j != k}


def closest(case, seed, same, limit=150):
    """Bring an input as close as possible to the tested call while it still shows the same thing."""
    progress = True
    while progress and limit > 0:
        progress = False
        for candidate in undo(case, seed):
            limit -= 1
            if candidate != case and same(candidate):
                case, progress = candidate, True
                break
            if limit <= 0:
                break
    return case


def distance(a, b):
    a, b = json.dumps(a), json.dumps(b)
    return sum(max(j - i, q - p) for tag, i, j, p, q in
               difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal")


def shape(result):
    kind, detail, value, _ = result
    if kind != "returns":
        return kind, detail
    empty = value in ("", [], {}, None) if not isinstance(value, (int, float)) else False
    return kind, type(value).__name__, empty


def say(result):
    return " ".join(x for x in result[:2] if x)


def changes(a, seeds):
    before, after = load(a.before, a.function), load(a.subject, a.function)
    constants, rng = pool(a.before, a.subject), random.Random(a.seed)
    start, tried, groups = time.perf_counter(), 0, {}

    def pair(case):
        return outcome(before, case), outcome(after, case)

    def differs(case):
        old, new = pair(case)
        return old[:2] != new[:2]
    pending = [(s, s) for s in seeds]
    while tried < a.budget and time.perf_counter() - start < a.seconds:
        seed, case = pending.pop() if pending else neighbor(seeds, constants, rng)
        tried += 1
        old, new = pair(case)
        if old[:2] == new[:2] or (old[:2], new[:2]) != tuple(r[:2] for r in pair(case)):
            continue
        key = (shape(old), shape(new))
        if len(groups.setdefault(key, [])) < 5:
            groups[key].append((seed, case))
    found = []
    for key, cases in groups.items():
        best = min((closest(c, s, lambda x: differs(x) and tuple(map(shape, pair(x))) == key) for s, c in cases),
                   key=lambda c: min(distance(c, s) for s in seeds))
        old, new = pair(best)
        # A result that became an error matters most; an error that became another error matters least.
        rank = {("returns", "returns"): 1, ("raises", "returns"): 2, ("raises", "raises"): 3}.get((old[0], new[0]), 0)
        near = min(distance(best, s) for s in seeds)
        found.append(dict(input=best, before=say(old), after=say(new), edit_size=near, rank=rank))
    found.sort(key=lambda d: (d["rank"] == 3, d["edit_size"] + 2 * d["rank"]))
    return dict(status="CHANGED" if found else "NO_CHANGE_FOUND", tested_calls=len(seeds), inputs_tried=tried,
                differences=found[:a.show], kinds_found=len(found))


def path_of(function, case, file):
    """The set of source lines a call runs."""
    lines = set()

    def trace(frame, event, arg):
        if frame.f_code.co_filename != file:
            return None
        lines.add(frame.f_lineno)
        return trace
    sys.settrace(trace)
    try:
        result = outcome(function, case, 1)
    finally:
        sys.settrace(None)
    return result, frozenset(lines)


def questions(a, seeds):
    function, constants, rng = load(a.subject, a.function), pool(a.subject), random.Random(a.seed)
    file = str(a.subject)
    known = [path_of(function, s, file) for s in seeds]
    shapes, covered = {shape(r) for r, _ in known}, frozenset().union(*(p for _, p in known))
    start, tried, groups = time.perf_counter(), 0, {}

    def look(case):
        result, lines = path_of(function, case, file)
        new_shape = shape(result) not in shapes
        if result[0] == "returns":
            text = isinstance(result[2], str) and "None" in result[2] and "None" not in json.dumps(case)
            why = ("writes None into its text" if text else "returns a kind of result no test shows" if new_shape
                   else "runs lines no test runs" if lines - covered else None)
        elif result[3]:
            why = "rejects the input, and no test shows it" if new_shape else None
        else:
            why = "fails with an error the code does not raise on purpose" if result[0] == "raises" else "does not finish"
        place = result[2] if result[0] == "raises" else (lines - covered if why and "lines" in why else None)
        return why, (why, shape(result), str(place)), result
    while tried < a.budget and time.perf_counter() - start < a.seconds:
        seed, case = neighbor(seeds, constants, rng)
        tried += 1
        why, key, _ = look(case)
        if why and len(groups.setdefault(key, [])) < 5:
            groups[key].append((seed, case))
    weight = {"does not finish": 0, "writes None into its text": 0, "fails with an error the code does not raise on purpose": 2,
              "returns a kind of result no test shows": 3, "runs lines no test runs": 6,
              "rejects the input, and no test shows it": 8}
    found = []
    for key, cases in groups.items():
        best = min((closest(c, s, lambda x: look(x)[1] == key) for s, c in cases),
                   key=lambda c: min(distance(c, s) for s in seeds))
        near = min(seeds, key=lambda s: distance(best, s))
        found.append(dict(input=best, result=say(look(best)[2]), why=key[0], tested_neighbor=near,
                          neighbor_result=say(outcome(function, near)), edit_size=distance(best, near)))
    found.sort(key=lambda d: weight[d["why"]] + d["edit_size"])
    return dict(status="ASK" if found else "NOTHING_DOUBTFUL", tested_calls=len(seeds), inputs_tried=tried,
                questions=found[:a.show], kinds_found=len(found))


def complete(a, seeds):
    a.out = a.out or a.tests.with_name(a.tests.stem + "_extra.py")
    with tempfile.TemporaryDirectory() as tmp:
        adapter = Path(tmp) / "adapter.py"
        adapter.write_text(f'''import sys
sys.path.insert(0, {str(HERE)!r})
import learn
SUBJECT, FUNCTION, SEEDS = {str(a.subject.resolve())!r}, {a.function!r}, {seeds!r}
CONSTANTS = learn.pool(SUBJECT)
_original = learn.load(SUBJECT, FUNCTION)
def _check(case):
    expected = learn.outcome(_original, case, 2)[:2]
    return lambda f: learn.outcome(f, case, 2)[:2] == expected
TESTS = {{f"existing_{{i}}": _check(case) for i, case in enumerate(SEEDS)}}
def generate(rng): return learn.neighbor(SEEDS, CONSTANTS, rng)[1]
def mutate(case, rng):
    case, at = list(case), rng.randrange(len(case))
    case[at] = learn.vary(case[at], rng, SEEDS, CONSTANTS)
    return case
''')
        run = subprocess.run([sys.executable, "-B", str(HUNT), str(adapter), "--function", a.mutate or a.function,
                              "--search", "genetic", "--budget", "300", "--seed", str(a.seed), "--timeout", "3",
                              "--jobs", str(a.jobs), "--out", str(Path(tmp) / "report.json"),
                              "--emit-pytest", str(a.out)], capture_output=True, text=True)
        report = json.loads(run.stdout)
    if report.get("status") == "ERROR":
        return report
    before = report.get("killed_before")
    return dict(status="WRITTEN" if report.get("pytest_file") else "NOTHING_TO_ADD", file=report.get("pytest_file"),
                tested_calls=len(seeds), mutants=report.get("mutants"), missed_before=None if before is None else report["mutants"] - before,
                caught_now=report.get("found_by_search"), new_tests=len(report.get("generated_tests") or []))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=("changes", "complete", "questions"))
    p.add_argument("subject", type=Path, help="the current code")
    p.add_argument("--function", required=True)
    p.add_argument("--tests", type=Path, required=True, help="existing pytest file")
    p.add_argument("--before", type=Path, help="changes: the code before the edit")
    p.add_argument("--mutate", help="complete: mutate this function instead")
    p.add_argument("--out", type=Path, help="complete: new test file")
    p.add_argument("--budget", type=int, default=3000)
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--show", type=int, default=3)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    if a.mode == "changes" and not a.before:
        p.error("changes needs --before")
    seeds = record(a.subject, a.function, a.tests)
    print(json.dumps(dict(changes=changes, complete=complete, questions=questions)[a.mode](a, seeds), indent=2, default=str))


if __name__ == "__main__":
    main()
