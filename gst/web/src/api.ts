export type Light = 'green' | 'yellow' | 'red';

export interface Me { email: string; locale: string; business: { id: number; name: string } | null; has_demo: boolean }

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
  time_bar: { last_day_to_file: string; days_left: number; portal_blocking: boolean; light: Light } | null;
}

export interface MonthRow { period: string; label: string; is_demo: boolean; light: Light; returns: ReturnStatus[]; last_check: { overall: Light; run_at: string } | null }

export interface Finding {
  check_id: string; code: string; light: Light; amount_paise: number;
  by_head_paise?: Record<string, number>; items?: Record<string, any>[]; facts?: Record<string, any>;
}

export interface NotChecked { id: string; reason: 'missing_input' | 'not_in_v1'; upload?: string[] }

export interface Report {
  period: string; as_of: string; overall: Light; findings: Finding[]; not_checked: NotChecked[];
  match_summary: Record<string, number> | null; run_at: string; disclaimer: string; inputs_used: string[];
}

export interface Proposal { headers: string[]; mapping: Record<string, number>; missing_required: string[]; fields: string[]; sample_rows: string[][] }

export interface UploadView {
  id: number; kind: string; filename: string; status: 'needs_mapping' | 'ready' | 'error';
  summary: { documents: number; error_count: number; warning_count: number; errors?: { row: number; message: string }[] } | null;
  proposal?: Proposal;
}

export interface MonthDetail {
  period: string; is_demo: boolean; returns: ReturnStatus[]; uploads: UploadView[];
  figures: { gstr3b: Record<string, Record<string, string>> | null; gstr1: Record<string, any> | null };
  report: Report | null; allow_test_2b: boolean;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: string, public body: Record<string, any>) {
    super(detail);
  }
}

let demo = false;
export function setDemo(on: boolean) { demo = on; }
export function isDemo() { return demo; }

async function call<T>(method: string, path: string, body?: unknown, opts: { form?: FormData; demoAware?: boolean } = {}): Promise<T> {
  const demoAware = opts.demoAware ?? true;
  const url = `/api/v1${path}${demoAware && demo ? (path.includes('?') ? '&' : '?') + 'demo=1' : ''}`;
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} };
  if (opts.form) init.body = opts.form;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
  }
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof data.detail === 'string' ? data.detail : 'error', data);
  return data as T;
}

export const api = {
  me: () => call<Me>('GET', '/me', undefined, { demoAware: false }),
  requestCode: (email: string) => call('POST', '/auth/otp/request', { email }, { demoAware: false }),
  verifyCode: (email: string, code: string) => call<Me>('POST', '/auth/otp/verify', { email, code }, { demoAware: false }),
  logout: () => call('POST', '/auth/logout', undefined, { demoAware: false }),
  checkGstin: (gstin: string) => call<{ valid: boolean; state: string | null }>('GET', `/gstin/check?gstin=${encodeURIComponent(gstin)}`, undefined, { demoAware: false }),
  createBusiness: (body: Record<string, string>) => call('POST', '/business', body, { demoAware: false }),
  waitlist: (email: string, reason: string) => call('POST', '/waitlist', { email, reason }, { demoAware: false }),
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
  loadDemo: () => call<{ period: string; report: Report }>('POST', '/demo', undefined, { demoAware: false }),
  removeDemo: () => call('DELETE', '/demo', undefined, { demoAware: false }),
};
