import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { groupByLineItem } from "./group";
import { api } from "./api";
import type { CellDetail, CellNode, GraphPayload, RiskRow, Summary, WorkbookProps } from "./types";
import GraphView from "./components/GraphView";
import Icon from "./components/Icon";
import Sidebar from "./components/Sidebar";
import AnalystPanel, { type QA } from "./components/AnalystPanel";
import Inspector from "./components/Inspector";
import CypherConsole from "./components/CypherConsole";
import Landing from "./components/Landing";
import CypherList from "./components/CypherList";
import { fmtValue } from "./format";

type Tab = "analyst" | "inspector" | "cypher";
type Dir = "up" | "down" | "both";

const keyOf = (id: string) => id.slice(id.indexOf("::") + 2);
const isLineItem = (id: string) => id.includes("::L::");
function lineItemOf(id: string): { sheet: string; row: number } {
  const rest = id.slice(id.indexOf("::L::") + 5);
  const i = rest.lastIndexOf("!");
  return { sheet: rest.slice(0, i), row: Number(rest.slice(i + 1)) };
}
function representative(cells: CellNode[]): CellNode {
  const inputs = cells.every((c) => c.kind !== "formula");
  return cells.reduce((best, c) =>
    inputs ? (c.downstream > best.downstream ? c : best) : c.upstream >= best.upstream ? c : best,
  );
}

export default function App() {
  const [workbooks, setWorkbooks] = useState<WorkbookProps[]>([]);
  const [wb, setWb] = useState<string | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [risks, setRisks] = useState<RiskRow[]>([]);
  const [timings, setTimings] = useState<Record<string, number> | null>(null);
  const [graph, setGraph] = useState<GraphPayload | null>(null);
  const [title, setTitle] = useState("Model map");
  const [mode, setMode] = useState<"overview" | "trace" | "answer">("overview");
  const [trace, setTrace] = useState<{ key: string; dir: Dir } | null>(null);
  const [highlight, setHighlight] = useState<string[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<CellDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [lineItem, setLineItem] = useState<CellNode[] | null>(null);
  const [tab, setTab] = useState<Tab>("analyst");
  const [history, setHistory] = useState<QA[]>([]);
  const [activeQA, setActiveQA] = useState<number | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeRisk, setActiveRisk] = useState<string | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [grouped, setGrouped] = useState(true);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<CellNode[]>([]);
  // Cell-level traces of a monthly model are hundreds of near-identical nodes;
  // by default show them rolled up into line items (one box per row).
  const view = useMemo(() => {
    if (!graph || !grouped || mode === "overview") return { payload: graph, highlight };
    return groupByLineItem(graph, highlight);
  }, [graph, highlight, grouped, mode]);
  const viewSelected = useMemo(() => {
    if (!selectedId || !grouped || mode === "overview" || !detail || !wb) return selectedId;
    return `${wb}::L::${detail.cell.sheet}!${detail.cell.row}`;
  }, [selectedId, grouped, mode, detail, wb]);
  const qaId = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);

  const refreshList = useCallback(async () => {
    const list = await api.workbooks();
    setWorkbooks(list);
    return list;
  }, []);

  useEffect(() => {
    refreshList()
      .then((list) => list.length && setWb(list[0].id))
      .catch((e) => setError(`Backend not reachable: ${e.message}`));
  }, [refreshList]);

  const showOverview = useCallback(async (id: string) => {
    setGraphLoading(true);
    try {
      const g = await api.overview(id);
      setGraph(g);
      setMode("overview");
      setTitle(`${g.nodes.length} line items · ${g.edges.length} dependency links`);
      setTrace(null);
      setHighlight([]);
    } finally {
      setGraphLoading(false);
    }
  }, []);

  // Load everything for the selected workbook.
  useEffect(() => {
    if (!wb) return;
    setSummary(null);
    setDetail(null);
    setSelectedId(null);
    setHistory([]);
    setActiveQA(null);
    setActiveRisk(null);
    Promise.all([api.summary(wb), api.risks(wb), showOverview(wb)])
      .then(([s, r]) => {
        setSummary(s);
        setRisks(r);
      })
      .catch((e) => setError(e.message));
  }, [wb, showOverview]);

  const selectKey = useCallback(
    async (key: string) => {
      if (!wb) return;
      setSelectedId(`${wb}::${key}`);
      setTab("inspector");
      setDetailLoading(true);
      try {
        const d = await api.cell(wb, key);
        setDetail(d);
        setLineItem(await api.lineItem(wb, d.cell.sheet, d.cell.row));
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setDetailLoading(false);
      }
    },
    [wb],
  );

  const runTrace = useCallback(
    async (key: string, dir: Dir, mark: string[] = []) => {
      if (!wb) return;
      setGraphLoading(true);
      try {
        const g = await api.trace(wb, key, dir);
        setGraph(g);
        setMode("trace");
        setTrace({ key, dir });
        const what = dir === "up" ? "upstream of" : dir === "down" ? "downstream of" : "around";
        setTitle(`Tracing ${what} ${key} · ↑ ${g.upstream ?? 0}  ↓ ${g.downstream ?? 0}`);
        setHighlight(mark);
        setSelectedId(`${wb}::${key}`);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setGraphLoading(false);
      }
    },
    [wb],
  );

  const resolveNode = useCallback(
    async (id: string): Promise<string | null> => {
      if (!wb) return null;
      if (!isLineItem(id)) return keyOf(id);
      const { sheet, row } = lineItemOf(id);
      const cells = await api.lineItem(wb, sheet, row);
      return cells.length ? representative(cells).key : null;
    },
    [wb],
  );

  const onSelect = useCallback(
    async (id: string) => {
      const key = await resolveNode(id);
      if (key) selectKey(key);
    },
    [resolveNode, selectKey],
  );

  const onExpand = useCallback(
    async (id: string) => {
      const key = await resolveNode(id);
      if (key) {
        runTrace(key, "both");
        selectKey(key);
      }
    },
    [resolveNode, runTrace, selectKey],
  );

  const ask = async (question: string) => {
    if (!wb) return;
    const id = ++qaId.current;
    setHistory((h) => [...h, { id, question }]);
    setAsking(true);
    setTab("analyst");
    try {
      const a = await api.ask(wb, question);
      setHistory((h) => h.map((x) => (x.id === id ? { ...x, answer: a } : x)));
      setActiveQA(id);
      if (a.graph && a.graph.nodes.length) {
        setGraph(a.graph);
        setMode("answer");
        setTrace(null);
        setTitle(a.target ? `${a.target.label} = ${fmtValue(a.target.value, a.target.fmt)} · ${a.target.key}` : question);
      }
      setHighlight(a.highlight);
    } catch (e) {
      setHistory((h) => h.map((x) => (x.id === id ? { ...x, error: (e as Error).message } : x)));
    } finally {
      setAsking(false);
    }
  };

  const showQA = (qa: QA) => {
    if (!qa.answer?.graph) return;
    setActiveQA(qa.id);
    setGraph(qa.answer.graph);
    setMode("answer");
    setHighlight([...qa.answer.highlight]);
  };

  const openRisk = (r: RiskRow) => {
    setActiveRisk(r.risk.id);
    const first = r.keys[0];
    if (!first) return;
    runTrace(first, "both", r.cells);
    selectKey(first);
  };

  const load = async (fn: () => Promise<{ id: string; timings: Record<string, number> }>, label: string) => {
    setBusy(label);
    setError(null);
    try {
      const r = await fn();
      setTimings(r.timings);
      await refreshList();
      setWb(r.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  const upload = (f: File) => load(() => api.upload(f), `Building the dependency graph for ${f.name}…`);
  const demo = () => load(() => api.demo(), "Building the dependency graph for startup_valuation.xlsx…");

  useEffect(() => {
    if (!wb || search.trim().length < 2) {
      setResults([]);
      return;
    }
    const t = window.setTimeout(() => api.search(wb, search).then(setResults).catch(() => setResults([])), 200);
    return () => window.clearTimeout(t);
  }, [search, wb]);

  const remove = async () => {
    if (!wb || !confirm("Delete this workbook and its graph from Relate?")) return;
    await api.remove(wb);
    const list = await refreshList();
    setWb(list.length ? list[0].id : null);
    if (!list.length) {
      setGraph(null);
      setSummary(null);
    }
  };

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-4 border-b border-slate-800/80 bg-slate-950 px-4">
        <div className="flex items-center gap-2.5">
          <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden>
            <path d="M10 14 L21 9 M10 18 L21 23" stroke="#475569" strokeWidth="2" />
            <circle cx="8" cy="16" r="5" fill="#fbbf24" />
            <circle cx="24" cy="8" r="5" fill="#38bdf8" />
            <circle cx="24" cy="24" r="5" fill="#34d399" />
          </svg>
          <div className="leading-tight">
            <div className="text-[15px] font-semibold tracking-tight text-slate-50">FormulaGraph AI</div>
            <div className="hidden text-[11px] text-slate-500 lg:block">Understand any spreadsheet instantly</div>
          </div>
        </div>
        {workbooks.length > 0 && wb && (
          <div className="flex items-center gap-3">
            <span className="h-6 w-px bg-slate-800" />
            <div className="relative">
              <Icon name="file" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <select
                value={wb}
                aria-label="Workbook"
                onChange={(e) => {
                  setTimings(null);
                  setWb(e.target.value);
                }}
                className="max-w-60 appearance-none rounded-lg border border-slate-800 bg-slate-900 py-1.5 pl-8 pr-8 text-[12px] font-medium text-slate-200 outline-none transition hover:border-slate-700 focus:border-cyan-500"
              >
                {workbooks.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.filename} · {w.uploaded_at.slice(5, 16).replace("T", " ")}
                  </option>
                ))}
              </select>
              <Icon name="down" className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            </div>
            <div className="relative">
              <Icon name="search" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setSearch("")}
                placeholder="Search cells, e.g. EBITDA or B7"
                aria-label="Search cells"
                className="w-72 rounded-lg border border-slate-800 bg-slate-900 py-1.5 pl-8 pr-3 text-[12px] outline-none transition placeholder:text-slate-600 hover:border-slate-700 focus:border-cyan-500 focus:ring-2 focus:ring-cyan-500/20"
              />
              {results.length > 0 && (
                <div className="glass absolute left-0 top-10 z-30 max-h-80 w-96 overflow-y-auto rounded-xl p-1">
                  {results.map((r) => (
                    <button
                      key={r.id}
                      onClick={() => {
                        setSearch("");
                        runTrace(r.key, "both");
                        selectKey(r.key);
                      }}
                      className="flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left text-[12px] hover:bg-slate-800"
                    >
                      <span className="min-w-0 truncate text-slate-200">
                        {r.label} <span className="font-mono text-[10px] text-slate-500">{r.key}</span>
                      </span>
                      <span className="shrink-0 font-mono text-[11px] text-slate-400">{fmtValue(r.value, r.fmt)}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
        <div className="ml-auto flex items-center gap-2">
          {busy && (
            <span className="flex items-center gap-2 text-[12px] text-cyan-300">
              <span className="h-2 w-2 animate-ping rounded-full bg-cyan-400" />
              {busy}
            </span>
          )}
          {wb && (
            <>
              <button
                onClick={demo}
                className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] text-slate-400 transition hover:bg-slate-900 hover:text-slate-100"
              >
                <Icon name="play" className="h-3.5 w-3.5" /> Demo
              </button>
              <button
                onClick={() => fileInput.current?.click()}
                className="flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-[12px] font-semibold text-slate-950 transition hover:bg-cyan-400"
              >
                <Icon name="upload" className="h-3.5 w-3.5" /> Upload
              </button>
              <button
                onClick={remove}
                title="Delete this workbook"
                aria-label="Delete this workbook"
                className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 transition hover:bg-rose-500/10 hover:text-rose-300"
              >
                <Icon name="trash" className="h-4 w-4" />
              </button>
            </>
          )}
          <input
            ref={fileInput}
            type="file"
            accept=".xlsx,.xlsm"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload(f);
              e.target.value = "";
            }}
          />
        </div>
      </header>

      {!wb ? (
        <div className="flex-1">
          <Landing busy={busy} error={error} onUpload={upload} onDemo={demo} />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1">
          {summary ? (
            <Sidebar
              summary={summary}
              risks={risks}
              timings={timings}
              activeRisk={activeRisk}
              onRisk={openRisk}
              onCell={(k) => {
                runTrace(k, "both");
                selectKey(k);
              }}
            />
          ) : (
            <div className="w-[300px] shrink-0 space-y-3 border-r border-slate-800/80 p-4">
              <div className="shimmer h-9 w-full rounded-lg" />
              <div className="shimmer h-32 w-full rounded-xl" />
              <div className="shimmer h-6 w-2/3 rounded" />
              <div className="shimmer h-6 w-3/4 rounded" />
              <div className="shimmer h-6 w-1/2 rounded" />
            </div>
          )}

          <main className="relative min-w-0 flex-1">
            {/* Floating toolbar */}
            <div className="pointer-events-none absolute inset-x-3 top-3 z-10 flex items-start justify-between gap-3">
              <div className="glass pointer-events-auto flex min-w-0 flex-wrap items-center gap-1.5 rounded-xl p-1.5">
                <button
                  onClick={() => wb && showOverview(wb)}
                  className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] font-medium transition ${
                    mode === "overview" ? "bg-slate-800 text-slate-50" : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                  }`}
                >
                  <Icon name="map" className="h-3.5 w-3.5" /> Model map
                </button>
                {trace && (
                  <div className="flex rounded-lg bg-slate-950/60 p-0.5 ring-1 ring-slate-800">
                    {(
                      [
                        ["up", "Upstream", "up"],
                        ["both", "Both", "both"],
                        ["down", "Downstream", "arrowDown"],
                      ] as [Dir, string, string][]
                    ).map(([d, l, icon]) => (
                      <button
                        key={d}
                        onClick={() => runTrace(trace.key, d)}
                        aria-pressed={trace.dir === d}
                        className={`flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition ${
                          trace.dir === d ? "bg-cyan-500 text-slate-950" : "text-slate-400 hover:text-slate-100"
                        }`}
                      >
                        <Icon name={icon} className="h-3 w-3" /> {l}
                      </button>
                    ))}
                  </div>
                )}
                {mode !== "overview" && (
                  <button
                    onClick={() => setGrouped(!grouped)}
                    title="Switch between one box per row and one node per cell"
                    className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-[11px] font-medium text-slate-400 transition hover:bg-slate-800/60 hover:text-slate-100"
                  >
                    <Icon name="layers" className="h-3.5 w-3.5" />
                    {grouped ? "Rows" : "Cells"}
                  </button>
                )}
                <span className="mx-1 h-4 w-px bg-slate-700" />
                <span className="min-w-0 max-w-[420px] truncate px-1 text-[12px] text-slate-300" title={title}>
                  {title}
                </span>
                {graph && graph.truncated && (
                  <span className="rounded-md bg-amber-500/10 px-1.5 py-0.5 text-[11px] text-amber-300">
                    showing {graph.shown} of {graph.total} cells
                  </span>
                )}
              </div>
              {graph?.cypher && mode !== "answer" && (
                <div className="glass pointer-events-auto max-w-sm rounded-xl px-3 py-2">
                  <CypherList entries={graph.cypher} title="Cypher behind this view" />
                </div>
              )}
            </div>

            <GraphView payload={view.payload} highlight={view.highlight} onSelect={onSelect} onExpand={onExpand} selectedId={viewSelected} />

            {graphLoading && (
              <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center bg-slate-950/30">
                <div className="glass flex items-center gap-2 rounded-full px-4 py-2 text-[12px] text-cyan-200">
                  <span className="h-2 w-2 animate-ping rounded-full bg-cyan-400" /> Traversing the graph…
                </div>
              </div>
            )}
            {error && (
              <div role="alert" className="fade-up absolute bottom-4 left-1/2 z-20 flex max-w-md -translate-x-1/2 items-start gap-2 rounded-xl bg-rose-950/90 px-3.5 py-2.5 text-[12px] text-rose-100 ring-1 ring-rose-500/40 backdrop-blur">
                <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <span className="flex-1">{error}</span>
                <button onClick={() => setError(null)} aria-label="Dismiss" className="text-rose-300 hover:text-white">
                  <Icon name="x" className="h-4 w-4" />
                </button>
              </div>
            )}
          </main>

          <aside className="flex w-[400px] shrink-0 flex-col border-l border-slate-800/80 bg-slate-950">
            <div className="flex gap-1 border-b border-slate-800/80 p-1.5" role="tablist">
              {(
                [
                  ["analyst", "AI Analyst", "sparkle"],
                  ["inspector", "Inspector", "cursor"],
                  ["cypher", "Cypher", "terminal"],
                ] as [Tab, string, string][]
              ).map(([t, l, icon]) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => setTab(t)}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg py-2 text-[12px] font-medium transition ${
                    tab === t ? "bg-slate-800 text-slate-50" : "text-slate-500 hover:bg-slate-900 hover:text-slate-300"
                  }`}
                >
                  <Icon name={icon} className="h-3.5 w-3.5" />
                  {l}
                </button>
              ))}
            </div>
            <div className="min-h-0 flex-1">
              {tab === "analyst" && (
                <AnalystPanel
                  history={history}
                  busy={asking}
                  activeId={activeQA}
                  onAsk={ask}
                  onShow={showQA}
                  onPick={(id) => selectKey(keyOf(id))}
                />
              )}
              {tab === "inspector" && (
                <Inspector
                  detail={detail}
                  loading={detailLoading}
                  lineItem={lineItem}
                  onTrace={(k, d) => runTrace(k, d)}
                  onSelectKey={selectKey}
                  onWhatIf={(k, v) => api.whatIf(wb, k, v)}
                  onHighlight={setHighlight}
                />
              )}
              {tab === "cypher" && <CypherConsole wb={wb} />}
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
