[中文](understanding.md) | English

# Forming a First Product Understanding from Existing Material

First load the existing record and check the summary version and explicit inputs. With no old record, receive the investigation bundle and check versions, goals, scope, gaps, and validity. Consume the locatable parts first; partial or locally unknown boundaries do not block saving a draft. Stale sources, un-revalidated sources, and inaccessible sources are each kept as such. With only dependency declarations, configuration, or test definitions, never claim tests passed or production adoption.

Build the base understanding from the repository investigation and authorized materials. Prioritize locating the README, product descriptions, business flows, design or planning, and documents and answers the owner already provided. If the entry point to relevant materials is still missing, you may ask once: "Are there any reference or planning documents for the project? If so, just give me the path or content." When the material is enough to draft, start directly. Without documents, derive the supported parts from the business entries, objects, and scenarios already read, keeping product intent and undecided scope as unknowns.

Distinguish the goal stated in documents, directly observed implementation, owner supplements, and AI derivation. In-repository or user-provided material may itself have been generated from code analysis. When the source is known, record the generation basis, the repositories involved, the versions, and the scope. A derived description and the code it depends on count as one evidence chain; when updated or conflicting, go back to the applicable source code, explicit planning, or owner statement to re-check. When the source is unclear, mark it unknown while keeping the document's own descriptive value.

## Checking Module Boundaries Against Scenarios

State separately the business scope this round explains and the scope the material actually covers. Combine product entries, parties served, feature descriptions, business flows, and planning to find the main scenarios and the outcomes users pursue at each point. Directories, permissions, and interfaces can be follow-up leads. Facing the whole product, follow the known roles and entries into the other main scenarios, paying special attention to responsibilities beyond the most thoroughly documented flows.

Follow the scenarios to find the business outcome and rules each step is responsible for. When an entry or object is shared, check separately what outcome each responsibility decides and which rules keep applying in other scenarios. Imagine removing one connecting path: check who this responsibility can still solve what problem for, and whether it can explain its own core objects, rules, and outcomes. A responsibility may use external input; state the necessary premises through relationships. If after separation the steps can only explain the same outcome together with its key states and rules, prefer putting those steps or supporting capabilities in the same module.

Then look back at the division from the overall scenarios, checking the ownership of every main business outcome and rule, and distinguishing intra-module steps from cross-responsibility handoffs. In the draft or handoff record, briefly list the main leads, the basis, and where each went — first-level candidates, internal capabilities, pending follow-up, or out of this round's scope. When material concentrates on one part, state the scenarios already supported, the leads still to check, and the follow-up entries. Check coverage scope and single-page readability separately.

Use the material to check each candidate's current state and planning. A responsibility supported by documents or owner statements can be a candidate even if it spans repositories or has no visible implementation yet. Note separately the existing design or planning, the implementation basis, and the unknowns. Reasonable inferences that would affect boundaries but lack project basis are marked to-be-checked. In the first round, only present to the owner the key differences that would change the division, a freeze, or the planning.

The AI first compiles a short product understanding with a few candidate modules. The draft summarizes the purpose, users, or main scenarios, separating supported current capabilities from follow-up planning. When material is temporarily insufficient, mark the few gaps that would affect module division, freezing, or planning; the owner can directly correct the draft or supply more material.

Propose candidate working modules by purpose and responsibility, giving name, purpose, boundary, and basis. Put code mappings at evidence positions for back-checking implementations. Boundaries the owner approves become agreed; boundaries still to be checked stay candidate. A rename keeps the id; splits/merges keep old freezes, questions, and sources via mappings and entry revisions.

First-level modules are divided by business responsibilities that can be explained completely. A module description covers the problem it solves, the parties it serves, core concepts, main scenarios, rules, and outcomes. Put together everything needed to explain the same business, and state key exceptions and to-be-checked points within the known scope. A reader looking only at this module should understand the business it owns.

Cross-module relationships are described separately. Use one paragraph to state when it happens, which modules are involved, what each side is responsible for, and the outcome the user sees. When permissions, states, or exception conditions are involved, write the premises needed to understand the relationship. A relationship description should read independently; references serve to trace detailed rules and basis.

## Orphan Implementation (`ORPHAN_IMPL`) Clustering Inference and Low-Burden Clarification

Legacy repository investigation often finds code branches not yet attached to any known product document or owner statement (such as implicit compensation entries, companion internal helper functions, and scheduled cleanup jobs). Handling such orphan implementations must strictly observe "implementation never detaches from requirements, never misidentify, and avoid information overload":

1. **Cluster first by call chain and business context (interrogating function by function is forbidden)**: use `scripts/orphan_clustering.py` (`cluster_orphan_units`) to fold the entry handlers, downstream helper functions, and scheduled jobs under the same chain, along the call tree and directory business word stems, into module-level candidate capability clusters (each module keeps at most 3 high-value candidate inferences by default; remaining scattered branches auto-fold into the module's summary cluster, without discarding any low-level locations or evidence references).
2. **Generate basic-inference drafts with code basis**: add a readable guessed business purpose, a summary of code call-chain evidence, and a confidence note for each candidate cluster, and record them into the work record via `register_orphan_clusters` as `interpretation`-source entries with `review.status="proposed"` — never fabricate them directly into `confirmed` formal requirements without confirmation.
3. **Lightweight three-way settlement in the Q&A session with feedback sedimentation**: in the module review Q&A, present the candidate inferences to the owner with three lightweight options — (1) **adopt as a formal business requirement** (sediment as a `confirmed` `rule`/`scenario` entry), (2) **adopt with a one-sentence adjustment** (sediment per the owner's corrected true business intent), (3) **mark as historically deprecated pending cleanup** (keep the real code observation in `implementation`, sediment as a `confirmed` `plan` entry pending cleanup, without inferring the code is deleted). If the owner skips, defers, or is in rapid ice-breaking mode, keep the open questions and candidate basic inferences for handoff to module 3 (`inferred` draft assertions) and module 4 (the blueprint `ORPHAN_IMPL` clarification pending card).

## Requirements → Solution → Design Draft

Compile the three-ring draft for the whole project and each module, so people and AI can understand the software as "the solution to a problem" and have a comparison baseline for later hardening, leftover screening, and document triage:

- **Requirements**: the business problem to solve, defaulting to the module `purpose` (project level uses `project.goal`); when a finer statement is needed, record a `purpose` entry.
- **Solution** (`kind=solution`): the chosen solution approach and core trade-offs, in one sentence.
- **Design** (`kind=design`): why the module boundary, key states, or guards are set as they are, in one sentence.

Compilation order and notation (contract: see [Design-Rationale Entries](../contracts/understanding-work.en.md#design-rationale-entries)):

1. **Compile from leads when they exist**: document-claims, ADRs, and source-code intent annotations from the investigation bundle are recorded with an `investigation` source, `review=proposed`, and the source category noted; when consistent with the already-read implementation, write "document and code agree" in the basis so the owner can confirm with one click.
2. **AI derives when there are no leads**: derive a one-sentence draft only from the investigated code structure, call boundaries, guards, and module handoffs, recorded with an `interpretation` source (`sourceRefs` pointing to the investigation sources relied on) + `review=proposed`, with an evidence summary in the source statement. Never fabricate business facts beyond the material; when the basis is insufficient, create no entry and state in handoff.limitations which kind of material is missing (projected as "missing").
3. **Never rule unilaterally on document–implementation conflict**: a discrepancy in the investigation bundle becomes two entries of the same kind (document claim, implementation observation) cross-referencing via `relatedEntryRefs`, plus one `route=both` question citing both, asking the owner to rule on the current solution (phrasing: see [review.md](review.en.md#design-rationale-qa-present-the-draft-and-its-evidence-first-then-ask-the-owner-to-choose)).
4. **Project-level rationale**: overall solutions and cross-module design use solution / design entries with `moduleId=null`, listing the involved modules via `relatedModuleIds`; trunk phases reuse `plan` entries and the phase division.
5. **Suspected old-solution leftovers**: leftover leads from the investigation bundle are checked together with conflicts in the Q&A; after the owner rules them leftovers, record `plan` entries pending cleanup, keeping the code locations.

Unanswered items stay pending-confirmation and are handed to module 3: derivations as `inferred` draft assertions, conflicts as rationale elements with conflict registration — neither may be recorded as confirmed. For a synthetic example see `contracts/examples/design-rationale.json`.

## First-Round Review and Handoff

The short product understanding explains the division basis. Both the first-round draft and the business handoff document given to the owner should let the three deliverables be found directly.

- **Module division**. List module identifiers, responsibilities, boundaries, and review status. List the undecided scope affecting the overall division.
- **Relationship mapping**. List, by module identifier, the main cross-module relationships identified within this round's scope. State trigger conditions, each side's responsibilities, handoff content, and outcomes, marking the relationships still to be checked. Expanding a single description serves to check boundaries.
- **Project phase division**. For each phase, write the goal, the involved modules and their business scope in that phase, known ordering or entry conditions, and the confirmation status and basis. One module may span multiple phases, each phase relating to its concrete scope. When material only supports a partial order, keep the supported phases and the undecided boundaries.

In the first round, review the three results together with the shown content proposed for freezing, prioritizing the few decisions that would change responsibility ownership, cross-module handoffs, or phase arrangements. After detailed descriptions are formed, sample-read one module description and one relationship to check each reads independently.

When saving, express the division and relationships with existing module records and `connection` entries, and save phase scope and conditions with `plan` entries. Phase entries locate participating responsibilities by module identifier, keep the basis and to-be-checked status, and are presented in the business handoff document in known order.

For the technical profile, first locate environment/adoption/evidenceRefs, then explain which capability it serves and the failure impact. A development cache configuration does not prove production adoption, integration code does not prove current use, and common technical advantages do not prove the historical selection reason. See the technical checking guide in [investigation.md](investigation.en.md) and the synthetic technology-limits example.

Module division can use a review table arranged by module. Pick the rows with actual basis according to the project.

| Candidate module | Responsibility and division basis | Shown content that can be frozen | Follow-up planning or to-be-checked |
| --- | --- | --- | --- |
| Orders | Owns ordering and order states. Connects to payment via the refund request after cancellation | The shown cancellation rules, awaiting explicit owner freeze | Batch cancellation rules not yet decided |
| Payment | Owns refund states and arrival judgment. Implementation evidence still missing | Awaiting follow-up | Decide scope after clarifying refund responsibility |

These two rows are examples. An actual first draft states its own judgments first, then asks the owner to point out the divisions to change, the scope they are willing to freeze, and the existing planning. Responding only to the differing parts is fine.
