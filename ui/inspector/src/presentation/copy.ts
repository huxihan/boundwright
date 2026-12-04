/**
 * 零自证文案层：把模型 / 工具产出的长句截取为一句人话，剔除源码位置、内部编号、
 * 契约枚举名与「证明工具已校验」类套话。视图组件只展示经过本层处理的文字。
 */

const PATH_AND_LOCATION_PATTERNS: RegExp[] = [
  /[A-Za-z0-9_./-]+:\d+(?:-\d+)?/g,
  /(?:[A-Za-z0-9_.-]+\/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,6}\b/g,
  /\b[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*\/(?=[^A-Za-z0-9_.-]|$)/g,
  /\b[A-Za-z0-9_-]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|json|md|yaml|yml|toml|html|css|sh)\b/g,
];

/** 源码位置：`path/to/file.py:12`、`file.ts:3-8`、带扩展名的相对路径与以 `/` 结尾的目录路径。 */
export const CODE_REF_PATTERNS: RegExp[] = [
  /`[^`]*`/g,
  ...PATH_AND_LOCATION_PATTERNS,
];

/** 机器标识：需求 / 单元 / 意图单编号、`ref@版本`、`机#迁移`、提交哈希、契约枚举名与挡位代号。 */
export const INTERNAL_ID_PATTERNS: RegExp[] = [
  /\b(?:goal|unit|req|rule|scene|cand|input|claim|evidence|cluster|orphan|tr|sm|rationale|guard)[:-][A-Za-z0-9_.:-]+/gi,
  /\bACT-\d+\b/g,
  /\b[A-Za-z][A-Za-z0-9_-]*@\d+\b/g,
  /\b[A-Za-z0-9_-]+#[A-Za-z0-9_-]+\b/g,
  /\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b/g,
  /\b(?:VERIFIED|PLAN|DRIFT|GAP|FORBIDDEN|UNHANDLED_GAP|ORPHAN_IMPL|CLEANUP_PLANNED|UNIMPLEMENTED|ALIGNED|TRANSITION|NOT_APPLICABLE|ActionIntent|conflicts-intent|cleanup-planned|active-hardening|black-box-protected-zone)\b/g,
  /\bL[0-3]\b/g,
];

/** 工具自证套话：只证明工具完成了校验、对人没有信息量的说法。 */
export const SELF_PROOF_PATTERNS: RegExp[] = [
  /已?对齐\s*\d+\s*项断言/g,
  /(?:已|经)?(?:机械|确定性|自动化?)(?:核验|校验|对账|核对)(?:通过)?/g,
  /已(?:通过|完成)[^，。；,;]{0,12}(?:校验|核验|验证|对账)/g,
  /(?:严格)?(?:遵循|符合)[^，。；,;]{0,12}契约/g,
  /零伪造|绝不(?:编造|伪造)[^，。；,;]*|不编造[^，。；,;]*/g,
  /带回执的?/g,
  /确定性的?/g,
];

function applyAll(text: string, patterns: RegExp[]): string {
  return patterns.reduce((acc, re) => acc.replace(re, ' '), text);
}

function tidy(text: string): string {
  return text
    .replace(/[（(][\s，、；：,;:.·-]*[）)]/g, '')
    .replace(/「[\s，、；：,;:.·-]*」/g, '')
    .replace(/[ \t\u3000]+/g, ' ')
    .replace(/\s*([，。；：、！？,;:!?）)」])/g, '$1')
    .replace(/([（(「])\s+/g, '$1')
    .replace(/([，、；,;])\s*(?=[，、；。,;.])/g, '')
    .replace(/[，、；：,;:]+([。！？.!?])/g, '$1')
    .replace(/^[\s，。；：、,;:.·-]+/, '')
    .replace(/[\s，、；：,;:·-]+$/, '')
    .trim();
}

/** 脱去成对反引号但保留词面，并清理尾部截断遗留的未闭合半截反引号片段（如 `` `OR… ``）。 */
export function unwrapBackticksSafe(text: string): string {
  if (!text) return '';
  return text
    .replace(/`([^`\n]*)`/g, '$1')
    .replace(/`[A-Za-z0-9_./:-]*…\s*$/g, '…')
    .replace(/`[^\s`]*$/g, '')
    .replace(/`/g, '');
}

export function stripCodeRefs(text: string): string {
  const unwrapped = unwrapBackticksSafe(text || '');
  return tidy(applyAll(unwrapped, PATH_AND_LOCATION_PATTERNS));
}

export function stripInternalIds(text: string): string {
  return tidy(applyAll(text || '', INTERNAL_ID_PATTERNS));
}

export function stripSelfProof(text: string): string {
  return tidy(applyAll(text || '', SELF_PROOF_PATTERNS));
}

/** 截取第一句话，超长时以省略号收尾。 */
export function oneSentence(text: string, maxLen = 60): string {
  const raw = (text || '').trim();
  if (!raw) return '';
  const m = raw.match(/^[^。；;！!？?\n]+[。！？!?]?/);
  let first = (m ? m[0] : raw).trim().replace(/[，、；：,;:]$/, '');
  if (first.length > maxLen) first = first.slice(0, Math.max(1, maxLen - 1)).trimEnd() + '…';
  return first;
}

/** 完整清洗：剔除源码位置、内部编号与自证套话后截取一句话。 */
export function humanText(text: string | null | undefined, maxLen = 60): string {
  if (!text) return '';
  const cleaned = stripSelfProof(stripInternalIds(stripCodeRefs(text)));
  return oneSentence(cleaned, maxLen);
}

/** 测试与防御用：文本是否仍含机器标识、源码位置或自证套话。 */
export function containsMachineText(text: string): boolean {
  const all = [...CODE_REF_PATTERNS, ...INTERNAL_ID_PATTERNS, ...SELF_PROOF_PATTERNS];
  return all.some((re) => {
    re.lastIndex = 0;
    const hit = re.test(text);
    re.lastIndex = 0;
    return hit;
  });
}
