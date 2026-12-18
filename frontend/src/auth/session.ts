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
