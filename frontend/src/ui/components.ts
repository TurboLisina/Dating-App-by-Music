import type { Route } from '../router';
import type { ThemeController } from '../utils/theme';

export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K, cls = '', text = '',
) {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}

const paths = {
  feed: 'M6 3h12a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3ZM7 21h10M8 10v1m4-4v7m4-5v3',
  edit: 'M13.5 6.5l4 4M4 20l5-.9L20 8a2.8 2.8 0 0 0-4-4L4.9 15.1 4 20Z',
  dislike: 'M6 6l12 12M18 6 6 18',
  later: 'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18ZM12 7v5l3 2',
  heart: 'M12 20.5C10 19 2.5 14 2.5 8.5a5 5 0 0 1 9.5-2 5 5 0 0 1 9.5 2c0 5.5-7.5 10.5-9.5 12Z',
  profile: 'M16 7.5a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4.5 20.5a7.7 6.2 0 0 1 15 0',
  back: 'M20 12H4m7-7-7 7 7 7',
  next: 'm9 6 6 6-6 6',
  upload: 'M12 15V3m-5 5 5-5 5 5M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  notes: 'M9 17V5l12-2v12M9 9l12-2M9 17c0 4-6.5 5-6.5 1.5C2.5 15 9 14 9 17Zm12-2c0 4-6.5 5-6.5 1.5C14.5 13 21 12 21 15Z',
  search: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0M16 16l5 5',
  check: 'M4 12l5 5L20 6',
  add: 'M12 4v16M4 12h16',
  moon: 'M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z',
  sun: 'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  pause: 'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20ZM9 8v8m6-8v8',
  play: 'M8 5l12 7-12 7z',
  link: 'M10 14l4-4M8 16l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 10a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-1 1',
  lock: 'M7 10V7a5 5 0 0 1 10 0v3M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2M12 14v3',
  warning: 'M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M12 7v6m0 4v.1',
  offline: 'M3 3l18 18M2 9q1-1 3-2m4-1a15 15 0 0 1 13 3M5 13q2-2 4-2m5 0q3 .5 5 2M9 17q3-2 6 0m-3 3v.1',
  telegram: 'M2 11 22 3l-4 18-7-6-4 2v-4zM7 13l9-5-5 7',
} as const;

type Icon = keyof typeof paths;
const ns = 'http://www.w3.org/2000/svg';

export function icon(name: Icon) {
  const svg = document.createElementNS(ns, 'svg');
  const path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[name]);
  svg.append(path);
  return svg;
}

export function button(text: string, run: () => void, cls = 'primary') {
  const b = el('button', cls, text);
  b.type = 'button';
  b.onclick = run;
  return b;
}

export function field(label: string, input: HTMLInputElement | HTMLTextAreaElement) {
  const wrap = el('label', 'field', label);
  wrap.append(input);
  return wrap;
}

const logo = import.meta.glob<string>('../assets/logo.svg', {
  eager: true, query: '?url', import: 'default',
})['../assets/logo.svg'];

export function intro(start?: () => void) {
  const wrap = el('section', 'intro');
  const brand = el('div', 'brand');
  if (logo) {
    const img = el('img');
    img.src = logo;
    img.alt = '';
    brand.append(img);
  }
  brand.append(el('h1', '', 'DAM'), el('p', '', 'Знакомься с теми, кто слушает ту же музыку, что и ты.'));
  const action = start ? button('Начать', start) : el('p', 'hint', 'Открой приложение через Telegram.');
  if (!start) action.prepend(icon('telegram'));
  wrap.append(brand, action);
  return wrap;
}

export function header(title: string) {
  const node = el('header');
  node.append(el('h1', '', title));
  return node;
}

export function statusView(title: string, text: string, symbol: Icon, retry?: () => void) {
  const section = el('section', 'status');
  section.setAttribute('role', 'status');
  section.append(icon(symbol), el('h1', '', title), el('p', '', text));
  if (retry) section.append(button('Повторить попытку', retry));
  return section;
}

export function bottomNav(current: Route, paused: boolean, go: (path: Route) => void) {
  const nav = el('nav');
  nav.setAttribute('aria-label', 'Основные разделы');
  const tabs: [string, Icon, Route][] = [
    ['Знакомства', 'feed', paused ? '/paused' : '/feed'],
    ['Симпатии', 'heart', '/matches'],
    ['Профиль', 'profile', '/profile'],
  ];
  for (const [label, name, path] of tabs) {
    const tab = button(label, () => { if (path !== current) go(path); }, 'tab');
    tab.prepend(icon(name));
    if (path === current || path === '/matches' && current.startsWith('/matches/')) tab.setAttribute('aria-current', 'page');
    nav.append(tab);
  }
  return nav;
}

export function themePicker(theme: ThemeController) {
  const box = el('details', 'picker');
  const summary = el('summary', '', 'Оформление');
  const current = el('span');
  summary.append(current);
  const choices = el('div', 'choices');
  box.append(summary, choices);
  function update() {
    current.textContent = theme.get() === 'dark' ? 'Тёмная' : 'Светлая';
    for (const option of choices.querySelectorAll('button')) {
      option.setAttribute('aria-pressed', String(option.value === theme.get()));
    }
  }
  for (const value of ['light', 'dark'] as const) {
    const b = button(value === 'light' ? 'Светлая' : 'Тёмная', () => {
      theme.set(value);
      update();
    }, 'sample ' + value);
    b.value = value;
    b.prepend(icon(value === 'dark' ? 'moon' : 'sun'));
    b.append(icon('check'));
    choices.append(b);
  }
  update();
  return box;
}

export function artistAvatar(name: string, imageUrl?: string | null) {
  const avatar = el('span', 'artist-avatar');
  avatar.setAttribute('aria-hidden', 'true');
  const hash = [...name].reduce((value, char) => (value * 31 + char.charCodeAt(0)) >>> 0, 0);
  avatar.style.setProperty('--tone', String(hash % 360));
  if (imageUrl) {
    try {
      const url = new URL(imageUrl);
      if (url.protocol === 'https:' && !url.username && !url.password) {
        const image = el('img');
        image.alt = '';
        image.loading = 'lazy';
        image.referrerPolicy = 'no-referrer';
        image.addEventListener('error', () => image.remove(), { once: true });
        image.src = url.href;
        avatar.append(image);
      }
    } catch {
      // Название исполнителя остаётся доступным, диск служит заглушкой.
    }
  }
  return avatar;
}

export function pausedView(resume?: () => Promise<void>) {
  const section = el('section', 'paused-state');
  const mark = el('div', 'pause-mark');
  mark.append(icon('pause'));
  section.append(mark, el('h1', '', 'Знакомства на паузе'),
    el('p', '', 'Твоя анкета скрыта из ленты. Все симпатии сохранены.'));
  const action = button('Возобновить знакомства', async () => {
    if (!resume || action.disabled) return;
    action.disabled = true;
    message.textContent = '';
    try {
      await resume();
    } catch {
      message.textContent = 'Не удалось возобновить знакомства. Попробуй ещё раз.';
    } finally {
      action.disabled = false;
    }
  });
  action.prepend(icon('play'));
  action.disabled = !resume;
  const message = el('p', 'resume-message');
  message.setAttribute('role', 'status');
  section.append(action, message);
  return section;
}
