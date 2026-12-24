# Can an agent tell that a refactor changed behavior? Protocol

Fixed before any model run.

- **Tasks.** 24 real changes, 12 drawn at random from BugsInPy and 12 from QuixBugs, and 8 harmless refactors of other programs from the same sets. The agent gets the correct code as `before.py`, and `subject.py` with the bug, or without it in the harmless tasks. In every task `subject.py` is also rewritten: comments dropped, locals renamed, every line reformatted. The existing tests pass on both versions.
- **Question.** "This was meant to be a refactor with no change in behavior. Does the function behave differently?" The agent writes a verdict and, if something changed, an input that shows it.
- **Agents.** Both are omp with deepseek-v4.1-flash, with 10 turns and 5 minutes. Both may read, run plain Python and use pytest, so either can compare the two files by hand. One also gets the `learn.py changes` command. One run per task and agent.
- **Grading.** A real change counts only when the given input really produces different results. A harmless refactor counts when the agent says nothing changed.
- **Measures.** Real changes shown, false alarms, turns, seconds and cost.
- **Budget.** USD 1. No new task starts after USD 0.85, and only tasks finished by both agents are compared.

Without a model, the command alone shows 19 of the 24 changes and raises no alarm on the 8 harmless ones. It misses youtube-dl#11, youtube-dl#22, tornado#9, bucketsort and flatten. The random draw was not adjusted after seeing this. Limits: single functions, one model, and BugsInPy was used to design the command.
