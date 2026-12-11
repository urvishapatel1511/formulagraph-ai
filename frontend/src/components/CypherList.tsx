import { useState } from "react";
import type { CypherEntry } from "../types";
import Icon from "./Icon";

export default function CypherList({ entries, title = "Cypher run in Relate" }: { entries: CypherEntry[]; title?: string }) {
  const [open, setOpen] = useState(false);
  if (!entries?.length) return null;
  return (
    <div className="min-w-0 flex-1" onClick={(e) => e.stopPropagation()}>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 transition hover:text-emerald-300"
      >
        <Icon name="terminal" className="h-3.5 w-3.5" />
        {title} ({entries.length})
        <Icon name={open ? "down" : "chevron"} className="h-3 w-3" />
      </button>
      {open && (
        <div className="mt-2 space-y-1.5">
          {entries.map((e, i) => (
            <div key={i} className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              {e.note && <div className="mb-1 text-[10px] font-medium uppercase tracking-wide text-slate-500">{e.note}</div>}
              <pre className="scroll-thin overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-snug text-emerald-300">{e.cypher}</pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
