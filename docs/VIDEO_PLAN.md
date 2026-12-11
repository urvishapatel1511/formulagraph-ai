# Demo video plan (target 1:50, hard limit 2:00)

Requirement (Neo4j announcement): a 1–2 minute demo video, screen share is fine.
Judging gives equal weight to: creativity, usefulness, completeness, clarity,
effective use of connected context, and use of AI / agentic capabilities.
Every scene below is tagged with the criterion it earns.

Format: real screen recording of the app for the demo (proves it works), with short
HyperFrames motion-graphic cards for the open, the "why a graph" beat and the close.
Record at 1920×1080, browser zoom 100%, demo workbook freshly loaded.

| Time | Source | On screen | Voiceover | Criterion |
|---|---|---|---|---|
| 0:00–0:08 | HyperFrames card | A 40-tab spreadsheet dissolves into nodes and edges. Title: "FormulaGraph AI. See the hidden dependency graph inside Excel." | "Every finance team runs on a spreadsheet nobody fully understands." | Clarity |
| 0:08–0:18 | HyperFrames card | Kinetic text: "=B5*1.12", "#REF!", "Row 101 is different". Excel's trace arrow shows one hop. | "When a number looks wrong, Excel shows you one hop of the story. The real story is a graph." | Usefulness |
| 0:18–0:30 | Screen | Click "Try the demo model". Model map appears; left panel shows health 33, 13 findings, "426 cells depend on Starting MRR". | "We load a 36-month startup valuation model. In about a second, 519 cells and 1,071 formula links are written into Relate, Neo4j's embedded graph database." | Use of Relate |
| 0:30–0:45 | Screen | Open Issues → Formula drift → click it. Trace shows Gross Profit month 18 and the cells it contaminates. | "The risk scan is graph queries. Four circular references, two hidden constants, an orphan assumption, and a copy-paste error: month 18 adds costs instead of subtracting them. Here's everything it contaminates." | Connected context |
| 0:45–1:10 | Screen | Click "Why is valuation $12M?". Graph reveals upstream level by level; cyan path lights up; chain timeline in the panel. | "Now ask why. The analyst doesn't read the spreadsheet, it traverses it: growth, MRR, revenue, gross profit, EBITDA, free cash flow, terminal value, valuation. A 10% change in growth moves valuation 41%, and this number sits on three circular references." | AI + connected context |
| 1:10–1:28 | Screen | Click "What happens if Monthly Revenue Growth drops to 6%?". Downstream path and KPI deltas. | "What if growth drops to 6%? 415 cells on four sheets change, we recalculate only those, and enterprise value falls 79%." | Usefulness, completeness |
| 1:28–1:42 | Screen | Expand "Cypher run in Relate" under the answer; then Cypher tab → "Shortest path input → KPI" → Run. | "Nothing is guessed. Every answer shows the Cypher it ran in Relate. The language model only rewords facts the graph produced." | Use of AI (trustworthy), Relate |
| 1:42–1:50 | HyperFrames card | Logo, tagline, github.com/urvishapatel1511/formulagraph-ai, "Built on Relate by Neo4j". | "FormulaGraph AI. Context, connected, for the spreadsheets that run every business." | Clarity |

## Production notes

- Voice: record your own voice (clearest and free), or generate a voiceover with the
  HyperFrames `media-use` skill (may need a HeyGen account). Keep music low, under the voice.
- Cut every wait. The graph reveal animation is ~2 s; trim loading gaps in the edit.
- Show the cursor and click deliberately; zoom the recording in on the answer panel
  for the chain and the Cypher so they're readable on a phone.
- Upload to YouTube (public or unlisted) and paste the link into Devpost.
- Lesson from the winners of Neo4j's July 2026 video hackathon: the winning demos showed the
  product working live, made a clear "why this matters" point, and made "the AI refuses to guess"
  a feature. Scenes 1:10–1:42 carry that message here.
