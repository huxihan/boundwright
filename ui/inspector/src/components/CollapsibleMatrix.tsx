import React, { useState } from 'react';
import type { IrStateMachine } from '../types';
import { splitDisplayTitle, STATUS_THEMES } from '../i18n/humanize';

interface CollapsibleMatrixProps {
  machine: IrStateMachine;
  engineerMode: boolean;
}

export function CollapsibleMatrix({ machine, engineerMode }: CollapsibleMatrixProps) {
  const [open, setOpen] = useState(false);
  const stateMap = new Map(machine.states.map((s) => [s.id, splitDisplayTitle(s.name).primary]));
  const unhandledCount = machine.summary.UNHANDLED_GAP;

  return (
    <section className="aek-matrix-accordion" id="matrix-card">
      <button
        type="button"
        className="aek-accordion-trigger"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="aek-accordion-title">
          <span className="aek-chevron">{open ? '▾' : '▸'}</span>
          完整状态 × 触发动作核对表（{machine.matrix.length} 个状态 × {machine.events.length} 种动作）
          {unhandledCount > 0 && (
            <span className="aek-unhandled-badge">{unhandledCount} 处边界未定义</span>
          )}
        </span>
        <span className="aek-accordion-hint">{open ? '收起表格' : '按需展开逐格核查'}</span>
      </button>

      <div className="aek-accordion-body" hidden={!open} id="matrix-stage">
        <div className="table-scroll">
          <table className="matrix-table">
            <thead>
              <tr>
                <th>当前状态 \ 触发动作</th>
                {machine.events.map((ev) => (
                  <th key={ev.id}>
                    <div>{ev.name}</div>
                    {engineerMode && <code>{ev.id}</code>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {machine.matrix.map((row) => (
                <tr key={row.stateId}>
                  <td>
                    <strong>{stateMap.get(row.stateId) || row.stateId}</strong>
                    {engineerMode && (
                      <div>
                        <code>{row.stateId}</code>
                      </div>
                    )}
                  </td>
                  {row.cells.map((cell) => {
                    const inh = cell.inheritedFrom
                      ? `（沿用「${stateMap.get(cell.inheritedFrom) || cell.inheritedFrom}」规则）`
                      : '';
                    if (cell.result === 'TRANSITION') {
                      const diag = cell.diagnostics.find(Boolean) || 'PLAN';
                      const targets = cell.targets
                        .map((t) => (t === 'GAP' ? '待查明去向' : stateMap.get(t) || t))
                        .join(' / ');
                      return (
                        <td key={cell.eventId} className={`cell-${diag}`}>
                          <span className={`aek-cell-dot dot-${diag}`} />
                          <span>
                            → {targets}
                            {diag !== 'VERIFIED' ? `（${STATUS_THEMES[diag].shortBadge || STATUS_THEMES[diag].label}）` : ''}
                          </span>
                          {inh && <div className="aek-cell-sub">{inh}</div>}
                        </td>
                      );
                    }
                    if (cell.result === 'FORBIDDEN') {
                      return (
                        <td key={cell.eventId} className="cell-forbidden">
                          🛡 拦截拒绝
                          {inh && <div className="aek-cell-sub">{inh}</div>}
                        </td>
                      );
                    }
                    if (cell.result === 'NOT_APPLICABLE') {
                      return (
                        <td key={cell.eventId} className="cell-na" title={cell.reason || '该阶段不会发生此动作'}>
                          —
                        </td>
                      );
                    }
                    return (
                      <td key={cell.eventId} className="cell-unhandled">
                        <strong>❓ 未定义</strong>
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
