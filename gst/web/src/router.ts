export interface Route { parts: string[]; demo: boolean }

export function parseHash(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  return { parts: path.split('/').filter(Boolean), demo: new URLSearchParams(query).get('demo') === '1' };
}

export function go(path: string, demo = false) {
  window.location.hash = `#/${path}${demo ? '?demo=1' : ''}`;
}
