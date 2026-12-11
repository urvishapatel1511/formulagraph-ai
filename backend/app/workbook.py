"""Load an .xlsx/.xlsm file into an in-memory dependency model.

The model is the input to the Relate ingest (see graph_store.ingest) and is also
kept around to recalculate values for what-if questions.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter, range_boundaries

from .formula import (
    ParsedFormula,
    RangeVal,
    Ref,
    Unsupported,
    XLError,
    evaluate,
    formula_shape,
    parse_formula,
)

# Ranges larger than this are linked to the cells that actually exist in them
# instead of iterating every coordinate.
_DENSE_RANGE_LIMIT = 5000

KPI_WORDS = re.compile(
    r"\b(total|valuation|enterprise value|equity value|npv|irr|ebitda|ebit|net income|"
    r"free cash flow|fcf|profit|margin|revenue|cash balance|share price)\b",
    re.I,
)


@dataclass
class CellInfo:
    key: str  # "Sheet!B7"
    sheet: str
    col: int
    row: int
    kind: str  # formula | number | text | bool | date | empty | error
    raw: Any = None  # constant value, or formula text
    value: Any = None  # displayed value (cached by Excel, or computed)
    pf: ParsedFormula | None = None
    shape: str | None = None
    label: str = ""
    row_label: str = ""
    col_label: str = ""
    cached: Any = None  # value Excel saved in the file, if any
    source: str = ""  # where `value` came from: input | excel | computed | error | unknown
    fmt: str = "General"  # Excel number format, used for display

    @property
    def address(self) -> str:
        return f"{get_column_letter(self.col)}{self.row}"


@dataclass
class RangeInfo:
    key: str  # "Sheet!A1:A10"
    sheet: str
    ref: Ref
    members: list[str]


@dataclass
class SheetInfo:
    name: str
    index: int
    hidden: bool
    max_row: int = 0
    max_col: int = 0


@dataclass
class Model:
    name: str
    sheets: dict[str, SheetInfo]
    cells: dict[str, CellInfo]
    succ: dict[str, set[str]]  # precedent -> dependents
    pred: dict[str, set[str]]  # dependent -> precedents
    ranges: dict[str, RangeInfo]
    cell_ranges: dict[str, set[str]]  # formula cell -> range keys it references
    broken_refs: dict[str, list[str]]  # formula cell -> unknown sheet names
    blank_refs: dict[str, list[str]]  # formula cell -> referenced empty cells
    had_cached_values: bool = False
    # Filled by analysis.analyze()
    topo: list[list[str]] = field(default_factory=list)  # SCCs in topological order
    stats: dict[str, dict[str, Any]] = field(default_factory=dict)

    # ------------------------------------------------------------ evaluation
    def _resolver(self, values: dict[str, Any], own_sheet: str):
        def resolve(ref: Ref):
            sheet = self._sheet_name(ref.sheet) if ref.sheet else own_sheet
            if sheet is None:
                raise XLError("#REF!")
            if ref.is_cell:
                v = values.get(f"{sheet}!{get_column_letter(ref.c1)}{ref.r1}")
                if isinstance(v, XLError):
                    raise v
                return v
            info = self.sheets[sheet]
            c2, r2 = min(ref.c2, max(info.max_col, ref.c1)), min(ref.r2, max(info.max_row, ref.r1))
            out = []
            for r in range(ref.r1, r2 + 1):
                for c in range(ref.c1, c2 + 1):
                    out.append(values.get(f"{sheet}!{get_column_letter(c)}{r}"))
            return RangeVal(out, r2 - ref.r1 + 1, c2 - ref.c1 + 1)

        return resolve

    def _sheet_name(self, name: str | None) -> str | None:
        if name is None:
            return None
        if name in self.sheets:
            return name
        low = name.lower()
        for s in self.sheets:
            if s.lower() == low:
                return s
        return None

    def eval_cell(self, key: str, values: dict[str, Any]) -> Any:
        cell = self.cells[key]
        if cell.kind != "formula":
            return values.get(key)
        if cell.pf is None or cell.pf.ast is None:
            raise Unsupported("unparsed formula")
        out = evaluate(cell.pf.ast, self._resolver(values, cell.sheet))
        if isinstance(out, RangeVal):
            out = out[0] if out else None
        return out

    def is_cyclic(self, comp: list[str]) -> bool:
        return len(comp) > 1 or comp[0] in self.succ.get(comp[0], ())

    def eval_component(self, todo: list[str], values: dict[str, Any], cyclic: bool) -> None:
        """Evaluate formula cells of one strongly connected component in place.

        Circular components are solved by fixed-point iteration, like Excel's
        "enable iterative calculation" (max 100 rounds, tolerance 1e-9).
        """
        rounds = 100 if cyclic else 1
        for _ in range(rounds):
            delta = 0.0
            for k in todo:
                old = values.get(k)
                try:
                    new = self.eval_cell(k, values)
                except XLError as e:
                    new = e
                except (Unsupported, RecursionError):
                    new = None
                values[k] = new
                if isinstance(new, (int, float)) and isinstance(old, (int, float)):
                    delta = max(delta, abs(new - old))
                elif type(new) is not type(old) or (not isinstance(new, XLError) and new != old):
                    delta = float("inf")
            if delta < 1e-6:
                return
        if cyclic:
            # The circular chain never settled: its numbers are meaningless.
            for k in todo:
                values[k] = XLError("#CIRC!")

    def downstream_of(self, keys) -> set[str]:
        seen = set(keys)
        stack = list(keys)
        while stack:
            for s in self.succ.get(stack.pop(), ()):
                if s not in seen:
                    seen.add(s)
                    stack.append(s)
        return seen

    def base_values(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, c in self.cells.items():
            out[k] = XLError(c.value) if c.source == "error" else c.value
        return out

    def recalculate(self, base: dict[str, Any], changes: dict[str, Any], affected: set[str]) -> dict[str, Any]:
        """Recompute `affected` formula cells after applying `changes` to inputs.

        Returns the full value map. Cells whose formula we cannot evaluate get None.
        """
        values = dict(base)
        values.update(changes)
        for comp in self.topo:
            todo = [k for k in comp if k in affected and k not in changes and self.cells[k].kind == "formula"]
            if todo:
                self.eval_component(todo, values, self.is_cyclic(comp))
        return values


def _plain(v: Any) -> Any:
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    return v


def _formula_text(v: Any) -> str | None:
    if isinstance(v, str) and v.startswith("=") and len(v) > 1:
        return v
    text = getattr(v, "text", None)  # openpyxl ArrayFormula
    if isinstance(text, str):
        return text if text.startswith("=") else "=" + text
    return None


def _defined_names(wb) -> dict[str, Ref]:
    out: dict[str, Ref] = {}
    dn = wb.defined_names
    items = dn.items() if hasattr(dn, "items") else ((d.name, d) for d in getattr(dn, "definedName", []))
    for name, d in items:
        try:
            dests = list(d.destinations)
        except Exception:
            continue
        if len(dests) != 1:
            continue
        sheet, coord = dests[0]
        try:
            c1, r1, c2, r2 = range_boundaries(coord.replace("$", ""))
        except (ValueError, TypeError):
            continue
        if None in (c1, r1, c2, r2):
            continue
        out[name.upper()] = Ref(sheet, c1, r1, c2, r2, True, True, True, True)
    return out


def load_model(path: Path, name: str) -> Model:
    wb_f = load_workbook(path, data_only=False, read_only=True)
    wb_v = load_workbook(path, data_only=True, read_only=True)
    names = _defined_names(wb_f)

    sheets: dict[str, SheetInfo] = {}
    cells: dict[str, CellInfo] = {}
    texts: dict[str, dict[int, dict[int, str]]] = {}  # sheet -> row -> col -> text
    had_cached = False

    for idx, ws in enumerate(wb_f.worksheets):
        info = SheetInfo(ws.title, idx, getattr(ws, "sheet_state", "visible") != "visible")
        sheets[ws.title] = info
        texts[ws.title] = defaultdict(dict)
        cached: dict[tuple[int, int], Any] = {}
        for row in wb_v[ws.title].iter_rows():
            for c in row:
                if getattr(c, "value", None) is not None:
                    cached[(c.row, c.column)] = c.value
        for row in ws.iter_rows():
            for c in row:
                v = getattr(c, "value", None)
                if v is None:
                    continue
                r, col = c.row, c.column
                info.max_row = max(info.max_row, r)
                info.max_col = max(info.max_col, col)
                key = f"{ws.title}!{get_column_letter(col)}{r}"
                ftext = _formula_text(v)
                if ftext:
                    cv = cached.get((r, col))
                    had_cached = had_cached or cv is not None
                    cells[key] = CellInfo(key, ws.title, col, r, "formula", ftext, _plain(cv), cached=_plain(cv))
                elif isinstance(v, bool):
                    cells[key] = CellInfo(key, ws.title, col, r, "bool", v, v)
                elif isinstance(v, (int, float)):
                    cells[key] = CellInfo(key, ws.title, col, r, "number", float(v), float(v))
                elif isinstance(v, (dt.datetime, dt.date, dt.time, dt.timedelta)):
                    cells[key] = CellInfo(key, ws.title, col, r, "date", _plain(v), _plain(v))
                elif isinstance(v, str):
                    text = v.strip()
                    if text.startswith("#") and text.endswith(("!", "?", "A")):
                        cells[key] = CellInfo(key, ws.title, col, r, "error", text, text)
                    elif text:
                        cells[key] = CellInfo(key, ws.title, col, r, "text", text, text)
                        texts[ws.title][r][col] = text
                if key in cells:
                    cells[key].fmt = getattr(c, "number_format", None) or "General"
    wb_f.close()
    wb_v.close()

    model = Model(name, sheets, cells, defaultdict(set), defaultdict(set), {}, defaultdict(set),
                  defaultdict(list), defaultdict(list), had_cached)

    # Index of existing cells per sheet for sparse range expansion.
    by_sheet: dict[str, list[CellInfo]] = defaultdict(list)
    for c in cells.values():
        by_sheet[c.sheet].append(c)

    blank_nodes: dict[str, CellInfo] = {}
    for cell in list(cells.values()):
        if cell.kind != "formula":
            continue
        cell.pf = parse_formula(cell.raw, names)
        cell.shape = formula_shape(cell.pf, cell.col, cell.row, cell.sheet)
        for ref in cell.pf.refs:
            sheet = model._sheet_name(ref.sheet) if ref.sheet else cell.sheet
            if sheet is None:
                model.broken_refs[cell.key].append(ref.sheet or "?")
                continue
            if ref.is_cell:
                target = f"{sheet}!{get_column_letter(ref.c1)}{ref.r1}"
                if target not in cells:
                    if target not in blank_nodes:
                        blank_nodes[target] = CellInfo(target, sheet, ref.c1, ref.r1, "empty")
                    model.blank_refs[cell.key].append(target)
                model.succ[target].add(cell.key)
                model.pred[cell.key].add(target)
                continue
            info = sheets[sheet]
            c2, r2 = min(ref.c2, info.max_col), min(ref.r2, info.max_row)
            rkey = f"{sheet}!{ref.a1()}"
            if rkey not in model.ranges:
                members = []
                area = max(0, c2 - ref.c1 + 1) * max(0, r2 - ref.r1 + 1)
                if area <= _DENSE_RANGE_LIMIT:
                    for rr in range(ref.r1, r2 + 1):
                        for cc in range(ref.c1, c2 + 1):
                            k = f"{sheet}!{get_column_letter(cc)}{rr}"
                            if k in cells:
                                members.append(k)
                else:
                    members = [c.key for c in by_sheet[sheet]
                               if ref.c1 <= c.col <= c2 and ref.r1 <= c.row <= r2]
                model.ranges[rkey] = RangeInfo(rkey, sheet, ref, members)
            model.cell_ranges[cell.key].add(rkey)
            # A range that contains its own formula cell becomes a self-loop,
            # which analysis reports as a circular reference (as Excel does).
            for m in model.ranges[rkey].members:
                model.succ[m].add(cell.key)
                model.pred[cell.key].add(m)
    cells.update(blank_nodes)

    # Labels: nearest text to the left (row label) and above (column header).
    col_texts: dict[str, dict[int, list[tuple[int, str]]]] = {}
    for s, rows in texts.items():
        ct: dict[int, list[tuple[int, str]]] = defaultdict(list)
        for r, cols in rows.items():
            for c, t in cols.items():
                ct[c].append((r, t))
        for lst in ct.values():
            lst.sort()
        col_texts[s] = ct

    series_rows: dict[tuple[str, int], int] = defaultdict(int)
    for c in cells.values():
        if c.kind in ("formula", "number"):
            series_rows[(c.sheet, c.row)] += 1

    for c in cells.values():
        if c.kind == "text":
            continue
        row_texts = texts[c.sheet].get(c.row, {})
        left = [col for col in row_texts if col < c.col]
        c.row_label = row_texts[max(left)] if left else ""
        above = [t for (r, t) in col_texts[c.sheet].get(c.col, []) if r < c.row]
        c.col_label = above[-1] if above else ""
        if c.row_label and series_rows[(c.sheet, c.row)] > 1 and c.col_label:
            c.label = f"{c.row_label} [{c.col_label}]"
        else:
            c.label = c.row_label or c.col_label or c.address

    return model


def is_kpi_label(label: str) -> bool:
    return bool(KPI_WORDS.search(label or ""))
