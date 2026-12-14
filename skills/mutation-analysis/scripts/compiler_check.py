"""Compare trusted local Python sources without executing them."""
import json, marshal, sys, tokenize

def read(path):
    with tokenize.open(path) as f:
        return f.read()

def compiled(text):
    return marshal.dumps(compile(text, "subject.py", "exec", dont_inherit=True, optimize=0))

source, candidate = map(read, sys.argv[1:3])
original = compiled(source)
try:
    code = compiled(candidate)
    status = "noop" if source == candidate else "compiler_identical" if original == code else "needs_tests"
except SyntaxError:
    status = "invalid"
print(json.dumps(dict(status=status, python=sys.version.split()[0])))
sys.exit(2 if status == "invalid" else 0)
