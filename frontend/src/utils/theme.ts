export type Theme = 'light' | 'dark';

export function resolveInitialTheme(
  saved: string | null | undefined,
  telegramTheme: string | undefined,
): Theme {
  if (saved === 'light' || saved === 'dark') return saved;

  if (telegramTheme === 'light' || telegramTheme === 'dark') {
    return telegramTheme;
  }

  return 'dark';
}

const storageKey = 'dam-theme';

export function createThemeController(
  telegramTheme: string | undefined,
  apply: (theme: Theme) => void,
  storage?: Pick<Storage, 'getItem' | 'setItem'>,
) {
  let saved: string | null = null;

  try {
    saved = storage?.getItem(storageKey) ?? null;
  } catch {
    // Хранилище может быть недоступно.
  }

  let current = resolveInitialTheme(saved, telegramTheme);
  apply(current);

  return {
    get: () => current,

    set(theme: Theme) {
      current = theme;
      apply(theme);

      try {
        storage?.setItem(storageKey, theme);
      } catch {
        // Тема останется активной до закрытия приложения.
      }
    },
  };
}

export type ThemeController = ReturnType<typeof createThemeController>;
