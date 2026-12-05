[中文](investigation.md) | English

# Investigation Bundle Contract 1.0

All JSON is UTF-8. All fields in the tables below are required unless noted as optional; collections are kept even when empty.
Unknown scalars uniformly use `{"value": null, "reason": "specific reason", "refs": []}`; known values use the same structure, with reason allowed to be empty.
Times are timezone-aware ISO 8601; identifiers are non-empty strings and, once allocated within a series, must not be reused. Relative paths use `/`; absolute paths, empty components, `.`, `..`, and backslashes are forbidden. A root path only denotes a local binding and grants no access permission.

## Request

| Object | Fields and types |
| --- | --- |
| request | requestId, goal (strings); goalSource (user/default); roots (array of roots); scope; context (array of sources); policy; previous (unknown-value structure whose value is the previous-bundle locator or null); followup (array of questions) |
| root | rootId, path (absolute path string); projects (array of component-project strings, with `.` for the root project); git (unknown-value structure whose value is an object of commit, branch, and workspace status) |
| scope | declared, peripheral, excluded, focus, actual (string arrays; path items carry a rootId prefix; actual only represents the actual scope within a bundle) |
| policy | outputRoot (absolute path); authorizationSource (user/host authorization statement); ignore (git/host/conservative); sensitiveRules (string array); links (reject); budgets (see below); capabilities (string array); extraActions (array of already-authorized actions) |
| budgets | candidates=2000, perFileBytes=131072, totalBytes=2097152, visibleBytes=16384, toolCalls=120, activeSeconds=900 (positive numbers, explicitly overridable) |
| followup | requestId, question, desiredObservation, priority (high/normal/low); itemRefs, gapRefs (id arrays); candidates (array of rootId/path objects) |

## Bundle

| Object | Fields and types |
| --- | --- |
| top level | investigation, request, roots, scope, materials, observations, leads, items, technicalProfile, context, gaps, discrepancies, coverage, diagnostics, handoff, idRegistry; tentativeInterpretations optional |
| investigation | contractVersion (fixed "1.0"), seriesId, id, requestId, goal, startedAt, endedAt (strings); round (integer starting at 1); previous (unknown-value structure); status (draft/finalized); result (null when draft; completed/partial/failed when finalized); resultReasons (non-empty string array); rootMappings optional (rootId, previousPath, path — explicit relocation trail) |
| material | id, rootId, path, discoveredBy (strings); type (code/config/schema/test-definition/runtime-record/documentation); readState (unread/fragment/full/skipped/unknown); reads (array of reads) |
| read | readId; round (the round the read originally happened in); originRound (immutable, equal to round); requestedRange, visibleRange (start/end line arrays, one-based closed intervals; [] for empty text); readAt; digest (SHA-256 hex, must not contain secrets); digestScope (fragment/full); processedBytes, visibleBytes (unknown-value structures); truncated, confirmedVisible (booleans); validity (current/not-revalidated/stale/changed-during-read); reason (string) |
| observation | id, statement, scope (non-empty strings); readRefs (non-empty array of readIds); validity (current/not-revalidated/stale) |
| lead | id, reason, target, question (strings); refs (array of source ids; may be empty to mean a discovered lead); status (open/resolved/deferred); observationRefs (array of observation ids) |
| item | id, category (entry/condition/state/write/side-effect/failure/config/connection); statement; observationRefs, leadRefs, relatedItemRefs, untraced (arrays); validity |
| context entry | id, kind (user-report/plan/document-claim/external-background); source, date, statement (strings); representation (original/summary); confirmation (reported/confirmed/unknown); readRefs (non-empty for document claims); url, applicableVersion (unknown-value structures, required only for external background) |
| gap / discrepancy | id, question, goal, impact, next (non-empty strings); itemRefs, refs, resolutionRefs (id arrays); status (open/resolved/deferred); blocking (boolean). A discrepancy's refs cite at least two; resolved must have resolutionRefs |
| tentativeInterpretation | id, statement; refs (non-empty array of supporting ids); counterexamples, unknowns (string arrays, at least one item); validity. Does not imply module 2 approval |
| coverage | budgets; processedBytes, visibleBytes, candidateCount, toolCalls, activeSeconds (unknown-value structures); currentReadIds (array of this round's readIds); excluded, limitations (string arrays); snapshot (must be non-atomic) |
| diagnostic | id, code, reason, affectedGoal (non-empty strings); severity (info/limitation/error); must not output secrets or sensitive paths |
| handoff | observationRefs, itemRefs, blockingGapRefs, nonBlockingGapRefs (id arrays); next (string array); responses (array of responses); checks (mechanical/host/independent, three layers); does not authorize modules 2–5 |
| response | requestId; status (processed/partial/unprocessed); observationRefs (ids of observations new this round); reason (non-empty string); processed must have observation support |
| check | status (passed/failed/not-run); source, date, reason (non-empty strings) |
| idRegistry | String array of all allocated object and read ids, including deleted objects. Later rounds keep the full set; allocating new ids never depends on paths/line numbers/digests |

## Basic Profile

technicalProfile contains facets and entries arrays. facets must have four category records — environment/dependency/selection/middleware — for every project of every rootId: rootId, project, category, status (investigated/not-found/not-investigated/not-applicable), scope, refs (array of supporting ids), reason. investigated must have supporting evidence. not-investigated is a limited result and cannot be completed.

Every entry requires: id, category (as above), name, rootId, project, environment (unknown-value structure), versions, adoption, evidenceRefs, usage, planning, rationale, dependency, itemRefs, leadRefs, gapRefs, validity.

- versions: declaredConstraint, lockedVersions, runtimeVersions are each arrays of unknown-value structures; every known value must have source refs, and a runtime-version value carries its environment and recording time.
- adoption: array; each item has status (candidate/declared/integrated/runtime-recorded/unknown), environment, date (unknown-value structures), refs; external background cannot serve as evidence of adoption by the project.
- usage, planning, rationale: each an independent unknown-value structure; known values must have refs; a rationale without historical sources must stay unknown.
- dependency: depth (direct/transitive/summary/unknown), role (runtime/development/build/optional/unknown), selectionReason, omissions (strings). Only lock-file transitive dependencies may be summarized; key dependencies are listed individually.

## References and Results

All refs point to objects within this bundle or to readIds; a bundle must not rely on previous to hide load sources. Observations may only reference reads with confirmedVisible=true. Historical records keep round/originRound; coverage.currentReadIds must contain exactly this round's reads. When a read is stale/changed-during-read, all transitively dependent objects must be stale; un-revalidated historical support propagates not-revalidated. Invalidated objects must not appear in handoff's valid sets. Revalidation produces a new readId and never rewrites the historical read content.

draft carries no terminal result. A finalized completed only means the declared goal is complete; any budget/capability limit, read error, key-profile not-investigated facet, or blocking gap forbids completed. failed when there is no trustworthy scope or not enough material to explain existing behavior; the safe valid parts may be kept as partial. An empty-directory initial survey may be completed, but must not fabricate implementation.

Pure bundle validation only reads the given JSON; it does not scan target roots and does not prove that text semantics or authorization are genuine. Actual reference re-checking is done separately by IO tools with budgets. After host output truncation, a whole receipt must not be confirmed as visible directly; re-establish verifiable fragments.

## Specification Mapping and Invocation

| Specification | Contract location |
| --- | --- |
| repository-investigation request/baseline/scope | request, roots, scope, policy |
| ignore/path/sensitive/read-only/budgets | policy, coverage, diagnostics; actual boundaries enforced by IO execution |
| target materials/results | materials, items, gaps, investigation |
| investigation-evidence versioning/stable identifiers/reads/provenance | investigation, idRegistry, materials.reads, context, observations |
| discrepancies/staleness/follow-up/layered handoff | discrepancies, validity, followup, responses, checks |
| technical-profile four facets/environment/versions/dependencies/planning/external checks | technicalProfile, context, gaps |

All examples are synthetic material, not project investigation results. Invocation:

```sh
python3 assets/repository-investigation/scripts/validate_investigation.py assets/repository-investigation/contracts/examples/minimal.json
python3 -m unittest discover -s tests/repository-investigation
```

## Current Round, Series Result, and Persistent Sessions

The persistent-session entry point uniformly outputs `contractVersion="1.0"`: investigation gains a required seriesResult (null when draft; completed/partial/failed when finalized), while result only judges this round's request goal; seriesResult additionally accounts for all unresolved blocking gaps in the series beyond this round's result. A gap may carry an optional requestIds string array; blocking gaps explicitly referenced by the current request's followup.gapRefs, whose requestIds contain the current request, or whose goal equals the current goal all affect the current result.

Diagnostics and technicalProfile.facets gain a required round, keeping the round in which they were produced/investigated. Old-round diagnostics, old-round uninvestigated profile facets, and invalidated historical reads not used by the current handoff do not automatically block the current completed; current limitations, current invalidated reads, unfinished follow-up responses, and current blocking gaps still block. gapRefs are tracking relations, not evidence dependencies for profile content; genuine readRefs, evidenceRefs, status/version sources, and related investigation items still propagate validity. Product checks are recorded independently and are not auto-promoted from result/seriesResult.

investigation_run.py provides the persistent session: before every read/enumeration/revalidation it saves a pending intent, and before returning it atomically saves the receipt, per-file cumulative totals, overall totals, call counts, candidates, and time; only metadata is saved, never source text. Cross-process resumption keeps accumulating within the same round; by default the inter-process gap counts as active time, and waiting for the user requires explicit pause/resume-time. If the last operation only has pending, the final statistics are unknown: only recover may export a draft, then a new round continues; continuing the same round to bypass limits is forbidden. Confirming visibility is also an independent persistent operation. annotate only accepts JSON fields and keeps the original state on validation failure; it never executes host-assembled code.
