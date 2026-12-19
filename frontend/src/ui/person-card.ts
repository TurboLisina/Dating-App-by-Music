import { favoriteGrid } from './favorites';
import type { Candidate } from '../types/api';
import type { Endpoints } from '../api/endpoints';
import { displayedScore } from '../feed/model';
import { el } from './components';
import { photoGallery } from './gallery';

export function compatibilityRing(compatibility: number) {
  const ring = el('div', 'feed-score');
  ring.style.setProperty('--score', String(compatibility) + '%');
  ring.setAttribute('role', 'img');
  ring.setAttribute('aria-label', 'Музыкальная совместимость ' + displayedScore(compatibility) + '%');
  ring.append(el('strong', '', displayedScore(compatibility) + '%'));
  return ring;
}
export function personCard(candidate: Candidate, getPhoto: Endpoints['media']['get'],
  accessChanged: (status: 401 | 403) => void) {
  const root = el('article', 'feed-card');
  const gallery = photoGallery(candidate.photos, getPhoto, accessChanged);
  gallery.root.classList.add('feed-photo');
  const details = el('div', 'feed-identity');
  const name = el('div', 'feed-person');
  name.append(el('h1', '', candidate.name + ', ' + candidate.age), el('p', '', candidate.city_name));
  if (candidate.distance_km !== undefined) {
    const distance = candidate.distance_km < 1 ? 'Менее 1 км' : '≈ ' + candidate.distance_km + ' км';
    name.append(el('p', 'form-note', distance + ' от твоего города'));
  }
  details.append(name, compatibilityRing(candidate.compatibility));
  root.append(gallery.root, details);
  if (candidate.description.trim()) root.append(el('p', 'feed-description', candidate.description));
  root.append(favoriteGrid(candidate.favorite_tracks));
  return {root, dispose: gallery.dispose};
}
