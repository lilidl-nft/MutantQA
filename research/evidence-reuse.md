# Can MutantQA reuse evidence without losing discovery?

**Proposed · Human review pending · 2026-12-14**

The goal is to find more previously unseen faults within the same time and CPU limits. A faster replay of yesterday's tests is valuable only if we measure what it displaces. The first experiment is whether replaying one compatible input beats starting a fresh search. Everything beyond that needs a measurable reason to exist.

See the [development and benchmark plan](benchmark.md) for the pinned baseline, first observations and tests. This research note leaves [the architecture records](../docs/mintlify/architecture-decisions.mdx) unchanged. Follow [human review](../AGENTS.md) before implementing architectural changes. Review the standard library and worker boundaries (001–003), search and external judgment (004–005), gate and equivalence (006, 010), and planned integrations and profiles (007–009).

## Where time can be saved

In the checkout walkthrough, the first generator clamps item counts to at least one and subtotals to zero or above. Repeated search cannot generate zero items or a negative subtotal. An agent can inspect the diagnosis and widen the adapter's test domain. The staged adapters show that intervention explicitly. A cache of ordinary purchases could reinforce the same blind spot.

Use the original tests first. For a survivor, try the cheapest eligible historical case, then spend the remaining search budget on fresh candidates. Compare replay alone with using failed replays as starting points. Preserve independent exploration even if historical success looks overwhelming.

```mermaid
flowchart TD
  A[Preflight and original tests] --> B[Survivor and diagnosis]
  B --> C{Compatible evidence within budget?}
  C -->|Yes| D[Rank and replay against current code]
  C -->|No| E[Fresh search]
  D -->|Still survives| E
  D -->|Difference observed| F[Validate evidence]
  E --> F
  F --> G[Recheck full kill matrix and gate]
  F --> H[(Eligible local history)]
  H -. Future runs .-> C
```

## One owner for each decision

| Problem | Smallest candidate | Question that justifies added complexity |
| --- | --- | --- |
| Repeated evaluations within a search | Worker-local set of canonical inputs | Is the function deterministic and is lookup cheaper than evaluation? |
| Repeated work across evaluators | Run-scoped shared records with provenance, a lightweight blackboard | Do workers encounter enough duplicate work to justify coordination? |
| Repeated work across revisions | Indexed SQLite lookup and bounded replay | Does replay save time after validating compatibility and paying for misses? |
| Selection among many records | Exact match, then stable ordering, then weighted ranking | Do the top few records change enough to improve detection? |
| Redundant candidates | Deduplicate inputs and observed signatures | Does diversity reranking find additional bugs? |
| Allocation across search strategies | Diagnosis rules and measured remaining time | Do adaptive policies beat rules after their learning cost? |
| Evidence integrity | Reuse deterministic gate checks for admission and final review | Which judgments still require a human? |

### Memory and audit

Keep worker observations in RAM. Let a coordinator merge small batches at synchronization points. Share verified discoveries through a run snapshot. Persist only eligible records locally with a retention limit and opt-out. Avoid database reads in the fitness loop. A blackboard can be a data structure shared by algorithms running under one agent. Additional model calls would need their own measured benefit.

Scope keys by repository, revision, target and dependency fingerprints, adapter and oracle versions, runtime, mutation operator and mutated source, input schema and canonical input digest. Capture seed, producer, parent evidence ID, cost, observation, signature and verification state. A mutant number alone is unstable. Treat changed context as stale. A compatible old input can become a fresh candidate after validation. Recompute the expected behavior and recheck the original and mutant. Never carry over a verdict. Exclude secrets, untrusted executable payloads and raw sensitive inputs. Keep databases and raw runs out of Git.

Separate hypotheses from observations, reproduced evidence, refutations, stale records and human decisions. Count duplicated evidence once across agents. A read-only auditor checks provenance, hashes, contradictions and replay results. A worker can reproduce disputed claims. Quarantine mismatches and surface uncertainty. An independent reviewer checks business intent because copying the original output can preserve a bug. Keep equivalence claims open to counterexamples even after human review. Finite search cannot establish general equivalence. Agent agreement adds no independent execution evidence.

### Retrieval and exploration

1. Filter invalid and incompatible records before scoring. Test a single exact lookup and a stable order by target, operator, replay cost and ID. Skip retrieval on cold starts if its estimated cost exceeds potential savings.
2. If ordering matters, rank a bounded pool of N candidates. Top-K selects a count. A second pass earns its place only when extra features change which inputs are worth executing. For normalized features try `S = wr R + wh H + wn Nove + wu U - wc C`. R measures relevance, H historical effectiveness with sample counts, Nove predicted novelty, U uncertainty and C replay cost. Use a common prior for unseen candidates. Log component contributions, missing features and tie breaks. Avoid rewarding identical evidence via multiple terms.
3. Compare a single ranking with incremental maximum marginal relevance (MMR). Select by `λ S_scaled − (1−λ) max similarity(candidate, selected)` with zero penalty on the first pick. Normalize base utility to [0,1] first. Diversity here concerns this batch. Historical novelty concerns prior experience. Charge both signature extraction and ranking. With fixed-size d features the incremental comparison cost is O(NKd).
4. A different input may follow the same path. Estimate novelty before execution from available metadata. After execution measure it using one minus maximum Jaccard similarity to a bounded archive of observed branches, reached/infected mutants, exceptions and invariant violations. Define identical empty signatures as equal and label missing traces unknown. Compare against simple signature deduplication. Keep actual kills and valid assertions as the success criteria.
5. Reserve fresh draws outside retrieval so a biased shortlist cannot exclude every unfamiliar candidate. Compare this reserve alone with adding a novelty bonus. Test each change separately. Keep search fitness and replay ranking independently calibrated.

These are exploratory settings from design discussions. Calibrate on training revisions only. Start with one common configuration before tuning profiles.

| Profile | R/H/Nove/U/C weights (%) | Pool / maximum K | Fresh share | MMR λ |
| --- | --- | --- | --- | --- |
| Fast | 35/35/10/5/15 | 20 / 3 | 5% | 0.90 |
| Standard | 30/25/20/10/15 | 50 / 5 | 15% | 0.75 |
| Deep | 20/20/35/15/10 | 100 / 10 | 25% | 0.60 |

### Time limits and failure behavior

Estimate setup, original suite, mutation preparation, verification and reporting separately. A monotonic deadline covers all stages. Reserve cleanup and final verification first. If even mandatory work cannot fit, report insufficient budget and offer a smaller explicit scope. Cap K by remaining time and conservative replay cost. Stop on success or poor marginal yield. Preserve partial results and mark missing evidence as blocked. Keep existing gate semantics. Never convert exhaustion into a pass.

A bandit can start cold by sampling alternatives, but a tiny budget may expire before any strategy learns. Prefer fixed rules for short runs. Use history as a decaying prior only after testing drift. Easy mutants disappear first, which biases raw kills per second. Compare like difficulty and account for execution order.

## Overlap and deferred alternatives

| Idea | Why wait or exclude it | Reopen when |
| --- | --- | --- |
| AIS / CLONALG and immune networks | Replay, existing genetic variation and deduplication cover much of selection, cloning and suppression | Nearby variants consistently help beyond ordinary seeded search |
| Ant colony and stigmergy | Indirect coordination through reinforced trails overlaps historical weights. Decay can model forgetting. Shared errors may amplify | Independent workers find complementary paths and a shared score beats a static index |
| MAP-Elites and novelty search | A behavior archive costs more than signature deduplication | Fresh discovery remains low despite the exploration reserve and MMR |
| Parallel tempering, swarms, differential evolution, chemical reaction optimization and tree search | Extra search machinery competes for the same budget | A specific multimodal, numerical or sequential workload defeats current controls |
| UCB, Thompson sampling, contextual bandits and Bayesian optimization | Learning and tuning cost may dominate short runs | Strategy choice matters across contexts and simple diagnosis rules lose reliably |
| BM25 via optional SQLite FTS5 | Text ranking helps free-form diagnoses more than exact structured keys | A labeled text retrieval set shows missed relevant evidence |
| MinHash, embeddings, vector storage, neural reranking or full RAG | Extra indexing, inference and maintenance | Exact lookup and lexical retrieval fail at measured scale |
| Dedicated LLM judge or mandatory evaluator swarm | Correlated judgments, latency and additional tokens | Excluded from core. External review remains optional |
| Separate auditor service, persistent test branch or duplicate validation rules | Synchronization and policy drift | Revisit service isolation only with concrete access or concurrency requirements |

These are functional overlaps, not mathematical equivalences. Search, test amplification and agent feedback already have precedents. The research question concerns incremental value under a fixed budget. No claim of originality or superiority follows from this design.
