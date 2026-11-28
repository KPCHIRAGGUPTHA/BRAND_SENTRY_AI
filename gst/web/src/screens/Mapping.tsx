import { useEffect, useState } from 'react';
import { ApiError, api, type UploadView } from '../api';
import { t } from '../i18n';
import { go } from '../router';

const ORDER = ['doc_number', 'doc_date', 'party_gstin', 'party_name', 'doc_type', 'taxable_value', 'igst', 'cgst', 'sgst', 'cess', 'reverse_charge'];
const REQUIRED: Record<string, string[]> = {
  purchase_register: ['party_gstin', 'doc_number', 'doc_date', 'taxable_value'],
  sales_register: ['doc_number', 'doc_date', 'taxable_value'],
};

export default function Mapping({ period, uploadId, demo }: { period: string; uploadId: number; demo: boolean }) {
  const [up, setUp] = useState<UploadView | null>(null);
  const [mapping, setMapping] = useState<Record<string, number | null>>({});
  const [error, setError] = useState('');

  useEffect(() => {
    api.getUpload(uploadId).then((u) => { setUp(u); setMapping({ ...(u.proposal?.mapping ?? {}) }); });
  }, [uploadId]);
  if (!up?.proposal) return <p className="muted">{t('common.loading')}</p>;

  const { headers, sample_rows } = up.proposal;
  const sample = (col: number | null | undefined) => (col === null || col === undefined ? '' : sample_rows.find((r) => r[col])?.[col] ?? '');
  const confirm = async () => {
    setError('');
    try {
      await api.confirmMapping(uploadId, mapping);
      go(`month/${period}`, demo);
    } catch (e) {
      setError(e instanceof ApiError && e.body.problems ? t('map.problems', { problems: e.body.problems.join('; ') }) : t('common.error'));
    }
  };

  return (
    <>
      <div className="topbar">
        <button className="link" onClick={() => go(`month/${period}`, demo)}>← {t('common.back')}</button>
        <h1>{t('map.title')}</h1>
        <span />
      </div>
      <div className="card">
        <p className="muted">{t('map.subtitle')}</p>
        <p className="small"><b>{up.filename}</b> · {t(`input.${up.kind}`)}</p>
        {ORDER.map((field) => {
          const col = mapping[field];
          return (
            <div className="map-field" key={field}>
              <label className="label" htmlFor={`map-${field}`}>
                {t(`field.${field}`)}{REQUIRED[up.kind]?.includes(field) && <span className="req">{t('map.required')}</span>}
              </label>
              <select id={`map-${field}`} value={col ?? ''} onChange={(e) => setMapping({ ...mapping, [field]: e.target.value === '' ? null : Number(e.target.value) })}>
                <option value="">{t('map.not_in_file')}</option>
                {headers.map((h, i) => <option key={i} value={i}>{h || `#${i + 1}`}</option>)}
              </select>
              {sample(col) && <div className="hint muted">{t('map.example', { value: sample(col) })}</div>}
            </div>
          );
        })}
        {error && <p className="hint err" role="alert">{error}</p>}
        <button className="btn primary" onClick={confirm}>{t('map.confirm')}</button>
      </div>
    </>
  );
}
