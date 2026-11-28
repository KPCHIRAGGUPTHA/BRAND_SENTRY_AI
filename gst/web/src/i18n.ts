import en from './strings/en.json';
import kn from './strings/kn.json';
import hi from './strings/hi.json';

type Strings = Record<string, string>;
const TABLES: Record<string, Strings> = { en, kn, hi };
let locale = 'en';

export function setLocale(next: string) {
  locale = TABLES[next] ? next : 'en';
}

/** Translated string with {placeholders}. Missing keys fall back to English, then to the key itself. */
export function t(key: string, params: Record<string, string | number> = {}): string {
  const template = TABLES[locale][key] ?? (en as Strings)[key] ?? key;
  return template.replace(/\{(\w+(?:\|\w+)?)\}/g, (_, name: string) =>
    params[name] !== undefined ? String(params[name]) : `{${name}}`,
  );
}

export function has(key: string): boolean {
  return key in (TABLES[locale] as Strings) || key in (en as Strings);
}
