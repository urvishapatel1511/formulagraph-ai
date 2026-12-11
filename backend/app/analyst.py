"""AI Analyst: question -> graph traversal -> facts -> answer.

Pipeline
  1. classify the question (explain / impact / drivers / key assumptions / risks)
  2. resolve the cell it is about (explicit address, or label match in Relate)
  3. traverse the dependency graph in Relate (BFS, SHORTEST path, IMPACTS, Risk)
  4. recalculate with the formula engine when the question involves a change
  5. write a deterministic answer from the facts; optionally let an LLM reword it
"""
from __future__ import annotations

import re
from typing import Any

from . import llm, queries
from .formula import RangeVal, XLError, evaluate, unparse
from .graph_store import GraphStore, QueryLog
from .ingest import node_id
from .workbook import Model

STOP = {"the", "a", "an", "is", "are", "of", "in", "to", "why", "what", "which", "how", "does", "do", "i",
        "if", "my", "our", "this", "that", "it", "be", "so", "for", "and", "or", "on", "by", "me", "show",
        "cells", "cell", "change", "happens", "affect", "affects", "impact", "impacts", "value", "inputs",
        "input", "most", "important", "drive", "drives", "come", "from", "where", "much", "high", "low",
        "negative", "positive", "explain", "with", "at", "was", "were", "get", "would", "will", "up", "down"}
SYNONYMS = {
    "valuation": ["valuation", "equity", "enterprise", "value"],
    "profit": ["profit", "net", "income", "ebitda"],
    "ebitda": ["ebitda"],
    "growth": ["growth"],
    "revenue": ["revenue", "sales", "mrr"],
    "sales": ["revenue", "sales"],
    "costs": ["opex", "cost", "costs", "expense"],
    "headcount": ["headcount", "hires", "staff"],
    "cash": ["cash", "fcf"],
}
RE_ADDR = re.compile(r"(?:(?:'(?P<qs>[^']+)'|(?P<us>[A-Za-z_][\w\.&]*))!)?\$?(?P<col>[A-Za-z]{1,3})\$?(?P<row>[0-9]{1,7})\b")


# ------------------------------------------------------------------ formatting

def fmt(v: Any, f: str | None = None) -> str:
    if v is None:
        return "blank"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if not isinstance(v, (int, float)):
        return str(v)
    f = f or ""
    if "%" in f:
        return f"{v * 100:.1f}%"
    cur = "$" if "$" in f else ""
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e9:
        return f"{sign}{cur}{a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}{cur}{a / 1e6:.2f}M"
    if a >= 1e4:
        return f"{sign}{cur}{a / 1e3:.1f}K"
    if a >= 100 or float(v).is_integer():
        return f"{sign}{cur}{a:,.0f}"
    return f"{sign}{cur}{a:,.3g}"


def pct(x: float | None) -> str:
    if x is None:
        return "n/a"
    return f"{x * 100:+.1f}%"


# ------------------------------------------------------------------ intent

def classify(q: str) -> str:
    s = q.lower()
    if re.search(r"\b(risk|risky|error|errors|mistake|wrong|issue|issues|problem|audit|fragile|broken)\b", s):
        return "risks"
    if re.search(r"(most important|key assumption|most sensitive|biggest driver|matters? most|most influential|"
                 r"sensitivity|which assumption matters)", s):
        return "important"
    if re.search(r"\bwhat (does|would|will) .+ (affect|impact|change|break)\b", s) or \
       re.search(r"(what happens|what if|if i (change|increase|decrease|set|raise|lower|cut)|impact of|"
                 r"downstream|depends? on (cell )?[a-z]{1,3}[0-9])", s):
        return "impact"
    if re.search(r"(which|what) (inputs?|cells?|assumptions?|drivers?|things?) .*(affect|impact|drive|feed|influence)|"
                 r"what (drives|affects|impacts|feeds|influences)|drivers? of|inputs? (to|for)|upstream", s):
        return "drivers"
    return "explain"


def parse_change(q: str, current: Any) -> tuple[Any, str] | None:
    """Return (new_value, description) for phrases like 'to 10%', 'by -20%', 'double'."""
    s = q.lower().replace(",", "")
    num = r"(-?[0-9]*\.?[0-9]+)\s*(%|k|m|mm|bn|b)?"

    def val(n, unit):
        x = float(n)
        return {"%": x / 100, "k": x * 1e3, "m": x * 1e6, "mm": x * 1e6, "bn": x * 1e9, "b": x * 1e9}.get(unit or "", x)

    if re.search(r"\b(double|doubles|doubled)\b", s) and isinstance(current, (int, float)):
        return current * 2, "doubled"
    if re.search(r"\b(halve|halved|half)\b", s) and isinstance(current, (int, float)):
        return current / 2, "halved"
    m = re.search(rf"\b(?:to|=|equals?|becomes?|set (?:it )?(?:at|to)?)\s*\$?{num}", s)
    if m:
        return val(m.group(1), m.group(2)), f"set to {m.group(1)}{m.group(2) or ''}"
    m = re.search(rf"\b(increase[sd]?|raise[sd]?|grows?|up|rise[sd]?|decrease[sd]?|drops?|cut|reduce[sd]?|lower(?:ed)?|falls?|down)\b[^0-9\-]*(?:by\s*)?{num}", s)
    m2 = re.search(rf"(?:by|\+)\s*{num}", s)
    if (m or m2) and isinstance(current, (int, float)):
        if m:
            down = m.group(1).startswith(("decrease", "drop", "cut", "reduce", "lower", "fall", "down"))
            n, unit = m.group(2), m.group(3)
        else:
            down, n, unit = False, m2.group(1), m2.group(2)
        amount = float(n)
        if unit == "%" or unit is None and abs(amount) < 100 and "%" in s:
            factor = 1 + (-amount if down else amount) / 100
            return current * factor, f"{'-' if down else '+'}{abs(amount):g}%"
        delta = val(n, unit)
        return current + (-delta if down else delta), f"{'-' if down else '+'}{n}{unit or ''}"
    return None


# ------------------------------------------------------------------ entity resolution

def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9&]+", text.lower()) if t not in STOP]


def resolve_cell(store: GraphStore, wb: str, model: Model, q: str, prefer: str,
                 qlog: QueryLog) -> dict | None:
    # 1) explicit address like B7 or Assumptions!B4
    for m in RE_ADDR.finditer(q):
        sheet = m.group("qs") or m.group("us")
        addr = f"{m.group('col').upper()}{m.group('row')}"
        sheets = [model._sheet_name(sheet)] if sheet else list(model.sheets)
        for s in sheets:
            if s and f"{s}!{addr}" in model.stats:
                found = queries.nodes(store, [node_id(wb, f"{s}!{addr}")], qlog)
                if found:
                    return next(iter(found.values()))
    # 2) label match over line items
    qt = set(_tokens(q))
    expanded = set(qt)
    for t in qt:
        expanded.update(SYNONYMS.get(t, []))
    if not qt:
        return None
    rows = store.run(
        "MATCH (c:Cell {wb: $wb}) WHERE c.kind <> 'text' AND c.row_label <> '' "
        "RETURN c.sheet AS sheet, c.row AS row, c.row_label AS label, max(c.upstream) AS up, "
        "max(c.downstream) AS down, sum(CASE WHEN c:Metric THEN 1 ELSE 0 END) AS metrics, "
        "sum(CASE WHEN c:Assumption THEN 1 ELSE 0 END) AS assumptions",
        {"wb": wb}, qlog, "line-item labels for entity resolution")
    best, best_score = None, 0.0
    for r in rows:
        lt = _tokens(r["label"])
        if not lt:
            continue
        direct = sum(1 for t in lt if t in qt)
        syn = sum(1 for t in lt if t in expanded and t not in qt)
        score = (direct + 0.6 * syn) / len(lt)
        if r["label"].lower() in q.lower():
            score += 0.5
        if score <= 0:
            continue
        if prefer == "metric" and r["metrics"]:
            score += 0.15
        if prefer == "assumption" and r["assumptions"]:
            score += 0.15
        score += min(r["up"] + r["down"], 1000) / 1e5  # tie-break toward connected items
        if score > best_score:
            best, best_score = r, score
    if not best or best_score < 0.45:
        return None
    cells = queries.line_item_cells(store, wb, best["sheet"], best["row"])
    if not cells:
        return None
    if prefer == "assumption":
        return max(cells, key=lambda c: (c["downstream"], -c["col"]))
    if "negative" in q.lower() or "loss" in q.lower():
        neg = [c for c in cells if isinstance(c["value"], (int, float)) and c["value"] < 0]
        if neg:
            return min(neg, key=lambda c: c["value"])
    return max(cells, key=lambda c: (c["upstream"], c["col"]))


def headline(store: GraphStore, wb: str, qlog: QueryLog) -> dict | None:
    rows = store.run(
        f"MATCH (c:Metric {{wb: $wb}}) WHERE c.cycle_id = 0 AND c.source <> 'error' "
        f"WITH c ORDER BY c.upstream DESC LIMIT 1 "
        f"RETURN {queries.CELL_FIELDS}", {"wb": wb}, qlog, "headline metric = metric with the largest upstream graph")
    return rows[0] if rows else None


# ------------------------------------------------------------------ helpers

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def sensitivity(model: Model, base: dict, inputs: list[str], targets: list[str], shock: float = 0.10) -> list[dict]:
    """Bump each input by `shock` (relative) and measure % change in each target."""
    out = []
    for key in inputs:
        v = _num(base.get(key))
        if v is None:
            continue
        new = v * (1 + shock) if v != 0 else shock
        affected = model.downstream_of([key])
        if not any(t in affected for t in targets):
            continue
        vals = model.recalculate(base, {key: new}, affected)
        effects, deltas = {}, {}
        for t in targets:
            b, a = _num(base.get(t)), _num(vals.get(t))
            effects[t] = None if b in (None, 0) or a is None else (a - b) / abs(b)
            deltas[t] = None if b is None or a is None else a - b
        out.append({"key": key, "effects": effects, "deltas": deltas})
    return out


def critical_path(model: Model, edges: set[tuple[str, str]], source: str, target: str) -> list[str]:
    """Walk back from target to source along the 'heaviest' precedent at each step.

    `edges` are the FEEDS_INTO edges returned by a Relate traversal. At each
    step we keep only precedents that the source actually reaches, and follow
    the one carrying the largest absolute value. On a valuation model this
    yields Revenue -> Gross Profit -> EBITDA -> FCF -> Terminal Value -> EV,
    where a plain shortest path would take whatever shortcut has fewest hops.
    """
    preds: dict[str, list[str]] = {}
    for a, b in edges:
        preds.setdefault(b, []).append(a)
    src_key = source.split("::", 1)[1]
    reach = {f"{target.split('::', 1)[0]}::{k}" for k in model.downstream_of([src_key])}
    path, cur, seen = [target], target, {target}
    while cur != source:
        cands = [p for p in preds.get(cur, []) if p in reach and p not in seen]
        if not cands:
            return []
        if source in cands:
            cur = source
        else:
            def weight(cid):
                k = cid.split("::", 1)[1]
                v = _num(model.cells[k].value)
                return (abs(v) if v is not None else 0.0, model.stats[k]["upstream"])

            cur = max(cands, key=weight)
        seen.add(cur)
        path.append(cur)
    return list(reversed(path))


def line_item_chain(model: Model, wb: str, ids: list[str]) -> list[dict]:
    """Collapse a cell path into line items: MRR[M1] -> MRR[M2] ... becomes one 'MRR' step."""
    steps: list[dict] = []
    for cid in ids:
        key = cid.split("::", 1)[1]
        c = model.cells[key]
        item = (c.sheet, c.row)
        label = c.row_label or c.label
        if steps and (steps[-1]["_item"] == item or steps[-1]["label"] == label):
            steps[-1].update({"key": key, "id": cid, "value": _num(c.value), "fmt": c.fmt, "cells": steps[-1]["cells"] + 1})
            continue
        steps.append({"_item": item, "label": label, "sheet": c.sheet, "key": key, "id": cid,
                      "value": _num(c.value), "fmt": c.fmt, "cells": 1})
    for s in steps:
        s.pop("_item")
    return steps


def decompose(model: Model, key: str) -> dict | None:
    """Split a formula into its top-level terms with values and labels."""
    c = model.cells.get(key)
    if not c or c.kind != "formula" or not c.pf or c.pf.ast is None:
        return None
    base = model.base_values()
    resolve = model._resolver(base, c.sheet)

    def label_of(node) -> str:
        if node[0] == "ref":
            r = node[1]
            sheet = model._sheet_name(r.sheet) if r.sheet else c.sheet
            k = f"{sheet}!{r.a1()}"
            if r.is_cell and k in model.cells:
                return model.cells[k].label
            if not r.is_cell:
                return f"range {k}"
        if node[0] == "func" and node[2] and node[2][0][0] == "ref":
            return f"{node[1]} of {label_of(node[2][0])}"
        return unparse(node, c.sheet)

    def value_of(node):
        try:
            v = evaluate(node, resolve)
            if isinstance(v, RangeVal):
                return None
            return _num(v)
        except (XLError, Exception):
            return None

    ast = c.pf.ast
    terms, op = [], None
    if ast[0] == "bin" and ast[1] in "+-":
        op = "sum"
        stack = [(ast, 1)]
        flat = []
        while stack:
            node, sign = stack.pop()
            if node[0] == "bin" and node[1] in "+-":
                stack.append((node[3], sign if node[1] == "+" else -sign))
                stack.append((node[2], sign))
            else:
                flat.append((node, sign))
        for node, sign in flat:
            terms.append({"label": label_of(node), "text": unparse(node, c.sheet), "sign": sign, "value": value_of(node)})
    elif ast[0] == "bin" and ast[1] in "*/":
        op = "product" if ast[1] == "*" else "ratio"
        for node in (ast[2], ast[3]):
            terms.append({"label": label_of(node), "text": unparse(node, c.sheet), "sign": 1, "value": value_of(node)})
    else:
        op = ast[0] if ast[0] != "func" else ast[1]
        args = ast[2] if ast[0] == "func" else [ast]
        for node in args[:6]:
            terms.append({"label": label_of(node), "text": unparse(node, c.sheet), "sign": 1, "value": value_of(node)})
    return {"op": op, "formula": c.raw, "terms": terms}


def _risk_lines(risks: list[dict], limit: int = 4) -> list[str]:
    order = {"high": 0, "medium": 1, "low": 2}
    seen, out = set(), []
    for r in sorted(risks, key=lambda r: order.get(r["severity"], 3)):
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append(f"- [{r['severity']}] {r['title']}")
        if len(out) >= limit:
            break
    return out


# ------------------------------------------------------------------ intents

def explain(store, wb, model, q, target, qlog):
    tid = target["id"]
    up = queries.traverse(store, [tid], "up", qlog=qlog)
    base = model.base_values()
    upstream_keys = [i.split("::", 1)[1] for i in up["depth"]]
    inputs = [k for k in upstream_keys if model.stats.get(k, {}).get("is_assumption")]
    sens = sensitivity(model, base, inputs, [target["key"]])
    ranked = sorted((s for s in sens if s["effects"][target["key"]] is not None),
                    key=lambda s: -abs(s["effects"][target["key"]]))
    drivers = [{"key": s["key"], "label": model.cells[s["key"]].label, "value": base.get(s["key"]),
                "fmt": model.cells[s["key"]].fmt, "effect": s["effects"][target["key"]],
                "delta": s["deltas"][target["key"]]} for s in ranked[:6]]
    chain_ids: list[str] = []
    if drivers:
        src = node_id(wb, drivers[0]["key"])
        chain_ids = critical_path(model, up["edges"], src, tid) or queries.shortest_path(store, src, tid, qlog)
    if not chain_ids:
        # Fall back to the BFS parent chain from the deepest upstream cell.
        deepest = max(up["depth"], key=lambda k: up["depth"][k])
        chain_ids = [deepest]
        node = deepest
        while node != tid:
            # parent points one hop closer to the target in upstream BFS
            node = up["parent"].get(node, tid)
            chain_ids.append(node)
    chain = line_item_chain(model, wb, chain_ids)
    graph = queries.subgraph(store, up, [tid], qlog=qlog, must=chain_ids)
    parts = decompose(model, target["key"])
    risks = [r for r in queries.risks_for(store, list(up["depth"]), qlog)]
    risk_rows = store.run("MATCH (k:Risk) WHERE k.id IN $ids RETURN k {.*} AS r",
                          {"ids": [r["id"] for r in risks]}, qlog, "risk details")
    risk_details = [r["r"] for r in risk_rows]

    value = fmt(target["value"], target["fmt"])
    lines = [f"**{target['label']}** ({target['key']}) = **{value}**, computed from "
             f"{target['upstream']} upstream cells across "
             f"{len({k.split('!')[0] for k in upstream_keys})} sheets."]
    if chain:
        lines.append("Main dependency chain: " + " → ".join(s["label"] for s in chain) + ".")
    if parts and parts["terms"]:
        terms = ", ".join(f"{'−' if t['sign'] < 0 else ''}{t['label']} ({fmt(t['value'], target['fmt'])})"
                          for t in parts["terms"][:5])
        lines.append(f"Formula `{parts['formula']}` combines: {terms}.")
        tv = _num(target["value"])
        if parts["op"] == "sum" and tv is not None and tv < 0:
            plus = [t for t in parts["terms"] if t["sign"] > 0 and t["value"] is not None]
            minus = [t for t in parts["terms"] if t["sign"] < 0 and t["value"] is not None]
            if plus and minus:
                lines.append(
                    f"It is negative because {', '.join(t['label'] for t in minus)} "
                    f"({fmt(sum(t['value'] for t in minus), target['fmt'])}) exceeds "
                    f"{', '.join(t['label'] for t in plus)} ({fmt(sum(t['value'] for t in plus), target['fmt'])}).")

    def effect_text(d):
        delta = d["delta"]
        signed = ("+" if (delta or 0) >= 0 else "") + fmt(delta, target["fmt"]) if delta is not None else "n/a"
        if d["effect"] is not None and abs(d["effect"]) <= 5:
            return f"{signed} ({pct(d['effect'])})"
        return signed

    if drivers:
        lines.append(f"Most sensitive inputs (effect of +10% on {target['label']}):")
        lines += [f"- {d['label']} ({d['key']}, {fmt(d['value'], d['fmt'])}) → {effect_text(d)}" for d in drivers[:4]]
    if risk_details:
        lines.append(f"This number depends on {len(risk_details)} flagged risk(s):")
        lines += _risk_lines(risk_details)
    facts = {"target": {k: target[k] for k in ("key", "label", "value", "formula", "upstream")},
             "chain": chain, "decomposition": parts, "sensitivity": drivers, "risks": risk_details[:8]}
    return "\n".join(lines), facts, graph, chain_ids, chain


def impact(store, wb, model, q, target, qlog):
    tid = target["id"]
    down = queries.traverse(store, [tid], "down", qlog=qlog)
    affected_ids = [i for i in down["depth"] if i != tid]
    affected_keys = {i.split("::", 1)[1] for i in down["depth"]}
    sheets = sorted({k.split("!")[0] for k in affected_keys if k != target["key"]})
    metric_rows = store.run(
        f"MATCH (c:Metric) WHERE c.id IN $ids WITH c ORDER BY c.upstream DESC RETURN {queries.CELL_FIELDS}",
        {"ids": affected_ids}, qlog, "KPIs among the affected cells")
    # Recalculate with the requested (or a default +10%) change.
    base = model.base_values()
    current = base.get(target["key"])
    change = parse_change(q, current)
    if change is None and isinstance(current, (int, float)) and not isinstance(current, bool):
        change = (current * 1.1 if current else 0.1, "+10%")
    deltas = []
    if change is not None:
        new_val, desc = change
        vals = model.recalculate(base, {target["key"]: new_val}, affected_keys)
        # Report the most meaningful KPIs: one per line item, final period.
        seen_items = set()
        for m in metric_rows:
            item = (m["sheet"], m["row"])
            if item in seen_items or m["row_label"] in seen_items or m["cycle_id"]:
                continue
            seen_items.update({item, m["row_label"]})
            b, a = _num(base.get(m["key"])), _num(vals.get(m["key"]))
            deltas.append({"key": m["key"], "label": m["label"], "before": b, "after": a, "fmt": m["fmt"],
                           "change": None if b in (None, 0) or a is None else (a - b) / abs(b)})
        deltas.sort(key=lambda d: -abs(d["change"] or 0))
    head = headline(store, wb, qlog)
    clean = [m for m in metric_rows if not m["cycle_id"] and m["source"] != "error"]
    top_metric = head if head and head["id"] in down["depth"] else (clean[0] if clean else None)
    path = []
    if top_metric:
        path = critical_path(model, down["edges"], tid, top_metric["id"]) or \
            queries.shortest_path(store, tid, top_metric["id"], qlog)
    chain = line_item_chain(model, wb, path) if path else []
    graph = queries.subgraph(store, down, [tid], qlog=qlog, must=path)

    lines = [f"Changing **{target['label']}** ({target['key']}, now {fmt(current, target['fmt'])}) "
             f"affects **{len(affected_ids)} cells** on {len(sheets)} sheet(s): {', '.join(sheets) or 'none'}."]
    if metric_rows:
        lines.append(f"{len({(m['sheet'], m['row']) for m in metric_rows})} KPI line items are downstream.")
    if chain:
        lines.append("Impact path: " + " → ".join(s["label"] for s in chain) + ".")
    if change is not None and deltas:
        lines.append(f"If it is {change[1]} ({fmt(change[0], target['fmt'])}):")
        lines += [f"- {d['label']}: {fmt(d['before'], d['fmt'])} → {fmt(d['after'], d['fmt'])} ({pct(d['change'])})"
                  for d in deltas[:6]]
    facts = {"target": {k: target[k] for k in ("key", "label", "value", "downstream")},
             "affected_cells": len(affected_ids), "sheets": sheets,
             "change": {"new_value": change[0], "description": change[1]} if change else None,
             "kpi_changes": deltas[:10], "path": chain}
    return "\n".join(lines), facts, graph, path, chain


def drivers(store, wb, model, q, target, qlog):
    tid = target["id"]
    rows = store.run(
        f"MATCH (c:Assumption)-[:IMPACTS]->(m:Cell {{id: $id}}) RETURN {queries.CELL_FIELDS}",
        {"id": tid}, qlog, "assumptions with a materialised IMPACTS edge to the target")
    up = queries.traverse(store, [tid], "up", qlog=qlog)
    if not rows:
        ids = [i for i in up["depth"] if model.stats.get(i.split("::", 1)[1], {}).get("is_assumption")]
        rows = list(queries.nodes(store, ids, qlog).values())
    base = model.base_values()
    sens = {s["key"]: s["effects"][target["key"]] for s in sensitivity(model, base, [r["key"] for r in rows], [target["key"]])}
    ranked = sorted(rows, key=lambda r: -abs(sens.get(r["key"]) or 0))
    graph = queries.subgraph(store, up, [tid], qlog=qlog, must=[r["id"] for r in ranked[:8]])
    lines = [f"**{len(rows)} inputs** feed **{target['label']}** ({target['key']} = {fmt(target['value'], target['fmt'])}), "
             f"through {target['upstream']} upstream cells. Ranked by effect of a +10% change:"]
    for r in ranked[:8]:
        lines.append(f"- {r['label']} ({r['key']}, {fmt(r['value'], r['fmt'])}) → {pct(sens.get(r['key']))}")
    zero = [r for r in ranked if not sens.get(r["key"])]
    if zero:
        lines.append(f"{len(zero)} input(s) are connected but have no measurable effect (e.g. behind a MAX/IF).")
    facts = {"target": {k: target[k] for k in ("key", "label", "value")},
             "drivers": [{"key": r["key"], "label": r["label"], "value": r["value"], "effect_10pct": sens.get(r["key"])}
                         for r in ranked[:12]]}
    highlight = [r["id"] for r in ranked[:8]] + [tid]
    return "\n".join(lines), facts, graph, highlight, []


def important(store, wb, model, q, qlog):
    target = headline(store, wb, qlog)
    rows = store.run(
        f"MATCH (c:Assumption {{wb: $wb}}) OPTIONAL MATCH (c)-[:IMPACTS]->(m:Metric) "
        f"WITH c, count(m) AS metrics RETURN {queries.CELL_FIELDS}, metrics",
        {"wb": wb}, qlog, "every assumption with the number of KPIs it reaches")
    base = model.base_values()
    sens = {}
    if target:
        sens = {s["key"]: s["effects"][target["key"]]
                for s in sensitivity(model, base, [r["key"] for r in rows], [target["key"]])}
    ranked = sorted(rows, key=lambda r: (-abs(sens.get(r["key"]) or 0), -r["downstream"]))
    top = ranked[0] if ranked else None
    lines = []
    if top and target:
        lines.append(f"The most important assumption is **{top['label']}** ({top['key']} = {fmt(top['value'], top['fmt'])}): "
                     f"a +10% change moves **{target['label']}** by **{pct(sens.get(top['key']))}**, and it feeds "
                     f"{top['downstream']} cells and {top['metrics']} KPI cells.")
        lines.append(f"Ranking by effect on {target['label']} ({fmt(target['value'], target['fmt'])}):")
        for r in ranked[:8]:
            lines.append(f"- {r['label']} ({r['key']}) → {pct(sens.get(r['key']))}, reaches {r['downstream']} cells")
    graph = {"nodes": [], "edges": []}
    highlight = []
    chain = []
    if top and target:
        res = queries.traverse(store, [top["id"]], "down", qlog=qlog)
        path = critical_path(model, res["edges"], top["id"], target["id"]) or \
            queries.shortest_path(store, top["id"], target["id"], qlog)
        chain = line_item_chain(model, wb, path)
        graph = queries.subgraph(store, res, [top["id"]], qlog=qlog, must=path)
        highlight = path
    facts = {"headline_metric": target and {k: target[k] for k in ("key", "label", "value")},
             "ranking": [{"key": r["key"], "label": r["label"], "value": r["value"], "downstream": r["downstream"],
                          "metrics": r["metrics"], "effect_10pct": sens.get(r["key"])} for r in ranked[:12]]}
    return "\n".join(lines) or "No assumptions found.", facts, graph, highlight, chain


def risky(store, wb, model, q, qlog):
    rows = store.run(
        f"MATCH (k:Risk {{wb: $wb}})-[:FLAGS]->(c:Cell) "
        f"WITH c, collect(DISTINCT k.title) AS titles, collect(DISTINCT k.severity) AS severities, "
        f"collect(DISTINCT k.type) AS types "
        f"ORDER BY c.risk_score DESC LIMIT 10 "
        f"RETURN {queries.CELL_FIELDS}, titles, severities, types",
        {"wb": wb}, qlog, "cells ranked by risk_score = severity weight × log blast radius")
    totals = store.run("MATCH (k:Risk {wb: $wb}) RETURN k.severity AS severity, count(k) AS n", {"wb": wb}, qlog)
    counts = {r["severity"]: r["n"] for r in totals}
    lines = [f"Risk scan: {counts.get('high', 0)} high, {counts.get('medium', 0)} medium, {counts.get('low', 0)} low findings. "
             "Highest-risk cells (severity weighted by how many cells they feed):"]
    for r in rows[:8]:
        lines.append(f"- {r['key']} {r['label']}: {', '.join(t.replace('_', ' ') for t in r['types'])} "
                     f"(feeds {r['downstream']} cells)")
    ids = [r["id"] for r in rows]
    res = queries.traverse(store, ids, "down", max_depth=3, qlog=qlog)
    graph = queries.subgraph(store, res, ids, limit=250, qlog=qlog)
    facts = {"counts": counts, "cells": [{"key": r["key"], "label": r["label"], "risks": r["titles"],
                                          "downstream": r["downstream"], "score": r["risk_score"]} for r in rows]}
    return "\n".join(lines), facts, graph, ids, []


def ask(store: GraphStore, wb: str, model: Model, question: str) -> dict:
    qlog = QueryLog()
    intent = classify(question)
    target = None
    if intent in ("explain", "impact", "drivers"):
        target = resolve_cell(store, wb, model, question, "assumption" if intent == "impact" else "metric", qlog)
        if target is None and intent != "impact":
            target = headline(store, wb, qlog)
        if target is None:
            return {"intent": intent, "answer": "I could not find the cell you mean. Try a cell address like "
                    "`Assumptions!B4` or a row label from the model.", "graph": None, "highlight": [],
                    "chain": [], "cypher": qlog, "facts": {}, "llm": None, "target": None}
    if intent == "explain":
        answer, facts, graph, highlight, chain = explain(store, wb, model, question, target, qlog)
    elif intent == "impact":
        answer, facts, graph, highlight, chain = impact(store, wb, model, question, target, qlog)
    elif intent == "drivers":
        answer, facts, graph, highlight, chain = drivers(store, wb, model, question, target, qlog)
    elif intent == "important":
        answer, facts, graph, highlight, chain = important(store, wb, model, question, qlog)
    else:
        answer, facts, graph, highlight, chain = risky(store, wb, model, question, qlog)
    narrated = llm.narrate(question, facts, answer)
    return {
        "intent": intent,
        "target": target,
        "answer": narrated or answer,
        "draft": answer if narrated else None,
        "facts": facts,
        "graph": graph,
        "highlight": highlight,
        "chain": chain,
        "cypher": qlog,
        "llm": llm.provider_name() if narrated else None,
    }
