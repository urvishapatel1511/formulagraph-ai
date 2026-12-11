import { useEffect, useRef, useState } from "react";
import type { Answer } from "../types";
import Markdown from "./Markdown";
import Chain from "./Chain";
import CypherList from "./CypherList";
import Icon from "./Icon";

const STARTERS: { q: string; hint: string; icon: string }[] = [
  { q: "Why is valuation $12M?", hint: "Root cause · walks upstream", icon: "up" },
  { q: "What happens if Monthly Revenue Growth drops to 6%?", hint: "What-if · walks downstream", icon: "arrowDown" },
  { q: "What is the most important assumption?", hint: "Sensitivity ranking", icon: "sparkle" },
  { q: "What are the highest-risk cells?", hint: "Risk × blast radius", icon: "alert" },
];
const MORE = ["Which inputs impact revenue?", "Why is EBITDA negative?", "What happens if I change B7?"];

const INTENT: Record<string, { label: string; cls: string }> = {
  explain: { label: "Root cause · upstream traversal", cls: "text-amber-300 bg-amber-500/10" },
  impact: { label: "Impact · downstream traversal", cls: "text-emerald-300 bg-emerald-500/10" },
  drivers: { label: "Drivers · IMPACTS edges", cls: "text-sky-300 bg-sky-500/10" },
  important: { label: "Sensitivity ranking", cls: "text-violet-300 bg-violet-500/10" },
  risks: { label: "Risk ranking", cls: "text-rose-300 bg-rose-500/10" },
};

export interface QA {
  id: number;
  question: string;
  answer?: Answer;
  error?: string;
}

interface Props {
  history: QA[];
  busy: boolean;
  activeId: number | null;
  onAsk: (q: string) => void;
  onShow: (qa: QA) => void;
  onPick: (id: string) => void;
}

export default function AnalystPanel({ history, busy, activeId, onAsk, onShow, onPick }: Props) {
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const last = useRef<HTMLDivElement>(null);
  // While thinking, show the loader; once answered, show the answer from its top (the chain).
  useEffect(() => {
    if (busy) end.current?.scrollIntoView({ behavior: "smooth" });
    else last.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [history.length, busy]);

  const submit = (q: string) => {
    const s = q.trim();
    if (!s || busy) return;
    onAsk(s);
    setText("");
  };

  return (
    <div className="flex h-full flex-col">
      <div className="scroll-thin flex-1 space-y-4 overflow-y-auto p-4">
        {history.length === 0 && (
          <div className="fade-up">
            <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-100">
              <span className="grid h-7 w-7 place-items-center rounded-lg bg-cyan-500/15 text-cyan-300">
                <Icon name="sparkle" className="h-4 w-4" />
              </span>
              Ask about any number
            </div>
            <p className="mb-4 text-[12px] leading-relaxed text-slate-400">
              Every answer starts with a traversal of the dependency graph in Relate, then recalculates the model.
              Nothing is guessed, and you can see the Cypher behind each answer.
            </p>
            <div className="space-y-2">
              {STARTERS.map((s) => (
                <button
                  key={s.q}
                  disabled={busy}
                  onClick={() => submit(s.q)}
                  className="group flex w-full items-center gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-left transition hover:border-cyan-500/50 hover:bg-slate-900"
                >
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-800 text-slate-300 group-hover:text-cyan-300">
                    <Icon name={s.icon} className="h-4 w-4" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium text-slate-100">{s.q}</span>
                    <span className="block text-[11px] text-slate-500">{s.hint}</span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {history.map((qa, i) => {
          const intent = qa.answer ? INTENT[qa.answer.intent] : null;
          return (
            <div key={qa.id} ref={i === history.length - 1 ? last : undefined} className="fade-up scroll-mt-3 space-y-2">
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md bg-cyan-500 px-3.5 py-2 text-[13px] font-medium text-slate-950">
                  {qa.question}
                </div>
              </div>
              {qa.error && <div className="rounded-xl bg-rose-500/10 p-3 text-[12px] text-rose-300 ring-1 ring-rose-500/30">{qa.error}</div>}
              {qa.answer && (
                <div
                  onClick={() => onShow(qa)}
                  className={`cursor-pointer rounded-2xl rounded-tl-md border p-3.5 transition ${
                    activeId === qa.id ? "border-cyan-500/40 bg-slate-900 shadow-lg shadow-cyan-500/5" : "border-slate-800 bg-slate-900/50 hover:border-slate-700"
                  }`}
                >
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    {intent && <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${intent.cls}`}>{intent.label}</span>}
                    {qa.answer.llm && <span className="rounded-md bg-violet-500/10 px-1.5 py-0.5 text-[10px] text-violet-300">worded by {qa.answer.llm}</span>}
                    {activeId !== qa.id && qa.answer.graph && <span className="ml-auto text-[10px] text-slate-500">Click to show on graph</span>}
                  </div>
                  {qa.answer.chain.length > 1 && (
                    <div className="mb-2 rounded-xl bg-slate-950/70 p-2 ring-1 ring-slate-800">
                      <div className="mb-1 px-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">Dependency chain</div>
                      <Chain
                        steps={qa.answer.chain}
                        onPick={(id) => {
                          onShow(qa);
                          onPick(id);
                        }}
                      />
                    </div>
                  )}
                  <Markdown
                    text={
                      qa.answer.chain.length > 1 && !qa.answer.llm
                        ? qa.answer.answer
                            .split("\n")
                            .filter((l) => !/^(Main dependency chain|Impact path):/.test(l))
                            .join("\n")
                        : qa.answer.answer
                    }
                  />
                  <div className="mt-2 flex items-center justify-between border-t border-slate-800 pt-2">
                    <CypherList entries={qa.answer.cypher} />
                    {qa.answer.graph && (
                      <span className="text-[10px] text-slate-500">
                        {qa.answer.graph.shown} of {qa.answer.graph.total} cells
                      </span>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}

        {busy && (
          <div className="space-y-2 rounded-2xl border border-slate-800 bg-slate-900/50 p-3.5">
            <div className="flex items-center gap-2 text-[12px] text-cyan-300">
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cyan-400 opacity-75" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-cyan-400" />
              </span>
              Traversing the graph in Relate…
            </div>
            <div className="shimmer h-3 w-4/5 rounded" />
            <div className="shimmer h-3 w-3/5 rounded" />
            <div className="shimmer h-3 w-2/3 rounded" />
          </div>
        )}
        <div ref={end} />
      </div>

      <div className="border-t border-slate-800 bg-slate-950 p-3">
        {history.length > 0 && (
          <div className="scroll-thin mb-2 flex gap-1.5 overflow-x-auto pb-1">
            {[...STARTERS.map((s) => s.q), ...MORE].map((s) => (
              <button
                key={s}
                disabled={busy}
                onClick={() => submit(s)}
                className="shrink-0 rounded-full border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-400 transition hover:border-cyan-500/60 hover:text-cyan-200 disabled:opacity-40"
              >
                {s}
              </button>
            ))}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit(text);
          }}
          className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 p-1.5 pl-3 transition focus-within:border-cyan-500 focus-within:ring-2 focus-within:ring-cyan-500/20"
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ask why a number is what it is, or what if…"
            aria-label="Ask the analyst"
            className="min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-slate-600"
          />
          <button
            disabled={busy || !text.trim()}
            aria-label="Send"
            className="grid h-8 w-8 place-items-center rounded-lg bg-cyan-500 text-slate-950 transition hover:bg-cyan-400 disabled:bg-slate-800 disabled:text-slate-600"
          >
            <Icon name="send" className="h-4 w-4" />
          </button>
        </form>
      </div>
    </div>
  );
}
