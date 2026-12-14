---
name: mutation-analysis
description: "Measure test effectiveness by analyzing surviving mutants, kill matrices, subsumption, compiler equivalence candidates and diverse mutant selection."
---

# Mutation Analysis

**Objective:** Identify changes to observable behavior that the test suite fails to detect. Recommend the smallest regression test that distinguishes each survivor from the original.

1. Record the revision, runtime, operators, scope and stable test IDs. Require a green baseline. Work on disposable copies. Use a project-specific mutation runner or explicit, single-change variants. Never edit the live target to execute a mutant.
2. Compile each variant and run the same full set of tests in isolation, without early exit. Record the IDs of failing tests. Classify syntax errors, timeouts, infrastructure failures and unchanged edits separately. A nonzero process exit alone cannot establish a kill.
3. For each survivor try a new input, such as an exact boundary, reordered keys or conflicting rules. The optional Python filter compares compilation results under identical options. A match is only a candidate for equivalence. Preserve any counterexample and rerun the original and expanded suites on the same variants.
4. Supply results to the analyzer. Example input:

    {"baseline_ok":true,"tests":["a","b"],"rows":{"m1":{"status":"killed","kills":["a"]},"m2":{"status":"survived","kills":[]}}}

    python <skill>/scripts/matrix.py results.json --budget 2
    python <skill>/scripts/compiler_check.py original.py mutant.py

5. Group identical nonempty kill sets. A strictly subsumes B when the set of tests killing A is a proper subset of those killing B. Give minimal groups priority, then maximize minimum Jaccard distance between sets. Report survivors separately. This ranking is retrospective and depends on the suite. Equal test outcomes do not establish semantic equivalence.
6. Report kills divided by kills plus survivors, raw counts, exclusions and reasons. Rows marked equivalent or duplicate require a nonempty evidence string. Invalid, incomplete or unclassified runs block a favorable decision. Never present a targeted sample as proof of full coverage.

## Output

Use the absolute skill directory for `<skill>`. Record the scope, revision, exact command, runtime, observed metrics and limitations. When part of a gate, return the stage name `mutation-analysis`, status, criterion, command, evidence path and metrics. Use PASS for demonstrated acceptance, FAIL for a reproducible violation and BLOCKED for insufficient evidence. Keep private data out of reports.
