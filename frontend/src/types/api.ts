// Контракты R1: docs/api.md, актуальные разделы фактических контрактов.

export type UserStatus = 0 | 1 | 2 | 3;
export type Gender = 1 | 2;
export type PreferredGender = 0 | Gender;
export type ReactionType = 1 | 2 | 3;

export interface IdResponse {
  id: number;
}

export interface AuthResponse extends IdResponse {
  status: UserStatus;
}

export type RegistrationStep =
  | 'username' | 'music' | 'personal' | 'photos'
  | 'filters' | 'preview' | 'feed' | 'paused' | 'blocked';

export interface RegistrationState {
  status: UserStatus;
  next_step: RegistrationStep;
}

export interface PublishedState {
  status: 1;
  next_step: 'feed';
}

export type ProfileStatusState =
  | PublishedState
  | { status: 2; next_step: 'paused' };

export interface NamedItem extends IdResponse {
  name: string;
}

export interface Photo extends IdResponse {
  position: number;
}

export interface OwnProfile extends IdResponse {
  status: 0 | 1 | 2;
  telegram_username: string | null;
  name: string | null;
  birth_date: string | null;
  age: number | null;
  gender: Gender | null;
  city_id: number | null;
  city_name: string | null;
  description: string;
  // Формат непустого массива ещё не согласован.
  favorite_tracks: unknown[];
  photos: Photo[];
}

export interface ProfilePatch {
  name?: string;
  birth_date?: string;
  gender?: Gender;
  city_id?: number;
  description?: string;
}

export interface Filters {
  preferred_gender: PreferredGender;
  min_age: number;
  max_age: number;
  preferred_city_id: number;
}

export type SavedFilters = {
  [K in keyof Filters]: Filters[K] | null;
};

export interface MusicStats {
  artist_counts: Record<string, number>;
  total_tracks: number | null;
  revision: number;
}

export interface ManualMusicStats extends MusicStats {
  total_tracks: null;
}

export interface MusicProfile extends MusicStats {
  artists: Array<NamedItem & { count: number }>;
}

interface ImportStats {
  artist_counts: Record<string, number>;
  total_tracks: number;
  known_tracks: number;
  unknown_tracks: number;
  duplicate_tracks: number;
  invalid_lines: number;
  ambiguous_lines: number;
}

export type ImportPreview = ImportStats & { saved: false };
export type ImportSaved = ImportStats & { saved: true; revision: number };

export interface Candidate extends IdResponse {
  distance_km?: number;
  name: string;
  age: number;
  city_id: number;
  city_name: string;
  description: string;
  favorite_tracks: unknown[];
  photos: Photo[];
  compatibility: number;
}

export interface MatchSummary extends IdResponse {
  name: string;
  age: number;
  city_id: number;
  city_name: string;
  photo: Photo | null;
  compatibility: number;
}
