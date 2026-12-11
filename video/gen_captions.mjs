// Builds film/compositions/captions.html from the voice word timings.
// Display text is written by hand (digits instead of spoken numbers); timing comes from words.json.
import { readFileSync, writeFileSync } from "node:fs";
const words = JSON.parse(readFileSync("film/assets/voice/words.json", "utf8"));
const START = { n01: 0.6, n02: 4.8, n03: 11.2, n04: 17.9, n05: 23.9, n06: 31.6, n07: 38.3, n08: 45.1, n09: 53.4, n10: 64.3, n11: 70.6, n12: 80.7, n13: 88.3 };
const G = {
  n01: [[0, 4, "This startup is valued at"], [5, 10, "$12.5 million."]],
  n02: [[0, 5, "That number comes from one spreadsheet:"], [6, 9, "519 cells,"], [10, 15, "and over a thousand hidden links."]],
  n03: [[0, 2, "In month 18,"], [3, 6, "one formula adds costs"], [7, 10, "instead of subtracting them."], [11, 12, "Nobody notices."]],
  n04: [[0, 4, "Excel shows you one formula"], [5, 7, "at a time."], [8, 10, "But a spreadsheet"], [11, 14, "is really a graph."]],
  n05: [[0, 1, "FormulaGraph AI"], [2, 6, "builds that graph in Relate,"], [7, 10, "Neo4j's embedded graph database."]],
  n06: [[0, 2, "Load the model,"], [3, 7, "and in under two seconds,"], [8, 12, "every cell becomes a node,"], [13, 18, "and every reference becomes an edge."]],
  n07: [[0, 2, "Graph queries then"], [3, 6, "score the model's health:"], [7, 11, "33 out of 100,"], [12, 15, "with 13 issues found."]],
  n08: [[0, 3, "Here is that bug."], [4, 8, "Gross Profit in month 18"], [9, 12, "adds instead of subtracts,"], [13, 15, "and it contaminates"], [16, 18, "21 cells downstream."]],
  n09: [[0, 1, "Now ask:"], [2, 9, "why is valuation $12.5 million?"], [10, 15, "The analyst walks the graph upstream,"], [16, 19, "from growth, to revenue,"], [20, 24, "profit, cash flow, and valuation."]],
  n10: [[0, 4, "Then it ranks every input."], [5, 8, "10% more growth"], [9, 13, "means 41% more value."]],
  n11: [[0, 6, "What if growth drops to 6%?"], [7, 9, "It walks downstream,"], [10, 14, "recalculates 415 cells,"], [15, 17, "and enterprise value"], [18, 20, "falls 79%."]],
  n12: [[0, 2, "Nothing is guessed."], [3, 8, "Every answer shows the exact Cypher"], [9, 12, "it ran in Relate,"], [13, 19, "and you can query the graph yourself."]],
  n13: [[0, 2, "Under the hood:"], [3, 5, "parse the workbook,"], [6, 12, "store it as a graph in Relate,"], [13, 16, "and answer every question"], [17, 20, "with a Cypher traversal."]],
};
const groups = [];
for (const [id, list] of Object.entries(G)) {
  const w = words[id];
  if (!w) throw new Error(`no words for ${id}`);
  for (const [a, b, text] of list) {
    if (!w[a] || !w[b]) throw new Error(`${id}: bad range ${a}-${b} (${w.length} words)`);
    groups.push({ text, start: START[id] + w[a].start - 0.05, end: START[id] + w[b].end + 0.3 });
  }
}
groups.sort((x, y) => x.start - y.start);
for (let i = 0; i + 1 < groups.length; i++) groups[i].end = Math.min(groups[i].end, groups[i + 1].start - 0.02);
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const r = (n) => Math.round(n * 1000) / 1000;
const html = `<template>
  <style>
    #root { position: absolute; inset: 0; pointer-events: none; font-family: Inter, sans-serif; }
    .cap { position: absolute; left: 0; width: 1920px; bottom: 64px; text-align: center; opacity: 0; visibility: hidden; overflow: visible; }
    .cap span { display: inline-block; padding: 12px 28px; border-radius: 16px; background: rgba(2, 6, 23, 0.8); color: #f8fafc; font-size: 42px; font-weight: 600; letter-spacing: -0.005em; line-height: 1.2; }
  </style>
  <div id="root" data-composition-id="captions" data-width="1920" data-height="1080">
${groups.map((g, i) => `    <div class="cap" id="cap-${i}"><span>${esc(g.text)}</span></div>`).join("\n")}
  </div>
  <script>
    (function () {
      const tl = gsap.timeline({ paused: true });
      const G = ${JSON.stringify(groups.map((g) => [r(g.start), r(g.end)]))};
      G.forEach(([s, e], i) => {
        const el = "#cap-" + i;
        tl.set(el, { visibility: "visible" }, s);
        tl.to(el, { opacity: 1, duration: 0.12, ease: "power2.out" }, s);
        tl.to(el, { opacity: 0, duration: 0.1, ease: "power2.in" }, e - 0.1);
        tl.set(el, { opacity: 0, visibility: "hidden" }, e);
      });
      window.__timelines["captions"] = tl;
    })();
  </script>
</template>
`;
writeFileSync("film/compositions/captions.html", html);
console.log("captions", groups.length);
