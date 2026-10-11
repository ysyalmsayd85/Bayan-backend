# KNOWLEDGE_GRAPH_REPORT.md

**Project:** Bayan backend
**Method:** Analysis of the Graphify knowledge graph `.graphify/graph.json` (produced by `graphify . --mode deep --directed --wiki --graphml`), `.graphify/GRAPH_REPORT.md`, `.graphify/wiki/` (409 wiki pages), and `.graphify/studio.html`.
**Confidence legend:** `EXTRACTED` = measured from the graph. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Graph Statistics (`EXTRACTED`)

| Metric | Value |
|---|---|
| Nodes | 9,265 |
| Links (directed) | 37,460 |
| Hyperedges | 6 |
| Communities | 408 |
| Directed | true |
| Multigraph | true |
| topology_signature | present (graph identity hash) |

Node file_types (`EXTRACTED`): code 6,466 · rationale 2,674 · document 125.

## 2. Link / Relation Mix (`EXTRACTED`)

| Relation | Count | Meaning |
|---|---|---|
| `uses` | 25,551 | function/type references |
| `method` | 3,115 | class member ownership |
| `rationale_for` | 2,679 | design rationale/decisions tied to code |
| `contains` | 2,646 | module↔symbol containment |
| `calls` | 1,675 | call edges |
| `imports_from` | 1,105 | import edges |
| `inherits` | 391 | inheritance |
| `references` | 188 | free references |
| `conceptually_related_to` | 55 | semantic linkage (LLM) |
| `shares_data_with` | 49 | data-shape coupling |
| `semantically_similar_to` | 5 | semantic clones |
| `triggers` | 1 | behavioral trigger |

Confidence distribution (`EXTRACTED`): INFERRED 25,622 · EXTRACTED 11,836 · AMBIGUOUS 2. The high INFERRED share reflects AST/LLM-derived edges; EXTRACTED edges anchor them at symbol locations.

## 3. Graph Hub Structure

- **God nodes** (highest in-degree, `EXTRACTED`): `AppError` (1,849 edges), `Ok` (1,624), `Err` (1,515), `Result` (1,386), `Book` (367), `User` (339), `BookRepo` (314), `RequestStatus` (308), `UserRepo` (300), `TenantContext` (290).
- Interpretation (`INFERRED`): the shared `Result`/`AppError` hub is the cost of the Result-style error strategy — every use case funnels through it. This is a *stable, intentional* dependency (fine), but it means any signature change to `Result` ripples across 288 importers (DEPENDENCY_REPORT §1).

## 4. Community Structure (408 communities)

- Communities are strongly file/domain-local: Community 0 = error hierarchy, 1 = user mappers, 2 = UserRepo adapters, 3 = BookRepo, 27 = `BaseScraperAdapter` family, etc. (`EXTRACTED` via GRAPH_REPORT.md community labels).
- 408 communities for 650 modules ⇒ mostly one community per file (high cohesion), with a handful of shared-hub communities spanning many files (`INFERRED`).

## 5. Hypergraph

- 6 hyperedges (`EXTRACTED`) capture multi-member relations the dyadic edge model can't express (e.g., "interface X is implemented by adapters A/B/C", or multi-role feature wiring). Details in GRAPH_REPORT.md.

## 6. Surprising Connections (from GRAPH_REPORT.md, `EXTRACTED`)

- Cross-domain edges that graph analysis surfaced (scraper adapters ↔ notification dispatchers, admin routers ↔ LLM gateways, etc.) flagged as non-obvious coupling. High-value items are reproduced in DEPENDENCY_REPORT §7 (hidden coupling).

## 7. How the Graph Was Built

- Pipeline: detect → prepareSemanticDetection → extract (AST) → semantic (LLM subagent fragments, merged) → merge → build(directed) → cluster (408 communities) → report → exports (graphml/svg/studio/wiki).
- AST extraction: 9,254 nodes / 40,804 edges. Merged AST+semantic: 9,379 nodes / 41,080 edges (`EXTRACTED`). Final graph 9,265 nodes / 37,460 edges after community/cluster processing.

## 8. Graph Quality

- Location-precise edges (`source_file`/`source_location` on every link) make every edge auditable (`EXTRACTED`).
- Semantic relations (55 conceptually_related, 49 shares_data, 5 semantically_similar) are sparse but high-signal; low recall of semantic edges is expected without an ANTHROPIC key in CI (`AMBIGUOUS`).
- `AMBIGUOUS` edges (2) carry the only contradictory evidence in the graph — inspect via studio.html (`EXTRACTED`).

## 9. Recommendations

| # | Recommendation | Severity |
|---|---|---|
| G1 | Treat `Result`/`AppError` hub changes as cross-cutting (288/279 importers) | high |
| G2 | Use the 2 `AMBIGUOUS` edges as a review checklist item | low |
| G3 | Regenerate the graph on every significant refactor to verify acyclic + hub stability | medium |
| G4 | Use `.graphify/wiki/` (409 pages) as onboarding docs; keep in sync with the repo | low |

Artifacts: `.graphify/graph.json`, `.graphify/graph.graphml`, `.graphify/graph.svg`, `.graphify/graph.html`, `.graphify/GRAPH_REPORT.md` (1,838 lines), `.graphify/wiki/`, `.graphify/studio/`.
