import type { Scalar } from "./types";

/** Format a cell value using a hint from its Excel number format. */
export function fmtValue(v: Scalar | undefined, fmt?: string | null): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "TRUE" : "FALSE";
  if (typeof v !== "number") return String(v);
  const f = fmt ?? "";
  if (f.includes("%")) return `${(v * 100).toFixed(1)}%`;
  const cur = f.includes("$") ? "$" : "";
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (a >= 1e9) return `${sign}${cur}${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${sign}${cur}${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${sign}${cur}${(a / 1e3).toFixed(1)}K`;
  if (a >= 100 || Number.isInteger(v)) return `${sign}${cur}${a.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  return `${sign}${cur}${a.toPrecision(3)}`;
}

export function fmtPct(x: number | null | undefined): string {
  if (x === null || x === undefined) return "n/a";
  const s = (x * 100).toFixed(1);
  return `${x >= 0 ? "+" : ""}${s}%`;
}

/** Parse what a user types into the what-if box: "10%", "1.2m", "150k", "0.08". */
export function parseInput(text: string, fmt?: string): number | null {
  const t = text.trim().toLowerCase().replace(/[$,\s]/g, "");
  const m = t.match(/^(-?\d*\.?\d+)(%|k|m|b)?$/);
  if (!m) return null;
  const n = parseFloat(m[1]);
  switch (m[2]) {
    case "%":
      return n / 100;
    case "k":
      return n * 1e3;
    case "m":
      return n * 1e6;
    case "b":
      return n * 1e9;
  }
  // "8" in a percent-formatted cell means 8%.
  if ((fmt ?? "").includes("%") && Math.abs(n) >= 1) return n / 100;
  return n;
}

export const RISK_LABEL: Record<string, string> = {
  circular_reference: "Circular references",
  hardcoded_constant: "Hidden constants",
  orphan_input: "Orphan inputs",
  formula_drift: "Formula drift",
  hardcoded_override: "Hardcoded overrides",
  single_point_of_failure: "Single points of failure",
  hidden_input: "Hidden inputs",
  blank_reference: "Blank references",
  error_value: "Error values",
  broken_reference: "Broken references",
};

export const SEVERITY_STYLE: Record<string, string> = {
  high: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
  medium: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  low: "bg-sky-500/15 text-sky-300 ring-sky-500/30",
};
