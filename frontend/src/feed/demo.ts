import { ApiError } from '../api/client';
import type { Candidate } from '../types/api';
import type { FeedApi } from './model';
import type { Endpoints } from '../api/endpoints';

// Только dev-предпросмотр: синтетические взрослые анкеты и нейтральные изображения.
const candidates: Candidate[] = [
  { id: 101, name: 'Аня', age: 22, city_id: 1, city_name: 'Пермь', description: 'Люблю небольшие концерты, плёночную фотографию и прогулки по городу.', favorite_tracks: [], photos: [{ id: 1011, position: 1 }, { id: 1012, position: 2 }], compatibility: 87.6 },
  { id: 102, name: 'Миша', age: 23, city_id: 1, city_name: 'Пермь', description: 'Собираю пластинки. Всегда ищу новую музыку и интересные места.', favorite_tracks: [], photos: [{ id: 1021, position: 1 }], compatibility: 73.2 },
  { id: 103, name: 'Лера', age: 21, city_id: 1, city_name: 'Пермь', description: 'Люблю кино, музыку и долгие прогулки.', favorite_tracks: [], photos: [{ id: 1031, position: 1 }], compatibility: 64.7 },
];
const sampleMatches = [
  {...candidates[1],id:201,name:'Саша',photos:[{id:2011,position:1}]},
  {...candidates[2],id:202,name:'Вика',photos:[{id:2021,position:1}]},
];
export function createDemoFeed() {
  let queue = [...candidates];
  let fail = false;
  let matches: Candidate[] = [...sampleMatches];
  let disliked: Candidate[] = [];
  const api: FeedApi = {
    feed: { next: async () => {
      if (fail) { fail = false; throw new ApiError(503, null); }
      return structuredClone(queue[0] ?? null);
    } },
    reactions: { send: async (id, type) => {
      const current = queue[0];
      if (!current || current.id !== id) throw new ApiError(409, null);
      queue.shift();
      if (type === 3) queue.push(current);
      if (type === 2) disliked.push(current);
      const matched = id === 102 && type === 1;
      if (matched && !matches.some(c => c.id === id)) matches.unshift(current);
      return { matched };
    } },
    media: { get: async id => {
      const canvas = document.createElement('canvas');
      canvas.width = 480; canvas.height = 600;
      const ctx = canvas.getContext('2d')!;
      const colors = ['#382c49','#283941','#3e303a'];
      const bg = colors[id % 3];
      const gradient = ctx.createLinearGradient(0,0,480,600);
      gradient.addColorStop(0,bg); gradient.addColorStop(1,'#14151a');
      ctx.fillStyle=gradient;ctx.fillRect(0,0,480,600);
      ctx.fillStyle='#aa99c0';
      ctx.beginPath();ctx.arc(240,218,74,0,Math.PI*2);ctx.fill();
      ctx.beginPath();ctx.ellipse(240,465,164,150,0,0,Math.PI*2);ctx.fill();
      ctx.fillStyle='#fff';ctx.font='20px sans-serif';ctx.textAlign='center';
      ctx.fillText('Демонстрационное фото',240,565);
      return new Promise<Blob>((resolve,reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Canvas')), 'image/png'));
    } },
  };
  return {
    api,
    matchesApi: {
      list: async () => matches.map(c=>({id:c.id,name:c.name,age:c.age,city_id:c.city_id,
        city_name:c.city_name,compatibility:c.compatibility,photo:c.photos[0]??null})),
      get: async id => { const match=matches.find(c=>c.id===id); if(!match) throw new ApiError(404,null); return structuredClone(match); },
      contact: async id => { if(!matches.some(c=>c.id===id)) throw new ApiError(404,null); return {telegram_username:'demo_user'}; },
      remove: async id => { if(!matches.some(c=>c.id===id)) throw new ApiError(404,null); matches=matches.filter(c=>c.id!==id); },
    } satisfies Endpoints['matches'],
    reactionsApi: {
      ...api.reactions,
      resetDislikes: async () => { queue.push(...disliked.filter(c=>!queue.some(q=>q.id===c.id))); disliked=[]; },
      resetPostponed: async () => {},
    } satisfies Endpoints['reactions'],
    resetMatches(mode: 'normal'|'empty'|'long' = 'normal') {
      matches=mode==='empty'?[]:mode==='long'?Array.from({length:24},(_,i)=>({
        ...candidates[i%3], id: 200+i, photos:[{id:2000+i,position:1}],
      })):[...sampleMatches];
    },
    reset(mode: 'normal' | 'empty' | 'error' = 'normal') {
      queue = mode === 'empty' ? [] : [...candidates];
      fail = mode === 'error';
      disliked = [];
    },
  };
}
