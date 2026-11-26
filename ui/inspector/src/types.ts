export type DiagnosticStatus = 'VERIFIED' | 'PLAN' | 'DRIFT' | 'GAP' | 'FORBIDDEN';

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
