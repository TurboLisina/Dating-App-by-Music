import { ApiError } from '../api/client';
import type { Photo } from '../types/api';
import { button, el } from './components';

export function photoGallery(
  photos: Photo[],
  getPhoto: (id: number, signal: AbortSignal) => Promise<Blob>,
  accessChanged: (status: 401 | 403) => void,
) {
  const root = el('div', 'photo-gallery');
  const track = el('div', 'gallery-track');
  track.tabIndex = 0;
  track.setAttribute('aria-label', 'Фотографии анкеты');
  track.setAttribute('role', 'group');
  const indicators = el('div', 'gallery-indicators');
  indicators.setAttribute('role', 'group');
  indicators.setAttribute('aria-label', 'Выбор фотографии');
  const lifetime = new AbortController();
  const urls = new Set<string>();
  const requested = new Set<number>();
  let current = 0;
  const slides = photos.map(() => {
    const slide = el('div', 'gallery-slide');
    track.append(slide);
    return slide;
  });
  const controls = photos.map((_, i) => {
    const control = button('', () => go(i), 'gallery-segment');
    control.setAttribute('aria-label', 'Фото ' + (i + 1));
    indicators.append(control);
    return control;
  });
  function go(i: number) {
    if (i < 0 || i >= photos.length) return;
    track.scrollTo({ left: i * track.clientWidth, behavior: 'instant' });
    update(i);
  }
  function load(i: number) {
    if (!slides[i] || requested.has(i) || lifetime.signal.aborted) return;
    requested.add(i);
    const slide = slides[i];
    slide.replaceChildren(el('span', 'photo-indicator', 'Загрузка фото…'));
    function unavailable() {
      if (lifetime.signal.aborted) return;
      requested.delete(i);
      slide.replaceChildren(el('span', 'photo-indicator', 'Фото недоступно'),
        button('Повторить', () => load(i), 'text-button'));
    }
    void getPhoto(photos[i].id, lifetime.signal).then(blob => {
      if (lifetime.signal.aborted) return;
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(blob.type)) throw new Error('Unsupported photo');
      const url = URL.createObjectURL(blob);
      urls.add(url);
      const img = el('img');
      img.alt = 'Фото ' + (i + 1);
      img.draggable = false;
      img.onerror = () => { URL.revokeObjectURL(url); urls.delete(url); unavailable(); };
      img.src = url;
      slide.replaceChildren(img);
    }).catch(error => {
      if (lifetime.signal.aborted) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        accessChanged(error.status);
      } else unavailable();
    });
  }
  function update(i: number) {
    if (i < 0 || i >= photos.length) return;
    current = i;
    controls.forEach((b, n) => b.setAttribute('aria-pressed', String(n === i)));
    load(i);
    load(i - 1);
    load(i + 1);
  }
  track.addEventListener('scroll', () => {
    if (track.clientWidth) {
      const i = Math.max(0, Math.min(photos.length - 1, Math.round(track.scrollLeft / track.clientWidth)));
      if (i !== current) update(i);
    }
  }, { passive: true });
  track.addEventListener('keydown', event => {
    if (event.target !== track || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    go(current + (event.key === 'ArrowRight' ? 1 : -1));
  });
  root.append(track);
  if (photos.length > 1) root.append(indicators);
  if (!photos.length) track.append(el('div', 'gallery-slide', 'Нет фотографий'));
  update(0);
  return { root, dispose() {
    lifetime.abort();
    urls.forEach(url => URL.revokeObjectURL(url));
    urls.clear();
  } };
}
