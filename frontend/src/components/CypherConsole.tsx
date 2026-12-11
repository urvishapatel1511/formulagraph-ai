import { useState } from "react";
import { api } from "../api";

const EXAMPLES: [string, string][] = [
  [
    "Top single points of failure",
    "MATCH (a:Assumption {wb: $wb})\nRETURN a.key AS cell, a.label AS assumption, a.downstream AS cells_affected\nORDER BY cells_affected DESC LIMIT 10",
  ],
  [
    "Which assumptions reach Valuation",
    "MATCH (a:Assumption)-[:IMPACTS]->(m:Metric {wb: $wb})\nWHERE m.label = 'Valuation'\nRETURN DISTINCT a.label AS assumption, a.key AS cell LIMIT 25",
  ],
  [
    "Shortest path input → KPI",
    "MATCH p = SHORTEST 1 (a:Assumption {wb: $wb})-[:FEEDS_INTO]->+(m:Metric {wb: $wb})\nWHERE a.label = 'Monthly Revenue Growth' AND m.label = 'Valuation'\nRETURN [n IN nodes(p) | n.key] AS path LIMIT 1",
  ],
  [
    "Risks by blast radius",
    "MATCH (k:Risk {wb: $wb})-[:FLAGS]->(c:Cell)\nRETURN k.severity AS severity, k.title AS risk, c.key AS cell, c.downstream AS blast_radius\nORDER BY blast_radius DESC LIMIT 20",
  ],
  [
    "Formula patterns (copy-paste groups)",
    "MATCH (c:Cell)-[:COMPUTED_BY]->(f:Formula {wb: $wb})\nRETURN f.sheet AS sheet, f.example AS formula, count(c) AS cells\nORDER BY cells DESC LIMIT 15",
  ],
  [
    "Cross-sheet dependencies",
    "MATCH (a:Cell {wb: $wb})-[:FEEDS_INTO]->(b:Cell)\nWHERE a.sheet <> b.sheet\nRETURN a.sheet AS from_sheet, b.sheet AS to_sheet, count(*) AS links\nORDER BY links DESC LIMIT 20",
  ],
];

export default function CypherConsole({ wb }: { wb: string }) {
  const [query, setQuery] = useState(EXAMPLES[0][1]);
  const [rows, setRows] = useState<Record<string, unknown>[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [ms, setMs] = useState<number | null>(null);

  const run = async () => {
    setBusy(true);
    setErr(null);
    const t = performance.now();
    try {
      const r = await api.cypher(wb, query);
      setRows(r.rows);
      setMs(Math.round(performance.now() - t));
    } catch (e) {
      setErr((e as Error).message);
      setRows(null);
    } finally {
      setBusy(false);
    }
  };
  const cols = rows && rows.length ? Object.keys(rows[0]) : [];
  const show = (v: unknown) => (typeof v === "object" && v !== null ? JSON.stringify(v) : String(v ?? "—"));

  return (
    <div className="scroll-thin flex h-full flex-col gap-2 overflow-y-auto p-3">
      <div className="text-[11px] text-slate-500">
        Read-only Cypher against the embedded Relate graph. <code className="text-cyan-300">$wb</code> is the current workbook.
      </div>
      <div className="flex flex-wrap gap-1">
        {EXAMPLES.map(([label, q]) => (
          <button
            key={label}
            onClick={() => setQuery(q)}
            className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300 hover:border-cyan-500"
          >
            {label}
          </button>
        ))}
      </div>
      <textarea
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) run();
        }}
        spellCheck={false}
        rows={7}
        className="w-full rounded-md border border-slate-700 bg-slate-950 p-2 font-mono text-[12px] text-emerald-300 outline-none focus:border-cyan-500"
      />
      <div className="flex items-center gap-2">
        <button onClick={run} disabled={busy} className="rounded-md bg-cyan-500 px-3 py-1.5 text-[12px] font-semibold text-slate-950 disabled:opacity-40">
          {busy ? "Running…" : "Run (Ctrl+Enter)"}
        </button>
        {ms !== null && rows && (
          <span className="text-[11px] text-slate-500">
            {rows.length} rows · {ms} ms
          </span>
        )}
      </div>
      {err && <div className="rounded bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">{err}</div>}
      {rows && (
        <div className="scroll-thin overflow-auto rounded-md border border-slate-800">
          <table className="w-full text-left text-[11px]">
            <thead className="bg-slate-900 text-slate-400">
              <tr>
                {cols.map((c) => (
                  <th key={c} className="px-2 py-1 font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="border-t border-slate-800">
                  {cols.map((c) => (
                    <td key={c} className="max-w-[220px] truncate px-2 py-1 font-mono text-slate-300" title={show(r[c])}>
                      {show(r[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
