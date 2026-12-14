"""Exercise the installed bundle in a disposable user profile, offline."""
import json, subprocess, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parent

def run(*args,code=0):
    r=subprocess.run([sys.executable,"-B",*map(str,args)],capture_output=True,text=True,cwd=work)
    if r.returncode!=code:
        raise RuntimeError((args,r.returncode,r.stdout,r.stderr))
    return r.stdout

def save(p,v):
    p.write_text(json.dumps(v),encoding="utf8")

with tempfile.TemporaryDirectory() as tmp:
    work=Path(tmp)
    install=[root/"install.py","--home",work,"--all"]
    run(*install)
    run(*install)
    result=run(*install,"--check")
    if result.count("OK 5/5") != 4:
        raise RuntimeError(result)
    for subpath in (".claude/skills",".gemini/config/skills",".omp/agent/skills",".agents/skills"):
        if len(list((work/subpath).glob("*/SKILL.md"))) != 5:
            raise RuntimeError(subpath)
    run(root/"install.py","--home",work,"--claude","--antigravity","--check")
    base=work/".agents"/"skills"
    props=base/"property-based-testing/scripts/properties.py"
    profile=base/"resource-profiling/scripts/profile_operation.py"
    inj=base/"fault-injection/scripts/check_faults.py"
    matrix=base/"mutation-analysis/scripts/matrix.py"
    compiler=base/"mutation-analysis/scripts/compiler_check.py"
    gate=base/"quality-gate/scripts/gate.py"
    def check(x):
        if not x:
            raise RuntimeError("Unexpected outcome")
    adapter=work/"adapter.py"
    adapter.write_text("def generate(r): return r.randint(2,100)\ndef check(x): return x==x\ndef operation(): return sum(range(20))\n")
    check(json.loads(run(props,adapter))["executed"]==200)
    check(json.loads(run(profile,adapter))["calls"]==1005)
    broken=work/"broken.py"
    broken.write_text("def generate(r): return 12\ndef check(x): return x<2\ndef shrink(x): return range(x)\n")
    check(json.loads(run(props,broken,code=1))["reduced_case"]==2)
    j=work/"data.json"
    row=dict(id="timeout",injected=True,expected="TimeoutError",actual="TimeoutError",
             state_ok=True,recovered=True,attempts=1,limit=1)
    for recovery,code in [(True,0),(False,1)]:
        save(j,dict(baseline_ok=True,plan=["timeout"],observations=[dict(row,recovered=recovery)]))
        run(inj,j,code=code)
    save(j,dict(baseline_ok=True,plan=["timeout"],observations=[]))
    run(inj,j,code=2)
    sample=dict(baseline_ok=True,tests=["a","b"],rows=dict(x=dict(status="killed",kills=["a"]),
        y=dict(status="killed",kills=["a","b"]),z=dict(status="survived",kills=[])))
    save(j,sample)
    check(json.loads(run(matrix,j))["strictly_subsumes"]["x"]==["y"])
    sample["rows"]["bad"]={"status":"invalid"}
    save(j,sample)
    run(matrix,j,code=2)
    check(json.loads(run(compiler,adapter,broken))["status"]=="needs_tests")
    check(json.loads(run(compiler,adapter,adapter))["status"]=="noop")
    for status,code in (("PASS",0),("FAIL",1),("BLOCKED",2)):
        g=work/(status+".json")
        args=[g,"--revision","synthetic-1"]
        run(gate,"init",*args,"--scope","synthetic")
        data=json.loads(g.read_text())
        check(len(data["steps"])==8)
        for i in range(8):
            step=data["steps"][i]
            e=work/(status+str(i)+".txt")
            e.write_text("synthetic fixture")
            step.update(status=status if i==7 else "PASS",metrics=dict(n=1),criterion="fixture",evidence=e.name,command="synthetic")
            save(g,data)
            result=json.loads(run(gate,"seal",*args,code=2 if i<7 else code))
            data=json.loads(g.read_text())
            if i<7:
                check(result["next"]==data["steps"][i+1]["name"])
        run(gate,"check",*args,code=code)
        check(g.with_suffix(".report.md").is_file())
        e.write_text("changed")
        run(gate,"check",*args,code=2)
    (base/"quality-gate/SKILL.md").write_text("local edit")
    run(*install,code=1)
    check((base/"quality-gate/SKILL.md").read_text()=="local edit")
    print("PASS: installers, 4 techniques, 8 stages, resume, GO/NO-GO/BLOCKED, tamper and local edits")

    for name in ("mutation_analysis","property_based_testing","fault_injection","resource_profiling"):
        json.loads(run(root/"examples"/(name+".py")))
    for budget, verdict, exit_code in [(1048576,"GO",0),(0,"NO-GO",1)]:
        res=json.loads(run(root/"examples/quality_gate.py","--peak-budget",str(budget),code=exit_code))
        check(res["verdict"]==verdict and Path(res["report"]).is_file())
    print("PASS: five runnable examples and both resource budget outcomes")
