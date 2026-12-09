import React, { useState } from 'react';
import type { IrStateMachine } from '../types';
import { splitDisplayTitle } from '../i18n/humanize';
import { healthOfDiagnostic, HEALTH_LABEL } from '../presentation/health';
import { useI18n } from '../i18n/locale';

interface CollapsibleMatrixProps {
  machine: IrStateMachine;
}

export function CollapsibleMatrix({ machine }: CollapsibleMatrixProps) {
  const { tx: t } = useI18n();
  const [open, setOpen] = useState(false);
  const stateMap = new Map(machine.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
  const unhandledCount = machine.summary.UNHANDLED_GAP;

  return (
    <section className="bw-matrix-accordion" id="matrix-card">
      <button
        type="button"
        className="bw-accordion-trigger"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="bw-accordion-title">
          <span className="bw-chevron">{open ? '▾' : '▸'}</span>
          {t(
            `完整核对表（${machine.matrix.length} 个状态 × ${machine.events.length} 种动作）`,
            `Completeness Matrix (${machine.matrix.length} states × ${machine.events.length} actions)`,
          )}
          {unhandledCount > 0 && (
            <span className="bw-unhandled-badge">{t(`${unhandledCount} 处待确认`, `${unhandledCount} pending`)}</span>
          )}
        </span>
        <span className="bw-accordion-hint">{open ? t('收起', 'Collapse') : t('展开', 'Expand')}</span>
      </button>

      <div className="bw-accordion-body" hidden={!open} id="matrix-stage">
        <div className="table-scroll">
          <table className="matrix-table">
            <thead>
              <tr>
                <th>{t('当前状态 \\ 触发动作', 'State \\ Action')}</th>
                {machine.events.map((ev) => (
                  <th key={ev.id}>
                    <div>{ev.name}</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {machine.matrix.map((row) => (
                <tr key={row.stateId}>
                  <td>
                    <strong>{stateMap.get(row.stateId) || t('状态', 'State')}</strong>
                  </td>
                  {row.cells.map((cell) => {
                    const inhParent = cell.inheritedFrom ? stateMap.get(cell.inheritedFrom) : null;
                    const inh = inhParent
                      ? t(`（沿用「${inhParent}」规则）`, `(inherits from "${inhParent}")`)
                      : '';
                    if (cell.result === 'TRANSITION') {
                      const diag = cell.diagnostics.find(Boolean) || 'PLAN';
                      const health = healthOfDiagnostic(diag);
                      const targets = cell.targets
                        .map((tgt) => (tgt === 'GAP' ? t('待查明去向', 'Unknown outcome') : stateMap.get(tgt) || t('后续状态', 'Next state')))
                        .join(' / ');
                      return (
                        <td key={cell.eventId} className={`cell-${diag}`}>
                          <span className={`bw-cell-dot dot-${diag}`} />
                          <span>
                            → {targets}
                            {health !== 'ok' ? t(`（${HEALTH_LABEL[health]}）`, ` (${HEALTH_LABEL[health]})`) : ''}
                          </span>
                          {inh && <div className="bw-cell-sub">{inh}</div>}
                        </td>
                      );
                    }
                    if (cell.result === 'FORBIDDEN') {
                      return (
                        <td key={cell.eventId} className="cell-forbidden">
                          {t('拦截拒绝', 'Forbidden')}
                          {inh && <div className="bw-cell-sub">{inh}</div>}
                        </td>
                      );
                    }
                    if (cell.result === 'NOT_APPLICABLE') {
                      return (
                        <td key={cell.eventId} className="cell-na" title={cell.reason || t('该阶段不会发生此动作', 'Action not applicable in this state')}>
                          —
                        </td>
                      );
                    }
                    return (
                      <td key={cell.eventId} className="cell-unhandled">
                        <strong>{t('待确认', 'Pending')}</strong>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
