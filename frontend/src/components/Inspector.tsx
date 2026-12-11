import { useEffect, useState, type ReactNode } from "react";
import type { CellDetail, CellNode, WhatIfResult } from "../types";
import { SEVERITY_STYLE, fmtPct, fmtValue, parseInput } from "../format";
import CypherList from "./CypherList";
import Icon from "./Icon";

interface Props {
  detail: CellDetail | null;
  loading: boolean;
  lineItem: CellNode[] | null;
  onTrace: (key: string, dir: "up" | "down" | "both") => void;
  onSelectKey: (key: string) => void;
  onWhatIf: (key: string, value: number) => Promise<WhatIfResult>;
  onHighlight: (ids: string[]) => void;
}

function Title({ children, count }: { children: ReactNode; count?: number }) {
  return (
    <div className="mb-1.5 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">
      {children}
      {count !== undefined && <span className="rounded bg-slate-800 px-1.5 text-[10px] font-medium normal-case tracking-normal text-slate-400">{count}</span>}
    </div>
  );
}

function CellLink({ c, onClick }: { c: CellNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left hover:bg-slate-800/70">
      <span className="min-w-0 truncate text-[12px] text-slate-300">
        {c.label} <span className="font-mono text-[10px] text-slate-600">{c.key}</span>
      </span>
      <span className="shrink-0 font-mono text-[11px] text-slate-400">{fmtValue(c.value, c.fmt)}</span>
    </button>
  );
}

const BADGE = "rounded-md px-1.5 py-0.5 text-[10px] font-semibold tracking-wide";

export default function Inspector({ detail, loading, lineItem, onTrace, onSelectKey, onWhatIf, onHighlight }: Props) {
  const [input, setInput] = useState("");
  const [whatIf, setWhatIf] = useState<WhatIfResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    setWhatIf(null);
    setErr(null);
    setInput(detail ? fmtValue(detail.cell.value, detail.cell.fmt).replace(/[$,]/g, "") : "");
    // Reset only when a different cell is opened.
  }, [detail?.cell.id]);

  if (loading)
    return (
      <div className="space-y-3 p-4">
        <div className="shimmer h-4 w-1/3 rounded" />
        <div className="shimmer h-6 w-2/3 rounded" />
        <div className="shimmer h-10 w-1/2 rounded" />
        <div className="shimmer h-20 w-full rounded-xl" />
      </div>
    );
  if (!detail)
    return (
      <div className="grid h-full place-items-center p-8 text-center">
        <div>
          <div className="mx-auto mb-3 grid h-10 w-10 place-items-center rounded-xl bg-slate-900 text-slate-500 ring-1 ring-slate-800">
            <Icon name="cursor" className="h-5 w-5" />
          </div>
          <div className="text-sm font-medium text-slate-300">Select a node</div>
          <div className="mt-1 text-[12px] text-slate-500">Click any node to inspect it. Double-click to trace its whole dependency graph.</div>
        </div>
      </div>
    );
  const c = detail.cell;
  const numeric = typeof c.value === "number";

  const run = async () => {
    const v = parseInput(input, c.fmt);
    if (v === null) {
      setErr("Enter a number like 10%, 150k or 0.08");
      return;
    }
    setErr(null);
    setRunning(true);
    try {
      const r = await onWhatIf(c.key, v);
      setWhatIf(r);
      onHighlight([c.id, ...r.changes.filter((x) => x.is_metric).slice(0, 12).map((x) => x.id)]);
    } catch (e) {
      setErr(String((e as Error).message));
    } finally {
      setRunning(false);
    }
  };
  const kpiChanges = whatIf
    ? whatIf.changes.filter((x, i, all) => x.is_metric && all.findIndex((y) => y.label === x.label) === i).slice(0, 8)
    : [];
  const maxAbs = Math.max(0.0001, ...kpiChanges.map((x) => Math.abs(x.change ?? 0)));

  return (
    <div className="scroll-thin h-full space-y-5 overflow-y-auto p-4">
      {/* Header */}
      <div className="fade-up">
        <div className="flex flex-wrap items-center gap-1.5">
          {c.is_assumption && <span className={`${BADGE} bg-amber-500/15 text-amber-300`}>ASSUMPTION</span>}
          {c.is_metric && <span className={`${BADGE} bg-emerald-500/15 text-emerald-300`}>KPI</span>}
          {c.cycle_id > 0 && <span className={`${BADGE} bg-purple-500/15 text-purple-300`}>CIRCULAR</span>}
          {c.hidden && <span className={`${BADGE} bg-slate-500/20 text-slate-300`}>HIDDEN SHEET</span>}
          <span className="font-mono text-[11px] text-slate-500">{c.key}</span>
        </div>
        <div className="mt-1.5 text-lg font-semibold leading-tight text-slate-50">{c.label}</div>
        <div className="mt-1 flex items-baseline gap-2">
          <span className="font-mono text-3xl font-medium tracking-tight text-cyan-300">{fmtValue(c.value, c.fmt)}</span>
          <span className="text-[11px] text-slate-500">
            {c.source === "excel" ? "cached by Excel" : c.source === "computed" ? "computed" : c.source === "input" ? "typed input" : c.source}
          </span>
        </div>
        {c.formula && (
          <pre className="mt-2.5 overflow-x-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-2.5 font-mono text-[12px] text-sky-300">
            {c.formula}
          </pre>
        )}
        {detail.formula_group && detail.formula_group.cells > 1 && (
          <div className="mt-1.5 text-[11px] text-slate-500">Same formula pattern as {detail.formula_group.cells - 1} other cells.</div>
        )}
      </div>

      {/* Trace */}
      <div className="grid grid-cols-2 gap-2">
        <button
          onClick={() => onTrace(c.key, "up")}
          className="group rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-left transition hover:border-amber-400/60"
        >
          <div className="flex items-center justify-between">
            <span className="font-mono text-xl font-medium text-amber-300">{c.upstream}</span>
            <Icon name="up" className="h-4 w-4 text-slate-600 group-hover:text-amber-300" />
          </div>
          <div className="text-[11px] text-slate-400">cells it depends on</div>
        </button>
        <button
          onClick={() => onTrace(c.key, "down")}
          className="group rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-left transition hover:border-emerald-400/60"
        >
          <div className="flex items-center justify-between">
            <span className="font-mono text-xl font-medium text-emerald-300">{c.downstream}</span>
            <Icon name="arrowDown" className="h-4 w-4 text-slate-600 group-hover:text-emerald-300" />
          </div>
          <div className="text-[11px] text-slate-400">cells it affects</div>
        </button>
      </div>

      {/* What if */}
      {numeric && c.downstream > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
          <Title>What if this were…</Title>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run();
            }}
            className="flex gap-2"
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              aria-label="New value"
              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-[13px] outline-none transition focus:border-cyan-500 focus:ring-2 focus:ring-cyan-500/20"
            />
            <button disabled={running} className="rounded-lg bg-cyan-500 px-3 text-[12px] font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:opacity-40">
              {running ? "Calculating…" : "Recalculate"}
            </button>
          </form>
          <div className="mt-1 text-[10px] text-slate-600">Accepts 10%, 150k, 1.2m or a plain number</div>
          {err && <div className="mt-1 text-[11px] text-rose-300">{err}</div>}
          {whatIf && (
            <div className="fade-up mt-3">
              <div className="mb-1.5 text-[11px] text-slate-400">
                <span className="font-semibold text-slate-200">{whatIf.changed}</span> of {whatIf.affected} downstream cells change
              </div>
              <div className="space-y-1">
                {kpiChanges.map((x) => {
                  const up = (x.change ?? 0) >= 0;
                  return (
                    <button key={x.key} onClick={() => onSelectKey(x.key)} className="w-full rounded-md px-1.5 py-1 text-left hover:bg-slate-800/70">
                      <div className="flex items-center justify-between gap-2 text-[12px]">
                        <span className="truncate text-slate-300">{x.label}</span>
                        <span className={`shrink-0 font-mono text-[11px] font-medium ${up ? "text-emerald-400" : "text-rose-400"}`}>{fmtPct(x.change)}</span>
                      </div>
                      <div className="mt-0.5 flex items-center gap-2">
                        <div className="h-1 flex-1 overflow-hidden rounded-full bg-slate-800">
                          <div
                            className={`h-full rounded-full ${up ? "bg-emerald-400/70" : "bg-rose-400/70"}`}
                            style={{ width: `${(100 * Math.abs(x.change ?? 0)) / maxAbs}%` }}
                          />
                        </div>
                        <span className="shrink-0 font-mono text-[10px] text-slate-500">
                          {fmtValue(x.before, x.fmt)} → <span className="text-slate-300">{fmtValue(x.after, x.fmt)}</span>
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {detail.risks.length > 0 && (
        <div>
          <Title count={detail.risks.length}>Issues on this cell</Title>
          <div className="space-y-1.5">
            {detail.risks.map((r) => (
              <div key={r.id} className={`rounded-lg p-2.5 text-[12px] ring-1 ${SEVERITY_STYLE[r.severity]}`}>
                <div className="font-medium">{r.title}</div>
                <div className="mt-0.5 leading-relaxed text-slate-300">{r.detail}</div>
                <div className="mt-1 text-emerald-300/90">→ {r.recommendation}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {detail.impacts_metrics.length > 0 && (
        <div>
          <Title count={detail.impacts_metrics.length}>KPIs it moves</Title>
          <div className="flex flex-wrap gap-1">
            {detail.impacts_metrics.map((m) => (
              <button
                key={m.key}
                onClick={() => onSelectKey(m.key)}
                className="rounded-md bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300 ring-1 ring-emerald-500/20 hover:bg-emerald-500/20"
              >
                {m.label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid gap-4">
        <div>
          <Title count={detail.precedent_count}>Depends on</Title>
          {detail.precedents.length ? (
            detail.precedents.map((p) => <CellLink key={p.id} c={p} onClick={() => onSelectKey(p.key)} />)
          ) : (
            <div className="px-2 text-[12px] text-slate-600">Nothing. This is an input.</div>
          )}
        </div>
        <div>
          <Title count={detail.dependent_count}>Feeds into</Title>
          {detail.dependents.length ? (
            detail.dependents.map((p) => <CellLink key={p.id} c={p} onClick={() => onSelectKey(p.key)} />)
          ) : (
            <div className="px-2 text-[12px] text-slate-600">Nothing. This is a final output.</div>
          )}
        </div>
      </div>

      {lineItem && lineItem.length > 1 && (
        <div>
          <Title count={lineItem.length}>Cells in this row</Title>
          <div className="flex flex-wrap gap-1">
            {lineItem.map((x) => (
              <button
                key={x.id}
                onClick={() => onSelectKey(x.key)}
                title={`${x.key} = ${fmtValue(x.value, x.fmt)}`}
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] transition ${
                  x.id === c.id ? "bg-cyan-500 text-slate-950" : "bg-slate-800/80 text-slate-400 hover:bg-slate-700 hover:text-slate-200"
                }`}
              >
                {x.address}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="border-t border-slate-800 pt-3">
        <CypherList entries={detail.cypher} />
      </div>
    </div>
  );
}
