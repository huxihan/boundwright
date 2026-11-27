import type { InspectorPayload } from '../types';
import { LiveServiceAdapter } from './LiveServiceAdapter';
import { McpAppAdapter } from './McpAppAdapter';
import { StaticHtmlAdapter } from './StaticHtmlAdapter';
import type { BlueprintRuntime } from './types';

export * from './types';
export { LiveServiceAdapter, McpAppAdapter, StaticHtmlAdapter };

function isLikelyMcpAppHost(): boolean {
  if (typeof window === 'undefined') return false;
  if (document.documentElement.dataset.bwRuntime === 'mcp-app') return true;
  // MCP App 视图运行在宿主的沙箱 iframe 中，且并非本地离线 file:// 直开
  try {
    return window.parent !== window && window.location.protocol !== 'file:';
  } catch {
    return window.location.protocol !== 'file:';
  }
}

/**
 * 自动探测当前运行宿主并返回对应的同源 `BlueprintRuntime` 适配器：
 * 1) 若存在 `bw serve` 动态注入的 `window.__BW_RUNTIME__`，启用 `LiveServiceAdapter`；
 * 2) 若运行于 MCP App 宿主侧边栏沙箱，启用 `McpAppAdapter`（握手超时时平滑退化为静态只读模式）；
 * 3) 其余场景（`file://` 或离线归档）启用零网络调用的 `StaticHtmlAdapter`。
 */
export function createBlueprintRuntime(initialPayload: InspectorPayload): BlueprintRuntime {
  if (typeof window !== 'undefined' && window.__BW_RUNTIME__?.mode === 'live') {
    return new LiveServiceAdapter(initialPayload, window.__BW_RUNTIME__);
  }
  if (isLikelyMcpAppHost()) {
    return new McpAppAdapter(initialPayload);
  }
  return new StaticHtmlAdapter(initialPayload);
}
