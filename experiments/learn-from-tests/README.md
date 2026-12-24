# Learn from the tests a project already has

Prototype, not part of any skill. `learn.py` runs a project's pytest file once, records the calls it makes to a function and uses small variations of those calls as inputs. There is no adapter to write.

```sh
python learn.py changes   subject.py --function f --tests test_subject.py --before old_subject.py
python learn.py complete  subject.py --function f --tests test_subject.py
python learn.py questions subject.py --function f --tests test_subject.py
```

- `changes` compares the code before and after an edit, and shows up to three differences, each reduced to an input close to one already tested.
- `complete` writes extra pytest tests for mutants that the existing tests miss, in a separate file. It uses `hunt.py`.
- `questions` shows the three most doubtful behaviors of the current code: errors not raised on purpose, calls that don't finish, kinds of result no test shows.

## Results without a model

Every project keeps only tests that pass on both the fixed and the buggy code, so those tests catch none of these bugs. Two random seeds; a bug counts when both seeds find it.

| | BugsInPy, 21 bugs | QuixBugs, 29 bugs | Total |
| --- | --- | --- | --- |
| `changes`: showed that behavior changed | 17 | 22 | 39 of 50 |
| `complete`: the extra tests catch the bug | 2 | 15 | 17 of 50 |
| `questions`: one of the three questions exposes the bug | 5 | 9 | 14 of 50 |

- `changes` reported nothing in 100 runs that compared the code with a rewritten copy of the same behavior.
- `complete` caught 309 of the 524 mutants that the existing tests missed, counting both seeds. Some of the rest are equivalent. It does poorly on BugsInPy because those bugs are inside regular expressions, which the mutation operators don't touch.
- QuixBugs was not used to design the heuristics. BugsInPy was, and its patches had been read.

## Results with an agent

[Protocol](protocol-changes.md): 32 refactors of single functions, 24 with a hidden bug and 8 harmless. omp with deepseek-v4.1-flash, one run per task and agent, USD 0.09 in total.

| | pytest and plain Python | the same, plus `changes` |
| --- | --- | --- |
| Real changes shown | 23 of 24 | 24 of 24 |
| Harmless refactors cleared | 7 of 8 | 6 of 8 |
| False alarms | 0 | 0 |
| Median turns | 4 | 3 |
| Median seconds | 13.7 | 11.8 |
| Cost | USD 0.043 | USD 0.048 |

**This is a tie.** On one small function, the agent compares both versions well by itself. The tasks that were not cleared ended at the turn limit without a verdict. The one change that pytest alone missed was youtube-dl#43, where the agent read both regular expressions and called them identical. Without a model, the command alone showed 19 of the 24 and raised no false alarms.

One task was repeated after the provider cut the connection; the cost of the cut attempt is included.

## Limits

- `changes` says that behavior changed, not which version is right, and the bugs here are the size of one edit to one pure function.
- It learns only from calls with plain JSON values. With a single trivial test, such as sorting an empty list, there is nothing to learn from: 4 of the 7 QuixBugs misses had exactly one usable test.
- The time limit for each call needs `signal.setitimer`, which Windows lacks.

`evaluate.py` reproduces the table: `python evaluate.py hard 2` and `python evaluate.py quix 2`, from a folder prepared as described in its docstring.
