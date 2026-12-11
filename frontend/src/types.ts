export type Scalar = number | string | boolean | null;

export interface CellNode {
  id: string;
  key: string;
  sheet: string;
  address: string;
  row: number;
  col: number;
  kind: "formula" | "number" | "text" | "bool" | "date" | "empty" | "error";
  formula: string | null;
  value: Scalar;
  fmt: string;
  source: string;
  label: string;
  row_label: string;
  col_label: string;
  downstream: number;
  upstream: number;
  direct_in: number;
  direct_out: number;
  level: number;
  cycle_id: number;
  risk_score: number;
  hidden: boolean;
  is_assumption: boolean;
  is_metric: boolean;
  depth?: number;
  risks?: string[];
  focus?: boolean;
}

export interface LineItemNode {
  id: string;
  kind: "lineitem";
  role: "metric" | "assumption" | "formula" | "input";
  label: string;
  sheet: string;
  row: number;
  cells: number;
  downstream: number;
  upstream: number;
  level: number;
  risk_score: number;
  cycle_id: number;
  hidden: boolean;
  risks: string[];
}

export type GraphNode = CellNode | LineItemNode;

export interface GraphEdge {
  source: string;
  target: string;
  weight?: number;
}

export interface CypherEntry {
  cypher: string;
  note: string | null;
}

export interface GraphPayload {
  nodes: GraphNode[];
  edges: GraphEdge[];
  total: number;
  shown: number;
  truncated: boolean;
  upstream?: number;
  downstream?: number;
  cypher?: CypherEntry[];
}

export interface WorkbookProps {
  id: string;
  name: string;
  filename: string;
  uploaded_at: string;
  sheets: number;
  cells: number;
  formulas: number;
  edges: number;
  assumptions: number;
  metrics: number;
  cycles: number;
  headline: string | null;
}

export interface Summary {
  workbook: WorkbookProps;
  sheets: { name: string; hidden: boolean; cells: number; formulas: number }[];
  risks: { type: string; severity: string; n: number; cells: number }[];
  metrics: CellNode[];
  assumptions: (CellNode & { metrics: number })[];
  top_impact: { id: string; key: string; label: string; downstream: number } | null;
  cypher: CypherEntry[];
}

export interface Risk {
  id: string;
  type: string;
  severity: "high" | "medium" | "low";
  title: string;
  detail: string;
  recommendation: string;
  impact: number;
  score: number;
  cell_count: number;
}

export interface RiskRow {
  risk: Risk;
  keys: string[];
  cells: string[];
}

export interface ChainStep {
  label: string;
  sheet: string;
  key: string;
  id: string;
  value: number | null;
  fmt: string;
  cells: number;
}

export interface Answer {
  intent: string;
  target: CellNode | null;
  answer: string;
  draft: string | null;
  facts: Record<string, unknown>;
  graph: GraphPayload | null;
  highlight: string[];
  chain: ChainStep[];
  cypher: CypherEntry[];
  llm: string | null;
}

export interface CellDetail {
  cell: CellNode;
  precedents: CellNode[];
  dependents: CellNode[];
  precedent_count: number;
  dependent_count: number;
  formula_group: { shape: string; cells: number; example: string } | null;
  risks: Risk[];
  impacts_metrics: { key: string; label: string }[];
  cypher: CypherEntry[];
}

export interface WhatIfResult {
  key: string;
  value: number;
  affected: number;
  changed: number;
  changes: {
    key: string;
    id: string;
    label: string;
    before: number | null;
    after: number | null;
    fmt: string;
    is_metric: boolean;
    change: number | null;
  }[];
  cypher: CypherEntry[];
}

export interface UploadResult {
  id: string;
  workbook: WorkbookProps;
  risk_count: number;
  timings: Record<string, number>;
}
