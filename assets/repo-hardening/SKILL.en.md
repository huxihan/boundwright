---
name: repo-hardening
description: Use when hardening a target repository around its native tech stack by combining Module 1 technical profiles with owner-approved Module 4 Statechart blueprints: module boundary gates, layered minimal regression test nets, dual-granularity ratchet baselines, and minimal regression command routing.
---

[中文](SKILL.md) | English

# Module 5: Repository Hardening Orchestration, Coverage Reconciliation, and Minimal Regression Routing (`repo-hardening`)

This module is not a bolt-on runtime that replaces the user project's test framework. It is a **"hardening orchestration protocol + contract coverage reconciliation ledger + minimal regression router + zero-dependency supervisory checker."** Every pure-logic seam, unit test, contract test, targeted E2E test, and static boundary configuration that lands in the target repository is built **100% with the target project's own language and testing tech stack**; this module's Python 3 standard-library scripts are responsible for aligning with that tech stack, intercepting out-of-bounds modifications, reconciling coverage completeness, and verifying genuine green-light receipts from the host runner.

For the contract definition see [hardening.en.md](contracts/hardening.en.md); for a minimal manifest example see [minimal-manifest.json](contracts/examples/minimal-manifest.json); for the architecture design see [repo-hardening.md](../../docs/design/repo-hardening.md) (Chinese).

## Upstream Admission Discipline (Never Skip)

1. **Both sources required**: You must obtain both the `technicalProfile` from the Module 1 investigation bundle (language, package manager, native test framework, linter) and the single-track `statechart-ir.json` ratified by the owner in Module 4.
2. **Approval and source-hash verification**:
   - Modules in `draft` (not yet ratified) or `needs-review` (model changes caused an `approvedDigest` mismatch) must never be issued mandatory hardening work; they must first be returned to Module 4 for owner re-review;
   - Modules at `L0` (`deferred`) are registered only as peripheral black-box protected zones (`black-box-protected-zone`); their directories must never be touched;
   - Before writing code, use `hardening_cli.py plan` to verify that the SHA-256 of controlled business source files matches the Module 1 investigation receipt; if the source has drifted, first run a supplementary investigation or execute Module 3 `reanchor_evidence`.
3. **Protect user-authored assets**: Pre-existing native unit or E2E test files are always registered into the ledger via non-invasive adoption (`adopted-existing`); silently overwriting them is strictly forbidden.

## The Standard Six-Step Build-and-Verify Workflow

### 1. Generate the Initial Hardening Plan and State Matrix Vectors (`plan`)

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py plan \
  --ir <path/to/statechart-ir.json> \
  --investigation <path/to/bundle.json> \
  --workspace <target-repo-root>
```

The generated `.boundwright/hardening/` atomic snapshot contains: the `hardening-manifest.json` bound to host test-runner templates, the dual-granularity ratchet baseline `ratchet-baseline.json`, and per-state-machine `matrix-vectors/<machine-id>.json` files.

### 2. Configure Native Module Boundaries in the Target Repo + Extract Zero-Dependency Pure Kernels / Sprouts

- **Native rules first**: In the target repository, prefer ecosystem-native boundary constraints (for example, ESLint `no-restricted-imports` and `tsconfig.json` `paths` for TS/JS, `internal/` for Go, ArchUnit for Java, and converged explicit public export modules for Python), and write the native check commands into the module's `staticCheckCommands`.
- **Governance-level-controlled surgery**:
  - `L1` (zero legacy refactoring): freeze the legacy ratchet; adding new control-flow branches inline into entangled files in `entangledPaths` is strictly forbidden; incremental logic goes into zero-dependency `Sprout` pure units matching `allowedNewFileGlobs`, with the original call site changed only by a single-line hook-in;
  - `L2` (minimally invasive kernel extraction): keep the outer framework/transaction shell untouched and extract zero-IO state-transition or rule-decision pure functions following the `seamExtraction` pattern;
  - `L3` (full form): the state kernel and shell are isolated into separate packages, and all entry points (including legacy compatibility entry points) uniformly call the pure kernel.
- **Iron law of the pure kernel**: The pure state kernel and `Sprout` units must never import the databases, networks, heavy frameworks, or dynamic-import primitives listed in `forbiddenImports` (`__import__`, `importlib`, `eval`, dynamic `require`).

### 3. Build the Three-Tier Minimal Effective Test Net Around the Host's Native Framework and Register It in the Ledger

Strictly following `matrix-vectors/<machine-id>.json` and the `coverageLedger`, use the target repository's own test runner (`jest` / `vitest` / `pytest` / `unittest` / `go test` / `playwright`, etc.) to build three tiers of tests:

1. **Tier 1 — intra-module state and guard unit tests**:
   - `VERIFIED` → genuine positive state-transition assertions;
   - `FORBIDDEN` → genuine rejection/exception negative assertions;
   - `DRIFT` → explicit drift regression-anchor assertions (upgraded to positive assertions and the ratchet tightened after the historical drift is fixed);
   - `PLAN` / `GAP` → **must use the host test framework's native `todo` / `skip` markers** (such as `it.todo`, `test.skip`, `@unittest.skip`); writing empty `pass` bodies, `assert True`, or weak non-null-only assertion stubs (such as `assert x is not None`, `toBeDefined()`) that fake a pass is strictly forbidden;
   - If several mandatory state transitions share one parameterized or composite test function, each target must explicitly declare a distinct `subcaseToken` that genuinely exists in the function body.
2. **Code-level regression guards (`regressionGuards`)**: for genuine coverage gaps in local data boundaries or I/O shells that do not change macro-level state flow, use `bw guard add` (or `bw guard add --post-hoc` after a hotfix) to bind the protected source paths `watchedPaths`, the triggering scenario, the protection rationale, and the native test. These support later `bw guard merge` consolidation, `bw guard reanchor` path re-anchoring, and `bw guard retire` retirement — never stuff microscopic implementation nodes into the panoramic state graph.
3. **Tier 2 — cross-module boundary contract tests**: for handoff boundaries with `required=true` in `contractTargets` (especially when the adjacent peer is an `L0` deferred black-box legacy module), lock down the input/output DTO, event, and read-only contracts of the public entry points.
4. **Tier 3 — targeted integration / E2E smoke tests for high-risk coordination chains**: add only 1–2 targeted smoke tests covering core flows of cross-module `coordination-protocol` state machines; blindly piling up full slow UI E2E suites is strictly forbidden.

### 4. Compute the Minimal Regression Command Set and Capture Genuine Host Run Receipts (`route` & `record-run`)

After every hardening session or subsequent incremental requirement change, first compute the minimal regression set that exactly matches the change radius, then execute it and capture receipts:

```sh
# Preview the minimal regression commands for the current change set (Radius 0 out-of-bounds interception / Radius 1 intra-module runs only Tier 1 plus guards hitting watchedPaths / Radius 2 automatic cross-boundary escalation)
python3 assets/repo-hardening/scripts/hardening_cli.py route --workspace <target-repo-root>

# Actually run the routed host-native commands and seal exit codes plus a source-tree digest into run-receipts.json (add --all-tiers for a first full reconciliation; performance-tuning workpacks may append --workpack <name> --metric <metric>=<value>)
python3 assets/repo-hardening/scripts/hardening_cli.py record-run --workspace <target-repo-root>
```

When a guard test fails at runtime, the receipt automatically carries `triggeredGuards`, reviving the triggering scenario and protection rationale recorded at the time. The verification report explicitly splits module-level `coreVerified` (pure-kernel and guard unit tests) from `shellStatus` (cross-module contract/smoke live-run status: `verified / not-required / unverified / blocked-by-env / stale`); if the target environment lacks external middleware so Tier 2/Tier 3 cannot run for now, you must honestly preserve the `partial-blocked-by-env` / `static-verified` and `shellStatus != "verified"` states and report the blocking reason to the user — **never fake a core-only pass as full test consolidation**.

### 5. Static Reconciliation Verification and One-Way Ratchet Tightening (`verify` & `tighten`)

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py verify --workspace <target-repo-root> --require-runtime
python3 assets/repo-hardening/scripts/hardening_cli.py tighten --workspace <target-repo-root>
```

When fixing historical `DRIFT` items or eliminating legacy violation signatures pushes counts below the baseline, run `tighten` to tighten the baseline one way and prevent debt regression. Also, during workpack closeout, run the pure standard-library code-hygiene inspection (`inspect_code_hygiene`) to check the net added/removed line ratio of the change, bare exception-swallowing branches (`bareExceptCount == 0`), redundant pass-through wrapper functions, and control-flow nesting spikes, and perform subtraction-based denoising (Unslop).

### 6. Export the Verification Evidence Packet and Hand It to a Context-Free Independent AI Blind Audit (`audit-packet` and `bw workpack audit`)

```sh
python3 assets/repo-hardening/scripts/hardening_cli.py audit-packet \
  --workspace <target-repo-root> \
  --old-ir <baseline-ir.json> \
  --new-ir <updated-ir.json> \
  --output <audit-packet-dir>
```

Only after the full-repo hardening `audit-packet` returns `status="ready-for-blind-audit"` (or, for routine cross-module / high-risk `L3` workpacks, after `bw workpack audit <name> --export --workspace .` exports an incremental blind-audit packet) may you launch an **independent read-only review subagent (`research`) with no access to the main session's chat history** to directly review the blind-audit evidence packet plus the new native tests and pure-kernel source, hunting for empty inputs, concurrent re-entry, vacuously-true assertions, or contract regressions. The work item may close only after the verdict receipt is registered via `bw workpack audit <name> --verdict passed|blocked --scenario "..."`.
