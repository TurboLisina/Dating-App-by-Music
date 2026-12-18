import { ApiError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import type { Route } from '../router';
import { button, el, header, icon, statusView } from '../ui/components';
import { compatibilityRing, personCard } from '../ui/person-card';
import { telegramContactUrl, validateMatch, validateMatches } from './model';

export interface MatchesActions {
  api: Pick<Endpoints, 'matches' | 'media' | 'reactions'>;
  navigate: (route: Route) => void;
  accessChanged: (status: 401 | 403) => void;
  openContact: (url: string) => void;
  memory: { scrollTop: number };
}

export function mountMatches(root: HTMLElement, page: HTMLElement, actions: MatchesActions,
  paused: boolean, candidateId: number | null) {
  const life = new AbortController();
  const urls = new Set<string>();
  let disposeCard: (() => void) | undefined;
  let observer: IntersectionObserver | undefined;
  let busy = false;
  let dialog: HTMLDialogElement | undefined;
  const alive = () => !life.signal.aborted;
  const title = header(candidateId === null ? 'Взаимные симпатии' : 'Анкета');
  if (candidateId !== null) {
    title.classList.add('match-heading');
    const back = button('', () => actions.navigate('/matches'), 'tool');
    back.setAttribute('aria-label', 'Назад к симпатиям');
    back.append(icon('back'));
    title.prepend(back);
  }
  root.prepend(title);
  page.classList.add('matches-page');
  const footer = el('div', 'match-footer');
  const message = el('p', 'form-message');
  message.setAttribute('role', 'status');
  footer.append(message);
  root.append(footer);

  function errorText(error: unknown) {
    if (error instanceof ApiError && error.status === 409) return 'Контакт сейчас недоступен.';
    return 'Не удалось получить подтверждение от сервера. Проверь подключение и повтори позже.';
  }
  function access(error: unknown) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      actions.accessChanged(error.status); return true;
    }
    return false;
  }
  async function perform(task: () => Promise<void>, onError?: (error: unknown) => void) {
    if (busy || !alive()) return;
    busy = true;
    message.textContent = '';
    const controls = Array.from(root.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
    controls.forEach(b => b.disabled = true);
    root.setAttribute('aria-busy','true');
    try { await task(); }
    catch (error) {
      if (alive() && !access(error)) {
        if (onError) onError(error);
        else message.textContent = errorText(error);
      }
    } finally {
      busy = false;
      if (alive()) {
        controls.forEach(b => { if (b.isConnected) b.disabled = false; });
        root.setAttribute('aria-busy','false');
      }
    }
  }
  function confirm(title: string, text: string, label: string, task: () => Promise<void>, danger = false) {
    if (busy || dialog?.open) return;
    dialog = el('dialog','edit-dialog');
    const modal = dialog;
    modal.append(el('h2','',title),el('p','',text),
      button(label, () => { modal.close(); void perform(task); }, danger ? 'danger' : 'primary'),
      button('Отмена', () => modal.close(),'secondary'));
    modal.addEventListener('close',()=>{ modal.remove(); if (dialog === modal) dialog = undefined; },{once:true});
    root.append(modal);
    modal.showModal();
  }
  function thumbnail(photoId: number | undefined, target: HTMLElement) {
    if (photoId === undefined) return;
    function load() {
      if (!alive()) return;
      void actions.api.media.get(photoId!,life.signal).then(blob => {
        if (!alive() || !['image/webp','image/jpeg','image/png'].includes(blob.type)) return;
        const url = URL.createObjectURL(blob);
        urls.add(url);
        const img = el('img');
        img.alt = '';
        img.onerror = () => { URL.revokeObjectURL(url); urls.delete(url); img.remove(); };
        img.src = url;
        target.append(img);
      }).catch(error => { if(alive()) access(error); });
    }
    if (!observer && typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (entry.isIntersecting) {
            observer?.unobserve(entry.target);
            (entry.target as HTMLElement).dispatchEvent(new Event('load-thumb'));
          }
        });
      }, {root:page,rootMargin:'100px'});
    }
    if (observer) { target.addEventListener('load-thumb',load,{once:true}); observer.observe(target); }
    else load();
  }
  function showUnavailable(retry: () => void, missing = false) {
    disposeCard?.(); disposeCard = undefined;
    page.replaceChildren();
    footer.replaceChildren(message);
    const view = statusView(missing ? 'Симпатия недоступна' : 'Не удалось загрузить симпатии',
      missing ? 'Возможно, совпадение уже удалено.' : 'Проверь подключение и попробуй снова.', missing ? 'heart' : 'warning');
    view.append(button(missing ? 'К симпатиям' : 'Повторить', retry,'secondary'));
    page.append(view);
  }
  function loading() {
    page.replaceChildren(el('p','form-loading','Загрузка…'));
  }
  async function list() {
    loading();
    try {
      const matches = validateMatches(await actions.api.matches.list(life.signal));
      if (!alive()) return;
      page.replaceChildren();
      const rows = el('div','match-list');
      matches.forEach(match => {
        const row = button('', () => {
          actions.memory.scrollTop = page.scrollTop;
          actions.navigate(`/matches/${match.id}`);
        },'match-row');
        const avatar = el('span','match-avatar');
        avatar.append(icon('profile'));
        thumbnail(match.photo?.id, avatar);
        const identity = el('span','match-name');
        identity.append(el('strong','',match.name + ', ' + match.age),el('small','',match.city_name));
        row.append(avatar,identity,compatibilityRing(match.compatibility),icon('next'));
        rows.append(row);
      });
      if (matches.length) page.append(rows);
      else {
        const empty = el('div','matches-empty');
        empty.append(icon('heart'),el('h2','','Пока нет взаимных симпатий'),
          el('p','','Когда вы понравитесь друг другу, здесь появится совпадение.'),
          button(paused ? 'Знакомства на паузе' : 'К знакомствам',()=>actions.navigate(paused?'/paused':'/feed'),'secondary'));
        page.append(empty);
      }
      const controls = el('div','matches-controls');
      const postponed = button('Вернуть отложенные анкеты в ленту', () => confirm(
        'Вернуть отложенные анкеты?', 'Анкеты снова будут участвовать в общей выдаче с учётом фильтров.',
        'Вернуть', async () => { await actions.api.reactions.resetPostponed(); if(alive()) actions.navigate('/feed'); }), 'match-setting');
      postponed.prepend(icon('later')); postponed.append(icon('next'));
      const dislikes = button('Сбросить дизлайки', () => confirm('Сбросить дизлайки?',
        'Ранее отклонённые анкеты снова могут появиться в ленте.', 'Сбросить',
        async () => { await actions.api.reactions.resetDislikes(); if(alive()) message.textContent='Дизлайки сброшены.'; }), 'match-setting');
      dislikes.prepend(icon('dislike')); dislikes.append(icon('next'));
      postponed.disabled = dislikes.disabled = paused;
      controls.append(postponed,dislikes);
      page.append(controls);
      if (paused) page.append(el('p','form-note','Управление реакциями доступно после возобновления знакомств.'));
      page.scrollTop = actions.memory.scrollTop;
    } catch (error) { if (alive() && !access(error)) showUnavailable(() => void list()); }
  }
  async function detail(id: number) {
    loading();
    try {
      const candidate = validateMatch(await actions.api.matches.get(id,life.signal),id);
      if (!alive()) return;
      const card = personCard(candidate, actions.api.media.get, actions.accessChanged);
      disposeCard = card.dispose;
      page.replaceChildren(card.root);
      const contact = button('Написать в Telegram', () => void perform(async () => {
        const result = await actions.api.matches.contact(id,life.signal);
        if (alive()) actions.openContact(telegramContactUrl(result));
      },error => {
        if (error instanceof ApiError && error.status === 404) showUnavailable(()=>actions.navigate('/matches'),true);
        else message.textContent = errorText(error);
      }));
      contact.prepend(icon('telegram'));
      const remove = button('Удалить взаимную симпатию', () => confirm(
        'Удалить взаимную симпатию?', 'Совпадение исчезнет у вас обоих. Переписка в Telegram сохранится.',
        'Удалить', async () => {
          try { await actions.api.matches.remove(id); }
          catch(error) { if (!(error instanceof ApiError && error.status === 404)) throw error; }
          if(alive()) actions.navigate('/matches');
        }, true), 'match-remove');
      footer.append(contact,remove);
    } catch(error) {
      if(!alive() || access(error)) return;
      const missing = error instanceof ApiError && error.status === 404;
      showUnavailable(missing ? ()=>actions.navigate('/matches') : ()=>void detail(id),missing);
    }
  }
  if(candidateId === null) void list(); else void detail(candidateId);
  return () => {
    if(candidateId === null && page.querySelector('.matches-controls')) actions.memory.scrollTop=page.scrollTop;
    life.abort(); observer?.disconnect(); disposeCard?.(); urls.forEach(url=>URL.revokeObjectURL(url)); dialog?.remove();
  };
}
