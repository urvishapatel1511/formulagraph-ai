"""End-to-end: demo workbook -> Relate -> risk scan -> analyst answers."""
import os
import tempfile

import pytest

os.environ["FG_DATA_DIR"] = tempfile.mkdtemp(prefix="fg-test-")
os.environ.pop("FG_DB_PATH", None)
os.environ["LLM_PROVIDER"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def wb(client):
    r = client.post("/api/workbooks/demo")
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_summary(client, wb):
    s = client.get(f"/api/workbooks/{wb}/summary").json()
    types = {r["type"]: r["n"] for r in s["risks"]}
    assert types["circular_reference"] == 4
    assert types["formula_drift"] == 1
    assert types["hardcoded_override"] == 1
    assert types["orphan_input"] == 1
    assert types["hidden_input"] == 1
    assert types["hardcoded_constant"] >= 2
    # Starting MRR and Monthly Revenue Growth both feed the whole revenue chain.
    assert s["top_impact"]["key"] in {"Assumptions!B3", "Assumptions!B4"}
    assert s["top_impact"]["downstream"] > 400


def test_overview(client, wb):
    g = client.get(f"/api/workbooks/{wb}/graph/overview").json()
    labels = {n["label"] for n in g["nodes"]}
    assert {"Monthly Revenue Growth", "EBITDA", "Valuation"} <= labels
    assert g["edges"]


def test_trace(client, wb):
    t = client.get(f"/api/workbooks/{wb}/trace", params={"key": "DCF!B16", "direction": "up"}).json()
    assert t["upstream"] > 300
    assert any(n["key"] == "Assumptions!B4" for n in t["nodes"]) or t["truncated"]


def test_cell(client, wb):
    c = client.get(f"/api/workbooks/{wb}/cell", params={"key": "P&L!S5"}).json()
    assert any(r["type"] == "formula_drift" for r in c["risks"])


def test_ask_explain(client, wb):
    a = client.post(f"/api/workbooks/{wb}/ask", json={"question": "Why is valuation $12M?"}).json()
    assert a["intent"] == "explain"
    assert a["target"]["label"] == "Valuation"
    labels = [s["label"] for s in a["chain"]]
    assert labels[-1] == "Valuation"
    assert len(labels) >= 4
    assert a["cypher"]


def test_ask_impact(client, wb):
    a = client.post(f"/api/workbooks/{wb}/ask", json={"question": "What happens if I change Assumptions!B4 to 10%?"}).json()
    assert a["intent"] == "impact"
    assert a["facts"]["affected_cells"] > 300
    assert a["facts"]["kpi_changes"]


def test_ask_other(client, wb):
    for q, intent in [("What is the most important assumption?", "important"),
                      ("What are the highest-risk cells?", "risks"),
                      ("Which inputs impact revenue?", "drivers"),
                      ("Why is EBITDA negative?", "explain")]:
        a = client.post(f"/api/workbooks/{wb}/ask", json={"question": q}).json()
        assert a["intent"] == intent, (q, a)
        assert a["answer"]


def test_whatif(client, wb):
    r = client.post(f"/api/workbooks/{wb}/whatif", json={"key": "Assumptions!B4", "value": 0.1}).json()
    assert r["changed"] > 100


def test_cypher_console_is_read_only(client, wb):
    ok = client.post(f"/api/workbooks/{wb}/cypher", json={"query": "MATCH (c:Cell {wb: $wb}) RETURN count(c) AS n"})
    assert ok.status_code == 200 and ok.json()["rows"][0]["n"] > 0
    bad = client.post(f"/api/workbooks/{wb}/cypher", json={"query": "MATCH (c) DETACH DELETE c"})
    assert bad.status_code == 400
