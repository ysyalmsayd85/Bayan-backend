# VISUALS.md — Graph Exports & Usage Guide

**Project:** Bayan backend
**Method:** Graphify export artifacts regenerated via `graphify . --mode deep --directed --wiki --graphml`. All artifacts are derived from the same evidence graph (`.graphify/graph.json`).
**Confidence legend:** `EXTRACTED` = verified artifact exists/served.

---

## 1. Artifact Inventory (`EXTRACTED`)

| Artifact | Path | Size | Best for |
|---|---|---|---|
| Primary graph | `.graphify/graph.json` | 24.6 MB | programmatic queries (Node/Python) |
| GraphML | `.graphify/graph.graphml` | 10.7 MB | Neo4j / Gephi / yEd / Cytoscape import |
| SVG | `.graphify/graph.svg` | 8.9 MB | high-level static overview (browser/README) |
| Interactive HTML | `.graphify/graph.html` | 11.7 MB | exploration in browser |
| Report | `.graphify/GRAPH_REPORT.md` | 137 KB (1,838 L) | god nodes, communities, surprising links |
| Wiki | `.graphify/wiki/` | 409 pages | per-entity/searchable docs |
| Studio | `.graphify/studio/studio.html` | full workspace | visual graph studio with `graph.json`, `entities.json`, `reconciliation-candidates.json`, `scene.json` |

All artifacts are committed-able and re-generatable with one command (`EXTRACTED`).

## 2. How to Regenerate

```bash
graphify . --mode deep --directed --wiki --graphml
```

Re-running after a refactor verifies: (a) the graph stays acyclic, (b) hub nodes (`Result`, `AppError`) don't blow up, (c) community structure matches intended layering. Compare `topology_signature` in `graph.json` before/after to detect structural drift (`INFERRED`).

## 3. Recommended Workflows

- **Onboarding:** open `.graphify/wiki/` for a searchable glossary, then `.graphify/graph.html` for the big picture.
- **Change impact:** query `graph.json` for a symbol's in-edges to find all affected modules before editing (e.g., `Result` → 1,386 edges, `AppError` → 1,849).
- **Cycle check:** use `GRAPH_REPORT.md` community list + AST verification (0 import cycles) as the regression baseline.
- **Neo4j:** import `graph.graphml`; run layer-boundary queries (`imports_from` edge filtering) as a CI-grade guard.

## 4. Graph Quick-Reference (from KNOWLEDGE_GRAPH_REPORT §1)

- **9,265 nodes · 37,460 directed edges · 6 hyperedges · 408 communities**
- Edge relations: `uses` 25,551 · `method` 3,115 · `rationale_for` 2,679 · `contains` 2,646 · `calls` 1,675 · `imports_from` 1,105 · `inherits` 391 · `references` 188 · semantic edges 110
- Confidence: INFERRED 25,622 · EXTRACTED 11,836 · AMBIGUOUS 2
- God nodes: `AppError` 1,849 · `Ok` 1,624 · `Err` 1,515 · `Result` 1,386 · `Book` 367 · `User` 339 · `BookRepo` 314 · `RequestStatus` 308 · `UserRepo` 300 · `TenantContext` 290

## 5. Module Dependency Diagram (AST-verified, `EXTRACTED`)

```
              ┌──────────┐
              │  shared  │  ← hub: result(288)/ids(280)/errors(279)
              └────┬─────┘
                   ▲
      ┌────────────┼────────────┬─────────────┐
      │            │            │             │
┌─────┴────┐ ┌─────┴─────┐ ┌────┴──────┐ ┌────┴───────┐
│  domain  │ │  config   │ │application│ │infrastructure
└──────────┘ └───────────┘ └───────────┘ └────────────┘
                                ▲              ▲
                                └──────┬───────┘
                               ┌───────┴───────┐
                               │  presentation │
                               └───────┬───────┘
                               ┌───────┴───────┐
                               │  entrypoints  │
                               └───────────────┘
```

No upward imports; 0 cycles (`EXTRACTED`, see DEPENDENCY_REPORT §3).

## 6. Viewer Commands

```bash
# Interactive HTML (browser)
open .graphify/graph.html

# Studio
open .graphify/studio/studio.html

# GraphML → Neo4j / Gephi
# load .graphify/graph.graphml
```

**Recommendation:** commit `topology_signature` snapshots to track structural drift across PRs (`INFERRED`).
