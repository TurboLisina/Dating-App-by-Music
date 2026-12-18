import { describe, expect, it } from 'vitest';
import { validateMatches, validateMatch, telegramContactUrl } from '../src/matches/model';
import type { Candidate, MatchSummary } from '../src/types/api';
const row: MatchSummary = {id:12,name:'Аня',age:22,city_id:1,city_name:'Пермь',photo:{id:5,position:1},compatibility:91.3};
const card: Candidate = {...row,description:'Музыка',photos:[{id:5,position:1}],favorite_tracks:[]};
describe('Взаимные симпатии',()=>{
  it('сохраняет порядок выдачи сервера и не раскрывает дополнительные поля',()=>{
    const result=validateMatches([{...row,telegram_username:'private'} as MatchSummary,{...row,id:3,photo:null}]);
    expect(result.map(r=>r.id)).toEqual([12,3]);
    expect(result[0]).not.toHaveProperty('telegram_username');
    expect(result[1].photo).toBeNull();
    expect(validateMatches([])).toEqual([]);
  });
  it.each([{id:0},{age:17},{compatibility:101},{photo:{id:0,position:1}}])('проверяет ответ %j',patch=>{
    expect(()=>validateMatches([{...row,...patch}])).toThrow();
  });
  it('не принимает повторный ID и неправильный формат',()=>{
    expect(()=>validateMatches([row,row])).toThrow();
    expect(()=>validateMatches(null as unknown as MatchSummary[])).toThrow();
  });
  it('проверяет ID открытой анкеты и сортирует фото',()=>{
    expect(()=>validateMatch(card,13)).toThrow();
    const result=validateMatch({...card,photos:[{id:6,position:2},...card.photos]},12);
    expect(result.photos.map(p=>p.id)).toEqual([5,6]);
    expect(validateMatch({...card,photos:[]},12).photos).toEqual([]);
    expect(()=>validateMatch({...card,photos:[{id:6,position:2}]},12)).toThrow();
  });
  it('формирует только безопасный Telegram URL',()=>{
    expect(telegramContactUrl({telegram_username:'demo_User1'})).toBe('https://t.me/demo_User1');
  });
  it.each(['','@user','https://test.com','a/b','a?x=1','a#b','a%2fb',' a','a'.repeat(33)])('отклоняет контакт %s',telegram_username=>{
    expect(()=>telegramContactUrl({telegram_username})).toThrow();
  });
});
