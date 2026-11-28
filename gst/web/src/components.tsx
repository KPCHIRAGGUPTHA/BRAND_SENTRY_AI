/** Report pieces shared by the month screen and the read-only share page. */
import { useState } from 'react';
import type { Finding, Report } from './api';
import { problemFindings } from './findings';
import { inr, shortDate } from './format';
import { t } from './i18n';

const EMOJI = { red: '🔴', yellow: '🟡', green: '🟢', none: '⚪' } as const;

export function StatusCard({ report }: { report: Report | null }) {
  if (!report) {
    return (
      <section className="status none" aria-live="polite">
        <div className="light" aria-hidden>{EMOJI.none}</div>
        <div className="headline">{t('status.none')}</div>
      </section>
    );
  }
  const c = report.summary;
  return (
    <section className={`status ${report.overall}`} aria-live="polite">
      <div className="light" aria-hidden>{EMOJI[report.overall]}</div>
      <div className="headline">{t(`status.${report.overall}`)}</div>
      {(c.red > 0 || c.yellow > 0) && <div className="sub">{t('status.counts', { red: c.red, yellow: c.yellow })}</div>}
      {c.late_fee_paise > 0 && <div className="fee">{t('status.late_fee', { fee: inr(c.late_fee_paise) })}</div>}
      <div className="sub small">{t('status.checked_on', { when: shortDate(report.as_of) })}</div>
    </section>
  );
}

function Why({ f }: { f: Finding }) {
  const e = f.explanation;
  if (!e) return null;
  const c = e.citations[0];
  return (
    <details className="why">
      <summary>{t('f.why')}</summary>
      <p>{e.status === 'SUPPORTED' ? e.text : t('f.ask_ca')}</p>
      {e.status === 'SUPPORTED' && c && (
        <>
          <blockquote className="quote" aria-label={t('f.quote_label')}>{c.quote}</blockquote>
          <div className="small muted">
            {c.source_url ? <a href={c.source_url} target="_blank" rel="noreferrer">{t('f.source', { title: c.title })}</a> : t('f.source', { title: c.title })}
            {e.source === 'llm' && <> · {t('f.reworded')}</>}
          </div>
        </>
      )}
    </details>
  );
}

export function FindingCard({ f }: { f: Finding }) {
  const [copied, setCopied] = useState<number | null>(null);
  const docs = (f.items ?? []).flatMap((i) => (i.docs ? i.docs : [i.books ?? i]));
  return (
    <div className={`finding ${f.light}`}>
      <p>{f.text}</p>
      <Why f={f} />
      {f.code === 'C3_MISSING_IN_2B' && (f.items ?? []).map((g, n) => (
        <details key={g.supplier_gstin} open={n === 0}>
          <summary>{g.supplier_name || g.supplier_gstin} · {inr(g.tax_paise)}</summary>
          <div className="chase">{g.chase_text}</div>
          <button className="chip" onClick={async () => { await navigator.clipboard?.writeText(g.chase_text); setCopied(n); }}>
            {copied === n ? t('f.copied') : t('f.copy_message')}
          </button>
        </details>
      ))}
      {f.code !== 'C3_MISSING_IN_2B' && docs.length > 0 && (
        <details>
          <summary>{t('f.details')}</summary>
          {docs.map((d, n) => (
            <div className="doc" key={n}>
              {d.doc_number} · {shortDate(d.doc_date)} · {d.party_gstin || '—'} · {inr(Object.values(d.tax ?? {}).reduce((a: number, b: any) => a + Number(b), 0))}
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

export function ReportBody({ report }: { report: Report }) {
  const problems = problemFindings(report);
  return (
    <div className="card">
      <h2>{t('month.findings')}</h2>
      {problems.length === 0 ? <p>{t('month.no_findings')}</p> : problems.map((f, i) => <FindingCard key={`${f.code}-${i}`} f={f} />)}
      <h2 style={{ marginTop: 18 }}>{t('month.not_checked')}</h2>
      <ul className="notchecked">{report.not_checked.map((n) => <li key={n.id}>{n.text}</li>)}</ul>
    </div>
  );
}
