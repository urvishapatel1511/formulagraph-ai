# FormulaGraph AI demo film: review notes

103 s, 1920×1080, 30 fps. Built with HyperFrames (`index.html` + one scene per file in `compositions/`).

## Story
One bug, followed start to finish: the Gross Profit [M18] cell (`P&L!S5`) that reads `=S3+S4`
instead of `=S3-S4`. The film opens on the $12.55M valuation, zooms into that cell, shows why a
spreadsheet is a graph, then uses the real app to find the bug, explain the valuation, run a
what-if and show the Cypher behind it.

| Time | Scene | What is on screen |
| --- | --- | --- |
| 0–17.6 | hook | $12.55M lands; the real P&L rows for months 16–20; push into S5, `=S3+S4` turns red |
| 17.6–23.6 | insight | Excel's one-formula view, then the same model as a graph; zoom through Valuation |
| 23.6–30.4 | intro | The Valuation node shrinks into the logo; "builds that graph in Relate" |
| 30.4–44.8 | load | Real app: click *Try the demo model*, zoom to 519 cells · 1,071 links · 1.82 s, graph, health 33, 13 issues |
| 44.8–52.8 | drift | Click *Formula drift*, the card, then the Inspector's `=S3+S4` and "21 cells it affects" |
| 52.8–70.2 | why | Ask "Why is valuation $12M?"; a pulse walks the upstream path; +10% growth → +41.5% |
| 70.2–80.4 | whatif | Ask the 6% question; downstream pulse; 415 cells; EV $10.14M → $2.09M (−79.4%) |
| 80.4–88.0 | cypher | The Cypher behind the answer, then the console's shortest-path query (1 row, 91 ms) |
| 88.0–96.0 | how | Workbook → Relate graph → question → Cypher traversal |
| 96.0–103 | outro | Logo, tagline, "Built on Relate", hackathon theme |

Every number comes from the app (captured in `assets/ui/shots.json`) or the workbook (`video/cells.json`).

## How the UI shots work
`video/capture.mjs` drives the real app in headless Chrome and saves 2× screenshots of each state plus
the on-screen boxes of the parts the voice mentions. Each UI scene moves a camera over those
screenshots, dims everything except the part being discussed (spotlight), and adds a callout.

## Measured vs looked at
- `check`: 0 errors. Remaining warnings were fixed or are listed below.
- Looked at: the review beat sheet, the cut strips and a 10-frame spot check.
- Sound was measured, not heard. Voice: Microsoft neural voice (en-US-AndrewNeural) via edge-tts.

## Kept on purpose
- No music bed: no music source is available without a HeyGen sign-in. Sound effects come from the
  bundled HyperFrames set, on clicks, cuts and the −79.4% hit.
- App screenshots contain small UI text (the real product at its real size); the callouts carry the
  readable version.

## Weakest shot / next time
- The cut into `load` (30.4 s) is a blur swap from the logo; a zoom through the logo into the app would flow better.
- The drift graph screenshot is zoomed in by the app itself, so the background of that beat is mostly empty.
