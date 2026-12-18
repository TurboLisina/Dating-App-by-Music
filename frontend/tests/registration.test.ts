import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../src/api/client';
import { validateRegistration } from '../src/auth/session';
import {
  ageAt, latestBirthDate, personalData, filterData, MAX_PHOTO_BYTES,
  photoError, toggleArtist, movePhoto, requestMessage,
} from '../src/registration/model';
import { latestSearch } from '../src/registration/search';
import type { NamedItem } from '../src/types/api';

describe('Регистрация: ограничения сервера', () => {
  const today = new Date(2026, 11, 18);
  const city = { id: 1, name: 'Пермь' };
  it('учитывает день рождения, а не только год', () => {
    expect(ageAt('2008-12-18', today)).toBe(18);
    expect(ageAt('2008-12-19', today)).toBe(17);
    expect(latestBirthDate(today)).toBe('2008-12-18');
  });
  it('поддерживает високосный день без перехода на март', () => {
    expect(latestBirthDate(new Date(2024, 1, 29))).toBe('2006-02-28');
    expect(ageAt('2004-02-29', new Date(2026, 1, 28))).toBe(21);
    expect(ageAt('2004-02-29', new Date(2026, 2, 1))).toBe(22);
  });
  it.each(['2007-02-29', '2008-13-01', '2000-00-01', '0000-01-01', '2008-12-32', '2008-1-01', ''])('отклоняет дату %s', birth => {
    expect(ageAt(birth, today)).toBeNull();
  });
  it('отправляет только подтверждённые личные поля', () => {
    expect(personalData(' Аня ', '2006-01-01', 2, city, today)).toEqual({
      value: { name: 'Аня', birth_date: '2006-01-01', gender: 2, city_id: 1 },
    });
  });
  it('проверяет обязательные поля, возраст и идентификатор города', () => {
    expect(personalData(' ', '2006-01-01', 2, city, today).error).toBeTruthy();
    expect(personalData('Аня', '2009-01-01', 2, city, today).error).toBeTruthy();
    expect(personalData('Аня', '2006-01-01', null, city, today).error).toBeTruthy();
    expect(personalData('Аня', '2006-01-01', 2, null, today).error).toBeTruthy();
    expect(personalData('Аня', '2006-01-01', 2, { id: -1, name: 'X' }, today).error).toBeTruthy();
  });
  it('не считает значение 0 пола поиска пустым', () => {
    expect(filterData(0, '18', '30', city)).toEqual({
      value: { preferred_gender: 0, min_age: 18, max_age: 30, preferred_city_id: 1 },
    });
  });
  it.each([['17', '30'], ['30', '18'], ['18.5', '30'], ['18', ''], ['18', '32768'], ['1e2', '200']])('отклоняет диапазон %s..%s', (min, max) => {
    expect(filterData(0, min, max, city).error).toBeTruthy();
  });
  it('проверяет пол и город фильтров', () => {
    expect(filterData(null, '18', '30', city).error).toBeTruthy();
    expect(filterData(0, '18', '30', null).error).toBeTruthy();
  });
  it('ограничивает выбор 50 реальными уникальными ID', () => {
    const picked = new Map<number, NamedItem>();
    for (let id = 1; id <= 50; id++) expect(toggleArtist(picked, { id, name: 'A' + id })).toBe(true);
    expect(toggleArtist(picked, { id: 51, name: 'B' })).toBe(false);
    expect(toggleArtist(picked, { id: 1, name: 'A1' })).toBe(true);
    expect(toggleArtist(picked, { id: 51, name: 'B' })).toBe(true);
    expect(toggleArtist(picked, { id: NaN, name: 'C' })).toBe(false);
    expect(picked.size).toBe(50);
  });
  it('проверяет формат и размер фото', () => {
    expect(photoError({ type: 'image/jpeg', size: MAX_PHOTO_BYTES })).toBeNull();
    expect(photoError({ type: 'image/webp', size: MAX_PHOTO_BYTES + 1 })).toBeTruthy();
    expect(photoError({ type: 'image/gif', size: 2 })).toBeTruthy();
    expect(photoError({ type: 'image/png', size: 0 })).toBeTruthy();
  });
  it('переставляет все ID фото без потерь и не меняет исходный массив', () => {
    const ids = [12, 14, 11];
    expect(movePhoto(ids, 1, -1)).toEqual([14, 12, 11]);
    expect(movePhoto(ids, 1, 1)).toEqual([12, 11, 14]);
    expect(movePhoto(ids, 0, -1)).toEqual(ids);
    expect(movePhoto(ids, 2, 1)).toEqual(ids);
    expect(ids).toEqual([12, 14, 11]);
  });
  it('проверяет ответ сервера после сохранения', () => {
    expect(validateRegistration({ status: 1, next_step: 'feed' })).toEqual({ status: 1, next_step: 'feed' });
    expect(() => validateRegistration({ status: 0, next_step: 'feed' })).toThrow();
  });
  it('не раскрывает необработанный текст серверной ошибки', () => {
    expect(requestMessage(new ApiError(422, 'internal DB information'))).not.toContain('internal');
    expect(requestMessage(new ApiError(413, null))).toContain('Фото');
  });
});

describe('Поиск', () => {
  it('отменяет предыдущий запрос и игнорирует запоздалый результат', async () => {
    vi.useFakeTimers();
    try {
      let firstResolve!: (items: string[]) => void;
      const result = vi.fn(), failure = vi.fn();
      const fetcher = vi.fn((q: string, _signal: AbortSignal) =>
        q === 'a' ? new Promise<string[]>(resolve => { firstResolve = resolve; }) : Promise.resolve(['B']));
      const search = latestSearch(fetcher, result, failure);
      search.run('a');
      await vi.advanceTimersByTimeAsync(250);
      search.run('b');
      expect(fetcher.mock.calls[0][1].aborted).toBe(true);
      await vi.advanceTimersByTimeAsync(250);
      firstResolve(['A']);
      await Promise.resolve();
      expect(result.mock.calls).toEqual([[['B']]]);
      expect(failure).not.toHaveBeenCalled();
      search.cancel();
    } finally { vi.useRealTimers(); }
  });
  it('не запускает запрос после закрытия экрана', async () => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn(async () => []);
      const search = latestSearch(fetcher, vi.fn(), vi.fn());
      search.run('abc');
      search.cancel();
      await vi.advanceTimersByTimeAsync(300);
      expect(fetcher).not.toHaveBeenCalled();
    } finally { vi.useRealTimers(); }
  });
});
