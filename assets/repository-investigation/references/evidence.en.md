[中文](evidence.md) | English

# Evidence and Investigation Items

Discovered paths, search hits, and directory names can only establish leads. Only after an actual read — with the host-confirmed visible range, the receipt readId, and a verifiable digest — may an observation be established; scope must be limited to the root, material, and fragment. Reading a whole file does not prove all its behavior is understood.

User reports and plans go into context, keeping source, time, original/summarized wording, and confirmation status; they do not count toward code coverage. Read README text can become an observation of "document claim" and a document-claim context entry; it cannot directly prove implementation. Runtime logs record their producing environment and time; test files are only recorded as test-definition and cannot be claimed as tests passed this round. Inferences go only into tentativeInterpretations, with sources plus counterexamples or unknowns.

Synthetic drill one: candidate `service/orders.py` has not been read, so only "possibly relevant, needs the assembly and implementation read" can be recorded. Declaring an independent service, module boundary, or call relationship is not allowed. If a preliminary interpretation is useful, it can only be a tentative interpretation with unknowns.

Synthetic drill two: README read-1 (already read) claims cancellation is allowed from any state; the implementation in read-2 is `if state != 'pending': raise ValueError()`. Form a document observation and a function-condition observation respectively; the discrepancy keeps both sources, and no system behavior is declared at this point; routes and other cancellation entries are unread and stay as leads and gaps. The user saying "I don't know" keeps the unknown.

Check the eight item categories against the goal: entry, condition (including permissions), state, write, side-effect, failure, config, connection. Each item links at least observationRefs or leadRefs; related items use relatedItemRefs; unread targets use untraced. Do not upgrade a directly visible function call into a complete chain.

Synthetic fragment:

```python
if not allowed: raise PermissionError()
if state != 'pending': raise ValueError()
store.save(record)
notify(record)
```

After reading and confirming the four lines above, the permission denial and state denial establish condition/failure items, save establishes a write call observation, and notify establishes a side-effect call lead; the actual persistence of store.save and notify, their remote side effects, and exception recovery are unread, so a connection lead and failure gaps are kept. Dynamically loaded targets or unfamiliar languages also establish a gap tied to this round's goal, stating the impact and next step; never infer exception semantics from familiarity with other languages.

resolved must have actual handling support; deferred is unresolved. A currently valid handoff must not reference stale objects. Historical sources keep their original rounds; whether they were revalidated must be stated explicitly. Text semantics still require checking by later consumers; format validation cannot prove a statement is faithful.

## Design-Intent and Documentation-Currency Leads

Design documents, architecture decision records, README design sections, and source-code intent / deprecation annotations explain "why it was designed this way", but they are only document claims. Notation:

| Lead | Notation | Must not |
| --- | --- | --- |
| Document claim (design doc, ADR, README design section) | Read with type `documentation`; establish an observation ("document claims: …") and `context.kind=document-claim`, noting the location and any available date, number, or version | Must not become an item (implementation fact); the validator rejects investigation items supported only by document reads |
| Source-code intent and deprecation annotations | After reading code, establish an observation ("source annotation: …"), recording the location, the gist of the annotation text, and the stated replacement | Do not treat the annotation as evidence that the code is already retired |
| Document–implementation difference | A discrepancy whose `refs` cite at least one document observation and one implementation observation, with `status=open` | Do not decide during the investigation phase which side is currently in effect |
| Suspected old-solution leftover | When two entries exist for the same responsibility and one has no callers or carries a deprecation annotation, establish a lead (with `reason` starting with "suspected old-solution leftover" plus supporting evidence) whose `question` states the dispatch or callers still to be checked | Do not infer it is already retired; do not create implementation-fact items |

Synthetic drill three: `docs/sync.md` says "scheduled polling syncs payment results", `payment_callback.py` implements idempotent callback reconciliation, and `poll_job.py` carries `@deprecated` with no caller found. These form a document observation with a document-claim, a discrepancy entry with both sources, and a suspected-leftover lead pointing at `poll_job.py`; only the callback implementation's write becomes an item. System understanding then asks the owner to rule on the current solution based on this.
