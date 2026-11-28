/** Hash routes. Scope = whose data: your shop (default), your demo shop (?demo=1), or a CA client (?client=<id>). */
export interface Scope { demo?: boolean; client?: number }
export interface Route { parts: string[]; demo: boolean; client?: number }

export function parseHash(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  const q = new URLSearchParams(query);
  const client = q.get('client');
  return {
    parts: path.split('/').filter(Boolean),
    demo: q.get('demo') === '1',
    ...(client && /^\d+$/.test(client) ? { client: Number(client) } : {}),
  };
}

export function scopeQuery(scope: Scope = {}): string {
  if (scope.client) return `client=${scope.client}`;
  if (scope.demo) return 'demo=1';
  return '';
}

export function go(path: string, scope: Scope | boolean = {}) {
  const s = typeof scope === 'boolean' ? { demo: scope } : scope;
  const q = scopeQuery(s);
  window.location.hash = `#/${path}${q ? `?${q}` : ''}`;
}
