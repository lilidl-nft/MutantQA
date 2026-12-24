# Harder bugs: protocol

Fixed before any model run.

1. **Candidates.** 22 real bugs from BugsInPy (21 from youtube-dl, 1 from tornado), all in pure functions. `hard_tasks.py` builds each subject from the upstream function plus every top-level name it uses. `witness.py` shows one input per bug that separates the fixed code from the buggy code. youtube-dl#25 was dropped because 60,000 random inputs found no difference.
2. **Screening.** The agent (omp with deepseek-v4.1-flash) writes tests with pytest alone, 2 runs per bug, 10 turns each. A bug is hard if at least one run misses it.
3. **Comparison.** Hard bugs only, with 3 new runs for pytest alone and 3 for MutantQA with the starter adapter, 10 turns each. Screening runs are not reused, because picking bugs that pytest missed would bias them against pytest.
4. **Grading.** A suite catches a bug when it passes on the fixed code and fails on the buggy code. The agent only sees the fixed code.
5. **Budget.** At most about USD 1.50 in total.

Known limits: the candidates come mostly from one project, the model may remember its code, and the author of the protocol had read the bug diffs. While preparing the subjects, `start_adapter.py` was improved to recognize text arguments read by regexes, so its argument inference has seen these functions.
