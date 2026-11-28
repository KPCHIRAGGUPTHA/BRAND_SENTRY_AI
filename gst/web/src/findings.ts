/** Turns report findings into plain sentences. Numbers come only from the rules engine's report. */
import type { Finding, NotChecked, Report, ReturnStatus } from './api';
import { inr, shortDate } from './format';
import { t } from './i18n';

const HEAD_LABEL: Record<string, string> = { IGST: 'IGST', 'CGST+SGST': 'CGST + SGST' };

function count(f: Finding): number {
  if (f.code === 'C3_MISSING_IN_2B') return (f.items ?? []).reduce((n, i) => n + (i.docs?.length ?? 0), 0);
  return f.items?.length ?? 0;
}

export function sentence(f: Finding): string {
  const facts = f.facts ?? {};
  const base = {
    amount: inr(f.amount_paise),
    count: count(f),
    source: facts.source ? t(`f.source.${facts.source}`) : '',
  };
  switch (f.code) {
    case 'C2_EXCESS_ITC': {
      const main = t('f.C2_EXCESS_ITC', base);
      return facts.interest_if_utilised_paise ? `${main} ${t('f.C2_EXCESS_ITC.interest', { interest: inr(facts.interest_if_utilised_paise) })}` : main;
    }
    case 'C6_FILING_STATUS':
      return returnLine(facts as unknown as ReturnStatus, facts.return_type);
    case 'C6_TIME_BAR':
      return facts.portal_blocking
        ? t('f.C6_TIME_BAR.blocked', { return: t(`ret.${facts.return_type}`) })
        : t('f.C6_TIME_BAR', { return: t(`ret.${facts.return_type}`), date: shortDate(facts.last_day_to_file) });
    case 'C7_OUTWARD_HEAD_MISMATCH':
      return t(`f.${f.code}`, { ...base, source_head: HEAD_LABEL[facts.source_head] ?? facts.source_head, reported: HEAD_LABEL[facts.reported_in_3b_as] ?? facts.reported_in_3b_as });
    case 'C7_ITC_HEAD_MISMATCH':
      return t(`f.${f.code}`, { ...base, claimed: HEAD_LABEL[facts.claimed_in_3b_as] ?? facts.claimed_in_3b_as, in_2b: HEAD_LABEL[facts.head_in_2b] ?? facts.head_in_2b });
    default:
      return t(`f.${f.code}`, base);
  }
}

export function returnLine(r: Pick<ReturnStatus, 'state' | 'filed_on' | 'due_date' | 'days_late' | 'days_left' | 'late_fee_paise'>, rtype: string): string {
  const detail = t(`ret.state.${r.state}`, {
    filed_on: shortDate(r.filed_on), due_date: shortDate(r.due_date), days_late: r.days_late,
    days_left: r.days_left ?? 0, fee: inr(r.late_fee_paise ?? 0),
  });
  return `${t(`ret.${rtype}`)}: ${detail}`;
}

export function notCheckedLine(n: NotChecked): string {
  const what = t(`nc.what.${n.id}`);
  if (n.reason === 'not_in_v1') return t('nc.not_in_v1', { what });
  const inputs = (n.upload ?? []).map((u) => t(`nc.input.${u}`)).join(t('nc.and'));
  return t('nc.missing', { what, inputs });
}

/** Findings shown in the "What we found" list: everything except routine filing-status lines. */
export function problemFindings(r: Report): Finding[] {
  const rank = { red: 0, yellow: 1, green: 2 } as const;
  return r.findings
    .filter((f) => f.code !== 'C6_FILING_STATUS' || f.light !== 'green')
    .map((f, i) => ({ f, i }))
    .sort((a, b) => rank[a.f.light] - rank[b.f.light] || a.i - b.i)  // fix-now first, then in check order
    .map(({ f }) => f);
}

export function summaryCounts(r: Report) {
  const list = problemFindings(r);
  const lateFee = r.findings.filter((f) => f.code === 'C6_FILING_STATUS').reduce((n, f) => n + (f.facts?.late_fee_paise ?? 0), 0);
  return { red: list.filter((f) => f.light === 'red').length, yellow: list.filter((f) => f.light === 'yellow').length, lateFee };
}
