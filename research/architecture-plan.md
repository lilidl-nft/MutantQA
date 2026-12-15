# Experimental architecture plan for evidence reuse

> [!WARNING]
> Research branch only. Use [main](https://github.com/lilidl-nft/MutantQA/tree/main) for installation. All decisions below are **Proposed** and await human review. This document changes no runtime behavior.

**First milestone** — Build a repeatable benchmark that can tell whether replaying a single historical input saves time and preserves the ability to find new defects. Budget enforcement, persistent storage and ranking are separate experiments. Each can stop independently.

Read the [research rationale and alternatives](evidence-reuse.md), [baseline and reproduction commands](benchmark.md), [architecture records](../docs/mintlify/architecture-decisions.mdx) and [review policy](../AGENTS.md). The identifiers below are local to this plan. Approval of the document or publication of this branch does not approve implementation.

## 1. Boundaries and data flow

The control is [338e2b7](https://github.com/lilidl-nft/MutantQA/commit/338e2b7a49704c163949d4903b71df6de3c4abdb). Keep its adapter, AST mutations, isolated processes, search defaults and gate intact. Run the same external measurement code against immutable copies of control and candidate. Keep tests alongside the change they verify. Branch from the experiment for independent variants only when a configuration switch cannot isolate them.

```mermaid
flowchart TD
  A[External benchmark runner] --> B[Freeze revision and workload]
  B --> C[Measure original tests and identify survivors]
  C --> D{Eligible history and replay budget?}
  D -->|Yes| E[Select bounded candidates]
  D -->|No| F[Search from fresh inputs]
  E --> G[Evaluate on current original and mutant]
  G -->|Survives| F
  G -->|Difference| H[Replay final matrix]
  F --> H
  H --> I[Validate evidence]
  I --> J[Existing release gate]
  I --> K[(Optional local history)]
  K -. Later revisions .-> D
  H --> L[Benchmark observations]
```

This is the proposed logical flow. Today [hunt.py](../skills/kill-mutants/scripts/hunt.py) runs original tests and targeted search in the first worker pass, then rechecks generated cases across mutants. Preserve that division when adding replay inside the worker. A second full baseline pass would inflate the cost of reuse.

## 2. Decision register

| ID | Proposed decision and rationale | Cost or failure mode | Evidence required to keep it |
| --- | --- | --- | --- |
| E01 | Measure externally with standard-library tools. Keep the runner independent of the revision under test (ADR-001). | Instrumentation and process startup can obscure small gains. | Two identical control runs agree on outcomes. Report timing noise and runner overhead. |
| E02 | Preserve syntax-aware mutation and worker isolation (ADR-002–004). The coordinator owns scheduling and writes. | Parallel execution can reorder discoveries. | Fixed seeds, stable task ordering and deterministic merge produce matching verified kill sets. |
| E03 | Add an optional monotonic deadline around the run (ADR-007–008). Keep evaluation counts and per-worker timeouts distinct. | Too little time for verification can create misleading partial scores. | Tiny budgets, worker timeouts and interrupted final passes preserve evidence and cannot yield GO. |
| E04 | Start with exact input replay. Separate worker memory, run sharing and repository persistence. | Lookup, failed replays and writes may cost more than fresh search. | Compare all three scopes independently, including a disabled path and cold start. |
| E05 | Use the gate's deterministic evidence rules for admission. Keep model judgment external (ADR-005–006, 010). | Repeated observations can reinforce a wrong oracle. | Reject stale, contradictory and duplicated claims. Reproduce counterexamples on current code. |
| E06 | Try stable ordering before weighted ranking. Add diversity only if duplicates displace useful inputs. | Tuning can overfit the checkout example. | Compare at fixed pool, K and cost on unseen projects. |
| E07 | Protect a share of fresh search. Test historical novelty independently of batch diversity. | Novel inputs may consume time without exposing faults. | Measure previously unseen defects separately from repeated kills. |
| E08 | Keep optional pytest and Ruff checks outside scoring (ADR-009). | Different environments can skew comparisons. | Record tool versions and skipped checks. Preserve the standard-library control. |

## 3. Runtime contracts

### Coordinator and workers

1. Capture revision, environment, adapter and dependency fingerprints, seed, worker limit and selected policy. Estimate mandatory work using the actual workload. Record the estimate and actual durations independently.
2. Compute search allowance as the positive remainder after elapsed time and reserves for matrix validation, cleanup and reporting. Before launching a worker cap its timeout by remaining allowance. Recheck before each replay batch. Stop scheduling when mandatory work cannot fit.
3. Send each worker a bounded immutable snapshot of eligible inputs. Keep candidate deduplication local to a deterministic target and execution context. Count replay attempts against the same evaluation allowance as fresh candidates. Include lookup, serialization and persistence in total time.
4. Merge records in stable mutant and candidate order at batch boundaries. Count one discovery per unique evidence identity. Use a single writer and bounded transactions. Avoid database queries inside the fitness loop.
5. Preserve generated-case count separately from final confirmed kills. A single test can kill several mutants. Validate results with the current full matrix before reporting a verified gain.

Maintain [gate.py](../skills/gate-release/scripts/gate.py) precedence. A failed required stage yields NO-GO (1). Gaps without failures yield BLOCKED (2). Tool, input and integrity errors use 3. GO (0) requires complete passing evidence. A timeout reason belongs in the run record. A missing optional cache can fall back to fresh search. Invalid required evidence must remain visible.

### Evidence and storage

| Record | Required fields | Lifecycle |
| --- | --- | --- |
| Run | Run ID, repository, revision, runtime, configuration digest, budget, seed, timestamps | Immutable manifest per attempt |
| Target | Function, source and dependency fingerprints, mutation operator, mutated source digest, adapter and oracle versions | Recompute on each revision |
| Candidate | Canonical typed input, schema version, digest, source run, parent evidence ID | Validate allowed types and size before replay |
| Observation | Candidate and target IDs, original and mutant outcomes, diagnosis, elapsed cost, measured signature | Append per execution with provenance |
| Review | Evidence ID, status, reason, reviewer, review source, superseded record | Preserve history of challenges and corrections |

Use an opt-in repository-local SQLite database outside tracked files. Index repository, target, operator and schema for lookup. Deduplicate exact records by context and input digest. Use parameterized queries, versioned schemas and bounded retention. Exclude credentials, private payloads and executable serialization. Skip persistence if an input cannot be safely reconstructed. Test schema mismatch, lock contention and interrupted writes. Disable incompatible history with a diagnostic and retain the original database for inspection.

A changed target invalidates previous verdicts. An old input can remain eligible after schema and domain checks. Recompute both outcomes. A human reviews business expectations and equivalence arguments. Absence of a counterexample leaves the hypothesis open. A refutation supersedes the claim and links to a reproducible case.

### Selection policy

Filter incompatible records before scoring. Try exact Top-1, then stable Top-K, then a weighted score on a bounded shortlist. Log relevance, effectiveness, predicted novelty, uncertainty and cost contributions. Calibrate on training projects only. Break ties by stable ID. Apply MMR as a separate variant with a penalty for similarity to the current selection. Omit that penalty from the base score. Measure actual novelty after execution. Cap K by time and stop replay at the first confirmed difference for the target.

The [candidate weights and profiles](evidence-reuse.md) are exploratory. Defer BM25 until text fields demonstrably improve retrieval. Keep AIS, ant colony, MAP-Elites, bandits and parallel tempering outside the first implementation. Reopen one only against a documented failure of the simpler control.

## 4. Delivery sequence

| Phase | Deliverable and comparison | Exit test or stop condition |
| --- | --- | --- |
| 0. Baseline | External runner, frozen fixture manifest, JSON validator and paired report. No engine changes. | Reproduce the four control results below and reject invalid fixtures. |
| 1. Budget | Measure existing behavior first. After review, implement optional deadline and cleanup. | Test zero, insufficient, exact-boundary and interrupted runs. Check disabled-mode parity. |
| 2. Memory | Compare worker-local deduplication, run sharing, exact persistent replay and fresh search. | Stop expanding a scope if saved work fails to cover its costs. |
| 3. Ranking | Hold candidate pool constant. Compare stable ordering, weighted scoring, deduplication and MMR individually. | Include empty pools, ties, missing features, K=0 and K above pool size. Remove redundant stages. |
| 4. Exploration | Cross fresh reserve on/off with novelty bonus on/off. Include misleading history and changed adapters. | Reject gains that depend on previously seen defects while lowering new-fault detection beyond the agreed margin. |
| 5. Review | Repeat on held-out histories and external controls. Prepare a focused change from current main with tests. | Human review of evidence, operating limits, rollback and ADR changes before integration. |

### First benchmark work package

- [ ] Add a runner and tests under a proposed `benchmarks/` directory. Extract each SHA with Git into separate temporary directories. Keep raw reports outside version control.
- [ ] Run the [checkout protocol](benchmark.md) with seed 42, one job, 500 evaluations per survivor and 20 seconds per worker. Expect 32 mutants and 20 original kills. Expect final counts of 20, 23, 29 and 28 for none, random, anneal and genetic respectively. Genetic produced six cases for eight additional kills.
- [ ] Check IDs and mutated source hashes across arms. Reject mismatched manifests, truncated JSON, duplicate IDs, inconsistent exit status or missing final rows. Keep valid failures as observations.
- [ ] Compare control against itself before measuring a candidate. Capture wall time, child CPU where available, counts, incomplete rows and overlap. Mark unavailable fields explicitly. A final report alone cannot establish time to first kill.
- [ ] Reproduce the results from a fresh checkout. Attach configuration, both SHAs, paired differences and anomalies to the review. Run `python3 -B verify.py` separately from timed trials.

## 5. Promotion and rollback

Before held-out evaluation, record the minimum useful gain, allowed loss in new-fault recall, resource caps and stopping rule. Leave these values open until the control pilot estimates variance. Freeze them before examining held-out results. Pair by project, revision, seed and budget. Freeze history at the preceding revision. Report cold, warm and cumulative costs including history construction. Reallocate saved budget when removing an algorithm to measure its real marginal contribution.

Adopt the simplest variant meeting the agreed criteria. If evidence is inconclusive, retain the current default. For rollback, disable retrieval and writes, bypass ranking, restore fresh search and compare the control manifest again. Preserve diagnostic records locally. Never require a database migration to run the original workflow.

| Review item | State |
| --- | --- |
| E01–E08 | Proposed |
| Reviewer, date and decision source | Pending human review |
| Benchmark protocol and initial smoke run | [Available](benchmark.md) |
| Comparative results and release eligibility | Pending |
