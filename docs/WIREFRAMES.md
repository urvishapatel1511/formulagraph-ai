# UI wireframes

## 1. Landing

```
┌───────────────────────────────────────────────────────────────────────┐
│ ● FormulaGraph AI   Understand any spreadsheet instantly              │
├───────────────────────────────────────────────────────────────────────┤
│              (● Powered by Relate, the embedded graph DB by Neo4j)    │
│                                                                       │
│        See the hidden  DEPENDENCY GRAPH  inside Excel                 │
│     Upload a model. We graph every formula, find the risks,           │
│     and explain any number by walking the graph.                      │
│                                                                       │
│      ┌───────────────────────────────────────────────────────┐        │
│      │   Drop an .xlsx / .xlsm here, or click to browse      │        │
│      └───────────────────────────────────────────────────────┘        │
│                 [ Try the demo: startup_valuation.xlsx ]              │
└───────────────────────────────────────────────────────────────────────┘
```

## 2. Workbook workspace

```
┌──────────────┬───────────────────────────────────────────┬──────────────────────┐
│ WORKBOOK     │ [Model map] [↑Up|↕Both|↓Down] Tracing … │ AI Analyst│Insp│Cypher│
│ startup_…    │ ───────────────────────────────────────── ├──────────────────────┤
│ 6 │519│502│1071                                        │  You: Why is valua…  │
│ loaded 1.2s  │   ●Growth ──▶ ●MRR ──▶ ●Revenue ──▶ ●GP   │ ┌──────────────────┐ │
│              │      ╲                      ╲             │ │ROOT CAUSE · up   │ │
│ RISK SUMMARY │       ●Churn          ●Opex ──▶ ●EBITDA   │ │ Growth      8.0% │ │
│ ┌──────────┐ │                                   │       │ │   │              │ │
│ │ 426 cells│ │   ═══ cyan animated path ═══▶ ●FCF        │ │ MRR      1.35M   │ │
│ │ depend on│ │                                   │       │ │   │   …          │ │
│ │ Start MRR│ │        ●TV ──▶ ●EV ──▶ ●Equity ──▶ ◉Val   │ │ Valuation 12.55M │ │
│ └──────────┘ │                                           │ │ Most sensitive…  │ │
│ [4] Circular │  legend: ● assumption ● formula ● KPI     │ │ ▸ Cypher (5)     │ │
│ [2] Constants│                                           │ └──────────────────┘ │
│ [1] Drift  ▸ │ ┌ Cypher behind this view ▸ ┐             │ (chips: What if…)    │
│ [1] Orphan   │ └───────────────────────────┘             │ [ Ask about any … ]  │
│ HEADLINE KPIs│                                           │                      │
│ KEY ASSUMPT. │                                           │                      │
└──────────────┴───────────────────────────────────────────┴──────────────────────┘
```

## 3. Inspector tab (after clicking a node)

```
┌──────────────────────────┐
│ ASSUMPTION               │
│ Monthly Revenue Growth   │
│ Assumptions!B4           │
│ 8.0%                     │
│ ┌──────────┬───────────┐ │
│ │ 0        │ 415       │ │
│ │↑ upstream│↓ downstr. │ │
│ └──────────┴───────────┘ │
│ WHAT IF? [ 6%   ][Recalc]│
│  Enterprise Value 10.1M→2.1M -79% │
│ RISKS  ▣ Single point…   │
│ IMPACTS KPIs  [EBITDA]…  │
│ DEPENDS ON / FEEDS INTO  │
│ LINE ITEM CELLS B3 C3 …  │
└──────────────────────────┘
```
