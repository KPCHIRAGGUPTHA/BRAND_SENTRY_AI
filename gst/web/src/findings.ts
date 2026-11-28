/** Display helpers. Sentences and explanations come from the API (single source in gst/text). */
import type { Finding, Report } from './api';

const RANK = { red: 0, yellow: 1, green: 2 } as const;

/** What to act on: everything except green filing lines, fix-now first, then in check order. */
export function problemFindings(r: Report): Finding[] {
  return r.findings
    .filter((f) => f.code !== 'C6_FILING_STATUS' || f.light !== 'green')
    .map((f, i) => ({ f, i }))
    .sort((a, b) => RANK[a.f.light] - RANK[b.f.light] || a.i - b.i)
    .map(({ f }) => f);
}
