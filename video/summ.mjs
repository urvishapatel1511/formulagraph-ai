// Summarises the newest HyperFrames check report into summ.txt (grouped by code).
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
const dir = "film/.hyperframes/artifacts/checks";
const f = readdirSync(dir).filter((n) => n.endsWith(".json")).map((n) => join(dir, n)).sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs)[0];
const r = JSON.parse(readFileSync(f, "utf8"));
const all = [];
const walk = (o, src) => {
  if (!o || typeof o !== "object") return;
  if (Array.isArray(o)) return o.forEach((x) => walk(x, src));
  if (o.code && o.severity && o.message) all.push({ src, ...o });
  for (const [k, v] of Object.entries(o)) if (typeof v === "object") walk(v, k);
};
walk(r, "root");
const by = {};
for (const x of all) (by[`${x.severity} ${x.code}`] ??= []).push(x);
let out = `report ${f}\nok=${r.ok}\n`;
for (const [k, list] of Object.entries(by)) {
  out += `\n## ${k} (${list.length})\n`;
  for (const x of list.slice(0, 6)) out += `- [${x.sourceFile ?? ""} t=${x.time ?? ""}] ${x.message.slice(0, 300)}${x.fixHint ? "\n    fix: " + x.fixHint.slice(0, 200) : ""}\n`;
}
writeFileSync("summ.txt", out);
