---
name: bw
description: Boundwright stage-aware top-level master entry. Activate for /bw, /bw clarify [modules], /bw workpack <name>, or /bw apply <intent-id>, or when the user wants to understand a legacy codebase, align design rationale, run a single-module quickstart, open the Boundwright workbench (bw serve / MCP App), or advance workpacks with minimal regression routing (bw route).
---

[中文](SKILL.md) | English

# Boundwright Top-Level Stage-Aware Master Procedure (`bw`)

This skill is the single top-level navigation entry for modules 1–5, the Boundwright workbench (panoramic blueprint + evolution workboard), and sanitized diagnostic feedback. **Core discipline: probe first to determine the stage, then disclose progressively one step at a time as needed; strictly forbidden to bulk-read all 6 underlying module `SKILL.md` files at session start.**

## Step 1 (mandatory): identify a workpack / intent order, or run the deterministic workspace status probe

When the user explicitly asks to create a workpack, first read the [workpack creation procedure](../bw-workpack/SKILL.en.md).

1. **If the user input contains `/bw clarify [modules…]`**: immediately run in the target repository root:
   ```sh
   bw rationale list --pending --workspace . --json
   ```
   (append `--module <id>` if the user specified a module ID), then go straight to the "Design-rationale AI-led alignment procedure" below. **Strictly forbidden to modify any business-repository file for the entire session!**
2. **If the user input contains `/bw workpack <name>`**: immediately run first in the target repository root:
   ```sh
   bw workpack show <name> --workspace . --json
   ```
   Read the returned `stage` (`assess` / `spec` / `build` / `verify` / `done`), `track` (`standard` / `escaped` / `cohesive` / `solidify`), `kind`, `fixMode` (`standard` / `escaped` / `post-hoc`), `adapter` (`openspec` / `builtin`), `location`, `gateStatus`, `blockers`, `impactModuleIds`, `confirmedRationale`, `hygiene`, `benchmark`, `requiresBlindAudit`, `painPoint`, `attachments`, and `relations`; enter strictly into the "Workpack four-track SDD + TDD execution procedure" below. **Never jump ahead across stages; when hitting a gate or whitelist block, strictly forbidden to call `bw workpack new` on your own initiative to spawn new workpacks, and strictly forbidden during the assess and spec stages to proactively preload or check item by item the module's historical `regressionGuards` regression defense list (keep zero disturbance up front)!**
3. **If the user input contains `/bw apply <intent-id>` (e.g. `ACT-0001`)**: immediately run first in the target repository root:
   ```sh
   bw apply <intent-id> --workspace . --json
   ```
   If it returns `blocked-baseline` (the current Git branch or source commit differs from the intent order's baseline), **stop immediately**, report the difference to the user, and ask whether to switch back to the original branch or, after confirmation, append `--rebind-baseline`; never make blind changes across branches!
4. **All other routine invocations**: run the deterministic status probe first:
   ```sh
   bw status --workspace . --json
   ```
   > If the global `bw` is not yet installed on the host `PATH`, fall back in order to `uvx --from boundwright bw status --workspace . --json` (or, in a source checkout, `python3 -m boundwright status --workspace . --json`); you may also run `bw bootstrap --workspace . --auto-host` to complete a non-destructive bootstrap mount.

Read the returned `stage`, `activeModules`, `blackBoxModules`, `hasSourceDrift`, `hasStaleGovernance`, and `recommendedNext`, then enter the **single matching branch** below.

## Step 2: stage × intent progressive-disclosure routing table

**Only `read_file` the 1 underlying submodule procedure required by the current step at a time**; proceed to the next stage only after delivering the current one:

**Analysis delivery**: after this analysis successfully saves a blueprint snapshot, run `bw serve --workspace . --json` in the target repository, open the returned `url` with the coding assistant's built-in browser tool so the page is visible to the user, and include that address. When the built-in browser is unavailable or cannot open the address, run `bw serve --workspace . --browser --json` to reuse the service and invoke the system default browser. If the live service fails to start, use `bw open --workspace . --browser --json` to open the offline blueprint instead. If it returns `openedInBrowser: false`, provide an address or file the user can open manually. Installation, bootstrap, and investigation-record-only stages do not need to open the page.

0. **Design-rationale AI-led alignment procedure (`/bw clarify [modules…]`)**
   - **Item-by-item "evidence → judgment → options" questioning**: based on the pending items returned by `bw rationale list --pending --json`, present each item's evidence summary and paths, the AI's preliminary judgment, and short options (for inferred items: `confirm as-is / one-sentence correction / unsure for now`; for doc-vs-code conflict items: present the doc's claim and the code observation side by side, with options `trust the code (doc outdated) / trust the doc (code is residue of an old approach pending cleanup) / one-sentence correction / unsure for now`; **never offer direct confirmation for conflict items**).
   - **Write back only explicit answers**: construct decisions (`confirm / refine / adopt-doc / adopt-code / defer`) only after the owner gives an explicit answer in the current conversation turn, and each decision **must carry the owner's verbatim reply `ownerReply`**; silence or skipped unanswered items must never be written back as confirmed on your own initiative — record deferred items as `defer`. Write the answered decisions into a temporary JSON and run `bw rationale resolve --file <decisions.json> --workspace . --json` to write back the understanding model and recompute the blueprint in one pass.
   - **Separation of judgment and editing (never touch business files for the entire session)**: an alignment session only writes back working records, the understanding model, and blueprint snapshots under `.boundwright/`; **strictly forbidden to add, modify, or delete any documentation or source file in the business repository**. If this round's judgments identify outdated docs or old-approach residual code, proactively ask the owner at wrap-up whether to create corresponding cleanup workpacks (`bw workpack new --kind fix --title "..." --module <id> --workspace .`), leaving the actual edits to the controlled workpack gates.

0b. **Workpack four-track SDD + TDD execution procedure (`/bw workpack <name>`)**
   - **`assess` (impact assessment / escaped-test single-gate retrospective)**: combine the `painPoint` verbatim pain point and, as needed, view the on-site screenshots in `attachments`; only write or revise the assessment document (`adapter == "builtin"` writes `<location>/brief.md`; `adapter == "openspec"` writes `openspec/changes/<name>/proposal.md`), clarifying the change goal, affected modules (mark module IDs with backticks), involved state transitions, and main risks, and, against the `confirmedRationale` returned by `bw workpack show --json`, **explicitly state how this change conforms to the confirmed approach/design of the involved modules** (**strictly forbidden to preload the historical `regressionGuards` list**). If the change intent contradicts the confirmed design, **you must stop immediately and prompt to first run `/bw clarify <module>` to update the design rationale and obtain owner confirmation**; when `fixMode == "escaped"` (real-scenario escaped-test fast lane), merge the assessment and spec into a one-page concise "escaped-test retrospective" (reproduction symptoms, classification into macro flow/contract write-back vs code-level defense, fix and defense key points); once written, **stop immediately** and ask the user to click "Confirm retrospective and start work" (or run `bw workpack confirm <name> --gate scope --workspace .`), **reaching `build` with only 1 manual confirmation**; for regular workpacks, stop after writing the assessment and wait for "Confirm scope".
   - **Cohesive-evolution zero-pre-approval fast lane (`track == "cohesive"`: `tune` / `refactor`)**: for the **private implementation of a single controlled module** that is already hardened and has no rationale conflict (not touching `L0` black boxes or `publicEntryPaths`), deterministic admission verified via `bw workpack new --kind tune|refactor --module <id> --title "..." --workspace .` goes straight to `build` without prior manual clicks; if construction touches a public entry and is auto-escalated by `PreToolUse` and suspended at `spec`, stop immediately, write the interface spec, and ask the owner to confirm (`bw workpack confirm <name> --gate spec --workspace .`).
   - **`spec` (specification design; auto-skipped for the single-gate and cohesive tracks)**: for the `standard` track (including originally cohesive workpacks already escalated) or `harden` workpacks needing a spec, write the target business rules, flow changes, acceptance criteria, and test-first task list (in builtin mode maintain `<location>/spec.md` and `<location>/tasks.md`; with `adapter == "openspec"` you may use `/openspec-propose` or `/openspec-update-change` to maintain `specs/**/spec.md`, `design.md`, and `tasks.md`). Once written, **stop immediately** and wait for the user to click "Confirm spec" (or `bw workpack confirm <name> --gate spec --workspace .`); if the spec or retrospective document is modified again after confirmation, the gate automatically reverts to pending confirmation.
   - **`build` (tests and construction, fast/slow division of labor, and the closing Unslop self-check)**: if `blockers` contains `基准已变化` (baseline changed) or `等待前置工作包` (waiting for prerequisite workpack), stop first and ask the user to sync the branch or wait for the prerequisite workpack to finish. Modify only within the workpack's allowed paths (with `adapter == "openspec"` you may use `/openspec-apply-change` to proceed in order; for multi-task construction, the main agent guards the architecture per `sddConfig.roleModels` and may delegate lightweight execution subagents within the allowed whitelist to complete unit tests and implementation); **if you hit a pre-write gate block or need to modify other related modules, strictly forbidden to call `bw workpack new` on your own initiative to spawn a new workpack** — you must stop and guide the owner to extend the impact scope in place in the **current workpack** and re-confirm the gate. For `feature`, regular `fix`, and real escaped-test `fix --escaped`, **you must first write a reproduction/failing unit test against the real entry under test and run `bw record-run --workspace . --workpack <name>` (or append `--command "<test command>"`) to record the pre-change red receipt (strictly forbidden to fake a red light with a bare `assert False`), then modify the business code to pass and record the green receipt**; `tune` workpacks additionally record baseline and optimized measurements via `--metric <metric>=<value>[unit]`; `harden`, `fix --post-hoc`, `tune`, and `refactor` are exempt from the pre-change red-light requirement and are guarded by strong-assertion unit tests and green receipts. If a receipt carries `triggeredGuards`, fix per the awakened historical reasons and check off `tasks.md` `- [x]`. **Before closing into `verify`, you must run the subtractive de-noising (Unslop) self-check**: eliminate newly added bare exception swallowing, inline meaningless single-pass-through wrapper functions, and flatten deep nesting.
   - **`verify` (hardened acceptance, adversarial blind audit, and escaped-test asset booking)**: read the [repository hardening procedure](../repo-hardening/SKILL.en.md) and the [blueprint expression procedure](../document-expression/SKILL.en.md) as needed, execute the minimal regression route and run it for real to seal it (`bw route --workspace . && bw record-run --workspace . --workpack <name>`). If `requiresBlindAudit == true` (cross-module or `L3` high-risk changes), you must first run `bw workpack audit <name> --export --workspace .` to export an incremental blind-audit package free of main-session history contamination, launch an **independent read-only `research` subagent** to pick at boundary scenarios and register the receipt (`bw workpack audit <name> --verdict passed|blocked --scenario "..." --workspace .`). For `fix --escaped`: write back macro state/contract omissions into the understanding model and refresh the blueprint snapshot; register local pitfalls as code-level regression defenses via `bw guard add --workpack <name> --module <id> --watch <path>...`. Then run `bw workpack complete <name> --workspace . --json` (with `adapter == "openspec"`, after archiving you may continue with `/openspec-archive-change`).
   - **Post-hoc booking route for urgent production hotfixes**: if the developer has already committed an urgent production hotfix, no need to roll back code and redo pre-approval; directly run `bw guard add --post-hoc --module <id> --watch <path>... --test-file <file> --case <case> --scenario "..." --reason "..." --workspace .` (or initiate `bw workpack new --kind fix --post-hoc`); after verifying strong assertions and a real passing run, record it directly into the regression defense ledger.
   - **Controlled execution of standalone intent orders (`/bw apply <intent-id>`)**: `scope-quickstart` hands off to item 1 quickstart icebreaking; `clarify-understanding` automatically writes back unowned-implementation clarifications or design-rationale decisions and recomputes the blueprint; `approve-and-harden` / `implement-solutions` restrict construction to `allowedPaths`, and after completion run `bw apply <intent-id> --complete --workspace .`.

1. **Single-module rapid icebreaking (default recommendation for first onboarding of a legacy repository, `stage == "uninitialized"` or `"quickstart-ready"`)**
   - If `.boundwright/quickstart/request.json` has not been generated yet: first confirm the **1 business subdirectory** the user wants to focus on, and run `bw quickstart --focus <subpath> --workspace .` (the remaining sibling business directories are automatically grouped into `scope.peripheral` and later sealed as `L0` peripheral black-box protected zones).
   - Then progressively load in sequence within the single-module compact scope:
     1. Read the [repository investigation procedure](../repository-investigation/SKILL.en.md): complete read-only evidence collection within the focused scope and compact budget;
     2. Read the [system understanding and verification procedure](../system-understanding/SKILL.en.md) and the [standardized understanding model procedure](../understanding-model/SKILL.en.md): build the single-track standard understanding model, and for legacy functions lacking requirement anchors, cluster and generate candidate business-intent inferences for the owner to decide among three options;
     3. Read the [blueprint expression procedure](../document-expression/SKILL.en.md): generate the dual-track panoramic blueprint, and per "Analysis delivery" open the page for the user to review and initiate workpacks;
     4. Read the [repository hardening procedure](../repo-hardening/SKILL.en.md): run `bw plan`, `bw record-run`, and `bw verify --workspace . --require-runtime` to lock down the minimal regression and `L0` boundary-crossing interception.

2. **Whole-repo cold-start mapping or resuming from an interruption point**
   - `uninitialized` (explicitly requested whole-repo inventory): read only the [repository investigation procedure](../repository-investigation/SKILL.en.md);
   - `investigated`: read only the [system understanding and verification procedure](../system-understanding/SKILL.en.md);
   - `understanding-draft`: read only the [standardized understanding model procedure](../understanding-model/SKILL.en.md);
   - `modeled` / `blueprint-pending-approval` / `stale-needs-review`: read only the [blueprint expression procedure](../document-expression/SKILL.en.md), and per "Analysis delivery" open the generated blueprint for the user to review;
   - `approved-pending-hardening`: read only the [repository hardening procedure](../repo-hardening/SKILL.en.md), and complete `bw plan` and `bw record-run`.

3. **Incremental requirement assessment and workpack advancement for hardened repositories (`stage == "hardened-clean"` or `"hardened-needs-route"`)**
   - **Forbidden to re-launch whole-repo cold-start investigation questioning**; when involving new features, deviation fixes, module hardening, or single-module internal tuning/refactoring (`--kind tune|refactor`), prefer initiating via `bw workpack new` and advancing per the four-track procedure in item 0b above.
   - If only verifying the minimal regression of controlled modules: directly read the [repository hardening procedure](../repo-hardening/SKILL.en.md) and run the minimal regression via `bw route --workspace .` to refresh the receipt.

4. **Pure-implementation refactoring evidence re-anchoring (`hasSourceDrift == true` with zero change in business assertions/guards)**
   - Read only the [standardized understanding model procedure](../understanding-model/SKILL.en.md), call `reanchor_evidence` to shift code line numbers or paths while preserving the owner's original confirmations, then refresh the blueprint and run `bw record-run --workspace .`.

5. **Sanitized diagnostic feedback authorization management or tool-internal exception reporting**
   - Read only the [sanitized diagnostic feedback procedure](../issue-feedback/SKILL.en.md), using `bw feedback terms/status/grant/revoke/report`.

## Common deterministic CLI quick reference

| Goal | Command |
| --- | --- |
| One-click bootstrap mount and register the current repository | `bw bootstrap --workspace . --auto-host` |
| Start/reuse the local live Boundwright workbench service | `bw serve --workspace .` |
| Initiate / view / configure / blind-audit / accept workpacks | `bw workpack new\|list\|show\|config\|context\|confirm\|audit\|complete\|archive --workspace .` (append `--escaped` for escaped tests; use `--kind tune\|refactor` for cohesive tuning/refactoring) |
| Switch SDD adapter and sync OpenSpec guidance | `bw workpack config --adapter openspec --sync-openspec --sync-guidance --workspace .` |
| Register / query / merge / re-anchor regression defenses | `bw guard add\|list\|merge\|reanchor\|retire --workspace .` (append `--post-hoc` for hotfix post-hoc booking) |
| View pending design-rationale items / submit alignment decisions | `bw rationale list --pending --json` / `bw rationale resolve --file <json>` |
| Record workpack red-green tests, benchmark metrics, and regression receipts | `bw record-run --workspace . --workpack <name> [--metric <metric>=<value>]` |
| Controlled execution of blueprint structured intent orders | `bw apply <intent-id> --workspace .` |
| Export a zero-external-request single-file offline HTML | `bw export-html --workspace .` |
| 10-minute single-module icebreaking initialization | `bw quickstart --focus <dir> --workspace .` |
