"""Create first-order mutants of a trusted Python source file with the standard ast module.

Operators:
  ROR  relational operator replacement, a boundary shift and a negation (>= becomes > and <)
  AOR  arithmetic operator replacement (+ and -, * and /, // and %)
  CRP  numeric constant replacement (c becomes c + 1 and c - 1)
  NEG  negation of an if, while or conditional-expression test that is not a single comparison
  MCR  membership replacement (in and not in)
  LOR  logical operator replacement (and and or)
Optional, with --operators:
  AUG  augmented assignment replacement (+= and -=, *= and /=)
  ICR  identity replacement (is and is not)
  BCR  boolean constant replacement (True and False)
--operators core selects ROR, AOR, CRP and NEG, which keeps the mutant IDs of earlier releases.

A line containing "mutantqa: skip" is never mutated. Comparisons with __name__ are skipped,
so a mutant never runs a script's main block.

The same module also builds a mutant schema: one instrumented copy of the subject in which
every mutant can be switched on at run time, and which measures how close an input came to
reaching, infecting and propagating the active mutant. kill-mutants uses it to search for
killing inputs.

Exit codes: 0 created, 3 tool or input error.
"""
import argparse
import ast
from decimal import Decimal
import hashlib
import io
import json
import math
import operator
import re
import sys
from pathlib import Path

COMPARE = {ast.Lt: ("<", operator.lt), ast.LtE: ("<=", operator.le), ast.Gt: (">", operator.gt),
           ast.GtE: (">=", operator.ge), ast.Eq: ("==", operator.eq), ast.NotEq: ("!=", operator.ne)}
ROR = {ast.Lt: (ast.LtE, ast.GtE), ast.LtE: (ast.Lt, ast.Gt), ast.Gt: (ast.GtE, ast.LtE),
       ast.GtE: (ast.Gt, ast.Lt), ast.Eq: (ast.NotEq,), ast.NotEq: (ast.Eq,)}
EXTRA_COMPARE = {
    ast.Is: ("is", operator.is_, "ICR", ast.IsNot),
    ast.IsNot: ("is not", operator.is_not, "ICR", ast.Is),
    ast.In: ("in", lambda a, b: a in b, "MCR", ast.NotIn),
    ast.NotIn: ("not in", lambda a, b: a not in b, "MCR", ast.In),
}
COMPARE_FN = {s: f for s, f in COMPARE.values()} | {s: f for s, f, _, _ in EXTRA_COMPARE.values()}
ARITH = {ast.Add: ("+", operator.add), ast.Sub: ("-", operator.sub), ast.Mult: ("*", operator.mul),
         ast.Div: ("/", operator.truediv), ast.FloorDiv: ("//", operator.floordiv), ast.Mod: ("%", operator.mod)}
ARITH_FN = {s: f for s, f in ARITH.values()}
AOR = {ast.Add: (ast.Sub,), ast.Sub: (ast.Add,), ast.Mult: (ast.Div,), ast.Div: (ast.Mult,),
       ast.FloorDiv: (ast.Mult,), ast.Mod: (ast.FloorDiv,)}
AUG = {
    ast.Add: ("+=", operator.iadd, operator.add, ast.Sub),
    ast.Sub: ("-=", operator.isub, operator.sub, ast.Add),
    ast.Mult: ("*=", operator.imul, operator.mul, ast.Div),
    ast.Div: ("/=", operator.itruediv, operator.truediv, ast.Mult),
    ast.FloorDiv: ("//=", operator.ifloordiv, operator.floordiv, ast.Mult),
    ast.Mod: ("%=", operator.imod, operator.mod, ast.FloorDiv),
}
AUG_FN = {sym: (ifn, pure) for sym, ifn, pure, _ in AUG.values()}
BOOL_OPS = {ast.And: ("and", "or"), ast.Or: ("or", "and")}
CORE_OPERATORS = frozenset({"ROR", "AOR", "CRP", "NEG"})
DEFAULT_OPERATORS = CORE_OPERATORS | {"MCR", "LOR"}
EXTRA_OPERATORS = frozenset({"AUG", "ICR", "BCR"})
ALL_OPERATORS = DEFAULT_OPERATORS | EXTRA_OPERATORS
SKIP = "mutantqa: skip"
KEEP = object()


def parse_operators(spec):
    """Parse a comma-separated --operators spec ('core' and 'all' are groups) into a frozenset of operator names."""
    if spec is None:
        return DEFAULT_OPERATORS
    parts = [o.strip().upper() for o in spec.split(",") if o.strip()]
    if not parts:
        raise ValueError("unknown operator in --operators")
    wanted = set()
    for part in parts:
        if part == "ALL":
            wanted |= ALL_OPERATORS
        elif part == "CORE":
            wanted |= CORE_OPERATORS
        elif part in ALL_OPERATORS:
            wanted.add(part)
        else:
            raise ValueError(f"unknown operator in --operators: {part}")
    return frozenset(wanted)


def symbol(op_type):
    if op_type in COMPARE:
        return COMPARE[op_type][0]
    if op_type in EXTRA_COMPARE:
        return EXTRA_COMPARE[op_type][0]
    return ARITH[op_type][0]


def numeric(node):
    return isinstance(node, ast.Constant) and (type(node.value) is int or
            (type(node.value) is float and math.isfinite(node.value)))


def strip_comments(gap):
    return re.sub(r"#[^\n]*", lambda m: " " * len(m.group()), gap)


def operator_match(op, gap):
    # The span between operands can include parentheses and line comments.
    visible = strip_comments(gap)
    if op is ast.IsNot:
        return re.search(r"\bis\s+not\b", visible)
    if op is ast.NotIn:
        return re.search(r"\bnot\s+in\b", visible)
    if op is ast.Is:
        return re.search(r"\bis\b(?!\s+not\b)", visible)
    if op is ast.In:
        return re.search(r"(?<!\bnot\s)\bin\b", visible)
    return re.search(re.escape(symbol(op)) + r"(?![=/*])", visible)


def aug_match(sym, gap):
    visible = strip_comments(gap)
    if sym == "/=":
        return re.search(r"(?<!/)/=", visible)
    return re.search(re.escape(sym), visible)


class Text:
    """Convert ast positions (UTF-8 byte columns) into string offsets."""

    def __init__(self, source):
        self.source = source
        # str.splitlines also breaks at form feeds and U+2028, where Python's parser does not.
        self.lines = list(io.StringIO(source, newline=""))
        self.starts = [0]
        for line in self.lines:
            self.starts.append(self.starts[-1] + len(line))

    def offset(self, line, col):
        return self.starts[line - 1] + len(self.lines[line - 1].encode()[:col].decode(errors="ignore"))

    def span(self, node):
        return self.offset(node.lineno, node.col_offset), self.offset(node.end_lineno, node.end_col_offset)

    def between(self, left, right):
        return self.offset(left.end_lineno, left.end_col_offset), self.offset(right.lineno, right.col_offset)

    def line(self, number):
        return self.lines[number - 1] if 0 < number <= len(self.lines) else ""


class Builder(ast.NodeTransformer):
    """Enumerate mutants and rewrite each mutation site into a call to the schema runtime."""

    def __init__(self, source, function=None, operators=None):
        self.text = Text(source)
        self.function = function
        self.operators = DEFAULT_OPERATORS if operators is None else frozenset(operators)
        self.scope = []
        self.mutants = []
        self.sites = []

    # Scope and filters ---------------------------------------------------
    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        node = self.generic_visit(node)
        self.scope.pop()
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        node = self.generic_visit(node)
        self.scope.pop()
        return node

    def allowed(self, node):
        if SKIP in self.text.line(node.lineno):
            return False
        return self.function is None or self.function in (".".join(self.scope[:i + 1]) for i in range(len(self.scope)))

    def add(self, node, operator_name, start, end, replacement, variant):
        site = len(self.sites) - 1
        before = self.text.source[slice(*self.text.span(node))]
        s0, _ = self.text.span(node)
        after = before[:start - s0] + replacement + before[end - s0:]
        mid = f"m{len(self.mutants) + 1:03d}"
        src = self.text.source
        line_start = src.rfind("\n", 0, start) + 1
        line_end = src.find("\n", end)
        line_end = len(src) if line_end < 0 else line_end
        self.mutants.append(dict(id=mid, operator=operator_name, line=node.lineno, column=node.col_offset,
                                 scope=".".join(self.scope) or "<module>", original=before, mutated=after,
                                 source_line=src[line_start:line_end].strip(),
                                 mutated_line=(src[line_start:start] + replacement + src[end:line_end]).strip(),
                                 span=[start, end], replacement=replacement, site=site))
        self.sites[site]["variants"][mid] = variant

    @staticmethod
    def call(method, *args):
        return ast.Call(func=ast.Attribute(value=ast.Name("__mq__", ast.Load()), attr=method, ctx=ast.Load()),
                        args=list(args), keywords=[])

    # Operators -----------------------------------------------------------
    def visit_Compare(self, node):
        names = [n.id for n in [node.left, *node.comparators] if isinstance(n, ast.Name)]
        if "__name__" in names:
            return node
        if len(node.ops) != 1 or not self.allowed(node):
            return self.generic_visit(node)
        op = type(node.ops[0])
        if op in EXTRA_COMPARE:
            sym, _, group, new_op = EXTRA_COMPARE[op]
            if group not in self.operators:
                return self.generic_visit(node)
            left, right = node.left, node.comparators[0]
            self.sites.append(dict(kind="cmp", op=sym, variants={}))
            site = len(self.sites) - 1
            gap_start, gap_end = self.text.between(left, right)
            gap = self.text.source[gap_start:gap_end]
            match = operator_match(op, gap)
            if match:
                new_sym = EXTRA_COMPARE[new_op][0]
                text = gap[:match.start()] + new_sym + gap[match.end():]
                self.add(node, group, gap_start, gap_end, text, dict(op=new_sym, left=KEEP, right=KEEP))
            new_left, new_right = self.visit(left), self.visit(right)
            if not self.sites[site]["variants"]:
                node.left, node.comparators = new_left, [new_right]
                return node
            return ast.copy_location(self.call("cmp", ast.Constant(site), new_left, new_right), node)
        if op not in COMPARE:
            return self.generic_visit(node)
        left, right = node.left, node.comparators[0]
        self.sites.append(dict(kind="cmp", op=symbol(op), variants={}))
        gap_start, gap_end = self.text.between(left, right)
        gap = self.text.source[gap_start:gap_end]
        if "ROR" in self.operators:
            match = operator_match(op, gap)
            for new in ROR[op]:
                if match:
                    text = gap[:match.start()] + symbol(new) + gap[match.end():]
                    self.add(node, "ROR", gap_start, gap_end, text, dict(op=symbol(new), left=KEEP, right=KEEP))
        if "CRP" in self.operators:
            for side, operand in (("left", left), ("right", right)):
                if numeric(operand):
                    start, end = self.text.span(operand)
                    for delta in (1, -1):
                        value = operand.value + delta
                        variant = dict(op=symbol(op), left=KEEP, right=KEEP)
                        variant[side] = value
                        self.add(node, "CRP", start, end, repr(value), variant)
        site = len(self.sites) - 1
        new_left = left if (numeric(left) and "CRP" in self.operators) else self.visit(left)
        new_right = right if (numeric(right) and "CRP" in self.operators) else self.visit(right)
        if not self.sites[site]["variants"]:
            node.left, node.comparators = new_left, [new_right]
            return node
        return ast.copy_location(self.call("cmp", ast.Constant(site), new_left, new_right), node)

    def visit_BinOp(self, node):
        op = type(node.op)
        if op not in AOR or "AOR" not in self.operators or not self.allowed(node):
            return self.generic_visit(node)
        self.sites.append(dict(kind="bin", op=symbol(op), variants={}))
        site = len(self.sites) - 1
        gap_start, gap_end = self.text.between(node.left, node.right)
        gap = self.text.source[gap_start:gap_end]
        match = operator_match(op, gap)
        if match:
            for new in AOR[op]:
                text = gap[:match.start()] + symbol(new) + gap[match.end():]
                self.add(node, "AOR", gap_start, gap_end, text, dict(op=symbol(new)))
        node = self.generic_visit(node)
        if not self.sites[site]["variants"]:
            return node
        return ast.copy_location(self.call("bin", ast.Constant(site), node.left, node.right), node)

    def visit_AugAssign(self, node):
        op = type(node.op)
        if (op not in AUG or "AUG" not in self.operators or not isinstance(node.target, ast.Name)
                or not self.allowed(node)):
            return self.generic_visit(node)
        sym, _, _, new_op = AUG[op]
        new_sym = AUG[new_op][0]
        gap_start, gap_end = self.text.between(node.target, node.value)
        gap = self.text.source[gap_start:gap_end]
        match = aug_match(sym, gap)
        if not match:
            return self.generic_visit(node)
        self.sites.append(dict(kind="aug", op=sym, variants={}))
        site = len(self.sites) - 1
        text = gap[:match.start()] + new_sym + gap[match.end():]
        self.add(node, "AUG", gap_start, gap_end, text, dict(op=new_sym))
        new_value = self.visit(node.value)
        load_target = ast.copy_location(ast.Name(id=node.target.id, ctx=ast.Load()), node.target)
        call = ast.copy_location(self.call("aug", ast.Constant(site), load_target, new_value), node)
        return ast.copy_location(ast.Assign(targets=[node.target], value=call), node)

    def visit_BoolOp(self, node):
        op = type(node.op)
        if (op not in BOOL_OPS or "LOR" not in self.operators or not self.allowed(node)
                or any(isinstance(n, (ast.NamedExpr, ast.Yield, ast.YieldFrom, ast.Await))
                       for n in ast.walk(node))):
            return self.generic_visit(node)
        orig_kw, new_kw = BOOL_OPS[op]
        node_start, node_end = self.text.span(node)
        pieces = []
        cursor = node_start
        matched_any = False
        pattern = re.compile(rf"\b{orig_kw}\b")
        for left, right in zip(node.values, node.values[1:]):
            gs, ge = self.text.between(left, right)
            pieces.append(self.text.source[cursor:gs])
            gap = self.text.source[gs:ge]
            m = pattern.search(strip_comments(gap))
            if not m:
                return self.generic_visit(node)
            matched_any = True
            pieces.append(gap[:m.start()] + new_kw + gap[m.end():])
            cursor = ge
        pieces.append(self.text.source[cursor:node_end])
        if not matched_any:
            return self.generic_visit(node)
        self.sites.append(dict(kind="boolop", op=orig_kw, variants={}))
        site = len(self.sites) - 1
        self.add(node, "LOR", node_start, node_end, "".join(pieces), dict(op=new_kw))
        visited = [self.visit(v) for v in node.values]
        empty_args = ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[])
        thunks = [ast.copy_location(ast.Lambda(args=empty_args, body=v), v) for v in visited]
        return ast.copy_location(self.call("boolop", ast.Constant(site),
                                           ast.List(elts=thunks, ctx=ast.Load())), node)

    def visit_Constant(self, node):
        if not self.allowed(node):
            return node
        if numeric(node) and "CRP" in self.operators:
            self.sites.append(dict(kind="const", value=node.value, variants={}))
            site = len(self.sites) - 1
            start, end = self.text.span(node)
            for delta in (1, -1):
                self.add(node, "CRP", start, end, repr(node.value + delta), dict(value=node.value + delta))
            return ast.copy_location(self.call("const", ast.Constant(site)), node)
        if type(node.value) is bool and "BCR" in self.operators:
            self.sites.append(dict(kind="const", value=node.value, variants={}))
            site = len(self.sites) - 1
            start, end = self.text.span(node)
            flipped = not node.value
            self.add(node, "BCR", start, end, repr(flipped), dict(value=flipped))
            return ast.copy_location(self.call("const", ast.Constant(site)), node)
        return node

    def negate(self, node):
        test = node.test
        is_compare = isinstance(test, ast.Compare) and len(test.ops) == 1 and type(test.ops[0]) in COMPARE
        if not is_compare and "NEG" in self.operators and self.allowed(test):
            self.sites.append(dict(kind="cond", variants={}))
            site = len(self.sites) - 1
            start, end = self.text.span(test)
            self.add(test, "NEG", start, end, "not (" + self.text.source[start:end] + ")", {})
            node = self.generic_visit(node)
            node.test = ast.copy_location(self.call("cond", ast.Constant(site), node.test), test)
            return node
        return self.generic_visit(node)

    visit_If = visit_While = visit_IfExp = negate

    def visit_match_case(self, node):
        # Runtime calls are illegal in literal and mapping key patterns.
        if node.guard is not None:
            node.guard = self.visit(node.guard)
        node.body = [self.visit(stmt) for stmt in node.body]
        return node

    def visit_JoinedStr(self, node):
        return node  # never mutate f-string internals

    def visit_arg(self, node):
        return node  # annotations are not behavior


def build(source, function=None, operators=None):
    """Return (mutants, sites, schema code object)."""
    tree = ast.parse(source)
    builder = Builder(source, function, operators=operators)
    schema = ast.fix_missing_locations(builder.visit(tree))
    return builder.mutants, builder.sites, compile(schema, "<mutant-schema>", "exec", dont_inherit=True)


def apply(source, mutant):
    start, end = mutant["span"]
    return source[:start] + mutant["replacement"] + source[end:]


def mark_valid(source, mutants):
    """Set each mutant's "valid" flag: does the statement around it still parse?

    Replacements can break syntax only. Parsing one statement instead of the file keeps
    the cost of a large file proportional to its size.
    """
    text = Text(source)
    statements = sorted((text.span(n) for n in ast.walk(ast.parse(source)) if isinstance(n, ast.stmt)),
                        key=lambda s: (s[0], -s[1]))
    around, following = [], 0
    for m in sorted(mutants, key=lambda m: m["span"]):
        start, end = m["span"]
        while following < len(statements) and statements[following][0] <= start:
            around.append(statements[following])
            following += 1
        while around and around[-1][1] < end:
            around.pop()
        # A decorator of a top-level function belongs to no statement's span.
        low, high = around[-1] if around else (0, len(source))
        code = source[low:start] + m["replacement"] + source[end:high]
        indent = source[source.rfind("\n", 0, low) + 1:low].rpartition("\f")[2]
        if code.startswith("elif"):
            code = code[2:]
        if indent.isspace():
            code = "if 1:\n" + indent + code
        try:
            ast.parse(code)
            m["valid"] = True
        except SyntaxError:
            m["valid"] = False


class Runtime:
    """Switches one mutant on and records reach, infection and distance for it."""

    def __init__(self, sites, active=None):
        self.sites = sites
        self.active = active
        self.reset()
        self.import_probe = None

    def reset(self):
        self.reached = self.infected = False
        self.distance = math.inf

    def snapshot(self):
        return dict(reached=self.reached, infected=self.infected, distance=self.distance)

    def variant(self, site):
        return self.sites[site]["variants"].get(self.active) if self.active else None

    def cmp(self, site, a, b):
        info = self.sites[site]
        result = COMPARE_FN[info["op"]](a, b)
        v = self.variant(site)
        if v is None:
            return result
        self.reached = True
        a2 = a if v["left"] is KEEP else v["left"]
        b2 = b if v["right"] is KEEP else v["right"]
        mutated = COMPARE_FN[v["op"]](a2, b2)
        if mutated != result:
            self.infected = True
        else:
            self.distance = min(self.distance, gap(a, b, a2, b2))
        return mutated

    def bin(self, site, a, b):
        info = self.sites[site]
        v = self.variant(site)
        fn = ARITH_FN[info["op"]]
        if v is None:
            return fn(a, b)
        self.reached = True
        try:
            result = fn(a, b)
        except Exception:
            result = KEEP
        mutated_fn = ARITH_FN[v["op"]]
        try:
            mutated = mutated_fn(a, b)
        except Exception:
            if result is not KEEP:
                self.infected = True
            raise
        if result is KEEP or mutated != result:
            self.infected = True
        else:
            self.distance = min(self.distance, 1.0)
        return mutated

    def aug(self, site, a, b):
        info = self.sites[site]
        v = self.variant(site)
        ifn, pure_fn = AUG_FN[info["op"]]
        if v is None:
            return ifn(a, b)
        self.reached = True
        try:
            result = pure_fn(a, b)
        except Exception:
            result = KEEP
        mut_ifn, _ = AUG_FN[v["op"]]
        try:
            mutated = mut_ifn(a, b)
        except Exception:
            if result is not KEEP:
                self.infected = True
            raise
        if result is KEEP or mutated != result:
            self.infected = True
        else:
            self.distance = min(self.distance, 1.0)
        return mutated

    def boolop(self, site, thunks):
        info = self.sites[site]
        orig_op = info["op"]
        v = self.variant(site)
        if v is None:
            val = None
            for t in thunks:
                val = t()
                if (orig_op == "and" and not val) or (orig_op == "or" and val):
                    return val
            return val
        self.reached = True
        memo = {}

        def eval_idx(idx):
            if idx not in memo:
                try:
                    memo[idx] = ("ok", thunks[idx]())
                except Exception as exc:
                    memo[idx] = ("raise", exc)
            kind, value = memo[idx]
            if kind == "raise":
                raise value
            return value

        def run_op(op_name):
            val = None
            for i in range(len(thunks)):
                val = eval_idx(i)
                if (op_name == "and" and not val) or (op_name == "or" and val):
                    return val
            return val

        try:
            result = run_op(orig_op)
        except Exception:
            result = KEEP
        try:
            mutated = run_op(v["op"])
        except Exception:
            if result is not KEEP:
                self.infected = True
            raise
        if result is KEEP or mutated != result:
            self.infected = True
        else:
            self.distance = min(self.distance, 1.0)
        return mutated

    def const(self, site):
        v = self.variant(site)
        if v is None:
            return self.sites[site]["value"]
        self.reached = self.infected = True
        return v["value"]

    def cond(self, site, value):
        if self.variant(site) is None:
            return value
        self.reached = self.infected = True
        return not value


def gap(a, b, a2, b2):
    """How far the operands are from a point where the two comparisons disagree."""
    try:
        if all(type(x) in (int, float) for x in (a, b, a2, b2)):
            return (abs(a - b) + abs(a2 - b2)) / 2
        if all(type(x) in (int, Decimal) for x in (a, b, a2, b2)):
            d = float((abs(a - b) + abs(a2 - b2)) / 2)
            if math.isfinite(d):
                return d
    except (OverflowError, ArithmeticError, ValueError):
        pass
    return 1.0


def load(sites, code, active=None, name="mutantqa_subject", path=None):
    """Execute the schema with one mutant switched on and return (namespace, runtime)."""
    runtime = Runtime(sites, active)
    namespace = {"__name__": name, "__mq__": runtime, "__file__": str(path) if path else None,
                 "__builtins__": __builtins__}
    exec(code, namespace)
    runtime.import_probe = runtime.snapshot()
    runtime.reset()
    return namespace, runtime


def fail(message):
    print(json.dumps(dict(status="ERROR", error=message)))
    sys.exit(3)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        fail(message)


def main():
    p = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("subject", type=Path)
    p.add_argument("--function", help="only mutate this function or class, for example shipping or Cart.total")
    p.add_argument("--emit", type=Path, help="write each mutant as a standalone file in this new folder")
    p.add_argument("--operators", default="ROR,AOR,CRP,NEG,MCR,LOR",
                   help="comma-separated subset of ROR,AOR,CRP,NEG,MCR,LOR,AUG,ICR,BCR, or 'core' "
                        "(ROR,AOR,CRP,NEG) or 'all'")
    a = p.parse_args()
    try:
        wanted = parse_operators(a.operators)
    except ValueError as exc:
        fail(str(exc))
    try:
        source = a.subject.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read subject: {exc}")
    try:
        mutants, _, _ = build(source, a.function, operators=wanted)
    except SyntaxError as exc:
        fail(f"subject is not valid Python: {exc}")
    mark_valid(source, mutants)
    if a.emit:
        try:
            a.emit.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            fail(f"--emit needs a new folder: {exc}")
        for m in mutants:
            (a.emit / f"{m['id']}{a.subject.suffix or '.py'}").write_text(apply(source, m), encoding="utf8")
    counts = {}
    for m in mutants:
        counts[m["operator"]] = counts.get(m["operator"], 0) + 1
    public = [{k: v for k, v in m.items() if k not in ("span", "replacement", "site")} for m in mutants]
    print(json.dumps(dict(status="CREATED", subject=a.subject.name, function=a.function,
                          sha256=hashlib.sha256(source.encode()).hexdigest(), count=len(mutants),
                          by_operator=counts, emitted=str(a.emit) if a.emit else None, mutants=public), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
