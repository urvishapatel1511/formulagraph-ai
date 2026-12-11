## Inspiration

Spreadsheets run valuations, budgets and forecasts, and they fail quietly. Well-known failures, from the Reinhart–Rogoff growth paper to the London Whale risk model, came from ordinary copy-paste and reference mistakes. Excel's own tools show one formula, or one hop of precedents, at a time.

But a spreadsheet is really a dependency graph: every formula is an edge from the cells it reads to the cell it fills. We wanted a tool that treats it as one, so you can ask "why is this number X?" and "what breaks if I change Y?" and get an answer you can check.

## What it does

Upload an `.xlsx` or `.xlsm` file and FormulaGraph AI:

- **Builds the dependency graph in Relate.** Every cell becomes a node and every formula reference becomes a `FEEDS_INTO` edge, along with sheets, formula patterns, assumptions and KPIs. The 519-cell demo model (1,071 links) is built and scanned in under two seconds.
- **Scores model health and finds hidden errors.** Graph queries flag circular references, hardcoded constants and overrides, formula drift (copy-paste errors), orphan and hidden inputs, blank and broken references, error values and single points of failure. Each finding is ranked by how many cells it affects. In the demo, it catches a Gross Profit formula in month 18 that reads `=S3+S4` instead of `=S3-S4` and contaminates 21 cells downstream.
- **Explains any number.** Ask "Why is valuation $12M?" and the analyst walks the graph upstream: Monthly Revenue Growth → MRR → Revenue → Gross Profit → EBITDA → Free Cash Flow → Terminal Value → Enterprise Value → Equity Value → Valuation. It ranks every input by sensitivity (10% more growth means 41.5% more valuation) and lists the risks the number depends on.
- **Tests any change.** Ask "What if growth drops to 6%?" and it walks downstream, recalculates the 415 affected cells, and reports the result: enterprise value falls from $10.14M to $2.09M (−79.4%).
- **Shows its work.** Every answer lists the exact Cypher it ran in Relate, and a read-only Cypher console lets you query the graph yourself.
- **Visualises the model.** An interactive model map of line items, with traces that light up upstream, downstream or both.

## How we built it

- **Parsing:** openpyxl plus our own Excel formula tokenizer, parser and evaluator. It extracts exact references (cross-sheet references, ranges, defined names), numeric literals and an R1C1 "shape" for each formula, so copy-paste patterns can be compared.
- **Analysis at ingest:** Tarjan's algorithm finds strongly connected components (circular references), plus topological levels, transitive reach computed with bitsets, and formula-drift detection by comparing each formula's shape with its row and column neighbours.
- **Relate as the graph store:** an embedded, in-process Cypher database in a single `.rl` file. The graph is written with batched `UNWIND` statements in one transaction. Reads use hop-by-hop BFS, `SHORTEST 1` paths, aggregations for the model map and `NOT EXISTS {}` subqueries for orphan inputs. Risks are first-class `(:Risk)-[:FLAGS]->(:Cell)` nodes, so they can be queried like everything else.
- **Backend:** Python and FastAPI. The Relate connection lives on one dedicated worker thread, as its thread model requires.
- **Frontend:** React, TypeScript, Tailwind CSS and Cytoscape.js with a dagre layout and an animated traversal path.
- **AI analyst:** question → intent classification → entity resolution against line-item labels → graph traversal in Relate → recalculation → answer built only from those facts. Gemini or OpenAI can optionally reword the answer, but only from the facts JSON. The graph is the product; the LLM never invents a number.

## Challenges we ran into

- **Path explosion.** In a monthly model each month depends on the previous one, so an unbounded `-[:FEEDS_INTO*]->` query enumerates a combinatorial number of paths and never finishes. We switched to frontier-based BFS, one Cypher hop per level, which costs time linear in the part of the graph reached.
- **Explanations that read like an analyst would tell them.** The shortest path from an input to a KPI often takes an accounting shortcut, for example through the debt schedule. We instead walk back along the heaviest precedent at each step, which recovers the story an analyst expects: P&L → cash flow → DCF.
- **Circular references.** Real models contain intentional loops (interest depends on debt, debt depends on interest). We evaluate them by fixed-point iteration, like Excel's iterative calculation, and report only the loops that don't converge.
- **Thread model.** Relate allows one writer per database file and expects one connection thread, so all graph access goes through a single worker thread behind the FastAPI routes.

## Accomplishments that we're proud of

- Upload to a fully scanned, queryable graph in under two seconds for the demo model.
- Every planted error in the sample model is found with no false positives, and end-to-end tests check each one.
- Every answer is reproducible and auditable: it shows the exact Cypher and the cells it used.
- A what-if that recalculates hundreds of dependent cells and explains the impact in plain language, without a spreadsheet engine.

## What we learned

Relationships carry the context. A cell's value is easy to read; what it depends on, and what it can break, only becomes visible as a graph. We also learned how much an embedded graph database simplifies a project like this: no server to deploy, the graph sits next to the uploaded file, and a sqlite-style `connect()` kept the whole pipeline in one process. Finally, keeping the LLM limited to rewording graph facts made the answers trustworthy and easy to verify.

## What's next for FormulaGraph AI

- Evaluating lookup functions such as VLOOKUP and XLOOKUP.
- Workbook version diffs: "what changed between these two files, and what did it affect?"
- An MCP server so AI agents can call tools like `explain_cell` and `impact_of` directly.
- An Excel add-in pane, so analysts get the graph view without leaving Excel.
