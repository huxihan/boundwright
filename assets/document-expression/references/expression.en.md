[中文](expression.md) | English

# Organizing and Selecting Diagrams for the Three-Layer Progressive-Zoom Blueprint

First determine the expression scope and the model version used (`statechart-ir.json` binds the model digest). All readers share one single-track blueprint; filters and reading depth only switch focus — they never change business conclusions, four-state diagnostics, gap counts, or key limitations.

## The Three-Layer Structure

| Layer | Questions Answered | Carrier |
| --- | --- | --- |
| L0 Feature & Boundary Map | Why the system is split this way, what modules exist, what each solves and why it is designed so, who may call/read/write whom across modules, where drift is, which modules are ready | `index.md` module table + design-rationale reading guide section + boundary contract table + `assets/boundary-map.svg`; standalone handoff pages `relations/<id>.md` |
| L1 Module Skeleton | Where this module is most dangerous; how the core lifecycle/protocol evolves | `blueprint.md` pinned risk slice + compound state diagrams (`.svg` and `.mmd`) |
| L2 Contract Details | How each state responds to each event; each transition's guards, evidence, and governance recommendations | `blueprint.md`'s State x Event matrix, transition contract cards, governance recommendation cards; `sources.md` |

Every layer can drill down and return upward; a single-module blueprint and cross-module relation pages are readable directly from external links, without first reading the entire repository source.

## Diagram Selection

- **Cross-module boundaries** use a spatial boundary contract diagram (Mermaid flowchart + static SVG): modules as nodes, edges as calls/reads-writes/handoffs, edge labels carrying four-state text prefixes; shared-foundation reverse dependencies and entangled files are listed separately as `DRIFT`.
- **Lifecycle entities and high-risk coordination protocols** use layered compound state diagrams: nested sub-states, unified escape transitions on compound states (e.g. unified rollback), orthogonal regions. Edge labels on the diagram keep only short event names and four-state prefixes; long conditions sink to the L2 contract cards.
- **Event responses and blind spots** use the two-dimensional completeness matrix: `→target`, `⊘ forbidden`, `— not-applicable`, `? undefined`; cells inherited from a compound state are marked with their source.
- **Simple conclusions** (single static facts, branch-free conversion) use rule cards or small tables — no pseudo state-machine diagrams.
- **Design-rationale reading guide**: at the panorama layer, "core problem and backbone stage flow + module guide cards (miniature upstream/downstream handoffs, what it solves, why designed so, self-check hints)"; when drilling into a module, the four-link rationale strip "requirement → solution → design → implementation & self-check"; the text track `index.md` simultaneously outputs the "Design Rationale Reading Guide" section and preserves the text status labels `已确认` (confirmed) / `推测脉络 · 待确认` (speculative rationale · pending) / `文档与代码冲突 · 待确认` (document-code conflict · pending) / `缺失` (missing); cross-snapshot comparison (`blueprint_diff`) counts rationale confirmations, conflict determinations, and stale-document quarantines as progress, and counts newly added conflicts and implementations deviating from confirmed designs as regressions.

The four states must be distinguished by both text labels and line styles (solid `VERIFIED`, dashed `PLAN`, double-line alert `DRIFT`, dotted line pointing to a `GAP` pseudo-node) — never by color alone. The number of diagrams does not represent understanding quality; when relations are insufficient, never fabricate connections to fill diagrams.

## Risk-Slice Priority

Pinned order: invariant shortest counterexamples → non-terminal deadlocks → unreachable states → `DRIFT` transitions/boundaries → `UNHANDLED_GAP` cells → `GAP` transitions and limited-verification scopes. Every risk links to an L2 anchor.

## Post-Generation Verification

Compare against the model item by item: did a page delete key limitations, did an arrow add causality, was `PLAN` written as already implemented, was `GAP` drawn as a formal path, does a filtered view change counts. Then check actual rendering: clipping, text overlap, reading at 1000px and 375px, and the static fallback with scripts disabled. Valid syntax and a passing `expression_check` cannot replace these checks.
