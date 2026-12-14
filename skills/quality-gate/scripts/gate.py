"""Validate evidence receipts offline. Hashes detect changes, not authorship."""
import argparse, hashlib, json, sys
from pathlib import Path

steps=["preflight","baseline","property-based-testing","fault-injection","mutation-analysis",
       "integration","resource-profiling","regression"]
p=argparse.ArgumentParser()
p.add_argument("action", choices=("init","check","seal"))
p.add_argument("file",type=Path)
p.add_argument("--revision",required=True)
p.add_argument("--scope")
a=p.parse_args()
root=a.file.resolve().parent

def text(v):
    return isinstance(v,str) and bool(v.strip())

def render(d):
    return json.dumps(d,ensure_ascii=False,indent=2)+"\n"

if not text(a.revision):
    p.error("revision required")
if a.action=="init":
    if not text(a.scope):
        p.error("scope required")
    data=dict(scope=a.scope,revision=a.revision,steps=[
        dict(name=s,status="PENDING",command="",criterion="",evidence="",metrics={}) for s in steps])
    root.mkdir(parents=True,exist_ok=True)
    with a.file.open("x", encoding="utf8") as f:
        f.write(render(data))
    print(json.dumps(dict(status="PENDING",next=steps[0])))
    sys.exit(0)

data=json.loads(a.file.read_text(encoding="utf-8-sig"))
rows=data["steps"]
if not text(data.get("scope")) or data["revision"]!=a.revision or [r["name"] for r in rows]!=steps:
    p.error("wrong scope, revision or step order")
gaps, failed, digests, pending = [],[],{},[]
for r in rows:
    name=r["name"]
    status=r["status"]
    if status=="PENDING":
        gaps.append(name)
        pending.append(name)
        continue
    if status not in ("PASS","FAIL","BLOCKED"):
        p.error("unknown status: "+name)
    if status=="FAIL":
        failed.append(name)
    if status=="BLOCKED":
        gaps.append(name)
    if not all(text(r.get(k)) for k in ("evidence","criterion","command")) or not isinstance(r.get("metrics"),dict) or not r["metrics"]:
        p.error("incomplete evidence: "+name)
    rel=Path(r["evidence"])
    path=(root/rel).resolve()
    if rel.is_absolute() or not path.is_relative_to(root) or path==a.file.resolve() or not path.is_file() or not path.stat().st_size:
        p.error("invalid evidence file: "+name)
    with path.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    snapshot=json.dumps({k:v for k,v in r.items() if k not in ("sha256","record_sha256")},sort_keys=True)
    record=hashlib.sha256((a.revision+"\n"+data["scope"]+"\n"+snapshot+"\n"+digest).encode()).hexdigest()
    if "record_sha256" in r and r["record_sha256"]!=record:
        p.error("changed record: "+name)
    if "sha256" in r and r["sha256"]!=digest:
        p.error("changed evidence: "+name)
    if a.action=="seal":
        r["sha256"]=digest
        r["record_sha256"]=record
    if not r.get("sha256") or not r.get("record_sha256"):
        gaps.append(name)
    digests[name]=digest
if a.action=="seal":
    tmp=a.file.with_name(a.file.name+".new")
    with tmp.open("x",encoding="utf8") as f:
        f.write(render(data))
    tmp.replace(a.file)
verdict="NO-GO" if failed else "BLOCKED" if gaps else "GO"
if a.action=="seal":
    def cell(value):
        return str(value).replace("|", " / ").replace("\n"," ")
    lines=["# QA · "+cell(data["scope"]), "", "**"+verdict+"** · "+cell(a.revision), "",
           "| Stage | Status | Criterion | Metrics | Evidence |","|---|---|---|---|---|"]
    for r in rows:
        values=[r["name"],r["status"],r["criterion"],json.dumps(r["metrics"],ensure_ascii=False),r["evidence"]]
        lines.append("| "+" | ".join(map(cell,values))+" |")
    lines += ["", "## Reproduction", ""]
    for r in rows:
        if r["command"]:
            lines.append("- "+r["name"]+" — "+cell(r["command"]))
    report=a.file.with_suffix(".report.md")
    if report.is_symlink() or report.resolve()==a.file.resolve():
        p.error("unsafe report path")
    report.write_text("\n".join(lines)+"\n",encoding="utf8")
print(json.dumps(dict(verdict=verdict,failed=failed,incomplete=list(dict.fromkeys(gaps)),
                      next=next(iter(pending+failed+gaps),None),sha256=digests)))
sys.exit({"GO":0,"NO-GO":1,"BLOCKED":2}[verdict])
