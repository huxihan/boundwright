/**
 * 单文件离线把关台 inspector.html 多视口、零外部请求、DOM 几何零重叠、聚光灯/多图交互与无脚本静态兜底核验。
 *
 * 用法：
 *   node tests/e2e/render_check.cjs \
 *     [--demo .aek/cache/blueprint-demo] [--output .aek/cache/blueprint-rendering] \
 *     [--inspector name=path/to/inspector.html]
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

function loadPlaywright() {
  const candidates = [process.env.PLAYWRIGHT_MODULE, 'playwright'].filter(Boolean);
  const npxDir = path.join(os.homedir(), '.npm/_npx');
  if (fs.existsSync(npxDir)) {
    for (const entry of fs.readdirSync(npxDir)) {
      const p = path.join(npxDir, entry, 'node_modules/playwright');
      if (fs.existsSync(p)) candidates.push(p);
    }
  }
  for (const mod of candidates) {
    try {
      return require(mod);
    } catch (_) {}
  }
  throw new Error('未找到 playwright 模块，请设置 PLAYWRIGHT_MODULE 环境变量');
}

const { chromium } = loadPlaywright();

function parseArgs(argv) {
  const out = {
    demo: process.env.DEMO_ROOT || path.join(process.cwd(), '.boundwright/cache/blueprint-demo'),
    output: process.env.RENDER_OUT || path.join(process.cwd(), '.boundwright/cache/blueprint-rendering'),
    inspectors: [],
  };
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === '--demo' && argv[i + 1]) out.demo = path.resolve(argv[++i]);
    else if (argv[i] === '--output' && argv[i + 1]) out.output = path.resolve(argv[++i]);
    else if (argv[i] === '--inspector' && argv[i + 1]) {
      const raw = argv[++i];
      const eq = raw.indexOf('=');
      if (eq > 0) {
        out.inspectors.push({ name: raw.slice(0, eq), inspector: path.resolve(raw.slice(eq + 1)) });
      } else {
        out.inspectors.push({ name: 'custom', inspector: path.resolve(raw) });
      }
    }
  }
  return out;
}

async function assertZeroGeometryOverlap(page, contextLabel) {
  const collisions = await page.evaluate(() => {
    const rectOf = (el) => {
      const r = el.getBoundingClientRect();
      return {
        x: r.left,
        y: r.top,
        w: r.width,
        h: r.height,
        id: el.getAttribute('data-id') || el.textContent.trim().slice(0, 20),
      };
    };
    const overlapArea = (a, b, tol = 1.5) => {
      const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      return ox > tol && oy > tol ? ox * oy : 0;
    };

    const nodeEls = [...document.querySelectorAll('.aek-state-card, .aek-module-card')].filter(
      (el) => el.getBoundingClientRect().width > 0,
    );
    const labelEls = [...document.querySelectorAll('.aek-edge-label')].filter(
      (el) => el.getBoundingClientRect().width > 0,
    );
    const nodes = nodeEls.map(rectOf);
    const labels = labelEls.map(rectOf);
    const issues = [];

    for (let i = 0; i < nodes.length; i += 1) {
      for (let j = i + 1; j < nodes.length; j += 1) {
        if (overlapArea(nodes[i], nodes[j]) > 0) {
          issues.push(`节点重叠: ${nodes[i].id} <-> ${nodes[j].id}`);
        }
      }
    }
    for (let i = 0; i < labels.length; i += 1) {
      for (let j = i + 1; j < labels.length; j += 1) {
        if (overlapArea(labels[i], labels[j]) > 0) {
          issues.push(`边标签互相重叠: ${labels[i].id} <-> ${labels[j].id}`);
        }
      }
      for (let k = 0; k < nodes.length; k += 1) {
        if (overlapArea(labels[i], nodes[k]) > 0) {
          issues.push(`边标签遮挡状态框: 标签(${labels[i].id}) <-> 节点(${nodes[k].id})`);
        }
      }
    }
    return { nodeCount: nodes.length, labelCount: labels.length, issues };
  });

  if (collisions.issues.length > 0) {
    throw new Error(`${contextLabel} 几何碰撞门禁失败:\n  - ${collisions.issues.join('\n  - ')}`);
  }
  return collisions;
}

(async () => {
  const args = parseArgs(process.argv);
  fs.mkdirSync(args.output, { recursive: true });

  const cases = args.inspectors.length
    ? args.inspectors
    : ['snapshot-protocol', 'community'].map((name) => ({
        name,
        inspector: path.join(args.demo, name, 'blueprint/snapshots/snapshot-00000001/inspector.html'),
      }));
  for (const c of cases) {
    if (!fs.existsSync(c.inspector)) {
      throw new Error(`缺少待检 inspector.html：${c.inspector}`);
    }
  }

  const browser = await chromium.launch({ headless: true });
  const results = [];

  for (const c of cases) {
    for (const width of [1000, 375]) {
      for (const javaScriptEnabled of [true, false]) {
        const context = await browser.newContext({
          viewport: { width, height: 920 },
          javaScriptEnabled,
        });
        const externalRequests = [];
        await context.route('**/*', (route) => {
          const url = route.request().url();
          if (url.startsWith('file://') || url.startsWith('data:')) {
            return route.continue();
          }
          externalRequests.push(url);
          return route.abort();
        });

        const page = await context.newPage();
        const pageErrors = [];
        page.on('pageerror', (err) => pageErrors.push(err.message));

        await page.goto('file://' + c.inspector, { waitUntil: 'load' });

        let interaction = null;
        let geometry = null;

        if (javaScriptEnabled) {
          // 1) 默认首屏验证：「项目理解」（先看业务需求与规则，再联动查看代码实现归属）
          await page.waitForSelector('#understanding-view', { timeout: 8000 });
          await page.waitForTimeout(180);
          const reqCardCount = await page.locator('.aek-req-card').count();
          const implCardCount = await page.locator('.aek-impl-card').count();
          if (reqCardCount < 1 || implCardCount < 1) {
            throw new Error(
              `${c.name}@${width}: 默认项目理解首屏未渲染需求/实现双向卡片 (req=${reqCardCount}, impl=${implCardCount})`,
            );
          }
          const understandingOverflow = await page.evaluate(
            () => document.documentElement.scrollWidth > window.innerWidth,
          );
          if (understandingOverflow) {
            throw new Error(`${c.name}@${width}: 默认项目理解首屏发生横向溢出`);
          }
          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-understanding.png`),
              fullPage: true,
            });
          }

          // 2) 切换至「业务与流转」状态机工作区执行完整几何零重叠与交互核验
          await page.locator('#workspace-tabs [data-workspace="flow"]').click();
          await page.waitForSelector('.react-flow__node', { timeout: 8000 });
          await page.waitForTimeout(380);

          // Verify initial diagram spans full container width unobstructed (drawer closed by default)
          const initialDrawerCount = await page.locator('#inspector-drawer').count();
          if (initialDrawerCount !== 0) {
            throw new Error(`${c.name}@${width}: 初始加载不应常驻展开侧栏浮层`);
          }
          const stageWidth = await page
            .locator('#diagram-stage')
            .evaluate((el) => el.getBoundingClientRect().width);
          if (stageWidth < width * 0.88) {
            throw new Error(
              `${c.name}@${width}: 流程图未占满页面主体宽度 (stageWidth=${stageWidth}, viewport=${width})`,
            );
          }

          geometry = await assertZeroGeometryOverlap(page, `${c.name}@${width}`);

          // Capture clean initial full-page vertical reading flow screenshot
          const mainShot = path.join(args.output, `${c.name}-inspector-${width}-js-true.png`);
          await page.screenshot({ path: mainShot, fullPage: true });

          // Stage 02: Click-to-expand deviation/issue details & trigger spotlight
          const issueTriggers = page.locator('.aek-issue-trigger');
          const issueCount = await issueTriggers.count();
          if (issueCount > 0) {
            await issueTriggers.first().click();
            await page.waitForTimeout(120);
            const detailVisible = await page.locator('.aek-issue-detail').first().isVisible();
            if (!detailVisible) {
              throw new Error(`${c.name}@${width}: 点击问题条目未展开详情`);
            }
            const spotBtn = page.locator('.aek-issue-detail .aek-action-pill-btn').first();
            if (width === 1000 && (await spotBtn.count()) > 0) {
              const btnText = await spotBtn.innerText();
              if (btnText.includes('高亮')) {
                await spotBtn.click();
                await page.waitForTimeout(220);
                await page.screenshot({
                  path: path.join(args.output, `${c.name}-inspector-1000-spotlight.png`),
                  fullPage: true,
                });
                const exitBtn = page.locator('.aek-active-spotlight-bar button');
                if ((await exitBtn.count()) > 0) await exitBtn.click();
                await page.waitForTimeout(120);
              }
            }
            await issueTriggers.first().click();
          }

          // Multi-statechart tab check (e.g., multi-machine modules have 2+ statecharts)
          const machineTabs = page.locator('[data-machine-tab]');
          const machineTabCount = await machineTabs.count();
          if (machineTabCount > 1) {
            await machineTabs.nth(1).click();
            await page.waitForTimeout(360);
            await assertZeroGeometryOverlap(page, `${c.name}@${width}#tab2`);
            if (width === 1000) {
              await page.screenshot({
                path: path.join(args.output, `${c.name}-inspector-1000-tab2.png`),
                fullPage: true,
              });
            }
            await machineTabs.nth(0).click();
            await page.waitForTimeout(320);
          }

          const readCounts = () =>
            page.locator('[data-status-count]').evaluateAll((els) =>
              Object.fromEntries(els.map((e) => [e.getAttribute('data-status-count'), e.textContent.trim()])),
            );

          const countsAll = await readCounts();
          await page.locator('#filter-tabs [data-filter="risk"]').click();
          await page.waitForTimeout(250);
          const countsRisk = await readCounts();
          const riskNotice = await page.locator('#filter-notice').innerText();
          if (JSON.stringify(countsAll) !== JSON.stringify(countsRisk)) {
            throw new Error(`${c.name}@${width}: 切换过滤视图改变了底层状态计数`);
          }
          if (!riskNotice.includes('已过滤隐藏')) {
            throw new Error(`${c.name}@${width}: 切换过滤视图缺少隐藏项提示`);
          }
          await page.locator('#filter-tabs [data-filter="all"]').click();
          await page.waitForTimeout(300);

          // Verify edge labels use pure color without redundant mini-pill text badges
          if ((await page.locator('.aek-mini-pill').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 连线标签仍残留冗余文字小徽标`);
          }

          // Click leftmost vs rightmost state cards -> verify smart adjacent popover placement
          const stateCards = page.locator('.aek-state-card');
          const stateCardCount = await stateCards.count();
          let stateTitle = '';
          if (stateCardCount > 0) {
            const boxList = await stateCards.evaluateAll((els) =>
              els.map((el, idx) => {
                const r = el.getBoundingClientRect();
                return { idx, left: r.left, right: r.right, width: r.width };
              }),
            );
            const leftmost = [...boxList].sort((a, b) => a.left - b.left)[0];
            const rightmost = [...boxList].sort((a, b) => b.right - a.right)[0];

            await stateCards.nth(leftmost.idx).click({ force: true });
            await page.waitForTimeout(80);
            stateTitle = await page.locator('#drawer-title').innerText();
            if (!stateTitle.startsWith('状态 ·')) {
              throw new Error(`${c.name}@${width}: 点击状态节点未联动详情浮层 (${stateTitle})`);
            }
            if (width === 1000) {
              const drawerLeft1 = await page
                .locator('#inspector-drawer')
                .evaluate((el) => el.getBoundingClientRect().left);
              if (drawerLeft1 <= leftmost.left) {
                throw new Error(
                  `${c.name}@${width}: 左侧节点详情未在节点右侧弹出 (drawerLeft=${drawerLeft1}, nodeLeft=${leftmost.left})`,
                );
              }
              await page.screenshot({
                path: path.join(args.output, `${c.name}-inspector-1000-popover-left-node.png`),
                clip: { x: 0, y: 0, width: 1000, height: 780 },
              });
            }

            if (width === 1000 && rightmost.idx !== leftmost.idx && rightmost.right > 680) {
              await stateCards.nth(rightmost.idx).click({ force: true });
              await page.waitForTimeout(80);
              const drawerRightBox = await page
                .locator('#inspector-drawer')
                .evaluate((el) => {
                  const r = el.getBoundingClientRect();
                  return { left: r.left, right: r.right };
                });
              if (drawerRightBox.left >= rightmost.left) {
                throw new Error(
                  `${c.name}@${width}: 右侧节点详情未在节点左侧弹出 (drawerLeft=${drawerRightBox.left}, nodeLeft=${rightmost.left})`,
                );
              }
              await page.screenshot({
                path: path.join(args.output, `${c.name}-inspector-1000-popover-right-node.png`),
                clip: { x: 0, y: 0, width: 1000, height: 780 },
              });
            }

            await page.locator('.aek-drawer-close').click();
            if ((await page.locator('#inspector-drawer').count()) !== 0) {
              throw new Error(`${c.name}@${width}: 点击收起按钮未关闭详情浮层`);
            }
          }

          // Click edge label -> on-demand detail drawer shows transition details
          await page.locator('.aek-edge-label').first().click({ force: true });
          const edgeTitle = await page.locator('#drawer-title').innerText();
          const edgeDrawer = await page.locator('#drawer-body').innerText();
          if (
            !edgeTitle.startsWith('迁移 ·') ||
            !edgeDrawer.includes('诊断结论与守卫规则') ||
            !edgeDrawer.includes('模型断言与源码证据') ||
            !edgeDrawer.includes('可控治理建议')
          ) {
            throw new Error(`${c.name}@${width}: 点击边标签未完整展示详情解说`);
          }
          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-drawer.png`),
              clip: { x: 0, y: 0, width: 1000, height: 860 },
            });
          }
          await page.locator('.aek-drawer-close').click();

          // Expand collapsible matrix accordion and verify rows
          await page.locator('.aek-accordion-trigger').click();
          await page.waitForTimeout(100);
          const matrixRows = await page.locator('#matrix-stage tbody tr').count();
          if (matrixRows < 1) {
            throw new Error(`${c.name}@${width}: 展开核对表后无有效数据行`);
          }
          await page.locator('.aek-accordion-trigger').click();

          // Switch to Governance & Guardrails workspace
          await page.locator('#workspace-tabs [data-workspace="governance"]').click();
          await page.waitForTimeout(140);
          if ((await page.locator('#guardrail-cards').count()) < 1) {
            throw new Error(`${c.name}@${width}: 改造与约束视图缺少边界准则卡片`);
          }
          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-governance.png`),
              fullPage: true,
            });
          }

          // Switch to Standalone Todo workspace
          await page.locator('#workspace-tabs [data-workspace="todos"]').click();
          await page.waitForTimeout(140);
          const todosBefore = await page.locator('#todo-checklist .aek-todo-items li').count();
          if (todosBefore < 1) {
            throw new Error(`${c.name}@${width}: 独立推进待办页缺少待办条目`);
          }
          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-todos.png`),
              fullPage: true,
            });
          }
          const deferBtn = page.locator('.aek-defer-btn').first();
          await deferBtn.click();
          await page.waitForTimeout(80);
          const todosAfterDefer = await page.locator('#todo-checklist .aek-todo-items li').count();
          if (todosAfterDefer !== todosBefore - 1) {
            throw new Error(`${c.name}@${width}: 移出本期操作未更新待办列表`);
          }
          await page.locator('.aek-deferred-toggle').click();
          await page.locator('.aek-restore-btn').first().click();
          await page.waitForTimeout(80);

          // Return to Flow workspace and verify Panorama (L0) zero overlap + module click
          await page.locator('#workspace-tabs [data-workspace="flow"]').click();
          await page.waitForTimeout(250);
          await page.locator('#scope-tabs [data-scope="l0"]').click();
          await page.waitForTimeout(360);
          await assertZeroGeometryOverlap(page, `${c.name}@${width}#panorama`);
          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-panorama.png`),
              fullPage: true,
            });
          }
          await page.locator('.aek-module-card').first().click({ force: true });
          const modTitle = await page.locator('#drawer-title').innerText();
          if (!modTitle.startsWith('模块 ·')) {
            throw new Error(`${c.name}@${width}: 全景模块卡片点击未联动详情浮层`);
          }
          await page.locator('.aek-drawer-close').click();

          interaction = {
            filterPreservesCounts: true,
            fullWidthStagePx: Math.round(stageWidth),
            issueCount,
            todoCount: todosBefore,
            machineTabCount,
            stateTitle,
            edgeTitle,
            modTitle,
          };
        } else {
          const shot = path.join(args.output, `${c.name}-inspector-${width}-js-false.png`);
          await page.screenshot({ path: shot, fullPage: true });
        }

        const metrics = await page.evaluate(() => {
          const visibleSvgs = [...document.querySelectorAll('svg')].filter((svg) => {
            const r = svg.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          });
          const visibleMatrices = [...document.querySelectorAll('table.matrix-table')].filter((tbl) => {
            const r = tbl.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          });
          const matrixRows = visibleMatrices.reduce((acc, tbl) => acc + tbl.querySelectorAll('tbody tr').length, 0);
          return {
            scrollWidth: document.documentElement.scrollWidth,
            innerWidth: window.innerWidth,
            overflow: document.documentElement.scrollWidth > window.innerWidth,
            interactiveVisible: !document.getElementById('interactive-app').hidden,
            fallbackVisible: !document.getElementById('static-fallback').hidden,
            visibleSvgCount: visibleSvgs.length,
            visibleMatrixCount: visibleMatrices.length,
            matrixRows,
          };
        });

        if (metrics.overflow) {
          throw new Error(
            `${c.name}@${width} (js=${javaScriptEnabled}): 发生横向溢出 scrollWidth=${metrics.scrollWidth} > innerWidth=${metrics.innerWidth}`,
          );
        }
        if (externalRequests.length > 0) {
          throw new Error(`${c.name}@${width}: 检测到外部网络请求 ${externalRequests.join(', ')}`);
        }
        if (pageErrors.length > 0) {
          throw new Error(`${c.name}@${width}: 页面脚本错误 ${pageErrors.join('; ')}`);
        }
        if (javaScriptEnabled) {
          if (!metrics.interactiveVisible || metrics.fallbackVisible || metrics.visibleSvgCount < 1) {
            throw new Error(`${c.name}@${width} (js=true): React Flow 交互画布未正常显示`);
          }
        } else {
          if (!metrics.fallbackVisible || metrics.interactiveVisible || metrics.visibleSvgCount < 2 || metrics.matrixRows < 1) {
            throw new Error(`${c.name}@${width} (js=false): 无脚本静态图或核对表不可读`);
          }
        }

        results.push({
          case: c.name,
          width,
          javaScriptEnabled,
          externalRequests: externalRequests.length,
          pageErrors: pageErrors.length,
          geometry,
          ...metrics,
          interaction,
        });
        await context.close();
      }
    }
  }

  const report = {
    browser: browser.version(),
    checkedAt: new Date().toISOString(),
    allPassed: true,
    viewCount: results.length,
    results,
  };
  fs.writeFileSync(path.join(args.output, 'results.json'), JSON.stringify(report, null, 2) + '\n');
  await browser.close();
  console.log(JSON.stringify({ browser: report.browser, viewCount: report.viewCount, allPassed: true }));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
