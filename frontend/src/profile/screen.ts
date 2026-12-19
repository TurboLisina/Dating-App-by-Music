import { favoriteGrid } from '../ui/favorites';
import { ApiError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import type { Route } from '../router';
import type { ThemeController } from '../utils/theme';
import { button, el, header, icon, statusView, themePicker } from '../ui/components';
import { photoGallery } from '../ui/gallery';
import { filterSummary } from './model';

export interface ProfileActions {
  api: Pick<Endpoints,'profile'|'media'|'filters'>;
  navigate: (route: Route) => void;
  setStatus: (status: 1|2) => Promise<void>;
  remove: () => Promise<void>;
  accessChanged: (status: 401|403) => void;
  theme: ThemeController;
  setHistoryGuard?: (guard: () => boolean) => void;
}

export function mountProfile(root: HTMLElement,page:HTMLElement,actions:ProfileActions) {
  let alive=true, busy=false;
  actions.setHistoryGuard?.(()=>!busy);
  const lifetime=new AbortController();
  window.addEventListener('beforeunload',event=>{if(busy){event.preventDefault();event.returnValue='';}},{signal:lifetime.signal});
  let disposeGallery:(()=>void)|undefined;
  const title=header('Профиль');title.classList.add('preview-heading','own-heading');
  const edit=button('',()=>actions.navigate('/profile/edit'),'profile-edit');edit.setAttribute('aria-label','Редактировать анкету');edit.append(icon('edit'));edit.disabled=true;
  title.append(edit);root.prepend(title);
  const message=el('p','form-message');message.setAttribute('role','status');
  page.classList.add('own-page');
  function report(error:unknown){
    if(!alive)return;
    if(error instanceof ApiError&&(error.status===401||error.status===403)){actions.accessChanged(error.status);return;}
    message.textContent=error instanceof ApiError&&error.status===409?'Анкета не готова к возобновлению. Проверь её поля и фотографии.':'Не удалось подтвердить действие. Проверь соединение и актуальное состояние анкеты.';
    message.scrollIntoView({block:'nearest'});
  }
  async function perform(task:()=>Promise<void>){
    if(!alive||busy)return;
    busy=true;message.textContent='';
    const controls=Array.from(root.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));controls.forEach(b=>b.disabled=true);
    root.setAttribute('aria-busy','true');
    try{await task();}catch(error){report(error);}
    finally{busy=false;if(alive){root.setAttribute('aria-busy','false');controls.forEach(b=>{if(b.isConnected)b.disabled=false;});}}
  }
  function confirmDelete(){
    if(busy||!alive)return;
    const dialog=el('dialog','edit-dialog');dialog.append(el('h2','','Удалить профиль?'),
      el('p','','Анкета, фотографии, музыкальная библиотека, лайки и совпадения будут удалены. Переписки в Telegram сохранятся. Восстановить профиль нельзя.'),
      button('Удалить профиль',()=>{dialog.close();void perform(actions.remove);},'danger'),button('Отмена',()=>dialog.close(),'secondary'));
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});root.append(dialog);dialog.showModal();
  }
  async function load(){
    disposeGallery?.();edit.disabled=true;
    page.replaceChildren(el('p','form-loading','Загрузка…'));
    try{
      const [profile,filters]=await Promise.all([actions.api.profile.get(),actions.api.filters.get()]);
      if(!alive)return;
      if(profile.status!==1&&profile.status!==2)throw new ApiError(403,null);
      const gallery=photoGallery([...profile.photos].sort((a,b)=>a.position-b.position),actions.api.media.get,actions.accessChanged);
      disposeGallery=gallery.dispose;
      const card=el('article','profile-preview');const info=el('div','preview-info');
      info.append(el('h2','',[profile.name,profile.age].filter(v=>v!==null).join(', ')),el('p','',profile.city_name??''));
      if(profile.description.trim())info.append(el('p','about-text',profile.description));
      card.append(gallery.root,info,favoriteGrid(profile.favorite_tracks));
      const settings=el('div','own-settings');
      const filter=button('',()=>actions.navigate('/profile/filters'),'own-setting');
      const labels=el('span','own-setting-label');labels.append(el('strong','','Кого я ищу'),el('small','',filterSummary(filters,profile)));
      filter.append(icon('search'),labels,icon('next'));
      const pause=button('',()=>void perform(()=>actions.setStatus(profile.status===1?2:1)),'own-setting');
      pause.setAttribute('role','switch');pause.setAttribute('aria-checked',String(profile.status===2));
      pause.setAttribute('aria-label','Приостановить знакомства');
      const pauseText=el('span','own-setting-label');
      pauseText.append(el('strong','','Приостановить знакомства'),el('small','',profile.status===2?'Анкета скрыта из ленты':'Анкета показывается в ленте'));
      pause.append(icon('pause'),pauseText,el('span','own-switch'));
      settings.append(filter,pause);
      const remove=button('Удалить профиль',confirmDelete,'own-delete');
      page.replaceChildren(card,settings,themePicker(actions.theme),remove,message);
      edit.disabled=false;
    } catch(error){
      if(!alive)return;
      if(error instanceof ApiError&&(error.status===401||error.status===403)){report(error);return;}
      const status=statusView('Не удалось загрузить профиль','Попробуй ещё раз.','warning');
      status.append(button('Обновить',()=>void load(),'secondary'));page.replaceChildren(status);
    }
  }
  void load();
  return()=>{alive=false;lifetime.abort();disposeGallery?.();};
}
