"""Install the five local skills for this user. Never replace existing local edits."""
import argparse, hashlib, json, os, shutil, sys
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("--home",type=Path,help="Alternate profile for an isolated installation")
p.add_argument("--omp",action="store_true",help="Also install in the local OMP profile")
p.add_argument("--claude",action="store_true",help="Also install in Claude Code")
p.add_argument("--antigravity",action="store_true",help="Also install for Antigravity App and CLI")
p.add_argument("--all",action="store_true",help="Install for Codex, OMP, Claude Code and Antigravity")
p.add_argument("--check",action="store_true",help="Verify installed files without copying")
args=p.parse_args()
src=Path(__file__).resolve().parent/"skills"
home=(args.home or Path.home()).resolve()
targets=[home/".agents"/"skills"]
if args.omp or args.all:
    targets.append(home/".omp"/"agent"/"skills")
if args.claude or args.all:
    config=os.getenv("CLAUDE_CONFIG_DIR") if args.home is None else None
    targets.append((Path(config).expanduser() if config else home/".claude")/"skills")
if args.antigravity or args.all:
    targets.append(home/".gemini"/"config"/"skills")
targets=list(dict.fromkeys(targets))
names=("property-based-testing","fault-injection","mutation-analysis","resource-profiling","quality-gate")

def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def files(folder):
    return {p.relative_to(folder).as_posix():digest(p) for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc"}

expected=json.loads((src.parent/"checksums.json").read_text(encoding="utf8"))
jobs=[]
for name in names:
    package=src/name
    if files(package)!=expected[name] or "SKILL.md" not in expected[name]:
        sys.exit("Source integrity check failed: "+name)
    for target in targets:
        dest=target/name
        if dest.exists() or dest.is_symlink():
            if dest.is_symlink() or not dest.is_dir() or files(dest)!=expected[name]:
                sys.exit("Different local skill preserved: "+str(dest))
        elif args.check:
            sys.exit("Missing: "+str(dest))
        else:
            jobs.append((package,dest))
blocked=set()
for package,dest in jobs:
    if dest.parent in blocked:
        continue
    try:
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copytree(package,dest,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    except OSError as exc:
        blocked.add(dest.parent)
        print("Installation failed:",dest.parent,exc,file=sys.stderr)
for target in targets:
    if target in blocked:
        continue
    for name in names:
        if files(target/name)!=expected[name]:
            sys.exit("Installation mismatch: "+name)
    print("OK 5/5",target)
if blocked:
    sys.exit(1)
print("quality-gate | property-based-testing | fault-injection | mutation-analysis | resource-profiling")
