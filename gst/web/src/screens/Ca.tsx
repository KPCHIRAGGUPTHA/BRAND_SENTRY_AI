import { useEffect, useState } from 'react';
import { ApiError, api, type ClientRow } from '../api';
import { t } from '../i18n';
import { go } from '../router';

export function CaHome({ onSignOut }: { onSignOut: () => void }) {
  const [clients, setClients] = useState<ClientRow[] | null>(null);
  useEffect(() => { api.caClients().then((r) => setClients(r.clients)); }, []);
  if (!clients) return <p className="muted">{t('common.loading')}</p>;
  return (
    <>
      <div className="topbar">
        <h1>{t('ca.home_title')}</h1>
        <button className="link" onClick={onSignOut}>{t('app.sign_out')}</button>
      </div>
      {clients.length === 0 && <div className="card"><p>{t('ca.none')}</p></div>}
      {clients.map((c) => (
        <button key={c.business_id} className="month" onClick={() => go('board', { client: c.business_id })}>
          <span className={`dot ${c.light}`} aria-hidden />
          <span style={{ flex: 1 }}>
            <span className="title">{c.name}</span>
            <span className="ret-line" style={{ display: 'block' }}>GSTIN {c.gstin}</span>
            {c.months[0] && c.months[0].returns.map((r) => (
              <span key={r.return_type} className={`ret-line ${r.light}`} style={{ display: 'block' }}>{c.months[0].label} · {r.text}</span>
            ))}
          </span>
        </button>
      ))}
    </>
  );
}

export function AcceptInvite({ token, onAccepted }: { token: string; onAccepted: () => void }) {
  const [state, setState] = useState<'idle' | 'done' | 'expired' | 'self'>('idle');
  const [name, setName] = useState('');
  const accept = async () => {
    try {
      const r = await api.caAccept(token);
      setName(r.business_name);
      setState('done');
      onAccepted();
    } catch (e) {
      setState(e instanceof ApiError && e.detail === 'cannot_invite_self' ? 'self' : 'expired');
    }
  };
  return (
    <div className="card">
      <h2>{t('ca.accept_title')}</h2>
      {state === 'idle' && (<><p>{t('ca.accept_body_signed_in')}</p><button className="btn primary" onClick={accept}>{t('ca.accept_button')}</button></>)}
      {state === 'done' && (<><p className="ok">{t('ca.accepted', { name })}</p><button className="btn primary" onClick={() => go('ca')}>{t('ca.home_title')}</button></>)}
      {state === 'expired' && <p className="err">{t('ca.expired')}</p>}
      {state === 'self' && <p className="err">{t('ca.self')}</p>}
    </div>
  );
}
