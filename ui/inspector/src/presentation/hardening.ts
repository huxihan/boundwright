/**
 * 固化度表达层：由模块就绪状态、治理决策与硬化运行回执推导面向人的三档固化度。
 *
 * | 固化度 | 判定 |
 * | --- | --- |
 * | 黑盒保护 | 模块未就绪，或治理决策为暂不改动（L0 / deferred），或硬化清单标为黑盒保护区 |
 * | 测试已固化 | 硬化清单中该模块处于主动硬化且最近一次实跑回执通过 |
 * | 规则已理清 | 其余已就绪模块 |
 *
 * 内部挡位代号不出现在任何输出文案中。
 */
import type { GovModule, IrModule, ModuleHardeningSummary, StatechartIR, WorkbenchPayload } from '../types';

export type HardeningLevel = 'blackbox' | 'clarified' | 'locked';

export interface HardeningInfo {
  level: HardeningLevel;
  label: string;
  /** 允许改动范围的一句话概括。 */
  scope: string;
}

export const HARDENING_LABEL: Record<HardeningLevel, string> = {
  blackbox: '黑盒保护',
  clarified: '规则已理清',
  locked: '测试已固化',
};

export const HARDENING_SCOPE: Record<HardeningLevel, string> = {
  blackbox: '暂不改动，作为保护边界防止被误伤',
  clarified: '可在本模块范围内改动，建议先补测试锁定规则',
  locked: '改动须让已固化的测试保持通过，越界写入会被拦截',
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
  if (mode === 'active-hardening' && hardening?.lastRunPassed === true) return 'locked';
  return 'clarified';
}

export function hardeningInfo(level: HardeningLevel): HardeningInfo {
  return { level, label: HARDENING_LABEL[level], scope: HARDENING_SCOPE[level] };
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
  return hardeningInfo(deriveHardening(mod, gov, summary));
}
