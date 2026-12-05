[中文](feedback.md) | English

# Questions Returned to Module 2

First reuse existing questions and sources by scope. Insufficient model organization stays in the current task; business boundaries, rules, and planning are proofread by Module 2; implementation gaps are re-investigated via Module 2 along the existing Module 1 QUESTION/response protocol. The feedback package neither executes investigations directly nor extends authorized roots.

`model_work.feedback(model, question_ids)` outputs the model identity, version, digest, original question origins, related objects, reasons, impacts, and next steps. Questions already linked upstream keep their identities to avoid duplicate asking. New questions have origin=null and only acquire an upstream identity after Module 2 receives them; model tools never fabricate original investigation itemRefs.

Returned new work snapshots are ingested via receive. Ordinary confirmation is not a freeze; answering an unknown does not equal resolved. New confirmations must precisely cover the new semantics; existing confirmations on original entries can be reused — repeated approval of the same content is not required. Original input text is preserved; source changes and revisions are recorded separately.

Example: when a cancellation completes but the refund outcome is unknown, keep the known outcome inside the order and submit the payment-result gap; do not write the relation graph's next node directly as "refund succeeded". A shared transfer order's shipping state and warehousing state differ — proofread the responsibilities first; do not merge modules just because they share an object.
