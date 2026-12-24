"""Write a starter adapter for hunt.py by reading a function's source. The code is parsed, never run.

It infers each argument's kind from annotations, defaults and use, and collects the constants the
function compares against, so the first search already starts next to its boundaries. The result is
a draft: the source cannot say which inputs respect the function's contract. Review generate(rng),
and add the project's existing tests to TESTS.

Prints JSON with the adapter's source, the inferred kinds, points to review and the hunt command.

Exit codes: 0 created, 3 tool or input error.
"""
import argparse
import ast
import json
import keyword
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS = ("int", "float", "bool", "text", "list", "dict")
NAMES = {"int": "int", "float": "float", "bool": "bool", "str": "text", "list": "list", "List": "list",
         "Sequence": "list", "Iterable": "list", "Collection": "list", "tuple": "list", "Tuple": "list",
         "set": "list", "Set": "list", "dict": "dict", "Dict": "dict", "Mapping": "dict"}
TEXT_METHODS = {"split", "rsplit", "strip", "lstrip", "rstrip", "lower", "upper", "title", "startswith", "endswith",
                "replace", "partition", "rpartition", "splitlines", "encode", "isdigit", "isalpha", "isalnum",
                "isspace", "find", "rfind", "casefold", "capitalize", "zfill", "format"}
REGEX_METHODS = {"match", "search", "fullmatch", "findall", "finditer", "sub", "subn", "split"}
TEXT_READERS = {"urlparse", "urlsplit", "parse_qs", "parse_qsl", "unquote", "strptime", "loads", "fromisoformat"}
LIST_METHODS = {"append", "extend", "insert", "sort", "reverse", "remove"}
DICT_METHODS = {"items", "keys", "values", "get", "setdefault", "update"}
PLAIN_NUMBERS = (-1, 0, 1, 2, 10)
MAX_CONSTANTS = 24
MAX_TEXT = 80

HELPERS = {
    "number": '''def number(rng):
    if rng.random() < 0.6:
        return round(rng.choice(NUMBERS))
    return rng.randint(round(min(NUMBERS)), round(max(NUMBERS)))
''',
    "decimal": '''def decimal(rng):
    if rng.random() < 0.6:
        return float(rng.choice(NUMBERS))
    return round(rng.uniform(min(NUMBERS), max(NUMBERS)), 3)
''',
    "text": '''def text(rng):
    """One fragment, or up to four joined with or without spaces."""
    return rng.choice(("", " ")).join(rng.choice(TEXTS) for _ in range(rng.choice((1, 1, 1, 2, 3, 4))))
''',
    "items": '''def items(rng, item):
    return [item(rng) for _ in range(rng.randint(0, 6))]
''',
    "record": '''def record(rng, item):
    return {key: item(rng) for key in KEYS if rng.random() < 0.8}
''',
}
NEARBY = {
    "bool": '''    if isinstance(value, bool):
        return not value
''',
    "int": '''    if isinstance(value, int):
        return value + rng.choice((-1, 1)) * rng.choice((1, 1, 2, 10, 100))
''',
    "float": '''    if isinstance(value, float):
        return round(value + rng.choice((-1, 1)) * rng.choice((0.001, 0.01, 0.1, 1, 10)), 6)
''',
    "text": '''    if isinstance(value, str):
        start = rng.randint(0, len(value))
        end = start + rng.choice((0, 0, 1))
        return value[:start] + rng.choice((*TEXTS, "")) + value[end:]
''',
    "list": '''    if isinstance(value, list) and value:
        value, at = list(value), rng.randrange(len(value))
        action = rng.randrange(4)
        if action == 0:
            del value[at]
        elif action == 1:
            value.insert(at, value[at])
        else:
            value[at] = nearby(value[at], rng)
        return value
''',
    "dict": '''    if isinstance(value, dict) and value:
        key = rng.choice(sorted(value))
        return {**value, key: nearby(value[key], rng)}
''',
}


def fail(message):
    print(json.dumps(dict(status="ERROR", error=message)))
    sys.exit(3)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        fail(message)


def constant_kind(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return constant_kind(node.operand)
    if isinstance(node, ast.JoinedStr):
        return "text"
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return "list"
    if isinstance(node, ast.Dict):
        return "dict"
    if isinstance(node, ast.Constant):
        if node.value is None:
            return "none"
        return {bool: "bool", int: "int", float: "float", str: "text"}.get(type(node.value))
    return None


def annotation_kinds(node):
    """Return (kinds, item kind) for an annotation; kinds is empty when it says nothing usable."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode="eval").body
        except SyntaxError:
            return set(), None
    if isinstance(node, ast.Constant) and node.value is None:
        return {"none"}, None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left, right = annotation_kinds(node.left), annotation_kinds(node.right)
        return left[0] | right[0], left[1] or right[1]
    if isinstance(node, ast.Subscript):
        outer = getattr(node.value, "attr", getattr(node.value, "id", None))
        parts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        if outer in ("Optional", "Union"):
            found = [annotation_kinds(p) for p in parts]
            kinds = set().union(*(f[0] for f in found)) | ({"none"} if outer == "Optional" else set())
            return kinds, next((f[1] for f in found if f[1]), None)
        if outer == "Literal":
            return {k for k in map(constant_kind, parts) if k}, None
        if outer in NAMES:
            inner = annotation_kinds(parts[-1 if NAMES[outer] == "dict" else 0])[0] - {"none"}
            return {NAMES[outer]}, next((k for k in KINDS if k in inner), None)
        return set(), None
    name = getattr(node, "attr", getattr(node, "id", None))
    return ({NAMES[name]} if name in NAMES else set()), None


class Module:
    """Top-level names of the subject, and how each function uses its parameters."""

    def __init__(self, tree):
        self.defs, self.values = {}, {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.defs[node.name] = node
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.values[target.id] = node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                self.values[node.target.id] = node.value

    def find(self, dotted):
        """Return (function node, number of leading parameters the caller does not pass)."""
        parts = dotted.split(".")
        node = self.defs.get(parts[0])
        for part in parts[1:]:
            body = node.body if isinstance(node, ast.ClassDef) else []
            node = next((n for n in body if getattr(n, "name", None) == part), None)
        if not isinstance(node, ast.FunctionDef):
            fail(f"{dotted} is not a synchronous top-level function or Class.method in this file")
        if len(parts) == 1:
            return node, 0
        decorators = {getattr(d, "id", None) for d in node.decorator_list}
        if "staticmethod" in decorators:
            return node, 0
        if "classmethod" in decorators:
            return node, 1
        fail(f"{dotted} needs an instance. Add a small wrapper function that builds one and calls it")

    def related(self, start):
        """The function plus every top-level definition and value it uses, directly or not."""
        seen, queue, nodes = set(), [start], []
        while queue:
            node = queue.pop(0)
            nodes.append(node)
            for child in ast.walk(node):
                if isinstance(child, ast.Name) and child.id not in seen:
                    seen.add(child.id)
                    target = self.defs.get(child.id, self.values.get(child.id))
                    if target is not None and target is not start:
                        queue.append(target)
        return nodes

    def usage(self, function, name, depth=3):
        """Infer (kinds, item kind, keys) for a parameter from how the body uses it."""
        strong, weak, item, keys = set(), set(), None, set()

        def is_param(node):
            return isinstance(node, ast.Name) and node.id == name

        for node in ast.walk(function):
            if isinstance(node, ast.Compare):
                sides = [node.left, *node.comparators]
                for left, op, right in zip(sides, node.ops, sides[1:]):
                    for a, b in ((left, right), (right, left)):
                        value = self.values.get(b.id) if isinstance(b, ast.Name) else b
                        kind = constant_kind(value) if value is not None else None
                        if isinstance(op, (ast.In, ast.NotIn)):
                            members = getattr(value, "elts", getattr(value, "keys", None))
                            if is_param(left) and a is left and members:
                                strong |= {k for k in map(constant_kind, members) if k}
                            elif is_param(right) and a is right and kind:
                                weak.add("text" if kind == "text" else "list")
                        elif is_param(a) and kind:
                            strong.add(kind)
                        elif (isinstance(a, ast.Call) and getattr(a.func, "id", None) == "type" and a.args
                              and is_param(a.args[0])):
                            strong |= annotation_kinds(b)[0]
            elif isinstance(node, ast.Call):
                called = node.func
                reader = getattr(called, "attr", getattr(called, "id", None))
                if (reader in TEXT_READERS and node.args and is_param(node.args[0])
                        or isinstance(called, ast.Attribute) and reader in REGEX_METHODS
                        and any(map(is_param, node.args))):
                    strong.add("text")
                if isinstance(called, ast.Attribute) and is_param(called.value):
                    for methods, kind in ((TEXT_METHODS, "text"), (LIST_METHODS, "list"), (DICT_METHODS, "dict")):
                        if called.attr in methods:
                            strong.add(kind)
                    if called.attr == "get" and node.args and constant_kind(node.args[0]) == "text":
                        keys.add(node.args[0].value)
                elif isinstance(called, ast.Name):
                    if called.id == "isinstance" and len(node.args) == 2 and is_param(node.args[0]):
                        types = node.args[1].elts if isinstance(node.args[1], ast.Tuple) else [node.args[1]]
                        strong |= set().union(*(annotation_kinds(t)[0] for t in types))
                    elif called.id in ("abs", "range", "round") and node.args and is_param(node.args[0]):
                        strong.add("int")
                    elif called.id in ("sorted", "sum", "enumerate", "len") and node.args and is_param(node.args[0]):
                        weak.add("list")
                    elif depth and isinstance(self.defs.get(called.id), ast.FunctionDef) and called.id != function.name:
                        callee = self.defs[called.id]
                        accepted = callee.args.posonlyargs + callee.args.args
                        params = [p.arg for p in accepted]
                        hints = {p.arg: annotation_kinds(p.annotation) for p in accepted if p.annotation}
                        fallback = dict(zip(params[::-1], callee.args.defaults[::-1]))
                        passed = [params[i] for i, arg in enumerate(node.args) if is_param(arg) and i < len(params)]
                        passed += [k.arg for k in node.keywords if k.arg in params and is_param(k.value)]
                        for inner in passed:
                            found = self.usage(callee, inner, depth - 1)
                            hint = hints.get(inner, (set(), None))
                            strong |= hint[0] or found[0] | ({constant_kind(fallback.get(inner))} - {None})
                            item, keys = item or hint[1] or found[1], keys | found[2]
            elif isinstance(node, ast.BinOp):
                for a, b in ((node.left, node.right), (node.right, node.left)):
                    if is_param(a) and constant_kind(b) in ("int", "float") and not isinstance(node.op, ast.BitOr):
                        weak.add(constant_kind(b))
                    elif is_param(a) and constant_kind(b) == "text" and isinstance(node.op, ast.Add):
                        strong.add("text")
                    elif is_param(a) and isinstance(node.op, (ast.Sub, ast.Mult, ast.FloorDiv, ast.Div)):
                        weak.add("int")
            elif isinstance(node, ast.AugAssign) and is_param(node.target):
                weak.add(constant_kind(node.value) or "int")
            elif isinstance(node, ast.Subscript) and is_param(node.value):
                kind = constant_kind(node.slice)
                if kind == "text":
                    strong.add("dict")
                    keys.add(node.slice.value)
                else:
                    weak.add("list")
            elif isinstance(node, (ast.For, ast.comprehension)) and is_param(node.iter):
                weak.add("list")
                if depth and isinstance(node.target, ast.Name):
                    found = self.usage(function, node.target.id, 0)
                    item = item or next((k for k in reversed(KINDS) if k in found[0]), None)
                    keys |= found[2]
        kinds = strong - {"none"} or weak
        return kinds | (strong & {"none"}), item, keys


def constants(nodes):
    """Collect numbers with their neighbors, and text fragments, leaving docstrings out."""
    numbers, texts, skip = set(PLAIN_NUMBERS), [], set()
    for root in nodes:
        for node in ast.walk(root):
            # A quoted annotation is a type name, not a value the function sees.
            skip |= {id(getattr(node, field, None)) for field in ("annotation", "returns")}
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None:
                skip.add(id(node.body[0].value))
            if not isinstance(node, ast.Constant) or id(node) in skip:
                continue
            value = node.value
            if type(value) is int and abs(value) < 10**12:
                numbers |= {value - 1, value, value + 1}
            elif type(value) is float and abs(value) < 10**12:
                digits = min(6, len(repr(value).partition(".")[2]) if "e" not in repr(value) else 6)
                numbers |= {round(value - 10**-digits, digits), value, round(value + 10**-digits, digits)}
            elif type(value) is str and 0 < len(value) <= MAX_TEXT and value not in texts:
                texts.append(value)
    near = sorted(numbers, key=lambda n: (abs(n), n))
    small, large = near[:MAX_CONSTANTS // 2], near[MAX_CONSTANTS // 2:]
    kept = sorted(small + large[-MAX_CONSTANTS:])
    return kept, texts[:MAX_CONSTANTS]


def tuple_literal(values, name):
    lines, line = [], "    "
    for value in values:
        piece = repr(value) + ", "
        if len(line) + len(piece) > 100 and line.strip():
            lines.append(line.rstrip())
            line = "    "
        line += piece
    return f"{name} = (\n" + "\n".join([*lines, line.rstrip()]) + "\n)\n"


def draft(module, function, dotted, skip, subject_path):
    """Return (adapter source, parameters, review notes)."""
    args = function.args
    positional = (args.posonlyargs + args.args)[skip:]
    required_kw = [a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
    if required_kw:
        fail(f"{dotted} has required keyword-only arguments ({', '.join(required_kw)}); wrap it in a function "
             "that takes positional arguments")
    if not positional:
        fail(f"{dotted} takes no positional arguments, so there is no input to search")
    numbers, texts = constants(module.related(function))
    decimals = any(type(n) is float for n in numbers)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)[-len(positional):]
    parameters, review, draws, needed, used_kinds, all_keys = [], [], [], set(), set(), set()
    for arg, default in zip(positional, defaults):
        kinds, item = annotation_kinds(arg.annotation) if arg.annotation else (set(), None)
        used, used_item, keys = module.usage(function, arg.arg)
        annotated = bool(kinds - {"none"})
        if not annotated:
            kinds |= used
        kinds |= {constant_kind(default)} - {None} if default is not None else set()
        item = item or used_item
        guessed = not kinds - {"none"}
        if guessed:
            kinds.add("text" if texts else "int")
            review.append(f"{arg.arg}: its kind is a guess, because the source does not show it")
        if arg.annotation is not None and not annotated:
            review.append(f"{arg.arg}: annotation {ast.unparse(arg.annotation)} is not a JSON kind; "
                          "if it is an object, wrap the function in one that builds it")
        if "int" in kinds and not annotated and constant_kind(default) != "int" and decimals:
            kinds.add("float")
        if "float" in kinds:
            kinds.discard("int")  # decimal() also draws whole numbers
        if "list" in kinds and "text" in kinds and not annotated and "list" not in {constant_kind(default)}:
            kinds.discard("list")
        ordered = [k for k in KINDS if k in kinds]
        item = item or ("float" if decimals else "int")
        if item == "list" or (item == "dict" and "dict" in kinds):
            review.append(f"{arg.arg}: nested values are drafted as plain numbers")
            item = "float" if decimals else "int"
        if "dict" in (*kinds, item):
            review.append(f"{arg.arg}: every key gets the same kind of value; give each key its own")
        simple = {"int": "number(rng)", "float": "decimal(rng)", "bool": "rng.random() < 0.5", "text": "text(rng)"}
        reference = {"int": "number", "float": "decimal", "text": "text", "bool": "lambda rng: rng.random() < 0.5"}
        value = "decimal" if decimals else "number"
        reference["dict"] = f"lambda rng: record(rng, {value})"
        helper = {"int": "number", "float": "decimal", "text": "text"}
        options = []
        for kind in ordered:
            if kind in ("list", "dict"):
                call = "items" if kind == "list" else "record"
                options.append(f"{call}(rng, {reference[item]})")
                needed |= {call, helper.get(item)}
                used_kinds |= {kind, item}
                if "dict" in (kind, item):
                    needed |= {"record", value if item == "dict" else None}
                    used_kinds.add("float" if decimals else "int")
                    all_keys |= keys
            else:
                options.append(simple[kind])
                used_kinds.add(kind)
                needed.add(helper.get(kind))
        if "none" in kinds:
            options.append("None")
        if len(options) == 1:
            draws.append(options[0])
        else:
            draws.append("rng.choice((" + ", ".join(options) + "))")
        parameters.append(dict(name=arg.arg, kinds=ordered + (["none"] if "none" in kinds else []), guessed=guessed))
    if any("list" in p["kinds"] and len(positional) > 1 for p in parameters):
        review.append("arguments are drawn independently; add relations between them, such as 0 <= k < len(items)")
    review.append("remove inputs that break the function's contract, or keep them if rejecting them is part of it")
    review.append("TESTS is empty; add the project's existing tests to see which mutants they already kill")

    name = dotted.replace(".", "_")
    out = [f'"""Starter adapter for {dotted}, drafted from its source by start_adapter.py. Review before relying on it.\n\n'
           "generate(rng) must return inputs that respect the function's contract.\n"
           '"""\n'
           f"SUBJECT = {subject_path!r}\nFUNCTION = {dotted!r}\n"
           f'# Existing tests, for example "basic": lambda {name}: {name}(...) == expected\nTESTS = {{}}\n']
    pools = ""
    if needed & {"number", "decimal"}:
        pools += "# Constants from the source and their neighbors.\n" + tuple_literal(numbers, "NUMBERS")
    fragments = list(dict.fromkeys([*texts, "", " ", "a", "b", "0", "1"]))
    if "text" in needed:
        pools += "# Text fragments from the source, plus a few plain ones.\n" + tuple_literal(fragments, "TEXTS")
    if "record" in needed:
        pools += tuple_literal(sorted(all_keys) or ["key"], "KEYS")
    if pools:
        out.append(pools)
    out += [HELPERS[h] for h in HELPERS if h in needed]
    body = "\n".join(f"        {d},  # {p['name']}" for d, p in zip(draws, parameters))
    out.append(f"def generate(rng):\n    return [\n{body}\n    ]\n")
    out.append('def nearby(value, rng):\n    """A small change to one value, so the search can close in on a boundary."""\n'
               + "".join(NEARBY[k] for k in NEARBY if k in used_kinds) + "    return value\n")
    out.append("def mutate(case, rng):\n    case, at = list(case), rng.randrange(len(case))\n"
               "    case[at] = nearby(case[at], rng) if rng.random() < 0.9 else generate(rng)[at]\n    return case\n")
    split = 2 if pools else 1
    head, rest = out[:split], out[split:]
    return "\n".join(head) + "\n\n" + "\n\n".join(rest), parameters, review


def main():
    p = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("subject", type=Path, help="Python file that holds the function")
    p.add_argument("--function", required=True, help="top-level function, or Class.method for static and class methods")
    p.add_argument("--out", type=Path, default=Path("adapter.py"), help="new adapter file (default: adapter.py)")
    a = p.parse_args()
    if not all(part.isidentifier() and not keyword.iskeyword(part) for part in a.function.split(".")):
        fail(f"not a function name: {a.function!r}")
    if a.out.exists():
        fail(f"{a.out} already exists; choose another --out")
    if not a.out.resolve().parent.is_dir():
        fail(f"--out folder does not exist: {a.out.parent}")
    try:
        tree = ast.parse(a.subject.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read subject: {exc}")
    except (SyntaxError, ValueError) as exc:
        fail(f"subject is not valid Python: {exc}")
    try:
        relative = Path(os.path.relpath(a.subject.resolve(), a.out.resolve().parent)).as_posix()
    except ValueError:  # another drive on Windows
        relative = str(a.subject.resolve())
    module = Module(tree)
    function, skip = module.find(a.function)
    source, parameters, review = draft(module, function, a.function, skip, relative)
    try:
        with a.out.open("x", encoding="utf8") as sink:
            sink.write(source)
    except OSError as exc:
        fail(f"cannot write adapter: {exc}")
    command = [sys.executable, str(HERE / "hunt.py"), str(a.out), "--out", "report.json",
               "--emit-pytest", f"test_{a.subject.stem}_mutants.py"]
    command = " ".join(f'"{part}"' if " " in part else part for part in command)
    print(json.dumps(dict(status="CREATED", adapter=str(a.out), parameters=parameters, review=review,
                          next=command, source=source), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
