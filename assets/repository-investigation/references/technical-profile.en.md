[中文](technical-profile.md) | English

# Basic Technical Profile

Proactively record the four facets — environment, dependency, selection, middleware — for every rootId / project. First check component-project declarations, workspaces, manifests, lock files, version configuration, CI/containers, ADRs, and imports/assembly. Give each facet investigated/not-found/not-investigated/not-applicable, the actual scope checked, the supporting evidence, and the reason. A root-level manifest cannot replace investigating sub-projects; budget omissions must be recorded as partial. With only planning documents, record not-found within a limited scope; never infer that the Python tooling language is the investigated business stack.

For a complete synthetic field example see [technical-profile.json](../contracts/examples/technical-profile.json). Four independent categories do not mean a business model has been built.

environment covers development, test, CI, deployment, production, or explicit unknowns. Middleware in a development compose file only proves a development declaration; production gaps are recorded separately. Only safe key names and structure are saved — never credentials or full connection strings.

versions keeps declared constraints, locked values, and runtime records separately, each with sources; for example `>=1,<3`, `2.1`, and historical log `2.0` can coexist, and no actual version may be picked arbitrarily. A log's environment and time are bound to the original record, and a discrepancy is established. Adoption bases candidate/declared/integrated/runtime-recorded/unknown each carry scope and time and are not automatically progressive levels. A manifest declaration with no assembly found only means integration was not found within this scope; it cannot assert the dependency is unused.

dependency distinguishes direct/transitive/summary and runtime/development/build/optional/unknown. Only lock-file transitive items may be summarized by category with omissions stated; dependencies involved in key flows become individual entries with their selection reason, without claiming the dependency source was read.

usage, planning, and rationale each cite their sources. Code being assembled and the user reporting "not enabled, planning to migrate" are listed side by side; a migration plan does not mean deletion already happened. A historical rationale without an ADR or direct user statement is null+reason; common technical advantages must not be filled in as historical motives. Business uses such as caching, sessions, and coordination, and their failure impact, belong to module 2; here only the call and failure follow-up entries are given.

When official compatibility material is needed but there is no network authorization, establish a gap and keep the unknown. Only with existing authorization may you consult first-hand sources, recording URL, consultation date, and applicable version as external-background. The vendor saying persistence is supported cannot become evidence that this project has adopted, enabled, or reliably runs it. Do not by default perform upgrade recommendations, security audits, performance measurement, or online probing.
