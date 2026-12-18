import type { SessionResult } from './auth/session';

export type AppState = { kind: 'loading' } | { kind: 'deleted' } | SessionResult;

export function createStore() {
  let state: AppState = { kind: 'loading' };
  const listeners = new Set<(state: AppState) => void>();

  return {
    get(): AppState {
      return state;
    },

    set(next: AppState): void {
      state = next;

      for (const listener of [...listeners]) {
        listener(state);
      }
    },

    subscribe(listener: (state: AppState) => void): () => void {
      listeners.add(listener);

      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export type AppStore = ReturnType<typeof createStore>;
