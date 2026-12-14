---
name: property-based-testing
description: "Use for property-based testing, invariants, generated boundary cases, metamorphic checks and shrinking counterexamples."
---

# Property-Based Testing

**Objective:** Find input combinations that violate a rule even when hand-picked examples pass.

1. Read the contract and run a healthy baseline. Define a falsifiable property independently of the implementation. Examples include lossless round trips, idempotent normalization and monotonic fees.
2. Generate valid cases by construction. Break one constraint at a time for invalid cases. Cover boundaries, empty inputs, duplicates, Unicode and sequences where relevant. Distinguish deterministic properties from claims that require statistical testing.
3. Prefer native frameworks such as Hypothesis, fast-check or proptest. For a dependency-free Python check, create a trusted adapter exposing generate(rng) and check(case) returning a Boolean. Optionally define shrink(case) yielding simpler candidates.

    python <skill>/scripts/properties.py adapter.py --seed 42 --cases 200

4. Record requested, executed, distinct and discarded cases where available. Reproduce failures with the seed and preserve a small regression. The helper uses JSON-compatible deterministic cases and bounded reduction. It cannot guarantee a global minimum. Do not include sensitive samples.

## Output

Use the absolute skill directory for `<skill>`. Record the scope, revision, exact command, runtime, observed metrics and limitations. When part of a gate, return the stage name `property-based-testing`, status, criterion, command, evidence path and metrics. Use PASS for demonstrated acceptance, FAIL for a reproducible violation and BLOCKED for insufficient evidence. Keep private data out of reports.
