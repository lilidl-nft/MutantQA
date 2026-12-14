# MutantQA 🧬

**Would your tests catch a bug if someone changed one operator?**

MutantQA gives coding agents five skills to answer that question and evaluate the rest of a project. Start with mutation analysis to find a missing test, or run all eight review stages through Quality Gate.

## See a missing test in action

An online store offers free shipping on orders of $50 or more. The tests cover $49.99 and $50.01. Both pass, even if a developer accidentally changes `>=` to `>`.

| Order | Correct shipping | Mutated shipping | Does the test catch the bug? |
| --- | ---: | ---: | --- |
| $49.99 | $5 | $5 | No |
| **$50.00** | **Free** | **$5** | **Yes** |
| $50.01 | Free | Free | No |

Run the example with Python 3.11 or newer. The examples use only the standard library. No agent, account, API key or installation is required.

```sh
git clone https://github.com/lilidl-nft/MutantQA.git
cd MutantQA
python examples/mutation_analysis.py
```

The example runs three intentionally faulty versions of the shipping rule. The original tests detect **2 of 3**. Adding the exact threshold detects **3 of 3**. Compare `before.matrix` and `after.matrix` in the output to see which test caught each defect. These numbers describe the example only.

## What each skill does

| Skill | What it does | What you learn |
| --- | --- | --- |
| [Mutation Analysis](skills/mutation-analysis/SKILL.md) | Maps each deliberate code change to the tests that detect it. Groups matching failure patterns and ranks distinct variants. | Which defects slip through, which tests overlap and where one new assertion could help. |
| [Property-Based Testing](skills/property-based-testing/SKILL.md) | Generates inputs for a rule that should hold across many cases. Can reduce a failing input to a smaller example. | Which edge cases violate the contract and how to reproduce them. |
| [Fault Injection](skills/fault-injection/SKILL.md) | Simulates an interrupted operation, checks the state it leaves behind and verifies recovery. | Whether a retry loses data or repeats a side effect. |
| [Resource Profiling](skills/resource-profiling/SKILL.md) | Measures latency and CPU time, then repeats the workload to track Python memory allocations. | Whether an operation stays within its budget and what needs deeper profiling. |
| [Quality Gate](skills/quality-gate/SKILL.md) | Guides the agent through all four techniques plus preflight, baseline, integration and regression. Saves evidence and a resumable report. | What passed, what failed, what could not be verified and what to do next. |

## Run each example

Run these commands from the repository root. The examples use the same [shipping rule](examples/shipping.py) so you can compare their results.

| Example | Command | Expected result |
| --- | --- | --- |
| [Mutation analysis](examples/mutation_analysis.py) | `python examples/mutation_analysis.py` | The strict threshold mutant survives until the exact boundary test is added. |
| [Properties](examples/property_based_testing.py) | `python examples/property_based_testing.py` | 200 seeded cases check that a larger order never increases the fee. |
| [Fault injection](examples/fault_injection.py) | `python examples/fault_injection.py` | The first save times out. Two attempts produce exactly one saved quote. |
| [Profiling](examples/resource_profiling.py) | `python examples/resource_profiling.py` | 500 timing samples, median and p95 latency, CPU time and five memory readings. Values vary by machine. |
| [Full review](examples/quality_gate.py) | `python examples/quality_gate.py` | Eight stages, a verdict and paths to a Markdown report and JSON record in a new local folder. |

To see a failed gate, deliberately set an impossible peak memory budget.

```sh
python examples/quality_gate.py --peak-budget 0
```

Expect **NO-GO** and exit code 1. The default 1 MiB budget is specific to this small demonstration. Set criteria appropriate to your own workload.

## Install for a coding agent

Review the skill files before installing. The installer checks the bundled files against [checksums.json](checksums.json) and preserves conflicting local edits.

```sh
python install.py --all
python install.py --all --check
```

The default command `python install.py` targets Codex. Add `--omp`, `--claude` or `--antigravity` for individual additional clients. Use `--all` for all four. To uninstall, remove only the five skill folders this installer created in the destinations it printed.

Ask your agent:

> Use quality-gate to test this project. Show me the defects that survived mutation testing and the evidence for each decision.

For a focused review:

> Use mutation-analysis on the pricing module. Find a surviving mutant and write the smallest test that catches it.

Automatic skill discovery depends on the client. The agent reads the project and chooses the appropriate commands. The standalone helpers process local data and trusted adapters. The gate helper records evidence and checks its integrity. It cannot independently discover how to build every project.

## How to read a review

1. **Preflight** checks configuration, build and available static diagnostics.
2. **Baseline** establishes whether the existing tests pass.
3. **Properties** explores input combinations and boundaries.
4. **Fault injection** checks state and recovery under controlled failures.
5. **Mutation analysis** compares defect detection before and after adding tests.
6. **Integration** exercises a user journey and a failure path across modules.
7. **Profiling** measures a clean workload against agreed criteria.
8. **Regression** repeats critical checks after restoring normal conditions.

**GO** requires eight passing stages with recorded evidence. **NO-GO** means a criterion failed. **BLOCKED** means the review lacks evidence or a required prerequisite. A verdict applies only to the recorded scope. Hashes help detect changes but do not authenticate the author.

### How mutation analysis works

For a real project, use a language-specific mutation runner or create controlled variants. Export the [kill matrix](skills/mutation-analysis/SKILL.md) with the tests that detected each variant. The included analyzer supports:

- **Dynamic subsumption.** If every test that kills A also kills B, and at least one other test kills B, A is the stricter target for this suite.
- **Equivalence screening.** Compare compiled Python variants and seek counterexamples. Identical kill sets alone cannot prove equivalence.
- **Diversity selection.** Prioritize minimal groups, then choose representatives with different failure patterns using Jaccard distance. This ranking uses an existing matrix and does not measure runtime savings.

Invalid programs and infrastructure errors must be reported separately from detected defects. A surviving variant is a reason to investigate.

## Development

Run `python verify.py` to exercise installation in a disposable profile, the five examples, the three verdicts and evidence integrity. After reviewing changes under `skills/`, regenerate hashes with `python refresh_checksums.py` and rerun verification. Keep private logs, personal paths and credentials out of examples and reports.

## License

[Apache License 2.0](LICENSE)
