// Последний запрос побеждает, в том числе при очистке поля и выходе с экрана.
export function latestSearch<T>(
  fetchItems: (query: string, signal: AbortSignal) => Promise<T>,
  result: (items: T) => void,
  failure: (error: unknown) => void,
  delay = 250,
) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;
  let version = 0;
  function cancel() {
    version++;
    clearTimeout(timer);
    controller?.abort();
  }
  return {
    cancel,
    run(query: string) {
      cancel();
      const current = version;
      timer = setTimeout(async () => {
        const pending = new AbortController();
        controller = pending;
        try {
          const items = await fetchItems(query, pending.signal);
          if (current === version && !pending.signal.aborted) result(items);
        } catch (error) {
          if (current === version && !pending.signal.aborted) failure(error);
        }
      }, delay);
    },
  };
}
