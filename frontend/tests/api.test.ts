import { describe, expect, it, vi } from 'vitest';

import {
  ApiConnectionError,
  ApiError,
  ApiProtocolError,
  createApiClient,
} from '../src/api/client';

import { createEndpoints } from '../src/api/endpoints';

function setup(response: Response) {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response);

  const api = createApiClient(
    () => 'synthetic-init-data',
    fetcher,
  );

  return {
    fetcher,
    api,
    endpoints: createEndpoints(api),
  };
}

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json',
    },
  });
}

describe('API-клиент', () => {
  it('передаёт авторизацию только в заголовке', async () => {
    const { fetcher, endpoints } = setup(
      json({ id: 42, status: 0 }),
    );

    expect(await endpoints.auth()).toEqual({
      id: 42,
      status: 0,
    });

    const [url, options] = fetcher.mock.calls[0];

    expect(url).toBe('/api/v1/auth');
    expect(options?.method).toBe('POST');

    expect(
      new Headers(options?.headers).get('Authorization'),
    ).toBe('tma synthetic-init-data');

    expect(options?.body).toBeUndefined();
    expect(options?.redirect).toBe('error');
  });

  it('не отправляет запрос без initData', async () => {
    const fetcher = vi.fn<typeof fetch>();

    const client = createApiClient(() => '', fetcher);

    await expect(
      client.json('/profile'),
    ).rejects.toMatchObject({ status: 401 });

    expect(fetcher).not.toHaveBeenCalled();
  });

  it('отклоняет путь за пределами API', async () => {
    const { fetcher, api } = setup(json(null));

    await expect(
      api.json('/../outside'),
    ).rejects.toBeInstanceOf(TypeError);

    expect(fetcher).not.toHaveBeenCalled();
  });

  it('передаёт JSON реакции без ID инициатора', async () => {
    const { fetcher, endpoints } = setup(
      json({ matched: true }),
    );

    expect(
      await endpoints.reactions.send(205, 1),
    ).toEqual({ matched: true });

    const [url, options] = fetcher.mock.calls[0];

    expect(url).toBe('/api/v1/reactions');
    expect(options?.method).toBe('POST');

    expect(
      new Headers(options?.headers).get('Content-Type'),
    ).toBe('application/json');

    expect(JSON.parse(String(options?.body))).toEqual({
      receiver_id: 205,
      reaction_type: 1,
    });
  });

  it('кодирует поисковый запрос и передаёт сигнал отмены', async () => {
    const { fetcher, endpoints } = setup(json([]));

    const signal = new AbortController().signal;

    expect(
      await endpoints.music.search('A&B %', signal),
    ).toEqual([]);

    const [url, options] = fetcher.mock.calls[0];

    expect(url).toBe('/api/v1/music/artists?q=A%26B+%25');
    expect(options?.signal).toBe(signal);
  });

  it('сохраняет JSON null для пустой ленты', async () => {
    const { endpoints } = setup(json(null));

    expect(await endpoints.feed.next()).toBeNull();
  });

  it('обрабатывает 204 без чтения JSON', async () => {
    const { fetcher, endpoints } = setup(
      new Response(null, { status: 204 }),
    );

    expect(
      await endpoints.matches.remove(205),
    ).toBeUndefined();

    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/matches/205');

    expect(
      fetcher.mock.calls[0][1]?.method,
    ).toBe('DELETE');
  });

  it('возвращает бинарное фото', async () => {
    const { endpoints } = setup(
      new Response(new Uint8Array([1, 2, 3]), {
        headers: {
          'Content-Type': 'image/webp',
        },
      }),
    );

    const blob = await endpoints.media.get(101);

    expect(blob.type).toBe('image/webp');
    expect(blob.size).toBe(3);
  });

  it('передаёт ошибку 422 со структурированным detail', async () => {
    const detail = [
      {
        loc: ['body', 'name'],
        msg: 'Invalid',
        type: 'value_error',
      },
    ];

    const { endpoints } = setup(json({ detail }, 422));

    await expect(
      endpoints.profile.update({ name: '' }),
    ).rejects.toMatchObject({
      status: 422,
      detail,
    });
  });

  it('обрабатывает не-JSON ошибку сервера', async () => {
    const { endpoints } = setup(
      new Response('Bad Gateway', { status: 502 }),
    );

    await expect(
      endpoints.profile.get(),
    ).rejects.toBeInstanceOf(ApiError);
  });

  it('не повторяет изменяющий запрос при сетевой ошибке', async () => {
    const fetcher = vi.fn<typeof fetch>().mockRejectedValue(
      new TypeError('network'),
    );

    const endpoints = createEndpoints(
      createApiClient(() => 'synthetic', fetcher),
    );

    await expect(
      endpoints.reactions.send(205, 1),
    ).rejects.toBeInstanceOf(ApiConnectionError);

    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('отличает некорректный успешный JSON от ошибки HTTP', async () => {
    const { endpoints } = setup(
      new Response('not json'),
    );

    await expect(
      endpoints.profile.get(),
    ).rejects.toBeInstanceOf(ApiProtocolError);
  });

  it('передаёт TXT в FormData без ручного Content-Type', async () => {
    const file = new File(
      ['Muse - Uprising'],
      'music.txt',
    );

    const { fetcher, endpoints } = setup(
      json({ saved: false }),
    );

    await endpoints.music.preview(file);

    const [url, options] = fetcher.mock.calls[0];

    expect(url).toBe('/api/v1/music/import');
    expect(options?.method).toBe('POST');

    expect(
      new Headers(options?.headers).has('Content-Type'),
    ).toBe(false);

    const form = options?.body as FormData;

    expect(form.get('confirm')).toBe('false');
    expect(form.get('file')).toBe(file);
  });

  it('подтверждает TXT повторной отправкой файла', async () => {
    const file = new File(
      ['Muse - Uprising'],
      'music.txt',
    );

    const { fetcher, endpoints } = setup(
      json({ saved: true, revision: 1 }),
    );

    await endpoints.music.confirm(file);

    const form = fetcher.mock.calls[0][1]?.body as FormData;

    expect(form.get('confirm')).toBe('true');
    expect(form.get('file')).toBe(file);
  });
});