import { ApiConnectionError, ApiError, ApiProtocolError } from '../api/client';
import type { Endpoints } from '../api/endpoints';
import type {
  RegistrationState,
  RegistrationStep,
  UserStatus,
} from '../types/api';

type SessionApi = Pick<Endpoints, 'auth' | 'registration'>;

export interface Session extends RegistrationState {
  userId: number;
}

export type SessionResult =
  | { kind: 'ready'; session: Session }
  | {
      kind:
        | 'outside-telegram'
        | 'unauthorized'
        | 'username-required'
        | 'unavailable'
        | 'unexpected';
    };

const steps: Record<UserStatus, readonly RegistrationStep[]> = {
  0: ['username', 'music', 'personal', 'photos', 'filters', 'preview'],
  1: ['feed'],
  2: ['paused'],
  3: ['blocked'],
};

function isStatus(value: unknown): value is UserStatus {
  return value === 0 || value === 1 || value === 2 || value === 3;
}

export function validateRegistration(registration: RegistrationState): RegistrationState {
  if (
    !registration ||
    !isStatus(registration.status) ||
    !steps[registration.status].includes(registration.next_step)
  ) {
    throw new ApiProtocolError();
  }
  return registration;
}

export async function startSession(
  initData: string,
  api: SessionApi,
): Promise<SessionResult> {
  if (!initData.trim()) {
    return { kind: 'outside-telegram' };
  }

  try {
    const auth = await api.auth();

    if (
      !auth ||
      !Number.isSafeInteger(auth.id) ||
      auth.id <= 0 ||
      !isStatus(auth.status)
    ) {
      throw new ApiProtocolError();
    }

    const registration = validateRegistration(await api.registration.get());

    // Состояние из /registration актуальнее ответа /auth.
    return {
      kind: 'ready',
      session: {
        userId: auth.id,
        status: registration.status,
        next_step: registration.next_step,
      },
    };
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 401) {
        return { kind: 'unauthorized' };
      }

      if (error.status === 403) {
        return { kind: 'username-required' };
      }

      if (error.status === 429 || error.status >= 500) {
        return { kind: 'unavailable' };
      }
    }

    if (error instanceof ApiConnectionError) {
      return { kind: 'unavailable' };
    }

    return { kind: 'unexpected' };
  }
}

// POST /auth может создать новую анкету. После первого входа для
// восстановления состояния используем только GET /registration.
export type ExistingSessionResult = SessionResult | { kind: 'deleted' };

export async function readExistingSession(
  userId: number,
  api: Pick<Endpoints, 'registration'>,
): Promise<ExistingSessionResult> {
  try {
    const registration = validateRegistration(await api.registration.get());
    return { kind: 'ready', session: { userId, ...registration } };
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 404 && error.detail === 'User not found') return { kind: 'deleted' };
      if (error.status === 401) return { kind: 'unauthorized' };
      if (error.status === 403) return { kind: 'username-required' };
      if (error.status === 429 || error.status >= 500) return { kind: 'unavailable' };
    }
    return { kind: error instanceof ApiConnectionError ? 'unavailable' : 'unexpected' };
  }
}

// При потере ответа DELETE проверяем отсутствие пользователя только
// через читающий маршрут. Не повторяем DELETE и не вызываем POST /auth.
export async function deleteAndVerify(api: Pick<Endpoints, 'profile' | 'registration'>) {
  try {
    await api.profile.remove();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) throw error;
    try {
      await api.registration.get();
    } catch (verification) {
      if (verification instanceof ApiError && verification.status === 404 && verification.detail === 'User not found') return;
    }
    throw error;
  }
}
