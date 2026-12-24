"""Compare `create-mutants` with mutate.py through the command line: options, --emit and errors.

    python3 parity_cli.py mutantqa
"""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "skills/create-mutants/scripts/mutate.py"
SHIPPING = str(ROOT / "examples/shipping.py")


def main():
    binary = str(Path(sys.argv[1]).resolve())
    bad = 0
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        files = {"empty.py": b"", "bom.py": b"\xef\xbb\xbfx = 1\n", "crlf.py": b"def f(a):\r\n    return a < 1\r\n",
                 "latin.py": b"x = '\xf1'\n", "syntax.py": b"def f(:\n", "wide.py": "ñ = 'é'; b = ñ == 1\n".encode(),
                 "nested.py": b"class A:\n    def g(self):\n        def h(x):\n            return x + 1\n        return h\n",
                 "elif.py": b"if a:\n    pass\nelif b > 0 and c:\n    x += 1\nelse:\n    y = -1\n"}
        for name, content in files.items():
            (folder / name).write_bytes(content)
        cases = [[str(folder / name), "--operators", "all"] for name in files]
        cases += [[SHIPPING], [SHIPPING, "--operators", "core"], [SHIPPING, "--operators", "ror, lor"],
                  [SHIPPING, "--operators", "XYZ"], [SHIPPING, "--operators", ""], [SHIPPING, "--function", "nope"],
                  [SHIPPING, "--function", "shipping_cost"], [SHIPPING, "--function", "shipping"],
                  [str(folder / "nested.py"), "--function", "A.g"], [str(folder / "nested.py"), "--function", "A"],
                  [str(folder / "nested.py"), "--function=A.g.h"], [str(folder / "missing.py")], [], ["--wrong", "1"],
                  [SHIPPING, "--emit", "OUT"], [SHIPPING, "--emit", str(folder)]]
        cases += [[str(p)] + extra for p in sorted(ROOT.glob("skills/*/scripts/m*.py")) for extra in ([], ["--operators", "all"])]
        for case in cases:
            results, trees = [], []
            for command in ([sys.executable, str(PYTHON)], [binary, "create-mutants"]):
                out = folder / "out"
                args = [str(out) if a == "OUT" else a for a in case]
                r = subprocess.run(command + args, capture_output=True)
                results.append((r.returncode, r.stdout if r.returncode != 3 else b""))
                trees.append({p.name: p.read_bytes() for p in out.iterdir()} if out.exists() else {})
                if out.exists():
                    out.rename(folder / f"out-{len(list(folder.glob('out-*')))}")
            same = results[0] == results[1] and trees[0] == trees[1]
            bad += not same
            print("same   " if same else "DIFFERS", results[0][0], results[1][0], f"{len(trees[0])} emitted",
                  " ".join(Path(c).name if "/" in c else c for c in case))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
