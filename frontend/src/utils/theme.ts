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