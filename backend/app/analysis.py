"""Graph algorithms run once at ingest, results written to Relate as properties.

This mirrors the "algorithm in write mode" pattern: strongly connected
components (circular references), topological levels, and transitive
upstream/downstream reach are computed over the whole dependency graph and
stored on each :Cell node, so interactive Cypher queries can filter and rank
by them cheaply.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

from .formula import XLError
from .workbook import Model, is_kpi_label


def strongly_connected(nodes: list[str], succ: dict[str, set[str]]) -> list[list[str]]:
    """Iterative Tarjan. Returns SCCs in topological order (sources first)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(sorted(succ.get(root, ()))))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(sorted(succ.get(w, ())))))
                    advanced = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(comp)
    out.reverse()
    return out


def _bits(mask: int):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def analyze(model: Model) -> dict[str, Any]:
    cells = model.cells
    nodes = sorted(k for k, c in cells.items() if c.kind != "text" or k in model.succ)
    comps = strongly_connected(nodes, model.succ)
    model.topo = comps

    # ---------------------------------------------------------------- values
    values: dict[str, Any] = {k: c.value for k, c in cells.items() if c.kind != "formula"}
    for comp in comps:
        todo = [k for k in comp if cells[k].kind == "formula"]
        if not todo:
            continue
        if all(cells[k].cached is not None for k in todo):
            for k in todo:
                values[k] = cells[k].cached
            continue
        model.eval_component(todo, values, model.is_cyclic(comp))
        for k in todo:
            if cells[k].cached is not None:
                values[k] = cells[k].cached
    for k in nodes:
        c = cells[k]
        if c.kind != "formula":
            c.source = "input"
            continue
        v = values.get(k)
        if c.cached is not None:
            c.source = "excel"
        elif isinstance(v, XLError):
            c.source, v = "error", v.code
        elif v is None:
            c.source = "unknown"
        else:
            c.source = "computed"
        c.value = v

    # ---------------------------------------------------- reach (bitsets)
    pos = {k: i for i, k in enumerate(k for comp in comps for k in comp)}
    comp_of = {k: ci for ci, comp in enumerate(comps) for k in comp}
    comp_bits = [sum(1 << pos[k] for k in comp) for comp in comps]

    down = [0] * len(comps)
    for ci in range(len(comps) - 1, -1, -1):
        m = comp_bits[ci]
        for k in comps[ci]:
            for s in model.succ.get(k, ()):
                sc = comp_of[s]
                if sc != ci:
                    m |= down[sc]
        down[ci] = m
    up = [0] * len(comps)
    level = [0] * len(comps)
    for ci, comp in enumerate(comps):
        m = comp_bits[ci]
        lv = 0
        for k in comp:
            for p in model.pred.get(k, ()):
                pc = comp_of[p]
                if pc != ci:
                    m |= up[pc]
                    lv = max(lv, level[pc] + 1)
        up[ci] = m
        level[ci] = lv

    order = [k for comp in comps for k in comp]
    cycle_ids: dict[str, int] = {}
    n_cycles = 0
    for ci, comp in enumerate(comps):
        if model.is_cyclic(comp):
            n_cycles += 1
            for k in comp:
                cycle_ids[k] = n_cycles

    # ------------------------------------------------ roles: assumptions & metrics
    stats: dict[str, dict[str, Any]] = {}
    for k in nodes:
        c = cells[k]
        ci = comp_of[k]
        n_down = bin(down[ci]).count("1") - (0 if k in cycle_ids else 1)
        n_up = bin(up[ci]).count("1") - (0 if k in cycle_ids else 1)
        is_input = c.kind in ("number", "bool", "date") and bool(model.succ.get(k))
        is_metric = c.kind == "formula" and (not model.succ.get(k) or is_kpi_label(c.row_label))
        stats[k] = {
            "downstream": max(n_down, 0),
            "upstream": max(n_up, 0),
            "direct_out": len(model.succ.get(k, ())),
            "direct_in": len(model.pred.get(k, ())),
            "level": level[ci],
            "cycle_id": cycle_ids.get(k, 0),
            "is_assumption": is_input,
            "is_metric": is_metric,
        }
    model.stats = stats

    metric_mask = 0
    for k, s in stats.items():
        if s["is_metric"]:
            metric_mask |= 1 << pos[k]
    impacts: list[tuple[str, str]] = []
    for k, s in stats.items():
        if s["is_assumption"]:
            for b in _bits(down[comp_of[k]] & metric_mask):
                impacts.append((k, order[b]))

    return {
        "cycles": n_cycles,
        "impacts": impacts,
        "drift": detect_drift(model),
        "formula_groups": formula_groups(model),
    }


def formula_groups(model: Model) -> dict[tuple[str, str], list[str]]:
    """Cells sharing the same R1C1 shape on a sheet were (almost always) filled from one formula."""
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for c in model.cells.values():
        if c.kind == "formula" and c.shape:
            groups[(c.sheet, c.shape)].append(c.key)
    return groups


def detect_drift(model: Model) -> list[dict[str, Any]]:
    """Find cells that break the pattern of their row or column neighbours.

    A cell is flagged when the cells on both sides of it (left/right or
    above/below) share one formula shape and the cell itself has a different
    shape, or is a typed-in number sitting in the middle of a formula run.
    """
    grid: dict[tuple[str, int, int], Any] = {}
    for c in model.cells.values():
        if c.kind in ("formula", "number"):
            grid[(c.sheet, c.row, c.col)] = c
    found: dict[str, dict[str, Any]] = {}
    for (sheet, r, col), c in grid.items():
        for axis, (a, b) in (("row", ((r, col - 1), (r, col + 1))), ("column", ((r - 1, col), (r + 1, col)))):
            left, right = grid.get((sheet, *a)), grid.get((sheet, *b))
            if not left or not right or left.kind != "formula" or right.kind != "formula":
                continue
            if left.shape != right.shape:
                continue
            # Confirm the neighbours' pattern is a real run (>= 3 cells share it).
            run = _run_length(grid, sheet, r, col, axis, left.shape)
            if run < 3:
                continue
            if c.kind == "number":
                found[c.key] = {
                    "type": "hardcoded_override",
                    "cell": c.key,
                    "expected": _a1_of(left, c),
                    "axis": axis,
                    "neighbors": [left.key, right.key],
                }
            elif c.shape != left.shape:
                found.setdefault(c.key, {
                    "type": "formula_drift",
                    "cell": c.key,
                    "formula": c.raw,
                    "expected": _a1_of(left, c),
                    "axis": axis,
                    "neighbors": [left.key, right.key],
                    "run": run,
                })
    return list(found.values())


def _run_length(grid, sheet, r, col, axis, shape) -> int:
    n = 0
    step = (0, 1) if axis == "row" else (1, 0)
    for direction in (-1, 1):
        rr, cc = r + step[0] * direction, col + step[1] * direction
        while (cell := grid.get((sheet, rr, cc))) is not None and cell.kind == "formula" and cell.shape == shape:
            n += 1
            rr += step[0] * direction
            cc += step[1] * direction
    return n


def _a1_of(neighbor, target) -> str:
    """Translate the neighbour's formula to the target's position (what it 'should' be)."""
    try:
        from openpyxl.formula.translate import Translator

        return Translator(neighbor.raw, origin=neighbor.address).translate_formula(target.address)
    except Exception:
        return neighbor.raw


def risk_weight(severity: str) -> float:
    return {"high": 3.0, "medium": 2.0, "low": 1.0}.get(severity, 1.0)


def blast_radius_score(severity: str, downstream: int) -> float:
    return round(risk_weight(severity) * (1 + math.log10(1 + downstream)), 2)


def top_constants(model: Model) -> Counter:
    """How often each hardcoded literal appears across formulas (repeated 1.12s are worse)."""
    cnt: Counter = Counter()
    for c in model.cells.values():
        if c.kind == "formula" and c.pf:
            for v in c.pf.constants:
                cnt[v] += 1
    return cnt
