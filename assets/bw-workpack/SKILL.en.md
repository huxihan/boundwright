---
name: bw-workpack
description: Create a Boundwright workpack in the current project from an acceptance goal and assign it a meaningful English identifier. Use when the user says "create a workpack for me" or "start a workpack", or invokes $bw-workpack / /bw-workpack directly.
---

[中文](SKILL.md) | English

# Create a Boundwright workpack

A natural-language request like "create a workpack for me to fix duplicate order submission" and a direct invocation `/bw-workpack fix duplicate order submission` enter the same flow. When you receive only an invocation or creation request without a goal yet, ask "What do you want to change?".

## Determine the kind and identifier

Run `bw workpack list --workspace . --json` in the target project. As needed, review the relevant specs, tests, and design records to determine what the user mainly wants to accept. Ask follow-up questions only when a missing fact would change the kind or the key scope. For example, when neither the spec nor the tests state whether duplicate submission should have been rejected in the first place, ask "Should the system have rejected duplicate submissions originally?".

| Acceptance goal | Parameter |
| --- | --- |
| Add a capability or change a confirmed business rule, interaction, or interface | `--kind feature` |
| Restore behavior prescribed by an existing requirement, contract, or confirmed design | `--kind fix` |
| Add tests, contract verification, or regression defenses for existing behavior | `--kind harden` |
| Keep behavior and contracts; accept against metrics such as latency, throughput, or memory | `--kind tune` |
| Keep behavior and contracts; accept against structural goals such as splitting responsibilities, deduplication, or reducing coupling | `--kind refactor` |

Adding tests alongside a fix is still `fix`; tidying the implementation alongside a new feature is still `feature`. Fixes default to plain `fix`. Append `--escaped` when there is evidence of a real escaped test from integration or production. Append `--post-hoc` when an urgent hotfix has already been committed and this round only adds verification and regression defenses. Pass the known scope via modules. Cohesive-track admission is verified by the CLI; when it rejects, report the specific reason and wait for the user to decide the follow-up scope or process.

Form a meaningful English `kebab-case` identifier from an action plus a business object, at most 63 characters. Express Chinese requirements in English semantics, e.g. `fix-duplicate-order-submission`; keep the user's own wording for the display title. For a same-name case, verify the target with `bw workpack show <identifier> --workspace . --json`. For the same matter, point directly to the existing workpack instead of creating a duplicate. For a different matter, add module, scenario, or constraint words, e.g. `fix-mobile-order-duplicate-submission`. When the CLI returns a name conflict, re-check candidate identifiers; avoid resolving conflicts with dates or random numbers.

## Initiate and report back

Pass `--name`, `--kind`, and `--title` explicitly. When related modules are confirmed, pass `--module <id>`, repeatable. Attach `--pain-point` per the user's scenario and accessible screenshot paths via `--attachment <path>`. Use the adapter already configured in the project.

```sh
bw workpack new --workspace . --json --name fix-duplicate-order-submission \
  --kind fix --title '修复订单重复提交'
```

Read `workpack` from the creation result; report the identifier, title, kind with the rationale for the decision, the current stage, and the next step. When the user only asks to create a workpack, stop once initiation completes. When the user also asks to advance, continue per the `bw` workpack procedure and the existing stage gates.
