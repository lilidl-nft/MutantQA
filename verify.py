"""Exercise the installed bundle in a disposable user profile, offline."""
import importlib.util, json, random, shutil, subprocess, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parent
SKILLS=7

def run(*args,code=0,env=None):
    r=subprocess.run([sys.executable,"-B",*map(str,args)],capture_output=True,text=True,cwd=work,timeout=120,env=env)
    if r.returncode!=code:
        raise RuntimeError((args,r.returncode,r.stdout,r.stderr))
    return r.stdout

def save(p,v):
    p.write_text(json.dumps(v),encoding="utf8")

def check(x,what="Unexpected outcome"):
    if not x:
        raise RuntimeError(what)

def error(*args):
    """A tool or input error must exit 3 with JSON, never look like a verdict."""
    out=json.loads(run(*args,code=3))
    check(out.get("error"),args)

with tempfile.TemporaryDirectory() as tmp:
    work=Path(tmp)
    install=[root/"install.py","--home",work,"--all"]
    run(*install)
    run(*install)
    result=run(*install,"--check")
    check(result.count(f"OK {SKILLS}/{SKILLS}")==4,result)
    for subpath in (".claude/skills",".gemini/config/skills",".omp/agent/skills",".agents/skills"):
        check(len(list((work/subpath).glob("*/SKILL.md")))==SKILLS,subpath)
    run(root/"install.py","--home",work,"--claude","--antigravity","--check")
    only=work/"only-omp"
    out=run(root/"install.py","--home",only,"--omp")
    check(out.count(f"OK {SKILLS}/{SKILLS}")==1 and not (only/".agents").exists(),"--omp installs only omp")
    check(run(root/"install.py","--home",only/"default").count(f"OK {SKILLS}/{SKILLS}")==1 and (only/"default"/".agents"/"skills").is_dir(),"default is Codex")
    base=work/".agents"/"skills"

    # A check must leave every installation untouched, including recovery copies.
    backup = base/".mutantqa-tmp-backup"/"prior.old"
    backup.mkdir(parents=True)
    (backup/"note").write_text("preserve")
    run(*install,"--check")
    check((backup/"note").read_text()=="preserve","check modified staging")
    # An untouched older copy is upgraded; a leftover staging folder is cleaned up.
    old=base/"shrink-suite/SKILL.md"
    manifest=json.loads((base/"shrink-suite/.mutantqa.json").read_text())
    old.write_text("older release")
    manifest["files"]["SKILL.md"]=__import__("hashlib").sha256(b"older release").hexdigest()
    save(base/"shrink-suite/.mutantqa.json",manifest)
    # Simulate the second rename failing after the previous copy has moved.
    rollback = work/"rollback.py"
    rollback.write_text("""import runpy, sys
from pathlib import Path
from unittest.mock import patch
rename = Path.rename
def intermittent(self, dest):
    if self.parent.name.startswith('.mutantqa-tmp-') and self.name == 'shrink-suite':
        raise OSError('simulated rename failure')
    return rename(self, dest)
sys.argv = sys.argv[1:]
with patch.object(Path, 'rename', intermittent):
    runpy.run_path(sys.argv[0], run_name='__main__')
""")
    run(rollback,*install,code=1)
    check(old.read_text()=="older release","previous installation lost")
    check((backup/"note").is_file(),"upgrade removed another staging area")
    (base/".mutantqa-tmp-interrupted").mkdir()
    run(*install)
    check(old.read_text()!="older release","upgrade")
    check(not (base/".mutantqa-tmp-interrupted").exists(),"staging cleanup")
    (work/".omp/agent/skills/quality-gate").mkdir()
    check("Renamed skill" in subprocess.run([sys.executable,"-B",*map(str,install)],capture_output=True,text=True).stderr)
    shutil.rmtree(work/".omp/agent/skills/quality-gate")

    props=base/"break-invariants/scripts/properties.py"
    profile=base/"measure-cost/scripts/profile_operation.py"
    inj=base/"inject-faults/scripts/check_faults.py"
    matrix=base/"kill-mutants/scripts/matrix.py"
    compiler=base/"kill-mutants/scripts/compiler_check.py"
    hunt=base/"kill-mutants/scripts/hunt.py"
    mutate=base/"create-mutants/scripts/mutate.py"
    minimize=base/"shrink-suite/scripts/minimize.py"
    gate=base/"gate-release/scripts/gate.py"

    adapter=work/"adapter.py"
    adapter.write_text("def generate(r): return r.randint(2,100)\ndef check(x): return x==x\ndef operation(): return sum(range(20))\n")
    check(json.loads(run(props,adapter))["executed"]==200)
    check(json.loads(run(profile,adapter))["calls"]==1005)
    broken=work/"broken.py"
    broken.write_text("def generate(r): return 12\ndef check(x): return x<2\ndef shrink(x): return range(x)\n")
    check(json.loads(run(props,broken,code=1))["reduced_case"]==2)
    raising=work/"raising.py"
    raising.write_text("def generate(r): return 3\ndef check(x): return 1/(x-3)>0\n")
    check(json.loads(run(props,raising,code=1))["raised"]=="ZeroDivisionError")
    discard=work/"discard.py"
    discard.write_text("def generate(r): return r.random()\ndef check(x): return None\n")
    run(props,discard,code=2)
    error(props,work/"missing.py")
    unstable=work/"unstable.py"
    unstable.write_text("""calls = 0
def generate(rng): return 5
def check(x):
    global calls
    calls += 1
    if calls == 1: raise ValueError()
    return False
""")
    run(props,unstable,code=2)
    unstable.write_text("""def generate(rng): return 5
def check(x): return False
def shrink(x):
    yield 6
    raise ValueError("lazy failure")
""")
    error(props,unstable)
    run(props,unstable,"--max-shrinks",1,code=1)
    annealing=work/"anneal.py"
    annealing.write_text("def generate(r): return r.randrange(10**6)\ndef check(x): return x!=777\n"
                         "def score(x): return abs(x-777)\ndef mutate(x,r): return x+r.choice((-1,1))*r.choice((1,10,100,1000))\n")
    check(json.loads(run(props,annealing,"--cases",2000,code=1))["reduced_case"]==777,"annealing")
    run(props,annealing,"--cases",2000,"--search","random")

    j=work/"data.json"
    # profile_operation error paths
    error(profile,adapter,"--batches","1")
    error(profile,work/"missing.py")
    bad_op=work/"bad_op.py"
    bad_op.write_text("def operation(): raise RuntimeError('boom')\n")
    error(profile,bad_op)
    row=dict(id="timeout",injected=True,expected="TimeoutError",actual="TimeoutError",
             state_ok=True,recovered=True,attempts=1,limit=1)
    for recovery,code in [(True,0),(False,1)]:
        save(j,dict(baseline_ok=True,plan=["timeout"],observations=[dict(row,recovered=recovery)]))
        run(inj,j,code=code)
    save(j,dict(baseline_ok=True,plan=["timeout"],observations=[dict(row,attempts=2,limit=1)]))
    run(inj,j,code=1)
    for bad_obs in (dict(row,injected=False),):
        save(j,dict(baseline_ok=True,plan=["timeout"],observations=[bad_obs]))
        run(inj,j,code=2)
    save(j,dict(baseline_ok=True,plan=["timeout"],observations=[row,row]))
    run(inj,j,code=2)
    save(j,dict(baseline_ok=False,plan=["timeout"],observations=[row]))
    run(inj,j,code=2)
    save(j,dict(baseline_ok=True,plan=["timeout"],observations=[]))
    run(inj,j,code=2)
    save(j,dict(baseline_ok=True,plan=["timeout"]))
    error(inj,j)

    j.write_text('{"baseline_ok":false,"baseline_ok":true,"plan":["timeout"],"observations":[]}')
    error(inj,j)
    # Every document below would pass if the last nested key silently won.
    observation=json.dumps(dict(baseline_ok=True,plan=["timeout"],observations=[row]))
    j.write_text(observation.replace('"state_ok": true','"state_ok": false, "state_ok": true'))
    error(inj,j)

    sample=dict(baseline_ok=True,tests=["a","b"],rows=dict(x=dict(status="killed",kills=["a"]),
        y=dict(status="killed",kills=["a","b"]),z=dict(status="survived",kills=[])))
    save(j,sample)
    check(json.loads(run(matrix,j))["strictly_subsumes"]["x"]==["y"])
    with_excl=dict(sample,rows=dict(sample["rows"],eq=dict(status="equivalent",evidence="proven")))
    save(j,with_excl)
    mat_ex=json.loads(run(matrix,j,"--budget","1"))
    check("eq" in mat_ex["excluded"] and len(mat_ex["diversity_selection"])==1,"matrix exclusions and budget")
    save(j,sample)
    shrunk=json.loads(run(minimize,j))
    check(shrunk["keep"]==["a"] and shrunk["removable"]==["b"],"minimize")
    single=dict(baseline_ok=True,tests=["only"],rows=dict(m1=dict(status="killed",kills=["only"])))
    save(j,single)
    check(json.loads(run(minimize,j,"--generations","0"))["keep"]==["only"],"single-test minimize")
    error(minimize,j,"--population","1")
    j.write_text(json.dumps(sample).replace('"kills": ["a"]','"kills": [], "kills": ["a"]'))
    for tool in (matrix,minimize):
        error(tool,j)
    for invalid in (["a","a"],[[]]):
        save(j,dict(sample,rows={"bad":{"status":"killed","kills":invalid}}))
        error(minimize,j)
    for status in ("equivalent","duplicate"):
        sample["rows"]["bad"]={"status":status}
        save(j,sample)
        check(json.loads(run(minimize,j,code=2))["removable"]==[],"unsafe removal")
    sample["rows"]["bad"]={"status":"invalid"}
    save(j,sample)
    run(matrix,j,code=2)
    sample["rows"]["bad"]={"kills":[]}
    save(j,sample)
    error(matrix,j)

    check(json.loads(run(compiler,adapter,broken))["status"]=="needs_tests")
    check(json.loads(run(compiler,adapter,adapter))["status"]=="noop")
    moved=work/"moved.py"
    moved.write_text("\n\n# moved\n"+adapter.read_text())
    check(json.loads(run(compiler,adapter,moved))["status"]=="compiler_identical","line-insensitive")
    bad_syntax=work/"bad_syntax.py"
    bad_syntax.write_text("def broken(:\n")
    check(json.loads(run(compiler,adapter,bad_syntax,code=2))["status"]=="invalid","compiler invalid syntax")
    error(compiler,work/"missing.py",adapter)

    pattern=work/"pattern.py"
    pattern.write_text("""def f(x):
    match x:
        case 1: return (x # + comment
                        + 1)
        case _ if (x # >= comment
                   >= 2): return 0
""")
    emitted=work/"standalone"
    mutants=json.loads(run(mutate,pattern,"--emit",emitted))["mutants"]
    check({"AOR","ROR"} <= {m["operator"] for m in mutants},"missing operator")
    for m in mutants:
        source=(emitted/(m["id"]+".py")).read_text()
        check(m["valid"] and "# + comment" in source and "# >= comment" in source,"comment changed")
    subject=work/"fee.py"
    subject.write_text("LIMIT = 10  # mutantqa: skip\n\ndef fee(n):\n    if n >= 100:\n        return 0\n    return n * 2 + 1\n\n"
                       "if __name__ == '__main__':\n    raise SystemExit('never run')\n")
    created=json.loads(run(mutate,subject))
    check(created["count"]==12 and created["by_operator"]=={"ROR":2,"CRP":8,"AOR":2},created["by_operator"])
    # ADR-013 and ADR-015: MCR and LOR are defaults, AUG, ICR and BCR are opt-in, core keeps earlier IDs. Short-circuiting is preserved.
    extra_src=work/"extra_ops.py"
    extra_src.write_text("def check_ops(x, items, flag):\n"
                         "    if x is not None and (x # and comment\n"
                         "                          > 0 and 10 // x > 1):\n"
                         "        total = 10\n        total -= 3\n"
                         "        if x in items or flag is True:\n"
                         "            return total\n    return False\n")
    extra_def=json.loads(run(mutate,extra_src))
    check({"LOR","MCR"} <= set(extra_def["by_operator"]) and not ({"AUG","ICR","BCR"} & set(extra_def["by_operator"])),"default operators")
    extra_core=json.loads(run(mutate,extra_src,"--operators","core"))
    extra_named=json.loads(run(mutate,extra_src,"--operators","ROR,AOR,CRP,NEG"))
    check(extra_core["mutants"]==extra_named["mutants"] and not ({"LOR","MCR"} & set(extra_core["by_operator"])),"core operators")
    member=work/"member.py"
    member.write_text("def f(text):\n    return ' -s ' in text\n")
    member_ad=work/"member_adapter.py"
    member_ad.write_text("SUBJECT='member.py'\nFUNCTION='f'\nTESTS={'yes': lambda f: f('a -s b')}\ndef generate(r): return ['a']\n")
    check(json.loads(run(hunt,member_ad))["killed_before"]==1,"membership-only function needs a default mutant")
    error(hunt,member_ad,"--operators","core")
    extra_emit=work/"extra_emitted"
    extra_all=json.loads(run(mutate,extra_src,"--operators","all","--emit",extra_emit))
    check({"LOR","AUG","ICR","MCR","BCR"} <= set(extra_all["by_operator"]),"missing opt-in operators")
    for m in extra_all["mutants"]:
        em=(extra_emit/(m["id"]+".py")).read_text()
        check(m["valid"] and "# and comment" in em,"opt-in mutant invalid or damaged comment")
    error(mutate,extra_src,"--operators","NOPE")
    extra_ad=work/"extra_adapter.py"
    extra_ad.write_text("SUBJECT='extra_ops.py'\nFUNCTION='check_ops'\n"
                        "TESTS={'none': lambda f: f(None, [1], False) is False, 'hit': lambda f: f(2, [2], False)==7}\n"
                        "def generate(r): return [r.choice([None, 0, 2, 20]), r.choice([[], [2]]), r.choice([True, False])]\n"
                        "def mutate(c,r): return generate(r)\n")
    extra_hunt=json.loads(run(hunt,extra_ad,"--operators","LOR,AUG,ICR,MCR,BCR","--budget","40","--jobs","1",code=0))
    check(extra_hunt["status"]=="PASS" and extra_hunt["killed_after"]==extra_hunt["mutants"]>=8,"hunt opt-in operators")
    error(hunt,extra_ad,"--operators","NOPE")
    hunter=work/"hunter.py"
    hunter.write_text("SUBJECT='fee.py'\nFUNCTION='fee'\nTESTS={'small': lambda f: f(1)==3}\n"
                      "def generate(r): return [r.randrange(-10**5, 10**5)]\n"
                      "def mutate(c,r): return [c[0]+r.choice((-1,1))*r.choice((1,10,100,1000))]\n")
    error(hunt,hunter,"--only","m001,m999")
    error(hunt,hunter,"--timeout","nan")
    report=json.loads(run(hunt,hunter,"--budget",800))
    check(report["status"]=="PASS" and report["killed_after"]==12,"hunt")
    looping=work/"loop.py"
    looping.write_text("def spin(n):\n    i = 0\n    while i < n:\n        i += 1\n    return i\n")
    spinner=work/"spinner.py"
    spinner.write_text("SUBJECT='loop.py'\nFUNCTION='spin'\nTESTS={'three': lambda f: f(3)==3}\n"
                       "def generate(r): return [r.randrange(5)]\n")
    stuck=json.loads(run(hunt,spinner,"--timeout",5,"--search","none",code=2))
    check(any(r["status"]=="timeout" for r in stuck["results"]),"timeout")
    error(hunt,work/"nothing.py")
    # Replay the installed helper with inputs that previously produced false kills.
    replay=work/"replay.py"
    target=work/"target.py"
    def hunt_case(source,case,*args,code=1):
        target.write_text(source)
        replay.write_text("SUBJECT='target.py'\nFUNCTION='f'\nTESTS={}\n"
                          f"def generate(rng): return [{case}]\n")
        proc=subprocess.run([sys.executable,"-B",str(hunt),str(replay),"--search","random",
                             "--budget","1","--jobs","1",*args],capture_output=True,text=True,timeout=60)
        check(proc.returncode==code,(proc.returncode,proc.stdout,proc.stderr))
        return json.loads(proc.stdout),proc.stderr

    tuples,_=hunt_case("def f(x): return (1, 2) if x else (0, 3)","1")
    check(tuples["killed_after"]==5 and "m009" in tuples["survivors_after"],"tuple replay")
    for value in ("[(1, 2)]","[1, 2]"):
        nested,_=hunt_case(f"def f(x): return {value} if x else (0, 3)","1","--only","m001,m009")
        check(nested["survivors_after"]==["m009"],"nested replay")
    long_source="def f(x): return x if x else ''"
    long_case,_=hunt_case(long_source,"'a'*210",code=0)
    suggested=long_case["generated_tests"][0]["suggested_test"]
    exec(long_source+"\n"+suggested,{})
    try:
        exec("def f(x): return ''\n"+suggested,{})
    except AssertionError:
        pass
    else:
        raise RuntimeError("long literal test missed the mutant")
    red,_=hunt_case("import sys\ndef f(x): return x + 1 + int('--generated' in sys.argv)","1",code=2)
    check(red["status"]=="BLOCKED" and not red["generated_baseline"]["baseline_ok"]
          and "after" not in red,"red generated baseline")
    overlap,progress=hunt_case("def f(x): return x >= 1","rng.randrange(3)",
                               "--only","m001,m003",code=0)
    check(overlap["found_by_search"]==1 and overlap["killed_after"]==2
          and "1 generated case, 2 additional mutants killed" in progress,"cross-kills")
    # ADR-011: worker pool must isolate globals, recycle dirty env/sys.modules, survive stdout noise and timeouts.
    noisy,_=hunt_case("def f(x):\n    print('noisy stdout')\n    return x + 1\n","1",code=0)
    check(noisy["killed_after"]==noisy["mutants"],"stdout noise in worker pool")
    stateful=work/"stateful.py"
    stateful.write_text("SEEN = []\ndef f(x):\n    SEEN.append(x)\n    return len(SEEN) + (x if x >= 1 else 0)\n")
    state_ad=work/"stateful_adapter.py"
    state_ad.write_text("SUBJECT='stateful.py'\nFUNCTION='f'\nTESTS={'first': lambda f: f(2)==3}\n"
                        "def generate(r): return [r.randrange(3)]\n")
    st_pool=json.loads(run(hunt,state_ad,"--search","none","--jobs","1",code=1))
    st_iso=json.loads(run(hunt,state_ad,"--search","none","--jobs","1","--isolate-process",code=1))
    check(st_pool["before"]==st_iso["before"] and st_pool["killed_before"]==st_iso["killed_before"],"global state leak")
    env_sub=work/"env_leak.py"
    env_sub.write_text("import os, sys\ndef f(x):\n    if x < 0:\n        os.environ['MQ_LEAK'] = '1'\n"
                       "        sys.modules['mq_fake_mod'] = object()\n        return -1\n"
                       "    return 99 if ('MQ_LEAK' in os.environ or 'mq_fake_mod' in sys.modules) else x + 1\n")
    env_ad=work/"env_adapter.py"
    env_ad.write_text("SUBJECT='env_leak.py'\nFUNCTION='f'\n"
                      "TESTS={'pos': lambda f: f(1)==2}\n"
                      "def generate(r): return [r.randrange(-2, 3)]\n")
    env_pool=json.loads(run(hunt,env_ad,"--search","none","--jobs","1",code=1))
    env_iso=json.loads(run(hunt,env_ad,"--search","none","--jobs","1","--isolate-process",code=1))
    check(env_pool["before"]==env_iso["before"] and env_pool["killed_before"]<env_pool["mutants"],"dirty env/sys.modules leak")
    stuck_one=json.loads(run(hunt,spinner,"--timeout","2","--jobs","1","--search","none",code=2))
    check(any(r["status"]=="timeout" for r in stuck_one["results"])
          and any(r["status"]=="killed" for r in stuck_one["results"])
          and not any(r["status"]=="error" for r in stuck_one["results"]),"timeout respawn")
    chk_pool=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","1","--seed","42","--witness-sharing",code=1))
    chk_par=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","2","--seed","42","--compact-suite",code=1))
    chk_iso=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","1","--seed","42","--witness-sharing","--isolate-process",code=1))
    for k in ("before","after","generated_tests","survivors_after"):
        check(chk_pool[k]==chk_iso[k],f"pool/isolate parity {k}")
    check(chk_pool["before"]==chk_par["before"] and chk_pool["killed_after"]==chk_par["killed_after"]
          and chk_pool["survivors_after"]==chk_par["survivors_after"],"parallel parity")
    # ADR-012: opt-in witness sharing eliminates redundant hunts; local input cache preserves exact search results.
    chk_noshare=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","1","--seed","42",code=1))
    chk_noshare_par=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","2","--seed","42","--no-witness-sharing",code=1))
    chk_nocache=json.loads(run(hunt,root/"examples/agentic/kill_checkout.py","--jobs","1","--seed","42","--no-witness-sharing","--no-cache",code=1))
    check(chk_noshare["generated_tests"]==chk_noshare_par["generated_tests"]==chk_nocache["generated_tests"],"no-share/cache parity")
    check(chk_pool["found_by_search"]==4 and chk_noshare["found_by_search"]==7
          and chk_pool["killed_after"]==chk_noshare["killed_after"]==29,"witness sharing savings")
    check(sum("killed_by_shared_witness" in r for r in chk_pool["results"])==4,"shared witness skips")
    check(sum(r.get("cache_hits",0) for r in chk_pool["results"])>0
          and sum(r.get("cache_hits",0) for r in chk_nocache["results"])==0,"input cache hits")
    # ADR-014: opt-in additive supplemental retention with separate provenance, RNG invariance and byte cap.
    sup_sub=work/"sup_dates.py"
    sup_sub.write_text("def parse_date(text):\n    if not text:\n        return None\n"
                       "    if '/' in text and ':' not in text:\n        return 'date'\n"
                       "    if '/' in text and ':' in text and ' ' in text:\n        return 'datetime'\n"
                       "    if len(text) > 500:\n        return 'long'\n    return None\n")
    sup_ad=work/"sup_adapter.py"
    sup_ad.write_text("SUBJECT='sup_dates.py'\nFUNCTION='parse_date'\nTESTS={}\n"
                      "POOL=['07/01/2016','26/01/1996 20:36:59','unknown','05/09/2000']\n"
                      "def generate(r): return [r.choice(POOL)]\n"
                      "def mutate(c,r): return [r.choice(POOL)]\n")
    # Core operators leave the datetime branch without a witness, which is the gap retention fills.
    sup_base=json.loads(run(hunt,sup_ad,"--operators","core","--jobs","1","--seed","42","--budget","30",code=1))
    sup_nov=json.loads(run(hunt,sup_ad,"--operators","core","--jobs","1","--seed","42","--budget","30","--supplemental","novel",code=1))
    sup_rnd=json.loads(run(hunt,sup_ad,"--operators","core","--jobs","1","--seed","42","--budget","30","--supplemental","random",code=1))
    sup_cap=json.loads(run(hunt,sup_ad,"--operators","core","--jobs","1","--seed","42","--budget","30","--supplemental","novel",
                           "--supplemental-max-bytes","8",code=1))
    check("supplemental_tests" not in sup_base,"default hides supplemental_tests")
    check(sup_base["generated_tests"]==sup_nov["generated_tests"]==sup_rnd["generated_tests"],"supplemental RNG invariance")
    check(sup_base["found_by_search"]==sup_nov["found_by_search"]==sup_rnd["found_by_search"],"supplemental provenance count")
    check(len(sup_nov["supplemental_tests"])==1 and sup_nov["supplemental_tests"][0]["kind"]=="supplemental"
          and sup_nov["supplemental_tests"][0]["case"]==["26/01/1996 20:36:59"]
          and sup_nov["supplemental_tests"][0]["id"] in sup_nov["after"]["tests"],"supplemental novel selection")
    check(len(sup_rnd["supplemental_tests"])<=1 and sup_cap["supplemental_tests"]==[],"supplemental cap and random")
    error(hunt,sup_ad,"--supplemental-max-bytes","0")
    # Hardening regressions: bool vs int, NaN safety, Class.method, worker startup error, genetic edge budgets, Decimal gap, EQUIVALENT shorthand.
    bool_nan=work/"bool_nan.py"
    bool_nan.write_text("def g(x):\n    if x < 0:\n        return float('nan')\n    return False if x >= 1 else 0\n")
    bn_ad=work/"bn_adapter.py"
    bn_ad.write_text("SUBJECT='bool_nan.py'\nFUNCTION='g'\nTESTS={'neg': lambda f: f(-1)!=f(-1)}\n"
                     "def generate(r): return [r.choice([-1, 0, 1])]\n")
    bn_res=json.loads(run(hunt,bn_ad,"--search","random","--budget","20","--jobs","1","--operators","BCR,ROR",code=0))
    check(bn_res["status"]=="PASS" and bn_res["killed_after"]==bn_res["mutants"],"bool/int and NaN equality")
    cls_sub=work/"cls_subject.py"
    cls_sub.write_text("class Pricer:\n    @staticmethod\n    def fee(n):\n        return 0 if n >= 10 else 5\n")
    cls_ad=work/"cls_adapter.py"
    cls_ad.write_text("SUBJECT='cls_subject.py'\nFUNCTION='Pricer.fee'\nTESTS={'hi': lambda f: f(20)==0}\n"
                      "def generate(r): return [r.randrange(0, 20)]\n"
                      "def mutate(c,r): return [c[0]+r.choice((-1,1))]\n")
    cls_res=json.loads(run(hunt,cls_ad,"--search","genetic","--budget","120","--jobs","1",code=0))
    check(cls_res["status"]=="PASS" and cls_res["killed_after"]==cls_res["mutants"]
          and all("Pricer.fee(" in g["suggested_test"] for g in cls_res["generated_tests"]),"Class.method hunt")
    for tiny_b in ("1","3"):
        run(hunt,cls_ad,"--search","genetic","--budget",tiny_b,"--jobs","1",code=1)
    bad_fn=work/"bad_fn.py"
    bad_fn.write_text("SUBJECT='cls_subject.py'\nFUNCTION='Pricer.missing'\nTESTS={}\ndef generate(r): return [1]\n")
    error(hunt,bad_fn,"--jobs","1")
    dec_sub=work/"dec_subject.py"
    dec_sub.write_text("from decimal import Decimal\ndef tax(x):\n    d = Decimal(x)\n    return 0 if d >= 10 else 5\n")
    dec_ad=work/"dec_adapter.py"
    dec_ad.write_text("SUBJECT='dec_subject.py'\nFUNCTION='tax'\nTESTS={'hi': lambda f: f(20)==0, 'lo': lambda f: f(5)==5}\n"
                      "EQUIVALENT={'m001': 'short string claim'}\n"
                      "def generate(r): return [r.randrange(0, 50)]\n"
                      "def mutate(c,r): return [c[0]+r.choice((-1,1))*r.choice((1,5))]\n")
    dec_res=json.loads(run(hunt,dec_ad,"--search","anneal","--budget","200","--jobs","1","--only","m001",code=0))
    check(dec_res["status"]=="PASS" and dec_res["equivalence_refuted"]==["m001"],"Decimal gap and string EQUIVALENT")
    # --emit-pytest: a runnable file whose tests pass on the original and kill what the search killed.
    def run_generated(path):
        """Run a generated file without pytest, using a minimal stand-in for pytest.raises."""
        runner=work/"run_generated.py"
        runner.write_text("""import runpy, sys, types
class raises:
    def __init__(self, cls): self.cls = cls
    def __enter__(self): return self
    def __exit__(self, kind, exc, tb):
        assert kind is not None, 'did not raise'
        self.type = kind
        return issubclass(kind, self.cls)
sys.modules['pytest'] = types.SimpleNamespace(raises=raises)
sys.dont_write_bytecode = True
tests = {k: v for k, v in runpy.run_path(sys.argv[1]).items() if k.startswith('test_')}
failed = 0
for test in tests.values():
    try: test()
    except Exception: failed += 1
print(len(tests), failed)
""")
        count,failed=map(int,run(runner,path).split())
        return count,failed
    lib=work/"lib"
    suite=work/"suite"
    lib.mkdir()
    suite.mkdir()
    exported=lib/"exported.py"
    exported_source=("class RuleError(Exception): pass\nclass Rule:\n    @staticmethod\n    def f(x):\n"
                     "        if x < 0:\n            raise RuleError('negative')\n        if x == 7:\n            raise ValueError('seven')\n"
                     "        return x >= 3 if x < 5 else [x, 'a\\nb']\n")
    exported.write_text(exported_source)
    export_ad=work/"export_adapter.py"
    export_ad.write_text("SUBJECT='lib/exported.py'\nFUNCTION='Rule.f'\nTESTS={}\ndef generate(r): return [r.randrange(-3, 10)]\n")
    target_file=suite/"test_exported.py"
    exp=json.loads(run(hunt,export_ad,"--search","random","--emit-pytest",target_file))
    text=target_file.read_text(encoding="utf8")
    check(exp["pytest_file"]==str(target_file) and "Rule.f(" in text and "caught.type.__name__ == 'RuleError'" in text,"pytest export")
    count,failed=run_generated(target_file)
    check(0<count<=len(exp["generated_tests"]) and failed==0,"exported tests must pass on the original")
    mutant_dir=work/"exported_mutants"
    run(mutate,exported,"--function","Rule.f","--emit",mutant_dir)
    for m in mutant_dir.glob("*.py"):
        exported.write_text(m.read_text())
        check(run_generated(target_file)[1]>0,f"exported tests missed {m.stem}")
    exported.write_text(exported_source)
    run(hunt,export_ad,"--search","random","--emit-pytest",target_file)
    check(target_file.read_text(encoding="utf8")==text,"export must be repeatable")
    target_file.write_text("# written by a person\n")
    error(hunt,export_ad,"--emit-pytest",target_file)
    check(target_file.read_text()=="# written by a person\n","export overwrote a hand-written file")
    error(hunt,export_ad,"--emit-pytest",work/"no-such-folder"/"test_x.py")
    nothing=json.loads(run(hunt,export_ad,"--search","none","--emit-pytest",suite/"test_none.py",code=1))
    check(nothing["pytest_file"] is None and not (suite/"test_none.py").exists(),"empty export")
    # Python treats 0 and False as equal, so the exported assertion has to be stricter than ==.
    falsy=work/"falsy.py"
    falsy_source="def f(x):\n    return False if x > 0 else 0\n"
    falsy.write_text(falsy_source)
    falsy_ad=work/"falsy_adapter.py"
    falsy_ad.write_text("SUBJECT='falsy.py'\nFUNCTION='f'\nTESTS={}\ndef generate(r): return [r.randrange(-2, 3)]\n")
    run(hunt,falsy_ad,"--search","random","--operators","ROR","--emit-pytest",suite/"test_falsy.py")
    check(run_generated(suite/"test_falsy.py")[1]==0,"falsy export on the original")
    for swapped in (">=","<="):
        falsy.write_text(falsy_source.replace("x > 0",f"x {swapped} 0"))
        check(run_generated(suite/"test_falsy.py")[1]>0,"falsy export missed "+swapped)
    # start_adapter.py: the draft parses the subject without running it and works unedited.
    start=base/"kill-mutants/scripts/start_adapter.py"
    drafted=work/"drafted.py"
    drafted.write_text('''import re
from typing import Optional
RATES = {"AR": 0.5, "UY": 0.25}
def fee(items, country="AR", coupon: Optional[str] = None, express=False):
    """docstring text"""
    total = sum(item["price"] for item in items)
    if coupon == "TEN" and total >= 500:
        total -= 10
    return total * RATES.get(country, 1) + (7 if express else 0)
def limit(n: int) -> "quoted":
    return n > 41
def _check(text, size=3):
    return text.startswith("ab") and size > 1
def outer(value, count):
    return _check(value) and count >= 12
class Cart:
    def total(self, n): return n
    @classmethod
    def big(cls, n): return n > 9
    @staticmethod
    def many(names: list[str]): return len(names) > 2
def keyword_only(a, *, b): return a + b
def nothing(): return 1
def pattern(code): return re.sub("a+", "b", code)
def opaque(thing): return thing
raise SystemExit("the subject must not run")
''')
    def draft(function,name):
        out=json.loads(run(start,drafted,"--function",function,"--out",work/name))
        check(out["status"]=="CREATED" and out["source"]==(work/name).read_text(encoding="utf8"),function)
        spec=importlib.util.spec_from_file_location(name[:-3],work/name)
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rng=random.Random(7)
        for _ in range(300):
            case=module.generate(rng)
            for _ in range(5):
                check(json.loads(json.dumps(case))==case and len(case)==len(out["parameters"]),(function,case))
                case=module.mutate(case,rng)
        return out,module
    fee,fee_module=draft("fee","draft_fee.py")
    check("hunt.py" in fee["next"] and "test_drafted_mutants.py" in fee["next"],"next command")
    check([p["kinds"] for p in fee["parameters"]]==[["list"],["text"],["text","none"],["bool"]],fee["parameters"])
    check({499,500,501,0.25}<=set(fee_module.NUMBERS) and {"TEN","AR"}<=set(fee_module.TEXTS) and "price" in fee_module.KEYS,"constants")
    check("docstring text" not in fee["source"],"docstring is not an input")
    limit,limit_module=draft("limit","draft_limit.py")
    check({41,42}<=set(limit_module.NUMBERS) and "quoted" not in limit["source"],"annotations are not inputs")
    check([p["kinds"] for p in draft("outer","draft_outer.py")[0]["parameters"]]==[["text"],["int"]],"use inside a called function")
    check([p["kinds"] for p in draft("Cart.big","draft_big.py")[0]["parameters"]]==[["int"]],"classmethod drops cls")
    check([p["kinds"] for p in draft("Cart.many","draft_many.py")[0]["parameters"]]==[["list"]],"staticmethod")
    check([p["kinds"] for p in draft("pattern","draft_pattern.py")[0]["parameters"]]==[["text"]],"regex input is text")
    opaque=draft("opaque","draft_opaque.py")[0]
    check(opaque["parameters"][0]["guessed"] and "guess" in opaque["review"][0],"a guess is reported")
    for bad in ("Cart.total","keyword_only","nothing","missing","not a name"):
        error(start,drafted,"--function",bad,"--out",work/"draft_bad.py")
    check(not (work/"draft_bad.py").exists(),"a failed draft leaves no file")
    error(start,drafted,"--function","fee","--out",work/"draft_fee.py")
    error(start,work/"no-such.py","--function","fee","--out",work/"draft_bad.py")
    error(start,drafted,"--function","fee","--out",work/"no-such-folder"/"a.py")
    drafted.write_text(drafted.read_text().replace('raise SystemExit("the subject must not run")\n',""))
    hunted=json.loads(run(hunt,work/"draft_fee.py","--emit-pytest",suite/"test_draft.py",code=1))
    check(hunted["found_by_search"]>0 and run_generated(suite/"test_draft.py")[1]==0,"an unedited draft finds tests")
    ror_only=json.loads(run(mutate,subject,"--operators","ROR"))
    check(ror_only["by_operator"]=={"ROR":2} and [m["id"] for m in ror_only["mutants"]]==["m001","m002"],"--operators subset")


    for status,code in (("PASS",0),("FAIL",1),("BLOCKED",2)):
        g=work/(status+".json")
        args=[g,"--revision","synthetic-1"]
        run(gate,"init",*args,"--scope","synthetic")
        error(gate,"init",*args,"--scope","synthetic")
        data=json.loads(g.read_text())
        check(len(data["steps"])==8)
        for i in range(8):
            step=data["steps"][i]
            e=work/(status+str(i)+".txt")
            e.write_text("synthetic fixture")
            step.update(status=status if i==7 else "PASS",metrics=dict(n=1),criterion="fixture",evidence=e.name,command="synthetic")
            save(g,data)
            if i==3:
                (work/(g.name+".new")).write_text("left by an interrupted seal")
            result=json.loads(run(gate,"seal",*args,code=2 if i<7 else code))
            data=json.loads(g.read_text())
            if i<7:
                check(result["next"]==data["steps"][i+1]["name"])
        run(gate,"check",*args,code=code)
        check(g.with_suffix(".report.md").is_file())
        error(gate,"check",g,"--revision","other")
        error(gate,"check",*args,"--scope","another scope")
        if status=="PASS":
            receipt=g.read_bytes()
            md=g.with_suffix(".report.md")
            original=md.read_bytes()
            error(gate,"seal",*args,"--scope","another scope")
            check(g.read_bytes()==receipt and md.read_bytes()==original,"scope mismatch wrote files")
            g.write_text(json.dumps(data).replace('"n": 1','"n": 0, "n": 1',1))
            error(gate,"check",*args)
            error(gate,"seal",*args)
            g.write_bytes(receipt)
            data["steps"][0].update(evidence=md.name)
            for key in ("sha256","record_sha256"):
                data["steps"][0].pop(key)
            save(g,data)
            error(gate,"seal",*args)
            check(md.read_bytes()==original,"evidence overwritten")
            alias=work/"receipt-alias.json"
            data["steps"][0].update(evidence=alias.name)
            save(g,data)
            alias.hardlink_to(g)
            before=g.read_bytes()
            for action in ("check","seal"):
                error(gate,action,*args)
                check(alias.samefile(g) and g.read_bytes()==before and md.read_bytes()==original,
                      "receipt alias changed files")
            alias.unlink()
            g.write_bytes(receipt)
        e.write_text("changed")
        error(gate,"check",*args)
    (base/"gate-release/SKILL.md").write_text("local edit")
    run(*install,code=1)
    check((base/"gate-release/SKILL.md").read_text()=="local edit")
    print(f"PASS: installer and upgrades, {SKILLS} skills, annealing, mutants, timeouts, 8 stages, "
          "GO/NO-GO/BLOCKED, exit code 3 for errors, tamper and local edits")

    for name in ("kill_mutants","break_invariants","inject_faults","measure_cost","shrink_suite"):
        json.loads(run(root/"examples"/(name+".py")))
    for budget, verdict, exit_code in [(1048576,"GO",0),(0,"NO-GO",1)]:
        res=json.loads(run(root/"examples/gate_release.py","--peak-budget",str(budget),"--out",work/"runs",code=exit_code))
        check(res["verdict"]==verdict and Path(res["report"]).is_file())
    agentic=root/"examples"/"agentic"
    subprocess.run(
        [sys.executable,"-B","-m","unittest","-q","test_checkout"],cwd=agentic,check=True,capture_output=True)
    first=json.loads(run(hunt,agentic/"kill_checkout.py","--budget",1000,code=1))
    check(first["killed_before"]==21 and first["survivors_after"]==["m002","m006","m010","m034"],"agentic first run")
    second=json.loads(run(hunt,agentic/"kill_checkout_v2.py","--budget",1000,code=1))
    check(second["survivors_after"]==["m034"],"agentic second run")
    final=json.loads(run(hunt,agentic/"kill_checkout_final.py","--budget",1000))
    check(final["status"]=="PASS" and [e["id"] for e in final["equivalent"]]==["m034"],"equivalent claim")
    check(final["after"]["rows"]["m034"]["status"]=="equivalent","equivalent row")
    clean=json.loads(run(hunt,agentic/"kill_checkout_clean.py","--budget",1000))
    check(clean["status"]=="PASS" and clean["killed_after"]==clean["mutants"]==32 and not clean["equivalent"],"dead code removed")
    check([h["id"] for h in final["dead_code_hints"]]==["m034"] and final["dead_code_hints"][0]["kind"]=="no_effect","dead code hint")
    (work/"impossible.py").write_text("def f(x):\n    if x > 10 and x < 5:\n        return 7\n    return x\n")
    (work/"impossible_adapter.py").write_text("SUBJECT='impossible.py'\nFUNCTION='f'\nTESTS={'one': lambda f: f(1)==1}\n"
        "def generate(r): return [r.randrange(-100,100)]\ndef mutate(c,r): return [c[0]+r.choice((-1,1))*r.choice((1,10))]\n")
    impossible=json.loads(run(hunt,work/"impossible_adapter.py","--budget",200,code=1))
    check({(h["line"],h["kind"]) for h in impossible["dead_code_hints"]}=={(2,"no_effect"),(3,"unreachable")},"impossible branch")
    wrong=work/"wrong_claim.py"
    wrong.write_text(f"import sys\nsys.path.insert(0, {str(agentic)!r})\nfrom kill_checkout_v2 import *\n"
                     f"SUBJECT = {str(agentic/'checkout.py')!r}\n"
                     "EQUIVALENT = {'m011': {'mutated': 'items > 10', 'evidence': 'a wrong claim'}}\n")
    refuted=json.loads(run(hunt,wrong,code=1))
    check(refuted["equivalence_refuted"]==["m011"],"refuted claim")
    wrong.write_text(wrong.read_text().replace("'items > 10'","'items > 11'"))
    error(hunt,wrong)
    print("PASS: six runnable examples, the agentic walkthrough and both resource budget outcomes")
