# MutantQA Independent Evaluation Protocol (v2 — Updated for `0473a80`)

**Prepared:** 2026-12-18  
**Repository:** `lilidl-nft/MutantQA`  
**Evaluated revisions:**
- `B0`: `338e2b7a49704c163949d4903b71df6de3c4abdb` (original pinned baseline)
- `B1`: `0c225981a5e7bf9ee3c33e126b1e19f834c9e383` (post PR #13 + PR #20)
- `CURRENT`: `0473a803e3ec859b6d35e9d6555602f11396a16e` (`main`, post ADR-011–014 + PR #22 + CI v7)

## 1. Primary Question & Decision Thresholds (Pre-Registered)

**Primary question:** Under equal wall-clock and compute constraints, which testing method detects more previously unseen real defects with executable, repeatable, specification-valid tests—and what incremental value does MutantQA add over `pytest`, simple domain sampling (`Random10`, `Matched`), native property-based testing (`Hypothesis`), automated search (`Pynguin`), and competing mutation engines (`mutmut`, `Cosmic Ray`)?

**Pre-registered minimum useful improvement (MDE):**
- **Discovery gain:** >= +10 percentage points on unique real held-out defects (or >= +2 unique defects in small panels) with zero regression on existing detections.
- **Efficiency gain:** >= 2.0x wall-clock speedup with non-inferiority (<= 2 percentage points discovery loss).
- **Stopping / honesty rule:** If evidence is inconclusive or a comparator is unavailable (no LLM API credentials, Docker/dataset restriction), record the cell explicitly as `INCONCLUSIVE` or `BLOCKED` without workarounds or post-hoc threshold adjustment.

## 2. Anti-Leakage Rules (Held-Out Projects)

1. Development benchmarks (`tqdm` 2 & 9, `youtube-dl` 11/13/27/29/33/35, `checkout.py`) are reported separately from **held-out unseen projects** (`cookiecutter`, `httpie`, `thefuck`, `black` from BugsInPy; expanded 12-program QuixBugs set).
2. For all held-out tasks, adapters and generators are authored strictly from the **fixed function's signature, docstring, types, and pre-existing domain conventions** before inspecting the faulty revision; each adapter's SHA-256 is frozen before running any arm.
3. Every generated test file is executed **twice in fresh subprocesses** on both fixed and buggy revisions. A hit is credited only when the exact same test passes 2/2 times on fixed and fails 2/2 times with an `AssertionError` / observable target difference on buggy.
4. No LLM is used as a judge.

## 3. Experimental Tracks & Status Policy

| Track | Scope | Comparators | Status Expectation |
| --- | --- | --- | --- |
| T1 · Internal Control & Ablation | `examples/agentic/checkout.py` (32/36 mutants, seeds 42–44) | `338e2b7`, `0c22598`, `0473a80` (default, `--isolate-process`, `--no-witness-sharing`, `--no-cache`, `--operators all`, `--supplemental novel/random`) | Executed |
| T2 · QuixBugs Regression (12 programs × 3 seeds = 36 trials) | 3 prior controls + 9 newly added eligible Python programs | MutantQA (`0c22598`, `0473a80` anneal/genetic/+sup novel/+sup random/+ops all), `Random10`, `Matched`, `Hypothesis`, `Pynguin 0.48.0` | Executed |
| T3 · BugsInPy Real Historical Defects (Dev + Held-Out) | Dev (`tqdm`, `youtube-dl`) + Held-out unseen projects (`cookiecutter`, `httpie`, `thefuck`, `black`) | Same comparators as T2 (with `mutate()` locality tagged explicitly) | Executed |
| T4 · Mutation Engine Concordance & Independent Hidden Oracle | `checkout.py` + held-out Python targets | `MutantQA` (default & `--operators all`), `mutmut 3.10.0`, `Cosmic Ray` (independent hidden oracle for scoring all generators) | Executed |
| T5 · Agentic LLM Workflows (`pytest` vs `+mutmut` vs `+Hypothesis` vs `+MutantQA`) | Same LLM agent, model, temperature, token budget | Requires live external LLM API credentials (prohibited by no-secrets / no-paid-services rule) | `BLOCKED` (no LLM API in isolated sandbox) |
| T6 · Evaluation Log Prototype (`0927b7ee`) & Official TestGenEval 1,210-file Docker | Local `/workspace/MutantQA-log/` & upstream Docker containers | Prototype not present in VM; live ADR-014 in-RAM retention measured end-to-end instead; TestGenEvalLite reachability checked separately | `PARTIAL / BLOCKED` (documented explicitly) |
| T7 · Literature Comparison | `DSpot` (Java), `MuTAP`, `Meta ACH` | Primary-source methodological comparison | `BIBLIOGRAPHIC` |


## 4. Execution Addendum (2026-12-18)

After the v2 protocol above was frozen, the user supplied `DEEPSEEK_API_KEY` via secure proxy injection and authorized Track 5 live agentic comparison using `deepseek-reasoner` (`opencode-ai@1.19.6` hung on `init` in the sandbox, so an auditable minimal tool-calling harness `scripts/exp5_agentic_deepseek.py` ran directly against `api.deepseek.com` with identical `read_file`/`write_file`/`run_bash` tools, stripping `DEEPSEEK_API_KEY` from subprocess environments). Track 5 is therefore **EXECUTED** (24 controlled runs across 6 real bugs × 4 arms + 15-turn diagnostic trace on `quixbugs:kth`). Drafted ADR proposals (`ADR-015`, `ADR-016`, `ADR-017`) remain **Proposed** pending explicit human approval per `AGENTS.md`.
