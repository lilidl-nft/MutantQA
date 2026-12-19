# MutantQA Independent Evaluation — Technical Summary & Reproduction Manifest

**Date:** 2026-12-18  
**Evaluated Repository:** `lilidl-nft/MutantQA`  
**Pinned Revisions:**
- `B0` (historical control): `338e2b7a49704c163949d4903b71df6de3c4abdb`
- `B1` (pre-ADR integration): `0c225981a5e7bf9ee3c33e126b1e19f834c9e383`
- `CURRENT` (`main` HEAD): `0473a803e3ec859b6d35e9d6555602f11396a16e` (6/6 CI checks verified green; `9e082d77` also verified 6/6 green)

**Environment:** Ubuntu 24.04 Linux (`6.18.65-x86_64`), 4 vCPUs, Python `3.12.16` (main venv: `pytest 9.2.0`, `hypothesis 6.177.1`, `mutmut 3.10.0`, `cosmic-ray 8.4.3`, `coverage 7.18.0`), Python `3.11.18` (`venv-pynguin`: `pynguin 0.48.0`, `pytest 8.4.2`).

## Execution Status Matrix

| Track | Scope | Status | Raw Artifact |
| --- | --- | --- | --- |
| T1 · Control & Ablation | `examples/agentic/checkout.py` (32/36 mutants × 3 seeds × 20 arms) | **EXECUTED** | `results/exp1_checkout.json` |
| T2 · QuixBugs Regression | 12 Python programs (`4257f44b`) × 3 seeds × 11 arms = 396 double-replayed trials | **EXECUTED** | `results/exp2_quixbugs.json` |
| T3A · BugsInPy Dev + Locality | 8 prior bugs (`tqdm` 2, 9; `youtube-dl` 11, 13, 27, 29, 33, 35) × 3 seeds + `tqdm #9` locality control | **EXECUTED** | `results/exp3a_bugsinpy_dev.json` |
| T3B · BugsInPy Held-Out Unseen | 7 eligible unseen bugs (`httpie` 3, 5; `cookiecutter` 1; `thefuck` 1, 7, 9, 10; `httpie #1` excluded at extraction) × 3 seeds, strict anti-leakage | **EXECUTED** | `results/exp3b_bugsinpy_heldout.json` |
| T4 · Engines & Hidden Oracle | `mutmut 3.10.0` AST concordance + `Cosmic Ray` independent hidden oracle (281 mutants across 5 targets) + `coverage.py` | **EXECUTED** | `results/exp4_engines.json` |
| T5 · Agentic LLM Workflows (`deepseek-reasoner`) | 6 real bugs (`httpie #5`, `thefuck #7/#9/#10`, `tqdm #9`, `quixbugs:kth`) × 4 arms (`pytest`, `+Hypothesis`, `+mutmut`, `+MutantQA`) + 15-turn diagnostic | **EXECUTED** | `results/exp5_agentic_deepseek.json` |
| T6 · Eval-Log (`0927b7ee`) & TestGenEval | `/workspace/MutantQA-log/` prototype absent in VM; `kjain14/testgenevallite` HTTP 200 verified (`gated=false`, parquet available), full 1,210-file Docker evaluation not executed | **PARTIAL / BLOCKED** | — |
| T7 · Literature | `DSpot` (Java), `MuTAP`, `Meta ACH` | **BIBLIOGRAPHIC** | — |

## Key Quantitative Findings

1. **Track 1 (`checkout.py`, 3 seeds):**
   - `B0_anneal`: 10.24 s, `B1_anneal`: 10.65 s → `CUR_anneal`: **0.74 s** (**14.3× speedup**, exact same 29/32 kills).
   - Ablation proves ADR-011 worker pool drives ~99% of speedup (`CUR_anneal_pool_only` = 0.74 s vs `CUR_anneal_isolate` = 14.37 s).
   - ADR-012 witness sharing halves generated cases (`9 → 5`) and reduces evaluations (`3,040 → 2,662`), while canonical cache avoids 620–1,111 calls (wall-clock neutral on microsecond pure functions: `0.73 s` no-cache vs `0.74 s` cached).
   - ADR-013 `--operators all` expands `checkout.py` from 32 → 36 mutants (`31–32/36` killed in `0.75 s`).
2. **Track 2 (`QuixBugs`, 12 programs × 3 seeds = 36 trials):**
   - `MutantQA_CUR_no_share`: **12/12 unique, 33/36 trials (91.7%)**, med 0.71 s, 15.5 cases.
   - `MutantQA_CUR_anneal` (default, witness sharing ON): **11/12 unique, 28/36 trials (77.8%)**, med 0.65 s, 3.0 cases — witness sharing caused a **−5 trial (−13.9 pp) recall regression** (0/3 on `is_valid_parenthesization`, drops on `lis` and `kth`).
   - `MutantQA_CUR_sup_novel`: **11/12 unique, 30/36 trials (83.3%)**, recovering 2/2 missed seeds on `possible_change` (vs `sup_random` 29/36).
   - `Matched` (3.0 cases): **11/12 unique, 21/36 (58.3%)** — MutantQA beats size-matched random by +19.4 pp (default) and +25.0 pp (`+sup novel`).
   - `Random10`: **11/12 unique, 32/36 (88.9%)**, 0.00 s; `Hypothesis_10`: **11/12, 31/36 (86.1%)**, 0.04 s; `Hypothesis_50`: **12/12, 36/36 (100%)**, 0.17 s; `Pynguin 0.48`: **0/12, 0/36** (13 timeouts, 14 `no_valid_tests`, 9 misses).
3. **Track 3A (`BugsInPy` Dev, 8 bugs × 3 seeds = 24 trials + `tqdm #9` locality):**
   - `MutantQA_CUR_no_share`: **6/8 unique, 14/24** (315 cases, exact replication of `B1`).
   - `MutantQA_CUR_sup_novel_noshare`: **7/8 unique, 17/24** (320 cases, +5 sup) — live end-to-end recovery of `youtube-dl #35` (3/3 vs 0/3 default and 0/3 `sup_random`).
   - `MutantQA_CUR_anneal`: **6/8 unique, 13/24** (103 cases) vs `Matched` (103 cases): **4/8 unique, 10/24**.
   - `Random10`: **7/8, 18/24**; `Hypothesis_10`: **6/8, 17/24**; `Hypothesis_50`: **7/8, 20/24**.
   - `tqdm #9` locality control (`budget=500`): `local_genetic` hits **3/3 (100%)** in 1.36 s vs **0/3** for `resampling_*`, `Random10`, and `Hypothesis_50`.
4. **Track 3B (`BugsInPy` Held-Out Unseen: `httpie`, `cookiecutter`, `thefuck`, 7 eligible bugs × 3 seeds = 21 trials):**
   - `MutantQA_CUR_ops_all`: **5/7 unique, 10/21**, 0 errors — ADR-013 `MCR` operator uniquely enabled `thefuck #7` (`php_s`: `in` → `not in`) where default operators produced 0 mutants (3 errors).
   - `MutantQA_CUR_no_share`: **4/7 unique, 10/21** (3/3 on `httpie #5 KeyValueType` vs 1/3 `Random10`, 2/3 `Hypothesis_10`).
   - `MutantQA_CUR_sup_novel`: **4/7 unique, 9/21** (no generalization gain over default 9/21; only 1 supplemental case triggered).
   - `Random10`: **5/7, 12/21**; `Matched`: **5/7, 9/21**; `Hypothesis_10`: **5/7, 14/21**; `Hypothesis_50`: **5/7, 15/21**.
   - All tools scored 0/3 on `cookiecutter #1` and `thefuck #1` under blind fixed-signature adapters.
5. **Track 4 (Engine Concordance & Independent Cosmic Ray Hidden Oracle, 281 mutants across 5 targets):**
   - `MutantQA` vs `mutmut 3.10.0` AST concordance: **32/32 (100%)** across all 16 AST-identical mutants on `checkout.py` (both baseline and expanded suites).
   - Independent Cosmic Ray hidden oracle (281 mutants): `MutantQA_no_share` **264/281 (94.0%)** > `Hypothesis_50` **258/281 (91.8%)** > `MutantQA_anneal` **254/281 (90.4%)** > `MutantQA_ops_all` **251/281 (89.3%)** > `Hypothesis_10` **242/281 (86.1%)** > `Random10` **219/281 (77.9%)** > `Matched` **175/281 (62.3%)**.
6. **Track 5 (Live Agentic Comparison with `deepseek-reasoner`, 6 real bugs × 4 arms = 24 runs, 10-turn / 120s budget):**
   - `Agent_pytest`: **6/6 (100%)**, med 46.6 s, total cost `$0.0436`, 0 adapter LOC.
   - `Agent_mutmut`: **5/6 (83.3%)**, med 54.3 s, total cost `$0.0412`, 0 adapter LOC.
   - `Agent_Hypothesis`: **5/6 (83.3%)**, med 82.9 s, total cost `$0.0684`, 0 adapter LOC.
   - `Agent_MutantQA`: **1/6 (16.7%)**, med 25.7 s, total cost `$0.0311`, med 67.5 adapter LOC (5/6 `no_suite` due to hitting 10-turn limit).
   - 15-turn diagnostic on `quixbugs:kth` confirmed `hunt.py` killed `11/12` mutants on turn 9 (`<1 s`), but the agent spent 5 turns onboarding (`SKILL.md`/`hunt.py`), 2 writing `adapter.py`, and 4 parsing JSON because `hunt.py` lacks `--emit-pytest`; at turn 15 it emitted 33 pytest tests achieving `HIT` (`100%/100%` coverage).

## Reproduction Commands

```bash
EVAL=docs/reports/2026-12-18-evaluation  # Scripts under $EVAL/scripts/, raw JSONs archived under $EVAL/results/
# Note: scripts assume an isolated virtualenv with pytest, hypothesis, mutmut, cosmic-ray, coverage, matplotlib, and pinned external benchmark repos under $EVAL/repos/.
"$EVAL/venv/bin/python" -B "$EVAL/scripts/exp1_checkout.py"
"$EVAL/venv/bin/python" -B "$EVAL/scripts/exp2_quixbugs.py"
"$EVAL/venv/bin/python" -B -W ignore "$EVAL/scripts/exp3_bugsinpy_dev.py" --mode all
"$EVAL/venv/bin/python" -B -W ignore "$EVAL/scripts/exp3b_bugsinpy_heldout.py"
"$EVAL/venv/bin/python" -B -W ignore "$EVAL/scripts/exp4_engines.py" --part all
"$EVAL/venv/bin/python" -B -W ignore "$EVAL/scripts/exp5_agentic_deepseek.py" --indices 0,1,2,3,4,5
"$EVAL/venv/bin/python" -B "$EVAL/scripts/generate_charts.py"
"$EVAL/venv/bin/python" -B "$EVAL/scripts/generate_chart6.py"
```
