<div align="center">
  <img src="assets/logo.svg" alt="boundwright logo" width="88" height="88" />
  <h1>boundwright</h1>
  <p><a href="README.md">中文</a> | <strong>English</strong></p>
  <p><strong>Bound right before AI writes.</strong></p>
  <p>
    Keep Vibe Coding fast without losing control — a zero-dependency engineering governance foundation that prevents projects from spiraling out of control as AI accelerates growth<br/>
    <sub>Honest State Blueprints · Millisecond Mini-TLC Bounded Model Checking · 4-Link Design Rationale Reconciliation · Adaptive SDD/TDD Workpacks · Host-Native Minimal Regression Guardrails</sub>
  </p>
  <p>
    <a href="https://github.com/huxihan/boundwright/actions/workflows/ci.yml"><img src="https://github.com/huxihan/boundwright/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
    <img src="https://img.shields.io/badge/Python-%3E%3D3.10-3776AB?logo=python&logoColor=white" alt="Python >= 3.10" />
    <img src="https://img.shields.io/badge/Dependencies-0%20(100%25%20Stdlib)-10B981" alt="Zero Dependencies" />
    <img src="https://img.shields.io/badge/Agent_Native-Skills_%C2%B7_MCP_%C2%B7_Hooks_%C2%B7_OpenSpec-0EA5E9" alt="Agent Native" />
  </p>
  <p>
    <a href="#5-minute-quickstart">Quick Start</a> ·
    <a href="#why-boundwright">Core Pain Points</a> ·
    <a href="#four-core-mechanisms-and-engineering-philosophy">Core Mechanisms</a> ·
    <a href="#typical-engineering-scenarios">Use Cases</a> ·
    <a href="#host-integration-and-cli-quick-reference">CLI & Ecosystem</a> ·
    <a href="#system-architecture-and-design-document-index">Architecture Docs</a>
  </p>
</div>

---

## Why `boundwright`?

### The Core Pain Point: Preventing Projects from Spiraling Out of Control as AI Accelerates

AI coding multiplies feature delivery speed, but **the faster code is generated, the faster an unguarded system slides into chaos**. Amid continuous high-frequency Vibe Coding iterations and team collaboration, many projects quickly slip from "moving at lightning speed" to "afraid to touch anything":

- **Module boundaries collapse; one change breaks everything**: each agent conversation takes the shortest path toward its single goal, easily piercing module-private implementations and making drive-by edits across directories; after a few rounds of feature stacking, old and new logic become deeply entangled and the blast radius of any change spins completely out of control.
- **Understanding decouples fast, with nowhere to verify the truth**: code grows far beyond the team's reading capacity; documentation, leftover historical code, and the current implementation contradict one another in the same repo; uncovered exception branches (`GAP`) and intent-violating implementation deviations (`DRIFT`) are silently masked, leaving owners unable to see the whole picture.
- **Verification becomes superficial and tech debt snowballs**: to close tasks quickly, tests degenerate into empty shells or weak-assertion false greens, while business code accumulates bare exception swallowing and redundant pass-through wrappers (AI slop); regression keeps slowing down until the critical path becomes a black box no one dares to touch.

### Breaking the "Brownfield Cold-Start Paradox"

Whether it is a **mature brownfield repository that has evolved for years** or a **project already losing control amid rapid Vibe Coding expansion**, introducing engineering governance runs into the same dilemma:

- **Keep letting AI edit without boundaries**: hidden coupling and production regression incidents amplify sharply with code size, and rework costs eventually consume the entire productivity dividend;
- **Pause to backfill repo-wide docs, unit tests, or heavyweight processes**: weeks of full-stop inventory and shock-therapy refactoring are a luxury the business cannot afford; pure natural-language conventions drift out of sync with fast-evolving code the day after they are written, and one-size-fits-all heavy approvals push developers to route around the tool entirely due to friction.

**`boundwright` unties this knot with progressive deterministic mechanisms — build honest boundaries first, then let AI build at full speed:**

> **`boundwright` comes from *"bound right"* (draw the boundaries accurately, bind the contracts firmly), condensing three core ideas:**
> - **Boundary (physical boundaries and black-box sealing)**: surgically lock the single directory you intend to evolve; peripheral modules not being touched are automatically sealed into `L0` Default-Deny black-box forbidden zones, with `PreToolUse` pre-write hooks physically blocking out-of-bounds modifications;
> - **Bounded Check (instant bounded verification and honesty about the unknown)**: a built-in zero-dependency Mini-TLC bounded model checker exhaustively verifies the `State × Event` completeness matrix and shortest invariant counterexamples in milliseconds; deviations are flagged `DRIFT`, unknown outcomes are explicitly marked `GAP` — never hallucinated into default happy paths;
> - **Bound Contract (adaptive contracts and an anti-decay ratchet)**: a minimal dual-view workbench carries human sign-off, routing changes by complexity across four SDD + TDD workpack tracks (with native anti-bypass OpenSpec bridging), driving the host's native test stack to deliver `O(1)` minimal regression and a one-way Ratchet against decay.

| Dimension | Unguarded Vibe Coding (unbounded edits) | Traditional repo-wide audits / heavyweight static specs | **`boundwright` progressive boundary governance** |
| --- | --- | --- | --- |
| **First-adoption cost** | 0 minutes (spirals into rework as scale grows) | Weeks of halted audits or shock-therapy refactoring | **10-minute single-module cold start** (`--focus` locks just 1 directory) |
| **Peripheral module safety** | Cross-directory collateral edits easily detonate unknown side effects | Relies on humans grinding line by line through thousands of diff lines | **Automatically sealed into `L0` black-box zones**; pre-write hooks block out-of-bounds edits on the spot |
| **Global understanding & stale docs** | Easily misled by outdated docs; unknown branches silently slip through | Static long-form docs drift from real code the day they are written | **Three-way doc/code/inference reconciliation** + Mini-TLC explicitly flags `GAP`/`DRIFT` |
| **Test & code quality** | Weak-assertion false greens and redundant filler code easily slip in | No mechanical verification; relies entirely on discipline | **AST interception of weak-assertion stubs + Red-then-Green receipts + Unslop hygiene checks** |
| **Daily development friction** | No gates at all | One-size-fits-all heavy process; even small internal tweaks need layers of forms | **4-track adaptive gating** (cohesive tuning needs no prior approval; crossing boundaries auto-escalates) |
| **Regression verification time** | No tests, or slow full runs on every change | Hand-picked tests easily miss cross-module contracts | **Precisely routes the minimal native test set by source file and blast radius** (`bw route`) |

---

## 5-Minute Quickstart

The underlying engine, the live workbench daemon, the stdio MCP Server, the lifecycle hooks, and the PEP 517 packager are **100% built on the Python >= 3.10 standard library (`dependencies = []`)** — no Node.js runtime, no external database, and no cloud account required.

### Option 1: Let the Agent Install and Open the Blueprint (Recommended)

Open the repository you want to onboard to Boundwright in your coding assistant, and paste the following prompt:

> Please install Boundwright for this repository. I authorize you to install the CLI and plugins directly. Follow the "Plugin Installation and Verification" section in the README of `huxihan/boundwright`, and confirm the plugin is installed and usable. Only if the coding assistant does not support Boundwright plugins, mount the workspace skill instead. After installation and bootstrap complete, use Boundwright to analyze one core business module. Once the blueprint is saved, run `bw serve --workspace . --json` and prefer opening the returned address automatically with the built-in browser. If the built-in browser is unavailable, use `bw serve --workspace . --browser --json` to invoke the system default browser. If the live service fails to start, try `bw open --workspace . --browser --json` to open the offline blueprint. Report the installation result and the page address. Ask for my consent before installing or initializing OpenSpec.

### Option 2: Three CLI Steps

#### 1. Install and One-Command Bootstrap the Host Environment

```sh
# Global install (provides both the short command bw and the full command boundwright; uvx also works for install-free runs)
pipx install git+https://github.com/huxihan/boundwright

# Bootstrap the target repository, mount workspace skills, and start the local live workbench
bw bootstrap --workspace /path/to/your-repo --auto-host --serve
```

Workspace installation and bootstrap check the OpenSpec CLI, repository initialization, and native plugins. The terminal only asks about missing optional steps; press Enter to skip. On first-time configuration, if OpenSpec is ready it is selected; otherwise the built-in mode is used.

**Plugin Installation and Verification**

First install the missing `bw` with the commands above, then run `bw doctor --workspace . --json` in the target repository and inspect `checks.onboarding`. For automated bootstrap, use `bw bootstrap --workspace . --auto-host --json`, adding the parameters matching your installation method.

The Codex and Claude Code installation scripts both run from the Boundwright source directory. Prefer reusing an existing checkout, or clone the Boundwright repository into a persistent directory such as `~/.local/share/boundwright/source`. Both plugins provide `bw`, `bw-workpack`, and MCP services, and depend on that source directory and the Python interpreter used at install time. After installation, return to the target repository to run bootstrap.

- **Codex**: run [`python3 scripts/install_codex_plugin.py`](scripts/install_codex_plugin.py); requires a Codex CLI that supports `codex plugin add`. Confirm the plugin is installed and enabled with `codex plugin list --marketplace boundwright-local --json`. After reopening Codex, the plugin can be invoked in new conversations.
- **Claude Code**: run [`python3 scripts/install_claude_plugin.py`](scripts/install_claude_plugin.py); the script registers a local marketplace through the Claude Code CLI and installs a user-level plugin. Confirm with `claude plugin list --json` that `boundwright@boundwright-local` has `enabled` set to `true`. In new sessions you can invoke `/boundwright:bw` or `/boundwright:bw-workpack`.
- **Antigravity**: once the health check detects the plugin directory, add `--install-plugin` to the bootstrap command and check that `onboarding.actions.installPlugin.status` in the output is `installed`.
- **Other coding assistants**: mount available workspace skills via `--auto-host` on the bootstrap command, and check the `hostMounts` report for mount results.

#### 2. Zero-Risk Trial: 3-Minute Mini Brownfield Playground (`bw playground`)

Don't want to touch real business code first? With one command, materialize into an empty directory a mini e-commerce brownfield Git repository condensing the classic hazards of "cross-module private ledger writes, state-guard deviations (`DRIFT`), and external gateway timeout blind spots (`GAP`)" (walkthrough: [PLAYGROUND.en.md](assets/bw/playground/PLAYGROUND.en.md)):

```sh
bw playground --output /tmp/boundwright-playground
cd /tmp/boundwright-playground
python3 demo_cli.py   # Reproduce the brownfield DRIFT and GAP architectural defects in 30 seconds
bw status             # Diagnose the workspace lifecycle stage and the single recommended next step
```

#### 3. Real-Repo Cold Start: Lock a Single Module in 10 Minutes (`bw quickstart`)

Onboarding a large project for the first time **requires no repo-wide audit** — specify only the **1 business subdirectory** you plan to modify today; all other unexplored sibling directories are automatically placed under peripheral protection and mapped to `L0` black-box forbidden zones:

```sh
cd /path/to/your-repo
bw quickstart --focus src/orders
```

Then invoke Boundwright's `bw` skill in your coding assistant. After the initial blueprint is saved, the agent preferentially opens the workbench in the built-in browser and reports the page address. You can also run `bw serve --browser` at any time to reopen the live blueprint, or `bw open --browser` to open the offline `inspector.html`. Once the module baseline is hardened, every daily iteration gets second-level regression scoped by blast radius:

```sh
bw route                                       # Compute the minimal must-run native test command from the git diff blast radius and block L0 boundary violations
bw record-run && bw verify --require-runtime   # Seal a real green-run receipt matching the current source digest and complete scope/boundary/ratchet verification
```

---

## Four Core Mechanisms and Engineering Philosophy

```mermaid
flowchart LR
    A["1. Local controlled forensics<br/>bw quickstart · SHA-256 receipts"] --> B["2. 4-link design rationale & state modeling<br/>Doc/code/inference reconciliation · 3-bucket code triage"]
    B --> C["3. Mini-TLC bounded model checking<br/>VERIFIED · PLAN · DRIFT · GAP"]
    C --> D["4. Dual-view zero-self-justification workbench<br/>System Blueprint · Evolution Workboard"]
    D --> E["5. 4-track SDD/TDD & native hardening<br/>PreToolUse gates · O(1) minimal regression"]
    E -. "Escaped-defect triage write-back / pure-refactor evidence reanchoring" .-> C
```

### 1. The 4-Link Design Rationale Loop and Three-Way Reconciliation (Stop Code from Piling into Confusion)

After rapid expansion, the worst fear is "no one remembers why things were split this way, and no one can tell whether the docs or the code is telling the truth." `boundwright` builds a 4-link design rationale chain of **Requirement → Approach → Design → Implementation** for the project and every module, and performs three-way reconciliation across **documentation claims, code facts, and structural inference**:

- **Honest presentation of inference and conflict**: when documentary evidence is missing, it generates `Inferred rationale · Pending confirmation` from code structure; when documentation contradicts the current implementation, it forcibly labels the item `Docs conflict with code · Pending confirmation` without blindly trusting either side, and mechanically surfaces **ownerless implementations (`ORPHAN_IMPL`)** not anchored to any business requirement;
- **AI-led minimal alignment (`/bw clarify`)**: the AI lays out evidence item by item as "evidence → judgment → options"; the owner only needs to click a choice or correct it in one sentence (the `ownerReply` verbatim is mandatory, and unanswered items are never marked confirmed on their own);
- **Strict separation of diagnosis and surgery**: alignment sessions only update the `.boundwright/` model and blueprint (quarantining stale docs and marking leftover code for cleanup) and **never touch any business source file**; actual cleanup is uniformly executed by controlled workpacks.

### 2. Four-State Honest State Machines and Millisecond Mini-TLC Bounded Checking (No Imagined Hidden Risks)

Every transition in the state machine strictly distinguishes "objective code facts" from "subjective business intent". The built-in zero-dependency **Mini-TLC** runs bounded BFS to find unreachable states, non-terminal deadlocks, and shortest invariant counterexamples, and forcibly binds them to host-native test semantics:

| Diagnostic state | Engineering meaning | Enforced mapping to the host-native test net |
| --- | --- | --- |
| **`VERIFIED`** | Code implementation fully matches confirmed business intent and guard conditions | Bound to native unit tests with strong positive/negative assertions (locked together with `FORBIDDEN` explicitly forbidden transitions) |
| **`PLAN`** | Target transitions not yet implemented in a new-project blueprint or iteration plan | Forced mapping to host-native `todo` / `skip`; mechanically blocks empty `pass`, `assert True`, or `is not None` weak-assertion stubs |
| **`DRIFT`** | Existing implementation violates confirmed design or lacks key guards | Explicitly exposes deviation anchors and auto-generates paved-road remediation prescriptions using standard design patterns |
| **`GAP`** | External exceptions or branch outcomes unexplored (e.g., a dangling callback timeout) | Points directly at the explicit `GAP` in the blueprint and marks `todo` / `skip`; **never hallucinates a default happy path onto the diagram** |

### 3. The Dual-View Zero-Self-Justification Workbench and the `L0–L3` Progressive Hardening Scalpel

Following the **zero-self-justification principle** (the UI only shows decision-facing plain language, hiding machine keys and tool self-certification internals), the `boundwright` workbench (same source for the `bw serve` local live service, the IDE side-pane MCP App, and the zero-external-link offline `inspector.html`) converges into two core views:

- **System Blueprint**: the default first screen, drilling down layer by layer from "system panorama → module flow subgraph", presenting module **health** (healthy / deviated / pending confirmation) and **hardening level** (honestly distinguishing **pure core locked by unit tests** vs **cross-module contracts or I/O shells awaiting live runs**), with illustrated guides, four-layer briefings, and impact highlighting — turn an architectural risk or a new requirement into a workpack in one click.
- **Evolution Workboard**: shows workpack progress, adapters, and verification results. To create one, tell the project's agent conversation "help me create a workpack to fix duplicate order submission", or invoke `/bw-workpack fix duplicate order submission` directly.

Underneath, **`L0–L3` progressive hardening gears** match governance investment precisely to business priority:
- **`L0` peripheral black-box sealing (Black-Box Zone)**: adjacent modules not being touched for now are sealed — at **zero refactoring cost** — into Default-Deny write-protected zones;
- **`L1` zero-refactor sidecar sprouting (Sprout)**: high-coupling legacy files are forbidden from growing more inline branches; new logic is extracted into pure-function sidecar units with independent unit tests, and a dual-granularity one-way ratchet is enabled against decay;
- **`L2` minimally invasive pure-core extraction (Pure Core)**: actively iterated modules have core state decisions separated from external I/O, locked down with dedicated write allowlists, cross-language static import boundaries, and state-matrix unit tests;
- **`L3` cross-module contract lockdown (Full Lockdown)**: critical paths are fully covered with module unit tests (Tier 1), cross-module public-boundary contract tests (Tier 2), and key coordination-protocol smoke tests (Tier 3).

### 4. Adaptive 4-Track Workpacks, OpenSpec Anti-Bypass Bridging, and the Construction Anti-Decay Loop

To avoid "every change, big or small, going through cumbersome approval", `boundwright` uses a 4-track mechanism of **"model nomination + deterministic script gating + in-flight dynamic escalation via `PreToolUse` hooks"**, and natively bridges **OpenSpec** bidirectionally (automatically scanning and adopting `openspec/changes/*`, non-destructively syncing collaboration rules in `openspec/config.yaml`, and physically blocking source edits that bypass unconfirmed spec gates):

| Evolution track | Applicable change types | Gating and verification strategy |
| --- | --- | --- |
| **A. Standard dual-gate contract track** | New `feature` · routine `fix` | `Impact assessment → spec design → Red-then-Green construction → hardening acceptance`; mandatory red-light reproduction at the real business entry first (blocks bare `assert False` fake reds) |
| **B. Escaped-defect single-gate fast lane** | Real escaped defects from integration/prod `fix --escaped` | Assessment and spec merge into a one-page "escaped-defect retrospective card"; **one human confirmation goes straight to construction**; at closeout, macro omissions are written back to the blueprint and micro pitfalls are booked into `regressionGuards` |
| **C. Zero-approval cohesive evolution track** | Performance tuning `tune` · cohesive refactoring `refactor` | Single-module private implementations (Radius 1) **skip prior approval and go straight to construction** (`tune` records `--metric` baseline comparisons); the moment `publicEntryPaths` public entrypoints are touched, **`PreToolUse` blocks on the spot and auto-escalates to `spec` to sign off a spec** |
| **D. Defense hardening & post-hoc ratification track** | Module hardening `harden` · emergency hotfix `fix --post-hoc` | Backfilling tests for existing code or **post-hoc registration after an emergency prod fix lands first** (`bw guard add --post-hoc`); no need to fabricate red lights — booked on strong assertions and real green runs |

Four built-in defenses suppress code decay from continuous AI iteration:
- **Zero-disturbance `regressionGuards`, awakened only when a line is crossed**: local boundary pitfalls are booked against `watchedPaths`; new-requirement assessments never preload the historical defense list (keeping cognitive and context overhead at `O(1)`), and the original pitfall reason is automatically surfaced only when a change breaks a protected source file and triggers a red light; supports merging (`merge`), reanchoring (`reanchor`), and retirement (`retire`);
- **Unslop code-hygiene check at construction closeout**: automatically detects newly added bare exception swallowing, single-use pass-through wrapper functions, deep-nesting spikes, and code bloat ratios — rejecting defensive AI filler code;
- **Self-healing micro-prescriptions on hook walls**: when a gate blocks, the rejection receipt carries a precise, executable 5–8 line micro-prescription — zero token cost in normal times, instant correction on violation;
- **Independent adversarial blind audit for high-risk changes**: cross-module (Radius 2) or `L3` high-risk workpacks export an incremental blind-audit packet free of main-session context contamination (`bw workpack audit --export`), handed to an independent read-only subagent to nitpick boundary scenarios.

---

## Typical Engineering Scenarios

| Engineering pain point / scenario | `boundwright` solution path | Recommended entry command / prompt |
| --- | --- | --- |
| **Vibe Coding spiraling after rapid expansion**<br/>Features pile up faster and faster, but the architecture gets sticky, old logic keeps breaking, and tests become a formality | Establish module write allowlists, state completeness matrices, Red-then-Green TDD receipts, and Unslop hygiene gates (also applicable to governing late-stage "wishful programming" loss of control) | `bw bootstrap --workspace . --auto-host --serve` |
| **Partial cold start in large brownfield / legacy repos**<br/>Massive historical code with few unit tests — you dare not let AI loose on it, yet cannot halt work to refactor | Cold-start by locking just 1 target directory in 10 minutes; sibling directories auto-seal into `L0` black-box protected zones; complex legacy files evolve via `L1` Sprout sidecars | `bw quickstart --focus <target-subdir>` |
| **Taking over a project with stale docs and mixed old/new code**<br/>The README conflicts with the code; you cannot tell which logic is live and which is abandoned residue | 4-link design rationale three-way reconciliation + `ORPHAN_IMPL` ownerless-implementation clustering inference; strict separation of diagnosis and surgery | Send `/bw clarify` in your AI assistant |
| **Steady 0-to-1 start for greenfield projects**<br/>Lock architectural boundaries from the first version and avoid sliding into a big-ball-of-mud as iterations proceed | Draft all state transitions as `PLAN`; after Mini-TLC verifies in seconds that there are no deadlocks or invariant conflicts, directly generate native test skeletons and boundary gates | `bw bootstrap --workspace . --auto-host`, then send `/bw` |
| **Anti-bypass gates for OpenSpec / SDD teams**<br/>Spec proposals are written, yet the agent still skips confirmation and edits code directly, or writes across module boundaries | Automatically discovers and adopts `openspec/changes/*`; unconfirmed gates or out-of-bounds source writes are blocked on the spot by `PreToolUse` hooks | `bw workpack config --adapter openspec --sync-openspec --sync-guidance` |
| **Stopping the bleeding from escaped prod defects and preventing hotfix recurrence**<br/>A prod defect was just fixed; you don't want to redo the cumbersome upfront process, but you need a lasting defense | Escaped defects from integration go through a single-confirmation fast lane; already-committed emergency hotfixes are registered `--post-hoc` as source-file-level regression defenses | `bw workpack new --kind fix --escaped ...` or `bw guard add --post-hoc ...` |
| **Boundary anti-corrosion in polyglot multi-package repos**<br/>Prevent the shared infrastructure layer from back-referencing the business layer, or private implementations being reached directly bypassing public entrypoints | 100% standard-library cross-language dependency-boundary and single-function test-body parsing (Python / TS / JS / Go / Rust / Java / Kotlin / C#) | `bw verify --workspace . --require-runtime` |
| **Enterprise intranets, offline sandboxes, and high-privacy compliance environments**<br/>Air-gapped isolation, no unaudited third-party packages, and strict prohibition on business source leaving the premises | `dependencies = []` pure Python standard-library offline `.whl` deployment + zero-external-link offline `inspector.html` + zero silent telemetry | `bw export-html --workspace .` |

---

## Host Integration and CLI Quick Reference

### Native Coding-Agent Ecosystem Integration

The repository root ships a complete host plugin and skill manifest ([plugin.json](plugin.json) · [mcp_config.json](mcp_config.json) · [hooks.json](hooks.json) · [skills/bw/SKILL.md](skills/bw/SKILL.en.md)):

- **Stage-aware progressive-disclosure master control (`/bw`)**: the top-level skill [SKILL.md](assets/bw/SKILL.en.md) forces `bw status --json` first to determine the workspace stage, then loads exactly **1** lower-level submodule protocol on demand, avoiding crowding the context window all at once;
- **Pure standard-library MCP Server and side pane (`bw mcp-serve`)**: provides a stdio JSON-RPC MCP toolset and an `aux_pane` sidebar blueprint app, supporting blueprint review, SDD configuration, and workpack initiation and confirmation inside the IDE;
- **Dual-layer Default-Deny lifecycle hooks (`bw hook`)**: 100% zero-interference pass-through for unmanaged ordinary repositories; for managed workspaces, unconditionally blocks writes into `L0` black-box zones, intercepts source changes that bypass workpack/OpenSpec gates, and enforces the active module's write allowlist;
- **Automatic Git branch-slot isolation**: `.boundwright/branches/<slot>/` isolates understanding models, blueprints, and hardening pointers per branch; switching branches hot-swaps snapshots automatically or triggers a fork-protection freeze, preventing cross-branch state bleed.

### Unified `bw` (`boundwright`) CLI Quick Reference

| Category | Command | Core function |
| --- | --- | --- |
| **Bootstrap & health** | `bw bootstrap [--workspace .] [--auto-host] [--serve]` | Detects optional components, registers the workspace, mounts workspace skills, and starts services on demand; use `--install-plugin` to install the Antigravity native plugin |
| **Bootstrap & health** | `bw doctor` / `bw status [--json]` | Checks Python, sandbox Git, template and adapter health; precisely determines the workspace stage, source drift, and the single recommended next step |
| **Cold start & playground** | `bw playground --output <dir>` / `bw quickstart --focus <dir>` | Initializes the mini brownfield playground in an empty directory (strictly refuses non-empty directories); locks a single business directory for cold start and isolates the periphery as `L0` black boxes |
| **Workbench & export** | `bw serve [--daemon\|--stop\|--sync-branch]` | Starts or idempotently reuses the local `127.0.0.1` zero-dependency HTTP+SSE live workbench service, with multi-workspace switching and branch sync |
| **Workbench & export** | `bw open [--browser]` / `bw export-html` / `bw diff` | Opens the offline `inspector.html`; exports a single-file offline HTML embedding workpacks and hardening summaries; generates cross-snapshot `blueprint_diff` |
| **Design rationale alignment** | `bw rationale list [--pending]` / `bw rationale resolve --file <json>` | Lists pending items in the project and module 4-link design rationale; writes back alignment decisions with the owner's verbatim words and recomputes the blueprint |
| **Workpack evolution** | `bw workpack new\|list\|show\|config\|context\|confirm\|audit\|complete\|archive` | Full-lifecycle management of 4-track SDD+TDD workpacks, switching `openspec`/`builtin` adapters, and registering independent blind audits for high-risk changes |
| **Defenses & intents** | `bw guard add\|list\|merge\|reanchor\|retire` / `bw apply <ACT-id>` | Manages source-file-level `regressionGuards` (including `--post-hoc` hotfix registration); validates branch baselines and executes structured intent sheets under control |
| **Hardening & gates** | `bw plan` / `bw route` / `bw record-run` / `bw verify` | Generates host-native hardening manifests, computes minimal regression commands by blast radius, seals red/green test and metric receipts, and performs full-dimension gate verification |
| **Ratchet & blind audit** | `bw tighten` / `bw audit-packet` | One-way tightens dual-granularity brownfield ratchet baselines after fixing historical debt; exports sanitized independent blind-audit evidence packets |
| **Mounting & privacy** | `bw install` / `bw uninstall` / `bw feedback status\|terms\|grant\|revoke\|report` | Securely mounts signed skill/plugin packages or uninstalls them with zero residue; manages the default-off local anonymous-topology diagnostic feedback |

---

## System Architecture and Design Document Index

The whole pipeline uses an **atomic snapshot commit protocol** (`CURRENT.json` + SHA-256 digest verification), and the frontend/backend semantic contract converges on the single-track `1.0` standard. **This repository itself has completed end-to-end self-bootstrap hardening (Self-Bootstrap) around all 8 controlled modules and 7 core state machines, blind-scan reconciliation of the source tree without preset assumptions, and 100% Python standard-library CI gate verification**:

- **Overall architecture**: [System architecture, North Star positioning, and the single-track handoff protocol](docs/design/architecture.md) (Chinese) · [Reusable engineering patterns and technology selection notes](docs/design/reuse-notes.md) (Chinese)

| Layer & module | Core responsibilities | Design & contract document entry points |
| --- | --- | --- |
| **0. Distribution, workbench collaboration & workpack orchestration**<br/>`onboarding-and-distribution` | In-tree zero-dependency PEP 517 build, unified `bw` CLI, HTTP+SSE workbench service, 4-track workpacks and OpenSpec bridging, MCP App + dual-layer Default-Deny hooks, `quickstart` and `playground` | [Design doc](docs/design/onboarding-and-distribution.md) (Chinese) · [Top-level protocol](assets/bw/SKILL.en.md) · [pyproject.toml](pyproject.toml) · [Build backend](_bw_build_backend.py) |
| **1. Controlled repository investigation**<br/>`repository-investigation` | Controlled-path and cross-process budgeted read-only forensics, SHA-256 read receipts, design-intent and doc-freshness clue collection, four-dimension host technology profiling | [Design doc](docs/design/repository-investigation.md) (Chinese) · [Investigation protocol](assets/repository-investigation/SKILL.en.md) · [Investigation contract](assets/repository-investigation/contracts/investigation.en.md) · [Minimal example](assets/repository-investigation/contracts/examples/minimal.json) |
| **2. System understanding & rationale proofreading**<br/>`system-understanding` | Builds the "requirement—approach—design—implementation" loop, identifies stale docs and abandoned-approach residue, clusters ownerless implementations, and persists versioned work records that support chat-free continuation | [Design doc](docs/design/system-understanding.md) (Chinese) · [Proofreading protocol](assets/system-understanding/SKILL.en.md) · [Work record contract](assets/system-understanding/contracts/understanding-work.en.md) · [Partial freeze example](assets/system-understanding/contracts/examples/partial-freeze.json) |
| **3. Standardized understanding model**<br/>`understanding-model` | Maintains first-class hierarchical state machines (composite nesting, orthogonal partitions, `forbidden` transitions, and invariants), the three-bucket code attribution, four defect categories, and disturbance-free evidence reanchoring for pure refactors (`reanchor_evidence`) | [Design doc](docs/design/understanding-model.md) (Chinese) · [Modeling protocol](assets/understanding-model/SKILL.en.md) · [Model contract](assets/understanding-model/contracts/understanding-model.en.md) · [Task contract](assets/understanding-model/contracts/module-tasks.en.md) · [Snapshot example](assets/understanding-model/contracts/examples/snapshot-protocol.json) · [Community example](assets/understanding-model/contracts/examples/community.json) |
| **4. Statechart blueprints & the dual-view workbench**<br/>`document-expression` · `ui-inspector` | Generates `statechart-ir.json`, runs Mini-TLC bounded checking, projects the 4-link design rationale and ownerless implementations, and renders the Git text track (`.md/.mmd/.svg`) plus the same-source offline/online/MCP workbench `inspector.html` | [Design doc](docs/design/document-expression.md) (Chinese) · [Expression protocol](assets/document-expression/SKILL.en.md) · [Blueprint contract](assets/document-expression/contracts/document-expression.en.md) · [Config example](assets/document-expression/contracts/examples/blueprint-config.json) · [Frontend build config](ui/inspector/vite.config.ts) |
| **5. Repo hardening, anti-fake reconciliation & minimal regression**<br/>`repo-hardening` | Aligns with the host-native test stack; enforces Default-Deny scope guards, cross-language static boundary rechecks, weak-assertion stub interception, `regressionGuards`, Unslop hygiene checks, the dual-granularity ratchet, and `O(1)` minimal regression routing | [Design doc](docs/design/repo-hardening.md) (Chinese) · [Hardening protocol](assets/repo-hardening/SKILL.en.md) · [Hardening contract](assets/repo-hardening/contracts/hardening.en.md) · [Manifest example](assets/repo-hardening/contracts/examples/minimal-manifest.json) · [Bootstrap script](assets/repo-hardening/scripts/build_self_bootstrap.py) |
| **6. Open-source sanitized diagnostic feedback**<br/>`issue-feedback` | Default-off terms authorization, tool-internal exception triage, local whitelist remapping + a second reverse token-scan hard circuit breaker, `gh` fingerprint dedup filing / offline `outbox`, and crowdsourced regression ingestion | [Design doc](docs/design/issue-feedback.md) (Chinese) · [Feedback protocol](assets/issue-feedback/SKILL.en.md) · [Feedback contract](assets/issue-feedback/contracts/feedback.en.md) · [Consent terms](assets/issue-feedback/contracts/terms.md) · [Anonymous topology example](assets/issue-feedback/contracts/examples/minimal-repro.json) |

---

## Privacy and Security Commitment (Zero Silent Telemetry)

`boundwright` **contains no centralized telemetry backend, tracking pixels, or background instrumentation**. The optional tool diagnostic feedback component strictly observes three deterministic defenses:

1. **Strictly off by default (opt-in)**: the initial state is always `off` (enterprise CI can hard-lock it globally with the `BW_FEEDBACK_FORCE_OFF=1` environment variable); it can only be enabled after explicitly reviewing and granting the terms, and can be revoked at any time with one command, `bw feedback revoke`.
2. **Purely local whitelist anonymization + a second reverse hard circuit breaker**: triggers only for `boundwright`'s own internal failures (business-repo `GAP`, `DRIFT`, or gate interceptions never trigger it); physically discards raw exception text and file paths, one-way remaps the state machine into the anonymous topology `M1/S1/E1/G1/I1`, and runs a second reverse token scan — even **1** residual business-private token immediately blows the fuse and blocks sending.
3. **Publicly auditable channel**: only reuses the machine's publicly auditable `gh` CLI for filing (in offline environments, reports are automatically written to the local `.boundwright/feedback/outbox/` for human review).

---

## Contributor Verification and Local Self-Check

When adding, moving, or deleting source files, update `MODULE_OWNERSHIP` in `assets/repo-hardening/scripts/build_self_bootstrap.py`. When adding a test suite directory, update `SUITES` in `tests/run_all.py`. Run the first CI check before submitting changes.

```sh
python3 assets/repo-hardening/scripts/build_self_bootstrap.py --check-ownership
```

After cloning this repository, you can run the full deterministic regression with one command — no third-party Python dependencies required (covering all 9 test suites, offline `.whl` packaging and install smoke tests, example contract builds, this repo's self-bootstrap gate verification, and a repo-wide Markdown link check):

```sh
python3 tests/run_all.py --contracts --links
```

<details>
<summary><strong>Expand for per-module independent contract validation and self-bootstrap debugging commands</strong></summary>

```sh
# Module 1: controlled repository investigation contract and unit tests
python3 assets/repository-investigation/scripts/validate_investigation.py assets/repository-investigation/contracts/examples/minimal.json
python3 -m unittest discover -s tests/repository-investigation

# Module 2: system understanding work-record contract and unit tests
python3 assets/system-understanding/scripts/validate_understanding.py assets/system-understanding/contracts/examples/partial-freeze.json
python3 -m unittest discover -s tests/system-understanding

# Modules 3 & 4: standard state-machine model validation, dual-track blueprint builds, and offline workbench verification
python3 assets/understanding-model/scripts/validate_model.py assets/understanding-model/contracts/examples/community.json --tasks assets/understanding-model/contracts/examples/community-tasks.json
python3 tests/understanding-model/build_examples.py
python3 tests/document-expression/build_demo.py --output /tmp/boundwright-blueprint-demo
python3 assets/document-expression/scripts/expression_check.py validate /tmp/boundwright-blueprint-demo/community/blueprint/snapshots/snapshot-00000001

# Module 5: rebuild this repo's own .boundwright/ bootstrap blueprint and hardening snapshots, and verify minimal regression routing
python3 assets/repo-hardening/scripts/build_self_bootstrap.py
python3 -m boundwright verify --workspace . --require-runtime
python3 -m boundwright route --workspace . --changed assets/repo-hardening/scripts/coverage_ledger.py
python3 -m boundwright route --workspace . --changed boundwright/workpacks.py
```

</details>

---

## License

Released under the [MIT License](LICENSE).
