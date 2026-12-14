import argparse, gc, json, math, runpy, statistics, sys, time, tracemalloc
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("adapter",type=Path)
p.add_argument("--warmup",type=int,default=5)
p.add_argument("--batches",type=int,default=5)
p.add_argument("--iterations",type=int,default=100)
a=p.parse_args()
if a.batches<2 or a.iterations<1 or a.warmup<0:
    p.error("require at least 2 batches, 1 iteration and nonnegative warmup")
sys.path.insert(0,str(a.adapter.resolve().parent))
op=runpy.run_path(str(a.adapter))["operation"]
for _ in range(a.warmup):
    op()
n=a.batches*a.iterations
times=[]
cpu=time.process_time_ns()
for _ in range(n):
    t=time.perf_counter_ns()
    op()
    times.append(time.perf_counter_ns()-t)
cpu=time.process_time_ns()-cpu
retained=[0]*a.batches
gc.collect()
tracemalloc.start()
try:
    base=tracemalloc.get_traced_memory()[0]
    for i in range(a.batches):
        for _ in range(a.iterations):
            op()
        gc.collect()
        retained[i]=tracemalloc.get_traced_memory()[0]-base
    peak=tracemalloc.get_traced_memory()[1]-base
finally:
    tracemalloc.stop()
print(json.dumps(dict(python=sys.version.split()[0],calls=a.warmup+2*n,warmup=a.warmup,
    samples=n,batch_size=a.iterations,median_ns=statistics.median(times),
    p95_ns=sorted(times)[math.ceil(.95*n)-1],cpu_ns=cpu,
    traced_peak_bytes=peak,retained_after_gc_bytes=retained)))
