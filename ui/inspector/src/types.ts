export type DiagnosticStatus = 'VERIFIED' | 'PLAN' | 'DRIFT' | 'GAP' | 'FORBIDDEN';

export type AlignmentStatus =
  | 'ALIGNED'
  | 'DRIFT'
  | 'UNIMPLEMENTED'
  | 'ORPHAN_IMPL'
  | 'CLEANUP_PLANNED';

export type ImplRole = 'entrypoint' | 'domain-core' | 'persistence-io' | 'shared-infra';

export interface UnderstandingActor {
  id: string;
  ref: string;
  name: string;
  kind?: string;
  moduleIds: string[];
  description?: string;
  statement?: string;
}

export interface UnderstandingScenarioStep {
  id: string;
  actorName: string;
  statement: string;
  stateChangeRefs?: string[];
  stateMachineIds?: string[];
  transitionIds?: string[];
}

export interface UnderstandingObject {
  id: string;
  ref: string;
  name: string;
  kind: string;
}

export interface UnderstandingRequirement {
  id: string;
  ref: string;
  moduleId: string;
  kind: 'goal' | 'scenario' | 'rule' | 'plan';
  title: string;
  statement: string;
  steps: Array<string | UnderstandingScenarioStep>;
  guardsAndExceptions: string[];
  stateMachineRefs: string[];
  transitionRefs: string[];
  implementedByUnitIds: string[];
  alignmentStatus: AlignmentStatus;
  evidenceRefs: string[];
}

export interface UnderstandingImplementation {
  id: string;
  moduleId: string;
  name: string;
  role: ImplRole;
  bucket: string;
  paths: string[];
  symbols: string[];
  summary: string;
  callsUnitIds: string[];
  dataRefs: string[];
  stateMachineIds: string[];
  transitionIds: string[];
  fulfillsRequirementIds: string[];
  alignmentStatus: AlignmentStatus;
  reasons: string[];
  orphanClusterId: string | null;
}

export interface UnderstandingCallEdge {
  id: string;
  fromId: string;
  toId: string;
  kind: string;
  label: string;
  alignmentStatus: AlignmentStatus;
}

export interface OrphanDecisionOption {
  decision: 'adopt' | 'refine' | 'cleanup-planned';
  label: string;
  description: string;
  requiresStatement?: boolean;
}

export interface OrphanTodo {
  clusterId: string;
  moduleId: string;
  moduleName: string;
  title: string;
  unitIds: string[];
  paths: string[];
  symbols: string[];
  pinned: boolean;
  questionId: string | null;
  claimRefs: string[];
  hypothesis: {
    inferredPurpose: string;
    evidenceSummary: string;
    confidenceNote: string;
  };
  options: OrphanDecisionOption[];
}

export interface UnderstandingModuleProjection {
  moduleId: string;
  moduleName: string;
  purpose: string;
  boundary: string;
  ready: boolean;
  hasStateMachine: boolean;
  stateMachineIds: string[];
  actors: UnderstandingActor[];
  objects: UnderstandingObject[];
  requirements: UnderstandingRequirement[];
  implementations: UnderstandingImplementation[];
  callEdges: UnderstandingCallEdge[];
  orphanTodos: OrphanTodo[];
  summary: {
    requirementCount: number;
    implementationCount: number;
    alignedCount: number;
    driftCount: number;
    unimplementedCount: number;
    orphanCount: number;
    cleanupPlannedCount: number;
  };
}

export interface IrUnderstanding {
  version: string;
  defaultEntryView: boolean;
  projectGoal: {
    statement: string;
    reason: string | null;
    confirmed: boolean;
  };
  actors: UnderstandingActor[];
  modules: UnderstandingModuleProjection[];
  orphanTodos: OrphanTodo[];
  summary: {
    totalRequirements: number;
    totalImplementations: number;
    orphanUnitCount: number;
    orphanTodoCount: number;
    alignedRequirementCount: number;
    unimplementedRequirementCount: number;
  };
}

export type GitSyncMode =
  | 'clean'
  | 'switched-clean'
  | 'dirty'
  | 'diverged'
  | 'protected-violation';

export interface GitSyncState {
  mode: GitSyncMode;
  branch: string;
  previousBranch?: string | null;
  branchSwitched: boolean;
  detached: boolean;
  headCommit: string | null;
  shortCommit: string | null;
  slot: string;
  storageMode: string;
  currentSlotSynced: boolean;
  baselineBranch?: string | null;
  baselineCommit?: string | null;
  committedDiffPaths: string[];
  driftedPaths: string[];
  driftedModules: string[];
  protectedZoneViolations: string[];
  freezeActions: boolean;
  message: string;
  syncCommand: string;
  checkedAt?: string;
}

export type ActionIntentKind =
  | 'scope-quickstart'
  | 'clarify-understanding'
  | 'approve-and-harden'
  | 'implement-solutions';

export interface ActionIntent {
  contractVersion: string;
  intentId: string;
  kind: ActionIntentKind;
  title: string;
  status: 'pending' | 'running' | 'completed' | 'blocked';
  createdAt: string;
  updatedAt: string;
  gitBaseline: {
    branch: string;
    slot: string;
    headCommit: string | null;
    shortCommit: string | null;
  };
  modelBinding: {
    modelId: string;
    contractVersion: string;
    revision: number;
    digest: string;
  } | null;
  targetModules: string[];
  allowedPaths: string[];
  protectedPaths: string[];
  payload: Record<string, unknown>;
  applyCommand: string;
  lastResult?: Record<string, unknown> | null;
}

export interface LiveRunEvent {
  seq: number;
  eventId: string;
  timestamp: string;
  type: string;
  intentId?: string | null;
  branch?: string;
  headCommit?: string | null;
  moduleIds?: string[];
  paths?: string[];
  step?: string;
  summary?: string;
  details?: Record<string, unknown>;
}

export interface BlueprintDiff {
  beforeModel: { modelId: string; revision: number };
  afterModel: { modelId: string; revision: number };
  summaryDelta: Record<string, number>;
  improvedCount: number;
  regressedCount: number;
  orphanClarifiedCount?: number;
  orphanTodoDelta?: number;
  transitions: Array<{
    stateMachineId: string;
    transitionId: string;
    before: string | null;
    after: string | null;
    direction: string;
  }>;
  orphanClarifications?: Array<{
    moduleId: string;
    unitId: string;
    before: string;
    after: string;
    direction: string;
  }>;
}

export interface BlueprintConfig {
  contractVersion: string;
  id: string;
  title: string;
  audience: string;
  readerGoals: string[];
  defaultFilter?: 'all' | 'risk' | 'compare';
  groups?: Array<{ label: string; moduleIds: string[] }>;
}

export interface IrModule {
  id: string;
  ref: string;
  name: string;
  purpose: string;
  boundary: string;
  status: string;
  ready: boolean;
  stateMachineIds: string[];
  ownership: {
    owned: Array<{ id: string; paths: string[]; symbols?: string[] }>;
    entangledDrift: Array<{ id: string; paths: string[]; reason: string; moduleIds: string[] }>;
    sharedInfraReverse: Array<{ moduleId: string; path: string }>;
  };
  smells: Array<{
    id: string;
    ref: string;
    kind: string;
    description: string;
    locations: Array<{ path: string; symbol: string }>;
    heavyDependencies: string[];
  }>;
  risk: {
    DRIFT: number;
    GAP: number;
    UNHANDLED_GAP: number;
    counterexamples: number;
    deadlocks: number;
    unreachable: number;
    smells: number;
  };
}

export interface IrBoundary {
  id: string;
  kind: 'relation' | 'entangled-drift' | 'shared-infra-reverse';
  relationKind: string;
  moduleIds: string[];
  fromModuleIds: string[];
  toModuleIds: string[];
  fromRef: string;
  toRef: string;
  fromName: string;
  toName: string;
  diagnosticStatus: DiagnosticStatus;
  reasons: string[];
  aligned: boolean;
  roles: Array<{ moduleId: string; role: string }>;
  claims: Array<{ ref: string; statement: string; kind: string; review: string }>;
  evidenceRefs: string[];
  paths?: string[];
}

export interface IrState {
  id: string;
  name: string;
  kind: 'initial' | 'normal' | 'compound' | 'terminal';
  parentStateId: string | null;
  regionId: string | null;
  claimRefs: string[];
}

export interface IrTransition {
  id: string;
  fromStateId: string;
  toStateId: string | null;
  target: string | null;
  eventId: string | null;
  kind: 'allowed' | 'forbidden';
  diagnosticStatus: DiagnosticStatus | null;
  reasons: string[];
  entry: boolean;
  inheritedScope: string[];
  guardRefs: string[];
  guards: Array<{ ref: string; text: string }>;
  claims: Array<{ ref: string; statement: string; kind: string; review: string }>;
  evidenceRefs: string[];
  conformance?: { status: string; reason: string; claimRefs?: string[] } | null;
  codeUnits: Array<{ id: string; bucket: string; paths: string[] }>;
  gaps: Array<{ path: string; status: string; reason: string }>;
  questions: string[];
}

export interface IrMatrixCell {
  eventId: string;
  result: 'TRANSITION' | 'FORBIDDEN' | 'NOT_APPLICABLE' | 'UNHANDLED_GAP';
  transitionIds: string[];
  targets: string[];
  guardRefs: string[];
  diagnostics: Array<DiagnosticStatus | null>;
  inheritedFrom: string | null;
  reason?: string;
}

export interface IrViolation {
  invariantId: string;
  kind: string;
  targetStateId: string;
  missingGuardRefs: string[];
  claimRefs: string[];
  shortestCounterexample: Array<{
    transitionIds: string[];
    eventId: string | null;
    fromStateId: string;
    toStateId: string;
    diagnostics: Array<DiagnosticStatus | null>;
  }>;
  transitionIds: string[];
  events: string[];
}

export interface IrStateMachine {
  id: string;
  ref: string;
  name: string;
  kind: 'entity-lifecycle' | 'coordination-protocol';
  moduleIds: string[];
  subjectRef: string | null;
  states: IrState[];
  regions: Array<{ id: string; parentStateId: string; name: string }>;
  events: Array<{ id: string; name: string }>;
  transitions: IrTransition[];
  invariants: Array<{
    id: string;
    kind: string;
    targetStateId: string;
    requiredGuardRefs: string[];
    claimRefs: string[];
  }>;
  matrix: Array<{ stateId: string; cells: IrMatrixCell[] }>;
  verification: {
    explored: number;
    reachable: string[];
    unreachable: string[];
    deadlocks: Array<{ stateId: string; reason: string }>;
    violations: IrViolation[];
    complete: boolean;
    limits: string[];
    statement: string;
  };
  summary: {
    VERIFIED: number;
    PLAN: number;
    DRIFT: number;
    GAP: number;
    FORBIDDEN: number;
    UNHANDLED_GAP: number;
    deadlocks: number;
    unreachable: number;
    counterexamples: number;
    nondeterminism: number;
  };
  structurallyClean: boolean;
}

export interface GovItem {
  id: string;
  source: { kind: string; ref: string; smellKind: string | null };
  problem: string;
  pattern: string;
  patternName: string;
  pavedRoad: string;
  evidenceRefs: string[];
  codeLocations: Array<{ path: string; symbol: string }>;
  targetScope: { moduleIds: string[]; paths: string[] };
  ratchetPolicy: { metric: string; baseline: number; rule: string; scopePaths: string[]; exemption: string };
  levels: Record<
    'L0' | 'L1' | 'L2' | 'L3',
    {
      label: string;
      action: string;
      gates: string[];
      sprout?: { rule: string; forbidInlineInto: string[]; pattern: string };
    }
  >;
}

export interface GovModule {
  moduleId: string;
  itemIds: string[];
  bindingDigest: string;
  recommendedLevel: 'L0' | 'L1' | 'L2' | 'L3';
  decision: {
    status: 'draft' | 'approved' | 'deferred' | 'needs-review';
    level: 'L0' | 'L1' | 'L2' | 'L3' | null;
    previousLevel?: string;
    owner: string | null;
    reason: string;
    approvedDigest: string | null;
  };
  handoff?: {
    level: 'L0' | 'L1' | 'L2' | 'L3';
    status?: string;
    gates: string[];
    reason?: string;
    sprout?: { rule: string; forbidInlineInto: string[] };
    seamExtraction?: Array<{ itemId: string; pattern: string; paths: string[] }>;
    matrixTests?: Array<{ stateMachineId: string; events: string[]; cells: number; invariants: string[] }>;
  } | null;
}

export interface IrSharedObject {
  ref: string;
  id: string;
  name: string;
  moduleIds: string[];
}

export interface IrGlobalOwnership {
  owned: Array<{ id: string; moduleId: string; name?: string; paths: string[]; symbols?: string[] }>;
  sharedInfra: Array<{
    id: string;
    name: string;
    paths: string[];
    reverseDependencies?: Array<{ moduleId: string; path: string }>;
  }>;
  entangledDrift: Array<{ id: string; moduleIds: string[]; paths: string[]; reason: string }>;
}

export interface StatechartIR {
  irVersion: string;
  contractVersion: string;
  model: { modelId: string; contractVersion: string; revision: number; digest: string };
  project: { id: string; name: string };
  scope: string;
  synthetic: boolean;
  readyModuleIds: string[];
  modules: IrModule[];
  boundaries: IrBoundary[];
  sharedObjects?: IrSharedObject[];
  ownership?: IrGlobalOwnership;
  understanding?: IrUnderstanding;
  stateMachines: IrStateMachine[];
  governance: {
    items: GovItem[];
    modules: GovModule[];
  };
  limitations: string[];
}

export interface InspectorPayload {
  ir: StatechartIR;
  config: BlueprintConfig;
}

export interface SpotlightIssue {
  id: string;
  severity: 'drift' | 'gap' | 'warning';
  badge: string;
  title: string;
  detail: string;
  nodeIds: string[];
  edgeIds: string[];
  focusTransitionId?: string;
}
