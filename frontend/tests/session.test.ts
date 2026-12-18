import { describe, expect, it, vi } from 'vitest';
import { createApiClient } from '../src/api/client';
import { createEndpoints } from '../src/api/endpoints';
import { startSession } from '../src/auth/session';

function setup(initData = 'test-init-data') {
  const fetcher = vi.fn<typeof fetch>();
  const api = createEndpoints(
    createApiClient(() => initData, fetcher),
  );

  return { fetcher, start: () => startSession(initData, api) };
}

describe('Запуск сессии', () => {
  it('не отправляет запросов вне Telegram', async () => {
    const { fetcher, start } = setup('');

    expect(await start()).toEqual({ kind: 'outside-telegram' });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it.each([
    [0, 'username'],
    [0, 'music'],
    [0, 'personal'],
    [0, 'photos'],
    [0, 'filters'],
    [0, 'preview'],
    [1, 'feed'],
    [2, 'paused'],
    [3, 'blocked'],
  ] as const)('обрабатывает состояние %i / %s', async (status, step) => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json({ id: 42, status }));
    fetcher.mockResolvedValueOnce(Response.json({
      status,
      next_step: step,
    }));

    expect(await start()).toEqual({
      kind: 'ready',
      session: { userId: 42, status, next_step: step },
    });

    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(fetcher).toHaveBeenNthCalledWith(
      1, '/api/v1/auth', expect.objectContaining({ method: 'POST' }),
    );
    expect(fetcher).toHaveBeenNthCalledWith(
      2, '/api/v1/registration', expect.objectContaining({ method: 'GET' }),
    );

    for (const [, options] of fetcher.mock.calls) {
      expect(new Headers(options?.headers).get('Authorization'))
        .toBe('tma test-init-data');
    }
  });

  it.each([
    [401, 'unauthorized'],
    [403, 'username-required'],
    [429, 'unavailable'],
    [503, 'unavailable'],
    [500, 'unavailable'],
    [404, 'unexpected'],
  ] as const)('обрабатывает HTTP %i без повторного запроса', async (status, kind) => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json(
      { detail: 'test error' },
      { status },
    ));

    expect(await start()).toEqual({ kind });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('обрабатывает истечение сессии при получении регистрации', async () => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json({ id: 42, status: 0 }));
    fetcher.mockResolvedValueOnce(Response.json(null, { status: 401 }));

    expect(await start()).toEqual({ kind: 'unauthorized' });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it('обрабатывает сетевую ошибку', async () => {
    const { fetcher, start } = setup();

    fetcher.mockRejectedValueOnce(new TypeError('Network error'));

    expect(await start()).toEqual({ kind: 'unavailable' });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('не продолжает запуск при неверном ID', async () => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json({ id: 0, status: 0 }));

    expect(await start()).toEqual({ kind: 'unexpected' });
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('отклоняет несовместимые статус и шаг регистрации', async () => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json({ id: 42, status: 3 }));
    fetcher.mockResolvedValueOnce(Response.json({
      status: 3,
      next_step: 'feed',
    }));

    expect(await start()).toEqual({ kind: 'unexpected' });
  });

  it('использует актуальный статус регистрации', async () => {
    const { fetcher, start } = setup();

    fetcher.mockResolvedValueOnce(Response.json({ id: 42, status: 1 }));
    fetcher.mockResolvedValueOnce(Response.json({
      status: 3,
      next_step: 'blocked',
    }));

    expect(await start()).toEqual({
      kind: 'ready',
      session: { userId: 42, status: 3, next_step: 'blocked' },
    });
  });
});
