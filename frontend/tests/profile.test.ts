import { describe, expect, it } from 'vitest';
import { filterSummary,planPhotos,profilePatch } from '../src/profile/model';
import type { OwnProfile } from '../src/types/api';
const profile: OwnProfile={id:1,status:1,name:'Аня',age:22,birth_date:'2004-01-01',telegram_username:'demo',gender:2,city_id:1,city_name:'Пермь',description:'Музыка',favorite_tracks:[],photos:[{id:1,position:1}]};
function simulate(old:number[],desired:number[]){
 const live=new Set(old);
 for(const op of planPhotos(old,desired)){
   if(op.kind==='remove')live.delete(op.id);else live.add(op.key);
   expect(live.size).toBeGreaterThanOrEqual(1);expect(live.size).toBeLessThanOrEqual(6);
 }
 expect([...live].sort()).toEqual([...desired].sort());
}
describe('Редактирование опубликованного профиля',()=>{
 it('отправляет только изменённые разрешённые поля',()=>{
   expect(profilePatch(profile,{name:'Аня',gender:2,city_id:1,birth_date:'2000-01-01',description:'Музыка'})).toEqual({});
   expect(profilePatch(profile,{name:'Анна',description:''})).toEqual({name:'Анна',description:''});
 });
 it('заменяет единственное фото без удаления последнего',()=>{
   expect(planPhotos([1],[-1])).toEqual([{kind:'upload',key:-1},{kind:'remove',id:1}]);simulate([1],[-1]);
 });
 it('заменяет все шесть сохраняя лимиты',()=>simulate([1,2,3,4,5,6],[-1,-2,-3,-4,-5,-6]));
 it('сохраняет существующие фото и допускает перестановку',()=>{
   expect(planPhotos([1,2],[2,1])).toEqual([]);simulate([1,2,3],[3,-1,1]);
 });
 it('не разрешает пустой список и подмену ID',()=>{
   expect(()=>planPhotos([1],[])).toThrow();expect(()=>planPhotos([1],[99])).toThrow();
   expect(()=>planPhotos([1],[-1,-1])).toThrow();
 });
 it('сводка фильтров без выдуманного названия города',()=>{
   expect(filterSummary({preferred_gender:0,min_age:18,max_age:30,preferred_city_id:1},profile)).toBe('Все · 18–30 лет · Пермь');
   expect(filterSummary({preferred_gender:1,min_age:20,max_age:25,preferred_city_id:3},profile)).toBe('Парни · 20–25 лет · Другой город');
 });
});
