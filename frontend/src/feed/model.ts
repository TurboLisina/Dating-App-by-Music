import { readTracks } from '../tracks';
import { ApiError, ApiProtocolError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import type { Candidate, ReactionType } from '../types/api';

export interface FeedApi {
  feed: Endpoints['feed'];
  reactions: Pick<Endpoints['reactions'], 'send'>;
  media: Pick<Endpoints['media'], 'get'>;
}

export type FeedState =
  | { kind: 'loading' | 'empty' | 'deferred' }
  | { kind: 'card'; candidate: Candidate; sending: boolean }
  | { kind: 'matched'; name: string }
  | { kind: 'error'; error: unknown; uncertain: boolean };

function validId(id: unknown): id is number {
  return typeof id === 'number' && Number.isSafeInteger(id) && id > 0;
}

export function validateCandidate(value: Candidate | null): Candidate | null {
  if (value === null) return null;
  if (!value || !validId(value.id) || typeof value.name !== 'string' || !value.name.trim() ||
      !Number.isInteger(value.age) || value.age < 18 || !validId(value.city_id) ||
      typeof value.city_name !== 'string' || typeof value.description !== 'string' ||
      !Number.isFinite(value.compatibility) || value.compatibility < 0 || value.compatibility > 100 ||
      !Array.isArray(value.photos) || value.photos.length < 1 || value.photos.length > 6 ||
      !Array.isArray(value.favorite_tracks)) throw new ApiProtocolError();
  const photos = [...value.photos].sort((a, b) => a.position - b.position);
  if (photos.some((p, i) => !validId(p.id) || p.position !== i + 1) ||
      new Set(photos.map(p => p.id)).size !== photos.length) throw new ApiProtocolError();
  // Не переносим лишние поля ответа в модель публичной карточки.
  return { id: value.id, name: value.name, age: value.age, city_id: value.city_id,
    city_name: value.city_name, description: value.description, compatibility: value.compatibility,
    ...(typeof value.distance_km === 'number' && Number.isFinite(value.distance_km) && value.distance_km >= 0
      ? {distance_km: value.distance_km} : {}),
    photos: photos.map(({ id, position }) => ({ id, position })), favorite_tracks: readTracks(value.favorite_tracks) };
}

export function displayedScore(value: number) {
  return Math.round(value);
}

export function createFeedController(
  api: Pick<FeedApi, 'feed' | 'reactions'>,
  render: (state: FeedState) => void,
  accessChanged: (status: 401 | 403) => void,
) {
  let state: FeedState = { kind: 'loading' };
  let alive = true;
  let request: AbortController | undefined;
  let sending = false;
  let nearby = false;
  const deferred = new Set<number>();
  function switchArea() {
    if (sending || !alive) return;
    nearby = !nearby;
    return load();
  }
  function set(next: FeedState) {
    if (!alive) return;
    state = next;
    render(next);
  }
  function handle(error: unknown, uncertain: boolean) {
    if (!alive) return;
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      accessChanged(error.status);
      return;
    }
    set({ kind: 'error', error, uncertain });
  }
  async function load(deferredId?: number) {
    if (!alive || sending) return;
    if (deferredId === undefined) deferred.clear();
    else deferred.add(deferredId);
    request?.abort();
    const current = new AbortController();
    request = current;
    set({ kind: 'loading' });
    try {
      const candidate = validateCandidate(await api.feed.next(current.signal, nearby));
      if (!current.signal.aborted && alive) set(candidate && deferred.has(candidate.id)
        ? { kind: 'deferred' } : candidate
        ? { kind: 'card', candidate, sending: false } : { kind: 'empty' });
    } catch (error) {
      if (!current.signal.aborted) handle(error, false);
    }
  }
  async function react(type: ReactionType) {
    if (!alive || sending || state.kind !== 'card') return;
    const candidate = state.candidate;
    sending = true;
    set({ kind: 'card', candidate, sending: true });
    try {
      const result = nearby
        ? await api.reactions.send(candidate.id, type, true)
        : await api.reactions.send(candidate.id, type);
      if (!alive) return;
      if (!result || typeof result.matched !== 'boolean' || (result.matched && type !== 1))
        throw new ApiProtocolError();
      sending = false;
      if (result.matched) set({ kind: 'matched', name: candidate.name });
      else await load(type === 3 ? candidate.id : undefined);
    } catch (error) {
      sending = false;
      if (!alive) return;
      if (error instanceof ApiError && error.status === 409) await load();
      else handle(error, true);
    } finally { sending = false; }
  }
  return { load, react, switchArea, get nearby() { return nearby; }, dispose() { alive = false; request?.abort(); } };
}
