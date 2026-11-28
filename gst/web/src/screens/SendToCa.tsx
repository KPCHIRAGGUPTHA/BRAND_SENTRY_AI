import { useEffect, useState } from 'react';
import { api, downloadUrl, type ShareLinkView } from '../api';
import { periodLabel, shortDate } from '../format';
import { t } from '../i18n';

/** Bottom sheet: share link (WhatsApp / email / copy) or download the ZIP. WhatsApp here is a wa.me link, not the API. */
export default function SendToCa({ period, hasReport, caEmail, caPhone, onClose }: {
  period: string; hasReport: boolean; caEmail: string; caPhone: string; onClose: () => void;
}) {
  const [link, setLink] = useState<ShareLinkView | null>(null);
  const [links, setLinks] = useState<ShareLinkView[]>([]);
  const [copied, setCopied] = useState(false);
  const refresh = () => api.shareLinks(period).then((r) => setLinks(r.links.filter((l) => !l.revoked))).catch(() => undefined);
  useEffect(() => { if (hasReport) refresh(); }, [period, hasReport]);

  const message = link?.url ? t('send.message', { period: periodLabel(period), url: link.url }) : '';
  const phone = caPhone.replace(/\D/g, '');
  const waNumber = phone.length === 10 ? `91${phone}` : phone;

  return (
    <div className="sheet-backdrop" role="dialog" aria-modal="true" aria-label={t('send.title')} onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <h2>{t('send.title')}</h2>
        {!hasReport ? <p>{t('send.no_report')}</p> : (
          <>
            <p className="muted">{t('send.subtitle')}</p>
            {!link ? (
              <button className="btn primary" onClick={async () => { setLink(await api.share(period)); refresh(); }}>{t('send.link')}</button>
            ) : (
              <>
                <p className="small">{t('send.link_ready')}</p>
                <div className="chase" style={{ wordBreak: 'break-all' }}>{link.url}</div>
                <a className="btn whatsapp" href={`https://wa.me/${waNumber}?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">{t('send.whatsapp')}</a>
                <a className="btn secondary" href={`mailto:${encodeURIComponent(caEmail)}?subject=${encodeURIComponent(t('share.title', { period: periodLabel(period) }))}&body=${encodeURIComponent(message)}`}>{t('send.email')}</a>
                <button className="btn secondary" onClick={async () => { await navigator.clipboard?.writeText(link.url ?? ''); setCopied(true); }}>
                  {copied ? t('send.copied') : t('send.copy')}
                </button>
              </>
            )}
            <a className="btn secondary" href={downloadUrl(`/months/${period}/bundle.zip`)}>{t('send.zip')}</a>
            <p className="small muted">{t('send.zip_hint')}</p>
            {links.length > 0 && (
              <>
                <h3 className="small" style={{ marginTop: 16 }}>{t('send.links_title')}</h3>
                {links.map((l) => (
                  <div key={l.id} className="input-row">
                    <span className="small">{t('send.link_row', { date: shortDate(l.expires_at.slice(0, 10)), views: l.views })}</span>
                    <button className="chip" onClick={async () => { await api.revokeShare(l.id); refresh(); }}>{t('send.revoke')}</button>
                  </div>
                ))}
              </>
            )}
          </>
        )}
        <button className="link" onClick={onClose}>{t('send.close')}</button>
      </div>
    </div>
  );
}
