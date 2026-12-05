[中文](review.md) | English

# Progressive Review, Freezing, and Correction

First show the AI's short understanding and candidate division, stating the main basis and the uncertainties. The first round reviews the division, the freeze scope, and the follow-up planning, merging related questions and letting the owner point out several corrections at once. After confirmation, update the draft and the record. Later rounds pick a small number of judgment-changing questions to go deeper; interface and concrete rule details wait for the relevant module or an owner-designated topic.

## Routing and Reuse

Before asking, check questions.answer, sources, and impact records within the same scope. Reuse a valid answer directly when there is no new counter-evidence; re-asking requires stating what changed in scope or basis.

- evidence: implementation, configuration chains, exception branches — check existing investigation objects first; only export a module 1 followup when evidence is missing.
- owner: goals, business boundaries, planning, and trade-offs — focused checks with the owner.
- both: report and source differ — keep both sources and split out an implementation follow-up plus an applicability question. Never use identity to override source code, and never treat code as the arbiter of user goals.

Answers keep actor, date, scope, statement, original/summary, and synthetic. Record them against specific entries and questions; never extend a single "yes" to content that was not shown. Usage and planning are independent; if the owner says "not in use now, planning to deprecate", keep the code integration and do not infer deletion.

Owner does not know: record the unknown reason, impact, scope already checked, and the follow-up entry point. When nobody remembers a historical selection, never fill in common technical advantages. Owner says decide later: the question is deferred, keeping source and reason, not treated as resolved. A round ends with questions unanswered: they stay open, keeping the current goal and next. Silence, skipping, or ending never generate confirmation; there is no fixed round count or blanket-clarity saving threshold.

## Approval and Precise Freezing

The owner may state freeze intent per module. First write the responsibilities, boundaries, or rules to be frozen as versioned entries and show the scope. If the owner explicitly named the module and a determinable shown scope, map directly onto the corresponding entry versions and save. When the scope is ambiguous, only check the ambiguous part. Plans and open items are recorded separately at their original scope, keeping the explicit freeze boundary.

Ordinary approval uses owner intent=confirm and only changes the review of the explicitly shown content; it never creates a freeze. With an explicit freeze instruction and a determinable scope, do not ask mechanically again; record owner intent=freeze, the exact entry versions, confirmation time, scope, basis, and known limitations. A freeze confirms only that meaning; it does not change implementation/usage/planning states and does not upgrade source validity. Stale source history must still be marked.

One module may have "current rules frozen, new-feature planning open". At every round's result presentation: what was reviewed this round, the frozen versions, open/deferred items, review-needed items, and next steps. Never declare the whole system finished or start module 4 because an investigation completed or a partial freeze exists.

## Design-Rationale Q&A: Present the Draft and Its Evidence First, Then Ask the Owner to Choose

For the "requirements → solution → design" draft (compilation: see [understanding.md](understanding.en.md#requirements--solution--design-draft)), ask item by item in the "evidence → judgment → options" form; the owner only needs to choose or make a one-sentence correction:

- **Document and implementation agree / derived draft**: show the statement, the source category (repository document / source annotation / AI derivation), and an evidence summary, offering "confirm as correct / one-sentence correction / not sure yet". Confirmation uses owner intent=confirm to update the entry's review; a correction uses revise to create a new version, which stays proposed until another confirmation.
- **Document conflicts with implementation**: place the document statement and the implementation observation side by side with their locations, offering "code prevails (document outdated) / document prevails (code is an old-solution leftover pending cleanup) / not sure yet". After the owner rules, write a decision and resolve the question; when code prevails, mark the document source `validity=stale` (reason: owner ruling) and stale the corresponding entry with it; when the document prevails, record the corresponding implementation as a `plan` entry pending cleanup, keeping the code location and not inferring deletion. Conflict items offer no "confirm directly" option.
- **Unanswered**: silence, skipping, or deferral never generate confirmation; the question stays open or deferred (with a reason), the entry stays proposed, and it is handed to the standard model with its derived-or-conflict pending-confirmation state.
- **Classify only, never edit**: ruling a document outdated or code leftover only changes the work record, never business repository files; when real deletion or edits are needed, remind the owner to handle it later as a cleanup workpack.

When writing back, the source's actor is the owner; when the AI summarizes the owner's reply, use `representation=summary` and keep the gist of the original wording in statement.

## New Evidence and Correction

When new material contradicts a frozen rule, first keep both sides' sources, mark the old freeze and explicitly dependent scenarios as review-needed, and call revise to create a draft; historical content and freeze events are never overwritten. Track explicit relatedEntryRefs; write unbounded impact scope into limitations and promise no automatic exhaustion. Unaffected entries keep their state.

When the owner corrects a frozen plan, save the correction source and the before/after replacement relation. The new version is proposed by default with no freezeRefs; only another explicit freeze creates a new event. If the business description and the implementation still disagree, keep both; never delete implementation evidence to accommodate the owner.

Boundary adjustments are also handled as revisions. rename_module keeps the old name; split/merge create new module identities, keeping the before/after mapping, the current entries' new ownership, the questions' old and new associations, and the historical freezes — semantically affected content needs review. A pure rename is not automatically judged a meaning change.

Finally save and generate the summary. Report only the actually persisted version; state explicitly when new answers are unsaved. Mechanical checks, synthetic-role host drills, real owner feedback, and independent agent continuation are written separately; an agent self-assessment must never impersonate owner acceptance.
