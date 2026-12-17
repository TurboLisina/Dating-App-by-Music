import './styles/global.css';
import { resolveInitialTheme } from './utils/theme';

let savedTheme: string | null = null;

try {
  savedTheme = localStorage.getItem('dam-theme');
} catch {
  // Хранилище может быть недоступно в браузере.
}

const telegram = (window as Window & {
  Telegram?: { WebApp?: { colorScheme?: string } };
}).Telegram;

document.documentElement.dataset.theme = resolveInitialTheme(
  savedTheme,
  telegram?.WebApp?.colorScheme,
);