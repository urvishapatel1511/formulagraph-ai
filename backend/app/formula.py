"""Excel formula tokenizer, parser and evaluator.

The parser turns a formula string into a small AST. From the AST we get:
  * precise cell / range references (graph edges)
  * numeric literals (hardcoded-constant detection)
  * an R1C1-style "shape" of the formula (formula-drift detection)
  * a value, for the subset of Excel functions we implement (what-if recalculation)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable

from openpyxl.utils.cell import column_index_from_string, get_column_letter


class FormulaError(Exception):
    pass


# --------------------------------------------------------------------------- tokens

_SHEET = r"(?:'(?P<qs>(?:[^']|'')+)'|(?P<us>[A-Za-z_][A-Za-z0-9_\.]*))!"
_CELL = r"\$?[A-Za-z]{1,3}\$?[0-9]+"
_COL = r"\$?[A-Za-z]{1,3}"
_ROW = r"\$?[0-9]+"

RE_SHEET_PREFIX = re.compile(_SHEET)
RE_CELL_RANGE = re.compile(rf"(?P<a>{_CELL})(?::(?P<b>{_CELL}))?")
RE_COL_RANGE = re.compile(rf"(?P<a>{_COL}):(?P<b>{_COL})(?![0-9A-Za-z])")
RE_ROW_RANGE = re.compile(rf"(?P<a>{_ROW}):(?P<b>{_ROW})(?![0-9A-Za-z])")
RE_NUMBER = re.compile(r"(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
RE_IDENT = re.compile(r"[A-Za-z_\\][A-Za-z0-9_\.]*")
RE_ERROR = re.compile(r"#(?:NULL!|DIV/0!|VALUE!|REF!|NAME\?|NUM!|N/A|GETTING_DATA)")
RE_CELL_PART = re.compile(r"(\$?)([A-Za-z]{1,3})(\$?)([0-9]+)")

MAX_COL = 16384
MAX_ROW = 1048576


@dataclass
class Tok:
    kind: str  # num str bool err ref func name op lp rp comma
    value: Any
    text: str


@dataclass(frozen=True)
class Ref:
    """A rectangular reference. Single cells have c1 == c2 and r1 == r2."""

    sheet: str | None
    c1: int
    r1: int
    c2: int
    r2: int
    abs_c1: bool = False
    abs_r1: bool = False
    abs_c2: bool = False
    abs_r2: bool = False

    @property
    def is_cell(self) -> bool:
        return self.c1 == self.c2 and self.r1 == self.r2

    def a1(self) -> str:
        a = f"{get_column_letter(self.c1)}{self.r1}"
        if self.is_cell:
            return a
        return f"{a}:{get_column_letter(self.c2)}{self.r2}"


def _parse_cell(text: str) -> tuple[int, int, bool, bool]:
    m = RE_CELL_PART.fullmatch(text)
    if not m:
        raise FormulaError(f"bad cell {text}")
    col = column_index_from_string(m.group(2).upper())
    row = int(m.group(4))
    if col > MAX_COL or row > MAX_ROW or row < 1:
        raise FormulaError(f"cell out of range {text}")
    return col, row, bool(m.group(1)), bool(m.group(3))


def _read_ref(s: str, i: int, sheet: str | None) -> tuple[Ref, int] | None:
    """Try to read a cell, cell range, column range or row range at s[i:]."""
    m = RE_CELL_RANGE.match(s, i)
    if m:
        end = m.end()
        nxt = s[end] if end < len(s) else ""
        # "LOG10(" or "A1B" are not references.
        if not (nxt == "(" or nxt.isalnum() or nxt == "_"):
            c1, r1, ac1, ar1 = _parse_cell(m.group("a"))
            if m.group("b"):
                c2, r2, ac2, ar2 = _parse_cell(m.group("b"))
            else:
                c2, r2, ac2, ar2 = c1, r1, ac1, ar1
            return Ref(sheet, min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2), ac1, ar1, ac2, ar2), end
    m = RE_COL_RANGE.match(s, i)
    if m:
        a, b = m.group("a"), m.group("b")
        c1 = column_index_from_string(a.lstrip("$").upper())
        c2 = column_index_from_string(b.lstrip("$").upper())
        return Ref(sheet, min(c1, c2), 1, max(c1, c2), MAX_ROW, a.startswith("$"), True, b.startswith("$"), True), m.end()
    m = RE_ROW_RANGE.match(s, i)
    if m:
        a, b = m.group("a"), m.group("b")
        r1, r2 = int(a.lstrip("$")), int(b.lstrip("$"))
        return Ref(sheet, 1, min(r1, r2), MAX_COL, max(r1, r2), True, a.startswith("$"), True, b.startswith("$")), m.end()
    return None


def tokenize(formula: str) -> list[Tok]:
    s = formula[1:] if formula.startswith("=") else formula
    toks: list[Tok] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch in " \t\r\n":
            i += 1
            continue
        start = i
        if ch == '"':
            j = i + 1
            buf = []
            while j < n:
                if s[j] == '"':
                    if j + 1 < n and s[j + 1] == '"':
                        buf.append('"')
                        j += 2
                        continue
                    break
                buf.append(s[j])
                j += 1
            if j >= n:
                raise FormulaError("unterminated string")
            toks.append(Tok("str", "".join(buf), s[start : j + 1]))
            i = j + 1
            continue
        if ch == "#":
            m = RE_ERROR.match(s, i)
            if not m:
                raise FormulaError("bad error literal")
            toks.append(Tok("err", m.group(0), m.group(0)))
            i = m.end()
            continue
        if ch == "[":
            raise FormulaError("external or structured references are not supported")
        # Sheet-qualified reference: Sheet1!A1, 'My Sheet'!A1:B2
        m = RE_SHEET_PREFIX.match(s, i)
        if m:
            sheet = (m.group("qs") or "").replace("''", "'") or m.group("us")
            got = _read_ref(s, m.end(), sheet)
            if not got:
                raise FormulaError("bad sheet reference")
            ref, i = got
            toks.append(Tok("ref", ref, s[start:i]))
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and s[i + 1].isdigit()):
            # Row range like 3:3 must be checked before numbers.
            got = _read_ref(s, i, None) if re.match(r"\$?[0-9]+:\$?[0-9]+", s[i:]) else None
            if got:
                ref, i = got
                toks.append(Tok("ref", ref, s[start:i]))
                continue
            m = RE_NUMBER.match(s, i)
            toks.append(Tok("num", float(m.group(0)), m.group(0)))
            i = m.end()
            continue
        if ch.isalpha() or ch in "$_\\":
            got = _read_ref(s, i, None)
            if got:
                ref, i = got
                toks.append(Tok("ref", ref, s[start:i]))
                continue
            m = RE_IDENT.match(s, i)
            if not m:
                raise FormulaError(f"unexpected {ch!r}")
            word = m.group(0)
            i = m.end()
            if i < n and s[i] == "(":
                name = word.upper()
                for prefix in ("_XLFN._XLWS.", "_XLFN.", "_XLWS."):
                    if name.startswith(prefix):
                        name = name[len(prefix):]
                toks.append(Tok("func", name, word))
            elif word.upper() in ("TRUE", "FALSE"):
                toks.append(Tok("bool", word.upper() == "TRUE", word))
            else:
                toks.append(Tok("name", word, word))
            continue
        two = s[i : i + 2]
        if two in ("<=", ">=", "<>"):
            toks.append(Tok("op", two, two))
            i += 2
            continue
        if ch in "+-*/^&=<>%":
            toks.append(Tok("op", ch, ch))
            i += 1
            continue
        if ch == "(":
            toks.append(Tok("lp", ch, ch))
        elif ch == ")":
            toks.append(Tok("rp", ch, ch))
        elif ch in ",;":
            toks.append(Tok("comma", ch, ch))
        elif ch == "{":
            raise FormulaError("array constants are not supported")
        else:
            raise FormulaError(f"unexpected {ch!r}")
        i += 1
    return toks


# --------------------------------------------------------------------------- parser
# AST nodes are tuples:
#   ("num", float) ("str", s) ("bool", b) ("err", e) ("ref", Ref) ("name", s)
#   ("func", NAME, [args]) ("neg", x) ("pct", x) ("bin", op, a, b) ("empty",)

_BIN_PREC = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


class _Parser:
    def __init__(self, toks: list[Tok], names: dict[str, Ref] | None = None):
        self.t = toks
        self.i = 0
        self.names = names or {}

    def peek(self) -> Tok | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self) -> Tok:
        tok = self.peek()
        if tok is None:
            raise FormulaError("unexpected end of formula")
        self.i += 1
        return tok

    def parse(self):
        if not self.t:
            raise FormulaError("empty formula")
        node = self.expr(0)
        if self.peek() is not None:
            raise FormulaError(f"unexpected token {self.peek().text}")
        return node

    def expr(self, min_prec: int):
        left = self.unary()
        while True:
            tok = self.peek()
            if tok is None or tok.kind != "op" or tok.value not in _BIN_PREC:
                return left
            prec = _BIN_PREC[tok.value]
            if prec < min_prec:
                return left
            self.take()
            # ^ is left-associative in Excel too.
            right = self.expr(prec + 1)
            left = ("bin", tok.value, left, right)

    def unary(self):
        tok = self.peek()
        if tok is not None and tok.kind == "op" and tok.value in "+-" and len(tok.value) == 1:
            self.take()
            # Excel: negation binds tighter than ^ (=-2^2 is 4), so ^ is
            # handled by expr() after the unary has been applied.
            operand = self.unary()
            return ("neg", operand) if tok.value == "-" else operand
        node = self.primary()
        while (tok := self.peek()) is not None and tok.kind == "op" and tok.value == "%":
            self.take()
            node = ("pct", node)
        return node

    def primary(self):
        tok = self.take()
        k = tok.kind
        if k == "num":
            return ("num", tok.value)
        if k == "str":
            return ("str", tok.value)
        if k == "bool":
            return ("bool", tok.value)
        if k == "err":
            return ("err", tok.value)
        if k == "ref":
            return ("ref", tok.value)
        if k == "name":
            ref = self.names.get(tok.value.upper())
            return ("ref", ref) if ref is not None else ("name", tok.value)
        if k == "lp":
            node = self.expr(0)
            if self.take().kind != "rp":
                raise FormulaError("expected )")
            return node
        if k == "func":
            if self.take().kind != "lp":
                raise FormulaError("expected (")
            args = []
            if self.peek() is not None and self.peek().kind == "rp":
                self.take()
                return ("func", tok.value, args)
            while True:
                nxt = self.peek()
                if nxt is not None and nxt.kind in ("comma", "rp"):
                    args.append(("empty",))
                else:
                    args.append(self.expr(0))
                sep = self.take()
                if sep.kind == "rp":
                    break
                if sep.kind != "comma":
                    raise FormulaError("expected , or )")
            return ("func", tok.value, args)
        raise FormulaError(f"unexpected token {tok.text}")


@dataclass
class ParsedFormula:
    text: str
    ast: Any | None
    tokens: list[Tok]
    refs: list[Ref]
    constants: list[float]
    functions: set[str]
    error: str | None = None


# Literals that are almost never "hidden assumptions".
_TRIVIAL_CONSTANTS = {0.0, 1.0, -1.0, 100.0}
# Arguments that are structural (digits, column index, match type), not assumptions.
_STRUCTURAL_ARGS = {
    "ROUND": {1}, "ROUNDUP": {1}, "ROUNDDOWN": {1}, "VLOOKUP": {2, 3}, "HLOOKUP": {2, 3},
    "INDEX": {1, 2}, "MATCH": {2}, "OFFSET": {1, 2, 3, 4}, "LEFT": {1}, "RIGHT": {1}, "MID": {1, 2},
    "CHOOSE": {0}, "EOMONTH": {1}, "EDATE": {1}, "TEXT": {1}, "LARGE": {1}, "SMALL": {1},
}


def _walk(node, refs, consts, funcs, structural=False):
    kind = node[0]
    if kind == "num":
        if not structural and node[1] not in _TRIVIAL_CONSTANTS:
            consts.append(node[1])
    elif kind == "ref":
        refs.append(node[1])
    elif kind == "func":
        funcs.add(node[1])
        skip = _STRUCTURAL_ARGS.get(node[1], set())
        for idx, arg in enumerate(node[2]):
            _walk(arg, refs, consts, funcs, idx in skip)
    elif kind in ("neg", "pct"):
        # Percent literals like 5% are constants too; -1 is trivial.
        if kind == "pct" and node[1][0] == "num" and not structural:
            consts.append(node[1][1] / 100)
            return
        _walk(node[1], refs, consts, funcs, structural)
    elif kind == "bin":
        _walk(node[2], refs, consts, funcs, structural)
        _walk(node[3], refs, consts, funcs, structural)


def parse_formula(text: str, names: dict[str, Ref] | None = None) -> ParsedFormula:
    try:
        toks = tokenize(text)
        ast = _Parser(toks, names).parse()
    except (FormulaError, ValueError, AttributeError) as e:
        refs = _fallback_refs(text)
        return ParsedFormula(text, None, [], refs, [], set(), str(e))
    refs: list[Ref] = []
    consts: list[float] = []
    funcs: set[str] = set()
    _walk(ast, refs, consts, funcs)
    return ParsedFormula(text, ast, toks, refs, consts, funcs)


def _fallback_refs(text: str) -> list[Ref]:
    """Best-effort reference extraction when the full parser gives up."""
    out = []
    body = re.sub(r'"(?:[^"]|"")*"', '""', text)
    pattern = re.compile(rf"(?:{_SHEET})?(?P<a>{_CELL})(?::(?P<b>{_CELL}))?(?![0-9A-Za-z_(])")
    for m in pattern.finditer(body):
        sheet = (m.group("qs") or "").replace("''", "'") or m.group("us")
        try:
            c1, r1, _, _ = _parse_cell(m.group("a"))
            c2, r2 = (c1, r1)
            if m.group("b"):
                c2, r2, _, _ = _parse_cell(m.group("b"))
            out.append(Ref(sheet, min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)))
        except FormulaError:
            continue
    return out


def formula_shape(pf: ParsedFormula, col: int, row: int, own_sheet: str) -> str:
    """R1C1-like shape: identical for formulas that were filled down/right."""
    if not pf.tokens:
        return "?" + pf.text
    parts = []
    for tok in pf.tokens:
        if tok.kind != "ref":
            parts.append(tok.text.upper() if tok.kind in ("func", "name", "bool") else tok.text)
            continue
        r: Ref = tok.value
        sheet = "" if r.sheet in (None, own_sheet) else f"'{r.sheet}'!"

        def rc(c, rr, ac, ar):
            rs = f"R{rr}" if ar else f"R[{rr - row}]"
            cs = f"C{c}" if ac else f"C[{c - col}]"
            return rs + cs

        if r.is_cell:
            parts.append(sheet + rc(r.c1, r.r1, r.abs_c1, r.abs_r1))
        else:
            parts.append(sheet + rc(r.c1, r.r1, r.abs_c1, r.abs_r1) + ":" + rc(r.c2, r.r2, r.abs_c2, r.abs_r2))
    return "".join(parts)


# --------------------------------------------------------------------------- evaluator


class XLError(Exception):
    """An Excel error value (#DIV/0!, #VALUE!, ...) propagating through evaluation."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Unsupported(Exception):
    pass


class RangeVal(list):
    """Values of a range, row-major, with its shape."""

    def __init__(self, values, rows: int, cols: int):
        super().__init__(values)
        self.rows = rows
        self.cols = cols


Resolver = Callable[[Ref], Any]


def _num(v) -> float:
    if isinstance(v, XLError):
        raise v
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            raise XLError("#VALUE!")
    if isinstance(v, RangeVal):
        if len(v) == 1:
            return _num(v[0])
        raise XLError("#VALUE!")
    raise XLError("#VALUE!")


def _bool(v) -> bool:
    if isinstance(v, str):
        if v.upper() in ("TRUE", "FALSE"):
            return v.upper() == "TRUE"
        raise XLError("#VALUE!")
    return _num(v) != 0


def _flatten_nums(args) -> list[float]:
    out = []
    for a in args:
        if isinstance(a, RangeVal):
            for v in a:
                if isinstance(v, XLError):
                    raise v
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append(float(v))
        else:
            out.append(_num(a))
    return out


def _npv(rate, *flows):
    r = _num(rate)
    vals = _flatten_nums(flows)
    return sum(v / (1 + r) ** (i + 1) for i, v in enumerate(vals))


def _irr(values, guess=0.1):
    vals = _flatten_nums([values])
    r = _num(guess) if guess is not None else 0.1
    for _ in range(100):
        f = sum(v / (1 + r) ** i for i, v in enumerate(vals))
        df = sum(-i * v / (1 + r) ** (i + 1) for i, v in enumerate(vals))
        if df == 0:
            break
        nr = r - f / df
        if abs(nr - r) < 1e-10:
            return nr
        r = nr
    raise XLError("#NUM!")


def _round(x, d=0, mode="half"):
    x, d = _num(x), int(_num(d))
    m = 10 ** d
    if mode == "up":
        return math.copysign(math.ceil(abs(x) * m - 1e-9) / m, x)
    if mode == "down":
        return math.copysign(math.floor(abs(x) * m + 1e-9) / m, x)
    return math.copysign(math.floor(abs(x) * m + 0.5 + 1e-9) / m, x)


def _sumproduct(*arrays):
    arrs = [a if isinstance(a, RangeVal) else RangeVal([a], 1, 1) for a in arrays]
    n = len(arrs[0])
    if any(len(a) != n for a in arrs):
        raise XLError("#VALUE!")
    total = 0.0
    for i in range(n):
        p = 1.0
        for a in arrs:
            v = a[i]
            p *= float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
        total += p
    return total


def _count(*args):
    c = 0
    for a in args:
        vals = a if isinstance(a, RangeVal) else [a]
        c += sum(1 for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool))
    return float(c)


def _counta(*args):
    c = 0
    for a in args:
        vals = a if isinstance(a, RangeVal) else [a]
        c += sum(1 for v in vals if v not in (None, ""))
    return float(c)


def _index(rng, r, c=None):
    if not isinstance(rng, RangeVal):
        return rng
    r = int(_num(r))
    c = int(_num(c)) if c is not None else 1
    if rng.rows == 1 and c == 1 and r > 1:
        r, c = 1, r
    if r < 1 or c < 1 or r > rng.rows or c > rng.cols:
        raise XLError("#REF!")
    return rng[(r - 1) * rng.cols + (c - 1)]


def _divide(a, b):
    b = _num(b)
    if b == 0:
        raise XLError("#DIV/0!")
    return _num(a) / b


FUNCS: dict[str, Callable] = {
    "SUM": lambda *a: sum(_flatten_nums(a)),
    "AVERAGE": lambda *a: (lambda v: sum(v) / len(v) if v else _raise("#DIV/0!"))(_flatten_nums(a)),
    "MIN": lambda *a: min(_flatten_nums(a) or [0.0]),
    "MAX": lambda *a: max(_flatten_nums(a) or [0.0]),
    "PRODUCT": lambda *a: math.prod(_flatten_nums(a)),
    "COUNT": _count,
    "COUNTA": _counta,
    "ABS": lambda x: abs(_num(x)),
    "ROUND": lambda x, d=0: _round(x, d),
    "ROUNDUP": lambda x, d=0: _round(x, d, "up"),
    "ROUNDDOWN": lambda x, d=0: _round(x, d, "down"),
    "INT": lambda x: float(math.floor(_num(x))),
    "POWER": lambda x, y: _num(x) ** _num(y),
    "SQRT": lambda x: math.sqrt(_num(x)) if _num(x) >= 0 else _raise("#NUM!"),
    "EXP": lambda x: math.exp(_num(x)),
    "LN": lambda x: math.log(_num(x)) if _num(x) > 0 else _raise("#NUM!"),
    "NPV": _npv,
    "IRR": _irr,
    "SUMPRODUCT": _sumproduct,
    "INDEX": _index,
    "AND": lambda *a: all(_bool(v) for x in a for v in (x if isinstance(x, RangeVal) else [x])),
    "OR": lambda *a: any(_bool(v) for x in a for v in (x if isinstance(x, RangeVal) else [x])),
    "NOT": lambda x: not _bool(x),
}


def _raise(code):
    raise XLError(code)


def _compare(op, a, b):
    if isinstance(a, XLError):
        raise a
    if isinstance(b, XLError):
        raise b
    a = "" if a is None else a
    b = "" if b is None else b
    if isinstance(a, str) and isinstance(b, str):
        a, b = a.lower(), b.lower()
    elif isinstance(a, str) or isinstance(b, str):
        # Excel: numbers < text.
        a, b = (0, 1) if not isinstance(a, str) else (1, 0)
    else:
        a, b = _num(a), _num(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def evaluate(ast, resolve: Resolver):
    """Evaluate an AST. Raises XLError for Excel errors and Unsupported for unknown functions."""
    k = ast[0]
    if k in ("num", "str", "bool"):
        return ast[1]
    if k == "empty":
        return None
    if k == "err":
        raise XLError(ast[1])
    if k == "ref":
        return resolve(ast[1])
    if k == "name":
        raise Unsupported(f"defined name {ast[1]}")
    if k == "neg":
        return -_num(evaluate(ast[1], resolve))
    if k == "pct":
        return _num(evaluate(ast[1], resolve)) / 100
    if k == "bin":
        op = ast[1]
        a = evaluate(ast[2], resolve)
        b = evaluate(ast[3], resolve)
        if op == "+":
            return _num(a) + _num(b)
        if op == "-":
            return _num(a) - _num(b)
        if op == "*":
            return _num(a) * _num(b)
        if op == "/":
            return _divide(a, b)
        if op == "^":
            try:
                return _num(a) ** _num(b)
            except (OverflowError, ZeroDivisionError, ValueError):
                raise XLError("#NUM!")
        if op == "&":
            return f"{_text(a)}{_text(b)}"
        return _compare(op, a, b)
    if k == "func":
        name, args = ast[1], ast[2]
        if name == "IF":
            cond = _bool(evaluate(args[0], resolve))
            if cond:
                return evaluate(args[1], resolve) if len(args) > 1 else True
            return evaluate(args[2], resolve) if len(args) > 2 else False
        if name == "IFERROR":
            try:
                return evaluate(args[0], resolve)
            except XLError:
                return evaluate(args[1], resolve)
        if name == "CHOOSE":
            idx = int(_num(evaluate(args[0], resolve)))
            if idx < 1 or idx >= len(args):
                raise XLError("#VALUE!")
            return evaluate(args[idx], resolve)
        fn = FUNCS.get(name)
        if fn is None:
            raise Unsupported(f"function {name}")
        vals = [evaluate(a, resolve) for a in args]
        try:
            return fn(*vals)
        except TypeError:
            raise XLError("#VALUE!")
        except (OverflowError, ZeroDivisionError):
            raise XLError("#NUM!")
    raise Unsupported(k)


_UNPARSE_PREC = {"neg": 6, "pct": 7}


def unparse(node, own_sheet: str | None = None) -> str:
    """Render an AST back to formula text (used to describe sub-terms)."""
    k = node[0]
    if k == "num":
        return f"{node[1]:g}"
    if k == "str":
        return '"' + node[1].replace('"', '""') + '"'
    if k == "bool":
        return "TRUE" if node[1] else "FALSE"
    if k in ("err", "name"):
        return str(node[1])
    if k == "empty":
        return ""
    if k == "ref":
        r: Ref = node[1]
        if r.sheet and r.sheet != own_sheet:
            sheet = r.sheet if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\.]*", r.sheet) else "'" + r.sheet.replace("'", "''") + "'"
            return f"{sheet}!{r.a1()}"
        return r.a1()
    if k == "func":
        return f"{node[1]}({','.join(unparse(a, own_sheet) for a in node[2])})"
    if k == "neg":
        return "-" + _wrap(node[1], 6, own_sheet)
    if k == "pct":
        return _wrap(node[1], 7, own_sheet) + "%"
    if k == "bin":
        prec = _BIN_PREC[node[1]]
        return f"{_wrap(node[2], prec, own_sheet)}{node[1]}{_wrap(node[3], prec + 1, own_sheet)}"
    return "?"


def _wrap(node, prec: int, own_sheet) -> str:
    text = unparse(node, own_sheet)
    p = _BIN_PREC.get(node[1], 9) if node[0] == "bin" else _UNPARSE_PREC.get(node[0], 9)
    return f"({text})" if p < prec else text


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)
