import { describe, expect, it, vi } from 'vitest';
import { createApiClient } from '../src/api/client';
import { createEndpoints } from '../src/api/endpoints';
import { deleteAndVerify, readExistingSession, startSession } from '../src/auth/session';
import { resolveRoute } from '../src/router';
import { createFeedController, type FeedState } from '../src/feed/model';

const init = 'synthetic-stage-10';
const json = (body: unknown, status = 200) => Response.json(body, { status });
const empty = () => new Response(null, { status: 204 });
const candidate = {id: 20, name: 'Тест', age: 24, city_id: 1, city_name: 'Пермь',
 description: '', compatibility: 80, photos: [{id: 40, position: 1}], favorite_tracks: []};

function setup() {
  const fetcher = vi.fn<typeof fetch>();
  const api = createEndpoints(createApiClient(() => init, fetcher));
  const trace = () => fetcher.mock.calls.map(([url, opts]) => opts?.method+' '+url);
  return {api, fetcher, trace};
}

describe('Сквозная интеграция REST R1 (синтетический сервер)', () => {
  it('переходит от регистрации к ленте, затем мэтчу с контактом и паузе', async () => {
    const {api, fetcher, trace} = setup();
    fetcher.mockResolvedValueOnce(json({id: 9, status: 0})).mockResolvedValueOnce(json({status:0,next_step:'music'}));
    const session = await startSession(init, api);
    expect(session.kind).toBe('ready');
    if (session.kind !== 'ready') throw new Error('Session');
    expect(resolveRoute(session.session,'/feed')).toBe('/welcome');
    fetcher.mockResolvedValueOnce(json({artist_counts:{'1':1},total_tracks:null,revision:1}));
    await api.music.select([1]);
    fetcher.mockResolvedValueOnce(json({id:9}));
    await api.profile.update({name:'Тест',birth_date:'2000-01-01',gender:1,city_id:1});
    fetcher.mockResolvedValueOnce(json({id:30,position:1},201));
    await api.media.upload(new File(['test'],'test.png',{type:'image/png'}));
    fetcher.mockResolvedValueOnce(json({preferred_gender:0,min_age:18,max_age:30,preferred_city_id:1}));
    await api.filters.save({preferred_gender:0,min_age:18,max_age:30,preferred_city_id:1});
    fetcher.mockResolvedValueOnce(json({status:1,next_step:'feed'}));
    await api.registration.complete();
    fetcher.mockResolvedValueOnce(json({status:1,next_step:'feed'}));
    const published = await readExistingSession(9,api);
    expect(published.kind).toBe('ready');
    fetcher.mockResolvedValueOnce(json(candidate));
    let state: FeedState = {kind:'loading'};
    const feed = createFeedController(api,next=>{state=next;},()=>{throw new Error('Access');});
    await feed.load();
    expect(state).toMatchObject({kind:'card',candidate});
    fetcher.mockResolvedValueOnce(json({matched:true}));
    await feed.react(1);
    expect(state).toMatchObject({kind:'matched'});
    fetcher.mockResolvedValueOnce(json([{...candidate,photo:candidate.photos[0]}]));
    expect(await api.matches.list()).toHaveLength(1);
    fetcher.mockResolvedValueOnce(json({telegram_username:'synthetic_contact'}));
    expect(await api.matches.contact(20)).toEqual({telegram_username:'synthetic_contact'});
    fetcher.mockResolvedValueOnce(json({status:2,next_step:'paused'}));
    await api.profile.setStatus(2);
    fetcher.mockResolvedValueOnce(json({status:2,next_step:'paused'}));
    const paused = await readExistingSession(9,api);
    if(paused.kind!=='ready')throw new Error('Pause');
    expect(resolveRoute(paused.session,'/feed')).toBe('/paused');
    expect(resolveRoute(paused.session,'/matches/20')).toBe('/matches/20');
    fetcher.mockResolvedValueOnce(empty());
    await deleteAndVerify(api);
    expect(trace().filter(x=>x==='POST /api/v1/auth')).toHaveLength(1);
    expect(trace().at(-1)).toBe('DELETE /api/v1/profile');
    for (const [url,opts] of fetcher.mock.calls) {
      expect(String(url)).not.toContain(init);
      expect(new Headers(opts?.headers).get('Authorization')).toBe('tma '+init);
    }
    feed.dispose();
  });
  it('подтверждает потерянный ответ удаления через GET 404, без повторного DELETE', async () => {
    const {api,fetcher,trace}=setup();
    fetcher.mockRejectedValueOnce(new TypeError('lost response')).mockResolvedValueOnce(json({detail:'User not found'},404));
    await deleteAndVerify(api);
    expect(trace()).toEqual(['DELETE /api/v1/profile','GET /api/v1/registration']);
  });
  it('не считает профиль удалённым, если проверка недоступна', async () => {
    const {api,fetcher,trace}=setup();
    fetcher.mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(json({},503));
    await expect(deleteAndVerify(api)).rejects.toThrow();
    expect(trace()).toEqual(['DELETE /api/v1/profile','GET /api/v1/registration']);
  });
  it.each([[404,'deleted'],[401,'unauthorized'],[403,'username-required'],[503,'unavailable']] as const)
    ('восстанавливает доступ только GET: %i',async(status,kind)=>{
      const {api,fetcher,trace}=setup();
      fetcher.mockResolvedValueOnce(json(status===404?{detail:'User not found'}:{},status));
      expect(await readExistingSession(9,api)).toEqual({kind});
      expect(trace()).toEqual(['GET /api/v1/registration']);
    });
  it('не принимает ошибку маршрутизации 404 за удаление профиля',async()=>{
    const {api,fetcher}=setup();
    fetcher.mockResolvedValueOnce(json({detail:'Not Found'},404));
    expect(await readExistingSession(9,api)).toEqual({kind:'unexpected'});
  });
  it('после ограничения доступа получает блокировку без повторной авторизации',async()=>{
    const {api,fetcher,trace}=setup();
    fetcher.mockResolvedValueOnce(json({status:3,next_step:'blocked'}));
    const state=await readExistingSession(9,api);
    if(state.kind!=='ready')throw new Error('Blocked');
    expect(resolveRoute(state.session,'/profile/edit')).toBe('/blocked');
    expect(trace()).toEqual(['GET /api/v1/registration']);
  });
});
