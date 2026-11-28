import { useState } from 'react';
import { api } from '../api';
import { go } from '../router';
import { t } from '../i18n';

export default function Welcome() {
  const [busy, setBusy] = useState(false);
  const tryDemo = async () => {
    setBusy(true);
    try {
      const r = await api.loadDemo();
      go(`month/${r.period}`, true);
    } finally { setBusy(false); }
  };
  return (
    <>
      <div className="topbar"><h1 className="brand">{t('app.name')}</h1></div>
      <h2>{t('welcome.title')}</h2>
      <div className="card">
        <h2>{t('welcome.demo_title')}</h2>
        <p className="muted">{t('welcome.demo_body')}</p>
        <button className="btn primary" disabled={busy} onClick={tryDemo}>{busy ? t('common.loading') : t('welcome.demo_button')}</button>
      </div>
      <div className="card">
        <h2>{t('welcome.own_title')}</h2>
        <button className="btn secondary" onClick={() => go('board')}>{t('welcome.own_button')}</button>
      </div>
    </>
  );
}
