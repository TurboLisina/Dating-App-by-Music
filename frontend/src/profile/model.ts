import type { OwnProfile, ProfilePatch, SavedFilters } from '../types/api';

export function profilePatch(original: OwnProfile, values: ProfilePatch): ProfilePatch {
  // Дата рождения опубликованной анкеты требует отдельной политики допуска.
  const patch: ProfilePatch = {};
  if (values.name !== undefined && values.name !== original.name) patch.name = values.name;
  if (values.gender !== undefined && values.gender !== original.gender) patch.gender = values.gender;
  if (values.city_id !== undefined && values.city_id !== original.city_id) patch.city_id = values.city_id;
  if (values.description !== undefined && values.description !== original.description) patch.description = values.description;
  return patch;
}

export type PhotoOperation = { kind: 'remove'; id: number } | { kind: 'upload'; key: number };
// Existing IDs positive, new local file keys negative. Keep 1–6 server photos
// throughout the non-atomic sequence, even when replacing every photograph.
export function planPhotos(original: number[], desired: number[]): PhotoOperation[] {
  if (!original.length || original.length > 6 || !desired.length || desired.length > 6 ||
      new Set(original).size !== original.length || new Set(desired).size !== desired.length ||
      original.some(id => !Number.isSafeInteger(id) || id <= 0) ||
      desired.some(id=>!Number.isSafeInteger(id) || id===0 || id>0 && !original.includes(id))) throw new Error('Invalid photo plan');
  const ops: PhotoOperation[] = [];
  const obsolete = original.filter(id => !desired.includes(id));
  let count = original.length;
  while (obsolete.length && count > 1) {
    ops.push({kind:'remove',id:obsolete.shift()!}); count--;
  }
  for (const key of desired.filter(id=>id<0)) {
    if (count === 6) {
      if (!obsolete.length) throw new Error('Invalid photo capacity');
      ops.push({kind:'remove',id:obsolete.shift()!}); count--;
    }
    ops.push({kind:'upload',key}); count++;
    if (obsolete.length && count > 1) {
      ops.push({kind:'remove',id:obsolete.shift()!}); count--;
    }
  }
  if (obsolete.length || count!==desired.length) throw new Error('Invalid photo plan');
  return ops;
}

export function filterSummary(filters: SavedFilters, profile: OwnProfile) {
  const who = filters.preferred_gender === 0 ? 'Все' : filters.preferred_gender === 1 ? 'Парни' : filters.preferred_gender === 2 ? 'Девушки' : 'Пол не выбран';
  const ages = filters.min_age !== null && filters.max_age !== null ? filters.min_age+'–'+filters.max_age+' лет' : 'Возраст не выбран';
  const city = filters.preferred_city_id === profile.city_id && profile.city_name ? profile.city_name : filters.preferred_city_id ? 'Другой город' : 'Город не выбран';
  return [who,ages,city].join(' · ');
}
