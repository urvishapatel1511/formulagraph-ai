import { useMemo, useState, type ReactNode } from "react";
import type { RiskRow, Summary } from "../types";
import { RISK_LABEL, fmtValue } from "../format";
import Icon from "./Icon";

interface Props {
  summary: Summary;
  risks: RiskRow[];
  timings: Record<string, number> | null;
  activeRisk: string | null;
  onRisk: (r: RiskRow) => void;
  onCell: (key: string) => void;
}

const SEV_ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 };
const SEV_DOT: Record<string, string> = { high: "bg-rose-500", medium: "bg-amber-400", low: "bg-sky-400" };
const SEV_TEXT: Record<string, string> = { high: "text-rose-300", medium: "text-amber-300", low: "text-sky-300" };

/** 100 minus weighted findings: a quick, explainable read on model quality. */
function healthScore(risks: RiskRow[]) {
  const penalty = risks.reduce((s, r) => s + ({ high: 8, medium: 3, low: 1 }[r.risk.severity] ?? 1), 0);
  const score = Math.max(0, 100 - penalty);
  const grade = score >= 85 ? ["Healthy", "text-emerald-300", "#34d399"] : score >= 60 ? ["Needs review", "text-amber-300", "#fbbf24"] : ["At risk", "text-rose-300", "#f43f5e"];
  return { score, label: grade[0], cls: grade[1], color: grade[2] };
}

function Ring({ value, color }: { value: number; color: string }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 64 64" className="h-16 w-16 -rotate-90">
      <circle cx="32" cy="32" r={r} fill="none" stroke="rgb(30 41 59)" strokeWidth="6" />
      <circle
        cx="32"
        cy="32"
        r={r}
        fill="none"
        stroke={color}
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={c * (1 - value / 100)}
        style={{ transition: "stroke-dashoffset 0.8s ease" }}
      />
    </svg>
  );
}

function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-2 flex items-center justify-between">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-slate-500">{children}</h2>
      {right}
    </div>
  );
}

export default function Sidebar({ summary, risks, timings, activeRisk, onRisk, onCell }: Props) {
  const w = summary.workbook;
  const [openType, setOpenType] = useState<string | null>(null);
  const groups = useMemo(() => {
    const m = new Map<string, RiskRow[]>();
    for (const r of risks) {
      if (!m.has(r.risk.type)) m.set(r.risk.type, []);
      m.get(r.risk.type)!.push(r);
    }
    return [...m.entries()].sort(
      (a, b) => SEV_ORDER[a[1][0].risk.severity] - SEV_ORDER[b[1][0].risk.severity] || b[1].length - a[1].length,
    );
  }, [risks]);
  const counts = useMemo(() => {
    const c = { high: 0, medium: 0, low: 0 } as Record<string, number>;
    risks.forEach((r) => (c[r.risk.severity] = (c[r.risk.severity] ?? 0) + 1));
    return c;
  }, [risks]);
  const health = healthScore(risks);
  const total = timings ? Object.values(timings).reduce((a, b) => a + b, 0) : null;
  const maxReach = Math.max(1, ...summary.assumptions.map((a) => a.downstream));
  // Two cells can share a label (e.g. Summary!B3 mirrors DCF!B16); show each label once.
  const kpis = summary.metrics.filter((m, i, all) => all.findIndex((x) => x.label === m.label) === i).slice(0, 5);

  return (
    <aside className="scroll-thin flex w-[300px] shrink-0 flex-col gap-5 overflow-y-auto border-r border-slate-800/80 bg-slate-950 p-4">
      {/* Workbook */}
      <section>
        <div className="flex items-center gap-2.5">
          <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-emerald-500/10 text-emerald-300 ring-1 ring-emerald-500/20">
            <Icon name="file" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-100" title={w.filename}>
              {w.filename}
            </div>
            <div className="text-[11px] text-slate-500">
              {w.sheets} sheets · {w.cells.toLocaleString()} cells · {w.edges.toLocaleString()} links
            </div>
          </div>
        </div>
        {total !== null && (
          <div className="mt-2 rounded-md bg-cyan-500/5 px-2 py-1 text-[11px] text-slate-400 ring-1 ring-cyan-500/15">
            Graph built in Relate in <span className="font-medium text-cyan-300">{(total / 1000).toFixed(2)}s</span>
          </div>
        )}
      </section>

      {/* Health */}
      <section className="rounded-xl border border-slate-800 bg-gradient-to-b from-slate-900 to-slate-900/40 p-3">
        <div className="flex items-center gap-3">
          <div className="relative">
            <Ring value={health.score} color={health.color} />
            <div className="absolute inset-0 grid place-items-center text-lg font-semibold text-slate-50">{health.score}</div>
          </div>
          <div>
            <div className="text-[11px] uppercase tracking-wider text-slate-500">Model health</div>
            <div className={`text-base font-semibold ${health.cls}`}>{health.label}</div>
            <div className="mt-1 flex gap-2.5 text-[11px]">
              {(["high", "medium", "low"] as const).map((s) => (
                <span key={s} className="flex items-center gap-1 whitespace-nowrap text-slate-400">
                  <span className={`h-1.5 w-1.5 rounded-full ${SEV_DOT[s]}`} />
                  {counts[s]} {s}
                </span>
              ))}
            </div>
          </div>
        </div>
        {summary.top_impact && (
          <button
            onClick={() => onCell(summary.top_impact!.key)}
            className="group mt-3 flex w-full items-center gap-3 rounded-lg bg-slate-950/60 p-2.5 text-left ring-1 ring-slate-800 transition hover:ring-cyan-500/50"
          >
            <div className="text-2xl font-semibold tabular-nums leading-none text-cyan-300">
              {summary.top_impact.downstream.toLocaleString()}
            </div>
            <div className="min-w-0 flex-1 text-[12px] leading-snug text-slate-400">
              cells depend on <span className="font-medium text-slate-100">{summary.top_impact.label}</span>
            </div>
            <Icon name="chevron" className="h-4 w-4 text-slate-600 transition group-hover:text-cyan-300" />
          </button>
        )}
      </section>

      {/* Risks */}
      <section>
        <SectionTitle right={<span className="text-[11px] text-slate-600">{risks.length} findings</span>}>Issues found</SectionTitle>
        <div className="space-y-1">
          {groups.map(([type, rows]) => {
            const sev = rows[0].risk.severity;
            const open = openType === type;
            return (
              <div key={type} className={`rounded-lg transition ${open ? "bg-slate-900 ring-1 ring-slate-800" : ""}`}>
                <button
                  onClick={() => setOpenType(open ? null : type)}
                  aria-expanded={open}
                  className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-slate-900"
                >
                  <span className={`h-2 w-2 shrink-0 rounded-full ${SEV_DOT[sev]}`} />
                  <span className="flex-1 text-[13px] text-slate-200">{RISK_LABEL[type] ?? type}</span>
                  <span className={`rounded-md bg-slate-800 px-1.5 text-[11px] font-semibold tabular-nums ${SEV_TEXT[sev]}`}>{rows.length}</span>
                  <Icon name={open ? "down" : "chevron"} className="h-3.5 w-3.5 text-slate-600" />
                </button>
                {open && (
                  <div className="space-y-1.5 px-2 pb-2">
                    {rows.map((r) => (
                      <button
                        key={r.risk.id}
                        onClick={() => onRisk(r)}
                        className={`fade-up w-full rounded-md p-2.5 text-left text-[12px] ring-1 transition ${
                          activeRisk === r.risk.id ? "bg-cyan-500/5 ring-cyan-500/50" : "bg-slate-950 ring-slate-800 hover:ring-slate-600"
                        }`}
                      >
                        <div className="font-medium leading-snug text-slate-100">{r.risk.title}</div>
                        <div className="mt-1 leading-relaxed text-slate-400">{r.risk.detail}</div>
                        <div className="mt-1.5 flex items-start gap-1.5 text-emerald-300/90">
                          <Icon name="sparkle" className="mt-0.5 h-3 w-3 shrink-0" />
                          <span>{r.risk.recommendation}</span>
                        </div>
                        <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
                          <span>Affects {r.risk.impact.toLocaleString()} cells</span>
                          <span className="text-cyan-400">Show on graph →</span>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          {!groups.length && <div className="rounded-lg bg-emerald-500/5 p-3 text-[12px] text-emerald-300">No issues found.</div>}
        </div>
      </section>

      {/* KPIs */}
      <section>
        <SectionTitle>Headline KPIs</SectionTitle>
        <div className="space-y-0.5">
          {kpis.map((m) => (
            <button
              key={m.id}
              onClick={() => onCell(m.key)}
              className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left hover:bg-slate-900"
            >
              <span className="min-w-0">
                <span className="block truncate text-[13px] text-slate-200">{m.label}</span>
                <span className="block font-mono text-[10px] text-slate-600">{m.key}</span>
              </span>
              <span className="shrink-0 font-mono text-[13px] font-medium text-emerald-300">{fmtValue(m.value, m.fmt)}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Assumptions */}
      <section>
        <SectionTitle right={<span className="text-[11px] text-slate-600">cells reached</span>}>Key assumptions</SectionTitle>
        <div className="space-y-0.5">
          {summary.assumptions.slice(0, 6).map((a) => (
            <button key={a.id} onClick={() => onCell(a.key)} className="w-full rounded-md px-2 py-1.5 text-left hover:bg-slate-900">
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-[13px] text-slate-200">{a.label}</span>
                <span className="shrink-0 font-mono text-[12px] text-amber-300">{fmtValue(a.value, a.fmt)}</span>
              </div>
              <div className="mt-1 flex items-center gap-2">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-slate-800">
                  <div className="h-full rounded-full bg-amber-400/70" style={{ width: `${(100 * a.downstream) / maxReach}%` }} />
                </div>
                <span className="w-8 text-right font-mono text-[10px] text-slate-500">{a.downstream}</span>
              </div>
            </button>
          ))}
        </div>
      </section>
    </aside>
  );
}
