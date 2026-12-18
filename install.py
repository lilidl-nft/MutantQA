"""Install the MutantQA skills for this user. Never replace local edits.

Each installed folder gets a .mutantqa.json manifest with the checksums it was installed
with. A later run upgrades a folder only while its files still match that manifest, so an
older official copy is replaced and a copy you edited is preserved. Folders are copied to
a temporary sibling first and renamed into place, so an interrupted run leaves no half copy.
"""
import argparse, hashlib, json, os, shutil, sys, tempfile
from pathlib import Path

NAMES = ("create-mutants", "kill-mutants", "shrink-suite", "break-invariants", "inject-faults",
         "measure-cost", "gate-release")
LEGACY = {"mutation-analysis": "kill-mutants", "property-based-testing": "break-invariants",
          "fault-injection": "inject-faults", "resource-profiling": "measure-cost", "quality-gate": "gate-release"}
MANIFEST = ".mutantqa.json"
TEMP = ".mutantqa-tmp-"

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--home", type=Path, help="Alternate profile for an isolated installation")
p.add_argument("--codex", action="store_true", help="Install for Codex (the default when no client is named)")
p.add_argument("--omp", action="store_true", help="Install for omp")
p.add_argument("--claude", action="store_true", help="Install for Claude Code")
p.add_argument("--antigravity", action="store_true", help="Install for Antigravity App and CLI")
p.add_argument("--all", action="store_true", help="Install for Codex, omp, Claude Code and Antigravity")
p.add_argument("--check", action="store_true", help="Verify installed files without copying")
args = p.parse_args()
src = Path(__file__).resolve().parent / "skills"
home = (args.home or Path.home()).resolve()
named = args.codex or args.omp or args.claude or args.antigravity
targets = []
if args.codex or args.all or not named:
    targets.append(home / ".agents" / "skills")
if args.omp or args.all:
    targets.append(home / ".omp" / "agent" / "skills")
if args.claude or args.all:
    config = os.getenv("CLAUDE_CONFIG_DIR") if args.home is None else None
    targets.append((Path(config).expanduser() if config else home / ".claude") / "skills")
if args.antigravity or args.all:
    targets.append(home / ".gemini" / "config" / "skills")
targets = list(dict.fromkeys(targets))


def mark(stream=sys.stdout):
    """The DNA symbol, or a plain fallback on consoles that cannot print it (for example cp1252)."""
    try:
        "\U0001F9EC".encode(stream.encoding or "ascii")
        return "\U0001F9EC"
    except (LookupError, UnicodeEncodeError):
        return "[DNA]"


DNA = mark()
print(f"{DNA} MutantQA {'checking' if args.check else 'installing'} {len(NAMES)} skills in {len(targets)} destination(s)")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def files(folder):
    return {p.relative_to(folder).as_posix(): digest(p) for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc" and p.name != MANIFEST}


def manifest(folder):
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf8"))
        return data["files"] if isinstance(data, dict) and isinstance(data.get("files"), dict) else None
    except (OSError, ValueError, KeyError):
        return None


def place(package, dest, expected):
    """Copy into a temporary sibling, then swap it into place."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=TEMP, dir=dest.parent))
    try:
        copy = staging / dest.name
        shutil.copytree(package, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (copy / MANIFEST).write_text(json.dumps(dict(files=expected), indent=2) + "\n", encoding="utf8")
        if files(copy) != expected:
            raise OSError("copied files do not match checksums.json")
        old = None
        if dest.exists():
            old = staging / (dest.name + ".old")
            dest.rename(old)
        try:
            copy.rename(dest)
        except OSError:
            if old is not None:
                try:
                    old.rename(dest)
                except OSError as exc:
                    raise OSError(f"upgrade interrupted, recover the previous copy at {old}") from exc
            raise
    finally:
        # Preserve the backup even if rollback or the process was interrupted.
        if not (staging / (dest.name + ".old")).exists():
            shutil.rmtree(staging, ignore_errors=True)


expected = json.loads((src.parent / "checksums.json").read_text(encoding="utf8"))
for name in NAMES:
    if name not in expected or "SKILL.md" not in expected[name] or files(src / name) != expected[name]:
        sys.exit("Source integrity check failed: " + name)

conflicts, failed, notes = [], set(), []
for target in targets:
    if target.is_dir():
        if not args.check:
            for leftover in target.glob(TEMP + "*"):
                try:
                    leftover.rmdir()  # Never recursively delete another install's files.
                except OSError:
                    pass
        for old, new in LEGACY.items():
            if (target / old).is_dir():
                notes.append(f"Renamed skill: {target / old} is now {new}. Remove the old folder after reviewing it.")
    for name in NAMES:
        dest = target / name
        want = expected[name]
        if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
            conflicts.append(dest)
            continue
        if dest.is_dir():
            have = files(dest)
            if have == want:
                continue
            if args.check or manifest(dest) != have:
                conflicts.append(dest)  # edited locally, or not installed by this tool
                continue
        elif args.check:
            sys.exit("Missing: " + str(dest))
        if target in failed:
            continue
        try:
            place(src / name, dest, want)
        except OSError as exc:
            failed.add(target)
            print("Installation failed:", target, exc, file=sys.stderr)

for dest in conflicts:
    print("Different local skill preserved:", dest, file=sys.stderr)
for note in dict.fromkeys(notes):
    print(note, file=sys.stderr)
for target in targets:
    if target in failed:
        continue
    ok = sum((target / n).is_dir() and files(target / n) == expected[n] for n in NAMES)
    print(f"{DNA} OK {ok}/{len(NAMES)}", target)
if conflicts or failed:
    sys.exit(1)
print(f"{DNA} " + " | ".join(NAMES))
