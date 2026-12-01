import { useEffect, useState } from 'react';
import { ApiError, api } from '../api';
import { t } from '../i18n';

const TYPES = ['retail', 'manufacturer', 'services', 'restaurant', 'other'];
const FREQS = ['monthly', 'quarterly', 'composition'];
const BANDS = ['upto_1_5cr', '1_5cr_to_5cr', 'above_5cr'];

export default function Onboarding({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ name: '', gstin: '', business_type: 'retail', filing_frequency: 'monthly', turnover_band: 'upto_1_5cr', ca_name: '', ca_email: '', ca_phone: '', wa_phone: '' });
  const [waConsent, setWaConsent] = useState(false);
  const [consentText, setConsentText] = useState('');
  useEffect(() => { api.whatsapp().then((w) => setConsentText(w.consent_text)).catch(() => undefined); }, []);
  const [gstinState, setGstinState] = useState<{ valid: boolean; state: string | null } | null>(null);
  const [error, setError] = useState('');
  const [waitEmail, setWaitEmail] = useState('');
  const [waitDone, setWaitDone] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  useEffect(() => {
    const g = f.gstin.replace(/\s/g, '');
    if (g.length !== 15) { setGstinState(null); return; }
    let alive = true;
    api.checkGstin(g).then((r) => alive && setGstinState(r)).catch(() => undefined);
    return () => { alive = false; };
  }, [f.gstin]);

  const monthly = f.filing_frequency === 'monthly';
  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError('');
    try { await api.createBusiness({ ...f, wa_opt_in: waConsent }); onDone(); } catch (e) {
      setError(e instanceof ApiError && e.detail === 'invalid_phone' ? t('wa.invalid_phone')
        : e instanceof ApiError && e.detail.startsWith('invalid_') ? t(`onb.err.${e.detail}`) : t('common.error'));
    }
  };

  return (
    <>
      <div className="topbar"><h1 className="brand">{t('app.name')}</h1></div>
      <form className="card" onSubmit={submit}>
        <h2>{t('onb.title')}</h2>
        <p className="muted">{t('onb.subtitle')}</p>

        <label className="field" htmlFor="name">{t('onb.name')}</label>
        <input id="name" required minLength={2} value={f.name} onChange={set('name')} autoComplete="organization" />

        <label className="field" htmlFor="gstin">{t('onb.gstin')}</label>
        <input id="gstin" required value={f.gstin} maxLength={15} autoCapitalize="characters" spellCheck={false}
          onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase() })} />
        {gstinState && (gstinState.valid
          ? <p className="hint ok">{t('onb.gstin_ok', { state: gstinState.state ?? '' })}</p>
          : <p className="hint err">{t('onb.gstin_bad')}</p>)}

        <label className="field" htmlFor="type">{t('onb.type')}</label>
        <select id="type" value={f.business_type} onChange={set('business_type')}>
          {TYPES.map((v) => <option key={v} value={v}>{t(`onb.type.${v}`)}</option>)}
        </select>

        <label className="field" htmlFor="freq">{t('onb.frequency')}</label>
        <select id="freq" value={f.filing_frequency} onChange={set('filing_frequency')}>
          {FREQS.map((v) => <option key={v} value={v}>{t(`onb.frequency.${v}`)}</option>)}
        </select>

        {!monthly ? (
          <div className="card" style={{ background: 'var(--yellow-bg)' }}>
            <p>{t('onb.frequency_soon')}</p>
            {waitDone ? <p className="ok">{t('onb.waitlist_done')}</p> : (
              <>
                <input type="email" aria-label={t('login.email')} placeholder={t('login.email')} value={waitEmail} onChange={(e) => setWaitEmail(e.target.value)} />
                <button type="button" className="btn secondary" disabled={!waitEmail}
                  onClick={async () => { await api.waitlist(waitEmail, f.filing_frequency); setWaitDone(true); }}>{t('onb.join_waitlist')}</button>
              </>
            )}
          </div>
        ) : (
          <>
            <label className="field" htmlFor="band">{t('onb.turnover')}</label>
            <select id="band" value={f.turnover_band} onChange={set('turnover_band')}>
              {BANDS.map((v) => <option key={v} value={v}>{t(`onb.turnover.${v}`)}</option>)}
            </select>

            <h2 style={{ marginTop: 22 }}>{t('wa.title')} <span className="muted small">({t('common.optional')})</span></h2>
            <label className="field" htmlFor="wa_phone">{t('wa.phone')}</label>
            <input id="wa_phone" type="tel" inputMode="tel" autoComplete="tel" placeholder={t('wa.phone_hint')} value={f.wa_phone} onChange={set('wa_phone')} />
            {consentText && (
              <label className="consent">
                <input type="checkbox" checked={waConsent} onChange={(e) => setWaConsent(e.target.checked)} />
                <span>{consentText}</span>
              </label>
            )}

            <h2 style={{ marginTop: 22 }}>{t('onb.ca_section')} <span className="muted small">({t('common.optional')})</span></h2>
            <p className="muted small">{t('onb.ca_hint')}</p>
            <label className="field" htmlFor="ca_name">{t('onb.ca_name')}</label>
            <input id="ca_name" value={f.ca_name} onChange={set('ca_name')} />
            <label className="field" htmlFor="ca_email">{t('onb.ca_email')}</label>
            <input id="ca_email" type="email" inputMode="email" value={f.ca_email} onChange={set('ca_email')} />
            <label className="field" htmlFor="ca_phone">{t('onb.ca_phone')}</label>
            <input id="ca_phone" type="tel" inputMode="tel" value={f.ca_phone} onChange={set('ca_phone')} />

            {error && <p className="hint err" role="alert">{error}</p>}
            <button className="btn primary" disabled={!f.name || gstinState?.valid === false || (waConsent && !f.wa_phone)}>{t('onb.submit')}</button>
          </>
        )}
      </form>
    </>
  );
}
