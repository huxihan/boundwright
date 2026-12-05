---
name: issue-feedback
description: Use when handling diagnostic feedback for this tool's own internal faults under strict off-by-default consent and zero-private-leakage rules: deterministic whitelist scrubbing, reverse-token circuit breaking, fingerprint-deduplicated reporting, and crowdsourced regression hardening.
---

[中文](SKILL.md) | English

# Open-Source Scrubbed Diagnostic Feedback and Crowdsourced Regression Hardening (`issue-feedback`)

This module is the optional diagnostic-feedback and community crowdsourced-hardening component that cuts across the five-module scaffold. Because `boundwright` directly analyzes users' private business source code and architecture rules, the Agent must unconditionally obey five iron laws whenever it invokes any capability of this module: **silent off-by-default, explicit display of consent terms, zero-LLM local physical scrubbing, a second reverse-token hard circuit breaker, and fingerprint deduplication against flooding**.

For the contract definition see [feedback.en.md](contracts/feedback.en.md); for the full consent terms see [terms.md](contracts/terms.md#open-source-scrubbed-diagnostic-feedback-consent-terms-version-10); for an anonymized minimal reproduction example see [minimal-repro.json](contracts/examples/minimal-repro.json); for the architecture design see [issue-feedback.md](../../docs/design/issue-feedback.md) (Chinese).

## Agent Interaction and Privacy Iron Laws (Never Violate)

1. **Silent off-by-default (Zero-Nag Default `off`)**:
   - When unconfigured or after revocation, the state is always `off` (the environment variable `BW_FEEDBACK_FORCE_OFF=1` can hard-lock it off globally in enterprise CI);
   - When an internal tool exception occurs in the `off` state, the Agent only diagnoses the error honestly in the local terminal — **it must never invoke `gh` on its own to query/file issues, and must never repeatedly nag the user to enable telemetry when not asked**.
2. **Never misreport business governance conclusions as tool bugs**:
   - `GAP`, `DRIFT`, Mini-TLC counterexamples, dual-granularity ratchet violations, Default-Deny change out-of-bounds red lights, and user input errors (`ModelError` / `HardeningError`) detected in the target business repository are normal governance output; `fault_classifier.py` mechanically classifies them as `USER_OR_DOMAIN_OUTCOME`, and they are **strictly forbidden from entering the feedback flow**.
3. **The full consent terms must be shown before enabling**:
   - When the user actively asks to enable diagnostic feedback, first run `consent_store.py terms` to show the user, verbatim, the current version of the terms in [terms.md](contracts/terms.md#open-source-scrubbed-diagnostic-feedback-consent-terms-version-10) and the differences between the two modes (the recommended default choice is `preview-confirm`);
   - Only after receiving the user's explicit consent and mode choice in the current turn may you write `.boundwright/feedback/consent.json` with `--agree-terms`.
4. **Never use an LLM to rewrite error output for soft scrubbing**:
   - All outbound titles, bodies, and `bw-repro` payloads are **100% generated locally and deterministically by `feedback_scrubber.py`**, physically discarding the raw `str(exc)` message and one-way remapping state machines to `M1/S1/E1/G1/I1`; the Agent must never hand-add any business background, repository name, or code snippet to a generated scrubbed draft.
5. **Dual-mode confirmation and zero-disturbance offline degradation**:
   - **`preview-confirm` mode**: first run `issue_reporter.py` without `--confirm` to obtain the scrubbed preview, and show the complete title and body to the user verbatim for review; only after the user explicitly consents for that instance, submit with `--confirm yes`; if the user declines or does not respond, pass `--confirm no` to terminate outbound transmission immediately;
   - **`auto-submit` mode**: after passing the Stage A whitelist construction and the Stage B second reverse circuit-breaker gate, automatically perform the local cooldown check and `gh issue list` deduplicated submission;
   - **Hard circuit breaker and offline degradation**: if Stage B detects any sensitive token and triggers `aborted-scrubbing-breach`, immediately terminate all outbound activity and explain the circuit-break reason to the user; if the host lacks `gh` or is not logged in, or sits in an offline sandbox, the tool automatically writes the scrubbed report to `.boundwright/feedback/outbox/fault-<12hex>.md` and returns exit code 0 — never blocking the user's current main task.

## Standard Command Reference

### 1. View Terms, Manage Dual-Mode Authorization, and One-Click Revocation

```sh
# Output the full consent terms and the current effective authorization status
python3 assets/issue-feedback/scripts/consent_store.py terms
python3 assets/issue-feedback/scripts/consent_store.py status --workspace .

# After explicit user confirmation, enable preview-confirm mode (recommended) or auto-submit mode
python3 assets/issue-feedback/scripts/consent_store.py grant --workspace . --mode preview-confirm --agree-terms

# One-click revocation back to off at any time
python3 assets/issue-feedback/scripts/consent_store.py revoke --workspace .
```

### 2. Validate the Contract, Classify Faults, and Perform Scrubbed Reporting

```sh
# Validate the anonymized minimal topology reproduction example
python3 assets/issue-feedback/scripts/validate_feedback.py assets/issue-feedback/contracts/examples/minimal-repro.json

# Perform scrubbed preview and fingerprint-deduplicated reporting on a captured structured fault
python3 assets/issue-feedback/scripts/issue_reporter.py --workspace . --fault <fault.json>
python3 assets/issue-feedback/scripts/issue_reporter.py --workspace . --fault <fault.json> --confirm yes
```

### 3. Maintainer: Import Community Anonymized Reproductions as Permanent Regression Unit Tests

```sh
# Extract bw-repro code blocks from community Issue Markdown; after anti-poisoning validation, write into tests/crowdsourced-regressions/cases/
python3 assets/issue-feedback/scripts/ingest_regression.py --from-file <issue.md> --id <issue-number>

# Run the crowdsourced regression suite and the module unit tests
python3 -m unittest discover -s tests/crowdsourced-regressions
python3 -m unittest discover -s tests/issue-feedback
```
