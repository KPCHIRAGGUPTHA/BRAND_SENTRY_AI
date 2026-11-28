import { useEffect, useState } from 'react';
import { api, type MonthRow } from '../api';
import { t } from '../i18n';
import { go, type Scope } from '../router';

export default function Board({ scope, onSignOut }: { scope: Scope; onSignOut: () => void }) {
  const [data, setData] = useState<{ business: { name: string }; months: MonthRow[] } | null>(null);
  useEffect(() => { api.months().then(setData); }, [scope.demo, scope.client]);
  if (!data) return <p className="muted">{t('common.loading')}</p>;
  const own = !scope.demo && !scope.client;

  return (
    <>
      <div className="topbar">
        <h1>{data.business.name}</h1>
        {own && (
          <span>
            <button className="link" onClick={() => go('settings')}>{t('board.settings')}</button>
            <button className="link" onClick={onSignOut}>{t('app.sign_out')}</button>
          </span>
        )}
      </div>
      <h2>{t(scope.client ? 'board.title_ca' : 'board.title')}</h2>
      {data.months.map((m) => (
        <button key={m.period} className="month" onClick={() => go(`month/${m.period}`, scope)} aria-label={`${m.label}: ${t(`status.${m.light}`)}`}>
          <span className={`dot ${m.light}`} aria-hidden />
          <span style={{ flex: 1 }}>
            <span className="title">{m.label}</span>
            {m.returns.map((r) => (
              <span key={r.return_type} className={`ret-line ${r.light}`} style={{ display: 'block' }}>{r.text}</span>
            ))}
            <span className="ret-line" style={{ display: 'block', marginTop: 4 }}>
              {m.last_check ? t('board.last_check', { light: t(`status.${m.last_check.overall}`) }) : t('board.no_check')}
            </span>
          </span>
        </button>
      ))}
      {own && (
        <button className="btn secondary" onClick={async () => { const r = await api.loadDemo(); go(`month/${r.period}`, true); }}>
          {t('board.try_demo')}
        </button>
      )}
    </>
  );
}
