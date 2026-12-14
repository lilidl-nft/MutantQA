"""Run one deterministic JSON property from a trusted local adapter."""
import argparse, hashlib, json, random, runpy, sys
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("adapter", type=Path)
p.add_argument("--seed", type=int, default=42)
p.add_argument("--cases", type=int, default=200)
a = p.parse_args()
if a.cases < 1:
    p.error("cases must be positive")
sys.path.insert(0, str(a.adapter.resolve().parent))
m = runpy.run_path(str(a.adapter))
rng = random.Random(a.seed)

def encode(x):
    return json.dumps(x, allow_nan=False, sort_keys=True, ensure_ascii=True)

def check(raw):
    result = m["check"](json.loads(raw))
    if type(result) is not bool:
        raise TypeError("check must return bool")
    return result

seen = set()
out = dict(seed=a.seed, requested=a.cases, discarded=0, shrink_attempts=0)
for i in range(a.cases):
    case = encode(m["generate"](rng))
    seen.add(case)
    out.update(executed=i+1, distinct=len(seen))
    if not check(case):
        best = case
        tried = {case}
        if "shrink" in m:
            while out["shrink_attempts"] < 100:
                for x in m["shrink"](json.loads(best)):
                    out["shrink_attempts"] += 1
                    raw = encode(x)
                    if raw not in tried and (len(raw), raw) < (len(best), best) and not check(raw):
                        best = raw
                        tried.add(raw)
                        break
                    if out["shrink_attempts"] >= 100:
                        break
                else:
                    break
        unstable = check(best)
        out.update(status="BLOCKED" if unstable else "FAIL", index=i,
                   reduced_case=json.loads(best), original_sha256=hashlib.sha256(case.encode()).hexdigest())
        print(json.dumps(out))
        sys.exit(2 if unstable else 1)
print(json.dumps(dict(out, status="PASS")))
