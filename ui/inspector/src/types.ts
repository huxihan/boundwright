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

export type RationaleStatus = 'confirmed' | 'inferred' | 'conflict' | 'pending' | 'missing';

export type RationaleSourceKind = 'doc' | 'comment' | 'code' | 'owner' | 'inference';

export interface RationaleConflict {
  doc: string;
  code: string;
  docPaths: string[];
  codePaths: string[];
}

export interface RationaleConfirmation {
  actor: string;
  date: string;
}

export interface RationaleLayer {
  targetId: string | null;
  statement: string;
  status: RationaleStatus;
  sourceKinds: RationaleSourceKind[];
  basis: string;
  paths: string[];
  confirmation: RationaleConfirmation | null;
  conflict: RationaleConflict | null;
  missingReason: string | null;
}

export interface RationaleStage {
  name: string;
  summary: string;
  moduleIds: string[];
}

export interface RationaleStaleDoc {
  targetId: string | null;
  statement: string;
  paths: string[];
  reason: string;
}

export interface RationaleResidue {
  unitId: string;
  name: string;
  paths: string[];
}

export interface RationaleDesignDrift {
  kind: string;
  id: string;
  reason: string;
}

export interface ModuleRationaleProjection {
  moduleId: string;
  moduleName: string;
  requirement: RationaleLayer;
  solution: RationaleLayer;
  design: RationaleLayer;
  implementation: {
    unitCount: number;
    alignedCount: number;
    residues: RationaleResidue[];
    staleDocs: RationaleStaleDoc[];
    designDrift: RationaleDesignDrift[];
  };
}

export interface IrRationaleProjection {
  project: {
    problem: RationaleLayer;
    approach: RationaleLayer;
    design: RationaleLayer;
    stages: RationaleStage[];
    stageSource: 'stages' | 'groups' | 'handoff' | 'none';
    staleDocs: RationaleStaleDoc[];
  };
  modules: ModuleRationaleProjection[];
  summary: {
    pendingCount: number;
    inferredCount: number;
    conflictCount: number;
    confirmedCount: number;
    missingCount: number;
    staleDocCount: number;
    residueCount: number;
    driftCount: number;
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
  rationale?: IrRationaleProjection;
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

/** 与后端 `intent_store` 完整意图单状态集一致。 */
export type ActionIntentStatus = 'pending' | 'running' | 'completed' | 'blocked-baseline' | 'failed';

export interface ActionIntent {
  contractVersion: string;
  intentId: string;
  kind: ActionIntentKind;
  title: string;
  status: ActionIntentStatus;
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

/**
 * 与后端 `expression_check.blueprint_diff` 输出逐字段一致的跨快照演进对比契约。
 * 样例：`tests/fixtures/blueprint-diff.sample.json`（由 Python 测试从真实产出生成）。
 */
export type BlueprintDiffScope =
  | 'transition'
  | 'matrix'
  | 'deadlock'
  | 'unreachable'
  | 'counterexample'
  | 'boundary'
  | 'governance'
  | 'understanding';

export interface BlueprintDiffItem {
  kind: string;
  scope: BlueprintDiffScope | string;
  ref: string;
  before: string | null;
  after: string | null;
  detail: string;
}

export interface BlueprintDiffModelRef {
  modelId: string;
  contractVersion?: string;
  revision: number;
  digest?: string;
}

export interface BlueprintDiff {
  diffVersion: string;
  previousModel: BlueprintDiffModelRef;
  currentModel: BlueprintDiffModelRef;
  hasRegression: boolean;
  progress: BlueprintDiffItem[];
  regressions: BlueprintDiffItem[];
  summary: {
    progressCount: number;
    regressionCount: number;
    hasRegression: boolean;
  };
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
  externalBoundaries?: IrExternalBoundary[];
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

export type ShellVerificationStatus =
  | 'verified'
  | 'not-required'
  | 'unverified'
  | 'blocked-by-env'
  | 'stale';

export interface ModuleHardeningSummary {
  mode: string;
  lastRunPassed: boolean | null;
  lastRunAt: string | null;
  coreVerified?: boolean;
  shellStatus?: ShellVerificationStatus;
  activeGuardCount?: number;
}

export type WorkpackKind = 'feature' | 'fix' | 'harden' | 'tune' | 'refactor';
export type WorkpackFixMode = 'standard' | 'escaped' | 'post-hoc';
export type WorkpackTrack = 'standard' | 'escaped' | 'cohesive' | 'solidify';
export type WorkpackStage = 'assess' | 'spec' | 'build' | 'verify' | 'done';
export type WorkpackGateStatus = 'pending' | 'confirmed' | 'stale';
export type WorkpackResolution = 'completed' | 'superseded' | 'cancelled';

export interface WorkpackBenchmark {
  metricName: string;
  unit?: string;
  direction?: 'higher' | 'lower';
  baselineValue: number;
  bestValue: number;
  latestValue: number;
  deltaPct: number;
  rounds: number;
  rollbacks: number;
}

export interface WorkpackHygiene {
  addedLines: number;
  deletedLines: number;
  netLines: number;
  bareExceptCount: number;
  trivialWrapperCount: number;
  deepNestingCount?: number;
  clean: boolean;
  warnings?: string[];
}

export interface WorkpackBlindAudit {
  required: boolean;
  status: 'pending' | 'passed' | 'blocked' | 'stale';
  verdict?: 'passed' | 'blocked' | null;
  digestCurrent?: boolean;
  sourceDigest?: string | null;
  scenarios: string[];
  blockingFindings: string[];
  summary?: string | null;
  auditor?: string | null;
  auditedAt?: string | null;
}

export interface SddRoleModels {
  architect?: string;
  executor?: string;
  auditor?: string;
}

export interface SddConfig {
  contractVersion: string;
  adapter: 'openspec' | 'builtin';
  configured: boolean;
  source?: string;
  builtinRoot: string;
  autoSyncOpenspec: boolean;
  openspecAvailable: boolean;
  openspecRoot: boolean;
  openspecConfigPath?: string | null;
  openspecGuidanceSynced: boolean;
  roleModels?: SddRoleModels;
  recommendation?: string | Record<string, unknown> | null;
}

export interface WorkpackGate {
  confirmedAt: string;
  by: string;
  digest: string;
}

export interface WorkpackTriggeredGuard {
  guardId: string;
  moduleId?: string;
  scenario: string;
  reason: string;
  watchedPaths?: string[];
}

export interface WorkpackReceipt {
  testId: string;
  at: string;
  exitCode: number;
  triggeredGuards?: WorkpackTriggeredGuard[];
}

export interface WorkpackOrigin {
  moduleIds: string[];
  refs: string[];
  summary: string;
}

export interface WorkpackAttachment {
  name: string;
  path: string;
  mimeType: string;
  bytes: number;
  dataUrl?: string | null;
}

export interface WorkpackAttachmentInput {
  name: string;
  mimeType: string;
  dataBase64?: string;
  dataUrl?: string;
}

export interface WorkpackRelations {
  blockedBy: string[];
  supersedes: string[];
  supersededBy: string | null;
}

export interface WorkpackConfirmedRationale {
  moduleId: string;
  moduleName: string;
  requirement?: string;
  solution?: string;
  design?: string;
}

/** 工作包统一契约（contractVersion 1.0），前后端共享。 */
export interface Workpack {
  contractVersion: string;
  name: string;
  title: string;
  kind: WorkpackKind;
  fixMode?: WorkpackFixMode | null;
  track?: WorkpackTrack;
  escalatedToSpec?: boolean;
  escalationReason?: string | null;
  forbidPublicEntries?: string[];
  adapter: 'openspec' | 'builtin';
  location: string;
  origin: WorkpackOrigin;
  painPoint?: string;
  attachments?: WorkpackAttachment[];
  relations?: WorkpackRelations;
  resolution?: WorkpackResolution | null;
  archiveReason?: string | null;
  stage: WorkpackStage;
  gates: { scope: WorkpackGate | null; spec: WorkpackGate | null };
  gateStatus?: { scope: WorkpackGateStatus; spec: WorkpackGateStatus };
  docs?: { assess: boolean; spec: boolean; tasks: boolean };
  progress: { tasksDone: number; tasksTotal: number };
  tasks?: Array<{ text: string; done: boolean }>;
  evidence: {
    red: WorkpackReceipt[];
    green: WorkpackReceipt[];
    redBeforeGreen?: boolean;
    regression: 'passed' | 'failed' | 'none';
    failingTestIds?: string[];
    triggeredGuards?: WorkpackTriggeredGuard[];
    benchmark?: WorkpackBenchmark | null;
  };
  benchmark?: WorkpackBenchmark | null;
  hygiene?: WorkpackHygiene | null;
  requiresBlindAudit?: boolean;
  blindAudit?: WorkpackBlindAudit | null;
  impactModuleIds: string[];
  confirmedRationale?: WorkpackConfirmedRationale[];
  assessSummary?: string;
  assessText?: string;
  specSummary: string;
  specText?: string;
  blockers?: string[];
  nextStep?: string;
  boundary?: { baselineChanged: boolean; interceptCount: number; active?: boolean };
  /** 内部执行边界编号：仅用于关联施工事件，界面不展示。 */
  executionRef: string | null;
  resultDiff: BlueprintDiff | null;
  archived?: boolean;
  createdAt?: string;
  updatedAt: string;
}

export interface WorkpackAdapterInfo {
  selected: 'openspec' | 'builtin';
  configured?: boolean;
  openspecAvailable: boolean;
  openspecRoot?: boolean;
  source?: string;
  builtinRoot?: string;
  autoSyncOpenspec?: boolean;
  openspecGuidanceSynced?: boolean;
  roleModels?: SddRoleModels;
}

export interface PeerRef {
  repo: string;
  moduleId: string;
  contractId?: string | null;
}

export interface IrExternalBoundary {
  id: string;
  direction: 'publishes' | 'consumes';
  localModuleId: string;
  contractId?: string | null;
  kind: string;
  title: string;
  peerRef: PeerRef | null;
  status: string;
  paths?: string[];
  targetWorkspacePath?: string | null;
}

export interface PublishedPeerContract {
  contractId: string;
  moduleId: string;
  kind: string;
  title: string;
  paths?: string[];
  summary?: string;
}

export interface FederationPeerLink {
  linkId: string;
  localModuleId: string;
  direction: 'consumes';
  title: string;
  peerRef: PeerRef;
  status: 'RESOLVED' | 'RESOLVED_MISSING_TARGET' | 'UNRESOLVED_PEER' | string;
  targetWorkspacePath?: string | null;
  targetBranch?: string | null;
  targetContract?: PublishedPeerContract | null;
  via?: string | null;
}

export interface ConsumedByPeerItem {
  linkId: string;
  repo: string;
  workspacePath: string;
  callerModuleId: string;
  targetModuleId?: string | null;
  contractId?: string | null;
  title?: string;
}

export interface WorkbenchFederationView {
  contractVersion: string;
  repo: string;
  group?: {
    groupId: string;
    name: string;
    source: string;
    memberCount: number;
  } | null;
  publishedContracts: PublishedPeerContract[];
  peerLinks: FederationPeerLink[];
  consumedByPeers: ConsumedByPeerItem[];
}

export interface GroupOverviewRepo {
  id: string;
  name: string;
  relPath: string;
  path: string;
  branch?: string | null;
  hasBlueprint: boolean;
  blueprintRevision?: number | null;
  moduleCount: number;
  readyModuleCount: number;
  driftCount: number;
  pendingCount: number;
  summary: string;
}

export interface WorkbenchGroupOverview {
  groupId: string;
  groupName: string;
  rootDir: string;
  totalRepos: number;
  mappedRepos: number;
  unmappedRepos: number;
  repos: GroupOverviewRepo[];
}

export interface WorkbenchPayload {
  hardening?: Record<string, ModuleHardeningSummary>;
  workpacks?: Workpack[];
  sddConfig?: SddConfig | null;
  federation?: WorkbenchFederationView | null;
  groupOverview?: WorkbenchGroupOverview | null;
}

export interface InspectorPayload {
  ir: StatechartIR;
  config: BlueprintConfig;
  workbench?: WorkbenchPayload;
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
