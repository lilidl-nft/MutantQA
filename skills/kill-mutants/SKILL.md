---
name: kill-mutants
description: "Use for mutation testing: run tests against mutants, find survivors, search for killing inputs with simulated annealing or a genetic algorithm, and analyze kill matrices, subsumption and equivalence."
---

# Kill Mutants

**Objective:** Find defects the test suite misses and turn each one into the smallest regression test that catches it.

1. Record the revision, runtime, scope and stable test IDs. Require a green baseline. Work on disposable copies or the mutant schema; never edit the live target to execute a mutant.
2. For a pure Python function or static/class method (`FUNCTION = "total"` or `"Cart.total"`), start from a drafted adapter instead of writing one:

    python <skill>/scripts/start_adapter.py pricing.py --function total --out adapter.py

   It parses the source without running it, infers each argument's kind, and seeds the inputs with the constants the function uses and their neighbors. The JSON holds the whole adapter in `source`, so there is no need to open the file or read the helper scripts. Follow each `review` note: make `generate` respect the function's contract, relate arguments that depend on each other, and add the project's tests to `TESTS`. An adapter is trusted code that names the subject and function, maps test IDs to callables that receive the function, and creates and perturbs inputs:

    SUBJECT = "pricing.py"; FUNCTION = "total"
    TESTS = {"empty_cart": lambda total: total([]) == 0}
    def generate(rng): return [[rng.randrange(1, 500) for _ in range(rng.randrange(4))]]   # one item per argument
    def mutate(case, rng): ...   # a nearby input: small and large local steps

   Then run the command in `next`, or choose the options yourself:

    python <skill>/scripts/hunt.py adapter.py --search anneal --budget 500 --out kill-report.json --emit-pytest test_pricing_mutants.py

   For an instance method or a function that takes objects, write a small wrapper that builds them from plain values, and draft the adapter for the wrapper. `hunt.py --function` can still mutate the original function. The helper needs the sibling create-mutants skill. Mutants run in a bounded worker pool with timeout kill/respawn and dirty-state recycling (`--isolate-process` forces one process per mutant for stateful code). Survivors are hunted with simulated annealing (`anneal`), a genetic algorithm (`genetic`, often stronger on isolated single-witness boundaries when `mutate` makes local steps) or `random` as a control; local input caching avoids redundant work (`--no-cache` disables it). Each survivor is hunted independently, which finds more real defects; `--witness-sharing` reuses witnesses for a smaller, less diverse suite, and shrink-suite is the auditable way to reduce tests. Optional flags enable extra mutation operators (`--operators all`) or bounded additive retention from unsuccessful searches (`--supplemental novel|random`, reported separately under `supplemental_tests`). The energy follows reach, infection and propagation: it falls as inputs approach the point where the mutated expression changes the result. Every killing input becomes a generated test. The helper replays the serialized cases on the original before computing `after`. A failed replay blocks the result. `found_by_search` counts targeted kills. Count new kills by comparing the two matrices, since a single case can kill several mutants.
3. Read each survivor's `diagnosis`: `not_reached` means no input executed the code, so the generator is too narrow; `not_infected` means the search never made the mutated expression differ; `not_propagated` means it differed but the output hid it. A survivor that resists a larger budget may be equivalent. Compare it with the original:

    python <skill>/scripts/compiler_check.py original.py mutant.py

   A `compiler_identical` match ignores line numbers and comments and is only a candidate for equivalence. When you can prove that no input distinguishes a survivor, record it in the adapter so the proof travels with the code:

    EQUIVALENT = {"m034": {"mutated": "return max(result, -1)", "evidence": "result is never negative because ..."}}

   Check `dead_code_hints` first. `no_effect` means the search changed the mutated expression without ever changing the output, often a redundant clamp or a condition whose outcome is fixed; `unreachable` means no input reached the line. Verify a hint by reasoning about the code, then offer the user the choice to remove the dead code, which removes the equivalent mutant too, or to keep it as a deliberate guard and record the claim.

   IDs depend on the operator set. Adapters written before `MCR` and `LOR` became defaults can keep their IDs with `--operators core`; otherwise review each claim and update its ID. The run stops if the mutated line no longer matches, and a claimed mutant is still hunted: a kill lists it under `equivalence_refuted`. In a hand-made matrix, mark a row `equivalent` or `duplicate` only with a written reason in `evidence`. Point out dead code that an equivalent mutant reveals, and leave the decision to the user.
4. For other languages, run a native mutation tool or the emitted mutants from create-mutants. Run the full suite per mutant without early exit, record the failing test IDs, and classify syntax errors, timeouts and infrastructure failures separately. Then analyze the matrix:

    {"baseline_ok":true,"tests":["a","b"],"rows":{"m1":{"status":"killed","kills":["a"]},"m2":{"status":"survived","kills":[]}}}

    python <skill>/scripts/matrix.py results.json --budget 2

   It groups identical kill sets, reports strict subsumption (A subsumes B when the tests killing A are a proper subset of those killing B), and selects diverse representatives by Jaccard distance.
5. For pytest projects, `--emit-pytest FILE` writes the generated tests as a runnable module; no JSON parsing is needed. Run it, then rename each test after the rule it protects and move the ones you edit to another file, because a rerun replaces the generated one. It never overwrites a file it did not generate, and `pytest_file` in the report is null when there was nothing to write. For other frameworks, translate each `suggested_test`. Check that the expected value matches the documented behavior, not just the current code: a search can also reveal a bug in the original. Report kills divided by kills plus survivors, raw counts, exclusions and reasons. Never present a targeted sample as proof of full coverage.

## Output

Use the absolute skill directory for `<skill>`. Record the scope, revision, exact command, runtime, observed metrics and limitations. When part of a gate, return the stage name `kill-mutants`, status, criterion, command, evidence path and metrics. Use PASS for demonstrated acceptance, FAIL for a reproducible violation and BLOCKED for insufficient evidence. Helpers exit 0 for PASS, 1 for FAIL, 2 for BLOCKED or incomplete and 3 for a tool or input error; read the JSON on stdout, never the exit code alone. Keep private data out of reports.
