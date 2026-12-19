import { ApiError } from '../api/client';
import type { Filters, Gender, NamedItem, PreferredGender, ProfilePatch } from '../types/api';

export const MAX_ARTISTS = 50;
export const MAX_PHOTOS = 6;
// С запасом под multipart на текущем размещении API.
export const MAX_PHOTO_BYTES = 4 * 1024 * 1024;

export function ageAt(birth: string, today = new Date()): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(birth)) return null;
  const [year, month, day] = birth.split('-').map(Number);
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  if (year < 1 || date.getUTCFullYear() !== year ||
      date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return today.getFullYear() - year - Number(
    today.getMonth() + 1 < month || (today.getMonth() + 1 === month && today.getDate() < day),
  );
}

export function latestBirthDate(today = new Date()) {
  const year = today.getFullYear() - 18;
  const month = today.getMonth() + 1;
  const day = Math.min(today.getDate(), new Date(year, month, 0).getDate());
  return [year, month, day].map((n, i) => String(n).padStart(i ? 2 : 4, '0')).join('-');
}

export function validId(id: unknown): id is number {
  return typeof id === 'number' && Number.isSafeInteger(id) && id > 0;
}

type Result<T> = { value: T; error?: never } | { error: string; value?: never };

export function personalData(name: string, birth: string, gender: Gender | null,
  city: NamedItem | null, today = new Date()): Result<ProfilePatch> {
  const trimmed = name.trim();
  if (!trimmed || [...name].length > 50) return { error: 'Укажи имя (до 50 символов).' };
  const age = ageAt(birth, today);
  if (age === null || age < 18) return { error: 'Укажи корректную дату рождения. Сейчас регистрация доступна с 18 лет.' };
  if (gender !== 1 && gender !== 2) return { error: 'Выбери пол.' };
  if (!city || !validId(city.id) || city.id > 2147483647) return { error: 'Выбери город из результатов поиска.' };
  return { value: { name: trimmed, birth_date: birth, gender, city_id: city.id } };
}

export function filterData(gender: PreferredGender | null, min: string, max: string,
  city: NamedItem | null): Result<Filters> {
  if (gender !== 0 && gender !== 1 && gender !== 2) return { error: 'Выбери, кого ты ищешь.' };
  const min_age = Number(min), max_age = Number(max);
  if (!/^\d+$/.test(min) || !/^\d+$/.test(max) || min_age < 18 || max_age < min_age || max_age > 32767)
    return { error: 'Проверь возрастной диапазон: от 18 лет, нижняя граница не больше верхней.' };
  if (!city || !validId(city.id) || city.id > 2147483647) return { error: 'Укажи город в анкете.' };
  return { value: { preferred_gender: gender, min_age, max_age, preferred_city_id: city.id } };
}

export function toggleArtist(selected: Map<number, NamedItem>, artist: NamedItem) {
  if (!validId(artist.id)) return false;
  if (selected.has(artist.id)) { selected.delete(artist.id); return true; }
  if (selected.size >= MAX_ARTISTS) return false;
  selected.set(artist.id, artist);
  return true;
}

export function photoError(file: Pick<File, 'type' | 'size'>) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type))
    return 'Не удалось открыть этот формат фото. Выбери другое фото.';
  if (!file.size || file.size > MAX_PHOTO_BYTES) return 'Фото слишком большое. Выбери другое фото или уменьши его размер.';
  return null;
}

export function movePhoto(ids: number[], index: number, direction: -1 | 1) {
  const next = index + direction;
  if (index < 0 || index >= ids.length || next < 0 || next >= ids.length) return [...ids];
  const order = [...ids];
  [order[index], order[next]] = [order[next], order[index]];
  return order;
}

export function requestMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Сессия истекла. Открой приложение заново через Telegram.';
    if (error.status === 403) return 'Доступ изменился. Открой приложение заново.';
    if (error.status === 409) return 'Данные анкеты изменились или не заполнены. Проверь сохранённые данные.';
    if (error.status === 413) return 'Фото слишком большое.';
    if (error.status === 415) return 'Формат файла не поддерживается или фото повреждено.';
    if (error.status === 422) return 'Сервер не принял данные. Проверь заполненные поля.';
    if (error.status === 429) return 'Слишком много запросов. Попробуй чуть позже.';
    return `Ошибка сервера HTTP ${error.status}.`;
  }
  if (error instanceof Error && error.message.startsWith('Обновление профиля: ')) return error.message;
  if (error instanceof Error && error.name === 'ApiProtocolError') return 'Некорректный ответ сервера.';
  return 'Не удалось связаться с сервером. Проверь подключение и повтори попытку.';
}
