import React, { useState } from 'react';
import { useI18n } from '../i18n/locale';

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
  const { tx: t } = useI18n();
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
      aria-label={t('蓝图通知', 'Blueprint notice')}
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
              {copyStatus === 'copied' ? t('已复制', 'Copied') : t('复制指令', 'Copy command')}
            </button>
          </>
        )}
        <button type="button" className="bw-mini-btn" onClick={onDismiss}>{t('收起', 'Dismiss')}</button>
      </div>
      {copyStatus === 'failed' && <span role="status">{t('复制失败，可选中指令手动复制。', 'Copy failed — select and copy the command manually.')}</span>}
    </aside>
  );
}
