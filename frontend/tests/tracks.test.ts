import { expect, test } from 'vitest';
import { readTracks } from '../src/tracks';

test('Оставляем только данные трека и разрешённые идентификаторы обложек', () => {
  const song = { id: 'f3333333-1111-2222-3333-444444444444', title: 'Песня', artist_name: 'Тест' };
  expect(readTracks([null, {}, {...song, release_id: '../test', extra: 1}, song]))
    .toEqual([{...song, release_id: null}]);
  expect(readTracks([{...song, release_id: song.id}])[0].release_id).toBe(song.id);
});
