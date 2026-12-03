import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

export interface EllipsisTextProps {
  /** 页面实际渲染的文本内容 */
  text: string;
  /** 悬停 Tooltip 展示的完整内容（缺省时取 text） */
  fullText?: string;
  /** 最大显示行数：1 为单行宽度省略，>1 为多行截断省略 */
  lines?: number;
  as?: 'span' | 'div' | 'strong' | 'p';
  className?: string;
}

interface TooltipCoords {
  left: number;
  top: number;
  placement: 'top' | 'bottom';
}

function normalizeCompareText(raw: string | undefined): string {
  return (raw || '').replace(/\s+/g, ' ').trim();
}

export function EllipsisText({
  text,
  fullText,
  lines = 1,
  as: Tag = 'span',
  className,
}: EllipsisTextProps) {
  const hostRef = useRef<HTMLElement | null>(null);
  const tooltipRef = useRef<HTMLDivElement | null>(null);
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<TooltipCoords | null>(null);

  const tooltipContent = (fullText ?? text).trim();

  const isActuallyTruncated = useCallback((): boolean => {
    if (!tooltipContent) return false;
    if (normalizeCompareText(tooltipContent) !== normalizeCompareText(text)) {
      return true;
    }
    const el = hostRef.current;
    if (!el) return false;
    if (lines <= 1) {
      return el.scrollWidth > el.clientWidth + 1;
    }
    return el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
  }, [lines, text, tooltipContent]);

  const updatePosition = useCallback(() => {
    const el = hostRef.current;
    if (!el || typeof window === 'undefined') return;
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 1024;
    const tipEl = tooltipRef.current;
    const tipW = tipEl ? tipEl.offsetWidth : Math.min(360, vw - 16);
    const tipH = tipEl ? tipEl.offsetHeight : 44;

    const centerX = rect.left + rect.width / 2;
    const clampedLeft = Math.max(8, Math.min(vw - tipW - 8, Math.round(centerX - tipW / 2)));
    const preferBottom = rect.top < tipH + 14;
    const top = preferBottom ? Math.round(rect.bottom + 7) : Math.round(rect.top - tipH - 7);

    setCoords({
      left: clampedLeft,
      top: Math.max(8, top),
      placement: preferBottom ? 'bottom' : 'top',
    });
  }, []);

  const handleEnter = useCallback(() => {
    if (!isActuallyTruncated()) {
      setOpen(false);
      return;
    }
    setOpen(true);
  }, [isActuallyTruncated]);

  const handleLeave = useCallback(() => {
    setOpen(false);
  }, []);

  useEffect(() => {
    if (!open || typeof window === 'undefined') return undefined;
    updatePosition();
    const raf = window.requestAnimationFrame(updatePosition);
    const closeOnScroll = () => setOpen(false);
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpen(false);
    };
    window.addEventListener('scroll', closeOnScroll, true);
    window.addEventListener('resize', updatePosition);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener('scroll', closeOnScroll, true);
      window.removeEventListener('resize', updatePosition);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open, updatePosition]);

  const baseClass = lines <= 1 ? 'bw-ellipsis-1' : 'bw-ellipsis-multi';
  const mergedClass = className ? `${baseClass} ${className}` : baseClass;
  const clampStyle: React.CSSProperties | undefined =
    lines > 1 ? ({ WebkitLineClamp: lines } as React.CSSProperties) : undefined;

  return (
    <>
      <Tag
        ref={hostRef as React.RefObject<never>}
        className={mergedClass}
        style={clampStyle}
        data-ellipsis-text
        onMouseEnter={handleEnter}
        onMouseLeave={handleLeave}
        onFocus={handleEnter}
        onBlur={handleLeave}
      >
        {text}
      </Tag>
      {open &&
        tooltipContent &&
        typeof document !== 'undefined' &&
        document.body &&
        createPortal(
          <div
            ref={tooltipRef}
            role="tooltip"
            className={`bw-floating-tooltip ${coords ? `place-${coords.placement}` : ''}`}
            data-bw-tooltip
            style={
              coords
                ? { left: `${coords.left}px`, top: `${coords.top}px`, visibility: 'visible' }
                : { left: '0px', top: '0px', visibility: 'hidden' }
            }
          >
            {tooltipContent}
          </div>,
          document.body,
        )}
    </>
  );
}
