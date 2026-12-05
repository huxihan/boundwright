import React, { useState } from 'react';

export interface BlueprintNoticeData {
  text: string;
  command?: string;
  readOnly?: boolean;
}

export function BlueprintNotice({
  notice,
  onDismiss,
}: {
  notice: BlueprintNoticeData;
  onDismiss: () => void;
}) {
  const [copyStatus, setCopyStatus] = useState<'idle' | 'copied' | 'failed'>('idle');

  const copyCommand = async (command: string) => {
    try {
      await navigator.clipboard.writeText(command);
      setCopyStatus('copied');
    } catch {
      setCopyStatus('failed');
    }
  };

  return (
    <aside
      className="bw-guide-notice"
      aria-label="蓝图通知"
      data-rationale-notice
      data-rationale-readonly={notice.readOnly ? 'true' : undefined}
    >
      <span role="status">{notice.text}</span>
      <div className="bw-guide-notice-cmd">
        {notice.command && (
          <>
            <code className="bw-cmd-code" data-rationale-command>{notice.command}</code>
            <button
              type="button"
              className="bw-mini-btn is-primary"
              onClick={() => copyCommand(notice.command!)}
            >
              {copyStatus === 'copied' ? '已复制' : '复制指令'}
            </button>
          </>
        )}
        <button type="button" className="bw-mini-btn" onClick={onDismiss}>收起</button>
      </div>
      {copyStatus === 'failed' && <span role="status">复制失败，可选中指令手动复制。</span>}
    </aside>
  );
}
