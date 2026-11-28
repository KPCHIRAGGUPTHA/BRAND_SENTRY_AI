import { useEffect, useState } from 'react';
import { ApiError, api } from '../api';
import { t } from '../i18n';
import { go } from '../router';

const TABLES = ['3.1a', '3.1b', '3.1d', '4A5'];
const HEADS = ['igst', 'cgst', 'sgst', 'cess'];
type Heads = Record<string, string>;

function HeadInputs({ id, value, onChange }: { id: string; value: Heads; onChange: (v: Heads) => void }) {
  return (
    <div className="heads">
      {HEADS.map((h) => (
        <label key={h}>
          {h.toUpperCase()}
          <input id={`${id}-${h}`} inputMode="decimal" value={value[h] ?? ''} placeholder="0"
            onChange={(e) => onChange({ ...value, [h]: e.target.value.replace(/[^\d.,]/g, '') })} />
        </label>
      ))}
    </div>
  );
}

const clean = (h: Heads) => Object.fromEntries(Object.entries(h).filter(([, v]) => v && v.trim()));

export default function Figures({ period, demo }: { period: string; demo: boolean }) {
  const [g3b, setG3b] = useState<Record<string, Heads>>({});
  const [g1, setG1] = useState<Heads>({});
  const [error, setError] = useState('');
  useEffect(() => {
    api.month(period).then((m) => {
      setG3b((m.figures.gstr3b as Record<string, Heads>) ?? {});
      setG1((m.figures.gstr1?.outward_liability as Heads) ?? {});
    });
  }, [period]);

  const save = async () => {
    setError('');
    const gstr3b = Object.fromEntries(TABLES.map((tb) => [tb, clean(g3b[tb] ?? {})]).filter(([, v]) => Object.keys(v).length));
    const gstr1 = Object.keys(clean(g1)).length ? { outward_liability: clean(g1) } : null;
    try {
      await api.putFigures(period, { gstr3b: Object.keys(gstr3b).length ? gstr3b : null, gstr1 });
      go(`month/${period}`, demo);
    } catch (e) {
      setError(t('fig.err', { message: e instanceof ApiError ? e.detail : '' }));
    }
  };

  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => go(`month/${period}`, demo)}>← {t('common.back')}</button>
        <h1>{t('fig.title')}</h1>
        <span />
      </div>
      <div className="card">
        <p className="muted">{t('fig.subtitle')}</p>
        <h2>{t('fig.3b')}</h2>
        {TABLES.map((tb) => (
          <div key={tb} style={{ marginBottom: 14 }}>
            <div className="label" style={{ fontWeight: 700, margin: '10px 0 6px' }}>{t(`fig.${tb}`)}</div>
            <HeadInputs id={tb} value={g3b[tb] ?? {}} onChange={(v) => setG3b({ ...g3b, [tb]: v })} />
          </div>
        ))}
        <h2>{t('fig.gstr1')}</h2>
        <HeadInputs id="gstr1" value={g1} onChange={setG1} />
        {error && <p className="hint err" role="alert">{error}</p>}
        <button className="btn primary" onClick={save}>{t('common.save')}</button>
      </div>
    </>
  );
}
