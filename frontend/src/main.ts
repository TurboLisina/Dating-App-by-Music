import './styles/global.css';
import { createApiClient } from './api/client';
import { createEndpoints } from './api/endpoints';
import { startSession, validateRegistration } from './auth/session';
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
let allowHistory = () => true;
let disposeScreen: (() => void) | void;
const router = createRouter(store, (state, route) => {
  disposeScreen?.();
  allowHistory = () => true;
  disposeScreen = renderScreen(app, state, route, {
    navigate: path => router.navigate(path),
    retry: () => void launch(),
    resume: resumeDating,
    theme,
    feed: {
      api, navigate: path => router.navigate(path),
      accessChanged: status => {
        if (status === 401) store.set({ kind: 'unauthorized' });
        else store.set({ kind: 'unavailable' });
      },
    },
    matches: {
      api, memory: matchMemory, navigate: path => router.navigate(path),
      accessChanged: status => store.set({kind: status === 401 ? 'unauthorized' : 'unavailable'}),
      openContact: url => {
        if (!telegram?.openTelegramLink) throw new Error('Telegram unavailable');
        telegram.openTelegramLink(url);
      },
    },
    registration: {
      setHistoryGuard: guard => { allowHistory = guard; },
      api,
      advance: advanceRegistration,
      navigate: path => router.navigate(path),
      retry: () => void launch(),
      accessChanged: status => {
        if (status === 401) store.set({ kind: 'unauthorized' });
        else store.set({ kind: 'unavailable' });
      },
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
  await api.profile.setStatus(1);
  // Получаем актуальное состояние с сервера, не подменяем статус локально.
  await launch();
}

let starting = false;

async function launch() {
  if (starting) return;

  starting = true;
  store.set({ kind: 'loading' });

  try {
    store.set(await startSession(initData, api));
  } finally {
    starting = false;
  }
}

telegram?.ready();

if (initData.trim()) {
  telegram?.expand();
}

void launch();
