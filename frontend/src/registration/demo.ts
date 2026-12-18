import { ApiError } from '../api/client';
import type { Filters, MusicProfile, NamedItem, OwnProfile, Photo, SavedFilters } from '../types/api';
import type { RegistrationApi } from './screens';
import type { Endpoints } from '../api/endpoints';
import { ageAt } from './model';

// Только для dev-предпросмотра, без сети и без записи в хранилище.
export const demoArtists: NamedItem[] = [
  'CUPSIZE', 'LIDA', 'CMH', 'Пошлая Молли', 'DK', 'GSPD',
  'дора', 'кис-кис', 'алёна швец.', 'Платина', 'OG Buda', 'MAYOT',
].map((name, i) => ({ id: i + 1, name }));

const cities = ['Пермь', 'Москва', 'Санкт-Петербург', 'Екатеринбург', 'Казань', 'Новосибирск']
  .map((name, i) => ({ id: i + 1, name }));

export function createDemoRegistration() {
  let profile: OwnProfile = {
    id: 1, status: 0, telegram_username: 'demo_user', name: null,
    birth_date: null, age: null, gender: null, city_id: null, city_name: null,
    description: '', favorite_tracks: [], photos: [],
  };
  let music: MusicProfile | null = null;
  let filters: SavedFilters = { preferred_gender: null, min_age: null, max_age: null, preferred_city_id: null };
  let photos = new Map<number, Blob>();
  let nextPhoto = 1;
  function find(items: NamedItem[], q: string) {
    const normalize = (s: string) => s.trim().toLowerCase().replaceAll('ё', 'е');
    return items.filter(item => normalize(item.name).startsWith(normalize(q))).slice(0, 20);
  }
  function select(ids: number[]) {
    const artist_counts = Object.fromEntries(ids.map(id => [String(id), 1]));
    music = {
      artists: ids.map(id => ({ ...demoArtists.find(artist => artist.id === id)!, count: 1 })),
      artist_counts, total_tracks: null, revision: (music?.revision ?? 0) + 1,
    };
    return { artist_counts, total_tracks: null, revision: music.revision } as const;
  }
  function arrange(ids: number[]) {
    profile.photos = ids.map((id, i) => ({ id, position: i + 1 }));
  }
  const api: RegistrationApi & {profile: Endpoints['profile']} = {
    music: {
      get: async () => structuredClone(music),
      search: async q => find(demoArtists, q),
      select: async ids => select(ids),
    },
    profile: {
      get: async () => structuredClone(profile),
      setStatus: async status => {
        profile.status=status;
        return status===1?{status:1,next_step:'feed'}:{status:2,next_step:'paused'};
      },
      remove: async () => {
        profile={id:1,status:0,telegram_username:'demo_user',name:null,birth_date:null,age:null,gender:null,city_id:null,city_name:null,description:'',favorite_tracks:[],photos:[]};
        music=null; filters={preferred_gender:null,min_age:null,max_age:null,preferred_city_id:null};photos.clear();nextPhoto=1;
      },
      update: async patch => {
        Object.assign(profile, patch);
        profile.age = profile.birth_date ? ageAt(profile.birth_date) : null;
        profile.city_name = cities.find(city => city.id === profile.city_id)?.name ?? null;
        return { id: profile.id };
      },
    },
    media: {
      upload: async file => {
        if (profile.photos.length >= 6) throw new ApiError(409, null);
        const photo: Photo = { id: nextPhoto++, position: profile.photos.length + 1 };
        photos.set(photo.id, file);
        profile.photos.push(photo);
        return photo;
      },
      get: async id => {
        const image = photos.get(id);
        if (!image) throw new ApiError(404, null);
        return image;
      },
      remove: async id => {
        if(profile.status!==0&&profile.photos.length===1)throw new ApiError(409,null);
        photos.delete(id);
        arrange(profile.photos.filter(p => p.id !== id).map(p => p.id));
      },
      order: async ids => arrange(ids),
    },
    cities: { search: async q => find(cities, q) },
    filters: {
      get: async () => structuredClone(filters),
      save: async (data: Filters) => { filters = { ...data }; return data; },
    },
    registration: {
      get: async () => ({status: profile.status, next_step: profile.status===1?'feed':profile.status===2?'paused':!music?'music':
        !profile.name || !profile.birth_date || !profile.gender || !profile.city_id?'personal':
        !profile.photos.length?'photos':Object.values(filters).some(v=>v===null)?'filters':'preview'}),
      complete: async () => {
        if (!music || !profile.name || !profile.birth_date || !profile.gender || !profile.city_id ||
            !profile.photos.length || Object.values(filters).some(v => v === null)) {
          throw new ApiError(409, null);
        }
        profile.status = 1;
        return { status: 1, next_step: 'feed' };
      },
    },
  };
  function sample() {
    // Только синтетическая взрослая анкета для прямого перехода к демонстрации.
    if (!music) select([1, 2, 4, 7, 9]);
    if (!profile.name) {
      const year = new Date().getFullYear() - 22;
      Object.assign(profile, {
        name: 'Аня', birth_date: year + '-01-01', age: 22,
        gender: 2, city_id: 1, city_name: 'Пермь', description: 'Люблю концерты и долгие прогулки.',
      });
    }
    if (!profile.photos.length) {
      // Нейтральная графическая заглушка, не фотография реального человека.
      const canvas = document.createElement('canvas');
      canvas.width = 480; canvas.height = 600;
      const ctx = canvas.getContext('2d')!;
      ctx.fillStyle = '#24202f'; ctx.fillRect(0, 0, 480, 600);
      ctx.fillStyle = '#a27ade'; ctx.beginPath(); ctx.arc(240, 216, 76, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.ellipse(240, 455, 166, 150, 0, 0, Math.PI * 2); ctx.fill();
      const id = nextPhoto++;
      const png = canvas.toDataURL('image/png').split(',')[1];
      photos.set(id, new Blob([Uint8Array.from(atob(png), c => c.charCodeAt(0))], { type: 'image/png' }));
      profile.photos = [{ id, position: 1 }];
    }
    if (filters.preferred_city_id === null) filters = { preferred_city_id: 1, preferred_gender: 0, min_age: 18, max_age: 30 };
  }
  return { api, sample };
}
