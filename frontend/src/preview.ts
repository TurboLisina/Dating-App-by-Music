import './styles/global.css';
import { createThemeController } from './utils/theme';
import { button, el, field, header, icon, themePicker } from './ui/components';
import { renderScreen } from './ui/screens';
import { createDemoFeed } from './feed/demo';
import { createDemoRegistration, demoArtists } from './registration/demo';
import { matchId, type Route } from './router';
import type { AppState } from './store';
import type { RegistrationStep, UserStatus } from './types/api';

if (import.meta.env.DEV) {
  const root = document.querySelector<HTMLElement>('#app')!;
  const frame = el('div', 'preview-screen');
  const toolbar = el('div', 'preview-toolbar');
  const select = el('select');
  const views = {
    welcome: 'Приветствие', music: 'Твоя музыка', manual: 'Исполнители', yandex: 'Яндекс Музыка',
    editPersonal: 'Редактор анкеты', editPhotos: 'Редактор фото', editMusic: 'Редактор музыки', editFilters: 'Редактор поиска',
    personal: 'Личные данные', photos: 'Фотографии', filters: 'Настройки поиска', preview: 'Предпросмотр анкеты',
    feed: 'Знакомства', feedEmpty: 'Пустая лента', feedError: 'Ошибка ленты', matches: 'Симпатии', matchesEmpty: 'Симпатии — пусто', matchesLong: 'Симпатии — длинный список', matchesPaused: 'Симпатии — пауза', profile: 'Профиль', profileEdit: 'Редактировать профиль', profileMusic: 'Музыка профиля', profileFilters: 'Фильтры профиля', profilePaused: 'Профиль на паузе', deleted: 'Профиль удалён', paused: 'Пауза', blocked: 'Блокировка',
    loading: 'Загрузка', offline: 'Нет сети', error: 'Ошибка сервера', components: 'Компоненты',
  };
  type View = keyof typeof views;
  const routes: Partial<Record<View, [Route, UserStatus, RegistrationStep]>> = {
    welcome: ['/welcome', 0, 'music'],
    music: ['/registration/music', 0, 'music'],
    manual: ['/registration/music', 0, 'music'],
    yandex: ['/registration/music', 0, 'music'],
    editPersonal: ['/registration/review/personal', 0, 'preview'],
    editPhotos: ['/registration/review/photos', 0, 'preview'],
    editMusic: ['/registration/review/music', 0, 'preview'],
    editFilters: ['/registration/review/filters', 0, 'preview'],
    personal: ['/registration/personal', 0, 'personal'],
    photos: ['/registration/photos', 0, 'photos'],
    filters: ['/registration/filters', 0, 'filters'],
    preview: ['/registration/preview', 0, 'preview'],
    feed: ['/feed', 1, 'feed'],
    feedEmpty: ['/feed', 1, 'feed'],
    feedError: ['/feed', 1, 'feed'],
    matches: ['/matches', 1, 'feed'],
    matchesEmpty: ['/matches', 1, 'feed'], matchesLong: ['/matches', 1, 'feed'], matchesPaused: ['/matches', 2, 'paused'],
    profile: ['/profile', 1, 'feed'],
    profileEdit: ['/profile/edit',1,'feed'], profileMusic:['/profile/music',1,'feed'], profileFilters:['/profile/filters',1,'feed'], profilePaused:['/profile',2,'paused'],
    paused: ['/paused', 2, 'paused'],
    blocked: ['/blocked', 3, 'blocked'],
  };
  const demo = createDemoRegistration();
  const demoFeed = createDemoFeed();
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
  toolbar.append(select, el('span', 'preview-label', 'Демо'), switcher);
  root.append(toolbar, frame);

  let paused = false;
  const matchMemory = { scrollTop: 0 };
  let dispose: (() => void) | void;
  function go(path: Route) {
    if(path==='/profile'){demo.sample();void demo.api.profile.setStatus(paused?2:1);}
    if (matchId(path) !== null) { show(paused ? 'matchesPaused' : 'matches', path); return; }
    const target = Object.entries(routes).find(([, v]) => v[0] === path);
    if (target) show(target[0] as View);
  }
  function show(view: View, override?: Route) {
    dispose?.();
    dispose = undefined;
    if (view === 'matchesPaused' || view === 'profilePaused') paused = true;
    if (view === 'paused' || view === 'feed' || view === 'feedEmpty' || view === 'feedError') paused = view === 'paused';
    select.value = view;
    frame.removeAttribute('aria-busy');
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
    const onPause = paused && (view.startsWith('matches') || view.startsWith('profile'));
    const state: AppState = route
      ? { kind: 'ready', session: { userId: 1, status: onPause ? 2 : route[1], next_step: onPause ? 'paused' : route[2] } }
      : { kind: view === 'deleted' ? 'deleted' : view === 'loading' ? 'loading' : 'unavailable' };
    dispose = renderScreen(frame, state, override ?? route?.[0] ?? null, {
      theme, retry: () => show(view==='deleted'?'welcome':view),
      resume: async () => {await demo.api.profile.setStatus(1);show('feed');},
      navigate: go,
      feed: { api: demoFeed.api, navigate: go, accessChanged: () => show('error') },
      matches: { api: {matches:demoFeed.matchesApi, reactions:demoFeed.reactionsApi,
        media:{...demo.api.media,get:demoFeed.api.media.get}},
        memory:matchMemory, navigate:go, accessChanged:()=>show('error'),
        openContact:()=>{ window.alert('Демо: в Telegram здесь откроется диалог.'); } },
      profile: {api:demo.api,theme,navigate:go,accessChanged:()=>show('error'),
        setStatus:async status=>{await demo.api.profile.setStatus(status);paused=status===2;show(paused?'profilePaused':'profile');},
        remove:async()=>{await demo.api.profile.remove();paused=false;show('deleted');}},
      registration: {
        api: demo.api, navigate: go, retry: () => show(view),
        advance: async (path, signal) => { if (!signal.aborted) go(path); },
        accessChanged: () => show('error'),
        demoArtists,
        demoMusicView: view === 'manual' || view === 'yandex' ? view : undefined,
      },
    }, view !== 'offline');
  }
  select.onchange = () => {
    if (select.value === 'feed' || select.value === 'feedEmpty' || select.value === 'feedError')
      demoFeed.reset(select.value === 'feedEmpty' ? 'empty' : select.value === 'feedError' ? 'error' : 'normal');
    if (select.value.startsWith('matches')) {
      dispose?.(); dispose = undefined;
      paused = select.value === 'matchesPaused';
      demoFeed.resetMatches(select.value==='matchesEmpty'?'empty':select.value==='matchesLong'?'long':'normal');
      matchMemory.scrollTop=0;
    }
    if (select.value === 'preview' || select.value.startsWith('edit')) {demo.sample();}
    if(select.value.startsWith('profile')){demo.sample();paused=select.value==='profilePaused';void demo.api.profile.setStatus(paused?2:1);}
    show(select.value as View);
  };
  show('welcome');
}
