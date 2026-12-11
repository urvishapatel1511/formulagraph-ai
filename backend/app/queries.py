"""Read-side graph queries. Every traversal here runs as Cypher in Relate."""
from __future__ import annotations

from typing import Any

from .graph_store import GraphStore, QueryLog

CELL_FIELDS = """
c.id AS id, c.key AS key, c.sheet AS sheet, c.address AS address, c.row AS row, c.col AS col,
c.kind AS kind, c.formula AS formula, c.value AS value, c.fmt AS fmt, c.source AS source,
c.label AS label, c.row_label AS row_label, c.col_label AS col_label,
c.downstream AS downstream, c.upstream AS upstream, c.direct_in AS direct_in, c.direct_out AS direct_out,
c.level AS level, c.cycle_id AS cycle_id, c.risk_score AS risk_score, c.hidden AS hidden,
c:Assumption AS is_assumption, c:Metric AS is_metric
"""

Q_NODES = f"MATCH (c:Cell) WHERE c.id IN $ids RETURN {CELL_FIELDS}"

Q_DOWN_STEP = """
MATCH (c:Cell)-[:FEEDS_INTO]->(d:Cell)
WHERE c.id IN $frontier
RETURN c.id AS src, d.id AS dst
"""

Q_UP_STEP = """
MATCH (p:Cell)-[:FEEDS_INTO]->(c:Cell)
WHERE c.id IN $frontier
RETURN p.id AS src, c.id AS dst
"""

Q_SHORTEST = """
MATCH p = SHORTEST 1 (a:Cell {id: $src})-[:FEEDS_INTO]->+(b:Cell {id: $dst})
RETURN [n IN nodes(p) | n.id] AS ids
"""

Q_RISKS_FOR = """
MATCH (k:Risk)-[:FLAGS]->(c:Cell)
WHERE c.id IN $ids
RETURN k.id AS id, k.type AS type, k.severity AS severity, k.title AS title, collect(c.id) AS cells
"""


def nodes(store: GraphStore, ids: list[str], qlog: QueryLog | None = None) -> dict[str, dict]:
    if not ids:
        return {}
    rows = store.run(Q_NODES, {"ids": list(ids)}, qlog, "fetch cell properties")
    return {r["id"]: r for r in rows}


def traverse(store: GraphStore, start: list[str], direction: str, max_depth: int = 60,
             max_nodes: int = 20000, qlog: QueryLog | None = None) -> dict[str, Any]:
    """Breadth-first expansion along FEEDS_INTO, one Cypher hop per level.

    Hop-by-hop BFS keeps work linear in the size of the reached subgraph; a
    single variable-length MATCH would enumerate every path, which explodes on
    time-series models where each month depends on the previous one.
    """
    q = Q_DOWN_STEP if direction == "down" else Q_UP_STEP
    if qlog is not None:
        qlog.add(q, f"{'downstream' if direction == 'down' else 'upstream'} BFS, one hop per level")
    depth = {s: 0 for s in start}
    parent: dict[str, str] = {}
    edges: set[tuple[str, str]] = set()
    frontier = list(start)
    level = 0
    while frontier and level < max_depth and len(depth) < max_nodes:
        level += 1
        rows = store.run(q, {"frontier": frontier})
        nxt = []
        for r in rows:
            src, dst = r["src"], r["dst"]
            edges.add((src, dst))
            new, via = (dst, src) if direction == "down" else (src, dst)
            if new not in depth:
                depth[new] = level
                parent[new] = via
                nxt.append(new)
        frontier = nxt
    return {"depth": depth, "parent": parent, "edges": edges, "levels": level, "truncated": bool(frontier)}


def shortest_path(store: GraphStore, src: str, dst: str, qlog: QueryLog | None = None) -> list[str]:
    rows = store.run(Q_SHORTEST, {"src": src, "dst": dst}, qlog, "shortest dependency path")
    return rows[0]["ids"] if rows else []


def risks_for(store: GraphStore, ids: list[str], qlog: QueryLog | None = None) -> list[dict]:
    if not ids:
        return []
    return store.run(Q_RISKS_FOR, {"ids": list(ids)}, qlog, "risks flagged on these cells")


def subgraph(store: GraphStore, result: dict, focus: list[str], limit: int = 350,
             qlog: QueryLog | None = None, must: list[str] | None = None) -> dict[str, Any]:
    """Turn a traversal result into a renderable payload, nearest cells first.

    `must` ids (e.g. the explanation chain) are always included.
    """
    depth = result["depth"]
    ordered = sorted(depth, key=lambda k: (depth[k], k))
    keep_set = {k for k in (must or []) if k in depth}
    for k in ordered:
        if len(keep_set) >= limit:
            break
        keep_set.add(k)
    keep = [k for k in ordered if k in keep_set]
    props = nodes(store, keep, qlog)
    risk_rows = risks_for(store, keep, qlog)
    risk_by_cell: dict[str, list[str]] = {}
    for r in risk_rows:
        for c in r["cells"]:
            risk_by_cell.setdefault(c, []).append(r["type"])
    out_nodes = []
    for k in keep:
        n = dict(props.get(k, {"id": k}))
        n["depth"] = depth[k]
        n["risks"] = sorted(set(risk_by_cell.get(k, [])))
        n["focus"] = k in focus
        out_nodes.append(n)
    out_edges = [{"source": a, "target": b} for a, b in result["edges"] if a in keep_set and b in keep_set]
    return {
        "nodes": out_nodes,
        "edges": out_edges,
        "total": len(depth),
        "shown": len(keep),
        "truncated": len(depth) > len(keep) or result.get("truncated", False),
    }


# ---------------------------------------------------------------- workbook level

def list_workbooks(store: GraphStore) -> list[dict]:
    return store.run(
        "MATCH (w:Workbook) RETURN w.id AS id, w.name AS name, w.filename AS filename, "
        "w.uploaded_at AS uploaded_at, w.cells AS cells, w.formulas AS formulas, w.edges AS edges "
        "ORDER BY w.uploaded_at DESC"
    )


def workbook(store: GraphStore, wb: str) -> dict | None:
    rows = store.run("MATCH (w:Workbook {id: $wb}) RETURN w {.*} AS w", {"wb": wb})
    return rows[0]["w"] if rows else None


def summary(store: GraphStore, wb: str, qlog: QueryLog | None = None) -> dict:
    p = {"wb": wb}
    w = workbook(store, wb)
    sheets = store.run(
        "MATCH (w:Workbook {id: $wb})-[:CONTAINS]->(s:Sheet) "
        "OPTIONAL MATCH (s)<-[:LOCATED_IN]-(c:Cell) "
        "RETURN s.name AS name, s.hidden AS hidden, s.index AS idx, count(c) AS cells, "
        "sum(CASE WHEN c.kind = 'formula' THEN 1 ELSE 0 END) AS formulas ORDER BY idx", p, qlog, "sheets")
    for s in sheets:
        s.pop("idx", None)
    risks = store.run(
        "MATCH (k:Risk {wb: $wb}) RETURN k.type AS type, k.severity AS severity, count(k) AS n, "
        "sum(k.cell_count) AS cells ORDER BY n DESC", p, qlog, "risk counts by type")
    metrics = store.run(
        f"MATCH (c:Metric {{wb: $wb}}) WHERE c.cycle_id = 0 AND c.source <> 'error' "
        f"WITH c ORDER BY c.upstream DESC LIMIT 8 RETURN {CELL_FIELDS}",
        p, qlog, "headline KPIs: metrics with the most upstream dependencies")
    assumptions = store.run(
        "MATCH (c:Assumption {wb: $wb}) OPTIONAL MATCH (c)-[:IMPACTS]->(m:Metric) "
        "WITH c, count(m) AS metrics ORDER BY c.downstream DESC LIMIT 8 "
        f"RETURN {CELL_FIELDS}, metrics", p, qlog, "most influential assumptions")
    spof = store.run(
        "MATCH (c:Cell {wb: $wb}) WITH c ORDER BY c.downstream DESC LIMIT 1 "
        "RETURN c.id AS id, c.key AS key, c.label AS label, c.downstream AS downstream", p, qlog)
    return {"workbook": w, "sheets": sheets, "risks": risks, "metrics": metrics,
            "assumptions": assumptions, "top_impact": spof[0] if spof else None}


def overview(store: GraphStore, wb: str, qlog: QueryLog | None = None) -> dict:
    """Line-item map: cells aggregated by (sheet, row), edges aggregated likewise."""
    p = {"wb": wb}
    items = store.run(
        "MATCH (c:Cell {wb: $wb}) WHERE c.kind <> 'text' "
        "RETURN c.sheet AS sheet, c.row AS row, head(collect(c.row_label)) AS row_label, "
        "head(collect(c.label)) AS label, count(c) AS cells, max(c.downstream) AS downstream, "
        "max(c.upstream) AS upstream, min(c.level) AS level, max(c.risk_score) AS risk_score, "
        "sum(CASE WHEN c:Assumption THEN 1 ELSE 0 END) AS assumptions, "
        "sum(CASE WHEN c:Metric THEN 1 ELSE 0 END) AS metrics, "
        "sum(CASE WHEN c.kind = 'formula' THEN 1 ELSE 0 END) AS formulas, "
        "max(c.cycle_id) AS cycle_id, max(CASE WHEN c.hidden THEN 1 ELSE 0 END) AS hidden",
        p, qlog, "aggregate cells into line items (sheet, row)")
    links = store.run(
        "MATCH (a:Cell {wb: $wb})-[:FEEDS_INTO]->(b:Cell) "
        "WHERE a.sheet <> b.sheet OR a.row <> b.row "
        "RETURN a.sheet AS s1, a.row AS r1, b.sheet AS s2, b.row AS r2, count(*) AS n",
        p, qlog, "aggregate FEEDS_INTO edges between line items")
    risk_rows = store.run(
        "MATCH (k:Risk {wb: $wb})-[:FLAGS]->(c:Cell) RETURN c.sheet AS sheet, c.row AS row, collect(DISTINCT k.type) AS types",
        p, qlog, "risks per line item")
    risk_map = {(r["sheet"], r["row"]): r["types"] for r in risk_rows}

    def lid(sheet, row):
        return f"{wb}::L::{sheet}!{row}"

    nodes_out = []
    for it in items:
        if it["formulas"] == 0 and it["assumptions"] == 0 and it["metrics"] == 0 and it["downstream"] == 0:
            continue  # unused data cells clutter the map; they still appear in risks/orphans
        kind = "metric" if it["metrics"] else "assumption" if it["assumptions"] else "formula"
        if it["formulas"] == 0 and not it["assumptions"]:
            kind = "input"
        label = it["row_label"] or it["label"]
        nodes_out.append({
            "id": lid(it["sheet"], it["row"]), "kind": "lineitem", "role": kind, "label": label,
            "sheet": it["sheet"], "row": it["row"], "cells": it["cells"], "downstream": it["downstream"],
            "upstream": it["upstream"], "level": it["level"], "risk_score": it["risk_score"],
            "cycle_id": it["cycle_id"], "hidden": bool(it["hidden"]),
            "risks": sorted(risk_map.get((it["sheet"], it["row"]), [])),
        })
    ids = {n["id"] for n in nodes_out}
    edges_out = []
    for l in links:
        s, t = lid(l["s1"], l["r1"]), lid(l["s2"], l["r2"])
        if s in ids and t in ids:
            edges_out.append({"source": s, "target": t, "weight": l["n"]})
    return {"nodes": nodes_out, "edges": edges_out, "total": len(nodes_out), "shown": len(nodes_out), "truncated": False}


def line_item_cells(store: GraphStore, wb: str, sheet: str, row: int) -> list[dict]:
    return store.run(
        f"MATCH (c:Cell {{wb: $wb}}) WHERE c.sheet = $sheet AND c.row = $row AND c.kind <> 'text' "
        f"RETURN {CELL_FIELDS} ORDER BY c.col",
        {"wb": wb, "sheet": sheet, "row": row})


def cell_detail(store: GraphStore, wb: str, key: str, qlog: QueryLog | None = None) -> dict | None:
    cid = f"{wb}::{key}"
    found = nodes(store, [cid], qlog)
    if cid not in found:
        return None
    cell = found[cid]
    pre = store.run(
        f"MATCH (c:Cell)-[:FEEDS_INTO]->(:Cell {{id: $id}}) RETURN {CELL_FIELDS} ORDER BY c.key",
        {"id": cid}, qlog, "direct precedents")
    dep = store.run(
        f"MATCH (:Cell {{id: $id}})-[:FEEDS_INTO]->(c:Cell) RETURN {CELL_FIELDS} ORDER BY c.key",
        {"id": cid}, qlog, "direct dependents")
    formula = store.run(
        "MATCH (:Cell {id: $id})-[:COMPUTED_BY]->(f:Formula) RETURN f.shape AS shape, f.cells AS cells, f.example AS example",
        {"id": cid}, qlog, "shared formula pattern")
    risks = store.run(
        "MATCH (k:Risk)-[:FLAGS]->(:Cell {id: $id}) RETURN k {.*} AS risk", {"id": cid}, qlog, "risks on this cell")
    metrics = store.run(
        "MATCH (:Cell {id: $id})-[:IMPACTS]->(m:Metric) RETURN m.key AS key, m.label AS label ORDER BY m.upstream DESC LIMIT 10",
        {"id": cid}, qlog, "KPIs this assumption impacts")
    return {"cell": cell, "precedents": pre[:50], "dependents": dep[:50],
            "precedent_count": len(pre), "dependent_count": len(dep),
            "formula_group": formula[0] if formula else None,
            "risks": [r["risk"] for r in risks], "impacts_metrics": metrics}


def list_risks(store: GraphStore, wb: str) -> list[dict]:
    return store.run(
        "MATCH (k:Risk {wb: $wb})-[:FLAGS]->(c:Cell) "
        "WITH k, collect(c.key) AS keys, collect(c.id) AS cells "
        "RETURN k {.*} AS risk, keys, cells ORDER BY k.score DESC",
        {"wb": wb})


def search(store: GraphStore, wb: str, q: str, limit: int = 20) -> list[dict]:
    return store.run(
        f"MATCH (c:Cell {{wb: $wb}}) WHERE c.kind <> 'text' AND "
        f"(toLower(c.label) CONTAINS $q OR toLower(c.key) CONTAINS $q) "
        f"WITH c ORDER BY c.upstream + c.downstream DESC LIMIT $limit RETURN {CELL_FIELDS}",
        {"wb": wb, "q": q.lower().strip(), "limit": limit})
