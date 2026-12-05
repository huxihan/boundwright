# Repository Hardening Contract (Single Track 1.0)

[中文](hardening.md) | English

Module 5, `repo-hardening`, consumes both the Module 1 investigation technical profile (`technicalProfile`) and the Module 4 `statechart-ir.json` (`contractVersion="1.0"`) that is bound to a model digest and ratified by the owner, turning the business model contract and governance levels into **a layered minimal regression test ledger, default-deny scoping and boundary gates, a dual-granularity legacy-exemption ratchet, and minimal regression command routing that follow the target repository's native tech stack**.

Module 5's own planning, reconciliation, gating, and routing scripts remain **100% Python 3 standard library (zero third-party `pip` dependencies)**; the unit tests, contract tests, targeted E2E tests, and boundary configurations that land in the target repository use **100% the target repository's own native language and test frameworks**.

## Managed Snapshot Directory Layout (`.boundwright/hardening/`)

Uses the same `CURRENT.json + snapshots/snapshot-NNNNNNNN/` atomic pointer and `commit.json` SHA-256 digest chain storage as Modules 3/4, compatible with macOS/POSIX `dir_fd` and standard AI agent sandboxes:

```text
.boundwright/hardening/
  CURRENT.json                              Atomic version pointer (kind="repo-hardening", revision, digest)
  snapshots/snapshot-00000001/
    commit.json                             Controlled file set with per-file SHA-256 digests
    hardening-manifest.json                 Hardening master manifest (host tech stack, source anchoring, module policies, coverage ledger, routing index, freshness gates)
    ratchet-baseline.json                   Model-level + file-level dual-granularity legacy-exemption ratchet baseline (no-increase)
    run-receipts.json                       Ledger of genuine execution receipts for host-native test and static check commands
    matrix-vectors/<state-machine-id>.json  Platform-independent State x Event four-status verification target vectors
```

## Upstream Admission and Pre-Write Safety Constraints

1. **Dual-source alignment**: At least one Module 1 investigation record (or profile object) containing a `technicalProfile` and one `statechart-ir.json` with `contractVersion="1.0"` must both be provided.
2. **Mandatory governance-state gates**:
   - If any module is in `needs-review` (or recomputing `module_binding` mismatches `decision.approvedDigest`), issuing hardening tasks is immediately blocked;
   - If the target module is in the unratified `draft` state, issuing mandatory rework tasks is immediately blocked;
   - Modules at `L0` (`deferred`) are registered only as `black-box-protected-zone` with `tasks=[]`; no mandatory rework items are generated, and their directories must never be touched by the default-deny scope guard.
3. **Pre-write source hash anchoring (`sourceAnchors`)**: Verify that the current SHA-256 of controlled source files matches the digest receipts in Module 1 `materials[].reads` (or the planning baseline digests); if unregistered source drift (`drifted`) is found, destructive writes are immediately blocked and the drifted file list is reported. Historical offline drills (no workspace source checkout) are explicitly marked `historical-unverified`, with a maximum verification level no higher than `plan-only`.
4. **Non-destructive protection of handwritten assets (`existingHandwrittenTests`)**: Automatically identify and register pre-existing handwritten test files; silently overwriting unmanaged user-authored files is strictly forbidden. The `adopted-existing` mode binds existing native test cases to the coverage ledger non-invasively.

## Core Structure of `hardening-manifest.json`

| Top-level field | Type and contract constraints |
| --- | --- |
| `contractVersion` | Fixed to `"1.0"` |
| `manifestId` | Non-empty string, stable identity within the series |
| `generatedAt` | Timezone-aware ISO 8601 timestamp |
| `project` | `{id, name}`, consistent with `statechart-ir.project` |
| `upstream` | `{statechartIr: {irVersion, contractVersion: "1.0", digest, model}, investigations: [{id, seriesId, round, digest}]}` |
| `hostStack` | `{languages[], packageManager, monorepoProjects[], unitRunner, contractRunner, smokeRunner, linter, tsconfigPaths[], profileRefs[]}` |
| `sourceAnchors` | `{mode: "workspace"\|"historical", allVerified: bool, files: [{path, expectedDigest, actualDigest, digestScope, status, materialRef}]}` |
| `existingHandwrittenTests` | `[{path, sha256, discoveredFrom, protection: "preserve-never-overwrite"}]` |
| `protectedZones` | Array of peripheral protected zones (including `L0` black-box adjacent modules, `sharedObjects`, `sharedInfra`) |
| `modules` | Array of per-module hardening configs (`moduleId`, `governanceLevel`, `governanceStatus`, `approvedDigest`, `mode`, `ownedPaths`, `publicEntryPaths`, `pureKernelPaths`, `pureKernelGlobs`, `entangledPaths`, `allowedNewFileGlobs`, `forbiddenImports`, `gates`, `staticCheckCommands`, `testSuites`) |
| `coverageLedger` | Two-way reconciliation ledger of three-tier native tests and regression guards: `{tier1UnitMatrix[], tier2BoundaryContracts[], tier3TargetedSmoke[], regressionGuards?[]}` |
| `routingIndex` | Minimal regression routing index: `{moduleOwnedMap, publicEntryPaths, sharedObjectPaths, freshnessWatchPaths, guardWatchPaths?}` |
| `freshnessGates` | Array of derived-asset synchronization gates: `[{id, moduleIds[], sourcePaths[], sourceAggregateDigest, targetPath, targetDigest, rebuildCommand}]` |
| `verificationStatus` | `"plan-only" \| "static-verified" \| "runtime-verified" \| "partial-blocked-by-env"` |

### Three-Tier Native Test Coverage Ledger and Code-Level Regression Guards (`coverageLedger`)

1. **`tier1UnitMatrix[]` (intra-module state and guard unit tests)**: one target record per non-entry transition of each state machine `{targetId, moduleId, stateMachineId, transitionId, kind, diagnosticStatus, requiredAssertionKind, boundTestFile, boundCaseName, subcaseToken?, adoptionMode, status}`:
   - `VERIFIED` (`allowed`) → `positive-assertion` (must bind a genuine positive assertion);
   - `FORBIDDEN` → `negative-assertion` (must bind a genuine rejection/throwing negative assertion);
   - `DRIFT` → `drift-regression-anchor` (must bind an explicit drift-anchor assertion, upgraded to a positive assertion after the fix);
   - `PLAN` / `GAP` → `native-todo-or-skip` (must be marked with the host test runner's native `todo`/`skip`; faking green lights with empty function bodies, `pass`, `assert True`, or weak non-null/defined-only assertion stubs is strictly forbidden);
   - When multiple targets share the same parameterized/composite test function `(boundTestFile, boundCaseName)`, each must explicitly declare a distinct non-empty `subcaseToken` that genuinely appears in the test function body.
2. **`tier2BoundaryContracts[]` (cross-module boundary contract tests)**: correspond to associated boundaries in `contractTargets` `{targetId, moduleId, boundaryId, peerModuleIds[], diagnosticStatus, aligned, required, boundTestFile, boundCaseName, subcaseToken?, status}`. When the module is `L2/L3`, or the adjacent peer is an `L0` deferred module and the boundary is aligned, `required=true`.
3. **`tier3TargetedSmoke[]` (targeted integration/E2E smoke for high-risk coordination chains)**: minimal smoke targets are generated only for `coordination-protocol` or multi-module coordination state machines when the host has a `smokeRunner` `{targetId, moduleId, stateMachineId, required, boundTestFile, boundCaseName, subcaseToken?, status}`.
4. **`regressionGuards?[]` (optional code-level regression guards)**: distill genuine pitfalls in local data boundaries or I/O shells that do not change macro-level state flow `{guardId, moduleId, status: "active"|"superseded"|"retired", watchedPaths[], scenario, reason, boundTestFile, boundCaseName, subcaseToken?, command, originWorkpack?, supersededBy?, retiredReason?, createdAt, updatedAt}`. In repositories where `bw plan` has not yet run, guards are staged in `.boundwright/workpacks/guards.json`; when `build_plan` runs, it automatically validates them and absorbs active guards belonging to `active-hardening` modules.

## Dual-Granularity Ratchet Structure of `ratchet-baseline.json`

```json
{
  "contractVersion": "1.0",
  "irDigest": "<64-hex>",
  "updatedAt": "2026-11-25T00:00:00+00:00",
  "modules": {
    "<moduleId>": {
      "modelMetrics": {
        "driftTransitions": {"baseline": 1, "rule": "no-increase", "refs": ["..."]},
        "driftBoundaries": {"baseline": 0, "rule": "no-increase", "refs": []},
        "architectureSmells": {"baseline": 1, "rule": "no-increase", "refs": ["..."]}
      },
      "fileMetrics": {
        "server/posts/service.py": {
          "baseline": {"heavyImports": 0, "privateCrossImports": 0, "reverseInfraImports": 0, "branchPoints": 2},
          "metrics": ["drift-transition"],
          "rule": "no-increase"
        }
      }
    }
  }
}
```

## Minimal Regression Routing and Live Run Receipts (`run-receipts.json`)

- **Three-level change routing radius**:
  - `radius=0 (out-of-scope-blocked)`: the change set contains paths outside `allowedOwned` and `allowedNewFileGlobs` (including `L0` black-box adjacent modules) → immediately blocked;
  - `radius=1 (module-internal)`: changes are confined to module-private implementation and the module's own unit tests, without touching `publicEntryPaths`, `boundaries`, `sharedObjects`, or cross-module freshness sources → routes only this module's static boundary gates + Tier 1 native unit tests + `active` regression guard commands hit by `watchedPaths` (or guard test files), skipping guards for unrelated source files;
  - `radius=2 (cross-boundary-escalated)`: changes touch public handoff entry points, shared contract definitions, or cross-module derived template sources → automatically escalates to route Tier 1 unit tests + hit regression guards + associated Tier 2 boundary contract tests + bound Tier 3 targeted E2E smoke tests + derived-asset freshness gates.
- **Live run receipts (`run-receipts.json`)**: each receipt records `{receiptId, command, tier, moduleIds[], exitCode, workspaceDigest, executedAt, durationMs, stdoutTail, stderrTail, triggeredGuards?}`; when a guard command fails (`exitCode != 0`), it attaches `triggeredGuards: [{guardId, scenario, reason}]` as needed. Without a live-run receipt matching the current `workspaceDigest` with `exitCode == 0`, promoting the status to `runtime-verified` is forbidden, and issuing a `passed` blind-audit acceptance packet is forbidden.

## Example and Self-Check Commands

For a synthetic minimal manifest see [minimal-manifest.json](examples/minimal-manifest.json). Validation commands:

```sh
python3 assets/repo-hardening/scripts/hardening_store.py validate assets/repo-hardening/contracts/examples/minimal-manifest.json
python3 -m unittest discover -s tests/repo-hardening
```
