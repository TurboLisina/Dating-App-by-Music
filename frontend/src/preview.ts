import './styles/global.css';
import { createThemeController } from './utils/theme';
import { artistAvatar, button, el, field, header, icon, themePicker } from './ui/components';
import { renderScreen } from './ui/screens';
import type { Route } from './router';
import type { AppState } from './store';
import type { RegistrationStep, UserStatus } from './types/api';

if (import.meta.env.DEV) {
  const root = document.querySelector<HTMLElement>('#app')!;
  const frame = el('div', 'preview-screen');
  const toolbar = el('div', 'preview-toolbar');
  const select = el('select');
  const views = {
    welcome: 'Приветствие', music: 'Твоя музыка', manual: 'Исполнители', yandex: 'Яндекс Музыка',
    personal: 'Личные данные',
    feed: 'Знакомства',
    matches: 'Симпатии', profile: 'Профиль', paused: 'Пауза',
    blocked: 'Блокировка', loading: 'Загрузка', offline: 'Нет сети',
    error: 'Ошибка сервера', components: 'Компоненты',
  };
  type View = keyof typeof views;
  const routes: Partial<Record<View, [Route, UserStatus, RegistrationStep]>> = {
    welcome: ['/welcome', 0, 'music'],
    personal: ['/registration/personal', 0, 'personal'],
    feed: ['/feed', 1, 'feed'],
    matches: ['/matches', 1, 'feed'],
    profile: ['/profile', 1, 'feed'],
    paused: ['/paused', 2, 'paused'],
    blocked: ['/blocked', 3, 'blocked'],
  };

  select.setAttribute('aria-label', 'Экран предпросмотра');
  for (const [key, name] of Object.entries(views)) select.add(new Option(name, key));

  const theme = createThemeController('dark', value => {
    document.documentElement.dataset.theme = value;
  });
  const switcher = button('', () => {
    theme.set(theme.get() === 'dark' ? 'light' : 'dark');
    if (select.value === 'profile') show('profile');
  }, 'tool');
  switcher.setAttribute('aria-label', 'Сменить тему');
  switcher.append(icon('sun'), icon('moon'));
  toolbar.append(select, switcher);
  root.append(toolbar, frame);

  // Демонстрационные имена; реальный каталог запрашивается через GET /music/artists.
  const artists = [
    'CUPSIZE', 'LIDA', 'CMH', 'Пошлая Молли', 'DK', 'GSPD',
    'дора', 'кис-кис', 'алёна швец.', 'Платина', 'OG Buda', 'MAYOT',
  ];
  const chosen = new Set<string>();

  function step(title: string, previous: View) {
    const page = el('div', 'page music');
    const bar = el('div', 'step');
    const back = button('', () => show(previous), 'tool');
    back.setAttribute('aria-label', 'Назад');
    back.append(icon('back'));
    const progress = el('progress');
    progress.max = 5;
    progress.value = 1;
    progress.setAttribute('aria-label', 'Прогресс регистрации');
    bar.append(back, progress);
    page.append(bar, header(title));
    frame.replaceChildren(page);
    return page;
  }

  function music() {
    const page = step('Твоя музыка', 'welcome');
    page.append(el('p', '', 'Выбери один способ, чтобы мы нашли людей с похожим музыкальным вкусом.'));
    const methods = el('div', 'methods');
    function method(view: 'yandex' | 'manual', title: string, detail: string) {
      const row = button('', () => show(view), 'method');
      const label = el('span', '', title);
      label.append(el('small', '', detail));
      row.append(icon(view === 'yandex' ? 'link' : 'notes'), label, icon('next'));
      methods.append(row);
    }
    method('yandex', 'Яндекс Музыка', 'Импорт по ссылке на плейлист');
    method('manual', 'Выбрать исполнителей', 'Вручную, от 1 до 50');
    const note = el('p', 'privacy', 'В анкете не будет полного плейлиста');
    note.prepend(icon('lock'));
    page.append(methods, note);
  }

  function manual() {
    const page = step('Исполнители', 'music');
    page.classList.add('manual');
    const search = el('label', 'search');
    const input = el('input');
    input.type = 'search';
    input.placeholder = 'Найти исполнителя';
    input.setAttribute('aria-label', input.placeholder);
    search.append(icon('search'), input);
    const list = el('div', 'artist-list');
    const count = el('strong');
    const bars = el('div', 'bars');
    bars.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 50; i++) bars.append(el('i'));
    count.setAttribute('aria-live', 'polite');
    let only = false;
    const filter = button('', () => {
      only = !only;
      input.value = '';
      update();
    }, 'filter');
    const summary = el('div', 'meter');
    summary.append(el('span', '', 'Выбрано'), count, bars);
    const done = button('Продолжить', () => show('personal'));
    function update() {
      count.textContent = chosen.size + ' / 50';
      Array.from(bars.children).forEach((bar, i) => bar.classList.toggle('lit', i < chosen.size));
      done.disabled = !chosen.size;
      if (!chosen.size) only = false;
      filter.disabled = !chosen.size;
      filter.textContent = only ? 'Показать всех' : 'Показать выбранных';
      list.replaceChildren();
      artists.forEach((name, i) => {
        if (only && !chosen.has(name)) return;
        if (!name.toLowerCase().replaceAll('ё', 'е').startsWith(input.value.trim().toLowerCase().replaceAll('ё', 'е'))) return;
        const row = button(name, () => {
          if (chosen.has(name)) chosen.delete(name);
          else if (chosen.size < 50) chosen.add(name);
          update();
          const next = list.querySelector<HTMLButtonElement>('[value="' + i + '"]');
          (next ?? list.querySelector('button') ?? input).focus({ preventScroll: true });
        }, 'artist');
        row.value = String(i);
        row.setAttribute('aria-pressed', String(chosen.has(name)));
        row.prepend(artistAvatar(name));
        const mark = el('span', 'artist-mark');
        mark.append(icon(chosen.has(name) ? 'check' : 'add'));
        row.append(mark);
        list.append(row);
      });
      if (!list.childElementCount) list.append(el('p', '', 'Ничего не найдено'));
    }
    input.oninput = update;
    update();
    page.append(search, summary, filter, list);
    frame.append(done);
  }

  let paused = false;
  function show(view: View) {
    if (view === 'paused' || view === 'feed') paused = view === 'paused';
    select.value = view;
    frame.removeAttribute('aria-busy');
    if (view === 'music') return music();
    if (view === 'manual') return manual();
    if (view === 'yandex') {
      const page = step('Яндекс Музыка', 'music');
      const input = el('input');
      input.type = 'url';
      input.placeholder = 'https://music.yandex.ru/…';
      input.autocomplete = 'off';
      const action = button('Импортировать', () => {});
      action.disabled = true;
      page.append(el('p', '', 'Открой публичный плейлист в Яндекс Музыке, скопируй ссылку и вставь её сюда.'),
        field('Ссылка на плейлист', input),
        el('p', 'demo', 'Импорт пока не подключён к API приложения.'));
      frame.append(action);
      return;
    }
    if (view === 'components') {
      const page = el('div', 'page stack');
      const input = el('input');
      input.placeholder = 'Например, CUPSIZE';
      page.append(field('Исполнитель', input),
        button('Продолжить', () => show('music')),
        button('Очистить', () => { input.value = ''; }, 'secondary'),
        themePicker(theme));
      frame.replaceChildren(header('Компоненты'), page);
      return;
    }
    const route = routes[view];
    const onPause = paused && (view === 'matches' || view === 'profile');
    const state: AppState = route
      ? { kind: 'ready', session: { userId: 1, status: onPause ? 2 : route[1], next_step: onPause ? 'paused' : route[2] } }
      : { kind: view === 'loading' ? 'loading' : 'unavailable' };
    renderScreen(frame, state, route?.[0] ?? null, {
      theme, retry: () => show('welcome'),
      resume: async () => show('feed'),
      navigate: path => {
        if (path === '/registration/music') return show('music');
        const target = Object.entries(routes).find(([, v]) => v[0] === path);
        if (target) show(target[0] as View);
      },
    }, view !== 'offline');
  }
  select.onchange = () => show(select.value as View);
  show('welcome');
}
