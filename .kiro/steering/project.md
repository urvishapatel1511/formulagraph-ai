---
inclusion: always
---

# FormulaGraph AI: project steering

Hackathon project for the Relate by Neo4j Hackathon (theme "Context, Connected").
FormulaGraph turns an Excel workbook into a dependency graph stored in Relate and
answers "why is this number X?" and "what if I change Y?" by traversing that graph.
The graph is the product. The LLM only rewords facts produced by traversals.

## Stack and layout

- `backend/` Python 3.12, FastAPI, openpyxl, `relate-db` (embedded Relate, imported as `relate`).
  - `app/formula.py` formula tokenizer, parser, evaluator, R1C1 shapes
  - `app/workbook.py` xlsx → in-memory Model (cells, edges, labels, recalculation)
  - `app/analysis.py` SCC (cycles), levels, reach bitsets, formula drift
  - `app/ingest.py` graph schema and batched `UNWIND` writes to Relate
  - `app/risk.py` Cypher risk detectors → `(:Risk)-[:FLAGS]->(:Cell)`
  - `app/queries.py` read-side Cypher (per-hop BFS, SHORTEST paths, overview)
  - `app/analyst.py` question → intent → traversal → recalculation → answer
  - `app/graph_store.py` owns the Relate connection on one worker thread
  - `scripts/make_demo.py` builds `samples/startup_valuation.xlsx`
- `frontend/` React 18, TypeScript, Tailwind v4, Cytoscape.js + dagre, Vite.
  - `src/App.tsx` shell and state; `src/components/` UI; `src/group.ts` line-item grouping
- `docs/` demo script, Devpost text, wireframes. `README.md` has the API and schema.

## Running and testing (Windows / PowerShell)

- Use `npm.cmd`, not `npm`. The execution policy blocks `npm.ps1`.
- Python lives in `backend\.venv`. Call `.\.venv\Scripts\python.exe` directly.
- Backend: `cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000`
- Frontend: `cd frontend; npm.cmd run dev` → http://localhost:5173 (proxies `/api` to :8000)
- Tests: `cd backend; .\.venv\Scripts\python.exe -m pytest -q`
- Type check and build: `cd frontend; npm.cmd run build`
- Run uvicorn with a single worker. Relate allows one writer per database file.
- "storage locked" at startup means an old Python process still holds
  `backend/data/formulagraph.rl`. Stop that process before restarting.

## Conventions

- All graph reads go through Cypher in Relate. Don't replace traversals with Python graph code.
  The in-memory Model is only for formula recalculation.
- Use hop-by-hop BFS for traversals, not unbounded `-[:FEEDS_INTO*]->`, which explodes on
  month-to-month chains. `SHORTEST 1` is fine for single paths.
- Store `FEEDS_INTO` only (precedent → dependent). `DEPENDS_ON` is the reverse read.
- Every analyst answer must come from graph facts and show the Cypher it ran.
- Frontend uses the existing dark slate/cyan palette, the `glass` surface class, and the inline
  `Icon` component. Don't add UI libraries or icon packages.
- Keep `backend/app/main.py` route shapes stable; `frontend/src/api.ts` and `types.ts` mirror them.

## Working style

- After two failed attempts at the same thing, stop and ask the user instead of iterating.
- If the terminal stops returning output, say so and hand the user the exact commands to run.
- Report what was verified (tests, build, screenshots) separately from what was changed but not seen.
- Ask before deleting data, workbooks or files the user created, and before git commits or pushes.
- `frontend/scripts/snap.mjs` is a dev-only screenshot helper and shouldn't be committed.
