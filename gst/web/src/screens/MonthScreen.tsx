import { useEffect, useRef, useState } from 'react';
import { ApiError, api, downloadUrl, type BusinessProfile, type MonthDetail, type ReturnStatus, type UploadView } from '../api';
import { ReportBody, StatusCard } from '../components';
import { periodLabel } from '../format';
import { t } from '../i18n';
import { go, type Scope } from '../router';
import SendToCa from './SendToCa';

export { StatusCard } from '../components';

function ReturnRow({ period, r, onChange }: { period: string; r: ReturnStatus; onChange: (rs: ReturnStatus[]) => void }) {
  const [date, setDate] = useState(r.filed_on ?? '');
  const filed = r.filed_on !== null;
  return (
    <div className="input-row" style={{ flexWrap: 'wrap' }}>
      <div style={{ flex: '1 1 100%' }}>
        <div className={`ret-line ${r.light}`}>{r.text}</div>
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

export default function MonthScreen({ period, scope }: { period: string; scope: Scope }) {
  const [m, setM] = useState<MonthDetail | null>(null);
  const [biz, setBiz] = useState<BusinessProfile | null>(null);
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const pickKind = useRef('');

  const load = () => api.month(period).then(setM);
  useEffect(() => { load(); api.business().then(setBiz).catch(() => undefined); }, [period, scope.demo, scope.client]);
  useEffect(() => { if (toast) { const id = setTimeout(() => setToast(''), 4000); return () => clearTimeout(id); } }, [toast]);
  if (!m) return <p className="muted">{t('common.loading')}</p>;

  const owner = m.role === 'owner';
  const byKind = Object.fromEntries(m.uploads.map((u) => [u.kind, u]));
  const pick = (kind: string) => { pickKind.current = kind; fileInput.current?.click(); };
  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const up = await api.upload(period, pickKind.current, file);
      if (up.status === 'needs_mapping') go(`month/${period}/upload/${up.id}`, scope);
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
  const mapAction = (u?: UploadView) => (u?.status === 'needs_mapping' ? { text: t('input.needs_mapping'), run: () => go(`month/${period}/upload/${u.id}`, scope) } : undefined);

  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => go('board', scope)}>← {t('common.back')}</button>
        <h1>{periodLabel(period)}</h1>
        <span />
      </div>

      <StatusCard report={m.report} />
      {owner ? (
        <button className="btn ca" onClick={() => setSending(true)}>📤 {t('month.send_to_ca')}</button>
      ) : m.report && (
        <div className="row">
          <a className="btn secondary" href={downloadUrl(`/months/${period}/report.pdf`)}>{t('dl.pdf')}</a>
          <a className="btn secondary" href={downloadUrl(`/months/${period}/bundle.zip`)}>{t('dl.zip')}</a>
        </div>
      )}

      {m.report && <ReportBody report={m.report} />}

      <div className="card">
        <h2>{t('month.returns')}</h2>
        {m.returns.map((r) => <ReturnRow key={`${r.return_type}-${r.filed_on}`} period={period} r={r} onChange={(returns) => setM({ ...m, returns })} />)}
      </div>

      {owner && (
        <div className="card">
          <h2>{t('month.inputs')}</h2>
          <p className="muted small">{t('input.hint.files')}</p>
          <InputRow label={t('input.purchase_register')} upload={byKind.purchase_register} onPick={() => pick('purchase_register')} action={mapAction(byKind.purchase_register)} />
          <InputRow label={t('input.sales_register')} upload={byKind.sales_register} onPick={() => pick('sales_register')} action={mapAction(byKind.sales_register)} />
          <InputRow label={t('input.gstr2b')} upload={byKind.gstr2b} onPick={() => pick('gstr2b')} disabled={!m.allow_test_2b && !byKind.gstr2b}
            note={m.allow_test_2b ? t('input.gstr2b_test') : t('input.gstr2b_soon')} />
          <InputRow label={t('input.gstr3b')} note={figuresSet ? '✓' : t('input.missing')}
            action={{ text: figuresSet ? t('input.edit') : t('input.type'), run: () => go(`month/${period}/figures`, scope) }} />
          <button className="btn primary" disabled={busy} onClick={runCheck}>{busy ? t('common.loading') : m.report ? t('month.recheck') : t('month.run_check')}</button>
        </div>
      )}

      {m.report && (
        <div className="row small" style={{ marginTop: 8 }}>
          <a className="link" href={downloadUrl(`/months/${period}/report.pdf`)}>{t('dl.pdf')}</a>
          <a className="link" href={downloadUrl(`/months/${period}/report.xlsx`)}>{t('dl.xlsx')}</a>
        </div>
      )}

      <input ref={fileInput} type="file" accept=".csv,.xlsx,.json,text/csv,application/json" hidden onChange={onFile} />
      {sending && <SendToCa period={period} hasReport={Boolean(m.report)} caEmail={biz?.ca_email ?? ''} caPhone={biz?.ca_phone ?? ''} onClose={() => setSending(false)} />}
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
