import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { getLocale, setLocale } from '../src/i18n/locale';
import {
  buildSpotlightIssues,
  GOVERNANCE_HUMAN_MAP,
  PATTERN_HUMAN_ADVICE,
  RELATION_KIND_HUMAN,
  SMELL_HUMAN_TITLES,
  STATUS_THEMES,
  summarizeMachinePlain,
} from '../src/i18n/humanize';
import {
  formatEdgeHealthLabel,
  formatHealthCounts,
  HEALTH_LABEL,
  HEALTH_THEMES,
} from '../src/presentation/health';
import {
  formatGuardCountNote,
  HARDENING_LABEL,
  HARDENING_SCOPE,
  hardeningInfo,
  SHELL_RISK_SCOPE,
} from '../src/presentation/hardening';
import {
  buildCleanupWorkpackTitle,
  buildModuleRationaleStrip,
  buildPanoramaGuide,
  guideVisibleTexts,
  RATIONALE_SOURCE_LABEL,
  RATIONALE_STATUS_LABEL,
  stripVisibleTexts,
} from '../src/presentation/guide';
import { buildBrief, briefVisibleTexts } from '../src/presentation/brief';
import { summarizeBlueprintDiff } from '../src/presentation/diff';
import {
  ARCHIVE_RESOLUTION_LABEL,
  evidenceText,
  expandScopeCommand,
  FIX_MODE_BADGE_LABEL,
  gateActionLabel,
  KIND_LABEL,
  STAGE_LABEL,
  stageStatusText,
  stageSteps,
  TRACK_LABEL,
} from '../src/presentation/workpack';
import {
  layoutBoundaryPanorama,
  layoutRuleFlowGraph,
  layoutStatechartGraph,
} from '../src/layout/elkLayout';
import { StaticHtmlAdapter } from '../src/runtime/StaticHtmlAdapter';
import { WorkbenchShell } from '../src/components/WorkbenchShell';
import { BlueprintView } from '../src/components/BlueprintView';
import { BlueprintGuide } from '../src/components/BlueprintGuide';
import { RationaleStrip } from '../src/components/RationaleStrip';
import { BriefPanel } from '../src/components/BriefPanel';
import { CollapsibleMatrix } from '../src/components/CollapsibleMatrix';
import { GitSyncBanner } from '../src/components/GitSyncBanner';
import { BlueprintNotice } from '../src/components/BlueprintNotice';
import { WorkboardView } from '../src/components/WorkboardView';
import type { BlueprintDiff, InspectorPayload, StatechartIR, Workpack } from '../src/types';

const CJK_RE = /[\u4e00-\u9fff]/;

function assertNoChinese(label: string, text: string) {
  // Allow the language toggle button itself ("中文") inside data-lang-option="zh"
  const stripped = text.replace(/data-lang-option="zh"[^>]*>中文<\/button>/g, 'data-lang-option="zh"></button>');
  const match = stripped.match(CJK_RE);
  assert.equal(
    match,
    null,
    `[${label}] Unexpected Chinese character found in English mode: "${match?.[0]}" in:\n${stripped.slice(
      Math.max(0, (match?.index ?? 0) - 40),
      (match?.index ?? 0) + 60,
    )}`,
  );
}

function makeEnglishIR(): StatechartIR {
  return {
    irVersion: '1.0',
    project: { id: 'demo-shop', name: 'Demo Shop' },
    scope: 'Order checkout and coupon lifecycle',
    model: { modelId: 'demo-shop', revision: 'r1', generatedAt: '2026-12-09T00:00:00Z' },
    modules: [
      {
        id: 'orders',
        name: 'Order Service',
        purpose: 'Manages order creation, payment, and cancellation.',
        ready: true,
        status: 'agreed',
        ownership: {
          owned: [{ unitId: 'u-order', title: 'Order state machine', paths: ['src/orders/state.ts'] }],
          shared: [],
        },
        risk: { DRIFT: 1, GAP: 1, UNHANDLED_GAP: 1, deadlocks: 1, counterexamples: 1 },
      },
      {
        id: 'coupons',
        name: 'Coupon Engine',
        purpose: 'Validates and redeems promotional coupons.',
        ready: false,
        status: 'candidate',
        ownership: { owned: [], shared: [] },
        risk: { DRIFT: 0, GAP: 0, UNHANDLED_GAP: 0, deadlocks: 0, counterexamples: 0 },
      },
    ],
    sharedObjects: [{ id: 'obj-order', name: 'OrderRecord', moduleIds: ['orders', 'coupons'] }],
    boundaries: [
      {
        id: 'b-1',
        kind: 'relation',
        relationKind: 'handoff',
        diagnosticStatus: 'DRIFT',
        moduleIds: ['orders', 'coupons'],
        fromModuleIds: ['orders'],
        toModuleIds: ['coupons'],
        fromName: 'Order Service',
        toName: 'Coupon Engine',
        reasons: ['Order service writes directly to coupon table'],
        claims: [{ statement: 'Orders must redeem coupons through public API' }],
        roles: [{ moduleId: 'orders', role: 'Initiates coupon redemption' }],
        paths: ['src/orders/checkout.ts'],
      },
    ],
    stateMachines: [
      {
        id: 'sm-order',
        name: 'Order Lifecycle',
        moduleIds: ['orders'],
        states: [
          { id: 's-init', name: 'Initial', kind: 'initial', parentStateId: null },
          { id: 's-pending', name: 'Pending Payment', kind: 'normal', parentStateId: null },
          { id: 's-paid', name: 'Paid', kind: 'terminal', parentStateId: null },
        ],
        events: [
          { id: 'ev-pay', name: 'Pay Order' },
          { id: 'ev-cancel', name: 'Cancel Order' },
        ],
        transitions: [
          {
            id: 't-entry',
            entry: true,
            kind: 'allowed',
            fromStateId: 's-init',
            toStateId: 's-pending',
            eventId: null,
            diagnosticStatus: 'VERIFIED',
            guards: [],
            reasons: [],
            claims: [],
            codeUnits: [],
            gaps: [],
          },
          {
            id: 't-pay',
            entry: false,
            kind: 'allowed',
            fromStateId: 's-pending',
            toStateId: 's-paid',
            eventId: 'ev-pay',
            diagnosticStatus: 'DRIFT',
            guards: [{ text: 'Payment amount matches order total' }],
            reasons: ['Skips coupon lock check'],
            conformance: { status: 'DRIFT', reason: 'Skips coupon lock check' },
            claims: [{ statement: 'Payment transitions pending order to paid' }],
            codeUnits: [{ unitId: 'u1', paths: ['src/orders/pay.ts'] }],
            gaps: [],
          },
          {
            id: 't-cancel',
            entry: false,
            kind: 'allowed',
            fromStateId: 's-pending',
            toStateId: null,
            eventId: 'ev-cancel',
            diagnosticStatus: 'GAP',
            guards: [],
            reasons: [],
            claims: [],
            codeUnits: [],
            gaps: [{ reason: 'Refund callback timeout not documented', path: 'src/orders/cancel.ts' }],
          },
          {
            id: 't-forb',
            entry: false,
            kind: 'forbidden',
            fromStateId: 's-paid',
            toStateId: null,
            eventId: 'ev-cancel',
            diagnosticStatus: 'FORBIDDEN',
            guards: [],
            reasons: [],
            claims: [],
            codeUnits: [],
            gaps: [],
          },
        ],
        matrix: [
          {
            stateId: 's-pending',
            cells: [
              { eventId: 'ev-pay', result: 'TRANSITION', targets: ['s-paid'], diagnostics: ['DRIFT'] },
              { eventId: 'ev-cancel', result: 'UNHANDLED_GAP', targets: [], diagnostics: ['GAP'] },
            ],
          },
          {
            stateId: 's-paid',
            cells: [
              { eventId: 'ev-pay', result: 'NOT_APPLICABLE', targets: [], diagnostics: [] },
              { eventId: 'ev-cancel', result: 'FORBIDDEN', targets: [], diagnostics: ['FORBIDDEN'] },
            ],
          },
        ],
        verification: {
          violations: [
            {
              invariantId: 'inv-1',
              targetStateId: 's-paid',
              events: ['ev-pay'],
              transitionIds: ['t-pay'],
              shortestCounterexample: [{ fromStateId: 's-pending', toStateId: 's-paid', transitionIds: ['t-pay'] }],
            },
          ],
          deadlocks: [{ stateId: 's-pending', reason: 'No timeout transition' }],
          unreachable: [],
        },
        summary: { VERIFIED: 1, DRIFT: 1, PLAN: 0, GAP: 1, UNHANDLED_GAP: 1, deadlocks: 1, unreachable: 0 },
      },
    ],
    governance: {
      modules: [
        { moduleId: 'orders', decision: { level: 'L2', status: 'agreed' } },
        { moduleId: 'coupons', decision: { level: 'L0', status: 'deferred' } },
      ],
    },
    understanding: {
      projectGoal: { statement: 'Keep checkout reliable under concurrent requests.' },
      orphanTodos: [],
      modules: [
        {
          moduleId: 'orders',
          purpose: 'Orchestrates checkout state transitions.',
          requirements: [],
          implementations: [{ paths: ['src/orders/state.ts'] }],
          orphanTodos: [
            {
              clusterId: 'cl-1',
              moduleId: 'orders',
              moduleName: 'Order Service',
              title: 'Legacy retry branch',
              paths: ['src/orders/retry.ts'],
              unitIds: ['u-retry'],
              hypothesis: { inferredPurpose: 'Retries failed webhooks twice' },
            },
          ],
        },
      ],
      rationale: {
        summary: { pendingCount: 2, conflictCount: 1, inferredCount: 1 },
        project: {
          problem: { status: 'confirmed', statement: 'Prevent double-charging orders', sourceKinds: ['doc'] },
          approach: { status: 'inferred', targetId: 'proj-approach', statement: 'Use explicit state transitions', sourceKinds: ['inference'] },
          design: { status: 'confirmed', statement: 'Isolate payment I/O from rules', sourceKinds: ['owner'] },
          stageSource: 'stages',
          stages: [{ name: 'Checkout', summary: 'Validate and charge', moduleIds: ['orders', 'coupons'] }],
        },
        modules: [
          {
            moduleId: 'orders',
            moduleName: 'Order Service',
            requirement: { status: 'confirmed', statement: 'Enforce valid order transitions', sourceKinds: ['doc'] },
            solution: { status: 'inferred', targetId: 'mod-orders-sol', statement: 'Pure transition table', sourceKinds: ['inference'] },
            design: {
              status: 'conflict',
              targetId: 'mod-orders-des',
              statement: 'Coupon lock must precede payment',
              sourceKinds: ['doc', 'code'],
              conflict: {
                doc: 'Lock coupon before charging',
                code: 'Charges first and redeems coupon after',
                docPaths: ['docs/checkout.md'],
                codePaths: ['src/orders/pay.ts'],
              },
            },
            implementation: {
              unitCount: 2,
              alignedCount: 1,
              residues: [{ name: 'Old checkout helper', paths: ['src/orders/old.ts'] }],
              staleDocs: [{ statement: 'Deprecated flow', reason: 'Replaced in v2', paths: ['docs/old.md'] }],
              designDrift: [{ reason: 'Direct write to coupon table' }],
            },
          },
        ],
      },
    },
  } as unknown as StatechartIR;
}

function makeEnglishWorkpack(): Workpack {
  return {
    name: 'fix-double-submit',
    title: 'Fix duplicate order submission',
    kind: 'fix',
    fixMode: 'escaped',
    track: 'escaped',
    adapter: 'builtin',
    stage: 'verify',
    impactModuleIds: ['orders'],
    origin: { moduleIds: ['orders'], refs: ['sm-order#t-pay'], summary: 'Duplicate charge on retry' },
    gates: { scope: { by: 'Alice', at: '2026-12-09' } },
    gateStatus: { scope: 'confirmed', spec: 'confirmed' },
    docs: { assess: true, spec: true },
    progress: { tasksDone: 2, tasksTotal: 2 },
    tasks: [
      { text: 'Add idempotency key regression test', done: true },
      { text: 'Guard pay transition against duplicate calls', done: true },
    ],
    evidence: {
      red: [{ testId: 'test-dup', triggeredGuards: [] }],
      green: [{ testId: 'test-dup' }],
      redBeforeGreen: true,
      regression: 'passed',
    },
    hygiene: {
      clean: true,
      addedLines: 24,
      deletedLines: 30,
      netLines: -6,
      bareExceptCount: 0,
      trivialWrapperCount: 0,
      warnings: [],
    },
    blindAudit: {
      required: true,
      status: 'passed',
      summary: 'All idempotency paths verified',
      blockingFindings: [],
      scenarios: ['Concurrent duplicate payment callbacks'],
    },
    benchmark: {
      metricName: 'Checkout latency',
      unit: 'ms',
      direction: 'lower',
      baselineValue: 120,
      bestValue: 85,
      latestValue: 85,
      deltaPct: -29.2,
      rounds: 3,
      rollbacks: 1,
    },
  } as unknown as Workpack;
}

describe('English i18n completeness (zero Chinese leakage in en mode)', () => {
  it('switches locale cleanly and keeps all presentation helpers free of Chinese in en mode', async () => {
    setLocale('en');
    try {
    assert.equal(getLocale(), 'en');

    const ir = makeEnglishIR();
    const wp = makeEnglishWorkpack();

    for (const s of Object.values(STATUS_THEMES)) {
      assertNoChinese('STATUS_THEMES.label', s.label);
      assertNoChinese('STATUS_THEMES.shortBadge', s.shortBadge);
      assertNoChinese('STATUS_THEMES.humanExplain', s.humanExplain);
    }
    for (const g of Object.values(GOVERNANCE_HUMAN_MAP)) {
      assertNoChinese('GOVERNANCE_HUMAN_MAP', `${g.title} ${g.tagline} ${g.summary}`);
    }
    for (const v of Object.values(SMELL_HUMAN_TITLES)) assertNoChinese('SMELL_HUMAN_TITLES', v);
    for (const v of Object.values(RELATION_KIND_HUMAN)) assertNoChinese('RELATION_KIND_HUMAN', v);
    for (const v of Object.values(PATTERN_HUMAN_ADVICE)) assertNoChinese('PATTERN_HUMAN_ADVICE', `${v.title} ${v.advice}`);
    assertNoChinese('summarizeMachinePlain', summarizeMachinePlain(ir.stateMachines[0]));
    for (const iss of buildSpotlightIssues(ir.stateMachines[0])) {
      assertNoChinese('buildSpotlightIssues', `${iss.badge} ${iss.title} ${iss.detail}`);
    }

    for (const h of Object.values(HEALTH_THEMES)) {
      assertNoChinese('HEALTH_THEMES', `${h.label} ${h.edgeTag}`);
    }
    for (const l of Object.values(HEALTH_LABEL)) assertNoChinese('HEALTH_LABEL', l);
    assertNoChinese('formatEdgeHealthLabel', formatEdgeHealthLabel('Pay Order', 'drift'));
    assertNoChinese('formatHealthCounts', formatHealthCounts({ drift: 2, pending: 1, plan: 1 }));
    assertNoChinese('formatHealthCounts ok', formatHealthCounts({ drift: 0, pending: 0, plan: 0 }));

    for (const l of Object.values(HARDENING_LABEL)) assertNoChinese('HARDENING_LABEL', l);
    for (const s of Object.values(HARDENING_SCOPE)) assertNoChinese('HARDENING_SCOPE', s);
    for (const s of Object.values(SHELL_RISK_SCOPE)) assertNoChinese('SHELL_RISK_SCOPE', s);
    assertNoChinese('formatGuardCountNote', formatGuardCountNote(3) || '');
    const hInfo = hardeningInfo('clarified', {
      mode: 'active-hardening',
      lastRunPassed: true,
      lastRunAt: '2026-12-09T00:00:00Z',
      coreVerified: true,
      shellStatus: 'unverified',
      activeGuardCount: 2,
    });
    assertNoChinese('hardeningInfo', `${hInfo.label} ${hInfo.scope} ${hInfo.guardNote || ''}`);

    for (const l of Object.values(RATIONALE_STATUS_LABEL)) assertNoChinese('RATIONALE_STATUS_LABEL', l);
    for (const l of Object.values(RATIONALE_SOURCE_LABEL)) assertNoChinese('RATIONALE_SOURCE_LABEL', l);
    assertNoChinese('buildCleanupWorkpackTitle', buildCleanupWorkpackTitle('Order Service', { residues: [{ name: 'old', paths: [] }], staleDocs: [] }));

    const guide = buildPanoramaGuide(ir, null);
    for (const t of guideVisibleTexts(guide)) assertNoChinese('guideVisibleTexts', t);
    const strip = buildModuleRationaleStrip(ir, 'orders');
    for (const t of stripVisibleTexts(strip)) assertNoChinese('stripVisibleTexts', t);

    const briefMod = buildBrief({ ir, workpacks: [wp] }, { kind: 'module', moduleId: 'orders' });
    assert.ok(briefMod);
    for (const t of briefVisibleTexts(briefMod)) assertNoChinese('briefMod', t);
    const briefTr = buildBrief({ ir, workpacks: [wp] }, { kind: 'transition', machineId: 'sm-order', transitionId: 't-pay' });
    assert.ok(briefTr);
    for (const t of briefVisibleTexts(briefTr)) assertNoChinese('briefTr', t);
    const briefSt = buildBrief({ ir, workpacks: [wp] }, { kind: 'state', machineId: 'sm-order', stateId: 's-pending' });
    assert.ok(briefSt);
    for (const t of briefVisibleTexts(briefSt)) assertNoChinese('briefSt', t);
    const briefBnd = buildBrief({ ir, workpacks: [wp] }, { kind: 'boundary', boundaryId: 'b-1' });
    assert.ok(briefBnd);
    for (const t of briefVisibleTexts(briefBnd)) assertNoChinese('briefBnd', t);

    const diff: BlueprintDiff = {
      progress: [{ kind: 'drift-removed', scope: 'transition', ref: 'sm-order#t-pay' }],
      regressions: [{ kind: 'new-gap', scope: 'boundary', ref: 'relation:b-1' }],
      hasRegression: true,
    } as unknown as BlueprintDiff;
    const diffSummary = summarizeBlueprintDiff(diff, ir);
    assert.ok(diffSummary);
    assertNoChinese(
      'summarizeBlueprintDiff',
      [diffSummary.headline, ...diffSummary.progressLines, ...diffSummary.regressionLines].join('\n'),
    );

    for (const l of Object.values(STAGE_LABEL)) assertNoChinese('STAGE_LABEL', l);
    for (const l of Object.values(KIND_LABEL)) assertNoChinese('KIND_LABEL', l);
    for (const l of Object.values(TRACK_LABEL)) assertNoChinese('TRACK_LABEL', l);
    for (const l of Object.values(FIX_MODE_BADGE_LABEL)) assertNoChinese('FIX_MODE_BADGE_LABEL', l);
    for (const l of Object.values(ARCHIVE_RESOLUTION_LABEL)) assertNoChinese('ARCHIVE_RESOLUTION_LABEL', l);
    assertNoChinese('stageStatusText', stageStatusText(wp));
    assertNoChinese('gateActionLabel', gateActionLabel(wp, 'scope'));
    assertNoChinese('evidenceText', evidenceText(wp));
    assertNoChinese('expandScopeCommand', expandScopeCommand(wp));
    for (const st of stageSteps(wp)) assertNoChinese('stageSteps', st.label);

    const pano = await layoutBoundaryPanorama(ir.modules, ir.boundaries, {
      direction: 'RIGHT',
      visibleStatuses: new Set(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']),
      ir,
    });
    assertNoChinese('layoutBoundaryPanorama', JSON.stringify(pano.nodes.map((n) => n.data)) + JSON.stringify(pano.edges.map((e) => e.data)));

    const sc = await layoutStatechartGraph(ir.stateMachines[0], {
      direction: 'DOWN',
      visibleStatuses: new Set(['VERIFIED', 'PLAN', 'DRIFT', 'GAP', 'FORBIDDEN']),
    });
    assertNoChinese('layoutStatechartGraph', JSON.stringify(sc.nodes.map((n) => n.data)) + JSON.stringify(sc.edges.map((e) => e.data)));

    const rf = await layoutRuleFlowGraph(ir, 'coupons', { direction: 'RIGHT' });
    assertNoChinese('layoutRuleFlowGraph', JSON.stringify(rf.nodes.map((n) => n.data)) + JSON.stringify(rf.edges.map((e) => e.data)));

    const adapter = new StaticHtmlAdapter({ ir } as InspectorPayload);
    const staticMsgs = [
      (await adapter.launchSession('ACT-1')).message,
      (await adapter.createWorkpack({ title: 'Test', kind: 'fix' })).message,
      (await adapter.confirmWorkpack('wp', 'scope')).message,
      (await adapter.launchWorkpack('wp')).message,
      (await adapter.launchRationaleAlignment()).message,
      (await adapter.exportOfflineHtml()).message,
    ];
    for (const m of staticMsgs) assertNoChinese('StaticHtmlAdapter', m || '');
    } finally {
      setLocale('zh');
    }
  });

  it('renders all major React views in English without Chinese descriptions', () => {
    setLocale('en');
    try {
    const ir = makeEnglishIR();
    const wp = makeEnglishWorkpack();

    const shellHtml = renderToStaticMarkup(
      <WorkbenchShell
        title="Demo Shop"
        activeTab="blueprint"
        activeWorkpackCount={1}
        runtimeMode="live"
        gitSync={{
          mode: 'diverged',
          branch: 'feat/checkout',
          driftedModules: ['orders'],
          freezeActions: true,
          syncCommand: 'bw sync',
        } as unknown as NonNullable<Parameters<typeof WorkbenchShell>[0]['gitSync']>}
        modules={ir.modules}
        syncingBranch={false}
        currentWorkspace="/repo/demo"
        workspaces={[
          { path: '/repo/demo', name: 'demo', inCurrentGroup: true, groupName: 'Shop Group' },
          { path: '/repo/other', name: 'other', inCurrentGroup: false },
        ]}
        defaultSwitcherOpen
        onSelectTab={() => {}}
        onSyncBranch={() => {}}
        onSelectWorkspace={() => {}}
        notification={
          <BlueprintNotice
            notice={{ text: 'Alignment session ready', command: '/bw clarify' }}
            onDismiss={() => {}}
          />
        }
      >
        <div>content</div>
      </WorkbenchShell>,
    );
    assert.ok(shellHtml.includes('data-lang-switcher'));
    assert.ok(shellHtml.includes('System Blueprint'));
    assert.ok(shellHtml.includes('Evolution Workboard'));
    assertNoChinese('WorkbenchShell', shellHtml);

    const guide = buildPanoramaGuide(ir, null);
    const guideHtml = renderToStaticMarkup(
      <BlueprintGuide
        guide={guide}
        runtimeMode="static"
        workpacks={[wp]}
        onEnterModule={() => {}}
      />,
    );
    assertNoChinese('BlueprintGuide', guideHtml);

    const strip = buildModuleRationaleStrip(ir, 'orders');
    const stripHtml = renderToStaticMarkup(
      <RationaleStrip strip={strip} runtimeMode="static" workpacks={[wp]} />,
    );
    assertNoChinese('RationaleStrip', stripHtml);

    const brief = buildBrief({ ir, workpacks: [wp] }, { kind: 'module', moduleId: 'orders' });
    const briefHtml = renderToStaticMarkup(
      <BriefPanel
        brief={brief}
        runtimeMode="live"
        activeMachine={ir.stateMachines[0]}
        onClose={() => {}}
        onEnterModule={() => {}}
        onHighlightImpact={() => {}}
        onCreateWorkpack={async () => ({})}
        onClarifyOrphan={async () => {}}
      />,
    );
    assertNoChinese('BriefPanel', briefHtml);

    const matrixHtml = renderToStaticMarkup(<CollapsibleMatrix machine={ir.stateMachines[0]} />);
    assertNoChinese('CollapsibleMatrix', matrixHtml);

    const bannerHtml = renderToStaticMarkup(
      <GitSyncBanner
        gitSync={{
          mode: 'dirty',
          branch: 'main',
          driftedModules: ['orders'],
          freezeActions: false,
          syncCommand: 'bw sync',
        } as unknown as NonNullable<Parameters<typeof GitSyncBanner>[0]['gitSync']>}
        modules={ir.modules}
        runtimeMode="live"
        syncing={false}
        onSyncBranch={() => {}}
      />,
    );
    assertNoChinese('GitSyncBanner', bannerHtml);

    const bpHtml = renderToStaticMarkup(
      <BlueprintView
        ir={ir}
        workbench={null}
        workpacks={[wp]}
        runtimeMode="live"
        canOpenFile={false}
        activeModuleId={null}
        impactOrigin={{ kind: 'module', moduleId: 'orders', label: 'Order Service' }}
        submittingClusterId={null}
        submittingQuickstart={false}
        onNotice={() => {}}
        onChangeModule={() => {}}
        onChangeImpact={() => {}}
        onOpenWorkpack={() => {}}
        onCreateWorkpack={async () => ({})}
        onClarifyOrphan={async () => {}}
        onSubmitQuickstartScope={async () => undefined}
        onOpenWorkspaceFile={() => {}}
      />,
    );
    assertNoChinese('BlueprintView', bpHtml);

    const wbHtml = renderToStaticMarkup(
      <WorkboardView
        ir={ir}
        workpacks={[wp]}
        selectedWorkpackName={wp.name}
        gitSync={null}
        recentEvents={[]}
        blueprintDiff={null}
        capabilities={{
          mode: 'live',
          canLaunchConversation: true,
          canOpenWorkspaceFile: true,
          hostKind: 'live-server',
        }}
        initialSddConfigOpen
        initialArchiveOpen
        onSelectWorkpack={() => {}}
        onViewImpactInBlueprint={() => {}}
        onConfirmGate={async () => ({})}
        onLaunchWorkpack={async () => ({ launched: true, shortCommand: '/bw workpack fix-double-submit' })}
        onSyncBranch={async () => {}}
      />,
    );
    assertNoChinese('WorkboardView', wbHtml);
    } finally {
      setLocale('zh');
    }
  });
});
