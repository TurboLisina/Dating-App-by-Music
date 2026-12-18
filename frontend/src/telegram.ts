interface TelegramWebApp {
  readonly initData: string;
  readonly colorScheme: 'light' | 'dark';
  ready(): void;
  expand(): void;
  openTelegramLink?(url: string): void;
}

export function getTelegramWebApp(): TelegramWebApp | undefined {
  const host = window as Window & {
    Telegram?: { WebApp?: TelegramWebApp };
  };

  return host.Telegram?.WebApp;
}
