import type { Session } from './auth/session';
import type { AppState, AppStore } from './store';
import type { RegistrationStep } from './types/api';

const stepRoutes = {
  username: '/registration/username',
  music: '/registration/music',
  personal: '/registration/personal',
  photos: '/registration/photos',
  filters: '/registration/filters',
  preview: '/registration/preview',
  feed: '/feed',
  paused: '/paused',
  blocked: '/blocked',
} as const satisfies Record<RegistrationStep, string>;

export type Route =
  | typeof stepRoutes[RegistrationStep]
  | '/welcome'
  | '/matches'
  | '/profile';

const draftRoutes: readonly Route[] = [
  '/registration/music',
  '/registration/personal',
  '/registration/photos',
  '/registration/filters',
  '/registration/preview',
];

export function defaultRoute(session: Session): Route {
  return session.next_step === 'music'
    ? '/welcome'
    : stepRoutes[session.next_step];
}

export function resolveRoute(session: Session, path: string): Route {
  if (session.status === 3) {
    return '/blocked';
  }

  if (session.status === 1 || session.status === 2) {
    if (path === '/matches' || path === '/profile') {
      return path;
    }

    return session.status === 1 ? '/feed' : '/paused';
  }

  if (session.next_step === 'username') {
    return '/registration/username';
  }

  if (path === '/welcome' && session.next_step === 'music') {
    return '/welcome';
  }

  const requestedIndex = draftRoutes.findIndex(route => route === path);
  const currentIndex = draftRoutes.indexOf(stepRoutes[session.next_step]);

  if (requestedIndex >= 0 && requestedIndex <= currentIndex) {
    return draftRoutes[requestedIndex];
  }

  return defaultRoute(session);
}

export interface Navigation {
  getPath(): string;
  push(path: Route): void;
  replace(path: Route): void;
  listen(callback: () => void): () => void;
}

function browserNavigation(): Navigation {
  return {
    getPath: () => window.location.pathname,
    push: path => window.history.pushState(null, '', path),
    replace: path => window.history.replaceState(null, '', path),

    listen(callback) {
      window.addEventListener('popstate', callback);

      return () => window.removeEventListener('popstate', callback);
    },
  };
}

export function createRouter(
  store: AppStore,
  render: (state: AppState, route: Route | null) => void,
  navigation: Navigation = browserNavigation(),
) {
  function sync() {
    const state = store.get();

    if (state.kind !== 'ready') {
      render(state, null);
      return;
    }

    const path = navigation.getPath();
    const route = resolveRoute(state.session, path);

    if (route !== path) {
      navigation.replace(route);
    }

    render(state, route);
  }

  function navigate(path: Route, replace = false) {
    const state = store.get();

    if (state.kind !== 'ready') {
      return;
    }

    const route = resolveRoute(state.session, path);

    if (route !== navigation.getPath()) {
      if (replace) {
        navigation.replace(route);
      } else {
        navigation.push(route);
      }
    }

    sync();
  }

  const unsubscribe = store.subscribe(sync);
  const unlisten = navigation.listen(sync);

  sync();

  return {
    navigate,

    goToCurrentStep() {
      const state = store.get();

      if (state.kind === 'ready') {
        navigate(defaultRoute(state.session), true);
      }
    },

    dispose() {
      unsubscribe();
      unlisten();
    },
  };
}