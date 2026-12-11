"""Spreadsheet risk scanner.

Most detectors are Cypher queries over the dependency graph in Relate. Formula
drift needs a neighbour-by-neighbour shape comparison and comes from
analysis.detect_drift(). Every finding is written back as a (:Risk) node with
[:FLAGS] edges, and each flagged cell gets a risk_score weighted by its blast
radius (how many cells it feeds).
"""
from __future__ import annotations

import re
from typing import Any

from openpyxl.utils.cell import column_index_from_string

from .analysis import blast_radius_score, risk_weight
from .graph_store import GraphStore, QueryLog
from .ingest import node_id
from .workbook import Model

Q_CYCLES = """
MATCH (c:Cell {wb: $wb}) WHERE c.cycle_id > 0
RETURN c.cycle_id AS cycle, collect(c.id) AS cells, collect(c.key) AS keys, max(c.downstream) AS impact
ORDER BY cycle
"""

Q_CONSTANTS = """
MATCH (c:Cell {wb: $wb})-[:COMPUTED_BY]->(f:Formula)
WHERE size(c.constants) > 0
RETURN f.id AS formula, f.example AS example, f.sheet AS sheet, head(collect(c.row_label)) AS label,
       collect(c.id) AS cells, collect(c.key) AS keys, head(collect(c.constants)) AS constants,
       max(c.downstream) AS impact
ORDER BY impact DESC
"""

Q_NO_INPUT_FORMULAS = """
MATCH (c:Cell {wb: $wb, kind: 'formula'})
WHERE c.direct_in = 0 AND c.parse_error IS NULL
RETURN c.id AS id, c.key AS key, c.formula AS formula, c.label AS label, c.downstream AS impact
"""

Q_ORPHANS = """
MATCH (s:Sheet {wb: $wb})<-[:LOCATED_IN]-(:Cell:Assumption)
WITH DISTINCT s
MATCH (c:Cell {wb: $wb, kind: 'number'})-[:LOCATED_IN]->(s)
WHERE NOT EXISTS { (c)-[:FEEDS_INTO]->() } AND c.row_label <> ''
RETURN c.id AS id, c.key AS key, c.label AS label, c.value AS value
ORDER BY c.key
"""

Q_SPOF = """
MATCH (c:Assumption {wb: $wb})
WHERE c.downstream >= $threshold
OPTIONAL MATCH (c)-[:IMPACTS]->(m:Metric)
RETURN c.id AS id, c.key AS key, c.label AS label, c.downstream AS impact, c.kind AS kind,
       count(m) AS metrics
ORDER BY impact DESC
LIMIT 5
"""

Q_HIDDEN = """
MATCH (s:Sheet {wb: $wb, hidden: true})<-[:LOCATED_IN]-(c:Cell)
WHERE c.downstream > 0
RETURN s.name AS sheet, collect(c.id) AS cells, collect(c.key) AS keys, max(c.downstream) AS impact
"""

Q_BLANK = """
MATCH (b:Cell {wb: $wb, kind: 'empty'})-[:FEEDS_INTO]->(f:Cell)
RETURN b.id AS id, b.key AS key, collect(f.key)[0..5] AS used_by, b.downstream AS impact
ORDER BY impact DESC
"""

Q_ERRORS = """
MATCH (c:Cell {wb: $wb})
WHERE (c.source = 'error' OR c.kind = 'error') AND c.value <> '#CIRC!'
RETURN c.id AS id, c.key AS key, c.label AS label, c.value AS value, c.downstream AS impact
ORDER BY impact DESC
"""

Q_WRITE_RISKS = """
UNWIND $rows AS r
CREATE (k:Risk) SET k = r.props
WITH k, r
UNWIND r.cells AS cid
MATCH (c:Cell {id: cid})
CREATE (k)-[:FLAGS]->(c)
"""

Q_SCORE = """
MATCH (k:Risk {wb: $wb})-[:FLAGS]->(c:Cell)
WITH c, sum(k.weight) AS w
SET c.risk_score = w * (1 + log10(1 + c.downstream))
"""


def _fmt_const(v: float) -> str:
    return f"{v:g}"


def _cell_order(key: str):
    sheet, _, addr = key.rpartition("!")
    m = re.match(r"([A-Z]+)([0-9]+)", addr)
    if not m:
        return (sheet, 0, 0)
    return (sheet, int(m.group(2)), column_index_from_string(m.group(1)))


def _span(keys: list[str]) -> str:
    keys = sorted(keys, key=_cell_order)
    if len(keys) == 1:
        return keys[0]
    return f"{keys[0]} … {keys[-1]} ({len(keys)} cells)"


def scan(store: GraphStore, wb: str, model: Model, drift: list[dict], qlog: QueryLog | None = None) -> list[dict]:
    p = {"wb": wb}
    risks: list[dict[str, Any]] = []

    def add(rtype, severity, title, detail, recommendation, cells, impact):
        risks.append({
            "type": rtype, "severity": severity, "title": title, "detail": detail,
            "recommendation": recommendation, "cells": cells, "impact": int(impact or 0),
        })

    for r in store.run(Q_CYCLES, p, qlog, "circular references (SCC ids written at ingest)"):
        keys = sorted(r["keys"])
        loop = " → ".join(keys[:6]) + (" → …" if len(keys) > 6 else "") + f" → {keys[0]}"
        add("circular_reference", "high", f"Circular reference: {_span(keys)}",
            f"These cells depend on each other: {loop}. Excel only calculates this with iterative "
            "calculation turned on, and results may not converge.",
            "Break the loop, e.g. calculate interest on opening balances instead of closing balances.",
            r["cells"], r["impact"])

    for r in store.run(Q_CONSTANTS, p, qlog, "formulas with literal numbers, grouped by Formula pattern"):
        keys = sorted(r["keys"])
        consts = ", ".join(_fmt_const(v) for v in r["constants"])
        add("hardcoded_constant", "medium", f"Hardcoded constant {consts} in {r['label'] or keys[0]}",
            f"{r['example']} uses the literal {consts} in {_span(keys)}. Nobody reviewing the "
            "assumptions sheet will see it.",
            "Move the number to a labelled input cell and reference it.", r["cells"], r["impact"])

    for r in store.run(Q_NO_INPUT_FORMULAS, p, qlog, "formulas that reference no cells"):
        add("hardcoded_constant", "medium", f"Formula with no inputs: {r['key']}",
            f"{r['formula']} computes a fixed number. It looks like a formula but behaves like a typed value.",
            "Replace with a labelled input, or reference the cells it was derived from.", [r["id"]], r["impact"])

    for r in store.run(Q_ORPHANS, p, qlog, "inputs on assumption sheets that feed nothing"):
        add("orphan_input", "low", f"Orphan input: {r['label']} ({r['key']})",
            f"{r['label']} = {r['value']} is not used by any formula. Changing it does nothing.",
            "Delete it, or wire it into the model where it was meant to be used.", [r["id"]], 0)

    formulas = sum(1 for c in model.cells.values() if c.kind == "formula")
    threshold = max(25, int(0.5 * formulas))
    for r in store.run(Q_SPOF, {**p, "threshold": threshold}, qlog, "cells with the largest downstream reach"):
        share = round(100 * r["impact"] / max(formulas, 1))
        add("single_point_of_failure", "medium",
            f"Single point of failure: {r['label']} ({r['key']}) impacts {r['impact']} cells",
            f"{share}% of all formulas and {r['metrics']} KPI cells change when this cell changes. "
            "An error here spreads everywhere.",
            "Double-check this value, document its source, and protect the cell.", [r["id"]], r["impact"])

    for r in store.run(Q_HIDDEN, p, qlog, "hidden sheets that feed the model"):
        add("hidden_input", "medium", f"Hidden sheet '{r['sheet']}' feeds the model",
            f"{_span(sorted(r['keys']))} on a hidden sheet affect {r['impact']} cells.",
            "Unhide the sheet or move these inputs to the assumptions sheet.", r["cells"], r["impact"])

    for r in store.run(Q_BLANK, p, qlog, "references to empty cells"):
        add("blank_reference", "medium", f"Reference to empty cell {r['key']}",
            f"{', '.join(r['used_by'])} read {r['key']}, which is blank (treated as 0).",
            "Point the formula at the intended cell or fill in the input.", [r["id"]], r["impact"])

    for r in store.run(Q_ERRORS, p, qlog, "cells that evaluate to an error"):
        add("error_value", "high", f"Error value {r['value']} in {r['key']}",
            f"{r['label']} evaluates to {r['value']}, and {r['impact']} cells inherit it.",
            "Fix the formula or guard it with IFERROR only if the error is expected.", [r["id"]], r["impact"])

    for key, sheets in model.broken_refs.items():
        add("broken_reference", "high", f"Broken sheet reference in {key}",
            f"{model.cells[key].raw} refers to missing sheet(s): {', '.join(sorted(set(sheets)))}.",
            "Restore the sheet or fix the reference.", [node_id(wb, key)], model.stats[key]["downstream"])

    for d in drift:
        cell = model.cells[d["cell"]]
        impact = model.stats[d["cell"]]["downstream"]
        if d["type"] == "formula_drift":
            add("formula_drift", "high", f"Formula drift in {cell.label} ({d['cell']})",
                f"{d['formula']} breaks the pattern used by its neighbours along the {d['axis']} "
                f"({d['run']} cells). Expected {d['expected']}.",
                f"Replace with {d['expected']} if this was a copy-paste mistake.", [node_id(wb, d["cell"])], impact)
        else:
            add("hardcoded_override", "high", f"Hardcoded override in {cell.label} ({d['cell']})",
                f"A typed number ({cell.value:g}) sits in a row of formulas. Expected {d['expected']}."
                if isinstance(cell.value, (int, float)) else f"A typed value sits in a row of formulas.",
                f"Restore the formula {d['expected']}.", [node_id(wb, d["cell"])], impact)

    rows = []
    for i, r in enumerate(risks):
        props = {k: v for k, v in r.items() if k != "cells"}
        props.update({"id": f"{wb}::K{i}", "wb": wb, "weight": risk_weight(r["severity"]),
                      "score": blast_radius_score(r["severity"], r["impact"]), "cell_count": len(r["cells"])})
        r.update({"id": props["id"], "score": props["score"]})
        rows.append({"props": props, "cells": r["cells"]})

    def work(ex):
        ex("MATCH (k:Risk {wb: $wb}) DETACH DELETE k", p)
        if rows:
            ex(Q_WRITE_RISKS, {"rows": rows})
        ex(Q_SCORE, p)

    store.transaction(work)
    return risks
