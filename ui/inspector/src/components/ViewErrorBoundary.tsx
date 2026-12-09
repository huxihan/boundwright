import React from 'react';
import { tx } from '../i18n/locale';

interface ViewErrorBoundaryProps {
  /** 视图名称（用于提示文案与 data 属性定位）。 */
  viewName: string;
  children: React.ReactNode;
  /** 视图数据变化时传入新 key 值可自动解除错误态。 */
  resetKey?: string | number;
}

interface ViewErrorBoundaryState {
  error: Error | null;
  resetKey?: string | number;
}

/**
 * 顶层视图级渲染容错：单个视图渲染异常时只在该视图区域显示错误提示与重试入口，
 * 顶层导航与其他视图保持可用，整页不会白屏。
 */
export class ViewErrorBoundary extends React.Component<ViewErrorBoundaryProps, ViewErrorBoundaryState> {
  state: ViewErrorBoundaryState = { error: null, resetKey: this.props.resetKey };

  static getDerivedStateFromError(error: unknown): Partial<ViewErrorBoundaryState> {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  static getDerivedStateFromProps(
    props: ViewErrorBoundaryProps,
    state: ViewErrorBoundaryState,
  ): Partial<ViewErrorBoundaryState> | null {
    if (props.resetKey !== state.resetKey) {
      return { error: null, resetKey: props.resetKey };
    }
    return null;
  }

  componentDidCatch(error: unknown): void {
    if (typeof console !== 'undefined') {
      console.error(`[${this.props.viewName}] render error:`, error);
    }
  }

  retry = (): void => {
    this.setState({ error: null });
  };

  render(): React.ReactNode {
    if (this.state.error) {
      return (
        <section
          className="bw-view-error"
          role="alert"
          data-view-error={this.props.viewName}
        >
          <strong>{tx('该视图暂时无法显示', 'This view is temporarily unavailable')}</strong>
          <p className="bw-muted-note">
            {tx(
              `「${this.props.viewName}」渲染时遇到数据异常，其他视图不受影响。`,
              `"${this.props.viewName}" encountered a data error while rendering. Other views remain unaffected.`,
            )}
          </p>
          <button type="button" className="bw-btn" onClick={this.retry}>
            {tx('重试', 'Retry')}
          </button>
        </section>
      );
    }
    return this.props.children;
  }
}
