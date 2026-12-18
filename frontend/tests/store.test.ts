import { describe, expect, it, vi } from 'vitest';
import { createStore, type AppState } from '../src/store';

describe('Состояние приложения', () => {
  it('начинает с состояния загрузки', () => {
    expect(createStore().get()).toEqual({ kind: 'loading' });
  });

  it('сохраняет состояние и уведомляет подписчиков', () => {
    const store = createStore();
    const listener = vi.fn();
    const state: AppState = {
      kind: 'ready',
      session: { userId: 42, status: 0, next_step: 'music' },
    };

    store.subscribe(listener);
    store.set(state);

    expect(store.get()).toEqual(state);
    expect(listener).toHaveBeenCalledExactlyOnceWith(state);
  });

  it('удаляет подписчика и не делит состояние между экземплярами', () => {
    const store = createStore();
    const other = createStore();
    const listener = vi.fn();
    const unsubscribe = store.subscribe(listener);

    unsubscribe();
    store.set({ kind: 'unauthorized' });

    expect(listener).not.toHaveBeenCalled();
    expect(other.get()).toEqual({ kind: 'loading' });
  });
});
