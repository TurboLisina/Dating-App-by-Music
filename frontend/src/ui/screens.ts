import { isReviewRoute, isProfileRoute, matchId, type Route } from '../router';
import type { AppState } from '../store';
import type { ThemeController } from '../utils/theme';
import { mountFeed, type FeedActions } from '../feed/screen';
import { mountMatches, type MatchesActions } from '../matches/screen';
import { mountProfile, type ProfileActions } from '../profile/screen';
import { mountRegistration, type RegistrationActions } from '../registration/screens';
import { bottomNav, button, el, header, intro, pausedView, statusView, themePicker } from './components';

export interface ScreenActions {
  navigate: (route: Route) => void;
  retry: () => void;
  theme: ThemeController;
  resume?: () => Promise<void>;
  registration?: RegistrationActions;
  feed?: FeedActions;
  matches?: MatchesActions;
  profile?: ProfileActions;
}

const titles = {
  '/registration/music': 'Твоя музыка',
  '/registration/personal': 'Расскажи о себе',
  '/registration/photos': 'Твои фото',
  '/registration/filters': 'Кого ты ищешь',
  '/registration/preview': 'Твоя анкета',
};

export function renderScreen(
  root: HTMLElement, state: AppState, route: Route | null,
  actions: ScreenActions, online = true,
) {
  const page = el('div', 'page');
  root.replaceChildren(page);
  root.setAttribute('aria-busy', String(state.kind === 'loading'));

  if (state.kind === 'outside-telegram' || route === '/welcome' && state.kind === 'ready') {
    page.append(intro(state.kind === 'ready'
      ? () => actions.navigate('/registration/music') : undefined));
    return;
  }
  if (state.kind === 'deleted') {
    const view=statusView('Профиль удалён','Анкета и данные знакомств удалены. При желании можно зарегистрироваться заново.','profile');
    view.append(button('Начать заново',actions.retry));page.append(view);return;
  }
  if (state.kind === 'loading') {
    const loader = el('div', 'loader');
    loader.setAttribute('role', 'status');
    loader.setAttribute('aria-label', 'Загрузка');
    loader.append(el('i'), el('i'), el('i'));
    page.append(loader);
    return;
  }
  if (state.kind === 'username-required' || route === '/registration/username') {
    page.append(statusView('Имя пользователя', 'Укажи имя пользователя в Telegram и открой приложение заново.', 'profile'));
    return;
  }
  if (state.kind === 'unauthorized') {
    page.append(statusView('Сессия истекла', 'Открой приложение заново через Telegram.', 'telegram'));
    return;
  }
  if (state.kind !== 'ready') {
    page.append(online
      ? statusView('Не удалось подключиться', 'Попробуй ещё раз через минуту.', 'warning', actions.retry)
      : statusView('Нет подключения', 'Проверь подключение к интернету.', 'offline', actions.retry));
    return;
  }
  if (!route || route === '/welcome') return;
  if (route === '/blocked') {
    page.append(statusView('Анкета заблокирована', 'Доступ к приложению ограничен.', 'lock'));
    return;
  }
  if (route === '/profile' && actions.profile) {
    const dispose=mountProfile(root,page,actions.profile);
    root.append(bottomNav(route,state.session.status===2,actions.navigate));
    return dispose;
  } else if (route === '/profile') {
    root.prepend(header('Профиль'));
    page.append(themePicker(actions.theme));
  } else if (route === '/paused') {
    page.append(header('Знакомства'), pausedView(actions.resume));
  } else if (route === '/feed' && actions.feed) {
    const dispose = mountFeed(root, page, actions.feed);
    root.append(bottomNav(route, false, actions.navigate));
    return dispose;
  } else if ((route === '/matches' || matchId(route) !== null) && actions.matches) {
    const dispose = mountMatches(root,page,actions.matches,state.session.status === 2,matchId(route));
    root.append(bottomNav(route,state.session.status === 2,actions.navigate));
    return dispose;
  } else if (route === '/feed' || route === '/matches' || matchId(route) !== null) {
    const feed = route === '/feed';
    page.append(header(feed ? 'Знакомства' : 'Симпатии'), el('p', '', 'Раздел пока не подключён.'));
  } else {
    if (actions.registration) {
      return mountRegistration(root, page, route as Parameters<typeof mountRegistration>[2], actions.registration);
    }
    page.append(header(isReviewRoute(route) || isProfileRoute(route) ? 'Редактирование анкеты' : titles[route as keyof typeof titles]), el('p', '', 'Не удалось открыть регистрацию.'));
  }
  if (state.session.status === 1 || state.session.status === 2) {
    root.append(bottomNav(route, state.session.status === 2, actions.navigate));
  }
}
