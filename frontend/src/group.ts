import type { CellNode, GraphPayload, LineItemNode } from "./types";

/** Line-item id, same format as the server's model map so clicks resolve the same way. */
export const lineItemId = (c: CellNode) => `${c.id.slice(0, c.id.indexOf("::"))}::L::${c.sheet}!${c.row}`;

/**
 * Collapse a cell-level graph into line items (sheet + row).
 * A 350-cell trace of a monthly model becomes ~40 readable boxes,
 * and the highlighted path maps onto the same boxes as the explanation chain.
 */
export function groupByLineItem(p: GraphPayload, highlight: string[]): { payload: GraphPayload; highlight: string[] } {
  const items = new Map<string, LineItemNode & { depth: number; focus: boolean }>();
  const owner = new Map<string, string>();
  for (const n of p.nodes) {
    if (n.kind === "lineitem") return { payload: p, highlight };
    const id = lineItemId(n);
    owner.set(n.id, id);
    const d = n.depth ?? 0;
    const cur = items.get(id);
    if (!cur) {
      items.set(id, {
        id,
        kind: "lineitem",
        role: n.is_metric ? "metric" : n.is_assumption ? "assumption" : n.kind === "formula" ? "formula" : "input",
        label: n.row_label || n.label,
        sheet: n.sheet,
        row: n.row,
        cells: 1,
        downstream: n.downstream,
        upstream: n.upstream,
        level: n.level,
        risk_score: n.risk_score,
        cycle_id: n.cycle_id,
        hidden: n.hidden,
        risks: [...(n.risks ?? [])],
        depth: d,
        focus: !!n.focus,
      });
      continue;
    }
    cur.cells += 1;
    cur.downstream = Math.max(cur.downstream, n.downstream);
    cur.upstream = Math.max(cur.upstream, n.upstream);
    cur.level = Math.min(cur.level, n.level);
    cur.risk_score = Math.max(cur.risk_score, n.risk_score);
    cur.cycle_id = Math.max(cur.cycle_id, n.cycle_id);
    cur.focus ||= !!n.focus;
    for (const r of n.risks ?? []) if (!cur.risks.includes(r)) cur.risks.push(r);
    if (Math.abs(d) < Math.abs(cur.depth)) cur.depth = d;
    if (n.is_metric) cur.role = "metric";
    else if (n.is_assumption && cur.role !== "metric") cur.role = "assumption";
  }
  const weights = new Map<string, number>();
  for (const e of p.edges) {
    const s = owner.get(e.source);
    const t = owner.get(e.target);
    if (!s || !t || s === t) continue;
    const k = `${s}\u0000${t}`;
    weights.set(k, (weights.get(k) ?? 0) + 1);
  }
  const edges = [...weights.entries()].map(([k, w]) => {
    const [source, target] = k.split("\u0000");
    return { source, target, weight: w };
  });
  const hl: string[] = [];
  for (const id of highlight) {
    const li = owner.get(id);
    if (li && hl[hl.length - 1] !== li) hl.push(li);
  }
  return {
    payload: { ...p, nodes: [...items.values()], edges },
    highlight: hl,
  };
}
