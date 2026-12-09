/**
 * Boundwright操作台（Workbench）单文件 inspector.html 端到端渲染与交互核验（tests/e2e/render_check.cjs）：
 * - 覆盖 1000px / 375px 双视口、零外部网络请求、零横向溢出、禁用脚本静态兜底；
 * - 验证默认打开「全景蓝图」（顶层仅「全景蓝图 / 演进看板」双视图，无立项时不显示伪待办计数）；
 * - 验证全景图几何零重叠、模块节点展示健康度计数与固化度（不含 L0-L3 代号）；
 * - 验证模块下钻（状态流转子图、多状态机切换、无状态机纯规则模块「输入 → 规则判断 → 结果」流向图）与「系统全景」路径返回；
 * - 验证四层简报（定位、现状与问题、硬化程度、关联动态）、影响点高亮与健康度过滤均不改变计数、离线只读命令提示；
 * - 验证存在真实蓝图快照对比（blueprintDiff）时打开「演进看板」正常展示进展与回退摘要，绝不白屏。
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

const SAMPLE_DIFF_PATH = path.resolve(
  __dirname,
  '../../ui/inspector/tests/fixtures/blueprint-diff.sample.json',
);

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

    const nodeEls = [
      ...document.querySelectorAll('.bw-state-card, .bw-module-card, .bw-rule-card'),
    ].filter((el) => el.getBoundingClientRect().width > 0);
    const labelEls = [...document.querySelectorAll('.bw-edge-label')].filter(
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
          issues.push(`边标签遮挡节点: 标签(${labels[i].id}) <-> 节点(${nodes[k].id})`);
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

const readStatusCounts = (page) =>
  page.locator('[data-status-count]').evaluateAll((els) =>
    Object.fromEntries(els.map((e) => [e.getAttribute('data-status-count'), e.textContent.trim()])),
  );

const readModuleBadges = (page) =>
  page.locator('.bw-module-card').evaluateAll((els) =>
    els.map((el) => ({
      id: el.getAttribute('data-id'),
      health: el.querySelector('[data-module-health]')?.textContent?.trim() || '',
      hardening: el.querySelector('[data-hardening-label]')?.textContent?.trim() || '',
    })),
  );

(async () => {
  const args = parseArgs(process.argv);
  fs.mkdirSync(args.output, { recursive: true });
  const sampleDiff = JSON.parse(fs.readFileSync(SAMPLE_DIFF_PATH, 'utf-8'));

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
          // 1) 默认首屏：全景蓝图（仅两个顶层视图，无伪待办计数，未选中不展开简报）
          await page.waitForSelector('#blueprint-view', { timeout: 8000 });
          await page.waitForSelector('.bw-module-card', { timeout: 8000 });
          await page.waitForTimeout(360);

          const tabNames = await page
            .locator('#workspace-tabs [data-workspace]')
            .evaluateAll((els) => els.map((e) => e.getAttribute('data-workspace')));
          if (JSON.stringify(tabNames) !== JSON.stringify(['blueprint', 'workboard'])) {
            throw new Error(`${c.name}@${width}: 顶层导航必须仅保留 blueprint 与 workboard，实际为 ${tabNames}`);
          }
          if ((await page.locator('[data-workboard-count]').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 无立项工作包时演进看板不应显示计数`);
          }
          if ((await page.locator('#inspector-drawer').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 未选中任何对象时不应展开简报详情`);
          }

          const stageWidth = await page
            .locator('#diagram-stage')
            .evaluate((el) => el.getBoundingClientRect().width);
          if (stageWidth < width * 0.85) {
            throw new Error(
              `${c.name}@${width}: 全景图未占满主体宽度 (stageWidth=${stageWidth}, viewport=${width})`,
            );
          }

          // 2) 全景图几何零重叠 + 模块卡片健康度与固化度校验（不含 L0-L3 代号）
          geometry = await assertZeroGeometryOverlap(page, `${c.name}@${width}#panorama`);
          const initialBadges = await readModuleBadges(page);
          for (const b of initialBadges) {
            if (!b.health || !b.hardening || /\bL[0-3]\b/.test(`${b.health} ${b.hardening}`)) {
              throw new Error(`${c.name}@${width}: 模块卡片健康度/固化度呈现异常: ${JSON.stringify(b)}`);
            }
          }

          // 2b) 全景层图文导读（BlueprintGuide）：可见性、无内部滚动条、零宽度溢出、待确认汇总、离线只读指令与悬停画布联动
          await page.waitForSelector('#blueprint-guide', { timeout: 5000 });
          const guideMetrics = await page.evaluate(() => {
            const el = document.getElementById('blueprint-guide');
            const rect = el ? el.getBoundingClientRect() : { width: 0, height: 0 };
            const cardsScroll = el ? el.querySelector('.bw-guide-cards-scroll') : null;
            const cardsOverflowY = cardsScroll ? window.getComputedStyle(cardsScroll).overflowY : 'visible';
            const stemSvg = el ? el.querySelector('[data-guide-stem-svg]') : null;
            const stemRect = stemSvg ? stemSvg.getBoundingClientRect() : { width: 0, height: 0 };
            const cards = el ? [...el.querySelectorAll('[data-guide-card]')] : [];
            const neighborSvgs = el ? [...el.querySelectorAll('[data-guide-neighbor-svg]')] : [];
            const widthOverflows = cards.filter(
              (card) => card.scrollWidth > card.clientWidth + 2,
            ).length;
            const embedded = JSON.parse(
              document.getElementById('statechart-ir-data')?.textContent || '{}',
            );
            const ratSummary = embedded?.ir?.understanding?.rationale?.summary || null;
            return {
              width: Math.round(rect.width),
              height: Math.round(rect.height),
              cardsOverflowY,
              widthOverflows,
              stemVisible: stemRect.width > 0 && stemRect.height > 0,
              cardCount: cards.length,
              neighborSvgCount: neighborSvgs.filter((s) => s.getBoundingClientRect().width > 0).length,
              firstCardMod: cards[0]?.getAttribute('data-guide-card') || null,
              pendingCount: ratSummary ? ratSummary.pendingCount : 0,
            };
          });
          if (guideMetrics.width <= 0 || guideMetrics.height <= 0) {
            throw new Error(`${c.name}@${width}: 全景导读 #blueprint-guide 未正常可见`);
          }
          if (guideMetrics.cardsOverflowY === 'auto' || guideMetrics.cardsOverflowY === 'scroll') {
            throw new Error(
              `${c.name}@${width}: 全景导读描述区域不应使用内部滚动条 (overflowY=${guideMetrics.cardsOverflowY})`,
            );
          }
          if (guideMetrics.widthOverflows > 0) {
            throw new Error(
              `${c.name}@${width}: 全景导读存在 ${guideMetrics.widthOverflows} 张卡片内容超出容器宽度`,
            );
          }
          if (!guideMetrics.stemVisible || guideMetrics.cardCount < 1 || guideMetrics.neighborSvgCount < 1) {
            throw new Error(
              `${c.name}@${width}: 导读主干流向 SVG 或模块微缩上下游卡片缺失: ${JSON.stringify(guideMetrics)}`,
            );
          }

          // 校验微缩上下游胶囊与箭头零重叠，且仅在内容被省略时悬停弹出完整内容 Tooltip
          const ellipsisIndices = await page.evaluate(() => {
            const flows = [...document.querySelectorAll('#blueprint-guide .bw-guide-neighbor-flow')];
            const overlaps = [];
            for (const f of flows) {
              const children = [...f.children].map((ch) => ch.getBoundingClientRect());
              for (let i = 0; i < children.length - 1; i += 1) {
                if (children[i].right > children[i + 1].left + 1.5) {
                  overlaps.push(f.getAttribute('aria-label') || 'neighbor-flow');
                }
              }
            }
            const items = [...document.querySelectorAll('#blueprint-guide [data-ellipsis-text]')];
            let truncatedIdx = -1;
            let fullIdx = -1;
            items.forEach((el, idx) => {
              const r = el.getBoundingClientRect();
              if (r.width <= 0 || r.height <= 0) return;
              const isTrunc =
                el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
              if (isTrunc && truncatedIdx === -1) truncatedIdx = idx;
              if (!isTrunc && fullIdx === -1 && (el.textContent || '').trim().length > 0) fullIdx = idx;
            });
            return {
              overlaps,
              truncatedIdx,
              truncatedExpected: truncatedIdx >= 0 ? (items[truncatedIdx].textContent || '').trim() : '',
              fullIdx,
            };
          });
          if (ellipsisIndices.overlaps.length > 0) {
            throw new Error(
              `${c.name}@${width}: 微缩上下游胶囊与箭头重叠: ${ellipsisIndices.overlaps.join(' | ')}`,
            );
          }
          if (ellipsisIndices.fullIdx >= 0) {
            await page.locator('#blueprint-guide [data-ellipsis-text]').nth(ellipsisIndices.fullIdx).hover();
            await page.waitForTimeout(60);
            if ((await page.locator('[data-bw-tooltip]').count()) !== 0) {
              throw new Error(`${c.name}@${width}: 未省略的文本悬停时不应弹出冗余 Tooltip`);
            }
          }
          if (ellipsisIndices.truncatedIdx >= 0) {
            await page.locator('#blueprint-guide [data-ellipsis-text]').nth(ellipsisIndices.truncatedIdx).hover();
            await page.waitForSelector('[data-bw-tooltip]', { timeout: 2000 });
            const tipText = (await page.locator('[data-bw-tooltip]').innerText()).trim();
            if (tipText !== ellipsisIndices.truncatedExpected) {
              throw new Error(
                `${c.name}@${width}: 省略文本 Tooltip 未展示完整内容 (got="${tipText}", expected="${ellipsisIndices.truncatedExpected}")`,
              );
            }
          }
          await page.mouse.move(2, 2);
          await page.waitForTimeout(60);
          if ((await page.locator('#blueprint-guide [data-rationale-confirm]').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 离线静态快照中导读不应渲染一键确认写按钮`);
          }
          if (guideMetrics.pendingCount > 0) {
            const pendingBarText = await page.locator('#blueprint-guide [data-guide-pending-bar]').innerText();
            if (!pendingBarText.includes(`${guideMetrics.pendingCount} 处设计脉络待确认`)) {
              throw new Error(`${c.name}@${width}: 待确认汇总条文案不匹配: ${pendingBarText}`);
            }
            const readonlyHint = await page
              .locator('#blueprint-guide [data-rationale-readonly-hint]')
              .first()
              .innerText();
            if (!readonlyHint.includes('只读快照') || !readonlyHint.includes('/bw clarify')) {
              throw new Error(`${c.name}@${width}: 离线快照待确认汇总缺少只读 /bw clarify 指令提示`);
            }
          } else if ((await page.locator('#blueprint-guide [data-guide-pending-bar]').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 无待确认项时不应渲染待确认汇总条`);
          }

          const guideAlignBtn = page.locator('#blueprint-guide [data-rationale-align]').first();
          if ((await guideAlignBtn.count()) > 0) {
            await guideAlignBtn.click();
            await page.waitForSelector(
              '[data-rationale-notice][data-rationale-readonly="true"] [data-rationale-command]',
              { timeout: 3000 },
            );
            const notice = page.locator('[data-rationale-notice]');
            const clarifyCmd = await notice.locator('[data-rationale-command]').innerText();
            if (!clarifyCmd.startsWith('/bw clarify')) {
              throw new Error(`${c.name}@${width}: 导读离线对齐未返回 /bw clarify 指令: ${clarifyCmd}`);
            }
            const noticeLayout = await notice.evaluate((el) => {
              const box = el.getBoundingClientRect();
              const message = el.querySelector('[role="status"]').getBoundingClientRect();
              const command = el.querySelector('[data-rationale-command]').getBoundingClientRect();
              const headerBottom = document.querySelector('.bw-topbar').getBoundingClientRect().bottom;
              return {
                anchor: getComputedStyle(el.parentElement).position,
                top: box.top,
                expectedTop: Math.max(16, headerBottom + 12),
                rightGap: window.innerWidth - box.right,
                stacked: command.top >= message.bottom,
                commandFits: command.left >= box.left && command.right <= box.right,
              };
            });
            if (noticeLayout.anchor !== 'sticky' || Math.abs(noticeLayout.top - noticeLayout.expectedTop) > 1 ||
                Math.abs(noticeLayout.rightGap - 16) > 1 || !noticeLayout.stacked || !noticeLayout.commandFits) {
              throw new Error(`${c.name}@${width}: 蓝图通知应固定在右上角并分两行: ${JSON.stringify(noticeLayout)}`);
            }
            await page.locator('#workspace-tabs [data-workspace="workboard"]').click();
            await notice.waitFor({ state: 'visible' });
            await notice.getByRole('button', { name: '收起' }).click();
            await notice.waitFor({ state: 'detached' });
            await page.locator('#workspace-tabs [data-workspace="blueprint"]').click();
          }

          if (guideMetrics.firstCardMod) {
            const countsBeforeGuideHover = await readStatusCounts(page);
            await page.locator(`#blueprint-guide [data-guide-card="${guideMetrics.firstCardMod}"]`).hover();
            await page.waitForTimeout(120);
            const modHighlighted = await page
              .locator(`.bw-module-card[data-id="${guideMetrics.firstCardMod}"]`)
              .evaluate((el) => el.classList.contains('is-highlighted'));
            if (!modHighlighted) {
              throw new Error(
                `${c.name}@${width}: 悬停导读卡片 ${guideMetrics.firstCardMod} 未触发主画布对应模块高亮`,
              );
            }
            const countsDuringGuideHover = await readStatusCounts(page);
            if (JSON.stringify(countsBeforeGuideHover) !== JSON.stringify(countsDuringGuideHover)) {
              throw new Error(`${c.name}@${width}: 悬停导读卡片联动高亮改变了顶部健康度计数`);
            }
            await page.mouse.move(2, 2);
            await page.waitForTimeout(80);
          }

          if (width === 1000) {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-panorama.png`),
              fullPage: true,
            });
          } else {
            await page.screenshot({
              path: path.join(args.output, `${c.name}-inspector-375-js-true.png`),
              fullPage: true,
            });
          }

          // 3) 点击模块卡片 -> 四层简报 + 影响点高亮不改变计数 + 离线只读创建命令提示
          const panoramaCountsBefore = await readStatusCounts(page);
          await page.locator('.bw-module-card').first().click({ force: true });
          await page.waitForSelector('#inspector-drawer', { timeout: 4000 });

          const briefLayers = await page
            .locator('#inspector-drawer [data-brief-layer]')
            .evaluateAll((els) => els.map((e) => e.getAttribute('data-brief-layer')));
          if (JSON.stringify(briefLayers) !== JSON.stringify(['position', 'status', 'hardening', 'activity'])) {
            throw new Error(`${c.name}@${width}: 简报未按四层结构展示: ${briefLayers}`);
          }

          const highlightBtn = page.locator('#inspector-drawer [data-action="highlight-impact"]');
          if ((await highlightBtn.count()) > 0) {
            await highlightBtn.click();
            await page.waitForSelector('#impact-banner', { timeout: 3000 });
            const countsDuringImpact = await readStatusCounts(page);
            const badgesDuringImpact = await readModuleBadges(page);
            if (JSON.stringify(panoramaCountsBefore) !== JSON.stringify(countsDuringImpact)) {
              throw new Error(`${c.name}@${width}: 影响点高亮改变了顶部健康度计数`);
            }
            if (JSON.stringify(initialBadges) !== JSON.stringify(badgesDuringImpact)) {
              throw new Error(`${c.name}@${width}: 影响点高亮改变了模块卡片健康度或固化度计数`);
            }
            await page.locator('#impact-banner [data-action="clear-impact"]').click();
          }

          const draftBtn = page.locator('#inspector-drawer [data-start-workpack]').first();
          let offlinePromptVerified = false;
          if ((await draftBtn.count()) > 0) {
            await draftBtn.click();
            await page.waitForSelector('[data-readonly-notice] [data-offline-command]', { timeout: 3000 });
            const offlineCmd = await page.locator('[data-offline-command]').first().innerText();
            if (!offlineCmd.startsWith('bw workpack new')) {
              throw new Error(`${c.name}@${width}: 离线快照未提供可复制的 bw workpack new 命令: ${offlineCmd}`);
            }
            offlinePromptVerified = true;
          }
          await page.locator('.bw-drawer-close').click();

          // 4) 模块下钻（含状态机模块与无状态机纯规则模块）+ 健康度过滤不改变计数 + 返回系统全景
          const moduleMeta = await page.evaluate(() => {
            const raw = JSON.parse(document.getElementById('statechart-ir-data').textContent || '{}');
            const ir = raw.ir || {};
            const smMods = new Set((ir.stateMachines || []).flatMap((sm) => sm.moduleIds || []));
            const govBlackbox = new Set(
              ((ir.governance && ir.governance.modules) || [])
                .filter((g) => g.decision && (g.decision.level === 'L0' || g.decision.status === 'deferred'))
                .map((g) => g.moduleId),
            );
            const drillable = (ir.modules || []).filter((m) => m.ready && !govBlackbox.has(m.id));
            return {
              withSm: drillable.filter((m) => smMods.has(m.id)).map((m) => m.id),
              pureRule: drillable.filter((m) => !smMods.has(m.id)).map((m) => m.id),
            };
          });

          if (moduleMeta.withSm.length > 0) {
            const targetMod = moduleMeta.withSm[0];
            await page.locator(`[data-enter-module="${targetMod}"]`).click({ force: true });
            await page.waitForSelector('[data-action="back-to-panorama"]', { timeout: 5000 });
            await page.waitForSelector('.bw-state-card', { timeout: 8000 });
            await page.waitForSelector('#rationale-strip', { timeout: 5000 });
            await page.waitForTimeout(360);
            await assertZeroGeometryOverlap(page, `${c.name}@${width}#flow-${targetMod}`);

            const stripCheck = await page.evaluate(() => {
              const strip = document.getElementById('rationale-strip');
              const rings = strip
                ? [...strip.querySelectorAll('[data-rationale-ring]')].map((r) =>
                    r.getAttribute('data-rationale-ring'),
                  )
                : [];
              const stripTop = strip ? strip.getBoundingClientRect().top : -1;
              const matrixDetails = [...document.querySelectorAll('details')].find((d) =>
                (d.querySelector('summary')?.textContent || '').includes('完整核对表'),
              );
              const matrixTop = matrixDetails ? matrixDetails.getBoundingClientRect().top : Infinity;
              return { rings, stripBeforeMatrix: stripTop > 0 && stripTop < matrixTop };
            });
            if (
              JSON.stringify(stripCheck.rings) !==
              JSON.stringify(['requirement', 'solution', 'design', 'implementation'])
            ) {
              throw new Error(
                `${c.name}@${width}: 模块下钻四环脉络条缺失或顺序错误: ${JSON.stringify(stripCheck.rings)}`,
              );
            }
            if (!stripCheck.stripBeforeMatrix) {
              throw new Error(`${c.name}@${width}: 四环脉络条必须位于子图下方、完整核对表上方`);
            }

            if (width === 1000) {
              await page.screenshot({
                path: path.join(args.output, `${c.name}-inspector-1000-flow.png`),
                fullPage: true,
              });
            }

            // 多状态机切换零重叠
            const machineTabs = page.locator('[data-machine-tab]');
            const machineTabCount = await machineTabs.count();
            if (machineTabCount > 1) {
              await machineTabs.nth(1).click();
              await page.waitForTimeout(360);
              await assertZeroGeometryOverlap(page, `${c.name}@${width}#tab2`);
              await machineTabs.nth(0).click();
              await page.waitForTimeout(320);
            }

            // 健康度过滤不改变计数
            const countsAll = await readStatusCounts(page);
            await page.locator('#filter-tabs [data-filter="issues"]').click();
            await page.waitForTimeout(240);
            const countsIssues = await readStatusCounts(page);
            const filterNotice = await page.locator('#filter-notice').innerText();
            if (JSON.stringify(countsAll) !== JSON.stringify(countsIssues)) {
              throw new Error(`${c.name}@${width}: 切换健康度过滤改变了底层计数`);
            }
            if (!filterNotice.includes('只看问题')) {
              throw new Error(`${c.name}@${width}: 切换只看问题过滤缺少提示文案`);
            }
            await page.locator('#filter-tabs [data-filter="all"]').click();
            await page.waitForTimeout(280);

            // 点击连线展开四层简报（含完整核对表折叠入口）
            const edgeLabels = page.locator('.bw-edge-label.inspector-edge');
            if ((await edgeLabels.count()) > 0) {
              await edgeLabels.first().click({ force: true });
              await page.waitForSelector('#inspector-drawer', { timeout: 4000 });
              const drawerText = await page.locator('#inspector-drawer').innerText();
              if (!drawerText.includes('完整核对表')) {
                throw new Error(`${c.name}@${width}: 流转子图简报缺少「完整核对表」折叠入口`);
              }
              await page.locator('.bw-drawer-close').click();
            }

            // 路径导航返回系统全景
            await page.locator('[data-action="back-to-panorama"]').click();
            await page.waitForSelector('.bw-module-card', { timeout: 5000 });
            await page.waitForTimeout(280);
          }

          // 纯规则模块（无状态机）下钻展示「输入 → 规则判断 → 结果」流向图
          let pureRuleNodeCount = 0;
          if (moduleMeta.pureRule.length > 0) {
            const ruleMod = moduleMeta.pureRule[0];
            await page.locator(`[data-enter-module="${ruleMod}"]`).click({ force: true });
            await page.waitForSelector('.bw-rule-card', { timeout: 6000 });
            await page.waitForSelector('#rationale-strip', { timeout: 5000 });
            await page.waitForTimeout(320);
            pureRuleNodeCount = await page.locator('.bw-rule-card').count();
            if (pureRuleNodeCount < 3) {
              throw new Error(`${c.name}@${width}: 纯规则模块 ${ruleMod} 未渲染完整三段流向图 (${pureRuleNodeCount})`);
            }
            await assertZeroGeometryOverlap(page, `${c.name}@${width}#rule-${ruleMod}`);
            if (width === 1000) {
              await page.screenshot({
                path: path.join(args.output, `${c.name}-inspector-1000-rule-flow.png`),
                fullPage: true,
              });
            }
            await page.locator('[data-action="back-to-panorama"]').click();
            await page.waitForSelector('.bw-module-card', { timeout: 5000 });
          }

          // 5) 演进看板：离线空态只读提示 + 在线存在 blueprintDiff 快照对比时正常渲染不白屏
          await page.locator('#workspace-tabs [data-workspace="workboard"]').click();
          await page.waitForSelector('#workboard-view', { timeout: 4000 });
          if ((await page.locator('#workboard-empty').count()) < 1) {
            throw new Error(`${c.name}@${width}: 无工作包时演进看板应展示空态说明`);
          }
          const offlineGuide = page.locator('[data-workpack-create-guide]');
          const offlineGuideText = await offlineGuide.innerText();
          if (!offlineGuideText.includes('离线快照为只读') || !offlineGuideText.includes('/bw-workpack')) {
            throw new Error(`${c.name}@${width}: 离线看板缺少只读创建指引: ${offlineGuideText}`);
          }
          if ((await page.locator('[data-new-workpack-form]').count()) !== 0) {
            throw new Error(`${c.name}@${width}: 离线看板仍渲染新建表单`);
          }
          await page.evaluate(() => {
            Object.defineProperty(navigator, 'clipboard', {
              configurable: true,
              value: { writeText: async () => { throw new Error('Clipboard disabled'); } },
            });
          });
          await offlineGuide.locator('[data-action="copy-workpack-create-prompt"]').click();
          const fallback = await offlineGuide.locator('[role="status"]').innerText();
          const prompt = offlineGuide.locator('code');
          if (!fallback.includes('手动复制') || (await prompt.innerText()) !== '/bw-workpack' ||
              (await prompt.evaluate((node) => getComputedStyle(node).userSelect)) !== 'text') {
            throw new Error(`${c.name}@${width}: 剪贴板不可用时无法手动复制创建提示`);
          }

          // 返回全景蓝图以便最终通用 SVG 检查通过
          await page.locator('#workspace-tabs [data-workspace="blueprint"]').click();
          await page.waitForSelector('.bw-module-card', { timeout: 5000 });
          await page.waitForTimeout(240);

          // 6) 桌面视口附加核验：壳层未实跑四层简报提示 + 真实漏测单门禁确认与防线唤醒 + blueprintDiff 演进看板不白屏
          if (width === 1000) {
            const diffPage = await context.newPage();
            const diffErrors = [];
            diffPage.on('pageerror', (err) => diffErrors.push(err.message));
            await diffPage.addInitScript((injectedDiff) => {
              let escapedStage = 'assess';
              window.__BW_RUNTIME__ = {
                mode: 'live',
                async request(reqPath, opts) {
                  const embedded = JSON.parse(
                    document.getElementById('statechart-ir-data').textContent || '{}',
                  );
                  const readyMod =
                    (embedded.ir?.modules || []).find((m) => m.ready)?.id ||
                    (embedded.ir?.modules || [])[0]?.id ||
                    'mod';
                  const makeEscapedWp = () =>
                    escapedStage === 'assess'
                      ? {
                          contractVersion: '1.0',
                          name: 'escaped-penny-tail',
                          title: '修复优惠券拆单分摊尾差',
                          kind: 'fix',
                          fixMode: 'escaped',
                          adapter: 'builtin',
                          location: '.boundwright/workpacks/items/escaped-penny-tail',
                          origin: { moduleIds: [readyMod], refs: [], summary: '联调暴露拆单余数丢失' },
                          stage: 'assess',
                          gates: { scope: null, spec: null },
                          gateStatus: { scope: 'pending', spec: 'pending' },
                          docs: { assess: true, spec: false, tasks: false },
                          progress: { tasksDone: 0, tasksTotal: 1 },
                          tasks: [{ text: '先复现红灯再修复尾差并沉淀防线', done: false }],
                          evidence: { red: [], green: [], regression: 'none' },
                          impactModuleIds: [readyMod],
                          assessSummary: '分摊余数归入末笔子单，登记代码级回归防线。',
                          specSummary: '',
                          blockers: ['漏测复盘待确认'],
                          executionRef: null,
                          resultDiff: null,
                          updatedAt: '2026-12-03T00:05:00Z',
                        }
                      : {
                          contractVersion: '1.0',
                          name: 'escaped-penny-tail',
                          title: '修复优惠券拆单分摊尾差',
                          kind: 'fix',
                          fixMode: 'escaped',
                          adapter: 'builtin',
                          location: '.boundwright/workpacks/items/escaped-penny-tail',
                          origin: { moduleIds: [readyMod], refs: [], summary: '联调暴露拆单余数丢失' },
                          stage: 'build',
                          gates: {
                            scope: { confirmedAt: '2026-12-03T00:06:00Z', by: 'e2e', digest: 'd-esc' },
                            spec: { confirmedAt: '2026-12-03T00:06:00Z', by: 'e2e', digest: 'd-esc' },
                          },
                          gateStatus: { scope: 'confirmed', spec: 'confirmed' },
                          docs: { assess: true, spec: false, tasks: true },
                          progress: { tasksDone: 0, tasksTotal: 1 },
                          tasks: [{ text: '先复现红灯再修复尾差并沉淀防线', done: false }],
                          evidence: {
                            red: [
                              {
                                testId: 'python3 -m unittest tests/test_pricing.py',
                                at: '2026-12-03T00:07:00Z',
                                exitCode: 1,
                                triggeredGuards: [
                                  {
                                    guardId: 'guard-orders-penny-tail',
                                    scenario: '3 件商品用券拆单退款出现尾差',
                                    reason: '分摊余数须归入末笔子单，防止出现负退款金额',
                                  },
                                ],
                              },
                            ],
                            green: [],
                            failingTestIds: ['python3 -m unittest tests/test_pricing.py'],
                            regression: 'failed',
                          },
                          impactModuleIds: [readyMod],
                          assessSummary: '分摊余数归入末笔子单，登记代码级回归防线。',
                          specSummary: '分摊余数归入末笔子单，登记代码级回归防线。',
                          blockers: ['有测试最近一次实跑未通过'],
                          executionRef: 'ACT-0043',
                          resultDiff: null,
                          updatedAt: '2026-12-03T00:08:00Z',
                        };

                  if (reqPath === '/api/workpacks/escaped-penny-tail/confirm' && opts?.method === 'POST') {
                    escapedStage = 'build';
                    return { status: 'ok', workpack: makeEscapedWp() };
                  }
                  if (reqPath === '/api/state') {
                    return {
                      workspace: '/suite/acme-web',
                      workspaces: [
                        {
                          path: '/suite/acme-web',
                          name: 'acme-web',
                          alias: 'acme-web',
                          branch: 'main',
                          groupId: 'acme',
                          groupName: 'Acme 协同组',
                          inCurrentGroup: true,
                        },
                        {
                          path: '/suite/acme-api',
                          name: 'acme-api',
                          alias: 'acme-api',
                          branch: 'feat/v2',
                          groupId: 'acme',
                          groupName: 'Acme 协同组',
                          inCurrentGroup: true,
                        },
                        {
                          path: '/other/blog',
                          name: 'blog',
                          branch: 'main',
                          inCurrentGroup: false,
                        },
                      ],
                      payload: {
                        ...embedded,
                        workbench: {
                          ...(embedded.workbench || {}),
                          hardening: {
                            [readyMod]: {
                              mode: 'active-hardening',
                              lastRunPassed: false,
                              lastRunAt: '2026-12-03T00:00:00Z',
                              coreVerified: true,
                              shellStatus: 'unverified',
                              activeGuardCount: 2,
                            },
                          },
                          federation: {
                            contractVersion: '1.0',
                            repo: 'acme-web',
                            group: {
                              groupId: 'acme',
                              name: 'Acme 协同组',
                              source: 'manifest',
                              memberCount: 2,
                            },
                            publishedContracts: [],
                            peerLinks: [
                              {
                                linkId: 'peer-e2e-api',
                                localModuleId: readyMod,
                                direction: 'consumes',
                                title: '调用后端核心接口',
                                peerRef: {
                                  repo: 'acme-api',
                                  moduleId: readyMod,
                                  contractId: 'core.v1',
                                },
                                status: 'RESOLVED',
                                targetWorkspacePath: '/suite/acme-api',
                              },
                              {
                                linkId: 'peer-e2e-missing',
                                localModuleId: readyMod,
                                direction: 'consumes',
                                title: '调用冷备归档仓',
                                peerRef: {
                                  repo: 'cold-vault',
                                  moduleId: 'archive',
                                },
                                status: 'UNRESOLVED_PEER',
                                targetWorkspacePath: null,
                              },
                            ],
                            consumedByPeers: [],
                          },
                        },
                      },
                      gitSync: null,
                      intents: [],
                      workpacks: [
                        {
                          contractVersion: '1.0',
                          name: 'verify-diff-render',
                          title: '验证快照对比渲染不白屏',
                          kind: 'fix',
                          adapter: 'builtin',
                          location: '.boundwright/workpacks/items/verify-diff-render',
                          origin: { moduleIds: [readyMod], refs: [], summary: '验证演进看板容错与对比展示' },
                          stage: 'verify',
                          gates: {
                            scope: { confirmedAt: '2026-12-01T00:00:00Z', by: 'e2e', digest: 's1' },
                            spec: { confirmedAt: '2026-12-01T00:05:00Z', by: 'e2e', digest: 's2' },
                          },
                          gateStatus: { scope: 'confirmed', spec: 'confirmed' },
                          docs: { assess: true, spec: true, tasks: true },
                          progress: { tasksDone: 2, tasksTotal: 2 },
                          tasks: [
                            { text: '先写失败测试记录红灯', done: true },
                            { text: '完成修复并记录绿灯', done: true },
                          ],
                          evidence: {
                            red: [{ testId: 't1', at: '2026-12-01T00:10:00Z', exitCode: 1 }],
                            green: [{ testId: 't1', at: '2026-12-01T00:20:00Z', exitCode: 0 }],
                            regression: 'passed',
                          },
                          impactModuleIds: [readyMod],
                          specSummary: '修复状态流转偏差并验证无回退',
                          executionRef: 'ACT-0042',
                          resultDiff: injectedDiff,
                          updatedAt: '2026-12-01T00:25:00Z',
                        },
                        makeEscapedWp(),
                      ],
                      recentEvents: [],
                      blueprintDiff: injectedDiff,
                      capabilities: {
                        mode: 'live',
                        canLaunchConversation: false,
                        hostKind: 'generic',
                      },
                    };
                  }
                  return {};
                },
                async switchWorkspace(nextWs, opts) {
                  const embedded = JSON.parse(
                    document.getElementById('statechart-ir-data')?.textContent || '{}',
                  );
                  const nextWorkspaces = [
                    {
                      path: '/suite/acme-web',
                      name: 'acme-web',
                      alias: 'acme-web',
                      branch: 'main',
                      groupId: 'acme',
                      groupName: 'Acme 协同组',
                      inCurrentGroup: true,
                    },
                    {
                      path: '/suite/acme-api',
                      name: 'acme-api',
                      alias: 'acme-api',
                      branch: 'feat/v2',
                      groupId: 'acme',
                      groupName: 'Acme 协同组',
                      inCurrentGroup: true,
                    },
                  ];
                  const matched = nextWorkspaces.find(
                    (w) => w.path === nextWs || w.alias === nextWs,
                  );
                  const urlWs = (matched && matched.alias) || nextWs;
                  const u = new window.URL(window.location.href);
                  u.searchParams.set('ws', urlWs);
                  if (opts && opts.moduleId) {
                    u.searchParams.set('module', String(opts.moduleId));
                  } else {
                    u.searchParams.delete('module');
                  }
                  window.history.replaceState(null, '', u.pathname + u.search + u.hash);
                  window.__bwSwitchedTo = { ws: nextWs, urlWs, opts };
                  return {
                    workspace: (matched && matched.path) || nextWs,
                    workspaces: nextWorkspaces,
                    payload: {
                      ...embedded,
                      ir: {
                        ...embedded.ir,
                        project: { id: 'acme-api', name: 'Acme API 后端' },
                      },
                    },
                    gitSync: null,
                    intents: [],
                    workpacks: [],
                    recentEvents: [],
                    blueprintDiff: null,
                    capabilities: {
                      mode: 'live',
                      canLaunchConversation: false,
                      hostKind: 'generic',
                    },
                  };
                },
                subscribe() {
                  return () => {};
                },
              };
            }, sampleDiff);

            await diffPage.goto('file://' + c.inspector, { waitUntil: 'load' });
            await diffPage.waitForSelector('#blueprint-view', { timeout: 8000 });
            const badgeCount = await diffPage.locator('[data-workboard-count]').innerText();
            if (badgeCount.trim() !== '2') {
              throw new Error(`${c.name}: 有 2 个进行中工作包时演进看板计数应为 2，实际为 ${badgeCount}`);
            }

            // 校验纯核单测已过但跨模块/壳层未实跑时：模块保持「规则已理清」并在四层简报提示壳层风险与防线计数
            const targetModId = await diffPage.evaluate(() => {
              const raw = JSON.parse(document.getElementById('statechart-ir-data').textContent || '{}');
              return (
                (raw.ir?.modules || []).find((m) => m.ready)?.id ||
                (raw.ir?.modules || [])[0]?.id ||
                ''
              );
            });
            await diffPage.locator(`.bw-module-card[data-id="${targetModId}"]`).click({ force: true });
            await diffPage.waitForSelector('#inspector-drawer [data-brief-layer="hardening"]', { timeout: 4000 });
            const hardeningLayerText = await diffPage
              .locator('#inspector-drawer [data-brief-layer="hardening"]')
              .innerText();
            if (
              !hardeningLayerText.includes('规则已理清') ||
              !hardeningLayerText.includes('核心逻辑单测已通过，但跨模块契约或外部环境验证尚未实跑') ||
              !hardeningLayerText.includes('已沉淀 2 条历史回归防线')
            ) {
              throw new Error(`${c.name}: 壳层未实跑模块简报风险或防线计数提示缺失: ${hardeningLayerText}`);
            }

            await diffPage.locator('#workspace-tabs [data-workspace="workboard"]').click();
            await diffPage.waitForSelector('#blueprint-diff-banner', { timeout: 4000 });
            await diffPage.waitForSelector('#workpack-detail', { timeout: 4000 });
            const liveGuide = diffPage.locator('[data-workpack-create-guide]');
            const liveGuideText = await liveGuide.innerText();
            if (!liveGuideText.includes('/bw-workpack') ||
                (await diffPage.locator('[data-new-workpack-form]').count()) !== 0) {
              throw new Error(`${c.name}: 有工作包时看板缺少 Agent 创建指令`);
            }
            await diffPage.evaluate(() => {
              Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: { writeText: async (text) => { window.__bwCopiedPrompt = text; } },
              });
            });
            await liveGuide.locator('[data-action="copy-workpack-create-prompt"]').click();
            const copiedPrompt = await diffPage.evaluate(() => window.__bwCopiedPrompt);
            if (copiedPrompt !== '/bw-workpack' || copiedPrompt !== await liveGuide.locator('code').innerText()) {
              throw new Error(`${c.name}: 创建指令的复制内容必须为 /bw-workpack`);
            }
            const wbText = await diffPage.locator('#workboard-view').innerText();
            if (!wbText.includes('消除') || !wbText.includes('偏差') || wbText.includes('ACT-0042')) {
              throw new Error(`${c.name}: 演进看板快照对比摘要或零自证渲染不符合预期`);
            }

            // 选中真实漏测工作包 -> 验证单门禁「确认复盘并开工」直达测试与施工，并展示红灯唤醒防线原因
            await diffPage.locator('[data-workpack-item="escaped-penny-tail"]').click();
            await diffPage.waitForSelector('[data-fix-mode-badge]', { timeout: 3000 });
            const confirmBtnText = await diffPage.locator('[data-action="confirm-gate"]').innerText();
            if (confirmBtnText.trim() !== '确认复盘并开工') {
              throw new Error(`${c.name}: 真实漏测单门禁按钮文案应为「确认复盘并开工」，实际为 ${confirmBtnText}`);
            }
            await diffPage.locator('[data-action="confirm-gate"]').click();
            await diffPage.waitForSelector('[data-triggered-guards]', { timeout: 3000 });
            const guardWakeText = await diffPage.locator('[data-triggered-guards]').innerText();
            if (
              !guardWakeText.includes('触发场景：3 件商品用券拆单退款出现尾差') ||
              !guardWakeText.includes('防护原因：分摊余数须归入末笔子单') ||
              guardWakeText.includes('guard-orders-penny-tail')
            ) {
              throw new Error(`${c.name}: 红灯唤醒防线展示或零自证过滤异常: ${guardWakeText}`);
            }

            if ((await diffPage.locator('[data-view-error]').count()) > 0 || diffErrors.length > 0) {
              throw new Error(`${c.name}: 打开带 blueprintDiff 的演进看板发生异常: ${diffErrors.join('; ')}`);
            }
            await diffPage.screenshot({
              path: path.join(args.output, `${c.name}-inspector-1000-workboard.png`),
              fullPage: true,
            });

            // 验证在线模式下顶栏项目组切换器（点击项目名展开自定义下拉列表）与全景蓝图 L0 跨仓契约一键定位目标仓库模块
            const switcherCount = await diffPage.locator('[data-project-switcher]').count();
            if (switcherCount !== 1) {
              throw new Error(`${c.name}: live 模式下多项目切换器未展示`);
            }
            await diffPage.locator('[data-project-switcher]').click();
            await diffPage.waitForSelector('[data-project-switcher-menu]', { timeout: 3000 });
            const groupLabels = await diffPage
              .locator('[data-project-switcher-menu] [data-switcher-group]')
              .evaluateAll((els) => els.map((e) => e.getAttribute('data-switcher-group')));
            if (
              !groupLabels.includes('当前仓库组 · Acme 协同组') ||
              !groupLabels.includes('其他已注册项目')
            ) {
              throw new Error(`${c.name}: 项目切换器分组标签异常: ${groupLabels.join(', ')}`);
            }
            await diffPage.keyboard.press('Escape');
            await diffPage.locator('#workspace-tabs [data-workspace="blueprint"]').click();
            await diffPage.waitForSelector('[data-federation-strip]', { timeout: 3000 });
            const fedStripText = await diffPage.locator('[data-federation-strip]').innerText();
            if (!fedStripText.includes('本地未检出') || !fedStripText.includes('acme-api')) {
              throw new Error(`${c.name}: L0 跨仓契约条缺少已关联或未检出降级提示: ${fedStripText}`);
            }
            await diffPage.locator('[data-federation-strip] [data-peer-jump]').first().click();
            await diffPage.waitForSelector('[data-action="back-to-panorama"]', { timeout: 3000 });
            const switchedTitle = await diffPage.locator('[data-project-title]').innerText();
            if (switchedTitle.trim() !== 'Acme API 后端') {
              throw new Error(`${c.name}: 跨仓跳转后顶栏项目标题未更新为 Acme API 后端，实际为 ${switchedTitle}`);
            }
            const switchedSearch = await diffPage.evaluate(() => window.location.search);
            const switchedParams = new URLSearchParams(switchedSearch);
            if (switchedParams.get('ws') !== 'acme-api' || !switchedParams.get('module')) {
              throw new Error(`${c.name}: 跨仓跳转后 URL 查询串未写入逻辑别名 ?ws=acme-api&module=...，实际为 ${switchedSearch}`);
            }

            await diffPage.close();
          }

          interaction = {
            fullWidthStagePx: Math.round(stageWidth),
            filterPreservesCounts: true,
            offlinePromptVerified,
            pureRuleNodeCount,
          };
        } else {
          const indexMdPath = path.join(path.dirname(c.inspector), 'index.md');
          if (fs.existsSync(indexMdPath)) {
            const indexMd = fs.readFileSync(indexMdPath, 'utf-8');
            if (!indexMd.includes('## 设计脉络导读（需求 → 方案 → 设计 → 实现）')) {
              throw new Error(`${c.name}@${width} (js=false): 同目录文本轨 index.md 缺少设计脉络导读章节`);
            }
          }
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
