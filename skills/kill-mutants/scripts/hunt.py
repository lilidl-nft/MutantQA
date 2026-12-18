"""Run tests against every mutant, then search for inputs that kill the survivors.

The adapter is trusted local Python that defines:
  SUBJECT = "module.py"          path relative to the adapter
  FUNCTION = "name"              top-level function under test
  TESTS = {"id": callable}       each receives the function and returns True/None to pass,
                                 or returns False or raises to fail (optional but recommended)
  generate(rng)                  a random input: a list of positional arguments
  mutate(case, rng)              a neighboring input, needed by anneal and genetic search
  crossover(a, b, rng)           optional, mixes two inputs for genetic search
  EQUIVALENT = {"m032": {"mutated": "return max(result, -1)", "evidence": "why"}}
                                 optional: survivors you have shown to be equivalent. The
                                 mutated snippet or line guards against IDs that moved.
                                 They are still hunted: a kill refutes the claim.

Survivors that a full search could execute and change but never expose are reported under
dead_code_hints ("no_effect"), and lines no input reached as "unreachable". They are hints
to review, not proofs.

The search uses the mutant schema from the sibling create-mutants skill. Its energy, lower
is better, follows the reach, infect and propagate model of weak mutation testing:
  100            the mutated code was not executed
  1 + ln(1 + d)  executed, but the mutated expression gave the same value; d measures how
                 far the operands are from the point where it would differ
  0.5            the mutated expression differed, but the output did not
  0              the output differed: the input kills the mutant

Every mutant runs in its own process with a timeout. Killing inputs become generated
regression tests, and the matrix is recomputed with them as "after".

Exit codes: 0 every mutant killed after adding generated tests, 1 survivors remain,
2 incomplete (red baseline, timeouts or errors), 3 tool or adapter error.
"""
import argparse
import ast
import keyword
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import os
import json
import math
import queue
import random
import runpy
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent.parent / "create-mutants" / "scripts" / "mutate.py"
_IPC_OUT = None
_IPC_TOKEN = None


class FatalError(Exception):
    """Unrecoverable tool or adapter error raised inside a worker pool."""


def dna():
    """The DNA symbol for progress lines, or a plain fallback on consoles that cannot print it."""
    try:
        "\U0001F9EC".encode(sys.stderr.encoding or "ascii")
        return "\U0001F9EC"
    except (LookupError, UnicodeEncodeError):
        return "[DNA]"


def progress(message):
    """Progress goes to stderr, so stdout stays pure JSON for agents."""
    print(f"{dna()} {message}", file=sys.stderr, flush=True)


def fail(message):
    payload = json.dumps(dict(status="ERROR", error=message))
    if _IPC_OUT is not None and _IPC_TOKEN is not None:
        _IPC_OUT.write(_IPC_TOKEN + payload + "\n")
        _IPC_OUT.flush()
    else:
        print(payload)
    sys.exit(3)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        fail(message)


def engine():
    if not ENGINE.is_file():
        fail("install the create-mutants skill next to kill-mutants; it provides the mutant schema")
    spec = importlib.util.spec_from_file_location("mutantqa_mutate", ENGINE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_adapter(path):
    sys.path.insert(0, str(path.resolve().parent))
    try:
        adapter = runpy.run_path(str(path))
    except Exception as exc:
        fail(f"cannot load adapter: {type(exc).__name__}: {exc}")
    for name in ("SUBJECT", "FUNCTION"):
        if not isinstance(adapter.get(name), str):
            fail(f"adapter must define {name} as text")
    if not callable(adapter.get("generate")):
        fail("adapter must define generate(rng)")
    tests = adapter.get("TESTS", {})
    if not isinstance(tests, dict) or not all(isinstance(k, str) and callable(v) for k, v in tests.items()):
        fail("TESTS must map test IDs to callables")
    subject = (path.resolve().parent / adapter["SUBJECT"]).resolve()
    sys.path.insert(0, str(subject.parent))
    return adapter, subject


# Worker side -----------------------------------------------------------------

def outcome(fn, case):
    try:
        return ("ok", fn(*case) if isinstance(case, list) else fn(case))
    except Exception as exc:
        return ("raise", type(exc).__name__)


def _values_equal(a, b):
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if type(a) is list and type(b) is list:
        return len(a) == len(b) and all(_values_equal(u, v) for u, v in zip(a, b))
    if type(a) is tuple and type(b) is tuple:
        return len(a) == len(b) and all(_values_equal(u, v) for u, v in zip(a, b))
    if type(a) is dict and type(b) is dict:
        if len(a) != len(b):
            return False
        for k, v in a.items():
            if k not in b:
                return False
            # Guard against bool/int key collision (e.g. {True: 1} vs {1: 1}).
            if type(k) is bool and not any(type(bk) is bool and bk == k for bk in b):
                return False
            if type(k) is not bool and any(type(bk) is bool and bk == k for bk in b):
                return False
            if not _values_equal(v, b[k]):
                return False
        return True
    try:
        return bool(a == b)
    except Exception:
        return repr(a) == repr(b)


def same(x, y):
    if x[0] != y[0]:
        return False
    if x[0] == "raise":
        return x[1] == y[1]
    return _values_equal(x[1], y[1])


def resolve_callable(ns, dotted_name):
    """Resolve a top-level function or dotted Class.method callable from a loaded namespace."""
    parts = dotted_name.split(".")
    if not parts or not all(p.isidentifier() and not keyword.iskeyword(p) for p in parts):
        return None
    obj = ns.get(parts[0])
    for part in parts[1:]:
        if obj is None:
            return None
        obj = getattr(obj, part, None)
    return obj if callable(obj) else None


def passes(test, fn):
    try:
        return test(fn) is not False
    except Exception:
        return False


def try_source_literal(value):
    """Return a complete Python literal that round-trips without executing code, or None."""
    text = repr(value)
    try:
        json.dumps(value, allow_nan=False)
        if ast.literal_eval(text) == value:
            return text
    except (ValueError, SyntaxError, TypeError, RecursionError):
        pass
    return None


def source_literal(value):
    """Only emit complete Python literals that can round-trip without executing code."""
    text = try_source_literal(value)
    if text is None:
        fail(f"cannot render {type(value).__name__} as a replayable Python literal")
    return text


def render_suggested_test(name, case, expected, strict=True):
    """Render a replayable assertion and lossless expected literal for a case."""
    try:
        if json.loads(json.dumps(case, allow_nan=False)) != case:
            if strict:
                fail("generated input changes during JSON replay")
            return None, None
    except (TypeError, ValueError):
        if strict:
            fail("generated input changes during JSON replay")
        return None, None
    values = case if isinstance(case, list) else [case]
    lit = source_literal if strict else try_source_literal
    rendered_args = [lit(v) for v in values]
    expected_literal = lit(expected)
    if any(a is None for a in rendered_args) or expected_literal is None:
        return None, None
    call = f"{name}({', '.join(rendered_args)})"
    if expected[0] == "ok":
        rhs = lit(expected[1])
        if rhs is None:
            return None, None
        return f"assert {call} == {rhs}", expected_literal
    if not expected[1].isidentifier() or keyword.iskeyword(expected[1]):
        if strict:
            fail("cannot render exception name in suggested test")
        return None, None
    return f"with pytest.raises({expected[1]}): {call}", expected_literal


def case_features(case):
    """Extract bounded structural diversity features (including string separators) from an input."""
    values = case if isinstance(case, list) else [case]
    feats = set()
    for i, v in enumerate(values):
        if isinstance(v, str):
            for ch in v:
                if not ch.isalnum():
                    feats.add((i, "sep", ch))
        elif type(v) is bool:
            feats.add((i, "bool", v))
        elif type(v) in (int, float):
            feats.add((i, "sign", "neg" if v < 0 else "zero" if v == 0 else "pos"))
        elif isinstance(v, list):
            feats.add((i, "list", "empty" if not v else "len1" if len(v) == 1 else "len2+"))
        elif isinstance(v, dict):
            feats.add((i, "dict", "empty" if not v else "nonempty"))
        elif v is None:
            feats.add((i, "none"))
    return frozenset(feats)


def io_signature(case, expected):
    """Input/output type signature used to group comparable supplemental candidates."""
    values = case if isinstance(case, list) else [case]
    in_types = tuple(type(v).__name__ for v in values)
    out_type = type(expected[1]).__name__ if expected[0] == "ok" else expected[1]
    return in_types, out_type


def preview(value):
    text = repr(value)
    return text if len(text) <= 200 else text[:197] + "..."


def prepare_worker(a):
    adapter, subject = load_adapter(a.adapter)
    eng = engine()
    try:
        wanted = eng.parse_operators(getattr(a, "operators", None))
    except ValueError as exc:
        fail(str(exc))
    source = subject.read_text(encoding="utf-8-sig")
    _, sites, code = eng.build(source, a.function or adapter["FUNCTION"], operators=wanted)
    tests = dict(adapter.get("TESTS", {}))
    for g in json.loads(a.generated.read_text()) if a.generated else []:
        if g["id"] in tests:
            fail(f"generated test ID conflicts with existing test: {g['id']}")
        expected = ast.literal_eval(g["expected_literal"])
        tests[g["id"]] = lambda fn, case=g["case"], expected=expected: same(outcome(fn, case), expected)
    return dict(adapter=adapter, subject=subject, eng=eng, sites=sites, code=code, tests=tests)


def run_task(ctx, mutant_id, a, witnesses=None):
    adapter, subject, eng = ctx["adapter"], ctx["subject"], ctx["eng"]
    sites, code, tests = ctx["sites"], ctx["code"], ctx["tests"]
    original_ns, _ = eng.load(sites, code, None, path=subject)
    mutant_ns, runtime = eng.load(sites, code, mutant_id if mutant_id != "-" else None, path=subject)
    name = adapter["FUNCTION"]
    original = resolve_callable(original_ns, name)
    mutant = resolve_callable(mutant_ns, name)
    if original is None or mutant is None:
        fail(f"{name} is not a callable function or method in {subject.name}")
    if mutant_id == "-":
        failing = [t for t, test in tests.items() if not passes(test, original)]
        return dict(baseline_ok=not failing, failing=failing)
    runtime.reset()
    kills = [t for t, test in tests.items() if not passes(test, mutant)]
    reached_by_tests = runtime.reached or runtime.import_probe["reached"]
    result = dict(id=mutant_id, status="killed" if kills else "survived", kills=kills,
                  reached_by_tests=reached_by_tests)
    if kills or a.search == "none":
        return result

    search = a.search
    if search in ("anneal", "genetic") and not callable(adapter.get("mutate")):
        search = "random"
        result["note"] = "adapter has no mutate(case, rng); used random search"

    if witnesses:
        started_w = time.perf_counter()
        for w in witnesses:
            expected = ast.literal_eval(w["expected_literal"])
            runtime.reset()
            got = outcome(mutant, w["case"])
            if not same(expected, got):
                result.update(search=search, evaluations=0, cache_hits=0,
                              seconds=round(time.perf_counter() - started_w, 4),
                              killed_by_shared_witness=w["id"])
                return result

    rng = random.Random(f"{a.seed}:{mutant_id}")
    sup_policy = getattr(a, "supplemental", "none")
    sup_max_bytes = getattr(a, "supplemental_max_bytes", 2048)
    sup_rng = random.Random(f"{a.seed}:sup:{mutant_id}") if sup_policy != "none" else None
    sup_count = 0
    sup_best = None
    sup_best_score = -1
    use_cache = not getattr(a, "no_cache", False)
    cache = {}
    cache_hits = 0
    evaluations = 0
    seen = dict(reached=0, infected=0)
    best = dict(fitness=math.inf)
    started = time.perf_counter()

    def fitness(case):
        nonlocal evaluations, best, sup_count, sup_best, sup_best_score, cache_hits
        evaluations += 1
        key = None
        if use_cache or sup_policy != "none":
            try:
                key = json.dumps(case, allow_nan=False, sort_keys=True)
            except (TypeError, ValueError):
                key = None
        if use_cache and key is not None and key in cache:
            f, cached_reached, cached_infected = cache[key]
            cache_hits += 1
            seen["reached"] += bool(cached_reached)
            seen["infected"] += bool(cached_infected)
            return f
        expected = outcome(original, case)
        runtime.reset()
        got = outcome(mutant, case)
        probe = runtime.snapshot()
        reached = probe["reached"] or runtime.import_probe["reached"]
        infected = probe["infected"] or runtime.import_probe["infected"]
        seen["reached"] += bool(reached)
        seen["infected"] += bool(infected)
        if not same(expected, got):
            f = 0.0
        elif not reached:
            f = 100.0
        elif not infected:
            d = probe["distance"]
            f = 1 + (math.log1p(d) if math.isfinite(d) else 50)
        else:
            f = 0.5
        if f < best["fitness"]:
            best = dict(fitness=f, case=case, expected=expected, got=got, evaluation=evaluations)
        if use_cache and key is not None and f > 0:
            cache[key] = (f, bool(reached), bool(infected))
        if sup_policy != "none" and f > 0 and expected[0] == "ok" and expected[1] is not None:
            if key is not None and len(key.encode("utf8")) <= sup_max_bytes:
                if sup_policy == "random":
                    sup_count += 1
                    if sup_rng.randrange(sup_count) == 0:
                        sup_best = (case, expected)
                else:
                    sc = len(case_features(case))
                    if sc > sup_best_score:
                        sup_best_score = sc
                        sup_best = (case, expected)
        return f

    def generate():
        case = adapter["generate"](rng)
        json.dumps(case)
        return case

    def neighbor(case):
        new = adapter["mutate"](json.loads(json.dumps(case)), rng)
        json.dumps(new)
        return new

    try:
        if search == "random":
            while evaluations < a.budget and best["fitness"] > 0:
                fitness(generate())
        elif search == "anneal":
            current = generate()
            energy = fitness(current)
            while evaluations < a.budget and best["fitness"] > 0:
                t = 2.0 * (0.01 / 2.0) ** (evaluations / max(1, a.budget - 1))
                candidate = generate() if rng.random() < 0.1 else neighbor(current)
                e = fitness(candidate)
                if e <= energy or rng.random() < math.exp((energy - e) / t):
                    current, energy = candidate, e
        else:  # genetic
            size = max(4, min(20, a.budget // 10))
            population = []
            while len(population) < size and evaluations < a.budget and best["fitness"] > 0:
                case = generate()
                population.append((fitness(case), case))
            cross = adapter.get("crossover")
            while evaluations < a.budget and best["fitness"] > 0:
                population.sort(key=lambda x: x[0])
                children = population[:2]  # elitism
                while len(children) < size and evaluations < a.budget and best["fitness"] > 0:
                    pa = min(rng.sample(population, 3), key=lambda x: x[0])[1]
                    pb = min(rng.sample(population, 3), key=lambda x: x[0])[1]
                    child = cross(pa, pb, rng) if callable(cross) and rng.random() < 0.7 else pa
                    if rng.random() < 0.9:
                        child = neighbor(child)
                    children.append((fitness(child), child))
                population = children
    except (TypeError, ValueError) as exc:
        if "JSON" in str(exc) or "serializable" in str(exc):
            fail(f"inputs must be JSON-compatible: {exc}")
        raise
    result.update(search=search, evaluations=evaluations, cache_hits=cache_hits,
                  seconds=round(time.perf_counter() - started, 4),
                  best_energy=round(best["fitness"], 6), reached_in=seen["reached"], infected_in=seen["infected"])
    if best["fitness"] == 0:
        expected = best["expected"]
        case = best["case"]
        test, expected_literal = render_suggested_test(name, case, expected, strict=True)
        result.update(killing_case=case, found_at=best["evaluation"],
                      original_output=[expected[0], preview(expected[1])],
                      mutant_output=[best["got"][0], preview(best["got"][1])], suggested_test=test,
                      expected_literal=expected_literal)
    else:
        f = best["fitness"]
        result["diagnosis"] = ("not_reached" if f >= 100 else "not_infected" if f >= 1 else "not_propagated"
                               if f > 0 else None)
        if sup_policy != "none" and sup_best is not None:
            sup_case, sup_expected = sup_best
            sup_test, sup_lit = render_suggested_test(name, sup_case, sup_expected, strict=False)
            if sup_test is not None and sup_lit is not None:
                result["supplemental_candidate"] = dict(
                    case=sup_case, expected_literal=sup_lit, suggested_test=sup_test,
                    original_output=[sup_expected[0], preview(sup_expected[1])])
    return result


def worker(a):
    witnesses = json.loads(a.witnesses.read_text(encoding="utf8")) if getattr(a, "witnesses", None) else None
    return run_task(prepare_worker(a), a.worker, a, witnesses=witnesses)


def worker_loop(a):
    """Serve multiple mutants with one precompiled schema and recycle if global state changes."""
    global _IPC_OUT, _IPC_TOKEN
    _IPC_OUT = sys.stdout
    _IPC_TOKEN = a.worker_loop + ":"
    sys.stdout = sys.stderr
    ctx = prepare_worker(a)
    clean_env = dict(os.environ)
    clean_cwd = os.getcwd()
    clean_path = list(sys.path)
    clean_modules = set(sys.modules)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        task_args = argparse.Namespace(**dict(vars(a), search=req.get("search", a.search),
                                              budget=req.get("budget", a.budget),
                                              seed=req.get("seed", a.seed)))
        result = run_task(ctx, req["id"], task_args, witnesses=req.get("witnesses"))
        dirty = (os.environ != clean_env or os.getcwd() != clean_cwd
                 or list(sys.path) != clean_path or set(sys.modules) != clean_modules)
        _IPC_OUT.write(_IPC_TOKEN + json.dumps(dict(result=result, dirty=dirty)) + "\n")
        _IPC_OUT.flush()
        if dirty:
            break
    return 0


# Parent side -----------------------------------------------------------------

def spawn(a, mutant_id, generated=None, witnesses=None):
    command = [sys.executable, "-B", str(Path(__file__).resolve()), str(a.adapter), "--worker", mutant_id,
               "--search", a.search, "--budget", str(a.budget), "--seed", str(a.seed)]
    if a.function:
        command += ["--function", a.function]
    if getattr(a, "operators", None):
        command += ["--operators", a.operators]
    if getattr(a, "no_cache", False):
        command += ["--no-cache"]
    if getattr(a, "supplemental", "none") != "none":
        command += ["--supplemental", a.supplemental,
                    "--supplemental-max-bytes", str(a.supplemental_max_bytes)]
    if generated:
        command += ["--generated", str(generated)]
    if witnesses:
        command += ["--witnesses", str(witnesses)]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        return dict(id=mutant_id, status="timeout")
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return dict(id=mutant_id, status="error", detail=(proc.stderr or proc.stdout)[-500:])
    if proc.returncode == 3 or data.get("status") == "ERROR":
        fail(data.get("error", "worker failed"))
    return data


class WorkerSlot:
    """One persistent worker process with cross-platform timeout enforcement and recycling."""

    def __init__(self, args, generated=None):
        self.args = args
        self.generated = generated
        self.proc = None
        self.token = None
        self.out_q = None
        self.stderr_chunks = []
        self.stdout_thread = None
        self.stderr_thread = None

    def _start(self):
        self.token = secrets.token_hex(8)
        prefix = self.token + ":"
        command = [sys.executable, "-B", str(Path(__file__).resolve()), str(self.args.adapter),
                   "--worker-loop", self.token, "--search", self.args.search,
                   "--budget", str(self.args.budget), "--seed", str(self.args.seed)]
        if self.args.function:
            command += ["--function", self.args.function]
        if getattr(self.args, "operators", None):
            command += ["--operators", self.args.operators]
        if getattr(self.args, "no_cache", False):
            command += ["--no-cache"]
        if getattr(self.args, "supplemental", "none") != "none":
            command += ["--supplemental", self.args.supplemental,
                        "--supplemental-max-bytes", str(self.args.supplemental_max_bytes)]
        if self.generated:
            command += ["--generated", str(self.generated)]
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, bufsize=1)
        self.out_q = queue.Queue()
        self.stderr_chunks = []

        def read_stdout(stream, q, marker):
            try:
                for raw in stream:
                    if raw.startswith(marker):
                        q.put(raw[len(marker):])
            finally:
                q.put(None)

        def read_stderr(stream, chunks):
            try:
                for raw in stream:
                    chunks.append(raw)
                    if len(chunks) > 64:
                        del chunks[:-32]
            except ValueError:
                pass

        self.stdout_thread = threading.Thread(target=read_stdout, args=(self.proc.stdout, self.out_q, prefix),
                                              daemon=True)
        self.stderr_thread = threading.Thread(target=read_stderr, args=(self.proc.stderr, self.stderr_chunks),
                                              daemon=True)
        self.stdout_thread.start()
        self.stderr_thread.start()

    def close(self, kill=False):
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        if kill:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except OSError:
                pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass
        if self.stdout_thread:
            self.stdout_thread.join(timeout=1)
        if self.stderr_thread:
            self.stderr_thread.join(timeout=1)

    def _drain_failure(self, mutant_id):
        try:
            line = self.out_q.get(timeout=0.5)
        except queue.Empty:
            line = None
        if line:
            try:
                payload = json.loads(line)
                if payload.get("status") == "ERROR":
                    self.close(kill=False)
                    raise FatalError(payload.get("error", "worker failed"))
            except ValueError:
                pass
        rc = self.proc.wait(timeout=2) if self.proc is not None else None
        detail = "".join(self.stderr_chunks)[-500:]
        self.close(kill=True)
        if rc == 3:
            raise FatalError(detail or "worker failed")
        return dict(id=mutant_id, status="error", detail=detail)

    def run(self, mutant_id, search=None, budget=None, seed=None, witnesses=None):
        fresh = self.proc is None or self.proc.poll() is not None
        if fresh:
            self.close(kill=True)
            self._start()
        req = dict(id=mutant_id, search=search or self.args.search,
                   budget=self.args.budget if budget is None else budget,
                   seed=self.args.seed if seed is None else seed)
        if witnesses:
            req["witnesses"] = witnesses
        wire = json.dumps(req) + "\n"
        try:
            self.proc.stdin.write(wire)
            self.proc.stdin.flush()
        except OSError:
            if fresh:
                return self._drain_failure(mutant_id)
            self.close(kill=True)
            self._start()
            try:
                self.proc.stdin.write(wire)
                self.proc.stdin.flush()
            except OSError:
                return self._drain_failure(mutant_id)
        try:
            line = self.out_q.get(timeout=self.args.timeout)
        except queue.Empty:
            self.close(kill=True)
            return dict(id=mutant_id, status="timeout")
        if line is None:
            rc = self.proc.wait()
            detail = "".join(self.stderr_chunks)[-500:]
            self.close(kill=False)
            if rc == 3:
                raise FatalError(detail or "worker failed")
            return dict(id=mutant_id, status="error", detail=detail)
        try:
            payload = json.loads(line)
        except ValueError:
            detail = "".join(self.stderr_chunks)[-500:]
            self.close(kill=True)
            return dict(id=mutant_id, status="error", detail=detail)
        if payload.get("status") == "ERROR":
            self.close(kill=False)
            raise FatalError(payload.get("error", "worker failed"))
        if payload.get("dirty"):
            self.close(kill=False)
        return payload["result"]


class WorkerPool:
    """Bounded pool of reusable worker processes with clean teardown."""

    def __init__(self, args, generated=None):
        self.args = args
        self.generated = generated
        self.slots = [WorkerSlot(args, generated) for _ in range(args.jobs)]
        self.available = queue.Queue()
        for slot in self.slots:
            self.available.put(slot)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def close(self):
        for slot in self.slots:
            slot.close(kill=False)

    def run(self, mutant_id, search=None, budget=None, seed=None, witnesses=None):
        slot = self.available.get()
        try:
            return slot.run(mutant_id, search=search, budget=budget, seed=seed, witnesses=witnesses)
        finally:
            self.available.put(slot)

    def run_all(self, mutants, describe, search=None, witnesses=None):
        if self.args.jobs == 1 or len(mutants) <= 1:
            rows = [self.run(m["id"], search=search, witnesses=witnesses) for m in mutants]
        else:
            with ThreadPoolExecutor(max_workers=min(self.args.jobs, len(mutants))) as executor:
                rows = list(executor.map(lambda m: self.run(m["id"], search=search, witnesses=witnesses), mutants))
        return [dict(r, **describe[r["id"]]) for r in rows]


def matrix(test_ids, rows):
    def row(r):
        if r["status"] in ("killed", "survived"):
            return dict(status=r["status"], kills=r.get("kills", []))
        if r["status"] == "equivalent":
            return dict(status="equivalent", evidence=r["evidence"])
        return dict(status=r["status"])
    return dict(baseline_ok=True, tests=test_ids, rows={r["id"]: row(r) for r in rows})


def dead_code_hints(before, after_rows, mutants):
    """Flag code that a whole search could not make matter: a hint to review, not a proof.

    no_effect: the search executed the mutated code and changed the value of the mutated
    expression, yet the output never changed. The expression is probably redundant, like a
    clamp that never clamps, and its mutant is probably equivalent.
    unreachable: no input reached the mutated line. The code may be unreachable, or the
    generator may be too narrow to reach it.
    """
    final = {r["id"]: r["status"] for r in after_rows}
    source = {m["id"]: m for m in mutants}
    hints = []
    for r in before:
        if final.get(r["id"]) not in ("survived", "equivalent") or not r.get("evaluations"):
            continue
        if r.get("diagnosis") == "not_propagated" and r.get("infected_in"):
            kind = "no_effect"
            why = (f"the mutated expression changed value in {r['infected_in']} of {r['evaluations']} "
                   f"evaluations, but the output never changed")
        elif r.get("diagnosis") == "not_reached":
            kind = "unreachable"
            why = f"no input reached this line in {r['evaluations']} evaluations"
        else:
            continue
        hints.append(dict(id=r["id"], kind=kind, line=r["line"], source_line=source[r["id"]]["source_line"],
                          mutated_line=r["mutated_line"], detail=why))
    # One hint per line is enough; keep the first mutant that revealed it.
    return list({(h["line"], h["kind"]): h for h in reversed(hints)}.values())[::-1]


def equivalences(adapter, describe):
    """Validate the adapter's EQUIVALENT claims against the mutants built now."""
    claims = adapter.get("EQUIVALENT", {})
    if not isinstance(claims, dict):
        fail("EQUIVALENT must map mutant IDs to a reason")
    result = {}
    for mid, claim in claims.items():
        if isinstance(claim, str):
            claim = dict(evidence=claim)
        if not isinstance(claim, dict) or not isinstance(claim.get("evidence"), str) or not claim["evidence"].strip():
            fail(f"EQUIVALENT {mid} needs a written evidence string")
        if mid not in describe:
            fail(f"EQUIVALENT names {mid}, which is not a mutant of this subject")
        if "mutated" in claim and claim["mutated"] not in (describe[mid]["mutated"], describe[mid]["mutated_line"]):
            fail(f"EQUIVALENT {mid} expected {claim['mutated']!r} but the mutant is now "
                 f"{describe[mid]['mutated_line']!r}; the code changed, so review the claim again")
        result[mid] = claim["evidence"].strip()
    return result


def settle(rows, claims):
    """A surviving mutant with a claim becomes equivalent; a killed one refutes its claim."""
    settled = []
    for r in rows:
        if r["id"] in claims and r["status"] == "survived":
            r = dict(r, status="equivalent", evidence=claims[r["id"]])
        elif r["id"] in claims and r["status"] == "killed":
            r = dict(r, equivalence_refuted=True)
        settled.append(r)
    return settled


def emit(report, path):
    text = json.dumps(report, indent=2)
    if path:
        path.write_text(text + "\n", encoding="utf8")
    print(text)
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[report["status"]]


def select_supplemental(before, generated, policy, seed):
    """Choose at most one bounded additive case from unsuccessful workers (ADR-014)."""
    candidates = []
    for row in before:
        cand = row.pop("supplemental_candidate", None)
        if cand is not None and "killing_case" not in row:
            candidates.append((row["id"], cand))
    if policy == "none" or not candidates:
        return []
    retained_keys = {json.dumps(g["case"], allow_nan=False, sort_keys=True) for g in generated}
    retained_by_sig = {}
    for g in generated:
        expected = ast.literal_eval(g["expected_literal"])
        if expected[0] == "ok" and expected[1] is not None:
            sig = io_signature(g["case"], expected)
            retained_by_sig.setdefault(sig, set()).update(case_features(g["case"]))
    eligible = []
    for mid, cand in candidates:
        key = json.dumps(cand["case"], allow_nan=False, sort_keys=True)
        if key in retained_keys:
            continue
        expected = ast.literal_eval(cand["expected_literal"])
        sig = io_signature(cand["case"], expected)
        if retained_by_sig and sig not in retained_by_sig:
            continue
        eligible.append((mid, cand, sig))
    if not eligible:
        return []
    chosen = None
    if policy == "random":
        chosen = random.Random(f"{seed}:sup:select").choice(eligible)
    else:
        best_gain = 0
        for item in eligible:
            _, cand, sig = item
            known = retained_by_sig.get(sig, set())
            gain = len(case_features(cand["case"]) - known)
            if gain > best_gain:
                best_gain = gain
                chosen = item
    if chosen is None:
        return []
    mid, cand, _ = chosen
    return [dict(id="sup_" + mid, kind="supplemental", policy=policy, source_mutant=mid,
                 kills_target=None, case=cand["case"], expected_literal=cand["expected_literal"],
                 suggested_test=cand["suggested_test"])]


def main():
    p = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("adapter", type=Path)
    p.add_argument("--search", choices=("anneal", "genetic", "random", "none"), default="anneal")
    p.add_argument("--budget", type=int, default=500, help="fitness evaluations per surviving mutant")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--timeout", type=float, default=20, help="seconds per mutant process")
    p.add_argument("--function", help="restrict mutants to this function or class (default: FUNCTION)")
    p.add_argument("--operators", help="comma-separated operator subset (default: ROR,AOR,CRP,NEG; opt-in: LOR,AUG,ICR,MCR,BCR or 'all')")
    p.add_argument("--only", help="comma-separated mutant IDs")
    p.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="mutant processes in parallel")
    p.add_argument("--isolate-process", action="store_true",
                   help="spawn a fresh Python process per mutant instead of using a bounded worker pool")
    p.add_argument("--no-cache", action="store_true",
                   help="disable worker-local canonical input memoization during search")
    p.add_argument("--no-witness-sharing", action="store_true",
                   help="hunt each surviving mutant independently without sharing witnesses within the run")
    p.add_argument("--supplemental", choices=("none", "novel", "random"), default="none",
                   help="optionally retain at most one bounded additive case from unsuccessful searches")
    p.add_argument("--supplemental-max-bytes", type=int, default=2048,
                   help="maximum serialized JSON byte size for a supplemental candidate")
    p.add_argument("--out", type=Path, help="also write the full report to this JSON file")
    p.add_argument("--worker", help=argparse.SUPPRESS)
    p.add_argument("--worker-loop", help=argparse.SUPPRESS)
    p.add_argument("--generated", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--witnesses", type=Path, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.budget < 1 or not 0 < a.timeout < math.inf or a.jobs < 1 or a.supplemental_max_bytes < 1:
        fail("budget, timeout, jobs and supplemental-max-bytes must be positive")
    if a.worker:
        print(json.dumps(worker(a)))
        return 0
    if a.worker_loop:
        return worker_loop(a)

    adapter, subject = load_adapter(a.adapter)
    eng = engine()
    try:
        wanted_ops = eng.parse_operators(a.operators)
    except ValueError as exc:
        fail(str(exc))
    try:
        source = subject.read_text(encoding="utf-8-sig")
        mutants, _, _ = eng.build(source, a.function or adapter["FUNCTION"], operators=wanted_ops)
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        fail(f"cannot build mutants for {subject}: {exc}")
    describe = {m["id"]: dict(operator=m["operator"], line=m["line"], original=m["original"],
                              mutated=m["mutated"], mutated_line=m["mutated_line"]) for m in mutants}
    claims = equivalences(adapter, describe)

    if a.only is not None:
        wanted = {mid.strip() for mid in a.only.split(",")}
        missing = wanted.difference(m["id"] for m in mutants)
        if missing:
            fail("unknown mutant IDs in --only: " + ", ".join(repr(mid) for mid in sorted(missing)))
        mutants = [m for m in mutants if m["id"] in wanted]
    if not mutants:
        fail("no mutants to run")
    test_ids = list(adapter.get("TESTS", {}))

    def hunt_waves(exec_batch, stage1a_rows, args):
        rows_by_id = {r["id"]: r for r in stage1a_rows}
        survivor_mutants = [m for m in mutants if rows_by_id[m["id"]]["status"] == "survived"]
        shared = []
        for start in range(0, len(survivor_mutants), args.jobs):
            wave = survivor_mutants[start:start + args.jobs]
            wave_rows = exec_batch(wave, shared)
            for r in wave_rows:
                rows_by_id[r["id"]] = r
                if "killing_case" in r:
                    shared.append(dict(id="gen_" + r["id"], case=r["killing_case"],
                                       expected_literal=r["expected_literal"]))
        return [rows_by_id[m["id"]] for m in mutants]

    def run_pass(args, generated=None):
        share = generated is None and args.search != "none" and not args.no_witness_sharing
        if args.isolate_process:
            base = spawn(args, "-", generated)
            if not base.get("baseline_ok"):
                return base, None
            if generated is None:
                progress(f"breeding {len(mutants)} mutants of {subject.name}; hunting survivors with {args.search} search")
            if not share:
                with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                    rows = pool.map(lambda m: spawn(args, m["id"], generated), mutants)
                    return base, [dict(r, **describe[r["id"]]) for r in rows]
            quiet_args = argparse.Namespace(**dict(vars(args), search="none", supplemental="none"))
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                stage1a = [dict(r, **describe[r["id"]])
                           for r in pool.map(lambda m: spawn(quiet_args, m["id"]), mutants)]

            def exec_iso_wave(wave, shared):
                if shared:
                    with tempfile.TemporaryDirectory(prefix="mutantqa-w-") as wtmp:
                        wfile = Path(wtmp) / "witnesses.json"
                        wfile.write_text(json.dumps(shared), encoding="utf8")
                        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                            rows = list(pool.map(lambda m: spawn(args, m["id"], witnesses=wfile), wave))
                else:
                    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                        rows = list(pool.map(lambda m: spawn(args, m["id"]), wave))
                return [dict(r, **describe[r["id"]]) for r in rows]

            return base, hunt_waves(exec_iso_wave, stage1a, args)
        with WorkerPool(args, generated) as pool:
            base = pool.run("-")
            if not base.get("baseline_ok"):
                return base, None
            if generated is None:
                progress(f"breeding {len(mutants)} mutants of {subject.name}; hunting survivors with {args.search} search")
            if not share:
                return base, pool.run_all(mutants, describe)
            stage1a = pool.run_all(mutants, describe, search="none")
            return base, hunt_waves(
                lambda wave, shared: pool.run_all(wave, describe, search=args.search, witnesses=shared or None),
                stage1a, args)

    try:
        baseline, before = run_pass(a)
    except FatalError as exc:
        fail(str(exc))
    report = dict(subject=subject.name, function=adapter["FUNCTION"], search=a.search, budget=a.budget,
                  seed=a.seed, mutants=len(mutants), tests=test_ids, baseline=baseline)
    if before is None:
        report["status"] = "BLOCKED"
        return emit(report, a.out)
    generated = [dict(id="gen_" + r["id"], case=r["killing_case"], expected_literal=r["expected_literal"],
                      kills_target=r["id"],
                      suggested_test=r["suggested_test"]) for r in before if "killing_case" in r]
    supplemental = select_supplemental(before, generated, a.supplemental, a.seed)
    for row in before:
        if "expected_literal" in row:
            # Preserve the public JSON field. Replay uses the lossless literal above.
            row["expected"] = ast.literal_eval(row.pop("expected_literal"))
    replay_cases = generated + supplemental
    after_rows = before
    if replay_cases:
        with tempfile.TemporaryDirectory(prefix="mutantqa-") as temp:
            gen_file = Path(temp) / "generated.json"
            gen_file.write_text(json.dumps(replay_cases), encoding="utf8")
            quiet = argparse.Namespace(**dict(vars(a), search="none", supplemental="none"))
            try:
                replay, replayed_rows = run_pass(quiet, gen_file)
            except FatalError as exc:
                fail(str(exc))
            if replayed_rows is None:
                progress("incomplete matrix: generated baseline failed, no additional kills verified")
                report.update(status="BLOCKED", generated_baseline=replay, before=matrix(test_ids, before))
                return emit(report, a.out)
            after_rows = replayed_rows
    after_tests = test_ids + [g["id"] for g in replay_cases]
    before, after_rows = settle(before, claims), settle(after_rows, claims)
    refuted = [r["id"] for r in after_rows if r.get("equivalence_refuted")]
    if claims:
        progress(f"{sum(r['status'] == 'equivalent' for r in after_rows)} marked equivalent"
                 + (f"; refuted by a kill: {', '.join(refuted)}" if refuted else ""))
    incomplete = [r["id"] for r in after_rows if r["status"] not in ("killed", "survived", "equivalent")]
    initial = {r["id"] for r in before if r["status"] == "killed"}
    additional = {r["id"] for r in after_rows if r["status"] == "killed"} - initial
    suffix = " (incomplete matrix)" if incomplete else ""
    case_label = "case" if len(generated) == 1 else "cases"
    mutant_label = "mutant" if len(additional) == 1 else "mutants"
    sup_note = f", {len(supplemental)} supplemental" if supplemental else ""
    progress(f"{len(initial)} killed by existing tests, {len(generated)} generated {case_label}{sup_note}, "
             f"{len(additional)} additional {mutant_label} killed{suffix}")
    survivors = [r["id"] for r in after_rows if r["status"] == "survived"]
    hints = dead_code_hints(before, after_rows, mutants)
    for h in hints:
        progress(f"possible dead code, line {h['line']}: {h['source_line']} ({h['kind'].replace('_', ' ')})")
    report.update(status="BLOCKED" if incomplete else "FAIL" if survivors else "PASS",
                  killed_before=sum(r["status"] == "killed" for r in before),
                  killed_after=sum(r["status"] == "killed" for r in after_rows),
                  found_by_search=len(generated), survivors_after=survivors, incomplete=incomplete,
                  equivalent=[dict(id=r["id"], mutated_line=r["mutated_line"], evidence=r["evidence"])
                              for r in after_rows if r["status"] == "equivalent"],
                  equivalence_refuted=refuted, dead_code_hints=hints,
                  generated_tests=[{k: g[k] for k in ("id", "kills_target", "case", "suggested_test")}
                                   for g in generated],
                  results=before, before=matrix(test_ids, before), after=matrix(after_tests, after_rows))
    if a.supplemental != "none":
        report["supplemental_policy"] = a.supplemental
        report["supplemental_tests"] = [{k: s[k] for k in ("id", "kind", "policy", "source_mutant",
                                                           "case", "suggested_test")} for s in supplemental]
    return emit(report, a.out)


if __name__ == "__main__":
    sys.exit(main())
