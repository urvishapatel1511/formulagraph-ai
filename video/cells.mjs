// Reads real P&L values/formulas for the spreadsheet shot in the film's opening.
import { writeFileSync } from "node:fs";
const BASE = "http://127.0.0.1:8000/api";
const wbs = await (await fetch(`${BASE}/workbooks`)).json();
const wb = wbs.find((w) => w.filename === "startup_valuation.xlsx").id;
const out = {};
for (const col of ["Q", "R", "S", "T", "U"]) for (const row of [3, 4, 5, 11]) {
  const key = `P&L!${col}${row}`;
  try {
    const d = await (await fetch(`${BASE}/workbooks/${encodeURIComponent(wb)}/cell?key=${encodeURIComponent(key)}`)).json();
    out[key] = { label: d.cell.label, value: d.cell.value, formula: d.cell.formula, fmt: d.cell.fmt };
  } catch (e) { out[key] = String(e); }
}
writeFileSync("cells.json", JSON.stringify(out, null, 1));
console.log("ok");
