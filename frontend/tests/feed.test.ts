import { describe, expect, it, vi } from 'vitest';
import { ApiError, ApiConnectionError } from '../src/api/client';
import { createFeedController, displayedScore, validateCandidate, type FeedState } from '../src/feed/model';
import type { Candidate } from '../src/types/api';

const card: Candidate = {
  id: 71, name: 'Анна', age: 22, city_id: 1, city_name: 'Пермь',
  description: 'Музыка', favorite_tracks: [], photos: [{ id: 8, position: 1 }], compatibility: 87.5,
};
function setup() {
  const next = vi.fn<(signal?: AbortSignal) => Promise<Candidate | null>>().mockResolvedValue(card);
  const send = vi.fn<(id: number, type: 1 | 2 | 3) => Promise<{ matched: boolean }>>().mockResolvedValue({ matched: false });
  const render = vi.fn<(state: FeedState) => void>(), access = vi.fn();
  const controller = createFeedController({ feed: { next }, reactions: { send } }, render, access);
  return { next, send, render, access, controller };
}

describe('Карточка R1', () => {
  it('округляет только отображаемый процент', () => {
    expect(displayedScore(87.5)).toBe(88);
    expect(validateCandidate(card)?.compatibility).toBe(87.5);
  });
  it('сортирует фотографии, не раскрывает дополнительные поля', () => {
    const value = validateCandidate({ ...card, photos: [{ id: 9, position: 2 }, ...card.photos],
      telegram_username: 'private', favorite_tracks: [{ arbitrary: true }] } as Candidate);
    expect(value?.photos.map(p => p.id)).toEqual([8, 9]);
    expect(value).not.toHaveProperty('telegram_username');
    expect(value?.favorite_tracks).toEqual([]);
  });
  it.each([{ age: 17 }, { compatibility: -1 }, { compatibility: 101 }, { id: 0 }, { photos: [] },
    { photos: [{ id: 8, position: 2 }] }, { photos: [{ id: 8, position: 1 }, { id: 8, position: 2 }] }])('отклоняет повреждённую карточку %j', patch => {
    expect(() => validateCandidate({ ...card, ...patch })).toThrow();
  });
  it('отличает null от отсутствующего ответа', () => {
    expect(validateCandidate(null)).toBeNull();
    expect(() => validateCandidate(undefined as unknown as Candidate)).toThrow();
  });
});

describe('Серверная лента', () => {
  it('после реакции запрашивает следующую карточку', async () => {
    const { controller, next, send, render } = setup();
    await controller.load();
    next.mockResolvedValueOnce(null);
    await controller.react(2);
    expect(send).toHaveBeenCalledExactlyOnceWith(71, 2);
    expect(next).toHaveBeenCalledTimes(2);
    expect(render).toHaveBeenLastCalledWith({ kind: 'empty' });
  });
  it('не отправляет повторный клик пока реакция выполняется', async () => {
    const { controller, send } = setup();
    await controller.load();
    let finish!: (value: { matched: boolean }) => void;
    send.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const first = controller.react(3);
    await controller.react(1);
    expect(send).toHaveBeenCalledExactlyOnceWith(71, 3);
    finish({ matched: false });
    await first;
  });
  it('при совпадении показывает подтверждённое сервером состояние', async () => {
    const { controller, send, next, render } = setup();
    await controller.load();
    send.mockResolvedValueOnce({ matched: true });
    await controller.react(1);
    expect(render).toHaveBeenLastCalledWith({ kind: 'matched', name: card.name });
    expect(next).toHaveBeenCalledTimes(1);
  });
  it('при 409 перечитывает выдачу, не повторяет POST', async () => {
    const { controller, send, next, render } = setup();
    await controller.load();
    send.mockRejectedValueOnce(new ApiError(409, null));
    next.mockResolvedValueOnce(null);
    await controller.react(1);
    expect(send).toHaveBeenCalledTimes(1);
    expect(render).toHaveBeenLastCalledWith({ kind: 'empty' });
  });
  it('не повторяет неоднозначный POST после обрыва сети', async () => {
    const { controller, send, next, render } = setup();
    await controller.load();
    send.mockRejectedValueOnce(new ApiConnectionError());
    await controller.react(1);
    await controller.react(1);
    expect(send).toHaveBeenCalledTimes(1);
    expect(next).toHaveBeenCalledTimes(1);
    expect(render).toHaveBeenLastCalledWith(expect.objectContaining({ kind: 'error', uncertain: true }));
    await controller.load();
    expect(next).toHaveBeenCalledTimes(2);
  });
  it('503 не является пустой лентой', async () => {
    const { controller, next, render } = setup();
    next.mockRejectedValueOnce(new ApiError(503, null));
    await controller.load();
    expect(render).toHaveBeenLastCalledWith(expect.objectContaining({ kind: 'error', uncertain: false }));
  });
  it.each([401, 403] as const)('обрабатывает смену прав (%i)', async status => {
    const { controller, next, access } = setup();
    next.mockRejectedValueOnce(new ApiError(status, null));
    await controller.load();
    expect(access).toHaveBeenCalledExactlyOnceWith(status);
  });
  it('отменяет старую загрузку и не показывает запоздалый результат', async () => {
    const { controller, next, render } = setup();
    let resolve!: (value: Candidate) => void;
    next.mockImplementationOnce(() => new Promise(r => { resolve = r; }));
    const first = controller.load();
    const signal = next.mock.calls[0][0]!;
    next.mockResolvedValueOnce(null);
    await controller.load(); resolve(card); await first;
    expect(signal.aborted).toBe(true);
    expect(render).toHaveBeenLastCalledWith({ kind: 'empty' });
  });
  it('исключает обновление после ухода со вкладки', async () => {
    const { controller, send, next, render } = setup();
    await controller.load();
    let finish!: (value: { matched: boolean }) => void;
    send.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const pending = controller.react(1);
    controller.dispose(); render.mockClear();
    finish({ matched: true }); await pending;
    expect(render).not.toHaveBeenCalled();
    expect(next).toHaveBeenCalledTimes(1);
  });
});

it('не показывает немедленно ту же отложенную анкету, но позволяет явно продолжить',async()=>{
  const {controller,render,send}=setup();
  await controller.load();
  await controller.react(3);
  expect(render).toHaveBeenLastCalledWith({kind:'deferred'});
  await controller.react(3);
  expect(send).toHaveBeenCalledTimes(1);
  await controller.load();
  expect(render).toHaveBeenLastCalledWith(expect.objectContaining({kind:'card'}));
});
it('не блокирует следующую отличающуюся анкету после откладывания',async()=>{
  const {controller,next,render}=setup();
  await controller.load();
  next.mockResolvedValueOnce({...card,id:72});
  await controller.react(3);
  expect(render).toHaveBeenLastCalledWith(expect.objectContaining({kind:'card',candidate:expect.objectContaining({id:72})}));
});

it('расширяет поиск на время просмотра и передаёт режим при реакции', async () => {
  const { controller, next, send, render } = setup();
  next.mockResolvedValueOnce(null).mockResolvedValueOnce({...card, distance_km: 42});
  await controller.load();
  await controller.switchArea();
  expect(next).toHaveBeenLastCalledWith(expect.any(AbortSignal), true);
  expect(render).toHaveBeenLastCalledWith(expect.objectContaining({
    candidate: expect.objectContaining({ distance_km: 42 }),
  }));
  await controller.react(2);
  expect(send).toHaveBeenCalledWith(card.id, 2, true);
  await controller.switchArea();
  expect(next).toHaveBeenLastCalledWith(expect.any(AbortSignal), false);
});

it('предлагает расширить поиск после круга отложенных анкет', async () => {
  const { controller, next, render } = setup();
  await controller.load();
  next.mockResolvedValueOnce({...card, id: 72});
  await controller.react(3);
  await controller.react(3);
  expect(render).toHaveBeenLastCalledWith({kind: 'deferred'});
});
