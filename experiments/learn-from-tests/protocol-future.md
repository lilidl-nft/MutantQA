# Do tests strengthened with MutantQA catch more future bugs? Protocol

Fixed before any model run. All agents are omp with deepseek-v4.1-flash, 10 turns and 5 minutes.

1. **Programs.** 16 real functions: the 12 distinct ones among the harder BugsInPy subjects, plus httpie#5, thefuck#9, thefuck#10 and tqdm#9 from the first benchmark.
2. **Future bugs.** A separate agent proposes 14 realistic, subtle bugs for each program. It never sees any test. A bug is kept when its edit applies cleanly and its input really changes the result. The historical bug is added. The bugs are written before the tests, and the agents that write tests never see them.
3. **First suite.** An agent writes pytest tests for the correct code.
4. **Strengthening.** Two agents start from that same suite with the same request and the same limits: catch more future bugs. One has pytest and Python. The other also starts with `learn.py complete`, which writes tests for the small changes the suite misses and lists the ones still missed. A fourth suite is the first one plus that command's output, with no second agent.
5. **Grading.** A bug is caught when a test that passes on the correct code fails on the buggy code.
6. **Main comparison.** Share of bugs caught per program, MutantQA minus pytest, both strengthened, with a 95% bootstrap interval over programs. It counts as an advantage only if the interval is above zero. Secondary: the command alone against the first suite and against the pytest agent; also turns, cost and size of the suites.
7. **Budget.** USD 1. No new program starts after USD 0.85. Two rounds if the money allows.

`complete` was extended before the runs: it now also mutates the functions that the target uses, and makes small slips in regular expressions, which earlier results showed were missing.

Limits: the same model writes the bugs and the tests, so both may share blind spots. The programs are single functions, the model may remember them, and many were used to develop the tool.
