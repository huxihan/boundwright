# Scrubbed Diagnostic Feedback Contract (Single Track 1.0)

[中文](feedback.md) | English

As the optional open-source co-building support component of the five-module scaffold, the `issue-feedback` module keeps the five modules' core calibration and hardening contracts zero-contaminated. All local validation, classification, scrubbing, and regression-import scripts are **100% based on the Python 3 standard library and run inside a network-less standard sandbox**.

For the original consent terms see [terms.md](terms.md#open-source-scrubbed-diagnostic-feedback-consent-terms-version-10); for the anonymized minimal topology reproduction example see [minimal-repro.json](examples/minimal-repro.json).

## 1. Local Controlled Directory Layout (`.boundwright/feedback/`)

Workspace runtime state is stored under `<workspace>/.boundwright/feedback/` (listed in `.gitignore` by default, never polluting the business repository's Git history), using `dir_fd + O_NOFOLLOW` symlink-resistant atomic writes throughout:

```text
.boundwright/feedback/
  consent.json                 Explicit authorization state bound to the terms version (missing means effectively off by default)
  reported-cache.json          Same-fingerprint local cooldown window records (default cooldown: 7 days)
  outbox/
    fault-<12hex>.md           Locally scrubbed report drafts for offline, gh-not-logged-in, or pending-manual-confirmation cases
```

## 2. Dual-Mode Authorization Record Contract (`consent`)

| Field | Type and contract constraints |
| --- | --- |
| `contractVersion` | Fixed to `"1.0"` |
| `mode` | `"off" \| "preview-confirm" \| "auto-submit"` (initially unconfigured defaults to effectively `"off"`) |
| `explicitlyAgreed` | `bool`; MUST be `true` when `mode != "off"` |
| `termsVersion` | String (format `<major>.<minor>`, currently `"1.0"`) or `null` (only for never-authorized or revoked states) |
| `termsSha256` | 64-char lowercase hex SHA-256 (bound to the digest of the consent-terms template that was agreed to) or `null` |
| `consentedAt` | Timezone-aware ISO 8601 timestamp or `null` |
| `updatedAt` | Timezone-aware ISO 8601 timestamp |
| `targetRepo` | String in `<owner>/<repo>` format (default `"huxihan/boundwright"`) |

**Mandatory override and invalidation precedence**:
1. When the environment variable `BW_FEEDBACK_FORCE_OFF=1` is active, the effective mode is unconditionally `"off"`;
2. When `consent.json` does not exist, `mode == "off"`, or `explicitlyAgreed != true`, the effective mode is `"off"`;
3. When the `termsVersion` major number is `< REQUIRED_TERMS_MAJOR` (currently `1`), the old authorization automatically expires and the effective mode falls back to `"off"`.

## 3. Fault Classification Contract (`fault_classifier`)

- **`TOOL_INTERNAL_FAULT` (allowed into the local scrubbing flow)**:
  - `uncaught-runtime-exception` (`BW_INTERNAL_EXCEPTION`): uncaught standard runtime exceptions (`KeyError`, `IndexError`, `TypeError`, `ZeroDivisionError`, `AssertionError`, etc.) raised by this tool's own internal code under `assets/` or `ui/inspector/`;
  - `contract-self-check-failure` (`BW_CONTRACT_SELF_CHECK`): an internally generated artifact fails its own downstream contract validator self-check;
  - `layout-geometry-collision` (`BW_LAYOUT_COLLISION`): a generated static SVG or offline review-board node shows `NaN`/`Infinity` coordinates or same-level node bounding-box overlap;
  - `sandbox-io-incompatibility` (`BW_SANDBOX_IO`): the tool's internal controlled-directory synchronization triggers an unexpected host-sandbox system-call compatibility exception.
- **`USER_OR_DOMAIN_OUTCOME` (mechanically blocked from entering the feedback flow)**:
  - `GAP`, `DRIFT`, `PLAN`, `UNHANDLED_GAP`, Mini-TLC invariant counterexamples, dual-granularity ratchet violations, or Default-Deny out-of-bounds red lights detected in the target business repository;
  - `ModelError` / `HardeningError` / `StoreError` raised by malformed user input, missing parameters, or input-contract violations;
  - Exceptions whose responsible stack frames lie entirely in external business code rather than this tool's directories.

## 4. Stable Fault Fingerprint Specification

Compute the SHA-256 of the compact UTF-8 JSON encoding of the five-tuple `[tool_version_major, entry_rel_path, entry_func, exception_type, error_code]`, then take the first 12 lowercase hex characters:

```text
bw-fault:<12hex>
```

This fingerprint is written into the Issue title prefix `[bw-fault:<12hex>]`, the body summary table, and the top-level `fingerprint` field of the `bw-repro` data block.

## 5. Anonymized Minimal Topology Reproduction Contract (`bw-repro`)

Strictly uses a closed whitelist dictionary structure; any unknown field, path-traversal fragment, non-anonymized identifier, or non-finite enum value is rejected:

| Path | Type and whitelist constraints |
| --- | --- |
| `schema` | Fixed to `"bw-repro"` |
| `contractVersion` | Fixed to `"1.0"` |
| `fingerprint` | Matches `^bw-fault:[0-9a-f]{12}$` and equals the fingerprint recomputed from the `fault` five-tuple |
| `fault.category` | `"uncaught-runtime-exception" \| "contract-self-check-failure" \| "layout-geometry-collision" \| "sandbox-io-incompatibility"` |
| `fault.errorCode` | `"BW_INTERNAL_EXCEPTION" \| "BW_CONTRACT_SELF_CHECK" \| "BW_LAYOUT_COLLISION" \| "BW_SANDBOX_IO"` |
| `fault.entryRelPath` | Matches `^(boundwright\|assets\|ui/inspector)/[A-Za-z0-9_./-]+\.(py\|ts\|tsx\|js\|mjs\|cjs\|html)$`; must not contain `..` |
| `fault.entryFunc` | Safe function identifier `^[A-Za-z_<][A-Za-z0-9_.<>]{0,80}$` |
| `fault.exceptionType` | Standard exception class name `^[A-Za-z_][A-Za-z0-9_]{0,60}$` (attaching the `str(exc)` message text is strictly forbidden) |
| `fault.operator` | `null` or a predefined operator name `^[A-Za-z0-9_.-]{1,80}$` |
| `fault.frames[]` | Only internal stack frames of this tool `{relPath, line, func}`, with no source-line text or local variables |
| `environment` | Minimal host version summary `{os, pythonVersion, nodeMajor, toolVersion, toolCommit}` |
| `topology.modules[]` | `[{id}]`, where `id` strictly matches `^M[1-9]\d*$` |
| `topology.stateMachines[]` | Anonymized state-machine array: all module/state/event/guard/invariant references strictly match `^(M\|S\|E\|G\|I)[1-9]\d*$`; only `parentStateId`, state `kind` (`initial/normal/compound/final/terminal`), transition `kind` (`allowed/forbidden`), `diagnosticStatus` (`VERIFIED/PLAN/DRIFT/GAP/null`), and invariant `kind` are retained |
| `topology.metrics` | Numeric scale metrics `{moduleCount, stateCount, eventCount, transitionCount, guardCount, invariantCount, maxNestingDepth}` |

## 6. Example Validation Command

```sh
python3 assets/issue-feedback/scripts/validate_feedback.py assets/issue-feedback/contracts/examples/minimal-repro.json
```
