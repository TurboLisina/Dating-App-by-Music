import type { Route } from '../router';
import type { Candidate, ReactionType } from '../types/api';
import { button, el, icon, statusView } from '../ui/components';
import { photoGallery } from '../ui/gallery';
import { createFeedController, displayedScore, type FeedApi, type FeedState } from './model';

export interface FeedActions {
  api: FeedApi;
  navigate: (route: Route) => void;
  accessChanged: (status: 401 | 403) => void;
}

export function mountFeed(root: HTMLElement, page: HTMLElement, actions: FeedActions) {
  page.classList.add('feed-page');
  const footer = el('div', 'feed-actions');
  root.append(footer);
  let disposeGallery: (() => void) | undefined;
  let currentCard: Candidate | null = null;
  let alive = true;
  let reactionButtons: HTMLButtonElement[] = [];

  function releasePhoto() {
    disposeGallery?.();
    disposeGallery = undefined;
  }
  function clear() {
    releasePhoto();
    currentCard = null;
    reactionButtons = [];
    footer.replaceChildren();
    footer.hidden = true;
    page.replaceChildren();
    page.scrollTop = 0;
  }
  function score(candidate: Candidate) {
    const ring = el('div', 'feed-score');
    ring.style.setProperty('--score', String(candidate.compatibility) + '%');
    const value = el('strong', '', displayedScore(candidate.compatibility) + '%');
    ring.setAttribute('role', 'img');
    ring.setAttribute('aria-label', 'Музыкальная совместимость ' + displayedScore(candidate.compatibility) + '%');
    ring.append(value);
    return ring;
  }

  function showCard(candidate: Candidate, sending: boolean) {
    if (currentCard === candidate) {
      reactionButtons.forEach(b => { b.disabled = sending; });
      footer.setAttribute('aria-busy', String(sending));
      return;
    }
    clear();
    currentCard = candidate;
    const article = el('article', 'feed-card');
    const gallery = photoGallery(candidate.photos, actions.api.media.get, actions.accessChanged);
    gallery.root.classList.add('feed-photo');
    disposeGallery = gallery.dispose;
    const details = el('div', 'feed-identity');
    const name = el('div', 'feed-person');
    name.append(el('h1', '', candidate.name + ', ' + candidate.age), el('p', '', candidate.city_name));
    details.append(name, score(candidate));
    article.append(gallery.root);
    article.append(details);
    if (candidate.description.trim()) article.append(el('p', 'feed-description', candidate.description));
    page.append(article);
    footer.hidden = false;
    const reactions: [ReactionType, string, 'dislike' | 'later' | 'heart', string][] = [
      [2, 'Дизлайк', 'dislike', 'dislike'],
      [3, 'Отложить', 'later', 'later'],
      [1, 'Лайк', 'heart', 'like'],
    ];
    reactionButtons = reactions.map(([type, label, symbol, cls]) => {
      const b = button('', () => void controller.react(type), 'feed-reaction ' + cls);
      b.setAttribute('aria-label', label);
      b.append(icon(symbol));
      b.disabled = sending;
      footer.append(b);
      return b;
    });
  }

  function render(state: FeedState) {
    if (!alive) return;
    if (state.kind === 'card') { showCard(state.candidate, state.sending); return; }
    clear();
    if (state.kind === 'loading') {
      const loading = el('div', 'loader'); loading.setAttribute('aria-label', 'Загрузка анкет');
      loading.setAttribute('role', 'status');
      loading.append(el('i'), el('i'), el('i'));
      page.append(loading);
    } else if (state.kind === 'empty') {
      const empty = statusView('Пока все анкеты просмотрены', 'Новые знакомства появятся, когда найдутся подходящие анкеты.', 'search');
      empty.append(button('Обновить ленту', () => void controller.load(), 'secondary'));
      page.append(empty);
    } else if (state.kind === 'matched') {
      const matched = statusView('Взаимная симпатия!', 'Вы понравились друг другу. Новое совпадение появится в симпатиях.', 'heart');
      matched.append(button('Продолжить знакомства', () => void controller.load()),
        button('Симпатии', () => actions.navigate('/matches'), 'secondary'));
      page.append(matched);
    } else if (state.kind === 'error') {
      const view = statusView('Не удалось обновить ленту', state.uncertain
        ? 'Не удалось подтвердить реакцию. Обнови ленту, чтобы проверить актуальное состояние.'
        : 'Попробуй ещё раз. Это не значит, что анкеты закончились.', 'warning');
      view.append(button('Обновить ленту', () => void controller.load(), 'secondary'));
      page.append(view);
    }
  }
  const controller = createFeedController(actions.api, render, actions.accessChanged);
  void controller.load();
  return () => { alive = false; controller.dispose(); releasePhoto(); };
}
