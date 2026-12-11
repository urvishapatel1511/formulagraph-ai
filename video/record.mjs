// Records the demo frame by frame with headless Chrome.
//  - Story scenes: story.html is seeked to every frame time and screenshotted (exact, smooth).
//  - App scenes: the production build (served by FastAPI) is driven live; each screenshot is
//    clipped to a moving "camera" rectangle so the video zooms into what the voice describes.
// Usage: node record.mjs <scenes_timed.json> <outDir>
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, readFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";

const [scenesPath, outDir] = process.argv.slice(2);
const scenes = JSON.parse(readFileSync(scenesPath, "utf8").replace(/^\uFEFF/, ""));
const framesDir = join(outDir, "frames");
mkdirSync(framesDir, { recursive: true });
const HERE = dirname(fileURLToPath(import.meta.url));
const STORY = pathToFileURL(join(HERE, "story.html")).href; // fileURLToPath/pathToFileURL handle spaces
const BASE = process.env.FG_APP || "http://127.0.0.1:8000";
const CHROME = process.env.CHROME || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const W = 1920, H = 1080, FPS = 25, port = 9334;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const now = () => Date.now() / 1000;
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

// Start from the landing page: remove existing workbooks (demo copies).
for (const w of await (await fetch(`${BASE}/api/workbooks`)).json()) {
  await fetch(`${BASE}/api/workbooks/${w.id}`, { method: "DELETE" });
  log("deleted workbook", w.id);
}

const proc = spawn(CHROME, ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio", `--remote-debugging-port=${port}`,
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "rec-"))}`, `--window-size=${W},${H}`, "about:blank"], { stdio: "ignore" });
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
  if (msg.method === "Runtime.exceptionThrown") log("PAGE EXCEPTION", msg.params.exceptionDetails.exception?.description?.slice(0, 200));
};
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const i = ++id;
  const timer = setTimeout(() => { pending.delete(i); reject(new Error(`${method} timed out`)); }, 30000);
  pending.set(i, (msg) => { clearTimeout(timer); msg.error ? reject(new Error(`${method}: ${msg.error.message}`)) : resolve(msg.result); });
  ws.send(JSON.stringify({ id: i, method, params }));
});
const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.value;

await send("Page.enable");
await send("Runtime.enable");
let dpr = 0;
async function metrics(scale) {
  if (dpr === scale) return;
  await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: scale, mobile: false });
  dpr = scale;
}
async function navigate(url) {
  await send("Page.navigate", { url });
  for (let i = 0; i < 100; i++) {
    await sleep(150);
    if ((await evaluate("document.readyState").catch(() => "")) === "complete") return;
  }
}
async function waitFor(expr, label, timeout = 25000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await evaluate(expr).catch(() => false)) return true;
    await sleep(200);
  }
  log("WAIT TIMEOUT", label);
  return false;
}
const findBtn = (a) => `(() => { const t = ${JSON.stringify(a.click)};
  const bs = [...document.querySelectorAll('button')].filter(b => b.offsetParent !== null && ${a.exact ? "b.textContent.trim() === t" : "b.textContent.includes(t)"});
  return ${a.last ? "bs[bs.length - 1]" : "bs[0]"} || null; })()`;
async function click(a) {
  await waitFor(`!!${findBtn(a)}`, a.click);
  const r = await evaluate(`(() => { const b = ${findBtn(a)}; if (!b) return 'NOT FOUND'; b.scrollIntoView({ block: 'nearest' }); b.click(); return 'ok'; })()`);
  log("click", JSON.stringify(a.click), r);
}

let frameNo = 0;
const list = []; // [file, seconds]
async function shot(clip) {
  const r = await send("Page.captureScreenshot", { format: "jpeg", quality: 90, clip, optimizeForSpeed: true });
  const file = `f${String(frameNo++).padStart(6, "0")}.jpg`;
  writeFileSync(join(framesDir, file), Buffer.from(r.data, "base64"));
  return file;
}

// Camera: 16:9 rectangles in page pixels; moves between keyframes with an ease-in-out.
const fit = (q) => {
  const w = Math.min(W, Math.max(480, q.w)), h = (w * 9) / 16;
  return { x: Math.max(0, Math.min(W - w, q.x)), y: Math.max(0, Math.min(H - h, q.y)), w, h };
};
const FULL = { x: 0, y: 0, w: W, h: H };
let lastCam = FULL;
function camera(keys, e, from) {
  keys = keys && keys.length ? keys : [{ at: 0, x: 0, y: 0, w: W }];
  let i = 0;
  while (i + 1 < keys.length && keys[i + 1].at <= e) i++;
  const cur = fit(keys[i]);
  const prev = i === 0 ? from : fit(keys[i - 1]);
  let p = Math.max(0, Math.min(1, (e - keys[i].at) / 1.0));
  p = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
  const lerp = (a, b) => a + (b - a) * p;
  return { x: lerp(prev.x, cur.x), y: lerp(prev.y, cur.y), w: lerp(prev.w, cur.w), h: lerp(prev.h, cur.h) };
}
// Chapter caption drawn inside the page, kept at a constant on-screen size inside the camera view.
const caption = (text, r, e) => `(() => {
  let el = document.getElementById('__cap');
  if (!${JSON.stringify(text || "")}) { if (el) el.remove(); return 0; }
  if (!el) { el = document.createElement('div'); el.id = '__cap'; document.body.appendChild(el); }
  el.textContent = ${JSON.stringify(text || "")};
  const k = ${r.w / W};
  el.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;white-space:nowrap;' +
    'left:${r.x + r.w / 2}px;top:' + (${r.y + r.h} - 96 * k) + 'px;transform:translateX(-50%) scale(' + k + ');transform-origin:top center;' +
    'padding:14px 34px;border-radius:999px;background:rgba(8,47,73,.95);border:1px solid rgba(103,232,249,.65);' +
    'color:#ecfeff;font:600 30px Segoe UI,sans-serif;box-shadow:0 14px 44px rgba(0,0,0,.6);opacity:${Math.min(1, e / 0.5)}';
  return 1; })()`;

let onStory = false;
for (const s of scenes) {
  if (s.page && s.page.startsWith("story:")) {
    const sid = s.page.slice(6);
    await metrics(1);
    if (!onStory) { await navigate(STORY); await waitFor("typeof window.__seek === 'function'", "story"); await sleep(500); onStory = true; }
    log("scene", s.id, "story", s.dur);
    const n = Math.round(s.dur * FPS);
    for (let f = 0; f < n; f++) {
      await evaluate(`window.__seek(${JSON.stringify(sid)}, ${f / FPS}, ${s.dur})`);
      list.push([await shot({ x: 0, y: 0, width: W, height: H, scale: 1 }), 1 / FPS]);
    }
    lastCam = FULL;
    continue;
  }

  // App scene.
  await metrics(2); // 2x pixels so zoomed views stay sharp
  if (s.page === "app") {
    onStory = false;
    await navigate(`${BASE}/`);
    await waitFor(`!!${findBtn({ click: "Try the demo model" })}`, "landing page");
    await sleep(600);
    lastCam = FULL;
  }
  log("scene", s.id, "app", s.dur);
  const from = lastCam;
  const t0 = now();
  const runner = (async () => {
    for (const a of s.actions) {
      const wait = t0 + a.at - now();
      if (wait > 0) await sleep(wait * 1000);
      try { await click(a); } catch (e) { log("action failed", a.click, e.message); }
    }
  })();
  const shots = [];
  let r = from;
  while (now() < t0 + s.dur) {
    const e = now() - t0;
    r = camera(s.camera, e, from);
    await evaluate(caption(s.chapter, r, e)).catch(() => {});
    const t = now();
    const clip = { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.w), height: Math.round(r.h), scale: (W / 2) / r.w };
    shots.push([await shot(clip), t]);
  }
  await runner;
  lastCam = r;
  shots.forEach(([file, t], i) => {
    const next = i + 1 < shots.length ? shots[i + 1][1] : t0 + s.dur;
    const begin = i === 0 ? t0 : t;
    list.push([file, Math.max(0.001, next - begin)]);
  });
  log("scene", s.id, "captured", shots.length, "frames");
}

const lines = [];
for (const [file, d] of list) lines.push(`file 'frames/${file}'`, `duration ${d.toFixed(4)}`);
lines.push(`file 'frames/${list[list.length - 1][0]}'`);
writeFileSync(join(outDir, "frames.txt"), lines.join("\n"));
log("frames", list.length, "done");
ws.close();
proc.kill();
process.exit(0);
