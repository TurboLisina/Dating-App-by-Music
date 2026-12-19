import { ApiError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import { readTracks, type Track } from '../tracks';
import { button, el, icon } from './components';

function song(track: Track) {
  const row = el('span', 'song');
  const cover = el('span', 'song-cover');
  cover.append(icon('notes'));
  if (track.release_id) {
    const image = el('img');
    image.alt = '';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    image.onload = () => cover.querySelector('svg')?.remove();
    image.onerror = () => image.remove();
    image.src = 'https://coverartarchive.org/release/' + track.release_id + '/front-250';
    cover.append(image);
  }
  const label = el('span', 'song-label');
  label.append(el('strong', '', track.title), el('small', '', track.artist_name));
  row.append(cover, label);
  return row;
}

export function favoriteGrid(raw: unknown) {
  const tracks = readTracks(raw);
  const section = el('section', 'favorite-grid');
  if (!tracks.length) { section.hidden = true; return section; }
  section.append(el('h3', '', 'Любимые треки'), ...tracks.map(song));
  return section;
}

export function favoriteEditor(raw: unknown[], api: Endpoints['tracks'], report: (error: unknown) => void) {
  const panel = el('section', 'favorite-panel');
  let saved = readTracks(raw);
  function refresh() {
    const edit = button(saved.length ? 'Изменить треки' : 'Добавить любимые треки', open, 'secondary');
    panel.replaceChildren(favoriteGrid(saved), edit,
      el('small', 'form-note', 'По желанию · до 8 треков в анкете'));
  }

  function open() {
    const selected = [...saved];
    const dialog = el('dialog', 'track-picker');
    const heading = el('h2');
    const search = el('form', 'track-search');
    const input = el('input');
    input.type = 'search';
    input.placeholder = 'Название или исполнитель';
    input.setAttribute('aria-label', input.placeholder);
    input.maxLength = 100;
    input.minLength = 2;
    input.required = true;
    const find = el('button', 'secondary', 'Найти');
    find.type = 'submit';
    search.append(input, find);
    const note = el('p', 'form-note');
    note.setAttribute('role', 'status');
    const results = el('div');
    const list = el('div');
    const controls = el('div', 'track-controls');
    let pending: AbortController | undefined;
    let saving = false;
    const choices = new Map<string, { add: HTMLButtonElement; mark: HTMLElement }>();
    const cancel = button('Отмена', () => dialog.close(), 'secondary');
    const save = button('Сохранить', async () => {
      if (saving) return;
      pending?.abort();
      saving = true;
      save.disabled = cancel.disabled = true;
      list.inert = results.inert = search.inert = true;
      try {
        saved = readTracks(await api.save(selected.map(t => t.id)));
        dialog.close();
        refresh();
      } catch (error) {
        note.textContent = 'Не удалось сохранить. Попробуй ещё раз.';
        if (error instanceof ApiError && [401, 403].includes(error.status)) report(error);
      } finally {
        saving = false;
        save.disabled = cancel.disabled = false;
        list.inert = results.inert = search.inert = false;
      }
    });
    controls.append(cancel, save);

    // Сохраняем элементы обложек при изменении списка.
    function updateControls() {
      heading.textContent = 'Любимые треки · ' + selected.length + '/8';
      for (const [id, { add, mark }] of choices) {
        const added = selected.some(t => t.id === id);
        add.disabled = added || selected.length >= 8;
        mark.textContent = added ? '✓' : '+';
      }
      list.querySelectorAll<HTMLButtonElement>('button:first-of-type').forEach((up, i) => {
        up.disabled = i === 0;
      });
    }

    function appendRow(track: Track) {
      const row = el('div', 'track-choice');
      const up = button('↑', () => {
        const i = selected.indexOf(track);
        if (i < 1) return;
        selected.splice(i - 1, 0, ...selected.splice(i, 1));
        list.insertBefore(row, row.previousElementSibling);
        updateControls();
      }, 'track-action');
      up.setAttribute('aria-label', 'Выше · ' + track.title);
      const remove = button('×', () => {
        selected.splice(selected.indexOf(track), 1);
        row.remove();
        updateControls();
      }, 'track-action');
      remove.setAttribute('aria-label', 'Удалить · ' + track.title);
      row.append(song(track), up, remove);
      list.append(row);
    }

    function showResults(hits: Track[]) {
      choices.clear();
      results.replaceChildren();
      for (const track of hits) {
        const add = button('', () => {
          selected.push(track);
          appendRow(track);
          updateControls();
        }, 'track-choice');
        const mark = el('span', 'track-action');
        choices.set(track.id, { add, mark });
        add.append(song(track), mark);
        results.append(add);
      }
      updateControls();
    }

    input.oninput = () => {
      pending?.abort();
      choices.clear();
      results.replaceChildren();
      note.textContent = '';
      find.disabled = false;
    };
    search.onsubmit = async event => {
      event.preventDefault();
      const query = input.value.trim();
      if (query.length < 2 || find.disabled) return;
      const request = pending = new AbortController();
      find.disabled = true;
      note.textContent = 'Ищем в MusicBrainz…';
      try {
        const data = await api.search(query, request.signal);
        if (request.signal.aborted) return;
        const hits = readTracks(data, 10);
        note.textContent = hits.length ? 'Нажми на трек, чтобы добавить' : 'Ничего не найдено';
        showResults(hits);
      } catch (error) {
        if (request.signal.aborted) return;
        if (error instanceof ApiError && [401, 403].includes(error.status)) report(error);
        note.textContent = error instanceof ApiError && error.status === 429
          ? 'Поиск занят. Повтори через пару секунд.' : 'Поиск недоступен. Попробуй позже.';
      } finally {
        if (request === pending) find.disabled = false;
      }
    };
    dialog.oncancel = event => { if (saving) event.preventDefault(); };
    dialog.onclose = () => { pending?.abort(); dialog.remove(); };
    dialog.setAttribute('aria-label', 'Любимые треки');
    const scroll = el('div', 'track-scroll');
    scroll.append(list, note, results);
    dialog.append(heading, search, scroll, controls);
    panel.append(dialog);
    selected.forEach(appendRow);
    updateControls();
    dialog.showModal();
  }
  refresh();
  return panel;
}
