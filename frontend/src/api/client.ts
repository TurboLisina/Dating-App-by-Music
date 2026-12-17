export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly detail: unknown,
  ) {
    super(`HTTP ${status}`);
    this.name = 'ApiError';
  }
}

export class ApiConnectionError extends Error {
  constructor() {
    super('Не удалось связаться с сервером');
    this.name = 'ApiConnectionError';
  }
}

export class ApiProtocolError extends Error {
  constructor() {
    super('Неожиданный формат ответа сервера');
    this.name = 'ApiProtocolError';
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  json?: unknown;
  form?: FormData;
  signal?: AbortSignal;
}

type ApiPath = `/${string}`;

export function createApiClient(
  getInitData: () => string,
  fetcher: typeof fetch = fetch,
) {
  async function request(
    path: ApiPath,
    options: RequestOptions = {},
  ) {
    const initData = getInitData();

    if (!initData.trim()) {
      throw new ApiError(401, null);
    }

    // Запросы отправляются только на собственный API.
    const url = new URL('/api/v1' + path, 'https://dam.invalid');

    if (
      url.origin !== 'https://dam.invalid' ||
      !url.pathname.startsWith('/api/v1/') ||
      url.hash
    ) {
      throw new TypeError('Недопустимый путь API');
    }

    if (options.form && options.json !== undefined) {
      throw new TypeError(
        'Нельзя одновременно передавать JSON и FormData',
      );
    }

    const headers = new Headers({
      Authorization: 'tma ' + initData,
    });

    let body: BodyInit | undefined = options.form;

    if (options.json !== undefined) {
      headers.set('Content-Type', 'application/json');
      body = JSON.stringify(options.json);
    }

    let response: Response;

    try {
      response = await fetcher(url.pathname + url.search, {
        method: options.method ?? 'GET',
        headers,
        body,
        signal: options.signal,
        credentials: 'omit',
        redirect: 'error',
        cache: 'no-store',
      });
    } catch (error) {
      if (
        options.signal?.aborted ||
        (error instanceof Error && error.name === 'AbortError')
      ) {
        throw error;
      }

      throw new ApiConnectionError();
    }

    if (!response.ok) {
      let detail: unknown = null;

      try {
        const payload: unknown = await response.json();

        if (
          payload &&
          typeof payload === 'object' &&
          'detail' in payload
        ) {
          detail = payload.detail;
        }
      } catch {
        // Сервер может вернуть ошибку без JSON.
      }

      throw new ApiError(response.status, detail);
    }

    return response;
  }

  return {
    async json<T>(
      path: ApiPath,
      options?: RequestOptions,
    ): Promise<T> {
      const response = await request(path, options);

      if (response.status === 204) {
        throw new ApiProtocolError();
      }

      try {
        return await response.json() as T;
      } catch (error) {
        if (
          options?.signal?.aborted ||
          (error instanceof Error && error.name === 'AbortError')
        ) {
          throw error;
        }

        throw new ApiProtocolError();
      }
    },

    async empty(
      path: ApiPath,
      options?: RequestOptions,
    ): Promise<void> {
      const response = await request(path, options);

      if (response.status !== 204) {
        throw new ApiProtocolError();
      }
    },

    async blob(
      path: ApiPath,
      options?: RequestOptions,
    ): Promise<Blob> {
      const response = await request(path, options);

      if (response.status === 204) {
        throw new ApiProtocolError();
      }

      return response.blob();
    },
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;