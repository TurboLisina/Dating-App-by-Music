import { ApiError, ApiProtocolError } from '../api/client';

export interface YandexResult {
  preview_id: string;
  saved: boolean;
  revision?: number;
  unique_tracks: number;
  skipped_tracks?: number;
  duplicate_tracks: number;
  collaborations: number;
  known_tracks: number;
  unknown_tracks: number;
  total_tracks: number;
  artist_counts: Record<string,number>;
}

export function playlistLink(raw: string) {
  const clean = raw.trim().split(/[?#]/)[0].replace(/\/+$/, '');
  const match = /^https:\/\/(music\.yandex\.(?:ru|com|by|kz))(\/.*)$/i.exec(clean);
  if (!match || raw.trim().length > 2048) return null;
  const path = match[2];
  const id = /^\/playlists\/([A-Za-z0-9_.-]{1,128})$/.exec(path) ??
    /^\/users\/([A-Za-z0-9_.@-]{1,128})\/playlists\/[0-9]{1,20}$/.exec(path);
  return id && !['.', '..'].includes(id[1]) ? 'https://' + match[1].toLowerCase() + path : null;
}

export function checkImport(r: YandexResult, expected?: string) {
  if (!r || typeof r.preview_id !== 'string' || !/^[a-f0-9]{64}$/.test(r.preview_id) ||
      r.saved !== (expected !== undefined) ||
      (expected !== undefined && (expected !== r.preview_id || !Number.isSafeInteger(r.revision) || r.revision! < 1)) ||
      ![r.unique_tracks,r.duplicate_tracks,r.collaborations,r.known_tracks,r.unknown_tracks,r.total_tracks]
        .every(n=>Number.isSafeInteger(n) && n>=0) ||
      !r.unique_tracks || r.collaborations>r.unique_tracks || r.known_tracks<1 ||
      r.known_tracks+r.unknown_tracks!==r.total_tracks ||
      !r.artist_counts || typeof r.artist_counts!=='object' || Array.isArray(r.artist_counts) ||
      !Object.keys(r.artist_counts).length) throw new ApiProtocolError();
  return r;
}

export function importError(e: unknown) {
  if (e instanceof ApiError) {
    if (e.status===409) return 'Плейлист изменился. Проверь его ещё раз.';
    if (e.status===422) return e.detail==='No known artists' ? 'Исполнители не найдены в каталоге DAM.' :
      'Проверь прямую ссылку. Плейлист должен быть открытым и доступным целиком.';
    if (e.status===502) return 'Яндекс Музыка не ответила. Попробуй позже.';
    if (e.status===404 || e.status===503) return 'Импорт сейчас недоступен. Можно выбрать исполнителей вручную.';
    if (e.status===429) return 'Слишком много запросов. Попробуй позже.';
  }
  return 'Не удалось проверить плейлист. Попробуй ещё раз.';
}
