import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
plan = data["plan"]
if not isinstance(plan,list) or not plan or not all(isinstance(k,str) and k.strip() for k in plan) or len(set(plan)) != len(plan):
    raise SystemExit("Invalid fault plan")
seen, failures, gaps = set(), [], []
if data.get("baseline_ok") is not True:
    gaps.append("baseline")
for row in data["observations"]:
    k = row["id"]
    if k not in plan or k in seen or row.get("injected") is not True:
        gaps.append(k)
    seen.add(k)
    if not all(type(row.get(x)) is int and row[x] > 0 for x in ("attempts","limit")) or not all(
        type(row.get(x)) is bool for x in ("state_ok","recovered")) or not all(
        isinstance(row.get(x), str) and row[x].strip() for x in ("expected","actual")):
        gaps.append(k)
    elif row["actual"] != row["expected"] or not row["state_ok"] or not row["recovered"] or row["attempts"] > row["limit"]:
        failures.append(k)
gaps.extend(sorted(set(plan)-seen))
status = "BLOCKED" if gaps else "FAIL" if failures else "PASS"
print(json.dumps(dict(status=status, failures=failures, incomplete=gaps, planned=len(plan))))
sys.exit({"BLOCKED":2,"FAIL":1,"PASS":0}[status])
