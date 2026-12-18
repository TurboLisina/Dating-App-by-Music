import './styles/global.css';
import { ApiError, createApiClient } from './api/client';
import { createEndpoints } from './api/endpoints';
import { deleteAndVerify, readExistingSession, startSession, validateRegistration } from './auth/session';
import { createRouter, type Route } from './router';
import { createStore } from './store';
import { getTelegramWebApp } from './telegram';
import { createThemeController } from './utils/theme';
import { renderScreen } from './ui/screens';

const telegram = getTelegramWebApp();
const initData = telegram?.initData ?? '';

let storage: Storage | undefined;

try {
  storage = window.localStorage;
} catch {
  // Хранилище может быть недоступно.
}

const theme = createThemeController(
  telegram?.colorScheme,
  value => { document.documentElement.dataset.theme = value; },
  storage,
);

const app = document.querySelector<HTMLElement>('#app');

if (!app) {
  throw new Error('Не найден элемент app');
}

const api = createEndpoints(createApiClient(() => initData));
const store = createStore();

const matchMemory = { scrollTop: 0 };
let knownUserId: number | undefined;
let refreshing = false;
let allowHistory = () => true;
let disposeScreen: (() => void) | void;
const router = createRouter(store, (state, route) => {
  disposeScreen?.();
  allowHistory = () => true;
  disposeScreen = renderScreen(app, state, route, {
    navigate: path => router.navigate(path),
    retry: () => void retrySession(),
    resume: resumeDating,
    theme,
    feed: {
      api, navigate: path => router.navigate(path),
      accessChanged: recoverAccess,
    },
    matches: {
      api, memory: matchMemory, navigate: path => router.navigate(path),
      accessChanged: recoverAccess,
      openContact: url => {
        if (!telegram?.openTelegramLink) throw new Error('Telegram unavailable');
        telegram.openTelegramLink(url);
      },
    },
    profile: {
      api, theme, navigate:path=>router.navigate(path),
      setHistoryGuard:guard=>{allowHistory=guard;},
      setStatus: async status => {
        await api.profile.setStatus(status);
        const registration=validateRegistration(await api.registration.get());
        const current=store.get();
        if(current.kind==='ready')router.transition({userId:current.session.userId,...registration},'/profile');
      },
      remove: async () => {
        await deleteAndVerify(api);
        markDeleted();
      },
      accessChanged: recoverAccess,
    },
    registration: {
      setHistoryGuard: guard => { allowHistory = guard; },
      api,
      advance: advanceRegistration,
      navigate: path => router.navigate(path),
      retry: () => void retrySession(),
      accessChanged: recoverAccess,
    },
  }, navigator.onLine);
}, undefined, () => allowHistory());

async function advanceRegistration(next: Route, signal: AbortSignal) {
  const registration = validateRegistration(await api.registration.get());
  if (signal.aborted) return;
  const current = store.get();
  if (current.kind !== 'ready') return;
  router.transition({ userId: current.session.userId, ...registration }, next);
}

async function resumeDating() {
  const current = store.get();
  if (current.kind !== 'ready' || current.session.status !== 2) return;
  try {
    await api.profile.setStatus(1);
    // Повторная авторизация здесь не нужна.
    await refreshSession();
  } catch (error) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      recoverAccess(error.status);
    } else throw error;
  }
}

function markDeleted() {
  knownUserId = undefined;
  matchMemory.scrollTop = 0;
  store.set({ kind: 'deleted' });
}

async function refreshSession(fromForbidden = false) {
  if (refreshing || knownUserId === undefined) return;
  refreshing = true;
  const before = store.get();
  const id = knownUserId;
  store.set({ kind: 'loading' });
  try {
    const result = await readExistingSession(id, api);
    if (knownUserId !== id) return;
    if (result.kind === 'deleted') { markDeleted(); return; }
    // Не зацикливаем экран, если сервер по-прежнему запрещает конкретную операцию.
    if (fromForbidden && before.kind === 'ready' && result.kind === 'ready' &&
      before.session.status === result.session.status &&
      before.session.next_step === result.session.next_step) {
      store.set({ kind: 'unavailable' });
    } else store.set(result);
  } finally { refreshing = false; }
}

function recoverAccess(status: 401 | 403) {
  if (status === 401) store.set({ kind: 'unauthorized' });
  else if (knownUserId !== undefined) void refreshSession(true);
  else store.set({ kind: 'unavailable' });
}

function retrySession() {
  return knownUserId === undefined ? launch() : refreshSession();
}

let starting = false;

async function launch() {
  if (starting) return;

  starting = true;
  store.set({ kind: 'loading' });

  try {
    const result = await startSession(initData, api);
    if (result.kind === 'ready') knownUserId = result.session.userId;
    store.set(result);
  } finally {
    starting = false;
  }
}

telegram?.ready();

if (initData.trim()) {
  telegram?.expand();
}

void launch();
