import { readTracks } from '../tracks';
import { ApiProtocolError } from '../api/client';
import type { Candidate, MatchSummary, Photo } from '../types/api';

function id(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}
function identity(value: MatchSummary | Candidate) {
  if (!value || !id(value.id) || typeof value.name !== 'string' || !value.name.trim() ||
      !Number.isInteger(value.age) || value.age < 18 || !id(value.city_id) ||
      typeof value.city_name !== 'string' || !Number.isFinite(value.compatibility) ||
      value.compatibility < 0 || value.compatibility > 100) throw new ApiProtocolError();
  return { id: value.id, name: value.name, age: value.age, city_id: value.city_id,
    city_name: value.city_name, compatibility: value.compatibility };
}
function photo(value: Photo): Photo {
  if (!value || !id(value.id) || !Number.isInteger(value.position) || value.position < 1 ||
      value.position > 6) throw new ApiProtocolError();
  return { id: value.id, position: value.position };
}
export function validateMatches(values: MatchSummary[]): MatchSummary[] {
  if (!Array.isArray(values)) throw new ApiProtocolError();
  const result = values.map(value => ({
    ...identity(value), photo: value.photo === null ? null : photo(value.photo),
  }));
  if (new Set(result.map(value => value.id)).size !== result.length) throw new ApiProtocolError();
  return result;
}
export function validateMatch(value: Candidate, expectedId: number): Candidate {
  const base = identity(value);
  if (base.id !== expectedId || typeof value.description !== 'string' ||
      !Array.isArray(value.photos) || value.photos.length > 6 ||
      !Array.isArray(value.favorite_tracks)) throw new ApiProtocolError();
  const photos = value.photos.map(photo).sort((a,b) => a.position-b.position);
  if (photos.some((p,i) => p.position !== i+1) ||
      new Set(photos.map(p=>p.id)).size !== photos.length) throw new ApiProtocolError();
  return {...base, description: value.description, photos, favorite_tracks: readTracks(value.favorite_tracks),
    ...(typeof value.distance_km === 'number' && Number.isFinite(value.distance_km) && value.distance_km >= 0
      ? {distance_km: value.distance_km} : {})};
}
export function telegramContactUrl(value: {telegram_username: string}) {
  if (!value || typeof value.telegram_username !== 'string' ||
      !/^[A-Za-z0-9_]{1,32}$/.test(value.telegram_username)) throw new ApiProtocolError();
  return 'https://t.me/' + value.telegram_username;
}
