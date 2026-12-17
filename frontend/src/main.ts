import './styles/global.css';
import { createApiClient } from './api/client';
import { createEndpoints } from './api/endpoints';
import { startSession } from './auth/session';
import { getTelegramWebApp } from './telegram';
import type { RegistrationStep } from './types/api';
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

const statusElement = document.querySelector<HTMLParagraphElement>(
  '#startup-status',
);

if (!statusElement) {
  throw new Error('Не найден элемент startup-status');
}

telegram?.ready();

if (initData.trim()) {
  telegram?.expand();
}

const api = createEndpoints(createApiClient(() => initData));

const stepMessages: Record<RegistrationStep, string> = {
  username: 'Укажи имя пользователя в Telegram и открой приложение заново.',
  music: 'Следующий шаг: музыкальный профиль.',
  personal: 'Следующий шаг: личные данные.',
  photos: 'Следующий шаг: фотографии.',
  filters: 'Следующий шаг: фильтры поиска.',
  preview: 'Следующий шаг: предпросмотр анкеты.',
  feed: 'Авторизация успешна. Анкета активна.',
  paused: 'Твоя анкета на паузе.',
  blocked: 'Твоя анкета заблокирована.',
};

const errorMessages = {
  'outside-telegram': 'Открой приложение через Telegram.',
  unauthorized: 'Сессия недействительна. Открой приложение заново.',
  'username-required': 'Укажи имя пользователя в Telegram и открой приложение заново.',
  unavailable: 'Сервер временно недоступен. Попробуй позже.',
  unexpected: 'Не удалось запустить приложение. Попробуй позже.',
};

void startSession(initData, api).then((result) => {
  statusElement.textContent = result.kind === 'ready'
    ? stepMessages[result.session.next_step]
    : errorMessages[result.kind];
});