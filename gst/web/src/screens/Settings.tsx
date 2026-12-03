import { useEffect, useState } from 'react';
import { ApiError, api, type BusinessProfile, type CaLinkState } from '../api';
import { shortDate } from '../format';
import { t } from '../i18n';
import { go } from '../router';
import WhatsAppOptIn from './WhatsAppOptIn';

function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const [typed, setTyped] = useState('');
  const [error, setError] = useState('');
  return (
    <div className="card danger">
      <h2>{t('delete.title')}</h2>
      <p className="small">{t('delete.body')}</p>
      <label className="field" htmlFor="delete-confirm">{t('delete.type')}</label>
      <input id="delete-confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
      {error && <p className="hint err" role="alert">{error}</p>}
      <button className="btn danger" disabled={typed !== 'DELETE'} onClick={async () => {
        try { await api.deleteAccount(); onDeleted(); } catch (e) {
          setError(e instanceof ApiError && e.detail === 'demo_read_only' ? t('delete.demo') : t('common.error'));
        }
      }}>{t('delete.button')}</button>
    </div>
  );
}

export default function Settings({ onSignOut }: { onSignOut: () => void }) {
  const [biz, setBiz] = useState<BusinessProfile | null>(null);
  const [ca, setCa] = useState<CaLinkState | null>(null);
  const [email, setEmail] = useState('');
  const [inviteUrl, setInviteUrl] = useState('');
  useEffect(() => {
    api.business().then((b) => { setBiz(b); setEmail(b.ca_email); });
    api.caLink().then(setCa);
  }, []);
  if (!biz || !ca) return <p className="muted">{t('common.loading')}</p>;

  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => go('board')}>← {t('common.back')}</button>
        <h1>{t('settings.title')}</h1>
        <span />
      </div>

      <div className="card">
        <h2>{t('settings.ca')}</h2>
        {ca.active ? <p>{t('settings.ca_active', { email: ca.active.email, date: shortDate(ca.active.since.slice(0, 10)) })}</p>
          : ca.pending ? <p>{t('settings.ca_pending', { email: ca.pending.email || '—' })}</p>
          : <p className="muted">{t('settings.ca_none')}</p>}
        {!ca.active && (
          <>
            <label className="field" htmlFor="ca-email">{t('settings.ca_email')}</label>
            <input id="ca-email" type="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            <button className="btn primary" onClick={async () => { const r = await api.caInvite(email || undefined); setInviteUrl(r.url); setCa(r); }}>
              {t('settings.ca_invite')}
            </button>
            {inviteUrl && (<><p className="small">{t('settings.ca_link')}</p><div className="chase" style={{ wordBreak: 'break-all' }}>{inviteUrl}</div></>)}
          </>
        )}
        {(ca.active || ca.pending) && <button className="btn secondary" onClick={async () => setCa(await api.caRevoke())}>{t('settings.ca_revoke')}</button>}
      </div>

      <WhatsAppOptIn title={t('wa.title')} />

      <div className="card">
        <h2>{t('settings.ai')}</h2>
        <p className="muted small">{t('settings.ai_body')}</p>
        {biz.llm_available ? (
          <button className="btn secondary" onClick={async () => setBiz(await api.patchBusiness({ explanations_enabled: !biz.explanations_enabled }))}>
            {biz.explanations_enabled ? t('settings.ai_on') : t('settings.ai_off')}
          </button>
        ) : <p className="small">{t('settings.ai_unavailable')}</p>}
      </div>

      <button className="btn secondary" onClick={onSignOut}>{t('app.sign_out')}</button>
      <DeleteAccount onDeleted={() => { alert(t('delete.done')); window.location.hash = '#/login'; window.location.reload(); }} />
    </>
  );
}
