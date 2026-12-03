import { scopeQuery, type Scope } from './router';

export type Light = 'green' | 'yellow' | 'red';

export interface Me { email: string; locale: string; business: { id: number; name: string } | null; has_demo: boolean; ca_clients: number }

export interface ReturnStatus {
  return_type: 'GSTR1' | 'GSTR3B';
  light: Light;
  state: 'FILED' | 'FILED_LATE' | 'UPCOMING' | 'DUE_SOON' | 'OVERDUE';
  filed_on: string | null;
  is_nil: boolean;
  due_date: string;
  days_late: number;
  days_left: number | null;
  late_fee_paise: number | null;
  text: string;
  time_bar: { last_day_to_file: string; days_left: number; portal_blocking: boolean; light: Light } | null;
}

export interface MonthRow { period: string; label: string; is_demo: boolean; light: Light; returns: ReturnStatus[]; last_check: { overall: Light; run_at: string } | null }

export interface Citation { doc_id: string; title: string; source_url: string | null; start: number; end: number; quote: string }
export interface Explanation { status: 'SUPPORTED' | 'CONTRADICTED' | 'INSUFFICIENT_EVIDENCE'; text: string; citations: Citation[]; source: 'template' | 'llm' | 'ask_ca' }

export interface Finding {
  check_id: string; code: string; light: Light; amount_paise: number; text: string; explanation: Explanation | null;
  by_head_paise?: Record<string, number>; items?: Record<string, any>[]; facts?: Record<string, any>;
}

export interface NotChecked { id: string; reason: 'missing_input' | 'not_in_v1'; upload?: string[]; text: string }

export interface Report {
  period: string; as_of: string; overall: Light; findings: Finding[]; not_checked: NotChecked[];
  match_summary: Record<string, number> | null; run_at: string; disclaimer: string; inputs_used: string[];
  summary: { red: number; yellow: number; late_fee_paise: number }; llm_used: boolean;
}

export interface Proposal { headers: string[]; mapping: Record<string, number>; missing_required: string[]; fields: string[]; sample_rows: string[][] }

export interface UploadView {
  id: number; kind: string; filename: string; status: 'needs_mapping' | 'ready' | 'error';
  summary: { documents: number; error_count: number; warning_count: number; errors?: { row: number; message: string }[] } | null;
  proposal?: Proposal;
}

export interface MonthDetail {
  period: string; is_demo: boolean; returns: ReturnStatus[]; uploads: UploadView[]; role: 'owner' | 'ca'; business_name: string;
  figures: { gstr3b: Record<string, Record<string, string>> | null; gstr1: Record<string, any> | null };
  report: Report | null; allow_test_2b: boolean;
}

export interface BusinessProfile {
  id: number; name: string; gstin: string; state: string; ca_name: string; ca_email: string; ca_phone: string;
  explanations_enabled: boolean; llm_available: boolean; role: 'owner' | 'ca'; is_demo: boolean;
}

export interface CaLinkState { active: { email: string; since: string } | null; pending: { email: string; expires_at: string } | null }
export interface ShareLinkView { id: number; expires_at: string; views: number; revoked: boolean; token?: string; path?: string; url?: string }
export interface ClientRow { business_id: number; name: string; gstin: string; light: Light; months: MonthRow[] }

export interface WhatsAppState { phone: string; has_phone: boolean; opted_in: boolean; opted_in_at: string | null; consent_text: string; consent_version: string; mode: 'dry_run' | 'live' }

export class ApiError extends Error {
  constructor(public status: number, public detail: string, public body: Record<string, any>) {
    super(detail);
  }
}

let scope: Scope = {};
export function setScope(next: Scope) { scope = next; }
export function getScope(): Scope { return scope; }

function withScope(path: string, scoped: boolean): string {
  const q = scoped ? scopeQuery(scope) : '';
  return `/api/v1${path}${q ? (path.includes('?') ? '&' : '?') + q : ''}`;
}

/** URL for a file download in the current scope (owner, demo or CA client). */
export function downloadUrl(path: string): string { return withScope(path, true); }

async function call<T>(method: string, path: string, body?: unknown, opts: { form?: FormData; scoped?: boolean } = {}): Promise<T> {
  // X-Requested-With is the CSRF check: the server rejects state-changing calls without it.
  const init: RequestInit = { method, credentials: 'same-origin', headers: { 'X-Requested-With': 'notice-shield' } };
  if (opts.form) init.body = opts.form;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
  }
  const res = await fetch(withScope(path, opts.scoped ?? true), init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof data.detail === 'string' ? data.detail : 'error', data);
  return data as T;
}

const unscoped = { scoped: false };

export const api = {
  me: () => call<Me>('GET', '/me', undefined, unscoped),
  requestCode: (email: string) => call('POST', '/auth/otp/request', { email }, unscoped),
  verifyCode: (email: string, code: string) => call<Me>('POST', '/auth/otp/verify', { email, code }, unscoped),
  logout: () => call('POST', '/auth/logout', undefined, unscoped),
  checkGstin: (gstin: string) => call<{ valid: boolean; state: string | null }>('GET', `/gstin/check?gstin=${encodeURIComponent(gstin)}`, undefined, unscoped),
  createBusiness: (body: Record<string, string | boolean>) => call('POST', '/business', body, unscoped),
  business: () => call<BusinessProfile>('GET', '/business'),
  patchBusiness: (body: Partial<BusinessProfile>) => call<BusinessProfile>('PATCH', '/business', body),
  waitlist: (email: string, reason: string) => call('POST', '/waitlist', { email, reason }, unscoped),
  months: () => call<{ business: { name: string; is_demo: boolean }; today: string; months: MonthRow[] }>('GET', '/months'),
  month: (period: string) => call<MonthDetail>('GET', `/months/${period}`),
  setFiled: (period: string, rtype: string, body: { filed: boolean; filed_on?: string; is_nil?: boolean }) =>
    call<{ returns: ReturnStatus[] }>('PATCH', `/months/${period}/returns/${rtype}`, body),
  putFigures: (period: string, body: { gstr3b: any; gstr1: any }) => call('PUT', `/months/${period}/figures`, body),
  upload: (period: string, kind: string, file: File) => {
    const form = new FormData();
    form.append('kind', kind);
    form.append('file', file);
    return call<UploadView>('POST', `/months/${period}/uploads`, undefined, { form });
  },
  getUpload: (id: number) => call<UploadView>('GET', `/uploads/${id}`),
  confirmMapping: (id: number, mapping: Record<string, number | null>) => call<UploadView>('POST', `/uploads/${id}/mapping`, { mapping }),
  check: (period: string) => call<Report>('POST', `/months/${period}/check`),
  loadDemo: () => call<{ period: string; report: Report }>('POST', '/demo', undefined, unscoped),
  removeDemo: () => call('DELETE', '/demo', undefined, unscoped),
  share: (period: string) => call<ShareLinkView>('POST', `/months/${period}/share`, {}),
  shareLinks: (period: string) => call<{ links: ShareLinkView[] }>('GET', `/months/${period}/share-links`),
  revokeShare: (id: number) => call('DELETE', `/share-links/${id}`),
  shared: (token: string) => call<{ business_name: string; gstin: string; expires_at: string; report: Report }>('GET', `/share/${token}`, undefined, unscoped),
  caLink: () => call<CaLinkState>('GET', '/ca/link'),
  caInvite: (email?: string) => call<CaLinkState & { url: string; emailed_to: string | null }>('POST', '/ca/invite', email ? { email } : {}),
  caRevoke: () => call<CaLinkState>('DELETE', '/ca/link'),
  caAccept: (token: string) => call<{ business_id: number; business_name: string }>('POST', `/ca/accept/${token}`, undefined, unscoped),
  whatsapp: () => call<WhatsAppState>('GET', '/me/whatsapp', undefined, unscoped),
  setWhatsapp: (body: { phone?: string; opt_in: boolean; consent?: boolean }) => call<WhatsAppState>('PUT', '/me/whatsapp', body, unscoped),
  deleteAccount: () => call<{ deleted: boolean }>('DELETE', '/me', { confirm: 'DELETE' }, unscoped),
  caClients: () => call<{ clients: ClientRow[] }>('GET', '/ca/clients', undefined, unscoped),
};
