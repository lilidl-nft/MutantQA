# MutantQA documentation

In the [checkout example](mintlify/index.mdx), all three tests pass, yet 13 of 34 deliberate changes escape detection. Seven new regression tests catch 12 of them. The remaining change produces the same result for every valid order.

## Guides

| Goal | Guide |
| --- | --- |
| See how seven tests catch twelve more mutations | [The checkout example](mintlify/index.mdx) |
| Run the demo and install the skills | [Quickstart](mintlify/quickstart.mdx) |
| Estimate the cost of a run | [Profiles and timing](mintlify/profiles.mdx) |
| Generate inputs for a Python function | [Write an adapter](mintlify/mutations.mdx) |
| Explain why one mutant survives | [Checkout walkthrough](mintlify/checkout.mdx) |
| Decide which skill to use | [Seven skills](mintlify/skills.mdx) |
| Interpret a release verdict | [Release gate](mintlify/release.mdx) |

For runnable examples and agent prompts, see [Agent workflows](agent-workflows.md).

## Architecture

- [Architecture overview](mintlify/architecture-overview.mdx) follows a shipping rule from the adapter to a regression test.
- [Design principles](mintlify/design-principles.mdx) explains what the evidence can establish and where judgment matters.
- [Architecture decision records](mintlify/architecture-decisions.mdx) tracks design trade-offs, implementation and human review.

## Evaluation reports

- [2026-12-18 independent evaluation (es)](reports/2026-12-18-evaluation/README.md) · [English manifest](reports/2026-12-18-evaluation/RESULTS.md) · [Protocol](reports/2026-12-18-evaluation/protocol.md) — covers Tracks 1–5 (`checkout.py`, 12 `QuixBugs`, `BugsInPy` dev & held-out, `mutmut`/`Cosmic Ray` hidden oracle, and live `deepseek-reasoner` agentic comparison), raw JSON outputs, charts, and scripts backing proposed ADR-015 through ADR-017.

## Runtime estimates

The checkout example has 34 mutants. With two workers and no separate test suite, Standard and Deep cover the entire function, and Fast stops at its limit of 32. The search budget changes how long the agent can spend on each survivor.

| Profile | Mutant limit | Evaluations per survivor | Estimated time |
| --- | ---: | ---: | ---: |
| Fast | 32 | 150 | 1.8–3.5 s |
| Standard | 200 | 500 | 1.9–3.9 s |
| Deep | All eligible mutants | 1,500 | 1.9–4.4 s |

These estimates assume 100 ms per worker and 30 µs per evaluation. For a release review, add twice the duration of your test suite to cover the baseline and regression runs. The estimates exclude agent time and external services.

## Preview the interactive site

GitHub shows the source for interactive components. To use the calculator, run the following commands from the repository root with Node.js 22 or later.

```sh
cd docs/mintlify
npx mint dev
```

Open the local address printed by the CLI and choose **Profiles and timing**. The Mintlify project root is [`docs/mintlify`](mintlify/), where `docs.json` defines the navigation.
