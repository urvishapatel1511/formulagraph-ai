import { useEffect, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import dagre from "cytoscape-dagre";
import type { GraphNode, GraphPayload } from "../types";
import { fmtValue } from "../format";
import Icon from "./Icon";

cytoscape.use(dagre);

const COLORS: Record<string, string> = {
  assumption: "#fbbf24",
  metric: "#34d399",
  formula: "#38bdf8",
  input: "#94a3b8",
  empty: "#f87171",
};

function roleOf(n: GraphNode): string {
  if (n.kind === "lineitem") return n.role;
  if (n.is_assumption) return "assumption";
  if (n.is_metric) return "metric";
  if (n.kind === "formula") return "formula";
  if (n.kind === "empty") return "empty";
  return "input";
}

function short(s: string, n = 26) {
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

function toElements(p: GraphPayload): ElementDefinition[] {
  const ids = new Set(p.nodes.map((n) => n.id));
  const nodes: ElementDefinition[] = p.nodes.map((n) => {
    const role = roleOf(n);
    const size = Math.min(62, 22 + 9 * Math.log10(1 + (n.downstream ?? 0)));
    // One short line per node keeps dense graphs readable; details live in the Inspector.
    const label = n.kind === "lineitem" ? short(n.label, 22) : `${short(n.label, 18)} ${fmtValue(n.value, n.fmt)}`;
    return {
      data: {
        id: n.id,
        label,
        tip: n.kind === "lineitem" ? `${n.label} · ${n.sheet} · ${n.cells} cell(s)` : `${n.label} · ${n.key}`,
        role,
        color: COLORS[role] ?? COLORS.input,
        size,
        risky: (n.risks?.length ?? 0) > 0 ? 1 : 0,
        cycle: n.cycle_id > 0 ? 1 : 0,
        hidden: n.hidden ? 1 : 0,
        focus: "focus" in n && n.focus ? 1 : 0,
        // Always-labelled nodes: inputs, risks, the focus cell and end-of-chain KPIs.
        key:
          role === "assumption" ||
          (n.risks?.length ?? 0) > 0 ||
          ("focus" in n && n.focus) ||
          (role === "metric" && (n.downstream ?? 0) <= 2)
            ? 1
            : 0,
        depth: "depth" in n && n.depth !== undefined ? n.depth : n.level,
      },
    };
  });
  const edges: ElementDefinition[] = p.edges
    .filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target)
    .map((e) => ({
      data: {
        id: `${e.source}->${e.target}`,
        source: e.source,
        target: e.target,
        w: Math.min(6, 1 + Math.log10(e.weight ?? 1) * 1.5),
      },
    }));
  return [...nodes, ...edges];
}

const STYLE: cytoscape.StylesheetJson = [
  {
    selector: "node",
    style: {
      "background-color": "data(color)",
      "background-opacity": 0.9,
      width: "data(size)",
      height: "data(size)",
      label: "data(label)",
      color: "#cbd5e1",
      "font-size": 13,
      "text-max-width": "120px",
      // Non-key labels disappear when they'd render below 9px; hover or zoom shows them.
      "min-zoomed-font-size": 9,
      "text-wrap": "wrap",
      "text-valign": "bottom",
      "text-margin-y": 4,
      "text-outline-color": "#020617",
      "text-outline-width": 2,
      "border-width": 0,
      "transition-property": "opacity, border-width, border-color, background-opacity",
      "transition-duration": 250,
    },
  },
  { selector: "node[risky = 1]", style: { "border-width": 3, "border-color": "#f43f5e" } },
  { selector: "node[cycle = 1]", style: { "border-width": 3, "border-color": "#c084fc", "border-style": "double" } },
  { selector: "node[hidden = 1]", style: { "background-opacity": 0.45, "border-style": "dashed", "border-width": 2, "border-color": "#e2e8f0" } },
  { selector: "node[role = 'empty']", style: { "background-opacity": 0.2, "border-width": 2, "border-style": "dashed", "border-color": "#f87171" } },
  { selector: "node[focus = 1]", style: { "border-width": 4, "border-color": "#f8fafc" } },
  {
    selector: "edge",
    style: {
      width: "data(w)",
      "line-color": "#334155",
      "target-arrow-color": "#475569",
      "target-arrow-shape": "triangle",
      "arrow-scale": 0.7,
      "curve-style": "bezier",
      opacity: 0.8,
      "transition-property": "opacity, line-color, width",
      "transition-duration": 250,
    },
  },
  { selector: "node[key = 1], node.hover", style: { "min-zoomed-font-size": 0 } },
  { selector: "node.hover", style: { color: "#f8fafc", "z-index": 20 } },
  { selector: ".dim", style: { opacity: 0.12 } },
  {
    selector: "node.path",
    style: {
      opacity: 1,
      "border-width": 4,
      "border-color": "#22d3ee",
      "font-weight": "bold",
      color: "#f8fafc",
      "min-zoomed-font-size": 0,
      "z-index": 10,
    },
  },
  {
    selector: "edge.path",
    style: {
      opacity: 1,
      width: 4,
      "line-color": "#22d3ee",
      "target-arrow-color": "#22d3ee",
      "line-style": "dashed",
      "line-dash-pattern": [8, 4],
      "z-index": 10,
    },
  },
  { selector: "node:selected", style: { "border-width": 5, "border-color": "#f8fafc", "overlay-opacity": 0 } },
];

interface Props {
  payload: GraphPayload | null;
  highlight: string[];
  onSelect: (id: string) => void;
  onExpand: (id: string) => void;
  selectedId: string | null;
}

export default function GraphView({ payload, highlight, onSelect, onExpand, selectedId }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const timers = useRef<number[]>([]);
  // Label size in graph units that renders at ~11px on screen at the fitted zoom.
  const labelPx = useRef(13);
  const handlers = useRef({ onSelect, onExpand });
  handlers.current = { onSelect, onExpand };

  // Create the Cytoscape instance once.
  useEffect(() => {
    const cy = cytoscape({
      container: ref.current,
      style: STYLE,
      minZoom: 0.05,
      // Fitting a 1–2 node path must not blow it up to fill the screen.
      maxZoom: 1.6,
      boxSelectionEnabled: false,
    });
    cy.on("tap", "node", (e) => handlers.current.onSelect(e.target.id()));
    cy.on("dbltap", "node", (e) => handlers.current.onExpand(e.target.id()));
    cy.on("mouseover", "node", (e) => e.target.addClass("hover").style("font-size", labelPx.current));
    cy.on("mouseout", "node", (e) => {
      e.target.removeClass("hover");
      if (!e.target.data("key") && !e.target.hasClass("path")) e.target.removeStyle("font-size");
    });
    cyRef.current = cy;
    if (import.meta.env.DEV) (window as unknown as { __cy: Core }).__cy = cy;
    // Marching-ants animation on the highlighted path.
    let offset = 0;
    const ant = window.setInterval(() => {
      offset = (offset + 1) % 24;
      cy.edges(".path").style("line-dash-offset", -offset);
    }, 50);
    const ro = new ResizeObserver(() => cy.resize());
    if (ref.current) ro.observe(ref.current);
    return () => {
      ro.disconnect();
      window.clearInterval(ant);
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  const clearTimers = () => {
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
  };

  // Load a new graph: layout, then reveal it level by level like a live traversal.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    clearTimers();
    cy.elements().remove();
    if (!payload || payload.nodes.length === 0) return;
    cy.add(toElements(payload));
    const big = payload.nodes.length > 250;
    cy.layout({
      name: "dagre",
      rankDir: "LR",
      nodeSep: big ? 8 : 50,
      rankSep: big ? 60 : 90,
      edgeSep: 6,
      animate: false,
    } as cytoscape.LayoutOptions).run();
    // Leave room for the floating toolbar (top) and legend/zoom controls (bottom).
    cy.fit(undefined, 64);
    labelPx.current = Math.min(26, Math.max(13, 11 / cy.zoom()));
    cy.nodes().style("text-max-width", `${Math.round(labelPx.current * 9)}px`);
    cy.nodes("[key = 1]").style("font-size", labelPx.current);

    const byDepth = new Map<number, cytoscape.CollectionReturnValue>();
    cy.nodes().forEach((n) => {
      const d = Math.abs(Number(n.data("depth") ?? 0));
      byDepth.set(d, (byDepth.get(d) ?? cy.collection()).union(n));
    });
    const levels = [...byDepth.keys()].sort((a, b) => a - b);
    if (levels.length > 1) {
      cy.elements().style("opacity", 0);
      const shown = new Set<string>();
      const step = Math.max(25, Math.min(120, 1800 / levels.length));
      levels.forEach((lv, i) => {
        timers.current.push(
          window.setTimeout(() => {
            const ns = byDepth.get(lv)!;
            ns.forEach((n) => {
              shown.add(n.id());
            });
            ns.style("opacity", 1);
            ns.connectedEdges().forEach((e) => {
              if (shown.has(e.source().id()) && shown.has(e.target().id())) e.style("opacity", 0.8);
            });
          }, i * step),
        );
      });
      timers.current.push(
        window.setTimeout(() => {
          cy.elements().removeStyle("opacity");
        }, levels.length * step + 150),
      );
    }
  }, [payload]);

  // Highlight a path: light up nodes in order, then the edges between them.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes(".path").removeStyle("text-valign text-margin-y");
    cy.nodes(".path[key = 0]").removeStyle("font-size");
    cy.nodes(".path[key = 1]").style("font-size", labelPx.current);
    cy.elements().removeClass("path dim");
    const present = highlight.filter((id) => cy.getElementById(id).nonempty());
    if (present.length === 0) return;
    const delay = payload && payload.nodes.length > 1 ? 1900 : 0;
    const t0 = window.setTimeout(() => {
      cy.elements().addClass("dim");
      const step = Math.max(40, Math.min(160, 2400 / present.length));
      present.forEach((id, i) => {
        timers.current.push(
          window.setTimeout(() => {
            const n = cy.getElementById(id);
            n.removeClass("dim")
              .addClass("path")
              .style({
                "font-size": labelPx.current * 1.1,
                // Alternate above/below so neighbouring path labels don't collide.
                "text-valign": i % 2 ? "top" : "bottom",
                "text-margin-y": i % 2 ? -4 : 4,
              });
            if (i > 0) {
              const e = cy.getElementById(`${present[i - 1]}->${id}`);
              e.removeClass("dim").addClass("path");
            }
          }, i * step),
        );
      });
      timers.current.push(
        window.setTimeout(() => {
          const els = present.reduce((acc, id) => acc.union(cy.getElementById(id)), cy.collection());
          cy.animate({ fit: { eles: els, padding: 80 }, duration: 600, easing: "ease-in-out-cubic" });
        }, present.length * step),
      );
    }, delay);
    timers.current.push(t0);
  }, [highlight, payload]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().unselect();
    if (selectedId) cy.getElementById(selectedId).select();
  }, [selectedId, payload]);

  const zoomBy = (f: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.animate({ zoom: { level: cy.zoom() * f, position: { x: cy.width() / 2, y: cy.height() / 2 } }, duration: 200 });
  };
  const fitAll = () => cyRef.current?.animate({ fit: { eles: cyRef.current.elements(), padding: 64 }, duration: 300 });

  return (
    <div className="grid-bg absolute inset-0">
      <div ref={ref} className="h-full w-full" />
      {payload && payload.nodes.length > 0 && (
        <>
          <div className="glass absolute bottom-4 right-4 z-10 flex flex-col overflow-hidden rounded-xl">
            {(
              [
                ["plus", "Zoom in", () => zoomBy(1.3)],
                ["minus", "Zoom out", () => zoomBy(1 / 1.3)],
                ["fit", "Fit to screen", fitAll],
              ] as [string, string, () => void][]
            ).map(([icon, label, fn]) => (
              <button
                key={icon}
                onClick={fn}
                title={label}
                aria-label={label}
                className="grid h-9 w-9 place-items-center text-slate-300 transition hover:bg-slate-800 hover:text-white"
              >
                <Icon name={icon} />
              </button>
            ))}
          </div>
          <Legend />
        </>
      )}
    </div>
  );
}

function Legend() {
  const [open, setOpen] = useState(true);
  const items: [string, string][] = [
    ["Assumption", COLORS.assumption],
    ["Formula", COLORS.formula],
    ["KPI / metric", COLORS.metric],
    ["Data input", COLORS.input],
  ];
  return (
    <div className="glass absolute bottom-4 left-4 z-10 rounded-xl px-3 py-2 text-[11px] text-slate-300">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-6 font-medium text-slate-400 hover:text-slate-200">
        Legend
        <Icon name={open ? "down" : "chevron"} className="h-3.5 w-3.5" />
      </button>
      {open && (
        <div className="mt-2 grid grid-cols-2 gap-x-5 gap-y-1.5">
          {items.map(([l, c]) => (
            <span key={l} className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: c }} />
              {l}
            </span>
          ))}
          <span className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full ring-2 ring-rose-500" /> Has a risk
          </span>
          <span className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full ring-2 ring-purple-400" /> Circular
          </span>
          <span className="col-span-2 flex items-center gap-2">
            <span className="h-0.5 w-4 bg-cyan-400" /> Traversal path · size = cells it feeds
          </span>
          <span className="col-span-2 mt-0.5 text-slate-500">Click to inspect · double-click to trace</span>
        </div>
      )}
    </div>
  );
}
