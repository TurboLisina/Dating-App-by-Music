import { describe, expect, it, vi } from 'vitest';
import { createRouter, resolveRoute, type Navigation } from '../src/router';
import { createStore } from '../src/store';
import type { RegistrationStep, UserStatus } from '../src/types/api';

function session(status: UserStatus, next_step: RegistrationStep) {
  return { userId: 42, status, next_step };
}

function setup(initialPath = '/', allowHistory = () => true) {
  const store = createStore();
  let path = initialPath;
  let onPopState = () => {};

  const navigation: Navigation = {
    getPath: () => path,
    push: vi.fn(next => { path = next; }),
    replace: vi.fn(next => { path = next; }),
    listen(callback) {
      onPopState = callback;
      return () => { onPopState = () => {}; };
    },
  };

  const render = vi.fn();
  const router = createRouter(store, render, navigation, allowHistory);

  return {
    store,
    router,
    render,
    navigation,
    pop(next: string) {
      path = next;
      onPopState();
    },
  };
}

describe('Выбор маршрута', () => {
  it.each([
    [0, 'username', '/registration/username'],
    [0, 'music', '/welcome'],
    [0, 'personal', '/registration/personal'],
    [0, 'photos', '/registration/photos'],
    [0, 'filters', '/registration/filters'],
    [0, 'preview', '/registration/preview'],
    [1, 'feed', '/feed'],
    [2, 'paused', '/paused'],
    [3, 'blocked', '/blocked'],
  ] as const)('направляет %i / %s на %s', (status, step, expected) => {
    expect(resolveRoute(session(status, step), '/')).toBe(expected);
  });

  it.each([
    [0, 'username', '/registration/music', '/registration/username'],
    [0, 'music', '/registration/personal', '/welcome'],
    [0, 'music', '/registration/music', '/registration/music'],
    [0, 'photos', '/registration/music', '/registration/music'],
    [0, 'personal', '/feed', '/registration/personal'],
    [0, 'photos', '/registration/preview', '/registration/photos'],
    [1, 'feed', '/matches', '/matches'],
    [1, 'feed', '/profile', '/profile'],
    [1, 'feed', '/registration/music', '/feed'],
    [2, 'paused', '/feed', '/paused'],
    [2, 'paused', '/matches', '/matches'],
    [2, 'paused', '/profile', '/profile'],
    [3, 'blocked', '/profile', '/blocked'],
  ] as const)('ограничивает %i / %s: %s', (status, step, path, expected) => {
    expect(resolveRoute(session(status, step), path)).toBe(expected);
  });
});

describe('Маршрутизатор', () => {
  it('не показывает защищённый экран до авторизации', () => {
    const { store, router, render, navigation } = setup('/matches');

    router.navigate('/profile');

    expect(render).toHaveBeenLastCalledWith({ kind: 'loading' }, null);
    expect(navigation.getPath()).toBe('/matches');
    expect(navigation.push).not.toHaveBeenCalled();

    const state = { kind: 'ready', session: session(1, 'feed') } as const;
    store.set(state);

    expect(render).toHaveBeenLastCalledWith(state, '/matches');
  });

  it('переходит между вкладками без дублирования истории', () => {
    const { store, router, navigation } = setup();

    store.set({ kind: 'ready', session: session(1, 'feed') });
    router.navigate('/matches');
    router.navigate('/matches');

    expect(navigation.getPath()).toBe('/matches');
    expect(navigation.push).toHaveBeenCalledExactlyOnceWith('/matches');
  });

  it('проверяет доступ при возврате браузером и блокировке', () => {
    const { store, pop, navigation, render } = setup();

    store.set({ kind: 'ready', session: session(1, 'feed') });
    pop('/profile');
    expect(navigation.getPath()).toBe('/profile');

    const blocked = { kind: 'ready', session: session(3, 'blocked') } as const;
    store.set(blocked);
    pop('/matches');

    expect(navigation.getPath()).toBe('/blocked');
    expect(render).toHaveBeenLastCalledWith(blocked, '/blocked');
  });

  it('переходит на следующий шаг после обновления состояния', () => {
    const { store, router, navigation } = setup('/registration/music');

    store.set({ kind: 'ready', session: session(0, 'music') });
    store.set({ kind: 'ready', session: session(0, 'personal') });
    router.goToCurrentStep();

    expect(navigation.getPath()).toBe('/registration/personal');
    expect(navigation.replace).toHaveBeenCalledWith('/registration/personal');
  });

  it('скрывает защищённый экран при ошибке сессии', () => {
    const { store, render, pop } = setup();

    store.set({ kind: 'ready', session: session(1, 'feed') });
    store.set({ kind: 'unauthorized' });
    pop('/profile');

    expect(render).toHaveBeenLastCalledWith({ kind: 'unauthorized' }, null);
  });

  it('отключает подписки после dispose', () => {
    const { store, router, render, pop } = setup();

    router.dispose();
    render.mockClear();

    store.set({ kind: 'ready', session: session(1, 'feed') });
    pop('/profile');

    expect(render).not.toHaveBeenCalled();
  });
});

describe('Редактирование заполненного черновика', () => {
  it('допускает прямые разделы только при готовности к предпросмотру', () => {
    expect(resolveRoute(session(0, 'preview'), '/registration/review/music')).toBe('/registration/review/music');
    expect(resolveRoute(session(0, 'photos'), '/registration/review/music')).toBe('/registration/photos');
    expect(resolveRoute(session(1, 'feed'), '/registration/review/music')).toBe('/feed');
    expect(resolveRoute(session(3, 'blocked'), '/registration/review/music')).toBe('/blocked');
  });
  it('обновляет серверное состояние и маршрут одним рендером', () => {
    const { store, router, render } = setup('/registration/review/music');
    store.set({ kind: 'ready', session: session(0, 'preview') });
    render.mockClear();
    router.transition(session(0, 'preview'), '/registration/preview');
    expect(render).toHaveBeenCalledTimes(1);
    expect(render).toHaveBeenLastCalledWith({ kind: 'ready', session: session(0, 'preview') }, '/registration/preview');
  });
});

it('разрешает детали симпатии только активным и приостановленным',()=>{
  expect(resolveRoute(session(1,'feed'),'/matches/12')).toBe('/matches/12');
  expect(resolveRoute(session(2,'paused'),'/matches/12')).toBe('/matches/12');
  expect(resolveRoute(session(0,'preview'),'/matches/12')).toBe('/registration/preview');
  expect(resolveRoute(session(3,'blocked'),'/matches/12')).toBe('/blocked');
  expect(resolveRoute(session(1,'feed'),'/matches/0')).toBe('/feed');
  expect(resolveRoute(session(1,'feed'),'/matches/9007199254740992')).toBe('/feed');
});
it('оставляет экран и ввод на месте при отменённом Back',()=>{
  const allowHistory=vi.fn(()=>false);
  const {store,render,navigation,pop}=setup('/registration/review/personal',allowHistory);
  store.set({kind:'ready',session:session(0,'preview')});
  render.mockClear();
  pop('/registration/preview');
  expect(navigation.getPath()).toBe('/registration/review/personal');
  expect(render).not.toHaveBeenCalled();
  allowHistory.mockReturnValue(true);
  pop('/registration/preview');
  expect(render).toHaveBeenLastCalledWith(expect.objectContaining({kind:'ready'}),'/registration/preview');
});

it('редактор опубликованного профиля доступен только активным и на паузе',()=>{
  for(const path of ['/profile/edit','/profile/music','/profile/filters']){
    expect(resolveRoute(session(1,'feed'),path)).toBe(path);
    expect(resolveRoute(session(2,'paused'),path)).toBe(path);
    expect(resolveRoute(session(0,'preview'),path)).toBe('/registration/preview');
    expect(resolveRoute(session(3,'blocked'),path)).toBe('/blocked');
  }
});
