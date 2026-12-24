# Harder bugs: results

[Protocol](protocol.md) · agent: omp with deepseek-v4.1-flash, 10 turns · model cost: USD 0.93

**MutantQA with the starter adapter lost to pytest alone.** The drafted adapter did not make the workflow fit in 10 turns.

## Screening, pytest alone

39 of 44 runs caught the bug, over 22 bugs. Four bugs had at least one miss: youtube-dl#1, #10, #13 and #26. For #1 and #10 the miss was a run that hit the 300-second limit, not a finished suite that overlooked the bug.

## Comparison on those four bugs, new runs

| | pytest alone | MutantQA with starter adapter |
| --- | --- | --- |
| Bug caught | 8 of 12 | 2 of 12 |
| Suite written | 11 of 12 | 3 of 12 |
| Median turns | 5 | 10 |
| Hit the turn limit | 0 | 12 |

- 9 MutantQA runs ended without `test_subject.py`. In 7 of them `test_generated.py` already held tests that never reached the graded file. The two catches came from tests the agent wrote itself.
- Turns went to rereading the draft, rewriting it, reading `hunt.py`, and analyzing the report before writing any test.
- Part of this comes from the benchmark prompt, which asked for the suite in the last step and sent error output to `/dev/null`.
- Neither arm caught #26.

Four bugs are too few for a firm conclusion about detection. The turn problem appeared in all 12 runs.

## Probe without a model: comparing two versions

`probe_diff.py` runs the code before and after a change on up to 3,000 generated inputs and stops at the first different behavior. 22 bugs, 3 random seeds each:

| Inputs | Runs that found a difference | Bugs found at least once |
| --- | --- | --- |
| Unedited drafted adapter | 24 of 66 | 9 of 22 |
| Small variations of the calls in the project's own tests, taken before the fix | 47 of 66 | 17 of 22 |

All 132 searches took 14 seconds together. This is a different task from the comparison above: the probe has both versions, while the agents only saw the fixed one. It reports that behavior changed, not which version is right, and many of the inputs it finds are odd. The author had read the patches before writing the probe.
