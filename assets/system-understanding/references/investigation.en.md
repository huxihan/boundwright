[中文](investigation.md) | English

# Investigation Material and Targeted Follow-Up

Only accept JSON paths explicitly given by the user or the host; the format validator does not read roots. `receive(record, path, input_id)` first checks the formal 1.0 investigation bundle with module 1's original validator, recording the file digest, series/round/bundleId, goal, scope, original result/seriesResult, limitations, the object index, and object validity. The usable parts of a partial enter the draft and are not promoted to understanding approval. Incompatible versions and invalid bundles are errors and must not be interpreted as empty implementations.

The default validity is not-revalidated, meaning historical material is reused without revalidating the original repository. If current is explicitly adopted, it can only be bounded to the scope and versions checked at investigation time; it cannot represent the current production state. `investigation_source` takes conservative states for inputs and objects, and references carry both inputId and objectId; two bundles with the same observation-1 name are never mixed. If an object is not found in the bundle, refuse to build support on it; `unavailable` can keep inaccessible from known historical metadata without probing new roots. Input metadata, sources, and summary history cannot be overwritten; later changes allocate new ids and establish impacts; the original bundle files are never modified.

## Follow-Up Boundaries

Route work questions to evidence/owner/both. Pure goal or planning questions never export source requests. Implementation differences keep both sides' sources.

```python
from understanding_investigation import receive, export_followup, associate_response
record = receive(record, explicit_bundle_path, "input-round1")
record, question = export_followup(
    record, "question-readiness", "input-round1", "readiness-check-01",
    item_refs=["item-8"], gap_refs=["gap-1"],
    candidates=[{"rootId": "api", "path": "apps/api/src/health/health.service.ts"}],
    desired_observation="direct observation of success, dependency failure, timeout, and configuration exceptions", priority="high")
```

The returned question is module 1's contract QUESTION and can go into module 1's request.followup; the host must use an explicit complete request, reusing the authorized roots, scope, output location, and budgets, then separately invoke module 1's persistent Run. This API never runs an investigation directly and never inherits new permissions implied by business answers. Candidates containing new rootIds are still only leads; without authorization they must not be read. itemRefs/gapRefs must be items/gaps of the bound input bundle; when there are only module 2 entries, leave them empty and store the local questionId/entryRefs associations separately.

After a follow-up bundle returns, first receive the new bundle, then `associate_response(record, followup_id, response_input_id, explicit_response_path)`. The API re-checks the digest, requestId, and the complete original request body in the response bundle; different requests must not be paired just because the ids match; historical replay must reuse the original QUESTION field by field and state explicitly that the investigation was not re-executed. After association, processed/partial/unprocessed is kept. processed only means module 1 finished processing; it does not automatically answer the local understanding question; the agent must still check the new observations, record the answer sources, and make the necessary revisions and impacts. Unresolved parts of partial/unprocessed stay open; other supported entries remain valid. Later follow-ups get a new requestId and never overwrite old responses.

## From Technical Profile to Business Explanation

First locate environment, adoption, usage, rationale, and evidenceRefs in the bundle's profile, then relate them to concrete capabilities, scenarios, and failure impact. When recording, distinguish four things: what the bundle actually said, the scope limitation, the AI's tentative interpretation, and what evidence is still missing. `contracts/examples/technology-limits.json` is a synthetic drill.

- Caching appears only in development configuration: that proves a development declaration; it cannot be upgraded to production deployment or a caching chain across all business flows. A usage hypothesis may be proposed but marked interpretation with links to the original basis; implementation/usage/planning are recorded separately.
- Integration exists in code but the owner says it is unused and planned for deprecation: the code integration, the reported usage state, and the deprecation plan are listed side by side; do not infer the code is already deleted.
- No decision record exists and the owner cannot recall the historical selection: the rationale question keeps the unknown, the scope already checked, and the follow-up entry point. Never fill in this project's history with "caching usually improves performance".
