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

export const reviewRoutes = [
  '/registration/review/personal', '/registration/review/photos',
  '/registration/review/music', '/registration/review/filters',
] as const;
export type ReviewRoute = typeof reviewRoutes[number];

export function isReviewRoute(path: string): path is ReviewRoute {
  return reviewRoutes.some(route => route === path);
}

export const profileRoutes = ['/profile/edit','/profile/music','/profile/filters'] as const;
export type ProfileRoute = typeof profileRoutes[number];
export function isProfileRoute(path: string): path is ProfileRoute { return profileRoutes.some(route=>route===path); }

export type Route =
  | typeof stepRoutes[RegistrationStep]
  | ReviewRoute
  | ProfileRoute
  | '/welcome'
  | '/matches'
  | `/matches/${number}`
  | '/profile';

export function matchId(path: string): number | null {
  if (!/^\/matches\/[1-9]\d*$/.test(path)) return null;
  const id = Number(path.slice('/matches/'.length));
  return Number.isSafeInteger(id) ? id : null;
}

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
    if (path === '/matches' || path === '/profile' || isProfileRoute(path)) return path;
    const id = matchId(path);
    if (id !== null) return `/matches/${id}`;

    return session.status === 1 ? '/feed' : '/paused';
  }

  if (session.next_step === 'username') {
    return '/registration/username';
  }

  if (path === '/welcome' && session.next_step === 'music') {
    return '/welcome';
  }

  if (isReviewRoute(path)) {
    return session.next_step === 'preview' ? path : defaultRoute(session);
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
  allowHistory: () => boolean = () => true,
) {
  let renderedRoute: Route | null = null;
  function sync() {
    const state = store.get();

    if (state.kind !== 'ready') {
      renderedRoute = null;
      render(state, null);
      return;
    }

    const path = navigation.getPath();
    const route = resolveRoute(state.session, path);

    if (route !== path) {
      navigation.replace(route);
    }

    renderedRoute = route;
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
  const unlisten = navigation.listen(() => {
    if (renderedRoute && navigation.getPath() !== renderedRoute && !allowHistory()) {
      // Не уничтожаем текущий экран и локальный ввод при отмене Back.
      navigation.push(renderedRoute);
      return;
    }
    sync();
  });

  sync();

  return {
    navigate,

    // Обновляем маршрут и серверное состояние одним рендером.
    transition(session: Session, path: Route, replace = false) {
      const route = resolveRoute(session, path);
      if (route !== navigation.getPath()) {
        if (replace) navigation.replace(route);
        else navigation.push(route);
      }
      store.set({ kind: 'ready', session });
    },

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
