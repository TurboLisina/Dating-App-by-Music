import { favoriteEditor } from '../ui/favorites';
import { checkImport, importError, playlistLink, type YandexResult } from './yandex';
import { ApiError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import { isReviewRoute, isProfileRoute, reviewRoutes, type ReviewRoute, type ProfileRoute, type Route } from '../router';
import type { Gender, MusicProfile, NamedItem, Photo, PreferredGender } from '../types/api';
import { artistAvatar, button, el, field, header, icon } from '../ui/components';
import {
  filterData, latestBirthDate, MAX_ARTISTS, MAX_PHOTOS, movePhoto,
  personalData, requestMessage, toggleArtist,
} from './model';
import { photoGallery } from '../ui/gallery';
import { preparePhoto } from './photo';
import { latestSearch } from './search';
import { planPhotos, profilePatch } from '../profile/model';

export interface RegistrationApi {
  tracks?: Endpoints['tracks'];
  music: Pick<Endpoints['music'], 'get' | 'search' | 'select'> & Partial<Pick<Endpoints['music'], 'yandex' | 'exportify'>>;
  profile: Pick<Endpoints['profile'], 'get' | 'update'>;
  media: Endpoints['media'];
  filters: Endpoints['filters'];
  cities: Endpoints['cities'];
  registration: Pick<Endpoints['registration'], 'complete' | 'get'>;
}
export interface RegistrationActions {
  api: RegistrationApi;
  navigate: (route: Route) => void;
  advance: (route: Route, signal: AbortSignal) => Promise<void>;
  accessChanged: (status: 401 | 403) => void;
  retry: () => void;
  setHistoryGuard?: (guard: () => boolean) => void;
  // Передаётся только автономным предпросмотром.
  demoArtists?: NamedItem[];
  demoMusicView?: 'manual' | 'yandex';
}

type DraftRoute = '/registration/music' | '/registration/personal' | '/registration/photos' |
  '/registration/filters' | '/registration/preview';

const steps: DraftRoute[] = [
  '/registration/music', '/registration/personal', '/registration/photos',
  '/registration/filters', '/registration/preview',
];

export function mountRegistration(root: HTMLElement, page: HTMLElement, requestedRoute: DraftRoute | ReviewRoute | ProfileRoute, actions: RegistrationActions) {
  const published = isProfileRoute(requestedRoute);
  const editing = published || isReviewRoute(requestedRoute);
  const route = (published ? requestedRoute === '/profile/edit' ? '/registration/photos' : requestedRoute.replace('/profile/', '/registration/') : editing ? requestedRoute.replace('/review/', '/') : requestedRoute) as DraftRoute;
  const backTarget: Route = published ? requestedRoute === '/profile/music' ? '/profile/edit' : '/profile' : '/registration/preview';
  const api = actions.api;
  const lifetime = new AbortController();
  const footer = el('div', 'registration-footer');
  const message = el('p', 'form-message');
  message.setAttribute('role', 'status');
  root.append(footer);
  let cleanup: (() => void)[] = [];
  let generation = 0;
  let busy = false;
  let initialMusicView = actions.demoMusicView;
  let changed = () => false;

  actions.setHistoryGuard?.(() => !busy && (!changed() || window.confirm('Выйти без сохранения изменений?')));
  const beforeUnload = (event: BeforeUnloadEvent) => {
    if (busy || changed()) { event.preventDefault(); event.returnValue = ''; }
  };
  window.addEventListener('beforeunload',beforeUnload,{signal:lifetime.signal});

  function leave(target: Route) {
    if (!changed()) { actions.navigate(target); return; }
    const dialog = el('dialog', 'edit-dialog');
    dialog.append(el('h2', '', 'Не сохранять изменения?'),
      el('p', '', 'Несохранённые поля будут потеряны.'),
      button('Продолжить редактирование', () => dialog.close(), 'primary'),
      button('Выйти без сохранения', () => { dialog.close(); actions.navigate(target); }, 'secondary'));
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    root.append(dialog);
    dialog.showModal();
  }


  function active(version = generation) {
    return !lifetime.signal.aborted && version === generation;
  }

  function clearView() {
    generation++;
    changed = () => false;
    cleanup.splice(0).forEach(dispose => dispose());
    page.replaceChildren();
    page.className = 'page registration';
    page.scrollTop = 0;
    footer.replaceChildren(message);
    message.textContent = '';
  }

  function shell(title: string, back?: () => void) {
    clearView();
    const bar = el('div', 'step');
    const previous = button('', back ?? (() => editing
      ? leave(backTarget)
      : actions.navigate(steps[steps.indexOf(route) - 1] ?? '/welcome')), 'tool');
    previous.setAttribute('aria-label', 'Назад');
    previous.append(icon('back'));
    const progress = el('progress');
    progress.max = steps.length;
    progress.value = steps.indexOf(route) + 1;
    progress.setAttribute('aria-label', 'Прогресс регистрации');
    bar.append(previous, editing ? el('span', 'review-heading', 'Редактирование') : progress);
    page.append(bar);
    if (editing && !published) {
      const tabs = el('div', 'review-tabs');
      const labels = ['Анкета', 'Фото', 'Музыка', 'Поиск'];
      reviewRoutes.forEach((target, i) => {
        const tab = button(labels[i], () => { if (target !== requestedRoute) leave(target); }, 'segment');
        tab.setAttribute('aria-pressed', String(target === requestedRoute));
        tabs.append(tab);
      });
      page.append(tabs);
    }
    page.append(header(title));
  }

  // После изменения поля устаревшая ошибка валидации не должна оставаться над кнопкой.
  page.addEventListener('input', () => { if (!busy) message.textContent = ''; }, { signal: lifetime.signal });

  function report(error: unknown) {
    if (!active()) return;
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      actions.accessChanged(error.status);
      return;
    }
    message.textContent = requestMessage(error);
  }

  async function load<T>(get: () => Promise<T>, show: (value: T) => void, retry: () => void) {
    const version = generation;
    const loading = el('p', 'form-loading', 'Загрузка…');
    loading.setAttribute('role', 'status');
    page.append(loading);
    try {
      const value = await get();
      if (active(version)) { loading.remove(); show(value); }
    } catch (error) {
      if (!active(version)) return;
      loading.remove();
      report(error);
      if (active(version)) footer.append(button('Повторить попытку', retry));
    }
  }

  async function run(work: () => Promise<void>, after?: () => void) {
    if (busy || !active()) return;
    const version = generation;
    busy = true;
    message.textContent = '';
    const controls = Array.from(root.querySelectorAll<HTMLButtonElement | HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(
      'button, input, textarea, select',
    )).filter(control => !control.disabled);
    controls.forEach(control => { control.disabled = true; });
    root.setAttribute('aria-busy', 'true');
    try {
      await work();
    } catch (error) {
      if (active(version)) report(error);
    } finally {
      busy = false;
      if (active(version)) {
        controls.forEach(control => { control.disabled = false; });
        root.setAttribute('aria-busy', 'false');
        after?.();
      }
    }
  }

  function advance(next: Route) {
    return actions.advance(published ? backTarget : editing && next !== '/feed' ? '/registration/preview' : next, lifetime.signal);
  }

  function done(label: string, handler: () => void) {
    const action = button(label, handler);
    footer.append(action);
    return action;
  }

  function searchBox(placeholder: string) {
    const wrap = el('label', 'search');
    const input = el('input');
    input.type = 'search';
    input.maxLength = 100;
    input.autocomplete = 'off';
    input.placeholder = placeholder;
    input.setAttribute('aria-label', placeholder);
    wrap.append(icon('search'), input);
    return { wrap, input };
  }

  function music() {
    shell('Твоя музыка');
    page.classList.add('music');
    void load(api.music.get, saved => {
      page.append(el('p', '', 'Выбери один способ, чтобы мы нашли людей с похожим музыкальным вкусом.'));
      if (saved?.artists.length) {
        const card = el('div', 'saved-music');
        card.append(icon('check'), el('span', '', 'Музыкальный профиль сохранён'),
          el('small', '', 'Исполнителей: ' + saved.artists.length));
        page.append(card);
      }
      const methods = el('div', 'methods');
      function method(title: string, detail: string, symbol: 'link' | 'notes', click: () => void) {
        const row = button('', click, 'method');
        const label = el('span', '', title);
        label.append(el('small', '', detail));
        row.append(icon(symbol), label, icon('next'));
        methods.append(row);
      }
      if (api.music.exportify) method('Spotify', 'CSV-файл из Exportify', 'notes', () => playlist(saved, true));
      method('Яндекс Музыка (в разработке)', 'По ссылке на открытый плейлист', 'link', () => playlist(saved));
      method('Выбрать исполнителей', 'Вручную, от 1 до 50', 'notes', () => manual(saved));
      const note = el('p', 'privacy', 'В анкете не будет полного плейлиста');
      note.prepend(icon('lock'));
      page.append(methods, note);
      if (saved?.artists.length) done(editing ? 'Готово' : 'Продолжить', () => void run(() => advance('/registration/personal')));
      const initial = initialMusicView;
      initialMusicView = undefined;
      if (initial === 'manual') manual(saved);
      else if (initial === 'yandex') playlist(saved);
    }, music);
  }

  function playlist(saved: MusicProfile | null, spotify = false) {
    shell(spotify ? 'Spotify' : 'Яндекс Музыка', music);
    page.classList.add('music');
    const request = spotify ? api.music.exportify : api.music.yandex;
    const input = el('input');
    if (spotify) {
      input.type = 'file';
      input.accept = '.csv,text/csv';
      const link = el('a', 'text-button', 'Открыть Exportify ↗');
      link.href = 'https://exportify.net/';
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      page.append(el('p', '', 'Войди через Spotify на Exportify и нажми Export у одного плейлиста. Вернись сюда и выбери CSV до 4 МБ. Для проверки файл отправится на сервер DAM.'), link);
    } else {
      input.type = 'url';
      input.autocomplete = 'off';
      input.maxLength = 2048;
      input.placeholder = 'https://music.yandex.ru/…';
    }
    input.disabled = !request;
    const summary = el('section','profile-music');
    summary.hidden = true;
    summary.setAttribute('aria-live','polite');
    let preview: YandexResult | undefined;
    let uncertain = false;
    const manualButton = button('Выбрать исполнителей вручную',()=>manual(saved),'text-button');
    if (!spotify) page.append(el('p','', request ? 'Скопируй прямую ссылку на открытый плейлист. Вход в Яндекс не нужен.' :
      'В автономном демо импорт отключён. Открой приложение через Telegram.'));
    page.append(field(spotify ? 'CSV из Exportify' : 'Ссылка на плейлист',input),summary,manualButton);
    function reset() {
      preview = undefined;
      summary.hidden = true;
      summary.replaceChildren();
      action.textContent = 'Проверить плейлист';
      action.disabled = !request || !input.value.trim();
    }
    const action = done('Проверить плейлист',()=>{
      if (uncertain) { music(); return; }
      const file = input.files?.[0];
      const url = spotify ? null : playlistLink(input.value);
      if (spotify && (!file || !/\.csv$/i.test(file.name) || !file.size || file.size > 4 * 1024 * 1024)) {
        message.textContent = 'Выбери непустой CSV до 4 МБ.';
        return;
      }
      if (!spotify && !url) {
        message.textContent = 'Вставь прямую ссылку вида music.yandex.ru/playlists/… или /users/…/playlists/…';
        return;
      }
      const expected = preview?.preview_id;
      void run(async()=>{
        action.textContent = expected ? 'Сохраняем…' : 'Проверяем…';
        let confirmed = false;
        try {
          const response = spotify
            ? await api.music.exportify!(file!, expected)
            : await api.music.yandex!(url!, expected);
          const result = checkImport(response, expected);
          if (!active()) return;
          if (expected) {
            confirmed = true;
            await advance('/registration/personal');
            return;
          }
          preview = result;
          summary.hidden = false;
          summary.replaceChildren(
            el('h2','','Уникальных треков · '+result.unique_tracks),
            ...(spotify ? [el('p','form-note','Пропущено строк · '+(result.skipped_tracks ?? 0))] : []),
            el('p','form-note','Повторов · '+result.duplicate_tracks+' · Совместных треков · '+result.collaborations),
            el('p','','Исполнителей в каталоге · '+Object.keys(result.artist_counts).length),
            el('p','form-note','Участий исполнителей распознано · '+result.known_tracks+' из '+result.total_tracks),
            el('p','form-note', saved ? 'Новая библиотека заменит текущую. При изменении состава или весов исполнителей дизлайки сбросятся.' :
              'В анкете не будет полного плейлиста.'));
          action.textContent = saved ? 'Заменить библиотеку' : 'Сохранить библиотеку';
          summary.scrollIntoView({block:'nearest'});
        } catch(e) {
          if (!active()) return;
          if (e instanceof ApiError && (e.status===401 || e.status===403)) { report(e); return; }
          reset();
          if (confirmed || (expected && (!(e instanceof ApiError) || e.status>=500))) {
            uncertain = true;
            message.textContent = confirmed ? 'Библиотека сохранена. Обнови данные.' :
              'Ответ не получен. Проверь сохранённую библиотеку перед повтором.';
            action.textContent = 'Проверить сохранённые данные';
          } else if (spotify && e instanceof ApiError && e.status === 422 && e.detail !== 'No known artists') {
            switch (e.detail) {
              case 'Invalid file encoding': message.textContent = 'Сохрани CSV в кодировке UTF-8.'; break;
              case 'Invalid Exportify header': message.textContent = 'Нужны столбцы Track URI и Artist Name(s).'; break;
              case 'No valid Spotify tracks': message.textContent = 'Нет треков Spotify с исполнителями. Локальные файлы не поддерживаются.'; break;
              default: message.textContent = 'Не удалось прочитать CSV. Экспортируй плейлист заново.';
            }
          } else if (spotify && e instanceof ApiError && e.status === 502) {
            message.textContent = 'Сервер импорта не ответил. Попробуй позже.';
          } else message.textContent = importError(e);
        }
      },()=>{ if (uncertain) { input.disabled=true; manualButton.disabled=true; } });
    });
    input.oninput = reset;
    reset();
  }

  function manual(saved: MusicProfile | null) {
    shell('Исполнители', editing ? () => leave(backTarget) : music);
    page.classList.add('music', 'manual');
    const replacingImport = saved !== null && saved.total_tracks !== null;
    const selected = new Map<number, NamedItem>(
      replacingImport ? [] : (saved?.artists ?? []).map(artist => [artist.id, artist]),
    );
    const { wrap, input } = searchBox('Найти исполнителя');
    const list = el('div', 'artist-list');
    const count = el('strong');
    count.setAttribute('aria-live', 'polite');
    const bars = el('div', 'bars');
    bars.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < MAX_ARTISTS; i++) bars.append(el('i'));
    const meter = el('div', 'meter');
    meter.append(el('span', '', 'Выбрано'), count, bars);
    let only = editing && selected.size > 0;
    let results: NamedItem[] = actions.demoArtists ?? [];
    let listNote = '';
    const search = latestSearch(api.music.search, items => {
      results = items;
      listNote = items.length ? '' : 'Ничего не найдено.';
      renderList();
    }, error => {
      results = [];
      listNote = 'Поиск недоступен. Повтори запрос.';
      report(error);
      renderList();
    });
    cleanup.push(search.cancel);
    const filter = button('', () => {
      only = !only;
      input.value = '';
      search.cancel();
      results = actions.demoArtists ?? [];
      listNote = '';
      renderList();
    }, 'filter');
    const original = new Set(replacingImport ? [] : (saved?.artists ?? []).map(artist => artist.id));
    changed = () => replacingImport ? selected.size > 0 : selected.size !== original.size || [...selected.keys()].some(id => !original.has(id));
    const save = done(replacingImport ? 'Заменить профиль' : editing ? 'Сохранить изменения' : 'Продолжить', () => {
      if (!selected.size || selected.size > MAX_ARTISTS) return;
      void run(async () => {
        if (!saved || changed()) await api.music.select([...selected.keys()]);
        await advance('/registration/personal');
      }, renderList);
    });

    function updateSelection() {
      if (!active()) return;
      count.textContent = selected.size + ' / ' + MAX_ARTISTS;
      Array.from(bars.children).forEach((bar, i) => bar.classList.toggle('lit', i < selected.size));
      save.disabled = busy || !selected.size || selected.size > MAX_ARTISTS;
      if (!selected.size) only = false;
      filter.disabled = busy || !selected.size;
      filter.textContent = only ? 'Показать всех' : 'Показать выбранных';
    }

    function updateRow(row: HTMLButtonElement, artist: NamedItem, mark: HTMLElement) {
      const pressed = selected.has(artist.id);
      if (row.getAttribute('aria-pressed') !== String(pressed)) {
        row.setAttribute('aria-pressed', String(pressed));
        mark.replaceChildren(icon(pressed ? 'check' : 'add'));
      }
      row.disabled = busy;
    }

    function renderList() {
      if (!active()) return;
      updateSelection();
      const previous = list.scrollTop;
      list.replaceChildren();
      const items = only ? [...selected.values()] : results;
      const visible = new Map(items.map(item => [item.id, item]));
      for (const artist of visible.values()) {
        const mark = el('span', 'artist-mark');
        const row = button(artist.name, () => {
          if (busy) return;
          if (!toggleArtist(selected, artist)) {
            message.textContent = 'Можно выбрать не больше 50 исполнителей.';
            return;
          }
          message.textContent = '';
          if (only) {
            // В выбранных удаляем только текущую строку; остальные не перерисовываем.
            const next = row.nextElementSibling ?? row.previousElementSibling;
            if (selected.size === 0) {
              renderList();
              input.focus({ preventScroll: true });
            } else {
              row.remove();
              updateSelection();
              if (next instanceof HTMLButtonElement) next.focus({ preventScroll: true });
            }
          } else {
            // При обычном выборе сохраняем DOM, фокус и прокрутку списка.
            updateSelection();
            updateRow(row, artist, mark);
          }
        }, 'artist');
        row.value = String(artist.id);
        row.prepend(artistAvatar(artist.name));
        row.append(mark);
        updateRow(row, artist, mark);
        list.append(row);
      }
      if (!only && !items.length) list.append(el('p', 'list-note', listNote || 'Введи начало имени исполнителя.'));
      list.scrollTop = previous;
    }

    input.oninput = () => {
      only = false;
      listNote = '';
      const q = input.value.trim();
      search.cancel();
      if (q) {
        results = [];
        listNote = 'Ищем…';
        search.run(q);
      } else results = actions.demoArtists ?? [];
      renderList();
    };
    if (replacingImport) page.append(el('p', 'form-note', 'Ручной выбор заменит ранее импортированную статистику только после подтверждения.'));
    page.append(wrap, meter, filter, list);
    renderList();
  }

  function genderPicker<T extends Gender | PreferredGender>(
    label: string, options: [T, string][], initial: T | null,
  ) {
    const group = el('div', 'choice-group');
    const row = el('div', 'segments');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', label);
    let value = initial;
    const buttons = options.map(([key, title]) => {
      const option = button(title, () => {
        if (busy) return;
        value = key;
        message.textContent = '';
        update();
      }, 'segment');
      row.append(option);
      return { key, option };
    });
    function update() {
      buttons.forEach(({ key, option }) => option.setAttribute('aria-pressed', String(value === key)));
    }
    update();
    group.append(el('span', 'field-label', label), row);
    return { group, get: () => value };
  }

  function cityPicker(label: string, initial: NamedItem | null) {
    let value = initial;
    const wrap = el('div', 'city-picker');
    const input = el('input');
    input.type = 'search';
    input.autocomplete = 'off';
    input.maxLength = 100;
    input.placeholder = 'Начни вводить название';
    input.value = initial?.name ?? '';
    const results = el('div', 'city-results');
    const hint = el('p', 'city-hint');
    const search = latestSearch(api.cities.search, items => {
      results.replaceChildren();
      hint.textContent = items.length ? 'Выбери город из списка' : 'Город не найден.';
      for (const item of items) {
        results.append(button(item.name, () => {
          if (busy) return;
          value = item;
          message.textContent = '';
          input.value = item.name;
          results.replaceChildren();
          hint.textContent = 'Город выбран';
          search.cancel();
        }, 'city-option'));
      }
    }, error => {
      results.replaceChildren();
      hint.textContent = 'Поиск недоступен. Попробуй ещё раз.';
      report(error);
    });
    cleanup.push(search.cancel);
    input.oninput = () => {
      value = null;
      search.cancel();
      results.replaceChildren();
      const q = input.value.trim();
      hint.textContent = q ? 'Ищем…' : '';
      if (q) search.run(q);
    };
    if (initial) hint.textContent = 'Город выбран';
    wrap.append(field(label, input), hint, results);
    return { wrap, get: () => value };
  }

  function personal() {
    shell('Расскажи о себе');
    void load(api.profile.get, profile => {
      const name = el('input');
      name.value = profile.name ?? '';
      name.placeholder = 'Как тебя зовут';
      name.maxLength = 50;
      name.autocomplete = 'given-name';
      const date = el('input');
      date.type = 'date';
      date.max = latestBirthDate();
      date.value = profile.birth_date ?? '';
      date.setAttribute('autocomplete', 'bday');
      const gender = genderPicker<Gender>('Пол', [[1, 'Мужской'], [2, 'Женский']], profile.gender);
      const city = cityPicker('Город', profile.city_id && profile.city_name
        ? { id: profile.city_id, name: profile.city_name } : null);
      const form = el('div', 'registration-form');
      form.append(field('Имя', name), field('Дата рождения', date),
        el('p', 'form-note', 'Регистрация сейчас доступна с 18 лет. Другие увидят только возраст.'),
        gender.group, city.wrap);
      page.append(form);
      changed = () => name.value.trim() !== (profile.name ?? '') ||
        date.value !== (profile.birth_date ?? '') || gender.get() !== profile.gender ||
        (city.get()?.id ?? null) !== profile.city_id;
      done(editing ? 'Сохранить изменения' : 'Продолжить', () => {
        const data = personalData(name.value, date.value, gender.get(), city.get());
        if (data.error !== undefined) { message.textContent = data.error; return; }
        void run(async () => {
          if (changed()) await api.profile.update(data.value);
          await advance('/registration/photos');
        });
      });
    }, personal);
  }

  function photoImage(photo: Photo, container: HTMLElement, signal: AbortSignal, onError?: () => void) {
    const img = el('img');
    img.alt = 'Фото ' + photo.position;
    container.append(img);
    void api.media.get(photo.id, signal).then(blob => {
      if (signal.aborted || lifetime.signal.aborted) return;
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(blob.type)) throw new Error('Invalid image');
      const url = URL.createObjectURL(blob);
      signal.addEventListener('abort', () => URL.revokeObjectURL(url), { once: true });
      img.onerror = () => { if (!signal.aborted) onError?.(); };
      img.src = url;
    }).catch(error => {
      if (signal.aborted || lifetime.signal.aborted) return;
      report(error);
      onError?.();
    });
  }

  function photos() {
    shell('Твои фото');
    void load(api.profile.get, profile => {
      let items = [...profile.photos].sort((a, b) => a.position - b.position);
      let needsRefresh = false;
      let imageFailure = false;
      let images = new AbortController();
      cleanup.push(() => images.abort());
      const grid = el('div', 'photo-grid');
      const hint = el('p', 'form-note', 'Добавь от 1 до 6 фотографий. Первое фото будет главным.');
      const input = el('input', 'file-input');
      input.type = 'file';
      input.accept = 'image/*';
      input.multiple = true;
      input.setAttribute('aria-label', 'Добавить фото');
      const description = el('textarea');
      description.maxLength = 2000;
      description.rows = 4;
      description.value = profile.description;
      description.placeholder = 'Что хочешь рассказать о себе?';
      const refresh = button('Обновить фотографии', () => void mutate(async () => {}), 'text-button');
      changed = () => description.value !== profile.description;
      const save = done(editing ? 'Сохранить изменения' : 'Продолжить', () => {
        if (!items.length) return;
        if ([...description.value].length > 2000) { message.textContent = 'Описание: не больше 2000 символов.'; return; }
        void run(async () => {
          if (changed()) await api.profile.update({ description: description.value });
          await advance('/registration/filters');
        }, renderControls);
      });

      async function mutate(operation: () => Promise<unknown>) {
        await run(async () => {
          let operationError: unknown;
          try {
            await operation();
          } catch (error) {
            operationError = error;
          } finally {
            needsRefresh = true;
            // Даже если ответ потерялся, перечитываем сохранённый сервером список.
            const fresh = await api.profile.get().catch(error => {
              throw new Error('Обновление профиля: ' + requestMessage(error) +
                (operationError ? ' Загрузка: ' + requestMessage(operationError) : ''));
            });
            if (lifetime.signal.aborted) return;
            items = [...fresh.photos].sort((a, b) => a.position - b.position);
            needsRefresh = false;
            renderGrid();
          }
          if (operationError) throw operationError;
        }, renderControls);
      }

      function renderControls() {
        save.disabled = busy || needsRefresh || !items.length;
        input.disabled = busy || needsRefresh || items.length >= MAX_PHOTOS;
        refresh.disabled = busy;
        refresh.hidden = !needsRefresh && !imageFailure;
        grid.querySelectorAll<HTMLButtonElement>('button').forEach(b => {
          b.disabled = busy || needsRefresh || b.dataset.boundary === 'true';
        });
      }

      function renderGrid() {
        images.abort();
        images = new AbortController();
        imageFailure = false;
        grid.replaceChildren();
        items.forEach((photo, i) => {
          const tile = el('div', 'photo-tile');
          const picture = el('div', 'photo-picture');
          photoImage(photo, picture, images.signal, () => {
            picture.classList.add('photo-unavailable');
            imageFailure = true;
            renderControls();
          });
          if (i === 0) picture.append(el('span', 'main-photo', 'Главное'));
          const tools = el('div', 'photo-tools');
          for (const direction of [-1, 1] as const) {
            const move = button(direction < 0 ? '‹' : '›', () => void mutate(() =>
              api.media.order(movePhoto(items.map(p => p.id), i, direction))), 'photo-tool');
            move.setAttribute('aria-label', 'Переместить фото ' + (i + 1) + (direction < 0 ? ' раньше' : ' позже'));
            move.dataset.boundary = String(i + direction < 0 || i + direction >= items.length);
            tools.append(move);
          }
          const remove = button('×', () => void mutate(() => api.media.remove(photo.id)), 'photo-tool remove-photo');
          remove.setAttribute('aria-label', 'Удалить фото ' + (i + 1));
          if (editing && items.length === 1) {
            remove.dataset.boundary = 'true';
            remove.title = 'Сначала добавь другое фото';
          }
          tools.append(remove);
          tile.append(picture, tools);
          grid.append(tile);
        });
        if (items.length < MAX_PHOTOS) {
          const add = button('Добавить фото', () => input.click(), 'photo-add');
          add.prepend(icon('add'));
          grid.append(add);
        }
        renderControls();
      }

      input.onchange = () => {
        const files = Array.from(input.files ?? []);
        input.value = '';
        if (!files.length || busy || needsRefresh) return;
        if (files.length > MAX_PHOTOS - items.length) {
          message.textContent = 'Можно добавить ещё ' + (MAX_PHOTOS - items.length) + ' фото.';
          return;
        }
        void mutate(async () => {
          const prepared: File[] = [];
          for (const file of files) {
            if (lifetime.signal.aborted) return;
            try { prepared.push(await preparePhoto(file)); }
            catch (error) {
              message.textContent = error instanceof Error ? error.message : 'Не удалось подготовить фото.';
              return;
            }
          }
          for (const file of prepared) {
            if (lifetime.signal.aborted) break;
            await api.media.upload(file);
          }
        });
      };
      page.append(hint, grid, input, ...(editing ? [el('p', 'form-note', 'Фото сохраняются сразу')] : []), refresh,
        field('О себе (необязательно)', description));
      renderGrid();
    }, photos);
  }

  function activeProfile() {
    shell('Редактировать анкету');
    void load(() => Promise.all([api.profile.get(), api.music.get()]), ([profile, savedMusic]) => {
      const original = [...profile.photos].sort((a,b)=>a.position-b.position).map(p=>p.id);
      let order = [...original];
      const files = new Map<number, File>();
      let nextKey = -1;
      let stale = false;
      let images = new AbortController();
      cleanup.push(()=>images.abort());
      const grid = el('div','photo-grid');
      const input = el('input','file-input'); input.type='file'; input.accept='image/*'; input.multiple=true;
      input.setAttribute('aria-label','Добавить фото');
      const name = el('input'); name.value=profile.name??''; name.maxLength=50; name.autocomplete='given-name';
      const date = el('input'); date.type='date'; date.value=profile.birth_date??''; date.disabled=true;
      const gender=genderPicker<Gender>('Пол',[[1,'Мужской'],[2,'Женский']],profile.gender);
      const city=cityPicker('Город',profile.city_id && profile.city_name?{id:profile.city_id,name:profile.city_name}:null);
      const description=el('textarea'); description.value=profile.description; description.maxLength=2000; description.rows=4;
      const form=el('div','registration-form');
      form.append(field('Имя',name),field('Дата рождения',date),
        el('p','form-note','Изменение даты рождения после публикации пока недоступно.'),gender.group,city.wrap,field('О себе',description));
      const musicCard=el('div','profile-music');
      musicCard.append(el('h2','','Музыкальная библиотека'),
        el('p','form-note',savedMusic ? (savedMusic.total_tracks===null?'Ручной выбор':'Импорт плейлиста')+' · исполнителей: '+savedMusic.artists.length+
          (savedMusic.total_tracks!==null?' · участий исполнителей: '+savedMusic.total_tracks:'') : 'Музыкальный профиль не заполнен.'),
        button('Изменить музыкальную библиотеку',()=>leave('/profile/music'),'secondary'));
      const reload=button('Проверить сохранённые данные',()=>leave('/profile/edit'),'secondary'); reload.hidden=true;
      function mediaChanged(){return order.length!==original.length || order.some((id,i)=>id!==original[i]);}
      changed=()=>mediaChanged() || name.value.trim()!==(profile.name??'') ||
        gender.get()!==profile.gender || (city.get()?.id??null)!==profile.city_id || description.value!==profile.description;
      const save=done('Сохранить изменения',()=>{
        if(stale || !order.length)return;
        const data=personalData(name.value,date.value,gender.get(),city.get());
        if(data.error!==undefined){message.textContent=data.error;return;}
        if([...description.value].length>2000){message.textContent='Описание: не больше 2000 символов.';return;}
        const patch=profilePatch(profile,{...data.value,description:description.value});
        void run(async()=>{
          let writing=false;
          try {
            if(mediaChanged()){
              // Проверяем текущую версию списка до любых операций.
              const current=await api.profile.get();
              const serverIds=[...current.photos].sort((a,b)=>a.position-b.position).map(p=>p.id);
              if(serverIds.join(',')!==original.join(',')){stale=true;message.textContent='Фотографии изменились. Проверь сохранённые данные.';return;}
              const prepared=new Map<number,File>();
              for(const [key,file] of files) {
                try { prepared.set(key,await preparePhoto(file)); }
                catch(error){message.textContent=error instanceof Error?error.message:'Не удалось подготовить фото.';return;}
              }
              const ids=new Map<number,number>();
              for(const op of planPhotos(original,order)){
                if(lifetime.signal.aborted)return;
                writing=true;
                if(op.kind==='remove') await api.media.remove(op.id);
                else {
                  const uploaded=await api.media.upload(prepared.get(op.key)!);
                  if(!Number.isSafeInteger(uploaded.id)||uploaded.id<=0)throw new Error('Invalid photo ID');
                  ids.set(op.key,uploaded.id);
                }
              }
              if(lifetime.signal.aborted)return;
              writing=true;
              await api.media.order(order.map(id=>id>0?id:ids.get(id)!));
            }
            if(lifetime.signal.aborted)return;
            if(Object.keys(patch).length){writing=true;await api.profile.update(patch);}
            await advance('/profile');
          } catch(error) {
            if(writing){stale=true;message.textContent='Часть изменений могла сохраниться. Проверь сохранённые данные перед повтором.';}
            if(error instanceof ApiError && (error.status===401||error.status===403)){report(error);return;}
            if(!writing)throw error;
          }
        },renderControls);
      });
      function renderControls(){
        save.disabled=busy||stale||!order.length;
        input.disabled=busy||stale||order.length>=MAX_PHOTOS;
        reload.hidden=!stale;
        if(stale){form.querySelectorAll<HTMLInputElement|HTMLButtonElement|HTMLTextAreaElement>('input,button,textarea').forEach(control=>control.disabled=true);musicCard.querySelector('button')!.disabled=true;}
        grid.querySelectorAll<HTMLButtonElement>('button').forEach(b=>b.disabled=busy||stale||b.dataset.boundary==='true');
      }
      function renderGrid(){
        images.abort(); images=new AbortController(); grid.replaceChildren();
        order.forEach((id,i)=>{
          const tile=el('div','photo-tile'); const picture=el('div','photo-picture');
          if(id>0)photoImage({id,position:i+1},picture,images.signal,()=>picture.classList.add('photo-unavailable'));
          else {
            const img=el('img');img.alt='Новое фото '+(i+1);
            const url=URL.createObjectURL(files.get(id)!);images.signal.addEventListener('abort',()=>URL.revokeObjectURL(url),{once:true});
            img.src=url;picture.append(img);
          }
          if(i===0)picture.append(el('span','main-photo','Главное'));
          const tools=el('div','photo-tools');
          for(const dir of [-1,1] as const){
            const move=button(dir<0?'‹':'›',()=>{order=movePhoto(order,i,dir);renderGrid();},'photo-tool');
            move.setAttribute('aria-label','Переместить фото '+(i+1)+(dir<0?' раньше':' позже'));
            move.dataset.boundary=String(i+dir<0||i+dir>=order.length);tools.append(move);
          }
          const remove=button('×',()=>{order=order.filter(k=>k!==id);files.delete(id);renderGrid();},'photo-tool remove-photo');
          remove.setAttribute('aria-label','Удалить фото '+(i+1));
          tools.append(remove);tile.append(picture,tools);grid.append(tile);
        });
        if(order.length<MAX_PHOTOS){
          const add=button('Добавить фото',()=>input.click(),'photo-add');add.prepend(icon('add'));grid.append(add);
        }
        renderControls();
      }
      input.onchange=()=>{
        const incoming=Array.from(input.files??[]);input.value='';
        if(busy||stale||!incoming.length)return;
        if(incoming.length>MAX_PHOTOS-order.length){message.textContent='Можно добавить ещё '+(MAX_PHOTOS-order.length)+' фото.';return;}
        for(const file of incoming){const key=nextKey--;files.set(key,file);order.push(key);}
        message.textContent='';renderGrid();
      };
      page.append(el('p','form-note','От 1 до 6 фотографий. Первое фото будет главным.'),grid,input,form,musicCard,reload);
      if (api.tracks) page.append(favoriteEditor(profile.favorite_tracks, api.tracks, report));
      renderGrid();
    },activeProfile);
  }

  function filters() {
    shell('Кого ты ищешь');
    void load(() => Promise.all([api.filters.get(), api.profile.get()]), ([saved, profile]) => {
      const gender = genderPicker<PreferredGender>('Кого ищешь', [[0, 'Всех'], [1, 'Парней'], [2, 'Девушек']], saved.preferred_gender);
      const min = el('input'), max = el('input');
      for (const input of [min, max]) { input.type = 'number'; input.min = '18'; input.max = '32767'; input.step = '1'; input.inputMode = 'numeric'; }
      min.value = saved.min_age?.toString() ?? '18';
      max.value = saved.max_age?.toString() ?? '30';
      const ages = el('div', 'age-fields');
      const ageSummary = el('p', 'age-summary');
      ageSummary.setAttribute('aria-live', 'polite');
      const ranges = [min, max].map((number, i) => {
        const part = el('div', 'age-part');
        const range = el('input');
        range.type = 'range';
        range.min = '18';
        range.max = String(Math.max(100, saved.min_age ?? 18, saved.max_age ?? 30));
        range.step = '1';
        range.value = number.value;
        range.setAttribute('aria-label', i === 0 ? 'Минимальный возраст' : 'Максимальный возраст');
        part.append(field(i === 0 ? 'От' : 'До', number), range);
        ages.append(part);
        return range;
      });
      function updateAgeSummary() {
        ageSummary.textContent = min.value && max.value && Number(min.value) <= Number(max.value)
          ? min.value + '–' + max.value + ' лет' : '';
      }
      [min, max].forEach((number, i) => {
        const range = ranges[i];
        number.addEventListener('input', () => {
          const value = Number(number.value);
          if (Number.isInteger(value) && value >= 18 && value <= 32767) {
            for (const slider of ranges) if (value > Number(slider.max)) slider.max = String(value);
            range.value = number.value;
          }
          updateAgeSummary();
        });
        range.oninput = () => {
          number.value = range.value;
          if (Number(min.value) > Number(max.value)) {
            const other = i === 0 ? 1 : 0;
            [min, max][other].value = range.value;
            ranges[other].value = range.value;
          }
          updateAgeSummary();
        };
      });
      updateAgeSummary();
      const city = profile.city_id ? {id: profile.city_id, name: profile.city_name ?? ''} : null;
      const form = el('div', 'registration-form');
      form.append(gender.group, el('span', 'field-label', 'Возраст'), ages, ageSummary);
      page.append(form);
      changed = () => gender.get() !== saved.preferred_gender ||
        Number(min.value) !== saved.min_age || Number(max.value) !== saved.max_age ||
        profile.city_id !== saved.preferred_city_id;
      done(editing ? 'Сохранить изменения' : 'Продолжить', () => {
        const data = filterData(gender.get(), min.value, max.value, city);
        if (data.error !== undefined) { message.textContent = data.error; return; }
        void run(async () => {
          if (changed()) await api.filters.save(data.value);
          await advance('/registration/preview');
        });
      });
    }, filters);
  }

  function preview() {
    shell('Твоя анкета');
    void load(() => Promise.all([api.profile.get(), api.music.get(), api.filters.get()]), ([profile, musicProfile, savedFilters]) => {
      const card = el('article', 'profile-preview');
      const sorted = [...profile.photos].sort((a, b) => a.position - b.position);
      const gallery = photoGallery(sorted, api.media.get, actions.accessChanged);
      cleanup.push(gallery.dispose);
      const edit = button('', () => actions.navigate('/registration/review/personal'), 'profile-edit');
      edit.setAttribute('aria-label', 'Редактировать анкету');
      edit.append(icon('edit'));
      const heading = page.querySelector('header');
      heading?.classList.add('preview-heading');
      heading?.append(edit);
      const info = el('div', 'preview-info');
      info.append(el('h2', '', [profile.name, profile.age].filter(v => v !== null).join(', ')),
        el('p', '', profile.city_name ?? ''));
      if (profile.description) info.append(el('p', 'about-text', profile.description));
      card.append(gallery.root, info);
      page.append(card);
      if (api.tracks) page.append(favoriteEditor(profile.favorite_tracks, api.tracks, report));
      const artists = musicProfile?.artists ?? [];
      if (artists.length) {
        const privateMusic = el('div', 'saved-music');
        privateMusic.append(icon('lock'), el('span', '', 'Музыкальный профиль сохранён'),
          el('small', '', 'Исполнителей: ' + artists.length + ' · не отображается в анкете'));
        page.append(privateMusic);
      }
      const check = button('Проверить сохранённые данные', actions.retry, 'text-button');
      check.hidden = true;
      const publish = done('Опубликовать анкету', () => void run(async () => {
        try { await api.registration.complete(); }
        catch (error) {
          if (error instanceof ApiError && error.status === 409) {
            const state = await api.registration.get();
            if (state.next_step !== 'preview') {
              await advance('/registration/preview');
              return;
            }
          }
          throw error;
        }
        await advance('/feed');
      }, () => { check.hidden = !message.textContent; }));
      if (!profile.name || profile.age === null || profile.age < 18 || !sorted.length || !artists.length ||
          Object.values(savedFilters).some(value => value === null)) {
        publish.disabled = true;
        check.hidden = false;
        message.textContent = 'Не все обязательные данные заполнены.';
      }
      footer.append(check);
    }, preview);
  }

  switch (route) {
    case '/registration/music': music(); break;
    case '/registration/personal': personal(); break;
    case '/registration/photos': published ? activeProfile() : photos(); break;
    case '/registration/filters': filters(); break;
    case '/registration/preview': preview(); break;
  }
  return () => {
    lifetime.abort();
    cleanup.splice(0).forEach(dispose => dispose());
  };
}
