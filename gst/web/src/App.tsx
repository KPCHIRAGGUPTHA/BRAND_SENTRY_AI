import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, setDemo, type Me } from './api';
import { t } from './i18n';
import Login from './screens/Login';
import Onboarding from './screens/Onboarding';
import Welcome from './screens/Welcome';
import Board from './screens/Board';
import MonthScreen from './screens/MonthScreen';
import Mapping from './screens/Mapping';
import Figures from './screens/Figures';
import { go, parseHash, type Route } from './router';

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  const [me, setMe] = useState<Me | null | undefined>(undefined);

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

  setDemo(route.demo);
  if (me === undefined) return <div className="app"><p className="muted">{t('common.loading')}</p></div>;

  const [screen, ...rest] = route.parts;
  let body: JSX.Element;
  if (me === null) body = <Login onSignedIn={(m) => { setMe(m); go(m.business ? 'board' : 'onboarding'); }} />;
  else if (screen === 'onboarding' || (!me.business && !route.demo && screen !== 'welcome'))
    body = <Onboarding onDone={async () => { await refreshMe(); go('welcome'); }} />;
  else if (screen === 'welcome') body = <Welcome />;
  else if (screen === 'month' && rest[1] === 'upload' && rest[2]) body = <Mapping period={rest[0]} uploadId={Number(rest[2])} demo={route.demo} />;
  else if (screen === 'month' && rest[1] === 'figures') body = <Figures period={rest[0]} demo={route.demo} />;
  else if (screen === 'month' && rest[0]) body = <MonthScreen period={rest[0]} demo={route.demo} />;
  else body = <Board demo={route.demo} onSignOut={async () => { await api.logout(); setMe(null); go('login'); }} />;

  return (
    <div className="app">
      {route.demo && (
        <div className="demo-banner" role="status">
          <span>{t('app.demo_banner')}</span>
          {me?.business && <button onClick={() => go('board')}>{t('app.demo_exit')}</button>}
        </div>
      )}
      {body}
      <p className="disclaimer">{t('app.disclaimer')}</p>
    </div>
  );
}
