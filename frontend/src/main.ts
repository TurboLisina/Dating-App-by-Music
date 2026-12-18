import './styles/global.css';
import { createApiClient } from './api/client';
import { createEndpoints } from './api/endpoints';
import { startSession } from './auth/session';
import { createRouter, type Route } from './router';
import { createStore, type AppState } from './store';
import { getTelegramWebApp } from './telegram';
import { resolveInitialTheme } from './utils/theme';

const telegram = getTelegramWebApp();
const initData = telegram?.initData ?? '';

let savedTheme: string | null = null;

try {
  savedTheme = localStorage.getItem('dam-theme');
} catch {
  // Хранилище может быть недоступно.
}

document.documentElement.dataset.theme = resolveInitialTheme(
  savedTheme,
  telegram?.colorScheme,
);

const app = document.querySelector<HTMLElement>('#app');

if (!app) {
  throw new Error('Не найден элемент app');
}

const root = app;
const api = createEndpoints(createApiClient(() => initData));
const store = createStore();

const titles: Record<Route, string> = {
  '/welcome': 'DAM',
  '/registration/username': 'Имя пользователя',
  '/registration/music': 'Твоя музыка',
  '/registration/personal': 'Расскажи о себе',
  '/registration/photos': 'Твои фотографии',
  '/registration/filters': 'Фильтры поиска',
  '/registration/preview': 'Предпросмотр анкеты',
  '/feed': 'Лента',
  '/matches': 'Симпатии',
  '/profile': 'Профиль',
  '/paused': 'Анкета на паузе',
  '/blocked': 'Анкета заблокирована',
};

const messages: Partial<Record<Route, string>> = {
  '/welcome': 'Знакомства по музыкальным вкусам.',
  '/registration/username': 'Укажи имя пользователя в Telegram и открой приложение заново.',
  '/paused': 'Твоя анкета скрыта из ленты. Симпатии остаются доступными.',
  '/blocked': 'Доступ к приложению ограничен.',
};

const errors = {
  loading: 'Подключение...',
  'outside-telegram': 'Открой приложение через Telegram.',
  unauthorized: 'Сессия недействительна. Открой приложение заново.',
  'username-required': 'Укажи имя пользователя в Telegram и открой приложение заново.',
  unavailable: 'Сервер временно недоступен. Попробуй позже.',
  unexpected: 'Не удалось запустить приложение. Попробуй позже.',
};

function button(text: string, action: () => void): HTMLButtonElement {
  const element = document.createElement('button');
  element.type = 'button';
  element.textContent = text;
  element.addEventListener('click', action);
  return element;
}

function render(state: AppState, route: Route | null) {
  const title = document.createElement('h1');
  const message = document.createElement('p');

  root.replaceChildren(title);
  message.setAttribute('role', 'status');

  if (state.kind !== 'ready' || route === null) {
    title.textContent = 'DAM';

    if (state.kind !== 'ready') {
      message.textContent = errors[state.kind];
      root.append(message);

      if (state.kind === 'unavailable' || state.kind === 'unexpected') {
        root.append(button('Повторить', () => void launch()));
      }
    }

    return;
  }

  title.textContent = titles[route];

  const text = messages[route];

  if (text) {
    message.textContent = text;
    root.append(message);
  }

  if (route === '/welcome') {
    root.append(button('Начать', () => router.navigate('/registration/music')));
  }

  if (state.session.status === 1 || state.session.status === 2) {
    const nav = document.createElement('nav');
    nav.setAttribute('aria-label', 'Основные разделы');

    const tabs: [string, Route][] = [
      ['Лента', state.session.status === 1 ? '/feed' : '/paused'],
      ['Симпатии', '/matches'],
      ['Профиль', '/profile'],
    ];

    for (const [label, path] of tabs) {
      const tab = button(label, () => router.navigate(path));

      if (path === route) {
        tab.setAttribute('aria-current', 'page');
        tab.disabled = true;
      }

      nav.append(tab);
    }

    root.append(nav);
  }
}

const router = createRouter(store, render);

let starting = false;

async function launch() {
  if (starting) {
    return;
  }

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