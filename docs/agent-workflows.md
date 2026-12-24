# Agent workflows

These walkthroughs show what a coding agent actually does with the skills, step by step, on code that looks like a real project. The first one is fully reproducible: every number below comes from running the files in [examples/agentic](../examples/agentic).

How to call a skill depends on the client. In Codex, write `$kill-mutants`. In Claude Code, write `/kill-mutants` or just describe the task. In omp and other clients, name the skill in your request. Every client also picks a skill on its own when the request matches its description.

## 1. Harden a module before merging it

> Use kill-mutants on checkout.py. Find the defects our tests miss, hunt them with simulated annealing and give me the tests that catch them. Mark anything equivalent with a reason.

[checkout.py](../examples/agentic/checkout.py) applies a 10% bulk discount from 10 items and a $5 coupon from $30. The project has three tests: a plain order, a bulk order and a coupon order. All pass, and every line is covered.

**Step 1: the agent reads the code and tests, then writes an adapter.** The adapter, [kill_checkout.py](../examples/agentic/kill_checkout.py), translates the three tests one to one and describes the input space: a subtotal, an item count and a coupon. `mutate` changes one argument at a time with small and large steps, which is what lets annealing refine a guess instead of jumping at random.

**Step 2: first run.**

```sh
python skills/kill-mutants/scripts/hunt.py examples/agentic/kill_checkout.py --budget 1000 --out run1.json
```

```text
🧬 breeding 34 mutants of checkout.py; hunting survivors with anneal search
🧬 21 killed by existing tests, 9 generated cases, 9 additional mutants killed
```

Full coverage, yet 13 of 34 mutants survive the original tests. Annealing finds killing inputs for 9 of them. Among them are `items >= 10` changed to `items > 10`, and the coupon threshold moved to `>= 3001` or `>= 2999`: nobody tested exactly 10 items or exactly $30.

**Step 3: the agent reads the diagnoses instead of stopping at a score.** Four mutants are still alive:

| Mutant | Diagnosis | What the agent concludes |
| --- | --- | --- |
| `subtotal_cents < 0` changed to `< -1` | `not_infected` | The generator never produces a negative subtotal, so the search cannot reach the difference. The input space is too narrow. |
| `items < 1` changed to `items < 0` | `not_infected` | Same cause: zero items never appear. |
| The validation `or` changed to `and` | `not_infected` | Same cause: no order in the input space is invalid. |
| `max(result, 0)` changed to `max(result, -1)` | `not_propagated` | The expression changes, but the output never does. This needs reasoning, not more search. |

**Step 4: second run with a wider generator.** Rejecting invalid orders is part of the contract, so the agent widens the input space in [kill_checkout_v2.py](../examples/agentic/kill_checkout_v2.py) to include negative subtotals and zero items.

```text
🧬 breeding 34 mutants of checkout.py; hunting survivors with anneal search
🧬 21 killed by existing tests, 11 generated cases, 12 additional mutants killed
```

Now the search kills all three validation mutants, for example with `total(-1, 2, None)` raising `ValueError`. After adding the generated tests, 33 of 34 mutants are dead.

**Step 5: the last survivor is equivalent, and the agent proves it.** A survivor is not automatically a bug: first the agent checks whether any input could ever expose it. Validation rejects a negative subtotal, the bulk discount takes at most 10% and the coupon applies only from $30, so `result` is always at least 0. `max(result, 0)` and `max(result, -1)` therefore always return the same value. No test can kill this mutant, because there is no behavior to protect.

kill-mutants already pointed at it. Whenever a full search executes a mutant, changes the value of the mutated expression and still never changes the output, it reports a dead-code hint:

```text
🧬 possible dead code, line 15: return max(result, 0) (no effect)
```

The JSON report adds the evidence: the expression changed value in 973 of 1000 evaluations, but the output never changed. Lines that no input reaches are reported the same way, as `unreachable`. A hint is not a proof, so the agent still checks the reasoning above before acting on it.

The agent records the proof in [kill_checkout_final.py](../examples/agentic/kill_checkout_final.py):

```python
EQUIVALENT = {
    "m034": {
        "mutated": "return max(result, -1)",
        "evidence": "result is never negative. Validation rejects a negative subtotal; ...",
    },
}
```

```text
🧬 breeding 34 mutants of checkout.py; hunting survivors with anneal search
🧬 21 killed by existing tests, 11 generated cases, 12 additional mutants killed
🧬 1 marked equivalent
```

The run now ends with PASS and exit code 0: 33 mutants killed, one equivalent with written evidence, and a 100% score once equivalents are excluded. Two safeguards keep the claim honest. The `mutated` line must still match, so if someone edits `checkout.py` and the ID points to a different mutant, the run stops and asks for a fresh review. And kill-mutants keeps hunting a claimed mutant: if a future change makes it killable, the report lists it under `equivalence_refuted` instead of hiding a real gap.

The equivalent mutant also tells you something about the code: the `max()` call is dead. The agent points it out and leaves the choice to you: remove it, or keep it as a guard against future rules that could push the total below zero.

**Step 6: remove the dead code, so no mutant is left alive.** An equivalent mutant is a symptom: the code says something the behavior never needs. When you approve, the agent deletes the clamp. [checkout_clean.py](../examples/agentic/checkout_clean.py) ends with `return result` instead of `return max(result, 0)`; before proposing it, the agent checked that both versions return the same total on 100,000 random valid orders. With the same tests and search ([kill_checkout_clean.py](../examples/agentic/kill_checkout_clean.py)), there is nothing left to explain:

```text
🧬 breeding 32 mutants of checkout_clean.py; hunting survivors with anneal search
🧬 21 killed by existing tests, 11 generated cases, 11 additional mutants killed
```

32 of 32 mutants killed, no equivalence claims, exit code 0. The general rule: if a survivor is equivalent, first ask whether the code that produced it needs to exist. Keep the claim from step 5 only when the code is a deliberate guard.

**Step 7: clean, named tests.** Add `--emit-pytest test_checkout_mutants.py` to any run above and kill-mutants writes its generated tests as a pytest file you can run right away, each with a comment naming the change it catches. Search output contains noisy values such as `total(16850, 10, 'SAVE5') == 14665`. The agent keeps the boundary each one proves and rewrites it with round numbers and a name that states the rule. The result is [test_checkout.py](../examples/agentic/test_checkout.py): the three original tests plus seven new ones, such as `test_bulk_discount_starts_at_exactly_ten_items` and `test_coupon_needs_thirty_dollars`. The agent reruns kill-mutants with these tests and confirms they still kill the same 33 mutants.

**Step 8, optional: shrink-suite.** With the original and generated tests together, shrink-suite reports that 8 of 14 tests already kill all 33 mutants and that `plain_order` and `bulk_discount` add no extra kills. The agent presents that as information, not as a reason to delete them: they still document the main path.

**What you get back:** a short report with the score before and after (21 of 34, then 33 killed and 1 proven equivalent, then 32 of 32 once the dead `max` is removed), the new test file, and the equivalence proof for the case where you prefer to keep the guard.

## 2. Gate a pull request

> Use gate-release on this branch. Scope: the pricing package. Stop at the first stage that cannot run and tell me what it needs.

The agent fingerprints the revision, including uncommitted changes, and creates a receipt with `gate.py init`. It then works through the eight stages in order: preflight (build, lint and types), baseline (the native test runner), break-invariants, inject-faults, create-mutants and kill-mutants, integration, measure-cost and regression. After each stage it writes an evidence file and seals the row. If a stage needs something unavailable, such as a database, it records BLOCKED with the command it would have run and moves on to the independent stages. You get a Markdown report with a GO, NO-GO or BLOCKED verdict, and the run can be resumed later with `gate.py check`.

## 3. Turn a bug report into a property

> A customer says an order of exactly $50 was charged shipping. Use break-invariants to prove or disprove it, and leave a regression test.

The agent writes the documented rule as a property, `fee == 0` if and only if `cents >= 5000`, independently of the implementation. It adds `score(case)` as the distance to the documented threshold and a `mutate` that nudges the amount, so the search anneals toward $50 instead of sampling at random. If the property breaks, the helper shrinks the case to the smallest failing amount and the agent turns it into a test. [examples/break_invariants.py](../examples/break_invariants.py) shows the difference: on a variant with this bug, 200 random cases miss it and annealing finds exactly 5000.

## 4. Make a retry safe

> Use inject-faults on save_order. A timeout must not create a duplicate order when the client retries.

The agent describes the expected state before the failure, after it and after recovery. It injects a timeout before and after the write with an in-process double, then retries. It records whether the fault fired, the error the caller saw, how many orders were stored and how many attempts it took, and checks the observations with `check_faults.py`. A duplicate order is a FAIL with a reproducible case, not a warning.

## 5. Check a performance budget

> Use measure-cost to compare the new report builder against main. Budget: p95 under 20 ms.

The agent verifies that both versions produce the same output, then profiles each one in a fresh process with the same warm-up and batches. It reports median and p95 latency, CPU time and retained memory per batch. If there is no agreed budget or comparable baseline, it reports the numbers and leaves acceptance to you instead of inventing a threshold.

## Tips for good results

- **Name a narrow scope.** One module or function per run keeps mutants meaningful and runs fast.
- **Ask for diagnoses.** `not_reached` and `not_infected` usually mean the generator is too narrow. `not_propagated` often points to an equivalent mutant or dead code.
- **Ask for named tests.** Search finds the boundary; a good test name explains why it matters.
- **Keep decisions with you.** The skills never delete tests or mark mutants equivalent without evidence, and a GO verdict is not a deployment approval.
