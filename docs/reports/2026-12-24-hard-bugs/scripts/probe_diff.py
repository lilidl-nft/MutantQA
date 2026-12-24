"""No model. Given the version before and after a change, does a search find an input whose behavior changed?
starter: inputs from the unedited drafted adapter. seeds: neighbors of the calls already in the upstream tests BEFORE the fix."""
import ast, importlib.util, json, random, signal, subprocess, sys, tempfile, warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import hard_tasks as h
warnings.simplefilter("ignore")
N, S = 3000, h.HERE/"mq_starter/skills/kill-mutants/scripts/start_adapter.py"
class Slow(BaseException): pass
def alarm(*_): raise Slow
def call(f,a):
    signal.setitimer(signal.ITIMER_REAL,.2)
    try: return repr(f(*json.loads(json.dumps(a))))
    except Slow: return "slow"
    except Exception as x: return type(x).__name__
    finally: signal.setitimer(signal.ITIMER_REAL,0)
def seeds(t):
    proj,n=t["id"].split(":")[0].split("#")
    path="tornado/test/httputil_test.py" if proj=="tornado" else None
    info=h.git("BugsInPy","show",f"{h.SHA}:projects/{proj}/bugs/{n}/bug.info")
    rev=h.re.search(r'buggy_commit_id\s*=\s*"(\w+)"',info)[1]; out=[]
    for p in [path] if path else ["test/test_utils.py","test/test_YoutubeDL.py"]:
        try: tree=ast.parse(h.git(proj+".git","show",f"{rev}:{p}"))
        except Exception: continue
        env={}
        for x in ast.walk(tree):
            if isinstance(x,ast.Assign) and isinstance(x.targets[0],ast.Name):
                try: env[x.targets[0].id]=ast.literal_eval(x.value)
                except Exception: pass
            if isinstance(x,ast.Call):
                name=getattr(x.func,"id",getattr(x.func,"attr",None))
                if name!=t["entry_fn"] and not (name=="match_str" and t["entry_fn"]=="_match_one"): continue
                try: a=[env[y.id] if isinstance(y,ast.Name) else ast.literal_eval(y) for y in x.args]; json.dumps(a)
                except Exception: continue
                if a and a not in out: out.append(a)
    return out
def go(t):
    signal.signal(signal.SIGALRM,alarm); warnings.simplefilter("ignore")
    fs=[]
    for k in ("fixed_src","buggy_src"):
        ns={"__name__":"s"}; exec(t[k],ns); fs.append(ns[t["entry_fn"]])
    with tempfile.TemporaryDirectory() as d:
        (Path(d)/"subject.py").write_text(t["fixed_src"])
        subprocess.run([sys.executable,"-W","ignore",S,"subject.py","--function",t["entry_fn"]],cwd=d,check=True,capture_output=True)
        sp=importlib.util.spec_from_file_location("a",Path(d)/"adapter.py"); m=importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    sd=seeds(t); res={}
    already=[a for a in sd if call(fs[0],a)!=call(fs[1],a)]
    for arm in ("starter","seeds"):
        res[arm]=[]
        for r in (1,2,3):
            rng=random.Random(r); hit=None
            for i in range(N):
                if arm=="starter": c=m.generate(rng)
                elif not sd: break
                else: c=rng.choice(sd)
                for _ in range(rng.randint(0 if arm=="starter" else 1,3)):
                    if c: 
                        j=rng.randrange(len(c)); c=list(c)
                        o=rng.choice(sd) if arm=="seeds" else None
                        if o and len(o)>j and isinstance(o[j],str) and isinstance(c[j],str) and rng.random()<.4:  # splice two known inputs
                            p,q=rng.randint(0,len(c[j])),rng.randint(0,len(o[j])); c[j]=c[j][:p]+o[j][q:q+rng.randint(1,12)]+c[j][p:]
                        else: c[j]=m.nearby(c[j],rng) if hasattr(m,"nearby") else c[j]
                if call(fs[0],c)!=call(fs[1],c): hit=(i+1,c); break
            res[arm].append(hit)
    return t["id"],len(sd),len(already),{k:[x and x[0] for x in v] for k,v in res.items()},next((x[1] for x in res["seeds"]+res["starter"] if x),None)
if __name__=="__main__":
    T=h.load_tasks()
    with ProcessPoolExecutor(4) as p: R=list(p.map(go,T))
    for r in R: print(r[0],"| seeds",r[1],"already",r[2],"|",r[3]["starter"],"|",r[3]["seeds"],"|",str(r[4])[:90])
    for k in ("starter","seeds"): print(k,"runs",sum(bool(x) for r in R for x in r[3][k]),"/",3*len(R),"bugs always",sum(all(r[3][k]) for r in R),"ever",sum(any(r[3][k]) for r in R),"of",len(R))
    print("either, all 3 seeds:",sum(all(r[3]["starter"]) or all(r[3]["seeds"]) for r in R))
