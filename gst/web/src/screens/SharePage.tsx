import { useEffect, useState } from 'react';
import { api, type Report } from '../api';
import { ReportBody, StatusCard } from '../components';
import { periodLabel, shortDate } from '../format';
import { t } from '../i18n';

/** Public read-only page for a share link. No sign-in; PDF and Excel only (never the raw registers). */
export default function SharePage({ token }: { token: string }) {
  const [data, setData] = useState<{ business_name: string; gstin: string; expires_at: string; report: Report } | null>(null);
  const [gone, setGone] = useState(false);
  useEffect(() => { api.shared(token).then(setData).catch(() => setGone(true)); }, [token]);

  if (gone) return <div className="card"><p>{t('share.expired')}</p></div>;
  if (!data) return <p className="muted">{t('common.loading')}</p>;
  const r = data.report;
  return (
    <>
      <div className="topbar"><h1>{data.business_name}</h1></div>
      <p className="muted small">GSTIN {data.gstin}</p>
      <h2>{t('share.title', { period: periodLabel(r.period) })}</h2>
      <p className="muted small">{t('share.readonly', { name: data.business_name, date: shortDate(data.expires_at.slice(0, 10)) })}</p>
      <StatusCard report={r} />
      <div className="row">
        <a className="btn secondary" href={`/api/v1/share/${token}/report.pdf`}>{t('dl.pdf')}</a>
        <a className="btn secondary" href={`/api/v1/share/${token}/report.xlsx`}>{t('dl.xlsx')}</a>
      </div>
      <ReportBody report={r} />
      <div className="card">
        <h2>{t('month.returns')}</h2>
        {r.findings.filter((f) => f.code === 'C6_FILING_STATUS').map((f, i) => <div key={i} className={`ret-line ${f.light}`}>{f.text}</div>)}
      </div>
    </>
  );
}
