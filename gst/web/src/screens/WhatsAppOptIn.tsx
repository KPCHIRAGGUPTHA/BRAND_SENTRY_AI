import { useEffect, useState } from 'react';
import { ApiError, api, type WhatsAppState } from '../api';
import { t } from '../i18n';

/** Phone + explicit consent checkbox. Used in Settings (owners) and on the CA's client list. */
export default function WhatsAppOptIn({ title, body }: { title: string; body?: string }) {
  const [wa, setWa] = useState<WhatsAppState | null>(null);
  const [phone, setPhone] = useState('');
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { api.whatsapp().then(setWa).catch(() => undefined); }, []);
  if (!wa) return null;

  const save = async (optIn: boolean) => {
    setError('');
    try {
      setWa(await api.setWhatsapp(optIn ? { phone: phone || undefined, opt_in: true, consent } : { opt_in: false }));
      setConsent(false);
    } catch (e) {
      setError(e instanceof ApiError ? t(`wa.${e.detail}`) : t('common.error'));
    }
  };

  return (
    <div className="card">
      <h2>{title}</h2>
      {body && <p className="muted small">{body}</p>}
      {wa.opted_in ? (
        <>
          <p>{t('wa.on', { phone: wa.phone })}</p>
          <p className="muted small">{t('wa.stop_hint')}</p>
          <button className="btn secondary" onClick={() => save(false)}>{t('wa.turn_off')}</button>
        </>
      ) : (
        <>
          <p className="muted small">{t('wa.off')}</p>
          <label className="field" htmlFor="wa-phone">{t('wa.phone')}</label>
          <input id="wa-phone" type="tel" inputMode="tel" autoComplete="tel" placeholder={wa.has_phone ? wa.phone : t('wa.phone_hint')}
            value={phone} onChange={(e) => setPhone(e.target.value)} />
          <label className="consent">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>{wa.consent_text}</span>
          </label>
          {error && <p className="hint err" role="alert">{error}</p>}
          <button className="btn primary" disabled={!consent || (!phone && !wa.has_phone)} onClick={() => save(true)}>{t('wa.turn_on')}</button>
        </>
      )}
      {wa.mode === 'dry_run' && <p className="small muted">{t('wa.dry_run')}</p>}
    </div>
  );
}
