import { useEffect, useState } from 'react';
import { api, type MonthRow } from '../api';
import { go } from '../router';
import { returnLine } from '../findings';
import { t } from '../i18n';

export default function Board({ demo, onSignOut }: { demo: boolean; onSignOut: () => void }) {
  const [data, setData] = useState<{ business: { name: string }; months: MonthRow[] } | null>(null);
  useEffect(() => { api.months().then(setData); }, [demo]);
  if (!data) return <p className="muted">{t('common.loading')}</p>;

  return (
    <>
      <div className="topbar">
        <h1>{data.business.name}</h1>
        {!demo && <button className="link" onClick={onSignOut}>{t('app.sign_out')}</button>}
      </div>
      <h2>{t('board.title')}</h2>
      {data.months.map((m) => (
        <button key={m.period} className="month" onClick={() => go(`month/${m.period}`, demo)} aria-label={`${m.label}: ${t(`status.${m.light}`)}`}>
          <span className={`dot ${m.light}`} aria-hidden />
          <span style={{ flex: 1 }}>
            <span className="title">{m.label}</span>
            {m.returns.map((r) => (
              <span key={r.return_type} className={`ret-line ${r.light}`} style={{ display: 'block' }}>{returnLine(r, r.return_type)}</span>
            ))}
            <span className="ret-line" style={{ display: 'block', marginTop: 4 }}>
              {m.last_check ? t('board.last_check', { light: t(`status.${m.last_check.overall}`) }) : t('board.no_check')}
            </span>
          </span>
        </button>
      ))}
      {!demo && (
        <button className="btn secondary" onClick={async () => { const r = await api.loadDemo(); go(`month/${r.period}`, true); }}>
          {t('board.try_demo')}
        </button>
      )}
    </>
  );
}
