[中文](understanding-work.md) | English

# System-Understanding Work Record Contract 1.0

UTF-8 JSON with top-level `contractVersion="1.0"`. This is module 2's process record, not the module 3 standard system model; it contains no formal document-publication license. Collections are kept even when empty. Fields not listed as optional are required; identifiers are non-empty and never reused. Times are timezone-aware ISO 8601. Tools only check structure, explicit references, and history; they do not prove an interpretation is correct, an identity is real, or an authorization source is genuine.

## Fields

`U` is `{value, reason, sourceRefs, scope, date}`: value is a string or null; unknown must state reason; known must have sources. `V` is `{status, reason}` with status current/not-revalidated/stale/unknown; anything not current must state the reason. current only means applicability was checked within the stated scope. All `sourceRefs` reference this bundle's sources.

| Object | Required fields and meaning |
| --- | --- |
| top level | contractVersion; recordId (work-series identity); snapshotVersion (positive integer); previousVersion (null for the first version, otherwise the previous integer); savedAt; synthetic (whether synthetic roles are included); project; session; inputs, sources, modules, entries, questions, decisions, freezes, revisions, impacts, moduleMappings, followups arrays; handoff; checks |
| project | id, name; goal: U (the goal, the parties served, and the sources relied on) |
| session | goal (this round's goal), scope, activeModuleIds, round (positive integer) |
| input | id (local stable id); identity: {contractVersion, seriesId, round, bundleId, digest} (SHA-256 of the original file); locator (explicit file locator; locates only, grants nothing); access (accessible/inaccessible); validity: V; goal; scope (the original scope object); result, seriesResult (the original results; the 1.0 series result is null); limitations; objects array (each {id, kind, validity: V}); reason. An inaccessible bundle keeps only previously known metadata and generates no new observations; incompatible versions are rejected |
| source | id; kind (investigation/owner/interpretation); actor, date, scope, statement; representation (original/summary); synthetic; intent (report/confirm/freeze); validity: V; inputRef ({inputId, objectId} for investigation sources, otherwise null); sourceRefs (the sources an interpretation relies on) |
| module | id, name, purpose, boundary, basis (strings); status (candidate/agreed/retired); sourceRefs; codeMapping (string array of code units; a mapping only); relatedModuleIds. agreed must have an owner confirm/freeze source; retired modules are still kept |
| entry | id, version (positive integer); moduleId (module id; may be null only for solution/design to mean project-level rationale, in which case relatedModuleIds must be non-empty); kind (purpose/capability/object/rule/scenario/connection/technology/plan/solution/design); statement, scope; sourceRefs; implementation, usage, planning: U (three independent dimensions); review: {status: proposed/confirmed/disputed, sourceRefs}; validity: V; freezeRefs; relatedEntryRefs; relatedModuleIds. confirmed must have an owner confirm/freeze source |
| question | id, question, reason, impact, neededFrom, scope, next; route (evidence/owner/both); moduleIds, entryRefs, sourceRefs, relatedQuestionIds; answer: U; status (open/resolved/deferred); statusReason; resolutionSourceRefs. resolved must have a known answer and a resolution source; deferred must have a source and a deferral reason and is still undecided |
| decision | id, statement, reason, scope, date; questionIds, entryRefs, sourceRefs (non-empty) |
| freeze | id, entryRefs (non-empty, exact versions), confirmationRef (owner, intent=freeze), date, scope, limitations, sourceRefs (basis). Entry freezeRefs and this table agree bidirectionally; confirmation targets only the explicitly shown entryRefs and is never inferred from ordinary approval |
| revision | id, beforeRefs, afterRefs, sourceRefs (all non-empty); reason; impactRefs (impacts ids). Old entries are kept; the new version must share the id with an incremented version; freezes are not inherited |
| impact | id, entryRefs (including affected dependents), sourceRefs, reason; status (review/resolved); resolutionSourceRefs. review means review-needed; the frozen baseline is not deleted; resolved must have resolution support |
| moduleMapping | id; kind (rename/split/merge); fromIds, toIds, entryRefs, questionIds, sourceRefs; reason, date; previousNames (array of pre-rename names). Splits/merges create new module ids and retire the old modules; ownership changes are expressed through entry revisions, and freezes still point to the old versions |
| followup | id, questionId, inputId, request (module 1's original QUESTION structure), responseInputId (null if not returned), response (null if not returned, otherwise module 1's original response structure). questionId is a local association and never mixes into request.itemRefs/gapRefs; associating a response re-checks the bundle digest and the complete original request body; historical replay never alters the body or poses as a new investigation |
| handoff | scope, next, limitations (string arrays). The summary is generated from this bundle and adds no facts |
| checks | mechanical, host, independent, each {status: passed/failed/not-run, source, date, reason}. The product's three layers are independent and are not inherited from input-bundle results |

Entry references are uniformly `id@version`; ids allow only letters, digits, `_`, `-`, and versions increment from 1. All historical entries are kept; the current entry is the highest version of the same id. Event ids of source, freeze, revision, impact, etc. are unique across the whole series. External sources must not be identified by observation id or absolute path alone: they must bind both input.identity and objectId. Importers keep the whole object index and object validity; reading a referenced bundle does not revalidate the original repository.

A business module's description consists of `modules` and their understanding entries. Independently readable cross-module relationships use `kind=connection`, stating in `statement` and `scope` the trigger conditions, both parties' responsibilities, and the outcome. `relatedModuleIds` and `relatedEntryRefs` locate the related modules, rules, and sources.

### Design-Rationale Entries

In the "requirements → solution → design" thread, requirements reuse the module `purpose` and `kind=purpose` entries; `kind=solution` records the chosen solution approach and core trade-offs; `kind=design` records why boundaries, key states, or guards are set as they are. Both kinds may be project-level (`moduleId=null`, with `relatedModuleIds` listing the involved modules) or module-level.

- Repository documents, architecture decision records, and source-code intent annotations count only as document claims: recorded with an `investigation` source and `review.status=proposed`.
- With no leads, the AI derives the draft from the investigated implementation: recorded with an `interpretation` source (`sourceRefs` pointing to the investigation sources relied on), `review.status=proposed`, consistent with orphan-implementation inference.
- Document–implementation conflict: two entries of the same kind (one document claim, one implementation observation) cross-reference each other via `relatedEntryRefs` and are linked by one `question` with `route=both`; after the owner rules, a `decision` is written, the outdated side's source gets `validity.status=stale` with a reason, and the original source and entry are kept, not deleted.
- Unanswered items keep `proposed` and `open` questions and must not be recorded as confirmed at handoff.

## Saving and Change

The authorized output root and working directory are provided explicitly by the caller, never inferred from input.locator or the original investigation roots. Output rejects links and path escapes; single-writer lock, expected-version and input-snapshot baseline checks, full snapshot validation, SHA-256-bound pointer. Persist the new snapshot first, then atomically update CURRENT.json; old versions and orphan snapshots are kept, and temporary files are never auto-adopted. Version numbers may have gaps left by interruptions. Loading reports the last committed version; a failed write must not claim the answer was saved. macOS/POSIX is the currently validated scope.

Historical sources and entries cannot be overwritten; a historical entry's freeze references and review metadata may be updated, but the original review sources cannot be deleted; changes to content, applicable scope, or implementation/usage/planning values must create a revision. Revisions must record the before/after relation. Impacts propagate only along explicit relatedEntryRefs; relations that cannot be exhausted go into handoff.limitations. A module rename keeps the id; splits/merges keep the mapping, the questions' old and new associations, and the frozen old baseline. The summary carries versions and snapshot digests and can be rebuilt when stale.

## Specification Field Mapping

| Specification requirement | Fields/procedures |
| --- | --- |
| system-understanding receiving scope, rough understanding, co-drafting modules | inputs; project.goal; modules.status/basis/codeMapping; understanding procedures |
| current state vs. planning, business–technology relations, cross-module scenarios | entries' three-dimensional U, kind, relatedModuleIds/relatedEntryRefs; sources kept independent; configuration is not treated as production fact |
| targeted follow-up | questions.route, followups; module 1's original QUESTION/response, separately authorized by the host |
| owner-review questioning after explanation, progressive deepening, routing and reuse | questions reason/impact/route/answer/associations; review procedures |
| unknowns, deferrals, a round not being the end | U.reason, question.status/next, handoff.scope/limitations, checks |
| partial freezes, ordinary approval, correction and change | review, freezes with exact versions and owner sources, revisions, impacts |
| understanding-records independent continuation, state and provenance | project/session/modules/entries/sources; version-bound overview/handoff |
| question-decision trail, split/merge history | questions/decisions/revisions/moduleMappings; historical objects never deleted |
| recovery boundaries, summary limits, layered acceptance | snapshotVersion/previousVersion, CURRENT.json, handoff/checks |

Everything under `contracts/examples/` is synthetic and cannot serve as real owner answers or real system implementation evidence. For concrete save, recovery, and follow-up operations see [storage.md](../references/storage.en.md) and [investigation.md](../references/investigation.en.md).
