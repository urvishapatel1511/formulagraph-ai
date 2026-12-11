# FormulaGraph AI

**See the hidden dependency graph inside Excel.**

FormulaGraph turns a spreadsheet into a dependency graph stored in [Relate](https://pypi.org/project/relate-db/), the embedded graph database by Neo4j. Every cell is a node and every formula reference is a `FEEDS_INTO` edge. Root-cause questions ("why is valuation $12.6M?"), impact questions ("what if growth drops to 6%?") and the risk scan all come from traversing that graph. They don't come from reading formulas one at a time, and they don't come from an LLM guessing.

Built for the Relate by Neo4j Hackathon, theme **"Context, Connected"**.

---

## Use case

Financial models live in Excel, and their logic is hidden in thousands of formula references. When a valuation looks wrong, an analyst has to click through cells one at a time to find out why. A typed-over number in a formula row or a broken copy-paste can quietly change the headline figure, and nobody sees the chain that carries it there.

FormulaGraph makes that chain explicit. It answers three questions from the graph: *why is this number X?*, *what changes if I change Y?*, and *where is this model fragile?*

The relationships that matter:

- **Cell → cell (`FEEDS_INTO`):** every formula reference, from precedent to dependent. This is the core of root-cause and impact analysis.
- **Assumption → metric (`IMPACTS`):** which inputs reach which KPIs, stored at ingest so ranking queries stay cheap.
- **Cell → formula pattern (`COMPUTED_BY`):** groups copy-pasted formulas, so a cell that breaks the pattern stands out.
- **Cell → range → cell (`REFERENCES`, `INCLUDES`):** ranges such as `SUM(B2:B40)` as first-class nodes.
- **Cell → sheet (`LOCATED_IN`)** and **workbook → sheet (`CONTAINS`):** structure, including hidden sheets.
- **Risk → cell (`FLAGS`):** findings from the Cypher risk detectors, weighted by how many cells each flagged cell reaches downstream.

## How it uses Relate

- **Mode:** single file, `backend/data/formulagraph.rl`, opened with `relate.connect(path)` in `backend/app/graph_store.py`.
- **Why this mode:** it needs no database server, so judges can clone and run with only Python and Node. The graph sits next to the uploaded spreadsheets and survives restarts. One file is easy to commit, inspect, back up or reset. It also fits the single-process FastAPI app, which writes to Relate from one worker thread. In-memory mode would lose the graph on every restart. A directory store would also persist, but one file is simpler to ship in the repo.
- **What the graph models:** a workbook as a dependency graph. Cells, sheets, formula patterns, ranges and risk findings are nodes; formula references are `FEEDS_INTO` edges (full schema below). Every trace, explanation, what-if, risk scan and console query runs as Cypher against this file. The in-memory model is used only to recalculate formula values.

## What it does

| Feature | How the graph is used |
|---|---|
| **Upload .xlsx / .xlsm** | openpyxl reads formulas and cached values. A custom formula parser extracts precise cell and range references. |
| **Dependency graph** | Cells, sheets, formula patterns and ranges are written to Relate as nodes. References become `FEEDS_INTO` edges. |
| **Model map** | A Cypher aggregation rolls cells up into line items (sheet + row), so a 500-cell model reads as ~50 boxes. |
| **Trace any cell** | Upstream and downstream BFS in Relate, one hop per level. The graph is revealed level by level in the UI. |
| **Explain a number** | Upstream traversal, sensitivity of every upstream assumption, and the "critical path" from the top driver to the target. |
| **Impact / what-if** | Downstream traversal gives the affected cells. The formula engine recalculates only those cells and reports KPI deltas. |
| **Risk scanner** | Cypher detectors write `(:Risk)-[:FLAGS]->(:Cell)` nodes. Each flagged cell's score is weighted by its blast radius. |
| **AI Analyst** | Classifies the question, resolves the cell, traverses, and answers from the facts. It shows the Cypher it ran. An LLM (Gemini/OpenAI) can optionally reword the answer, but it never supplies facts. |
| **Cypher console** | Read-only Cypher against the live graph, with example queries. |

Risks detected: circular references, hardcoded constants (grouped by formula pattern), formulas with no inputs, orphan inputs, formula drift (copy-paste breaks), hardcoded overrides (typed numbers inside formula rows), single points of failure, hidden-sheet inputs, references to blank cells, error values, and broken sheet references.

---

## Setup and run

Requirements: Python 3.10+ and Node 18+. You don't need Docker or a database server. Relate runs inside the Python process.

```powershell
git clone https://github.com/urvishapatel1511/formulagraph-ai.git
cd formulagraph-ai

# backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python scripts/make_demo.py           # writes samples/startup_valuation.xlsx
uvicorn app.main:app --port 8000      # single worker: Relate is single-writer

# frontend (second terminal)
cd frontend
npm install
npm run dev                           # http://localhost:5173 (proxies /api to :8000)
```

Single-port option: run `npm run build` in `frontend/`. FastAPI then serves `frontend/dist` at http://localhost:8000.

Optional LLM wording: copy `backend/.env.example` to `backend/.env` and set `LLM_PROVIDER=gemini` with `GEMINI_API_KEY`, or `LLM_PROVIDER=openai` with `OPENAI_API_KEY`.

Tests (formula engine, plus an end-to-end check through Relate and the analyst):

```powershell
cd backend
python -m pytest -q
```

First result: open http://localhost:5173. The shipped store already holds the demo workbook, so the model map appears without uploading anything. Ask *"Why is valuation $12.6M?"* in the Analyst tab, or run a query in the Cypher tab. With an empty store, the landing page offers **Try the demo model** (ingests `samples/startup_valuation.xlsx`) or an `.xlsx` upload.

---

## Where the data lives

| Path | Contents |
|---|---|
| `backend/data/formulagraph.rl` | The persistent Relate store (single file). It ships with the demo workbook ingested: 519 cells and 1,071 links. |
| `backend/data/uploads/` | The spreadsheets that were ingested, kept so what-if can recalculate them. |
| `samples/startup_valuation.xlsx` | The demo workbook, built by `backend/scripts/make_demo.py`. |

To inspect the store without the UI, stop the backend first (Relate allows one writer) and run:

```python
# from the repo root, with the backend venv active
import relate
conn = relate.connect("backend/data/formulagraph.rl")
rows = conn.execute("MATCH (:Cell)-[r:FEEDS_INTO]->(:Cell) RETURN count(r) AS links").fetchall()
print([r.data() for r in rows])
conn.close()
```

While the app is running, the Cypher tab in the UI runs read-only queries against the same file.

Override the locations with `FG_DB_PATH` (store file) or `FG_DATA_DIR` (store and uploads).

---

## Architecture

```
 ┌──────────────── React + TypeScript + Tailwind + Cytoscape.js ────────────────┐
 │  Risk summary │  Graph canvas (dagre layout, live reveal) │ Analyst/Inspector │
 └───────────────────────────────────┬──────────────────────────────────────────┘
                                     │ REST /api
 ┌───────────────────────────── FastAPI (Python) ───────────────────────────────┐
 │ workbook.py   openpyxl → cells, labels, refs (formula.py parser)             │
 │ analysis.py   Tarjan SCC (cycles), topo levels, bitset reach, drift          │
 │ ingest.py     UNWIND batches → Relate (one transaction)                      │
 │ risk.py       Cypher detectors → (:Risk)-[:FLAGS]->(:Cell), risk_score       │
 │ queries.py    BFS per hop, SHORTEST paths, aggregations                      │
 │ analyst.py    intent → resolve cell → traverse → recalc → answer (+LLM)      │
 │ graph_store   one worker thread owns the Relate connection                   │
 └───────────────────────────────────┬──────────────────────────────────────────┘
                                     │ in-process
                    ┌────────────────┴────────────────┐
                    │ Relate (embedded, Cypher 25)    │  backend/data/formulagraph.rl
                    └─────────────────────────────────┘
```

Relate mode and store location are covered in [How it uses Relate](#how-it-uses-relate) and [Where the data lives](#where-the-data-lives).

Design decisions:

- **Relate is the system of record for the graph.** Every interactive view runs as Cypher: traces, paths, the model map, risks, the analyst and the console. The in-memory model is kept only for recalculation, because evaluating formulas is computation, not a graph lookup.
- **BFS one hop at a time instead of `-[:FEEDS_INTO*]->`.** Financial models are chains (month N depends on month N-1), so a variable-length match enumerates a combinatorial number of paths. Expanding a frontier per level costs time linear in the subgraph it reaches. `SHORTEST 1` is still used where a single path is needed.
- **Graph algorithms in "write mode".** SCCs, topological level and transitive reach are computed once at ingest and stored as node properties (`cycle_id`, `level`, `upstream`, `downstream`). The same is done for `IMPACTS` edges. Ranking queries then cost about as much as an index lookup.
- **Critical path, not shortest path, for explanations.** Starting from the target, the walk follows the precedent carrying the largest value at each step, among the precedents the driver reaches. The result is *Growth → MRR → Revenue → Gross Profit → EBITDA → FCF → Terminal Value → EV → Equity Value → Valuation*, where a shortest path would cut through the debt schedule.
- **The LLM is optional and can't add facts.** Answers are composed from traversal and recalculation facts. If an LLM is configured, it only rewrites that text.

---

## Folder structure

```
RelateAI/
├── backend/
│   ├── app/
│   │   ├── main.py          FastAPI routes
│   │   ├── config.py        env settings
│   │   ├── formula.py       tokenizer, parser, evaluator, R1C1 shapes
│   │   ├── workbook.py      xlsx → Model (cells, edges, labels, recalculation)
│   │   ├── analysis.py      SCC, levels, reach bitsets, drift detection
│   │   ├── graph_store.py   Relate connection on a dedicated thread
│   │   ├── ingest.py        graph schema + batched writes
│   │   ├── risk.py          Cypher risk detectors
│   │   ├── queries.py       read-side Cypher (BFS, paths, overview)
│   │   ├── analyst.py       AI analyst pipeline
│   │   └── llm.py           optional Gemini / OpenAI wording
│   ├── scripts/make_demo.py builds samples/startup_valuation.xlsx
│   ├── tests/               pytest (formula engine + end-to-end)
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── App.tsx
│       ├── api.ts, types.ts, format.ts
│       └── components/      GraphView, Sidebar, AnalystPanel, Inspector,
│                            CypherConsole, Chain, Markdown, Landing
├── samples/startup_valuation.xlsx
├── docs/                    DEMO_SCRIPT.md, DEVPOST.md, WIREFRAMES.md
└── LICENSE                  Apache-2.0
```

---

## Graph schema (Relate)

```
(:Workbook {id, name, filename, cells, formulas, edges, cycles, headline})
   -[:CONTAINS]->(:Sheet {id, wb, name, index, hidden})

(:Cell {id, wb, key, sheet, address, row, col, kind, formula, value, fmt, source,
        label, row_label, col_label, constants[], downstream, upstream,
        direct_in, direct_out, level, cycle_id, hidden, risk_score})
   extra labels: :Assumption (numeric input that feeds something)
                 :Metric     (KPI-labelled or terminal formula)

(:Cell)-[:LOCATED_IN]->(:Sheet)
(:Cell)-[:FEEDS_INTO]->(:Cell)            precedent → dependent (DEPENDS_ON = reverse read)
(:Cell)-[:COMPUTED_BY]->(:Formula {shape, example, cells})   copy-paste groups
(:Cell)-[:REFERENCES]->(:Range {key, size})-[:INCLUDES]->(:Cell)
(:Assumption)-[:IMPACTS]->(:Metric)       materialised transitive reach
(:Risk {type, severity, title, detail, recommendation, impact, score})-[:FLAGS]->(:Cell)
```

`DEPENDS_ON` isn't stored separately, because it is `FEEDS_INTO` read backwards (`<-[:FEEDS_INTO]-`). Storing both would double the edge count and give no new information.

### Key queries

```cypher
// One BFS hop (upstream). Repeated per level with the new frontier.
MATCH (p:Cell)-[:FEEDS_INTO]->(c:Cell) WHERE c.id IN $frontier
RETURN p.id AS src, c.id AS dst

// Path from an input to a KPI
MATCH p = SHORTEST 1 (a:Cell {id: $src})-[:FEEDS_INTO]->+(b:Cell {id: $dst})
RETURN [n IN nodes(p) | n.id] AS ids

// Model map: roll cells up into line items
MATCH (a:Cell {wb: $wb})-[:FEEDS_INTO]->(b:Cell)
WHERE a.sheet <> b.sheet OR a.row <> b.row
RETURN a.sheet, a.row, b.sheet, b.row, count(*) AS n

// Orphan inputs
MATCH (s:Sheet {wb: $wb})<-[:LOCATED_IN]-(:Cell:Assumption)
WITH DISTINCT s
MATCH (c:Cell {wb: $wb, kind: 'number'})-[:LOCATED_IN]->(s)
WHERE NOT EXISTS { (c)-[:FEEDS_INTO]->() } AND c.row_label <> ''
RETURN c.key, c.label

// Hidden constants, grouped by copy-paste pattern
MATCH (c:Cell {wb: $wb})-[:COMPUTED_BY]->(f:Formula)
WHERE size(c.constants) > 0
RETURN f.example, collect(c.key), max(c.downstream) AS impact

// Risk score = severity × log blast radius
MATCH (k:Risk {wb: $wb})-[:FLAGS]->(c:Cell)
WITH c, sum(k.weight) AS w
SET c.risk_score = w * (1 + log10(1 + c.downstream))
```

---

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | status, LLM provider |
| GET | `/api/workbooks` | list workbooks in Relate |
| POST | `/api/workbooks` | upload `.xlsx`/`.xlsm` (multipart `file`), returns timings |
| POST | `/api/workbooks/demo` | load `samples/startup_valuation.xlsx` |
| DELETE | `/api/workbooks/{wb}` | remove workbook graph and file |
| GET | `/api/workbooks/{wb}/summary` | counts, risk totals, KPIs, assumptions |
| GET | `/api/workbooks/{wb}/graph/overview` | line-item graph |
| GET | `/api/workbooks/{wb}/trace?key=&direction=up\|down\|both&limit=` | cell-level traversal |
| GET | `/api/workbooks/{wb}/cell?key=` | cell detail, precedents, dependents, risks |
| GET | `/api/workbooks/{wb}/lineitem?sheet=&row=` | cells in a line item |
| GET | `/api/workbooks/{wb}/path?src=&dst=` | shortest dependency path |
| GET | `/api/workbooks/{wb}/risks` | all findings, by score |
| GET | `/api/workbooks/{wb}/search?q=` | label/address search |
| POST | `/api/workbooks/{wb}/ask` | `{question}` returns answer, chain, graph, highlight, Cypher |
| POST | `/api/workbooks/{wb}/whatif` | `{key, value}` returns recalculated downstream changes |
| POST | `/api/workbooks/{wb}/cypher` | `{query}` read-only console (`$wb` bound) |

Cell keys look like `Assumptions!B4` or `P&L!S5`.

---

## Limits (honest list)

- The formula engine covers arithmetic, comparisons, `&`, and SUM, AVERAGE, MIN, MAX, COUNT, COUNTA, PRODUCT, IF, IFERROR, AND, OR, NOT, CHOOSE, INDEX, ROUND*, ABS, INT, POWER, SQRT, EXP, LN, NPV, IRR and SUMPRODUCT. For other functions the cached Excel value is shown and what-if marks those cells as unknown. Dependency edges are still extracted.
- Structured table references (`Table[Col]`), external workbook links, array constants and `INDIRECT`/`OFFSET` targets aren't resolved. The cell is still read, but its references come from a regex fallback.
- Reach bitsets are O(n²) bits. That is fine up to roughly 20–30k formula cells.
- The Relate file allows one writer, so run uvicorn with a single worker.
- The Cypher console blocks write keywords and is meant for local use. Don't expose it on a public network.

## Roadmap

1. **Now (MVP):** everything above.
2. **Next:** VLOOKUP/XLOOKUP/MATCH evaluation; resolving defined names per sheet; a diff between two versions of a workbook ("what changed and what did it impact?").
3. **Then:** an MCP server exposing `explain_cell`, `impact_of`, `risks` so coding/finance agents can query a model's graph; an Excel add-in task pane; Monte Carlo over the top-5 sensitive assumptions.
4. **Later:** multi-workbook lineage (links between files as edges), team review workflow on Risk nodes.

## License

Apache-2.0 (matches Relate). See [LICENSE](LICENSE).
