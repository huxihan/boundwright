---
name: document-expression
description: Express the single-track standard understanding model as an L0 Feature & Boundary Map plus L1/L2 Statechart dual-track blueprints (Markdown/Mermaid/static SVG text track + single-file offline inspector.html), with Mini-TLC model checking, four-state diagnostics, design-pattern governance prescriptions, and controlled-change construction packets; never fabricates business facts.
---

[中文](SKILL.md) | English

First restore the Module 3 model (only `contractVersion="1.0"` is accepted), then read the blueprint configuration and the owner's existing governance decisions. Per the [Document Expression Contract](contracts/document-expression.en.md), use `expression_readiness.evaluate` to check readiness for the explicit module scope; an existing confirmation for the same scope is reused directly. Task completion or freezing does not automatically approve all content.

- Organizing blueprint layers, diagrams, and matrices: read [Reading Structure and Diagram Selection](references/expression.en.md).
- Output, verification, and version traceability: generate `statechart-ir.json` and the delivery package per the expression contract; when the model changes, re-judge the affected scopes, output the progress/regression ledger with `blueprint_diff`, and never overwrite user-edited files.

## Working Order

1. **L0 panorama**: module responsibility territories, cross-module call/data read-write prohibitions and handoff contracts, readiness and risk counts. Business partitioning follows Module 2; reading groups belong to the view only.
2. **L1 module skeleton**: the pinned Mini-TLC risk slice first (shortest counterexamples, deadlocks, unreachable states, UNHANDLED_GAP, DRIFT), then the compound statechart backbone; modules without state machines show only boundary and rule summaries.
3. **L2 contract details**: the State x Event completeness matrix, transition contract cards, governance recommendation cards, and source re-check entries.

## Discipline

- Expression cannot add facts. Four-state diagnostics come only from the model's explicit claims, confirmations, gaps, and `conformance`. When trigger conditions, exception destinations, or cross-module constraint evidence are missing, honestly draw a `GAP` or return to Module 3 for supplementation with proofreading via Module 2; never draw "return to initial state" or "automatic retry success" into formal paths.
- Mini-TLC is only bounded checking: when GAPs or orthogonal regions exist, honestly report the limited scope; never present a locally counterexample-free result as a completeness proof over the full state space.
- Governance recommendations must bind to this repository's evidence, a precise scope, pattern-level paved roads, and a legacy-exemption ratchet; generic doctrine without evidence must not appear. The level (L0–L3) is decided by the owner per module and bound to the current module governance summary via `governance_planner.decision_for`; a stale summary automatically turns into `needs-review`.
- For requirement changes, first export the construction contract packet with `change_scope.export`: only the `owned` whitelist may be modified, entangled units can only be bypassed via `Sprout`, adjacent modules are protected zones (those deferred at L0 are black boxes and non-blocking), and unaligned handoffs or blocking GAPs are preconditions that block work.
- The text track (`.md` + `.mmd` + `.svg` + matrix tables) must fully preserve all transitions, four-state labels, and constraints without executing any script; `inspector.html` is an enhanced gatekeeping console making zero external network requests. Actual rendering, semantic fidelity, and real reader feedback are recorded separately; checks that were not executed stay not-run.
