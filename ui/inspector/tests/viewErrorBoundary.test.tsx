import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ViewErrorBoundary } from '../src/components/ViewErrorBoundary';

describe('ViewErrorBoundary 视图级渲染容错', () => {
  it('无异常时原样渲染子视图', () => {
    const html = renderToStaticMarkup(
      <ViewErrorBoundary viewName="演进看板">
        <div id="workboard-view">看板内容</div>
      </ViewErrorBoundary>,
    );
    assert.match(html, /看板内容/);
    assert.doesNotMatch(html, /该视图暂时无法显示/);
  });

  it('子视图抛错时只在该视图内显示错误提示与重试入口', () => {
    const derived = ViewErrorBoundary.getDerivedStateFromError(new TypeError("Cannot read properties of undefined (reading 'revision')"));
    assert.ok(derived.error instanceof Error);

    const boundary = new ViewErrorBoundary({ viewName: '演进看板', children: <div>看板内容</div> });
    boundary.state = { ...boundary.state, ...derived };
    const html = renderToStaticMarkup(<>{boundary.render()}</>);
    assert.match(html, /该视图暂时无法显示/);
    assert.match(html, /data-view-error="演进看板"/);
    assert.match(html, /<button[^>]*>重试<\/button>/);
    assert.doesNotMatch(html, /看板内容/);
  });

  it('同一页面内另一视图的边界不受影响，导航仍可渲染', () => {
    const failing = new ViewErrorBoundary({ viewName: '演进看板', children: <div>看板</div> });
    failing.state = { ...failing.state, ...ViewErrorBoundary.getDerivedStateFromError(new Error('boom')) };
    const shell = renderToStaticMarkup(
      <div>
        <nav id="workbench-nav">全景蓝图 演进看板</nav>
        <ViewErrorBoundary viewName="全景蓝图">
          <div id="blueprint-view">全景图</div>
        </ViewErrorBoundary>
        {failing.render()}
      </div>,
    );
    assert.match(shell, /id="workbench-nav"/);
    assert.match(shell, /id="blueprint-view"/);
    assert.match(shell, /该视图暂时无法显示/);
  });

  it('点击重试清除错误态，数据 key 变化时自动复位', () => {
    const boundary = new ViewErrorBoundary({ viewName: '全景蓝图', children: null });
    let nextState: unknown = null;
    boundary.setState = ((s: unknown) => {
      nextState = s;
    }) as typeof boundary.setState;
    boundary.retry();
    assert.deepEqual(nextState, { error: null });

    const reset = ViewErrorBoundary.getDerivedStateFromProps(
      { viewName: '全景蓝图', children: null, resetKey: 2 },
      { error: new Error('x'), resetKey: 1 },
    );
    assert.deepEqual(reset, { error: null, resetKey: 2 });
    assert.equal(
      ViewErrorBoundary.getDerivedStateFromProps(
        { viewName: '全景蓝图', children: null, resetKey: 1 },
        { error: null, resetKey: 1 },
      ),
      null,
    );
  });
});
