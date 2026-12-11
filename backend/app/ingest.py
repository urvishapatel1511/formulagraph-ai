"""Write a parsed workbook into Relate.

Graph model
-----------
(:Workbook)-[:CONTAINS]->(:Sheet)
(:Cell)-[:LOCATED_IN]->(:Sheet)
(:Cell)-[:FEEDS_INTO]->(:Cell)            precedent -> dependent (DEPENDS_ON is the reverse read)
(:Cell)-[:COMPUTED_BY]->(:Formula)        one Formula node per filled-down/right R1C1 pattern
(:Cell)-[:REFERENCES]->(:Range)-[:INCLUDES]->(:Cell)
(:Cell:Assumption)-[:IMPACTS]->(:Cell:Metric)   transitive reach, materialised
(:Risk)-[:FLAGS]->(:Cell)                 written by risk.scan()
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from .graph_store import GraphStore
from .workbook import Model

BATCH = 5000


def _scalar(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


def _batches(rows: list, size: int = BATCH):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def node_id(wb: str, key: str) -> str:
    return f"{wb}::{key}"


def build_rows(wb: str, model: Model, result: dict) -> dict[str, list]:
    stats = model.stats
    cells_plain, cells_assumption, cells_metric = [], [], []
    for key, s in stats.items():
        c = model.cells[key]
        row = {
            "id": node_id(wb, key),
            "wb": wb,
            "key": key,
            "sheet": c.sheet,
            "address": c.address,
            "row": c.row,
            "col": c.col,
            "kind": c.kind,
            "formula": c.raw if c.kind == "formula" else None,
            "value": _scalar(c.value),
            "fmt": c.fmt,
            "source": c.source,
            "label": c.label,
            "row_label": c.row_label,
            "col_label": c.col_label,
            "constants": list(c.pf.constants) if c.pf else [],
            "parse_error": c.pf.error if c.pf else None,
            "downstream": s["downstream"],
            "upstream": s["upstream"],
            "direct_in": s["direct_in"],
            "direct_out": s["direct_out"],
            "level": s["level"],
            "cycle_id": s["cycle_id"],
            "hidden": model.sheets[c.sheet].hidden,
            "risk_score": 0.0,
        }
        if s["is_assumption"]:
            cells_assumption.append(row)
        elif s["is_metric"]:
            cells_metric.append(row)
        else:
            cells_plain.append(row)

    feeds = [{"s": node_id(wb, a), "t": node_id(wb, b)}
             for a, targets in model.succ.items() if a in stats
             for b in targets if b in stats]

    formulas, computed_by = [], []
    for i, ((sheet, shape), members) in enumerate(sorted(result["formula_groups"].items())):
        fid = f"{wb}::F{i}"
        first = model.cells[members[0]]
        formulas.append({"id": fid, "wb": wb, "sheet": sheet, "shape": shape, "example": first.raw,
                         "example_cell": first.key, "cells": len(members)})
        computed_by.extend({"c": node_id(wb, m), "f": fid} for m in members)

    ranges, references, includes = [], [], []
    for rkey, rinfo in model.ranges.items():
        rid = f"{wb}::R::{rkey}"
        ranges.append({"id": rid, "wb": wb, "key": rkey, "sheet": rinfo.sheet, "size": len(rinfo.members)})
        includes.extend({"r": rid, "c": node_id(wb, m)} for m in rinfo.members if m in stats)
    for ckey, rkeys in model.cell_ranges.items():
        references.extend({"c": node_id(wb, ckey), "r": f"{wb}::R::{rk}"} for rk in rkeys)

    impacts = [{"a": node_id(wb, a), "m": node_id(wb, m)} for a, m in result["impacts"]]
    sheets = [{"id": f"{wb}::S::{s.name}", "wb": wb, "name": s.name, "index": s.index, "hidden": s.hidden,
               "max_row": s.max_row, "max_col": s.max_col} for s in model.sheets.values()]
    return {
        "cells_plain": cells_plain, "cells_assumption": cells_assumption, "cells_metric": cells_metric,
        "feeds": feeds, "formulas": formulas, "computed_by": computed_by, "ranges": ranges,
        "references": references, "includes": includes, "impacts": impacts, "sheets": sheets,
    }


def ingest(store: GraphStore, wb: str, model: Model, result: dict, filename: str) -> dict:
    rows = build_rows(wb, model, result)
    all_cells = rows["cells_plain"] + rows["cells_assumption"] + rows["cells_metric"]
    metrics = sorted((r for r in rows["cells_metric"] if r["cycle_id"] == 0 and r["source"] != "error"),
                     key=lambda r: (-r["upstream"], r["key"]))
    props = {
        "id": wb,
        "name": model.name,
        "filename": filename,
        "uploaded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "sheets": len(rows["sheets"]),
        "cells": len(all_cells),
        "formulas": sum(1 for r in all_cells if r["kind"] == "formula"),
        "edges": len(rows["feeds"]),
        "assumptions": len(rows["cells_assumption"]),
        "metrics": len(rows["cells_metric"]),
        "cycles": result["cycles"],
        "headline": metrics[0]["id"] if metrics else None,
        "had_cached_values": model.had_cached_values,
    }

    def work(ex):
        ex("CREATE (w:Workbook) SET w = $props", {"props": props})
        ex("UNWIND $rows AS r CREATE (s:Sheet) SET s = r", {"rows": rows["sheets"]})
        ex("MATCH (w:Workbook {id: $wb}) MATCH (s:Sheet {wb: $wb}) CREATE (w)-[:CONTAINS]->(s)", {"wb": wb})
        for label, key in (("Cell", "cells_plain"), ("Cell:Assumption", "cells_assumption"), ("Cell:Metric", "cells_metric")):
            for b in _batches(rows[key]):
                ex(f"UNWIND $rows AS r CREATE (c:{label}) SET c = r", {"rows": b})
        ex("MATCH (s:Sheet {wb: $wb}) MATCH (c:Cell {wb: $wb}) WHERE c.sheet = s.name "
           "CREATE (c)-[:LOCATED_IN]->(s)", {"wb": wb})
        for b in _batches(rows["feeds"]):
            ex("UNWIND $rows AS r MATCH (a:Cell {id: r.s}) MATCH (b:Cell {id: r.t}) "
               "CREATE (a)-[:FEEDS_INTO]->(b)", {"rows": b})
        for b in _batches(rows["formulas"]):
            ex("UNWIND $rows AS r CREATE (f:Formula) SET f = r", {"rows": b})
        for b in _batches(rows["computed_by"]):
            ex("UNWIND $rows AS r MATCH (c:Cell {id: r.c}) MATCH (f:Formula {id: r.f}) "
               "CREATE (c)-[:COMPUTED_BY]->(f)", {"rows": b})
        for b in _batches(rows["ranges"]):
            ex("UNWIND $rows AS r CREATE (x:Range) SET x = r", {"rows": b})
        for b in _batches(rows["references"]):
            ex("UNWIND $rows AS r MATCH (c:Cell {id: r.c}) MATCH (x:Range {id: r.r}) "
               "CREATE (c)-[:REFERENCES]->(x)", {"rows": b})
        for b in _batches(rows["includes"]):
            ex("UNWIND $rows AS r MATCH (x:Range {id: r.r}) MATCH (c:Cell {id: r.c}) "
               "CREATE (x)-[:INCLUDES]->(c)", {"rows": b})
        for b in _batches(rows["impacts"]):
            ex("UNWIND $rows AS r MATCH (a:Cell {id: r.a}) MATCH (m:Cell {id: r.m}) "
               "CREATE (a)-[:IMPACTS]->(m)", {"rows": b})

    store.transaction(work)
    return props


def delete_workbook(store: GraphStore, wb: str) -> None:
    def work(ex):
        for label in ("Risk", "Range", "Formula", "Cell", "Sheet", "Workbook"):
            prop = "id" if label == "Workbook" else "wb"
            ex(f"MATCH (n:{label} {{{prop}: $wb}}) DETACH DELETE n", {"wb": wb})

    store.transaction(work)
