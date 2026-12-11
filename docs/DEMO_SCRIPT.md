# 2-minute demo script

Setup before recording: backend running, frontend at http://localhost:5173, browser at 1440×900 or larger. Delete old workbooks so the demo starts on the landing page.

| Time | Screen | Say |
|---|---|---|
| 0:00 | Landing page | "Every finance team has a 40-tab model nobody fully understands. When a number looks wrong, Excel's trace arrows show one hop. FormulaGraph shows the whole graph." |
| 0:10 | Click **Try the demo: startup_valuation.xlsx** | "This is a 36-month SaaS model with a DCF. In under two seconds every cell and formula reference has been written into Relate, Neo4j's embedded graph database. That's about 520 nodes and 1,070 edges." |
| 0:20 | Left panel, **Risk summary** | "The risk scan is a set of graph queries. 4 circular references, 2 hidden constants, 1 orphan assumption, a copy-paste formula drift, a typed-over formula, a hidden sheet. And one input, Starting MRR, feeds 426 cells." |
| 0:35 | Expand **Formula drift**, click it | "Gross Profit in month 18 adds COGS instead of subtracting it. We found it because its neighbours share one formula pattern, a `Formula` node in the graph, and this cell doesn't." The trace shows the 21 cells it contaminates. |
| 0:50 | Right panel, chip **Why is valuation $12M?** | "Now the AI analyst. It doesn't read the spreadsheet. It traverses it." The graph reveals the 436 upstream cells level by level, then lights up the path. |
| 1:05 | Point at the chain | "Monthly Revenue Growth, MRR, Revenue, Gross Profit, EBITDA, Free Cash Flow, Terminal Value, Enterprise Value, Equity Value, Valuation: $12.55M. It also ran a sensitivity on all 16 upstream inputs. A 10% change in growth moves valuation 41%. And this number sits on top of three circular references and the drift we just saw." |
| 1:25 | Chip **What happens if Monthly Revenue Growth drops to 6%?** | "Downstream traversal: 415 cells on 4 sheets. We recalculate only those cells, and enterprise value falls 79%." |
| 1:40 | Expand **Cypher run in Relate** under the answer, then open the **Cypher** tab and run *Shortest path input → KPI* | "Every answer shows the Cypher behind it. BFS one hop per level, `SHORTEST 1` paths, `IMPACTS` edges. The graph is the product. The LLM only rewords the facts." |
| 1:55 | Back to **Model map** | "FormulaGraph AI: context, connected, for the spreadsheets that run every business." |

Backup lines if something is slow:
- Double-click any node on the model map to trace it.
- The Inspector's **What if?** box takes values like `10%`, `150k` or `0.08`.
