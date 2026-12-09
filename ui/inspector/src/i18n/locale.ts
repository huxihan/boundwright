import { useSyncExternalStore } from 'react';

export type Locale = 'zh' | 'en';

const STORAGE_KEY = 'boundwright.locale';

function normalizeLocale(raw: string | null | undefined): Locale | null {
  if (!raw) return null;
  const lower = raw.trim().toLowerCase();
  if (lower === 'en' || lower.startsWith('en-') || lower.startsWith('en_')) return 'en';
  if (lower === 'zh' || lower.startsWith('zh-') || lower.startsWith('zh_')) return 'zh';
  return null;
}

export function detectInitialLocale(): Locale {
  if (typeof window === 'undefined') return 'zh';
  try {
    const params = new URLSearchParams(window.location?.search || '');
    const fromQuery = normalizeLocale(params.get('lang') || params.get('locale'));
    if (fromQuery) return fromQuery;
  } catch {
    // ignore URL parsing errors
  }
  try {
    const fromStorage = normalizeLocale(window.localStorage?.getItem(STORAGE_KEY));
    if (fromStorage) return fromStorage;
  } catch {
    // ignore storage access errors in sandboxed iframes
  }
  try {
    const fromNavigator = normalizeLocale(window.navigator?.language);
    if (fromNavigator) return fromNavigator;
  } catch {
    // ignore navigator access errors
  }
  return 'zh';
}

let currentLocale: Locale = detectInitialLocale();
const listeners = new Set<() => void>();

function syncDocumentLang(locale: Locale) {
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = locale === 'en' ? 'en' : 'zh-CN';
  }
}

syncDocumentLang(currentLocale);

export function getLocale(): Locale {
  return currentLocale;
}

export function setLocale(next: Locale): void {
  if (next === currentLocale) return;
  currentLocale = next;
  syncDocumentLang(next);
  if (typeof window !== 'undefined') {
    try {
      window.localStorage?.setItem(STORAGE_KEY, next);
    } catch {
      // ignore storage write errors in sandboxed iframes
    }
  }
  for (const listener of listeners) {
    listener();
  }
}

export function subscribeLocale(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function isEn(locale?: Locale): boolean {
  return (locale ?? currentLocale) === 'en';
}

export function tx(zh: string, en: string, locale?: Locale): string {
  return isEn(locale) ? en : zh;
}

export function useLocale(): Locale {
  return useSyncExternalStore(subscribeLocale, getLocale, getLocale);
}

export function useI18n() {
  const locale = useLocale();
  return {
    locale,
    isEn: locale === 'en',
    setLocale,
    tx: (zh: string, en: string) => (locale === 'en' ? en : zh),
  };
}
