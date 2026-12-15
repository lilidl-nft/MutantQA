> [!WARNING]
> **EXPERIMENTAL BRANCH — Research only. Do not install from this branch.**
> For normal use, [open the stable README](https://github.com/lilidl-nft/MutantQA/tree/main) or [download main as a ZIP](https://github.com/lilidl-nft/MutantQA/archive/refs/heads/main.zip).
> To fetch only the stable branch, run `git clone --single-branch --branch main https://github.com/lilidl-nft/MutantQA.git`.

Research contributors can start with the [architecture plan](research/architecture-plan.md), [benchmark protocol](research/benchmark.md) and [design alternatives](research/evidence-reuse.md).

---

# MutantQA 🧬

**Code coverage tells you which lines ran. 
Mutation testing tells you whether your assertions would notice if those lines were wrong.**

**MutantQA** is a set of seven agent skills for search-based mutation testing in pure Python, with no dependencies. It parses your code into an AST(Abstract Syntax Tree) and injects one-token defects: relational, arithmetic, constant and negated-condition mutants. It runs your suite against each one in an isolated process. For every mutant that survives, it does not stop at a score. It hunts for the input that kills it, with **simulated annealing** or a **genetic algorithm** guided by a reach, infect and propagate fitness function. The input that wins becomes a regression test you can paste into your suite.

📄 **[Docs](https://mutantqa.mintlify.app/)**  |  📌 **[Quickstart](https://mutantqa.mintlify.app/quickstart)**  |  🧮 **[Runtime Calculator](https://mutantqa.mintlify.app/profiles)**

In the bundled demo, two hand-written tests kill 8 of 13 mutants. With 500 evaluations per survivor, random sampling kills none of the 5 survivors and annealing kills all 5, rediscovering the exact boundaries `5000`, `0` and `-1` without being told where they are. Try it in under a minute with nothing but Python 3.11 or newer:

```sh
git clone https://github.com/lilidl-nft/MutantQA.git
cd MutantQA
python examples/kill_mutants.py
```

## Quick start

You need Git and Python 3.11 or newer. Check with `python --version` (Windows) or `python3 --version` (macOS, Linux and WSL).

**Windows (PowerShell)**

```powershell
git clone https://github.com/lilidl-nft/MutantQA.git
cd MutantQA
python examples\kill_mutants.py
python install.py --all
```

**macOS, Linux and WSL**

```bash
git clone https://github.com/lilidl-nft/MutantQA.git
cd MutantQA
python3 examples/kill_mutants.py
python3 install.py --all
```

`--all` installs the skills for every supported client: Codex, omp, Claude Code and Antigravity. Each destination prints `🧬 OK 7/7`. To install only the clients you use, replace `--all` with their flags: `--codex`, `--omp`, `--claude` or `--antigravity`, alone or combined, for example `python install.py --omp --claude`. With no flag at all, it installs for Codex. WSL has its own Linux home folder, so an installation inside WSL is visible only to agents that run inside WSL. Install on both sides if you use both.

Then open your agent in a project and ask:

> Use kill-mutants on the pricing module. Hunt the survivors with simulated annealing and turn each killing input into a test.

**Update** later from the same folder:

```sh
git pull
python install.py --all    # python3 on macOS, Linux and WSL; use the same flags as before
```

The installer upgrades the copies it installed and never overwrites a skill you edited.

**Troubleshooting**

| Message | Fix |
| --- | --- |
| `can't open file ... install.py` or `not a git repository` | Run the command inside the `MutantQA` folder. Use `cd MutantQA` first. |
| `python` is not found on Windows | Try `py install.py --all`, or install Python from python.org with "Add to PATH" checked. |
| Python 3.10 or older (for example Ubuntu 22.04 in WSL) | Install a newer one, for example `sudo apt install python3.12` from the deadsnakes PPA or `uv python install 3.12`, then run the commands with that version. |
| `Different local skill preserved` | You edited that skill, or it was installed another way. Review it, rename or remove the folder that the message names, and run the installer again. |
| `Renamed skill: ... is now ...` | A folder from an older version uses an earlier name. Remove it after reviewing it. |

## See evolution find a missing test

An online store offers free shipping on orders of $50 or more. The tests cover $49.99 and $50.01. Both pass, even if a developer accidentally changes `>=` to `>`.

| Order | Correct shipping | Mutated shipping | Does the test catch the bug? |
| --- | ---: | ---: | --- |
| $49.99 | $5 | $5 | No |
| **$50.00** | **Free** | **$5** | **Yes** |
| $50.01 | Free | Free | No |

Run the example with Python 3.11 or newer. It uses only the standard library. No agent, account, API key or installation is required.

```sh
git clone https://github.com/lilidl-nft/MutantQA.git
cd MutantQA
python examples/kill_mutants.py
```

`create-mutants` breeds 13 mutants of the shipping rule. The two hand-written tests kill 8. Then each survivor is hunted with the same budget of 500 evaluations:

| Search | Survivors killed | What it found |
| --- | ---: | --- |
| Random sampling | 0 of 5 | Orders between -$10 and $1,000 almost never land on an exact boundary. |
| Genetic algorithm | 4 or 5 of 5 | A population of orders that evolves toward the boundaries. |
| **Simulated annealing** | **5 of 5** | `shipping(5000) == 0`, `shipping(0) == 500` and `shipping(-1)` raises `ValueError`. |

The search is guided by how close each input comes to making the mutant behave differently: first to reach the mutated line, then to change the value of the mutated expression, and finally to change the output. These numbers describe the example only.

## What each skill does

| Skill | What it does | What you learn |
| --- | --- | --- |
| [create-mutants](skills/create-mutants/SKILL.md) | Breeds one-token defects in Python with the standard `ast`(Abstract Syntax Tree) module: relational, arithmetic, constant and negated-condition mutants. | Which realistic mistakes are possible in a function. |
| [kill-mutants](skills/kill-mutants/SKILL.md) | Runs your tests against each mutant in its own process, then hunts survivors with simulated annealing or a genetic algorithm. Analyzes kill matrices, subsumption and equivalence candidates. | Which defects slip through, the input that catches each one and a suggested test. |
| [shrink-suite](skills/shrink-suite/SKILL.md) | Evolves the smallest subset of tests that still kills every killed mutant. | Which tests are essential and which overlap. |
| [break-invariants](skills/break-invariants/SKILL.md) | Generates inputs for a rule that should always hold. With a score, anneals toward the documented boundaries. Shrinks failing inputs. | Which edge cases violate the contract and how to reproduce them. |
| [inject-faults](skills/inject-faults/SKILL.md) | Simulates an interrupted operation, checks the state it leaves behind and verifies recovery. | Whether a retry loses data or repeats a side effect. |
| [measure-cost](skills/measure-cost/SKILL.md) | Measures latency and CPU time, then repeats the workload to track Python memory allocations. | Whether an operation stays within its budget. |
| [gate-release](skills/gate-release/SKILL.md) | Guides the agent through eight review stages, saves evidence and a resumable report. | What passed, what failed, what could not be verified and what to do next. |

## Run each example

Run these commands from the repository root. The examples share the same [shipping rule](examples/shipping.py), so you can compare their results.

| Example | Command | Expected result |
| --- | --- | --- |
| [Kill mutants](examples/kill_mutants.py) | `python examples/kill_mutants.py` | 13 mutants, 8 killed by hand-written tests, all 13 after annealing. Random search kills none of the survivors. Add `--full` for the complete report. |
| [Shrink suite](examples/shrink_suite.py) | `python examples/shrink_suite.py` | Seven tests (two hand-written, five generated) shrink to four that kill the same 13 mutants. |
| [Break invariants](examples/break_invariants.py) | `python examples/break_invariants.py` | The real rule passes. In a variant with a strict threshold, random sampling misses the bug and annealing finds exactly 5000. |
| [Inject faults](examples/inject_faults.py) | `python examples/inject_faults.py` | The first save times out. Two attempts produce exactly one saved quote. |
| [Measure cost](examples/measure_cost.py) | `python examples/measure_cost.py` | 500 timing samples, median and p95 latency, CPU time and five memory readings. Values vary by machine. |
| [Gate release](examples/gate_release.py) | `python examples/gate_release.py` | Eight stages, a verdict and paths to a Markdown report and JSON record in a new folder under the system temporary folder. Use `--out DIR` to choose another. |

To see a failed gate, deliberately set an impossible peak memory budget.

```sh
python examples/gate_release.py --peak-budget 0
```

Expect **NO-GO** and exit code 1. The default 1 MiB budget is specific to this small demonstration. Set criteria appropriate to your own workload.

## Install for a coding agent

Review the skill files before installing. The installer checks the bundled files against [checksums.json](checksums.json), upgrades copies it installed earlier and preserves local edits.

```sh
python install.py --all
python install.py --all --check
```

Choose clients with `--codex`, `--omp`, `--claude` and `--antigravity`, alone or combined, or use `--all` for all four. With no flag, `python install.py` installs for Codex. To uninstall, remove only the seven skill folders this installer created in the destinations it printed.

Earlier versions used other names: `mutation-analysis`, `property-based-testing`, `fault-injection`, `resource-profiling` and `quality-gate`. The installer reports old folders it finds; remove them after reviewing them.

Ask your agent:

> Use gate-release to test this project. Show me the mutants that survived and the input that kills each one.

For a focused review:

> Use kill-mutants on the pricing module. Hunt the survivors with simulated annealing and turn each killing input into a test.

For complete, reproducible walkthroughs of what an agent does with each skill, including a checkout module where full line coverage still lets 12 of 32 mutants survive, see [Agent workflows](docs/agent-workflows.md).

Automatic skill discovery depends on the client. The agent reads the project and chooses the appropriate commands. The helpers process local data and trusted adapters. They cannot independently discover how to build every project.

## How the search works

`kill-mutants` compiles one instrumented copy of the subject, a *mutant schema*, in which any mutant can be switched on at run time. For each input it measures an energy, lower being better:

| Energy | Meaning |
| ---: | --- |
| 100 | The mutated code never ran. The input generator may be too narrow. |
| 1 + ln(1 + d) | The code ran, but the mutated expression gave the same value. `d` is how far the operands were from the point where it would differ, for example `abs(cents - 5000)`. |
| 0.5 | The expression changed, but the output did not. |
| 0 | The output changed. The input kills the mutant. |

**Simulated annealing** starts from a random input, tries a nearby one from the adapter's `mutate(case, rng)`, always accepts a better one and sometimes a worse one, with a probability that falls as the temperature cools. **The genetic algorithm** keeps a population, selects parents by tournament, optionally crosses them over and mutates the children, keeping the two best each generation. `random` is included as a control, so you can see what the guidance adds.

Survivors get a diagnosis: `not_reached`, `not_infected` or `not_propagated`. When a full search changes a mutated expression many times and the output never moves, or never reaches a line at all, kill-mutants also prints a **possible dead code** hint with the line, for example a `max(result, 0)` clamp that can never clamp or a condition that can never be true. A survivor that resists a larger budget may be an equivalent mutant; `compiler_check.py` flags candidates whose bytecode matches the original, ignoring comments and line numbers.

## How to read a review

1. **Preflight** checks configuration, build and available static diagnostics.
2. **Baseline** establishes whether the existing tests pass.
3. **Break invariants** explores input combinations and boundaries.
4. **Inject faults** checks state and recovery under controlled failures.
5. **Kill mutants** compares defect detection before and after adding generated tests.
6. **Integration** exercises a user journey and a failure path across modules.
7. **Measure cost** measures a clean workload against agreed criteria.
8. **Regression** repeats critical checks after restoring normal conditions.

**GO** requires eight passing stages with recorded evidence. **NO-GO** means a criterion failed. **BLOCKED** means the review lacks evidence or a required prerequisite. A verdict applies only to the recorded scope. Hashes help detect changes but do not authenticate the author.

### Exit codes

Every helper prints JSON and uses the same exit codes, so an agent never mistakes a crash for a verdict.

| Code | Meaning |
| ---: | --- |
| 0 | PASS, GO or complete |
| 1 | FAIL or NO-GO: a reproducible violation |
| 2 | BLOCKED or incomplete: missing evidence, timeouts or a red baseline |
| 3 | Tool or input error: fix the command or data, then rerun |

## Development

Read the [architecture decision records](docs/mintlify/architecture-decisions.mdx) for design trade-offs and the human review process.

Run `python verify.py` to exercise installation and upgrades in a disposable profile, every helper, error handling, the six examples, the three verdicts and evidence integrity. After reviewing changes under `skills/`, regenerate hashes with `python refresh_checksums.py` and rerun verification. Keep private logs, personal paths and credentials out of examples and reports.

## License

[Apache License 2.0](LICENSE)
