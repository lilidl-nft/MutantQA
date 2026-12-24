# MutantQA in Blood

An experiment: the parts of MutantQA that never execute Python, rewritten in [Blood](https://github.com/anomalyco/blood) 0.0.22, to see whether they work better. Nothing in `skills/` depends on this folder. The experiment also found three slow steps and a bug in the Python scripts, now fixed in `skills/`.

## Result

Blood makes three commands start in about 3 ms instead of 45 to 70 ms and scale well, with the same reports. It does not help the step where MutantQA spends its time, the hunt, because that step runs the project's Python code. Most of the large differences below came from slow steps in the Python scripts, and fixing those in Python removed most of the time.

Median wall time in milliseconds, startup included (the slowest Python cases ran once; `hunt.py` varied from 10 to 15 seconds between runs), Python 3.13 on a 4-core Linux x86-64 container. "Before" is commit `fa64ea6`; "after" has the fixes.

| Work | Python before | Python after | Blood |
| --- | ---: | ---: | ---: |
| `create-mutants`, `shipping.py` (14 mutants) | 76.0 | 70.5 | 2.7 |
| `create-mutants`, `minimize.py` | 510 | 98.0 | 3.6 |
| `create-mutants`, `mutate.py` | 2,899 | 158 | 6.1 |
| `create-mutants`, `hunt.py` (1,140 lines) | 12,358 | 250 | 12.1 |
| `matrix`, 20 tests x 50 mutants | 52.1 | | 2.7 |
| `matrix`, 200 x 1,000 | 334 | | 12.6 |
| `shrink-suite`, 20 x 50 | 78.1 | 68.8 | 3.9 |
| `shrink-suite`, 200 x 1,000, 2 generations | 1,403 | 271 | 14.8 |
| `kill-mutants` hunt on `shipping.py`, 1 job | 1,223 | 387 | not ported |
| `kill-mutants` hunt on `shipping.py`, 4 jobs | 970 | 898 | not ported |

The slow steps were:

1. `mutate.py` compiled the whole file once per mutant. It now parses only the statement around the mutant.
2. `hunt.py` replaced each worker after its first mutant, because `random.Random("text")` imported `_sha2` late and the worker then looked modified. It now does that import before the snapshot, so workers persist as ADR-011 intends.
3. `minimize.py` joined sets of names. It now uses integers as bit sets.

The comparison also found a bug in `mutate.py`. It split lines with `splitlines()`, which breaks at form feeds and U+2028, where Python's parser does not. In such files it placed mutants wrongly or lost them without a message:

```python
s = "a"
y = "<U+2028 here>"
def f(a, b):
    return a < b   # mutate.py --operators all: 0 mutants before, 2 now
```

## What was ported

| Part | State |
| --- | --- |
| `create-mutants` (`mutate.py`): all nine operators, `--function`, `--operators`, `--emit` | ported, with a Python lexer and parser |
| `kill-mutants`: `matrix.py` | ported |
| `shrink-suite`: `minimize.py` | ported, with CPython's random generator so a seed gives the same answer |
| The switchable-mutant runtime in `mutate.py`, `hunt.py`, `compiler_check.py`, `properties.py`, `check_faults.py`, `profile_operation.py` | not ported: they import adapters or need CPython's compiler |
| `gate.py` | not ported: possible, but only startup time to gain |

A Blood parent process could still start Python workers for the hunt. It would save at most the parent's own startup, about 85 ms per run, and would add a protocol between two languages.

## How the outputs were compared

- `parity.py` builds every mutant of every file in Python's library folder with both versions and compares each field.
- `parity_cli.py` compares `create-mutants` byte for byte: options, emitted files, encodings and exit codes.
- `parity_matrix.py` compares `matrix` and `shrink-suite` byte for byte on random matrices and seeds, valid and broken.

Results with this version of the code and CPython 3.13:

- `parity.py`: 5,369 of 5,369 files the same, 1,139,604 mutants. Whether a mutant compiles was checked against CPython for up to three mutants per file. None of these files has a form feed, so they don't show the `splitlines()` bug; `verify.py` covers it.
- The new `valid` check in `mutate.py` agreed with compiling the whole file for all 27,097 mutants of 381 files.
- `parity_cli.py`: 30 of 30 cases the same.
- `parity_matrix.py`: 5,398 of 5,398 runs the same.
- 1,500 damaged files: Blood accepted one that Python refuses (an f-string field with `=` in the wrong place). It crashed on three made of 50,000 to 100,000 chained operators, which Python refuses too.

Error reports have the same status and exit code. Their wording differs.

## Costs

- Blood is at 0.0.22 and early. It has no formatter yet, and its Windows support is marked experimental.
- MutantQA installs with the Python standard library alone. This version needs a compiled binary (about 600 KB) per platform, or Blood and Clang on each machine.
- The port is about 3,000 lines for about 900 lines of Python, mostly because Python's `ast` module had to be rebuilt. That parser must follow each new Python version. The Python scripts get this for free.
- The parser accepts some programs that Python's compiler refuses, such as `return` outside a function. Extremely long chains, such as 50,000 `+` in one expression, overflow its stack. Python refuses those too.

## Verdict

Keep the Python scripts. The fixes removed most of the time without a new toolchain, and the one-job hunt gained more from one line of Python than from anything here. Blood would be worth another look if MutantQA had to call `create-mutants` or `matrix` very often, for example on each keystroke in an editor, or on code in a language other than Python.

Moving a skill to Blood would conflict with ADR-001 (standard library core, Proposed), so it needs a human decision first.

## Try it

```bash
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh --version 0.0.22
```

```bash
cd experiments/blood && blood build && blood test
```

```bash
./mutantqa create-mutants ../../examples/shipping.py
```

```bash
python3 bench.py mutantqa
```

```bash
python3 parity_cli.py mutantqa && python3 parity_matrix.py mutantqa && python3 parity.py mutantqa "$(python3 -c 'import os; print(os.path.dirname(os.__file__))')"
```
