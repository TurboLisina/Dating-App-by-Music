import type { YandexResult } from '../registration/yandex';
import type { ApiClient } from './client';
import type {
  AuthResponse, Candidate, Filters, IdResponse, ImportPreview, ImportSaved,
  ManualMusicStats, MatchSummary, MusicProfile, NamedItem, OwnProfile, Photo,
  ProfilePatch, ProfileStatusState, PublishedState, ReactionType,
  RegistrationState, SavedFilters,
} from '../types/api';

function searchQuery(q: string) {
  return new URLSearchParams({ q }).toString();
}

function importForm(file: File, confirm: boolean) {
  const form = new FormData();
  form.append('file', file);
  form.append('confirm', String(confirm));
  return form;
}

export function createEndpoints(api: ApiClient) {
  return {
    auth: () => api.json<AuthResponse>('/auth', { method: 'POST' }),

    tracks: {
      search: (q: string, signal: AbortSignal) =>
        api.json<unknown[]>(`/music/tracks/search?${searchQuery(q)}`, { signal }),
      save: (track_ids: string[]) => api.json<unknown[]>("/music/favorite-tracks", {
        method: "PUT", json: { track_ids },
      }),
    },

    registration: {
      get: () => api.json<RegistrationState>('/registration'),
      complete: () => api.json<PublishedState>('/registration/complete', { method: 'POST' }),
    },

    profile: {
      get: () => api.json<OwnProfile>('/profile'),
      update: (data: ProfilePatch) =>
        api.json<IdResponse>('/profile', { method: 'PATCH', json: data }),
      setStatus: (status: 1 | 2) =>
        api.json<ProfileStatusState>('/profile/status', { method: 'PUT', json: { status } }),
      remove: () => api.empty('/profile', { method: 'DELETE' }),
    },

    media: {
      upload(file: File) {
        const form = new FormData();
        form.append('file', file);
        return api.json<Photo>('/media', { method: 'POST', form });
      },
      get: (id: number, signal?: AbortSignal, nearby = false) =>
        api.blob(`/media/${id}${nearby ? '?nearby=true' : ''}`, { signal }),
      remove: (id: number) => api.empty(`/media/${id}`, { method: 'DELETE' }),
      order: (media_ids: number[]) =>
        api.empty('/media/order', { method: 'PUT', json: { media_ids } }),
    },

    music: {
      exportify: (file: File, previewId?: string) => {
        const form = importForm(file, !!previewId);
        if (previewId) form.append('preview_id', previewId);
        return api.json<YandexResult>('/music/import/exportify', { method: 'POST', form });
      },
      yandex: (url: string, previewId?: string) => api.json<YandexResult>('/music/import/yandex', {
        method: 'POST', json: previewId === undefined ? { url } : { url, confirm: true, preview_id: previewId },
      }),
      search: (q: string, signal?: AbortSignal) =>
        api.json<NamedItem[]>(`/music/artists?${searchQuery(q)}`, { signal }),
      select: (artist_ids: number[]) =>
        api.json<ManualMusicStats>('/music/artists', { method: 'PUT', json: { artist_ids } }),
      get: () => api.json<MusicProfile | null>('/music/profile'),
      preview: (file: File) =>
        api.json<ImportPreview>('/music/import', { method: 'POST', form: importForm(file, false) }),
      confirm: (file: File) =>
        api.json<ImportSaved>('/music/import', { method: 'POST', form: importForm(file, true) }),
    },

    cities: {
      search: (q: string, signal?: AbortSignal) =>
        api.json<NamedItem[]>(`/cities?${searchQuery(q)}`, { signal }),
    },

    filters: {
      get: () => api.json<SavedFilters>('/filters'),
      save: (data: Filters) =>
        api.json<Filters>('/filters', { method: 'PUT', json: data }),
    },

    feed: {
      next: (signal?: AbortSignal, nearby = false) =>
        api.json<Candidate | null>(nearby ? '/feed/next?nearby=true' : '/feed/next', { signal }),
    },

    reactions: {
      send: (receiver_id: number, reaction_type: ReactionType, nearby = false) =>
        api.json<{ matched: boolean }>(nearby ? '/reactions?nearby=true' : '/reactions', {
          method: 'POST', json: { receiver_id, reaction_type },
        }),
      resetDislikes: () => api.empty('/reactions/dislikes', { method: 'DELETE' }),
      resetPostponed: () => api.empty('/reactions/postponed', { method: 'DELETE' }),
    },

    matches: {
      list: (signal?: AbortSignal) => api.json<MatchSummary[]>('/matches', { signal }),
      get: (id: number, signal?: AbortSignal) => api.json<Candidate>(`/matches/${id}`, { signal }),
      contact: (id: number, signal?: AbortSignal) =>
        api.json<{ telegram_username: string }>(`/matches/${id}/contact`, { signal }),
      remove: (id: number) => api.empty(`/matches/${id}`, { method: 'DELETE' }),
    },
  };
}

export type Endpoints = ReturnType<typeof createEndpoints>;
