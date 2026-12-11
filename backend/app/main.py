from __future__ import annotations

import logging
import re
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import analyst, config, llm, queries
from .analysis import analyze
from .graph_store import GraphStore, QueryLog
from .ingest import delete_workbook, ingest, node_id
from .risk import scan
from .workbook import Model, load_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("formulagraph")

ALLOWED_EXT = {".xlsx", ".xlsm"}
SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "startup_valuation.xlsx"

store: GraphStore | None = None
_models: dict[str, Model] = {}
_models_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_: FastAPI):
    global store
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    store = GraphStore(config.DB_PATH)
    log.info("Relate database at %s", config.DB_PATH)
    yield
    store.close()


app = FastAPI(title="FormulaGraph AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


# ---------------------------------------------------------------- helpers

def _db() -> GraphStore:
    assert store is not None
    return store


def _file_for(wb: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9\-]{1,64}", wb):
        return None
    for ext in ALLOWED_EXT:
        p = config.UPLOAD_DIR / f"{wb}{ext}"
        if p.exists():
            return p
    return None


def _model(wb: str) -> Model:
    """The in-memory model is used for recalculation; the graph lives in Relate."""
    with _models_lock:
        if wb in _models:
            return _models[wb]
    if queries.workbook(_db(), wb) is None:
        raise HTTPException(404, "workbook not found")
    path = _file_for(wb)
    if path is None:
        raise HTTPException(410, "original file is missing; re-upload the workbook")
    m = load_model(path, path.stem)
    analyze(m)
    with _models_lock:
        _models[wb] = m
    return m


def _require(wb: str) -> dict:
    w = queries.workbook(_db(), wb)
    if w is None:
        raise HTTPException(404, "workbook not found")
    return w


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "workbook"
    return f"{s}-{uuid.uuid4().hex[:6]}"


def _process(path: Path, display_name: str, filename: str) -> dict:
    wb = _slug(display_name)
    dest = config.UPLOAD_DIR / f"{wb}{path.suffix.lower()}"
    shutil.copyfile(path, dest)
    t0 = time.perf_counter()
    try:
        model = load_model(dest, display_name)
    except Exception as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, f"could not read workbook: {e}") from e
    t1 = time.perf_counter()
    result = analyze(model)
    t2 = time.perf_counter()
    props = ingest(_db(), wb, model, result, filename)
    t3 = time.perf_counter()
    risks = scan(_db(), wb, model, result["drift"])
    t4 = time.perf_counter()
    with _models_lock:
        _models[wb] = model
    timings = {"parse_ms": round((t1 - t0) * 1000), "analyze_ms": round((t2 - t1) * 1000),
               "ingest_ms": round((t3 - t2) * 1000), "risk_scan_ms": round((t4 - t3) * 1000)}
    log.info("ingested %s: %s cells, %s edges, %s", wb, props["cells"], props["edges"], timings)
    return {"id": wb, "workbook": props, "risk_count": len(risks), "timings": timings}


# ---------------------------------------------------------------- routes

@app.get("/api/health")
def health():
    return {"ok": True, "database": "relate", "llm": llm.provider_name()}


@app.get("/api/workbooks")
def list_workbooks():
    return queries.list_workbooks(_db())


@app.post("/api/workbooks")
def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "workbook.xlsx").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, "only .xlsx and .xlsm files are supported")
    tmp = config.UPLOAD_DIR / f"tmp-{uuid.uuid4().hex}{ext}"
    size = 0
    with tmp.open("wb") as out:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > config.MAX_UPLOAD_BYTES:
                out.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, f"file is larger than {config.MAX_UPLOAD_BYTES // (1 << 20)} MB")
            out.write(chunk)
    try:
        return _process(tmp, Path(name).stem, name)
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/api/workbooks/demo")
def load_demo():
    if not SAMPLE.exists():
        from scripts.make_demo import main as make_demo  # noqa: WPS433 (lazy import)

        make_demo()
    return _process(SAMPLE, "startup_valuation", SAMPLE.name)


@app.delete("/api/workbooks/{wb}")
def remove(wb: str):
    _require(wb)
    delete_workbook(_db(), wb)
    with _models_lock:
        _models.pop(wb, None)
    path = _file_for(wb)
    if path:
        path.unlink(missing_ok=True)
    return {"deleted": wb}


@app.get("/api/workbooks/{wb}/summary")
def summary(wb: str):
    _require(wb)
    qlog = QueryLog()
    out = queries.summary(_db(), wb, qlog)
    out["cypher"] = qlog
    return out


@app.get("/api/workbooks/{wb}/graph/overview")
def overview(wb: str):
    _require(wb)
    qlog = QueryLog()
    out = queries.overview(_db(), wb, qlog)
    out["cypher"] = qlog
    return out


@app.get("/api/workbooks/{wb}/lineitem")
def line_item(wb: str, sheet: str, row: int):
    _require(wb)
    return queries.line_item_cells(_db(), wb, sheet, row)


@app.get("/api/workbooks/{wb}/cell")
def cell(wb: str, key: str):
    _require(wb)
    qlog = QueryLog()
    out = queries.cell_detail(_db(), wb, key, qlog)
    if out is None:
        raise HTTPException(404, f"cell {key} not found")
    out["cypher"] = qlog
    return out


@app.get("/api/workbooks/{wb}/trace")
def trace(wb: str, key: str, direction: str = Query("both", pattern="^(up|down|both)$"),
          depth: int = Query(60, ge=1, le=200), limit: int = Query(350, ge=10, le=2000)):
    _require(wb)
    cid = node_id(wb, key)
    if not queries.nodes(_db(), [cid]):
        raise HTTPException(404, f"cell {key} not found")
    qlog = QueryLog()
    parts = []
    if direction in ("up", "both"):
        parts.append(("up", queries.traverse(_db(), [cid], "up", max_depth=depth, qlog=qlog)))
    if direction in ("down", "both"):
        parts.append(("down", queries.traverse(_db(), [cid], "down", max_depth=depth, qlog=qlog)))
    merged = {"depth": {}, "edges": set(), "truncated": False}
    for d, res in parts:
        for k, v in res["depth"].items():
            signed = -v if d == "up" else v
            if k not in merged["depth"] or abs(signed) < abs(merged["depth"][k]):
                merged["depth"][k] = signed
        merged["edges"] |= res["edges"]
        merged["truncated"] |= res["truncated"]
    # subgraph() sorts by depth; use absolute distance for "nearest first".
    signed = merged["depth"]
    merged["depth"] = {k: abs(v) for k, v in signed.items()}
    out = queries.subgraph(_db(), merged, [cid], limit=limit, qlog=qlog)
    for n in out["nodes"]:
        n["depth"] = signed.get(n["id"], 0)
    out["upstream"] = sum(1 for v in signed.values() if v < 0)
    out["downstream"] = sum(1 for v in signed.values() if v > 0)
    out["cypher"] = qlog
    return out


@app.get("/api/workbooks/{wb}/path")
def path(wb: str, src: str, dst: str):
    _require(wb)
    qlog = QueryLog()
    ids = queries.shortest_path(_db(), node_id(wb, src), node_id(wb, dst), qlog)
    return {"ids": ids, "chain": analyst.line_item_chain(_model(wb), wb, ids) if ids else [], "cypher": qlog}


@app.get("/api/workbooks/{wb}/risks")
def risks(wb: str):
    _require(wb)
    return queries.list_risks(_db(), wb)


@app.get("/api/workbooks/{wb}/search")
def search(wb: str, q: str = Query(..., min_length=1, max_length=100)):
    _require(wb)
    return queries.search(_db(), wb, q)


class AskBody(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)


@app.post("/api/workbooks/{wb}/ask")
def ask(wb: str, body: AskBody):
    _require(wb)
    return analyst.ask(_db(), wb, _model(wb), body.question)


class WhatIfBody(BaseModel):
    key: str
    value: float


@app.post("/api/workbooks/{wb}/whatif")
def what_if(wb: str, body: WhatIfBody):
    _require(wb)
    model = _model(wb)
    if body.key not in model.stats:
        raise HTTPException(404, f"cell {body.key} not found")
    qlog = QueryLog()
    res = queries.traverse(_db(), [node_id(wb, body.key)], "down", qlog=qlog)
    affected = {i.split("::", 1)[1] for i in res["depth"]}
    base = model.base_values()
    vals = model.recalculate(base, {body.key: body.value}, affected)
    changes = []
    for k in affected:
        b, a = analyst._num(base.get(k)), analyst._num(vals.get(k))
        if b != a:
            c = model.cells[k]
            changes.append({"key": k, "id": node_id(wb, k), "label": c.label, "before": b, "after": a, "fmt": c.fmt,
                            "is_metric": model.stats[k]["is_metric"],
                            "change": None if b in (None, 0) or a is None else (a - b) / abs(b)})
    changes.sort(key=lambda c: (not c["is_metric"], -abs(c["change"] or 0)))
    return {"key": body.key, "value": body.value, "affected": len(affected) - 1, "changed": len(changes),
            "changes": changes[:200], "cypher": qlog}


class CypherBody(BaseModel):
    query: str = Field(..., min_length=5, max_length=4000)
    params: dict = Field(default_factory=dict)


_WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|CALL|FOREACH|ALTER|GRANT|DENY|REVOKE)\b", re.I)


@app.post("/api/workbooks/{wb}/cypher")
def cypher(wb: str, body: CypherBody):
    """Read-only Cypher console for exploring the graph. $wb is bound automatically."""
    _require(wb)
    if _WRITE.search(body.query):
        raise HTTPException(400, "the console is read-only")
    q = body.query.strip().rstrip(";")
    if not re.search(r"\bLIMIT\s+\d+\s*$", q, re.I):
        q += " LIMIT 200"
    try:
        rows = _db().run(q, {**body.params, "wb": wb})
    except Exception as e:
        raise HTTPException(400, str(e)) from e
    return {"rows": rows[:200], "query": q}


if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
