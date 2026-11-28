import { useEffect, useRef, useState } from 'react';
import { ApiError, api, type Finding, type MonthDetail, type Report, type ReturnStatus, type UploadView } from '../api';
import { notCheckedLine, problemFindings, returnLine, sentence, summaryCounts } from '../findings';
import { inr, periodLabel, shortDate } from '../format';
import { t } from '../i18n';
import { go } from '../router';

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
  const c = summaryCounts(report);
  return (
    <section className={`status ${report.overall}`} aria-live="polite">
      <div className="light" aria-hidden>{EMOJI[report.overall]}</div>
      <div className="headline">{t(`status.${report.overall}`)}</div>
      {(c.red > 0 || c.yellow > 0) && <div className="sub">{t('status.counts', { red: c.red, yellow: c.yellow })}</div>}
      {c.lateFee > 0 && <div className="fee">{t('status.late_fee', { fee: inr(c.lateFee) })}</div>}
      <div className="sub small">{t('status.checked_on', { when: shortDate(report.as_of) })}</div>
    </section>
  );
}

function FindingCard({ f }: { f: Finding }) {
  const [copied, setCopied] = useState<number | null>(null);
  const docs = (f.items ?? []).flatMap((i) => (i.docs ? i.docs : [i.books ?? i]));
  return (
    <div className={`finding ${f.light}`}>
      <p>{sentence(f)}</p>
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

function ReturnRow({ period, r, onChange }: { period: string; r: ReturnStatus; onChange: (rs: ReturnStatus[]) => void }) {
  const [date, setDate] = useState(r.filed_on ?? '');
  const filed = r.filed_on !== null;
  return (
    <div className="input-row" style={{ flexWrap: 'wrap' }}>
      <div style={{ flex: '1 1 100%' }}>
        <div className={`ret-line ${r.light}`}>{returnLine(r, r.return_type)}</div>
      </div>
      {filed ? (
        <button className="chip" onClick={async () => onChange((await api.setFiled(period, r.return_type, { filed: false })).returns)}>{t('ret.mark_unfiled')}</button>
      ) : (
        <div style={{ flex: '1 1 100%', display: 'grid', gap: 8 }}>
          <input type="date" aria-label={`${t(`ret.${r.return_type}`)} ${t('ret.filed_on')}`} value={date} onChange={(e) => setDate(e.target.value)} />
          <button className="chip" onClick={async () => onChange((await api.setFiled(period, r.return_type, { filed: true, filed_on: date || undefined })).returns)}>
            {t('ret.mark_filed')}
          </button>
        </div>
      )}
    </div>
  );
}

function InputRow({ label, upload, onPick, action, disabled, note }: {
  label: string; upload?: UploadView; onPick?: () => void; action?: { text: string; run: () => void }; disabled?: boolean; note?: string;
}) {
  let state = t('input.missing');
  if (upload?.status === 'ready' && upload.summary) {
    state = upload.summary.error_count
      ? t('input.ready_issues', { documents: upload.summary.documents, errors: upload.summary.error_count })
      : t('input.ready', { documents: upload.summary.documents });
  } else if (upload?.status === 'needs_mapping') state = t('input.needs_mapping');
  return (
    <div className="input-row">
      <div>
        <div className="name">{label}</div>
        <div className="state">{upload ? `${upload.filename} · ${state}` : note ?? state}</div>
      </div>
      {action ? (
        <button className={`chip ${upload?.status === 'needs_mapping' ? 'warn' : ''}`} disabled={disabled} onClick={action.run}>{action.text}</button>
      ) : (
        <button className="chip" disabled={disabled} onClick={onPick}>{upload ? t('input.replace') : t('input.upload')}</button>
      )}
    </div>
  );
}

export default function MonthScreen({ period, demo }: { period: string; demo: boolean }) {
  const [m, setM] = useState<MonthDetail | null>(null);
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const pickKind = useRef('');

  const load = () => api.month(period).then(setM);
  useEffect(() => { load(); }, [period, demo]);
  useEffect(() => { if (toast) { const id = setTimeout(() => setToast(''), 4000); return () => clearTimeout(id); } }, [toast]);
  if (!m) return <p className="muted">{t('common.loading')}</p>;

  const byKind = Object.fromEntries(m.uploads.map((u) => [u.kind, u]));
  const pick = (kind: string) => { pickKind.current = kind; fileInput.current?.click(); };
  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const up = await api.upload(period, pickKind.current, file);
      if (up.status === 'needs_mapping') go(`month/${period}/upload/${up.id}`, demo);
      else load();
    } catch (err) {
      setToast(err instanceof ApiError ? t(`input.err.${err.detail}`) : t('common.error'));
    }
  };
  const runCheck = async () => {
    setBusy(true);
    try { await api.check(period); await load(); window.scrollTo({ top: 0, behavior: 'smooth' }); }
    catch (err) { setToast(err instanceof ApiError && err.detail === 'uploads_need_mapping' ? t('input.needs_mapping') : t('common.error')); }
    finally { setBusy(false); }
  };
  const figuresSet = Boolean(m.figures.gstr3b);
  const problems = m.report ? problemFindings(m.report) : [];

  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => go('board', demo)}>← {t('common.back')}</button>
        <h1>{periodLabel(period)}</h1>
        <span />
      </div>

      <StatusCard report={m.report} />
      <button className="btn ca" onClick={() => setToast(t('month.send_to_ca_soon'))}>📤 {t('month.send_to_ca')}</button>

      {m.report && (
        <div className="card">
          <h2>{t('month.findings')}</h2>
          {problems.length === 0 ? <p>{t('month.no_findings')}</p> : problems.map((f, i) => <FindingCard key={`${f.code}-${i}`} f={f} />)}
          <h2 style={{ marginTop: 18 }}>{t('month.not_checked')}</h2>
          <ul className="notchecked">{m.report.not_checked.map((n) => <li key={n.id}>{notCheckedLine(n)}</li>)}</ul>
        </div>
      )}

      <div className="card">
        <h2>{t('month.returns')}</h2>
        {m.returns.map((r) => <ReturnRow key={`${r.return_type}-${r.filed_on}`} period={period} r={r} onChange={(returns) => setM({ ...m, returns })} />)}
      </div>

      <div className="card">
        <h2>{t('month.inputs')}</h2>
        <p className="muted small">{t('input.hint.files')}</p>
        <InputRow label={t('input.purchase_register')} upload={byKind.purchase_register} onPick={() => pick('purchase_register')}
          action={byKind.purchase_register?.status === 'needs_mapping' ? { text: t('input.needs_mapping'), run: () => go(`month/${period}/upload/${byKind.purchase_register.id}`, demo) } : undefined} />
        <InputRow label={t('input.sales_register')} upload={byKind.sales_register} onPick={() => pick('sales_register')}
          action={byKind.sales_register?.status === 'needs_mapping' ? { text: t('input.needs_mapping'), run: () => go(`month/${period}/upload/${byKind.sales_register.id}`, demo) } : undefined} />
        <InputRow label={t('input.gstr2b')} upload={byKind.gstr2b} onPick={() => pick('gstr2b')} disabled={!m.allow_test_2b && !byKind.gstr2b}
          note={m.allow_test_2b ? t('input.gstr2b_test') : t('input.gstr2b_soon')} />
        <InputRow label={t('input.gstr3b')} note={figuresSet ? '✓' : t('input.missing')}
          action={{ text: figuresSet ? t('input.edit') : t('input.type'), run: () => go(`month/${period}/figures`, demo) }} />
        <button className="btn primary" disabled={busy} onClick={runCheck}>{busy ? t('common.loading') : m.report ? t('month.recheck') : t('month.run_check')}</button>
      </div>

      <input ref={fileInput} type="file" accept=".csv,.xlsx,.json,text/csv,application/json" hidden onChange={onFile} />
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
