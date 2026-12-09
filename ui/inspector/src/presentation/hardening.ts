/**
 * 固化度表达层：由模块就绪状态、治理决策与硬化运行回执推导面向人的三档固化度。
 *
 * | 固化度 | 判定 |
 * | --- | --- |
 * | 黑盒保护 | 模块未就绪，或治理决策为暂不改动（L0 / deferred），或硬化清单标为黑盒保护区 |
 * | 测试已固化 | 硬化清单中该模块处于主动硬化，且纯核单测与必测跨模块边界/壳层验证均实跑有效 |
 * | 规则已理清 | 其余已就绪模块（含纯核单测已过但跨模块/壳层未实跑或受环境阻断的模块） |
 *
 * 内部挡位代号不出现在任何输出文案中。
 */
import type {
  GovModule,
  IrModule,
  ModuleHardeningSummary,
  ShellVerificationStatus,
  StatechartIR,
  WorkbenchPayload,
} from '../types';
import { isEn, tx } from '../i18n/locale';

export type HardeningLevel = 'blackbox' | 'clarified' | 'locked';

export interface HardeningInfo {
  level: HardeningLevel;
  label: string;
  /** 允许改动范围或分层验证现状的一句话概括。 */
  scope: string;
  /** 已沉淀的代码级回归防线计数说明（缺省时不展示）。 */
  guardNote?: string;
  /** 生效的代码级回归防线数量。 */
  activeGuardCount?: number;
}

export const HARDENING_LABEL: Record<HardeningLevel, string> = {
  get blackbox() { return tx('黑盒保护', 'Black-Box Protected'); },
  get clarified() { return tx('规则已理清', 'Rules Clarified'); },
  get locked() { return tx('测试已固化', 'Locked by Tests'); },
};

export const HARDENING_SCOPE: Record<HardeningLevel, string> = {
  get blackbox() { return tx('暂不改动，作为保护边界防止被误伤', 'Protected as a read-only boundary to prevent accidental edits.'); },
  get clarified() { return tx('可在本模块范围内改动，建议先补测试锁定规则', 'Editable within this module; adding tests first is recommended to lock rules.'); },
  get locked() { return tx('改动须让已固化的测试保持通过，越界写入会被拦截', 'Changes must keep locked tests passing; out-of-bounds writes are blocked.'); },
};

export const SHELL_RISK_SCOPE: Record<Exclude<ShellVerificationStatus, 'verified' | 'not-required'>, string> = {
  get unverified() { return tx('核心逻辑单测已通过，但跨模块契约或外部环境验证尚未实跑，真实联调仍需留意边界', 'Core logic unit tests pass, but cross-module contract or external shell checks have not run yet — watch boundaries during live integration.'); },
  get 'blocked-by-env'() { return tx('核心逻辑单测已通过，但跨模块契约或外部环境验证因缺少外部依赖暂未实跑，真实联调仍需留意边界', 'Core logic unit tests pass, but cross-module contract or external shell checks are blocked by missing external dependencies — watch boundaries during live integration.'); },
  get stale() { return tx('核心逻辑单测已通过，但跨模块契约或外部环境验证尚未随最新改动重跑，真实联调仍需留意边界', 'Core logic unit tests pass, but cross-module contract or external shell checks are stale and need re-running after recent edits.'); },
};

const BLACKBOX_MODES = new Set([
  'blackbox',
  'black-box',
  'blackbox-protected',
  'black-box-protected-zone',
  'protected',
  'l0-blackbox',
]);

export function deriveHardening(
  mod: Pick<IrModule, 'ready'>,
  gov: Pick<GovModule, 'decision'> | null | undefined,
  hardening: ModuleHardeningSummary | null | undefined,
): HardeningLevel {
  if (!mod.ready) return 'blackbox';
  const decision = gov?.decision;
  if (decision && (decision.level === 'L0' || decision.status === 'deferred')) return 'blackbox';
  const mode = (hardening?.mode || '').toLowerCase();
  if (mode && BLACKBOX_MODES.has(mode)) return 'blackbox';
  if (mode === 'active-hardening') {
    const hasLayered = hardening?.coreVerified !== undefined || hardening?.shellStatus !== undefined;
    if (hasLayered) {
      const shellOk =
        hardening?.shellStatus === undefined
          ? hardening?.lastRunPassed === true
          : hardening.shellStatus === 'verified' || hardening.shellStatus === 'not-required';
      if (hardening?.coreVerified === true && shellOk && hardening?.lastRunPassed !== false) {
        return 'locked';
      }
      return 'clarified';
    }
    if (hardening?.lastRunPassed === true) return 'locked';
  }
  return 'clarified';
}

export function formatGuardCountNote(count: number | null | undefined): string | undefined {
  if (!count || count <= 0) return undefined;
  return isEn()
    ? `${count} regression ${count === 1 ? 'guard' : 'guards'} active — automatically re-checked when linked files change.`
    : `已沉淀 ${count} 条历史回归防线，改动关联文件时自动复查`;
}

export function hardeningInfo(
  level: HardeningLevel,
  summary?: ModuleHardeningSummary | null,
): HardeningInfo {
  let scope = HARDENING_SCOPE[level];
  if (level === 'clarified' && summary?.coreVerified === true) {
    const st = summary.shellStatus;
    if (st === 'unverified' || st === 'blocked-by-env' || st === 'stale') {
      scope = SHELL_RISK_SCOPE[st];
    }
  }
  const count = summary?.activeGuardCount && summary.activeGuardCount > 0 ? summary.activeGuardCount : undefined;
  const guardNote = formatGuardCountNote(count);
  return {
    level,
    label: HARDENING_LABEL[level],
    scope,
    ...(guardNote ? { guardNote, activeGuardCount: count } : {}),
  };
}

/** 读取整张 IR 的模块固化度；`workbench.hardening` 缺失时退化为不出现「测试已固化」。 */
export function moduleHardening(
  ir: StatechartIR,
  moduleId: string,
  workbench?: WorkbenchPayload | null,
): HardeningInfo {
  const mod = ir.modules.find((m) => m.id === moduleId);
  if (!mod) return hardeningInfo('blackbox');
  const gov = ir.governance.modules.find((g) => g.moduleId === moduleId);
  const summary = workbench?.hardening ? workbench.hardening[moduleId] : undefined;
  return hardeningInfo(deriveHardening(mod, gov, summary), summary);
}
