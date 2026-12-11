import type {
  Answer,
  CellDetail,
  CellNode,
  GraphPayload,
  RiskRow,
  Summary,
  UploadResult,
  WhatIfResult,
  WorkbookProps,
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const wbPath = (wb: string) => `/workbooks/${encodeURIComponent(wb)}`;
const q = (params: Record<string, string | number>) =>
  "?" + new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();

export const api = {
  health: () => request<{ ok: boolean; llm: string | null }>("/health"),
  workbooks: () => request<WorkbookProps[]>("/workbooks"),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<UploadResult>("/workbooks", { method: "POST", body: fd });
  },
  demo: () => request<UploadResult>("/workbooks/demo", { method: "POST" }),
  remove: (wb: string) => request<{ deleted: string }>(wbPath(wb), { method: "DELETE" }),
  summary: (wb: string) => request<Summary>(`${wbPath(wb)}/summary`),
  overview: (wb: string) => request<GraphPayload>(`${wbPath(wb)}/graph/overview`),
  lineItem: (wb: string, sheet: string, row: number) =>
    request<CellNode[]>(`${wbPath(wb)}/lineitem${q({ sheet, row })}`),
  cell: (wb: string, key: string) => request<CellDetail>(`${wbPath(wb)}/cell${q({ key })}`),
  trace: (wb: string, key: string, direction: "up" | "down" | "both", limit = 350) =>
    request<GraphPayload>(`${wbPath(wb)}/trace${q({ key, direction, limit })}`),
  risks: (wb: string) => request<RiskRow[]>(`${wbPath(wb)}/risks`),
  search: (wb: string, text: string) => request<CellNode[]>(`${wbPath(wb)}/search${q({ q: text })}`),
  ask: (wb: string, question: string) => request<Answer>(`${wbPath(wb)}/ask`, json({ question })),
  whatIf: (wb: string, key: string, value: number) =>
    request<WhatIfResult>(`${wbPath(wb)}/whatif`, json({ key, value })),
  cypher: (wb: string, query: string) =>
    request<{ rows: Record<string, unknown>[]; query: string }>(`${wbPath(wb)}/cypher`, json({ query })),
};
