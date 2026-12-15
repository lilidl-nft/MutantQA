# Development and benchmark plan

**Proposed · Review pending.** Read the [research rationale](evidence-reuse.md) first.

## Branches and reference

Keep main stable. Work on experiment/evidence-reuse locally with code, tests and benchmark configuration in the same commits. Test both revisions with the same external runner. A permanent testing branch would let tests drift away from the changes they measure. Split a short-lived branch only for an independent comparison. Keep experimental notes out of public release commits. After human review, transfer selected implementation and test commits to a clean branch from current main and repeat the comparison.

Pin B0 to [338e2b7a49704c163949d4903b71df6de3c4abdb](https://github.com/lilidl-nft/MutantQA/commit/338e2b7a49704c163949d4903b71df6de3c4abdb). Record the candidate SHA separately. If main moves, add a second comparison and retain the original reference. A public GitHub repository exposes all pushed branches. Use a local branch or an independent private repository for private research.

## First control run

Observed on Linux with Python 3.12.14, one seed, first checkout adapter, no learned history. The baseline verifier passed. Each hunt returned 1 because survivors remained. The table reports final matrix counts after replaying generated cases against all mutants.

| Search | Original kills / 32 | Cases found | Final kills / 32 | Additional kills | Survivors |
| --- | ---: | ---: | ---: | ---: | ---: |
| none | 20 | 0 | 20 | 0 | 12 |
| random | 20 | 3 | 23 | 3 | 9 |
| anneal | 20 | 9 | 29 | 9 | 3 |
| genetic | 20 | 6 | 28 | 8 | 4 |

All additional kills from random and genetic fell within the anneal kill set on this seed. The three common survivors were m005, m009 and m032. Genetic also missed m028. Check the first two against the expanded adapter and review the equivalence argument for m032 separately. Keep this adapter frozen for reproduction. These observations establish a smoke test only. There is no timing comparison or evidence yet that memory improves results.

Run in a clean directory from a checkout containing B0. Keep the output directory private.

```bash
set -euo pipefail
base=338e2b7a49704c163949d4903b71df6de3c4abdb
run=$(mktemp -d)
git archive "$base" | tar -x -C "$run"
cd "$run"
python3 -V
python3 -B verify.py
for mode in none random anneal genetic
do
  rc=0
  python3 -B skills/kill-mutants/scripts/hunt.py examples/agentic/kill_checkout.py \
    --search "$mode" --jobs 1 --seed 42 --budget 500 --timeout 20 \
    > "$mode.json" || rc=$?
  test "$rc" -eq 1
  python3 -c 'import json,sys
r=json.load(open(sys.argv[1]))
assert r["status"]=="FAIL" and not r["incomplete"]
print(r["search"],r["mutants"],r["killed_before"],r["found_by_search"],r["killed_after"],r["survivors_after"])' "$mode.json"
done
```

The existing budget counts fitness evaluations per surviving mutant. Timeout applies to each mutant process. Neither option sets a global wall deadline. The original tests are translated in the adapter. Keep the same translation across arms and separately run real suite assertions.

## Development order and exit tests

1. **Measurement first.** Build a standard-library runner outside the measured revision. Extract immutable trees, fingerprint fixtures and mutant manifests, collect JSON and validate final kill IDs. Reproduce the control table, detect an intentionally broken report, distinguish surviving mutants from blocked runs and capture worker CPU. Keep raw outcomes even on failures.
2. **Budget controls.** Measure harness overhead with features off. Test cold startup, a budget shorter than baseline, forced timeouts, cleanup of workers and reservation for the final matrix. Check that partial evidence cannot authorize release. Obtain explicit architecture approval before changing framework behavior.
3. **Minimal reuse.** Compare fresh search, worker-local deduplication, shared run deduplication and persistent exact Top-1 separately. Test empty, corrupted, stale, incompatible and cross-repository records, duplicates from two agents, changed oracles and refuted equivalence. Verify rollback with memory disabled. Separate database I/O from replay cost.
4. **Ordering.** Hold the candidate pool and K fixed. Compare deterministic ordering, weighted scoring and optional MMR. Test ties, unknown features, K=0, K larger than the pool, duplicate signatures, empty history and cost caps. Vary K only in a separate experiment. Compare replay with and without seeding subsequent search.
5. **Discovery.** Compare a fresh exploration reserve alone, novelty alone, both and neither. Seed misleading history and introduce previously unseen defects. Check new-fault recall, candidate diversity and regression quality. Stop if the benefit is confined to previously known cases.
6. **Release decision.** Repeat promising changes on untouched projects. Present paired results and counterexamples for human review. Remove switches and variants that add maintenance without demonstrated value. Record approval separately in the ADR process.

## Fair comparisons

- Freeze the same original tests, targets, mutation IDs plus source hashes, adapters, seeds, hardware, Python, dependencies, worker count and isolation. Pair runs by project, revision, seed and budget. Randomize arm order and avoid concurrent timed runs. Use equal time and CPU allowances for the primary comparison and equal fitness calls for a secondary diagnostic.
- Use the six runnable examples and checkout as smoke fixtures. Pilot independent seeds, then size repetitions from variance and available resources. Thirty paired seeds is a planning estimate. Separate development projects from held-out evaluation. Treat projects as independent units when estimating generalization.
- Add [BugsInPy](https://github.com/soarsmu/BugsInPy), [QuixBugs](https://github.com/jkoppel/QuixBugs) and chronological histories from compatible Python projects. For regression tasks generate tests on the fixed version, hide the buggy revision, and count a hit only when the test passes on fixed and fails for the intended reason on buggy. Keep hidden defects and future commits out of retrieval and tuning.
- For each revision compare empty memory with a snapshot built only from earlier revisions. Reset between arms and seeds. Report build cost, storage growth and cumulative cost from revision one. Track previously seen defects separately from first encounters.
- Compare an agent with pytest alone, the same agent with [mutmut](https://github.com/boxed/mutmut), [Pynguin](https://github.com/se2p/pynguin), [Crucible](https://github.com/Jott2121/crucible) and MutantQA where supported. Pin tool versions and model settings. Evaluate generated tests using a common hidden mutation set and real faults. Record unsupported cases, setup effort, model costs and tool failures separately. Keep agent runs separate from engine-only results. [DSpot](https://github.com/STAMP-project/dspot) is a Java test amplification reference. MuTAP and Meta ACH inform the research comparison.
- Keep true assertions under independent review. Mutation score alone can reward tests that copy incorrect behavior. Report flaky tests, false equivalence claims and invalid assertions. Always show the raw denominator and list human-reviewed exclusions separately.

## Measurements and decisions

For every run retain the configuration digest, environment, seed, outcome, stage times, CPU seconds including children, peak memory, token and billing totals where applicable, calls, cache hits, attempted replays, generated cases, validated kill sets and timestamps. Track time to first additional kill, tests retained after reduction, timeout rate and cost per unique additional kill. Report zero-kill runs explicitly.

| Question | Measurement |
| --- | --- |
| Did we discover more? | Primary endpoint is previously unseen real faults detected within budget. Use held-out additional mutant kills as a proxy during development. |
| Were results available earlier? | Integrate the fraction of initial survivors newly killed over time and divide by the fixed horizon. Count only verified kills from their verification time. Mark incomplete runs separately. |
| Do strategies overlap? | For final new kill sets A and B, Jaccard overlap is intersection size divided by union size. Flag two empty sets as uninformative. Report IDs unique to each strategy and rerun after redistributing its budget. |
| Does memory pay? | At equal effectiveness compare 1 − warm cost / cold cost. Report missed targets as censored and disclose attainment rates. Include retrieval, misses, writes and validation. |
| What can we establish analytically? | Under deterministic isolated tests the union of kill sets grows monotonically. Under a fixed test count and unit costs, greedy maximum coverage has a 1 − 1/e approximation bound. Variable costs, adaptive generation and global deadlines require separate analysis. |

For a simple replay model let S be expected fresh search time, R retrieval cost, p hit probability and H and F conditional replay costs on hits and misses. Assuming unchanged search cost after a miss, replay pays when R + pH + (1−p)(F+S) < S. Check the assumption with measured misses. This condition cannot establish a speedup on its own.

Before held-out runs, record the primary endpoint, minimum useful gain, acceptable discovery loss, resource caps and stopping rule. Estimate paired differences with 95% project-clustered bootstrap intervals when enough projects are available. Report sample sizes and variation per project. Use a paired non-inferiority criterion for discovery when claiming time savings. Treat inconclusive results as pending. Prefer the simplest variant meeting those criteria.

For each decision save both SHAs, manifest, paired deltas and intervals, failures, overhead, overlap, simplest alternative, recommendation, reviewer and review link. Keep sensitive artifacts local.
