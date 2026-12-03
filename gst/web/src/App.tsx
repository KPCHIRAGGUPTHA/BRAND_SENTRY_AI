import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, setScope, type Me } from './api';
import { t } from './i18n';
import { go, parseHash, type Route, type Scope } from './router';
import Board from './screens/Board';
import { AcceptInvite, CaHome } from './screens/Ca';
import Figures from './screens/Figures';
import Login from './screens/Login';
import Mapping from './screens/Mapping';
import MonthScreen from './screens/MonthScreen';
import Onboarding from './screens/Onboarding';
import Settings from './screens/Settings';
import SharePage from './screens/SharePage';
import { Privacy, Terms } from './screens/Legal';
import Welcome from './screens/Welcome';

function homeFor(me: Me): string {
  if (me.business) return 'board';
  if (me.ca_clients > 0) return 'ca';
  return 'onboarding';
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [clientName, setClientName] = useState('');

  const refreshMe = useCallback(async () => {
    try {
      setMe(await api.me());
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
      else throw e;
    }
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', onHash);
    refreshMe();
    return () => window.removeEventListener('hashchange', onHash);
  }, [refreshMe]);

  const scope: Scope = route.client ? { client: route.client } : { demo: route.demo };
  setScope(scope);
  useEffect(() => {
    if (route.client) api.months().then((m) => setClientName(m.business.name)).catch(() => undefined);
  }, [route.client]);

  const [screen, ...rest] = route.parts;
  const signOut = async () => { await api.logout(); setMe(null); go('login'); };

  const footer = (
    <footer className="disclaimer">
      <p>{t('app.disclaimer')}</p>
      <p><a href="#/privacy">{t('footer.privacy')}</a> · <a href="#/terms">{t('footer.terms')}</a></p>
    </footer>
  );
  // Public pages work without signing in.
  if (screen === 's' && rest[0]) return <div className="app"><SharePage token={rest[0]} />{footer}</div>;
  if (screen === 'privacy') return <div className="app"><Privacy />{footer}</div>;
  if (screen === 'terms') return <div className="app"><Terms />{footer}</div>;
  if (me === undefined) return <div className="app"><p className="muted">{t('common.loading')}</p>{footer}</div>;

  const accepting = screen === 'ca' && rest[0] === 'accept' && rest[1];
  let body: JSX.Element;
  if (me === null) {
    body = (
      <>
        {accepting && <div className="card"><h2>{t('ca.accept_title')}</h2><p>{t('ca.accept_body')}</p></div>}
        <Login onSignedIn={(m) => { setMe(m); if (!accepting) go(homeFor(m)); }} />
      </>
    );
  } else if (accepting) body = <AcceptInvite token={rest[1]} onAccepted={refreshMe} />;
  else if (screen === 'ca') body = <CaHome onSignOut={signOut} />;
  else if (screen === 'settings') body = <Settings onSignOut={signOut} />;
  else if (screen === 'onboarding' || (!me.business && !route.demo && !route.client && screen !== 'welcome')) {
    body = me.ca_clients > 0 && screen !== 'onboarding'
      ? <CaHome onSignOut={signOut} />
      : <Onboarding onDone={async () => { await refreshMe(); go('welcome'); }} />;
  } else if (screen === 'welcome') body = <Welcome />;
  else if (screen === 'month' && rest[1] === 'upload' && rest[2]) body = <Mapping period={rest[0]} uploadId={Number(rest[2])} demo={route.demo} />;
  else if (screen === 'month' && rest[1] === 'figures') body = <Figures period={rest[0]} demo={route.demo} />;
  else if (screen === 'month' && rest[0]) body = <MonthScreen period={rest[0]} scope={scope} />;
  else body = <Board scope={scope} onSignOut={signOut} />;

  return (
    <div className="app">
      {route.demo && (
        <div className="demo-banner" role="status">
          <span>{t('app.demo_banner')}</span>
          {me?.business && <button onClick={() => go('board')}>{t('app.demo_exit')}</button>}
        </div>
      )}
      {route.client && (
        <div className="demo-banner client" role="status">
          <span>{t('app.client_banner', { name: clientName || '…' })}</span>
          <button onClick={() => go('ca')}>{t('app.client_exit')}</button>
        </div>
      )}
      {body}
      {footer}
    </div>
  );
}
