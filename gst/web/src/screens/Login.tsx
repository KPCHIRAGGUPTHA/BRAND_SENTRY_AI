import { useState } from 'react';
import { ApiError, api, type Me } from '../api';
import { t } from '../i18n';

export default function Login({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const explain = (e: unknown) => {
    if (e instanceof ApiError) {
      const key = `login.err.${e.detail}`;
      setError(t(key, { attempts_left: e.body.attempts_left ?? 0 }));
    } else setError(t('common.error'));
  };

  const send = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setBusy(true); setError('');
    try { await api.requestCode(email); setSent(true); } catch (e) { explain(e); } finally { setBusy(false); }
  };
  const verify = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setBusy(true); setError('');
    try { onSignedIn(await api.verifyCode(email, code)); } catch (e) { explain(e); } finally { setBusy(false); }
  };

  return (
    <>
      <div className="topbar"><h1 className="brand">{t('app.name')}</h1></div>
      <div className="card">
        <h2>{t('login.title')}</h2>
        <p className="muted">{t('app.tagline')}</p>
        {!sent ? (
          <form onSubmit={send}>
            <label className="field" htmlFor="email">{t('login.email')}</label>
            <input id="email" type="email" inputMode="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            {error && <p className="hint err" role="alert">{error}</p>}
            <button className="btn primary" disabled={busy || !email}>{t('login.send_code')}</button>
          </form>
        ) : (
          <form onSubmit={verify}>
            <p className="muted">{t('login.code_sent', { email })}</p>
            <label className="field" htmlFor="code">{t('login.code')}</label>
            <input id="code" className="code-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
            {error && <p className="hint err" role="alert">{error}</p>}
            <button className="btn primary" disabled={busy || code.length !== 6}>{t('login.verify')}</button>
            <button type="button" className="link" onClick={() => { setSent(false); setCode(''); setError(''); }}>{t('login.change_email')}</button>
          </form>
        )}
      </div>
    </>
  );
}
