// Captures crisp 2x screenshots of each app state used in the film, plus the on-screen
// rectangles of the parts the voiceover talks about (so the film can zoom exactly there).
// Needs the app on :8000 (FastAPI serves the built UI). Writes film/assets/ui/*.png + shots.json.
// Usage: node capture.mjs
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "film", "assets", "ui");
mkdirSync(OUT, { recursive: true });
const BASE = process.env.FG_APP || "http://127.0.0.1:8000";
const CHROME = process.env.CHROME || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const W = 1920, H = 1080, port = 9335;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

// Start from the landing page: remove only earlier copies of the demo workbook.
for (const w of await (await fetch(`${BASE}/api/workbooks`)).json()) {
  if (w.filename === "startup_valuation.xlsx") {
    await fetch(`${BASE}/api/workbooks/${w.id}`, { method: "DELETE" });
    log("deleted demo copy", w.id);
  }
}

const proc = spawn(CHROME, ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio", `--remote-debugging-port=${port}`,
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "cap-"))}`, `--window-size=${W},${H}`, "about:blank"], { stdio: "ignore" });
let target;
for (let i = 0; i < 80 && !target; i++) {
  await sleep(250);
  try { target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page"); } catch {}
}
if (!target) throw new Error("Chrome did not start");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0;
const pending = new Map();
ws.onmessage = (m) => {
  const msg = JSON.parse(m.data);
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
};
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const i = ++id;
  const timer = setTimeout(() => { pending.delete(i); reject(new Error(`${method} timed out`)); }, 60000);
  pending.set(i, (msg) => { clearTimeout(timer); msg.error ? reject(new Error(`${method}: ${msg.error.message}`)) : resolve(msg.result); });
  ws.send(JSON.stringify({ id: i, method, params }));
});
const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.value;

await send("Page.enable");
await send("Runtime.enable");
await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: 2, mobile: false });

const HELPERS = `
window.__vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
window.__find = (text, o = {}) => {
  let best = null, area = Infinity;
  for (const e of document.querySelectorAll(o.sel || '*')) {
    const t = (e.textContent || '').trim();
    if (o.exact ? t !== text : !t.includes(text)) continue;
    if (!__vis(e)) continue;
    const r = e.getBoundingClientRect(), a = r.width * r.height;
    if (a < area) { best = e; area = a; }
  }
  return best;
};
window.__btn = (text, o = {}) => {
  const bs = [...document.querySelectorAll('button')].filter((b) => __vis(b) && (o.exact ? b.textContent.trim() === text : b.textContent.includes(text)));
  return o.last ? bs[bs.length - 1] : bs[0];
};
window.__r = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; };
`;
async function navigate(url) {
  await send("Page.navigate", { url });
  for (let i = 0; i < 100; i++) {
    await sleep(150);
    if ((await evaluate("document.readyState").catch(() => "")) === "complete") break;
  }
  await evaluate(HELPERS);
}
async function waitFor(expr, label, timeout = 30000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await evaluate(expr).catch(() => false)) return true;
    await sleep(200);
  }
  log("WAIT TIMEOUT", label);
  return false;
}
async function click(text, o = {}) {
  await waitFor(`!!__btn(${JSON.stringify(text)}, ${JSON.stringify(o)})`, text);
  const r = await evaluate(`(() => { const b = __btn(${JSON.stringify(text)}, ${JSON.stringify(o)}); if (!b) return null; b.scrollIntoView({ block: 'nearest' }); const rr = __r(b); b.click(); return rr; })()`);
  log("click", text, r ? "ok" : "NOT FOUND");
  return r;
}
const shots = {};
async function shot(name, rects) {
  await sleep(300);
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(r.data, "base64"));
  const boxes = await evaluate(`(() => { const o = {}; ${Object.entries(rects).map(([k, js]) => `try { o[${JSON.stringify(k)}] = __r(${js}); } catch (e) { o[${JSON.stringify(k)}] = null; }`).join(" ")} return o; })()`);
  shots[name] = { src: `assets/ui/${name}.png`, rects: boxes };
  log("shot", name, JSON.stringify(boxes));
}
const noBusy = `!document.body.innerText.includes('Traversing the graph')`;

// 1) Landing.
await navigate(`${BASE}/`);
await waitFor(`!!__btn('Try the demo model')`, "landing");
await sleep(800);
await shot("landing", {
  hero: `document.querySelector('h1')`,
  badge: `__find('Built on Relate, the embedded')`,
  drop: `__find('Drop an .xlsx').closest('[role=button]')`,
  demo: `__btn('Try the demo model')`,
  steps: `__find('Every cell becomes a node in Relate').parentElement.parentElement`,
});
shots.landing.click = await click("Try the demo model");
await sleep(250);
await shot("building", { drop: `__find('Building the dependency graph').closest('[role=button]')`, demo: `__btn('Try the demo model')` });

// 2) Loaded workbook.
await waitFor(`document.body.innerText.includes('Issues found') && document.body.innerText.includes('Graph built in Relate')`, "loaded", 60000);
await sleep(3500); // graph layout settles
await shot("loaded", {
  file: `__find('Graph built in Relate').closest('section')`,
  built: `__find('Graph built in Relate', { sel: 'div' })`,
  health: `__find('Model health').closest('section')`,
  issues: `__find('Issues found').closest('section')`,
  kpis: `__find('Headline KPIs').closest('section')`,
  graph: `document.querySelector('main')`,
  toolbar: `__find('Model map').closest('.glass')`,
  right: `document.querySelectorAll('aside')[1]`,
});

// 3) Formula drift.
shots.loaded.clickDrift = await click("Formula drift");
await sleep(700);
await shot("drift_open", {
  issues: `__find('Issues found').closest('section')`,
  card: `document.querySelector('button.fade-up')`,
});
shots.drift_open.clickCard = await evaluate(`(() => { const b = document.querySelector('button.fade-up'); const r = __r(b); b.click(); return r; })()`);
await sleep(600);
await waitFor(noBusy, "drift trace");
await sleep(3500);
await shot("drift", {
  issues: `__find('Issues found').closest('section')`,
  card: `document.querySelector('button.fade-up')`,
  graph: `document.querySelector('main')`,
  toolbar: `__find('Model map').closest('.glass')`,
  right: `document.querySelectorAll('aside')[1]`,
});
shots.drift.text = await evaluate(`document.querySelector('button.fade-up')?.innerText`);
shots.drift.inspector = await evaluate(`document.querySelectorAll('aside')[1].innerText.slice(0, 1500)`);

// 4) Why is valuation $12M?
shots.drift.clickTab = await click("AI Analyst", { exact: true });
await sleep(700);
await shot("analyst", {
  right: `document.querySelectorAll('aside')[1]`,
  why: `__btn('Why is valuation $12M?')`,
  whatif: `__btn('What happens if Monthly Revenue Growth drops to 6%?')`,
});
shots.analyst.clickWhy = await click("Why is valuation $12M?");
await sleep(400);
await shot("why_busy", { right: `document.querySelectorAll('aside')[1]` });
await waitFor(`${noBusy} && document.body.innerText.includes('Dependency chain')`, "why answer", 60000);
await sleep(3500);
const answerCard = `[...document.querySelectorAll('aside')[1].querySelectorAll('.cursor-pointer.rounded-2xl')].pop()`;
await shot("why", {
  right: `document.querySelectorAll('aside')[1]`,
  question: `[...document.querySelectorAll('.bg-cyan-500.rounded-2xl')].pop()`,
  card: answerCard,
  chain: `__find('Dependency chain').parentElement`,
  graph: `document.querySelector('main')`,
  toolbar: `__find('Model map').closest('.glass')`,
});
shots.why.text = await evaluate(`${answerCard}.innerText`);
// Scroll the answer so the sensitivity list is in view.
await evaluate(`(() => { const c = ${answerCard}; const sc = c.closest('.overflow-y-auto'); sc.scrollTop += 330; return sc.scrollTop; })()`);
await sleep(700);
await shot("why_more", {
  right: `document.querySelectorAll('aside')[1]`,
  card: answerCard,
  sens: `__find('Most sensitive', { sel: 'p,li,div' })?.closest('p,div')`,
});

// 5) What if growth drops to 6%?
shots.why_more.clickWhatif = await click("What happens if Monthly Revenue Growth drops to 6%?");
await sleep(500);
await waitFor(`${noBusy} && [...document.querySelectorAll('aside')[1].querySelectorAll('.cursor-pointer.rounded-2xl')].length >= 2`, "what-if answer", 60000);
await sleep(3500);
await shot("whatif", {
  right: `document.querySelectorAll('aside')[1]`,
  question: `[...document.querySelectorAll('.bg-cyan-500.rounded-2xl')].pop()`,
  card: answerCard,
  graph: `document.querySelector('main')`,
  toolbar: `__find('Model map').closest('.glass')`,
});
shots.whatif.text = await evaluate(`${answerCard}.innerText`);

// 6) The Cypher behind the answer.
shots.whatif.clickCypher = await click("Cypher run in Relate", { last: true });
await sleep(600);
await evaluate(`(() => { const c = ${answerCard}; const p = c.querySelector('pre'); p && p.scrollIntoView({ block: 'center' }); })()`);
await sleep(700);
await shot("whatif_cypher", {
  right: `document.querySelectorAll('aside')[1]`,
  card: answerCard,
  pre: `${answerCard}.querySelector('pre')`,
  pres: `${answerCard}.querySelector('pre').parentElement.parentElement`,
});

// 7) Cypher console.
await click("Cypher", { exact: true });
await sleep(500);
await click("Shortest path input");
await sleep(300);
shots.console_click = await click("Run (Ctrl+Enter)");
await sleep(400);
await waitFor(`document.body.innerText.includes(' rows · ')`, "cypher rows", 30000);
await sleep(600);
await shot("console", {
  right: `document.querySelectorAll('aside')[1]`,
  editor: `document.querySelector('textarea')`,
  table: `document.querySelector('aside table')`,
  run: `__btn('Run (Ctrl+Enter)')`,
  examples: `__btn('Shortest path input').parentElement`,
});
shots.console.text = await evaluate(`document.querySelector('aside table')?.innerText`);

writeFileSync(join(OUT, "shots.json"), JSON.stringify(shots, null, 2));
log("done", Object.keys(shots).length, "states");
ws.close();
proc.kill();
process.exit(0);
