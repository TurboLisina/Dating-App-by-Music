import { expect, it, vi } from 'vitest';
import { checkImport, playlistLink, importError } from '../src/registration/yandex';
import { ApiError, createApiClient } from '../src/api/client';
import { createEndpoints } from '../src/api/endpoints';
const url='https://music.yandex.ru/playlists/abc-12';
const id='a'.repeat(64);
const preview={preview_id:id,saved:false,unique_tracks:2,duplicate_tracks:1,collaborations:1,
  total_tracks:3,known_tracks:2,unknown_tracks:1,artist_counts:{'1':2}};
it('принимает обе формы ссылки и убирает параметры',()=>{
  expect(playlistLink(url+'/?utm_source=test#foo')).toBe(url);
  const old='https://music.yandex.kz/users/user.name/playlists/3';
  expect(playlistLink(old)).toBe(old);
});
it.each(['http://music.yandex.ru/playlists/a','https://music.yandex.ru.example.org/playlists/a',
  'https://user@music.yandex.ru/playlists/a','https://music.yandex.ru/playlists/..',
  'https://music.yandex.ru/album/1'])('отклоняет %s',link=>expect(playlistLink(link)).toBeNull());
it('сохраняет только после подтверждения того же результата',async()=>{
  const fetcher=vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(Response.json({...preview,saved:true,revision:2}));
  const api=createEndpoints(createApiClient(()=>'synthetic',fetcher));
  const result=checkImport(await api.music.yandex(url));
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][0]).toBe('/api/v1/music/import/yandex');
  expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toEqual({url});
  expect(checkImport(await api.music.yandex(url,result.preview_id),id).revision).toBe(2);
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toEqual({url,confirm:true,preview_id:id});
});
it('отклоняет неверную статистику и подмену предпросмотра',()=>{
  expect(()=>checkImport({...preview,known_tracks:5})).toThrow();
  expect(()=>checkImport({...preview,saved:true,revision:1},'b'.repeat(64))).toThrow();
  expect(importError(new ApiError(409,null))).toContain('изменился');
});
