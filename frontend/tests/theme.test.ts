import { describe, expect, it, vi } from 'vitest';
import { createThemeController, resolveInitialTheme } from '../src/utils/theme';

describe('Начальная тема', () => {
  it('предпочитает сохранённый выбор пользователя', () => {
    expect(resolveInitialTheme('light', 'dark')).toBe('light');
    expect(resolveInitialTheme('dark', 'light')).toBe('dark');
  });

  it('использует тему Telegram при отсутствии выбора', () => {
    expect(resolveInitialTheme(null, 'light')).toBe('light');
    expect(resolveInitialTheme(null, 'dark')).toBe('dark');
  });

  it('использует тёмную тему без Telegram и валидного выбора', () => {
    expect(resolveInitialTheme('invalid', undefined)).toBe('dark');
  });
});

describe('Управление темой', () => {
  it('применяет тему Telegram при запуске', () => {
    const apply = vi.fn();
    const theme = createThemeController('light', apply);

    expect(theme.get()).toBe('light');
    expect(apply).toHaveBeenCalledExactlyOnceWith('light');
  });

  it('сохраняет и сразу применяет выбор пользователя', () => {
    const apply = vi.fn();
    const storage = {
      getItem: vi.fn(() => 'dark'),
      setItem: vi.fn(),
    };

    const theme = createThemeController('light', apply, storage);
    expect(theme.get()).toBe('dark');

    theme.set('light');

    expect(theme.get()).toBe('light');
    expect(apply).toHaveBeenLastCalledWith('light');
    expect(storage.setItem).toHaveBeenCalledExactlyOnceWith('dam-theme', 'light');
  });

  it('не прерывает работу при недоступном хранилище', () => {
    const apply = vi.fn();

    const storage = {
      getItem() { throw new Error('storage unavailable'); },
      setItem() { throw new Error('storage unavailable'); },
    };

    const theme = createThemeController('dark', apply, storage);

    expect(() => theme.set('light')).not.toThrow();
    expect(theme.get()).toBe('light');
    expect(apply).toHaveBeenLastCalledWith('light');
  });
});
