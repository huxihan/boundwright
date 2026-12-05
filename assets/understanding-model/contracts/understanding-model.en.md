[中文](understanding-model.md) | English

# Standard Understanding Model Contract (Single-Track 1.0)

`contractVersion` must be `"1.0"`. The validator, storage loader, knowledge export, and Module 4 projection immediately reject any other version (any non-`1.0` version) or input containing removed fields (such as `originModel`, `state` elements, or `transitions` relations), reporting that the legacy contract version is unsupported; no migrator, downgrade branch, or silent field dropping is provided.

Task files still use the [Task Contract](module-tasks.en.md): the N confirmed modules correspond strictly to N current tasks; candidate modules do not create tasks.

## Top-Level Structure

| Field | Description |
| --- | --- |
| `contractVersion` | Fixed at `"1.0"` |
| `modelId` / `revision` / `previousRevision` / `savedAt` | Series identity and committed version; `savedAt` carries a timezone |
| `synthetic` / `project` / `scope` | Synthetic marker, project identity, and scope (inherited from Module 2) |
| `inputs` | Module 2 `understanding-work` snapshot original text + SHA-256; `locator` is never opened automatically |
| `partition` | The complete partition inherited from Module 2: `moduleIds` (confirmed) / `candidateIds` / `retiredIds`; any candidate makes it `pending` |
| `modules` / `claims` / `elements` / `relations` | Versioned, append-only core semantic objects |
| `stateMachines` | **First-class layered state machines** (versioned, append-only) |
| `architectureSmells` | **Four classes of business-architecture and verifiability smells** (versioned, append-only) |
| `codeOwnership` | **Three-bucket code ownership** index: `owned` / `sharedInfra` / `entangledDrift` |
| `questions` / `impacts` | Open questions and review events (non-deletable) |
| `revisions` | Semantic revision trail (revised claims reset to `proposed`) |
| `reanchors` | Evidence reanchoring trail (business confirmations preserved) |
| `comparisons` / `semanticReviews` / `limitations` / `checks` | Input comparisons, scope-bound semantic reviews, limitations, and layered check status |

Versioned objects are referenced by `id@version`; the same `id` can belong to only one grouping; `version>1` must have exactly one `revisions` or `reanchors` record carrying forward the previous version.

## Modules

`id/name/status/purpose/boundary` must exactly match the explicit upstream module version; `coreRefs` point to this module's claims.

- `coverage`: nine dimensions `purpose / actors / objects / rules / scenarios / stateMachines / connections / technology / planning`, with status `described | unknown | not-analyzed | not-applicable`. `described` and `not-applicable` must have references; anything not `described` must state a reason. The `stateMachines` dimension, when `described`, may only reference state machines; when `not-applicable` it references supporting claims (e.g. "pure conversion and rule judgment with no cross-step state retention"). The first six dimensions are the core dimensions of the formal blueprint.
- `smellReview`: records the screening conclusion for each of the four smell classes as `found | not-found | not-analyzed | not-applicable`. `found` must precisely list this module's current `architectureSmells` of the same class; when same-class smells exist the conclusion can only be `found`; `not-found` and `not-applicable` require supporting claims; `not-analyzed` requires a reason — **unscreened must not be presumed to mean the legacy code has no smells or already has pure in-memory second-level testability**.
- `aliases` / `gaps`: alias scope does not extend beyond the module; gaps can only explain empty fields.

## Claims

`kind` ∈ `observed | reported | design-intent | inferred | unknown`. `observed` must have an `investigation` source; `inferred` requires a basis. The three dimensions `implementation / usage / planning` each record a value or an unknown reason. `review.status=confirmed` must exactly match the upstream confirmed entry in body text, scope, and three-dimension status (a reanchored version may differ only in `implementation.sourceRefs/date`). `freezeRefs` must point to the original entry version in the frozen baseline. `context` records subject, scenario, conditions, exceptions, and applicable scope.

## Elements and Relations

Element `kind` ∈ `actor | capability | object | rule | scenario | technology | stage | code-unit | runtime-participant | concept | event | rationale`. **The element set does not include `state` elements**; states exist only inside state machines. `rule.details` contains `conditionRefs/effectRefs/exceptionRefs/unknownRefs` (`exceptionRefs` are rule-applicability exceptions, not program exceptions); `scenario.details` explicitly expresses ordering, branching, retry, and parallelism via `steps/links/parallelGroups`, and a step's `stateChangeRefs` may only reference state-machine transitions as `"<state machine>@<version>#<transition id>"`; `stage.details.moduleScopes` is consistent with the owning modules.

### Design Rationale Element `rationale`

`rationale` is an additive extension (the contract version remains `1.0`; older models without this type remain legal). It carries one link of a project or module's "requirement → solution → design" rationale chain:

```json
{"kind": "rationale", "moduleIds": ["…"], "claimRefs": ["currently adopted statement claims"],
 "details": {"scope": "project | module", "layer": "requirement | solution | design",
             "conflictClaimRefs": ["claims conflicting with the adopted statement (document vs code)"],
             "staleClaimRefs": ["document claims judged stale and quarantined"]}}
```

- With `scope=module` it belongs to exactly one module; with `scope=project`, `moduleIds` lists all involved modules.
- The adopted, conflicting, and stale claim groups must be locatable and mutually non-overlapping; claims in `staleClaimRefs` must have `validity.status` of `stale`, and stale claims cannot serve as adopted statements.
- Status is entirely derived, never stored separately: adopted claim `review=confirmed` → confirmed; non-empty `conflictClaimRefs` → document-vs-code conflict pending confirmation; adopted claim `inferred` or any other unconfirmed claim → pending confirmation (inference marked as speculative rationale); no element → missing.
- Inferred statements are `inferred` + `review=proposed`; document claims are kept as claims with investigation sources; once judged stale, the claim gets `validity=stale` and moves into `staleClaimRefs`, with the original claim and source history preserved.
- Claims referenced by `rationale` elements must not be projected as planned or unimplemented requirements (even if their `kind=design-intent`); the requirement link defaults to the module `purpose`, and a `layer=requirement` element is created only when a finer-grained statement is needed.

Relation `kind` ∈ `contains | uses | governs | operates-on | precedes | handoff | depends-on | implements | calls | owns-data | reads | writes | produces | consumes` (**the `transitions` relation no longer exists**). `handoff` requires at least two modules, each party's responsibilities, conditions, and results. Every relation carries `conformance`:

```json
{"status": "conforms | conflicts-intent | cleanup-planned", "reason": "", "claimRefs": []}
```

Non-`conforms` must state a reason, reference the violated intent claim, and the relation's own claims must contain implementation observation evidence (`observed` or `implementation.value`); drift cannot be marked on speculation.

## First-Class Layered State Machines (`stateMachines`)

Only two `kind` values are allowed:

- `entity-lifecycle`: persistent lifecycle entities (must provide `subjectRef` pointing to an `object`/`concept` element; record a gap if not yet modeled);
- `coordination-protocol`: high-risk coordination protocols involving concurrency mutual exclusion, external dependency probing, or multi-step rollback compensation.

Pure stateless computation and static field validation **must not** fabricate state machines; they are recorded as rule or action claims referenced by migration guards (the constructor `model_authoring.state_machine` directly rejects any other `kind`).

```json
{
  "id": "commit-protocol", "version": 1, "kind": "coordination-protocol", "name": "Snapshot Commit Protocol",
  "moduleIds": ["snapshot"], "claimRefs": ["c-flow@1"], "subjectRef": null,
  "states": [{"id": "building", "name": "Candidate Build", "kind": "compound", "parentStateId": null, "regionId": null, "claimRefs": ["c-flow@1"]}],
  "regions": [{"id": "r1", "parentStateId": "building", "name": "Parallel Region", "claimRefs": []}],
  "events": [{"id": "stage-error", "name": "Stage Error", "claimRefs": ["c-rollback@1"]}],
  "transitions": [{"id": "t-build-error", "fromStateId": "building", "toStateId": "rollback", "eventId": "stage-error",
                   "kind": "allowed", "guardRefs": [], "effectRefs": [], "claimRefs": ["c-rollback@1"],
                   "codeUnitRefs": ["snapshot-store"], "unknownRefs": [],
                   "conformance": {"status": "conforms", "reason": "", "claimRefs": []}}],
  "notApplicable": [{"stateId": "precheck", "eventId": "stage-error", "claimRefs": ["c-conflict@1"], "reason": "…"}],
  "invariants": [{"id": "inv-verified-before-publish", "kind": "required-guard", "targetStateId": "published",
                  "requiredGuardRefs": ["verify-rule@1"], "claimRefs": ["c-verify@1"]}],
  "gaps": []
}
```

Structural constraints (mechanically validated):

1. State `kind` ∈ `initial | normal | compound | terminal`. `initial` is a pseudostate: exactly one at the top level; exactly one per compound state (or per orthogonal region of it); exactly one incoming entry transition with no event and a definite target; cannot be transitioned into. Non-initial states must have a supporting claim or a gap.
2. `parentStateId` may only point to compound states and must be acyclic; the region owning a `regionId` must hang under the same parent compound state.
3. Non-initial transitions must be triggered by declared events and have supporting claims; terminal states cannot have outgoing transitions; `fromStateId` may be a compound state, denoting an escape hatch applying uniformly to all descendants (e.g. unified rollback), with explicit child-state declarations taking precedence.
4. An explicit `kind="forbidden"` transition must have `toStateId` of `null` and be bound to a rejection rule or error-outcome claim; downstream generates negative fool-proofing verification.
5. `kind="allowed"` with `toStateId=null` means **an unknown trigger outcome** and must be registered in `gaps` as `transitions.<index>.toStateId` (usually `status="unknown"` with an associated question); never fabricate a default terminal state or "automatic success". Unknown concurrency join points are likewise recorded as gaps.
6. `guardRefs` point to rule elements or claims; `effectRefs` point to claims; `codeUnitRefs` point to code units in `codeOwnership`; `unknownRefs` point to questions.
7. `notApplicable` declares, with justification, that a state does not receive an event (rendered as `NOT_APPLICABLE` in the matrix).
8. `invariants`: `required-guard` means all `requiredGuardRefs` must be passed before reaching `targetStateId`; `unreachable-state` means the target state must not be reachable.
9. Transition `conformance` follows the same rules as relations: drift / planned cleanup requires implementation observation evidence and the violated intent claim.

## Three-Bucket Code Ownership (`codeOwnership`)

```json
{
  "owned": [{"id": "posts-core", "moduleId": "posts", "paths": ["server/posts/service.py"], "symbols": [], "sourceRefs": ["input-…#inv-code"]}],
  "sharedInfra": [{"id": "db-middleware", "name": "Shared Database Middleware", "paths": ["server/db/middleware.py"], "sourceRefs": ["…"],
                   "reverseDependencies": [{"moduleId": "posts", "path": "server/posts/review_rules.py", "sourceRefs": ["…"], "claimRefs": ["…"]}]}],
  "entangledDrift": [{"id": "legacy-service", "paths": ["server/services/legacy_service.py"], "moduleIds": ["posts", "im"],
                      "sourceRefs": ["…"], "claimRefs": ["…"], "reason": "One file mixes core writes for post publishing and session messaging"}]
}
```

- `owned`: paths/symbols clearly owned by a single business module.
- `sharedInfra`: shared technical foundations; the default boundary rule is **no reverse dependency on any business module**; observed reverse dependencies must be written into `reverseDependencies` (diagnosed downstream as `DRIFT`).
- `entangledDrift`: one code unit mixing multiple modules' core state or data-write responsibilities; must be linked to at least two modules with evidence; **must not be force-assigned to a single module to fake tidy boundaries**.
- Unit identities are globally unique; the same path cannot appear in two units; paths are repository-relative; all require locatable sources.

`codeOwnership` is an updatable index: additions are appended by identity via `contribute` (same identity with different content goes to a conflict question, never overwritten); pure moves update paths via `reanchor_evidence`.

## Four Classes of Business-Architecture and Verifiability Smells (`architectureSmells`)

| `kind` | Meaning | Downstream Paved Road (Module 4) |
| --- | --- | --- |
| `implicit-state-flags` | Multiple booleans or scattered fields piecing together a business phase | Explicit-state-pattern pure core |
| `cross-aggregate-mutation` | Directly modifying another module's exclusive core entities or underlying storage across modules | Bounded-context aggregate-root write protection / event handoff |
| `io-entangled-decision` | Core state or rule judgment embedded in transactions, network calls, or UI side-effect hooks | Functional pure core + imperative shell seam |
| `variation-branch-sprawl` | Multiple business branches stacked on the same guard or action without a strategy extension seam | Strategy/rule plugin extension points |

Fields: `moduleIds`, `stateMachineRefs`, `locations[{path, symbol, sourceRefs}]` (at least one sourced in-repo code location), `heavyDependencies` (description of heavy external dependencies), `claimRefs`, `description`, `gaps`. A module's `smellReview` must stay consistent with these.

## Revision and Evidence Reanchoring

- `model_changes.revise`: a semantic revision appends a new version; a revised claim resets to `proposed` and its freeze is cleared; `impacts(status=review)` is registered along explicit dependencies and the related tasks return to in-progress. Changes to a state machine's states, events, guards, targets, or invariants must go through revision.
- `model_changes.reanchor_evidence`: takes effect only when the target object's **evidence projection** is completely unchanged — after removing `sourceRefs`, `codeUnitRefs`, `version` (for claims also `implementation.date`; for smells also `locations`), the business semantics must be verbatim identical; it may simultaneously update existing code units' `paths/symbols/sourceRefs` by identity or add `owned/sharedInfra` units, but cannot change buckets, change modules, or add new entanglement judgments. On success it appends a new version and a `reanchors` record, **preserving the owner's `confirmed`**, with no review impact. Any change to a business statement, guard, exception scope, or transition target is rejected and must go through standard revision. The validator re-compares the evidence projection for every `reanchors` record; forged reanchorings are rejected.
- Old references along a reanchoring chain are treated as current equivalent versions (`model_common.reanchor_successors`); the chain stops as soon as a semantic revision appears on it.

## Inheritance Under a Candidate Partition

When `partition.status="pending"`, `model_work.handoff_draft` inherits module drafts, cross-module handoffs, and project stages (plus state-machine and smell drafts) strictly by precise entry basis; no tasks are created for candidate modules, and claims involving candidate modules must not be `confirmed` or carry freezes. Shared handoffs between confirmed and candidate modules associate both sides and preserve the candidate limitation without blocking confirmed modules' progress; handoffs and stages involving candidate modules do not satisfy formal blueprint readiness.

## Semantic Review

`semanticReviews` records the explicit executor, the results of the six checks (`statement/terminology/qualifiers/flow/relations/boundaries`), and sources, and binds — by necessary dependency closure — the digests of objects, entries, sources, questions, and impacts; after any bound change, the old review no longer applies. A review does not upgrade claim confirmation.

## Examples

- [Snapshot Commit Protocol](examples/snapshot-protocol.json) (includes a compound build stage with unified rollback, a `cleanup-unknown` gap, forbidden reuse of orphaned directories, and an `io-entangled-decision` smell)
- [Multi-Module Community Business](examples/community.json) (includes a review-bypass `DRIFT`, scattered flags and side-effect hooks, cross-aggregate direct writes, variant stacking, an entangled file, shared-foundation reverse dependencies, and an unconfirmed handoff)

Examples are generated by `python3 tests/understanding-model/build_examples.py`; all are synthetic material and represent neither actual implementations nor real owner endorsement.
