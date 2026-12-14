"""Run the installed helper code directly from the checkout."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent / "skills"


def invoke(skill, script, *args, allowed=(0,)):
    path = SKILLS / skill / "scripts" / script
    proc = subprocess.run([sys.executable, str(path), *map(str, args)],
                          capture_output=True, text=True, timeout=30)
    if proc.returncode not in allowed:
        raise RuntimeError(proc.stderr or proc.stdout)
    return json.loads(proc.stdout)


def evaluate(skill, script, data, *args):
    with tempfile.TemporaryDirectory() as temp:
        file = Path(temp) / "input.json"
        file.write_text(json.dumps(data), encoding="utf8")
        return invoke(skill, script, file, *args)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)
