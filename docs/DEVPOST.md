# FormulaGraph AI: Devpost submission

## Tagline
See the hidden dependency graph inside Excel.

## Inspiration
Spreadsheets run valuations, budgets and forecasts, and they fail quietly. The well-known cases, from the Reinhart–Rogoff growth paper to the London Whale VaR model, came from ordinary copy-paste and reference errors. Excel's own tools trace one hop at a time. A spreadsheet is a dependency graph, so we built a tool that treats it as one.

## What it does
Upload an `.xlsx`/`.xlsm` and FormulaGraph:

- builds the full cell dependency graph in **Relate** (cells, sheets, formula patterns, ranges, assumptions, KPIs);
- shows a **model map** of line items and lets you trace any cell upstream or downstream, revealing the traversal level by level;
- runs a **risk scanner** for circular references, hardcoded constants, orphan inputs, formula drift, hardcoded overrides, hidden-sheet inputs, blank and broken references, error values and single points of failure, and ranks the findings by blast radius;
- answers questions through an **AI analyst** that traverses the graph before it says anything. "Why is valuation $12.5M?" returns the critical path *Revenue Growth → MRR → Revenue → Gross Profit → EBITDA → FCF → Terminal Value → EV → Equity Value → Valuation*, a sensitivity ranking of every upstream input, and the risks the number depends on. "What if growth drops to 6%?" returns the 415 affected cells and recalculated KPIs;
- shows the **Cypher behind every answer** and includes a read-only Cypher console.

## How we built it
- **Parsing:** openpyxl plus our own Excel formula tokenizer, parser and evaluator, which gives exact references (including cross-sheet refs, ranges and defined names), numeric literals and an R1C1 "shape" per formula.
- **Graph algorithms at ingest:** Tarjan SCC for circular references, topological levels, transitive reach via bitsets, and drift detection by comparing formula shapes with row and column neighbours. Results are written to Relate as node properties and `IMPACTS` edges.
- **Relate:** an embedded, in-process Cypher database stored in a single `.rl` file. Batched `UNWIND` writes go in one transaction. Reads use per-hop BFS, `SHORTEST 1` quantified paths, aggregations for the model map, and `NOT EXISTS {}` subqueries for orphan detection. Risks are first-class `(:Risk)-[:FLAGS]->(:Cell)` nodes.
- **Backend:** FastAPI. The Relate connection lives on a dedicated worker thread, as its thread model requires.
- **Frontend:** React, TypeScript, Tailwind and Cytoscape.js with a dagre layout and an animated traversal path.
- **AI:** intent classification, entity resolution against line-item labels, graph traversal, recalculation, then an answer built from those facts. Gemini or OpenAI can optionally reword it but are told to use only the facts JSON.

## How Relate is used
The graph is the product. Every view comes from Cypher on Relate: the model map, traces, explanations, impact analysis, risks and the console. Relate being embedded mattered: no server to deploy, the graph sits next to the uploaded file, and a sqlite-style `connect()` made the whole pipeline a single process.

## Challenges
- **Path explosion.** In a monthly model each month depends on the previous one, so `-[:FEEDS_INTO*]->` enumerates a combinatorial number of paths. We switched to frontier-based BFS, one Cypher hop per level, which costs time linear in the subgraph reached.
- **Explanations that read like an analyst.** Shortest paths take accounting shortcuts, through the debt schedule for example. We walk back along the heaviest precedent the driver reaches, which recovers the P&L → DCF story.
- **Circular references.** We evaluate them by fixed-point iteration (like Excel's iterative calc) and report the loops that don't converge as `#CIRC!`.

## Accomplishments
- The demo model goes from upload to a fully scanned graph in about 1.2 seconds.
- Every risk in the sample model is found with no false positives. The end-to-end tests check each one.
- Answers are reproducible and auditable because they show the exact Cypher and cells they used.

## What we learned
Relationships carry the context. A cell's value is easy to read. What it depends on, and what it can break, is only visible as a graph.

## What's next
VLOOKUP/XLOOKUP evaluation, workbook version diffs ("what changed and what did it impact?"), an MCP server so agents can call `explain_cell` and `impact_of`, and an Excel add-in pane.

## Links
- Code: https://github.com/urvishapatel1511/formulagraph-ai
- Demo video: (add the YouTube link)

## Built with
python, fastapi, openpyxl, relate (neo4j), cypher, react, typescript, tailwindcss, cytoscape.js, gemini, openai
