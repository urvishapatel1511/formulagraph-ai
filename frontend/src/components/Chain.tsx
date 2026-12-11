import type { ChainStep } from "../types";
import { fmtValue } from "../format";

/** Vertical timeline: Revenue Growth → Revenue → … → Valuation. First = driver, last = answer. */
export default function Chain({ steps, onPick }: { steps: ChainStep[]; onPick: (id: string) => void }) {
  if (!steps.length) return null;
  return (
    <ol className="relative">
      {steps.map((s, i) => {
        const first = i === 0;
        const last = i === steps.length - 1;
        const dot = first ? "bg-amber-400 ring-amber-400/30" : last ? "bg-emerald-400 ring-emerald-400/30" : "bg-cyan-400 ring-cyan-400/20";
        return (
          <li key={s.id} className="fade-up relative pl-6" style={{ animationDelay: `${i * 70}ms` }}>
            {!last && <span className="absolute left-[7px] top-4 h-full w-px bg-gradient-to-b from-cyan-500/60 to-cyan-500/20" />}
            <span className={`absolute left-[3px] top-[11px] h-2.5 w-2.5 rounded-full ring-4 ${dot}`} />
            <button
              onClick={(e) => {
                e.stopPropagation();
                onPick(s.id);
              }}
              className="flex w-full items-center justify-between gap-3 rounded-md px-2 py-1.5 text-left hover:bg-slate-800/60"
            >
              <span className="min-w-0">
                <span className={`block truncate text-[13px] ${last ? "font-semibold text-slate-50" : "text-slate-200"}`}>{s.label}</span>
                <span className="block truncate font-mono text-[10px] text-slate-500">
                  {s.key}
                  {s.cells > 1 ? ` · via ${s.cells} cells` : ""}
                </span>
              </span>
              <span className={`shrink-0 font-mono text-[12px] ${last ? "font-semibold text-emerald-300" : "text-cyan-300"}`}>
                {fmtValue(s.value, s.fmt)}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
