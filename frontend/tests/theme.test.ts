import { describe, expect, it } from 'vitest';
import { resolveInitialTheme } from '../src/utils/theme';

describe('Начальная тема', () => {
  it('предпочитает сохранённый выбор пользователя', () => {
    expect(resolveInitialTheme('light', 'dark')).toBe('light');
    expect(resolveInitialTheme('dark', 'light')).toBe('dark');
  });

  it('использует тему телеги при отсутствии выбора', () => {
    expect(resolveInitialTheme(null, 'light')).toBe('light');
    expect(resolveInitialTheme(null, 'dark')).toBe('dark');
  });

  it('использует тёмную тему без телеги и валидного выбора', () => {
    expect(resolveInitialTheme('invalid', undefined)).toBe('dark');
  });
});