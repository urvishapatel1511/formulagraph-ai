import { useRef, useState } from "react";
import Icon from "./Icon";

interface Props {
  busy: string | null;
  error: string | null;
  onUpload: (f: File) => void;
  onDemo: () => void;
}

const FEATURES = [
  {
    icon: "up",
    color: "text-amber-300 bg-amber-500/10 ring-amber-500/20",
    title: "Explain any number",
    text: "Ask “why is valuation $12M?” and get the exact chain of cells behind it, ranked by sensitivity.",
  },
  {
    icon: "arrowDown",
    color: "text-emerald-300 bg-emerald-500/10 ring-emerald-500/20",
    title: "See the blast radius",
    text: "Change one assumption and watch every affected cell, sheet and KPI light up and recalculate.",
  },
  {
    icon: "alert",
    color: "text-rose-300 bg-rose-500/10 ring-rose-500/20",
    title: "Catch silent errors",
    text: "Circular references, hidden constants, copy-paste drift and orphan inputs, found by graph queries.",
  },
];

const STEPS = ["Upload .xlsx", "Every cell becomes a node in Relate", "Traverse, scan and ask"];

export default function Landing({ busy, error, onUpload, onDemo }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);

  return (
    <div className="grid-bg scroll-thin relative h-full overflow-y-auto">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[480px] bg-[radial-gradient(ellipse_at_top,rgba(34,211,238,0.12),transparent_65%)]" />
      <div className="relative mx-auto max-w-5xl px-6 py-14">
        <div className="text-center">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1 text-[12px] text-slate-400">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            Built on Relate, the embedded graph database by Neo4j
          </div>
          <h1 className="mx-auto max-w-3xl text-4xl font-bold leading-tight tracking-tight text-slate-50 sm:text-[52px]">
            See the hidden{" "}
            <span className="bg-gradient-to-r from-amber-300 via-cyan-300 to-emerald-300 bg-clip-text text-transparent">dependency graph</span>{" "}
            inside every spreadsheet
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-[15px] leading-relaxed text-slate-400">
            FormulaGraph turns each cell and formula into a connected graph, so you can trace where a number comes from,
            what it affects, and what's quietly wrong with it.
          </p>
        </div>

        <div className="mx-auto mt-10 grid max-w-3xl gap-4 sm:grid-cols-[1fr_auto]">
          <div
            role="button"
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              const f = e.dataTransfer.files[0];
              if (f) onUpload(f);
            }}
            onClick={() => input.current?.click()}
            className={`flex cursor-pointer items-center gap-4 rounded-2xl border-2 border-dashed p-5 transition ${
              drag ? "border-cyan-400 bg-cyan-500/5" : "border-slate-700 bg-slate-900/60 hover:border-slate-500"
            }`}
          >
            <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-slate-800 text-slate-300">
              <Icon name="upload" className="h-5 w-5" />
            </div>
            <div className="min-w-0 text-left">
              <div className="text-[14px] font-medium text-slate-100">{busy ?? "Drop an .xlsx or .xlsm file, or browse"}</div>
              <div className="text-[12px] text-slate-500">Stays on this machine. The graph lives in a local Relate file.</div>
            </div>
            <input
              ref={input}
              type="file"
              accept=".xlsx,.xlsm"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onUpload(f);
                e.target.value = "";
              }}
            />
          </div>
          <button
            onClick={onDemo}
            disabled={!!busy}
            className="flex items-center justify-center gap-2 rounded-2xl bg-cyan-500 px-6 py-4 text-[14px] font-semibold text-slate-950 shadow-lg shadow-cyan-500/20 transition hover:bg-cyan-400 disabled:opacity-50"
          >
            <Icon name="play" className="h-4 w-4" />
            Try the demo model
          </button>
        </div>
        {busy && (
          <div className="mx-auto mt-3 h-1 max-w-3xl overflow-hidden rounded-full bg-slate-800">
            <div className="shimmer h-full w-full" />
          </div>
        )}
        {error && <div className="mx-auto mt-4 max-w-3xl rounded-lg bg-rose-500/10 px-3 py-2 text-sm text-rose-300 ring-1 ring-rose-500/30">{error}</div>}

        <div className="mx-auto mt-6 flex max-w-3xl flex-wrap items-center justify-center gap-2 text-[12px] text-slate-500">
          {STEPS.map((s, i) => (
            <span key={s} className="flex items-center gap-2">
              <span className="grid h-5 w-5 place-items-center rounded-full bg-slate-800 text-[10px] font-semibold text-slate-300">{i + 1}</span>
              {s}
              {i < STEPS.length - 1 && <Icon name="chevron" className="h-3.5 w-3.5 text-slate-700" />}
            </span>
          ))}
        </div>

        <div className="mt-14 grid gap-4 sm:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="rounded-2xl border border-slate-800 bg-slate-900/50 p-5">
              <div className={`mb-3 grid h-9 w-9 place-items-center rounded-lg ring-1 ${f.color}`}>
                <Icon name={f.icon} className="h-4 w-4" />
              </div>
              <div className="text-[14px] font-semibold text-slate-100">{f.title}</div>
              <p className="mt-1 text-[13px] leading-relaxed text-slate-400">{f.text}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
