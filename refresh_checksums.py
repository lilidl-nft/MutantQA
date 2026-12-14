"""Regenerate package checksums after reviewing local changes."""
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parent
checksums = {}
for package in sorted((root / "skills").iterdir()):
    if not (package / "SKILL.md").is_file():
        continue
    checksums[package.name] = {
        p.relative_to(package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(package.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }
(root / "checksums.json").write_bytes((json.dumps(checksums, indent=2) + "\n").encode())
