from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictInt

from backend.database import get_connection
from backend.routers.auth import require_telegram_user, require_username
from backend.routers.feed import get_feed_candidates

router = APIRouter()


class ReactionData(BaseModel):
    receiver_id: StrictInt = Field(gt=0, le=2**63 - 1)
    # 1 — лайк, 2 — дизлайк, 3 — отложить анкету.
    reaction_type: StrictInt = Field(ge=1, le=3)


def _lock_users(conn, telegram_id: int, receiver_id: int):
    # Блокируем обе анкеты в порядке ID, чтобы избежать взаимной блокировки.
    return conn.execute(
        """
        SELECT id, telegram_id, status,
            EXTRACT(YEAR FROM AGE(
                CURRENT_DATE, birth_date
            ))::int
        FROM users
        WHERE telegram_id = %s OR id = %s
        ORDER BY id
        FOR UPDATE
        """,
        (telegram_id, receiver_id),
    ).fetchall()


def _is_active_adult(row) -> bool:
    if row is None:
        return False

    _, _, status, age = row
    return status == 1 and age is not None and age >= 18


# Для одной пары отправитель → получатель храним одну реакцию.
# При замене отложенной реакции обновляем её тип и время.
def _save_reaction(conn, sender_id: int, receiver_id: int, reaction_type: int) -> None:
    conn.execute(
        """
        INSERT INTO reactions
            (sender_id, receiver_id, reaction_type)
        VALUES (%s, %s, %s)
        ON CONFLICT (sender_id, receiver_id)
        DO UPDATE SET
            reaction_type = EXCLUDED.reaction_type,
            created_at = NOW()
        """,
        (sender_id, receiver_id, reaction_type),
    )


def _create_match_if_mutual(
    conn, sender_id: int, receiver_id: int, pair: tuple[int, int]
) -> bool:
    # Ищем встречный лайк, поэтому меняем отправителя и получателя местами.
    incoming = conn.execute(
        """
        SELECT 1 FROM reactions
        WHERE sender_id = %s
            AND receiver_id = %s
            AND reaction_type = 1
        """,
        (receiver_id, sender_id),
    ).fetchone()

    if incoming is None:
        return False

    conn.execute(
        """
        INSERT INTO matches
            (user_a_id, user_b_id)
        VALUES (%s, %s)
        ON CONFLICT DO NOTHING
        """,
        pair,
    )

    return True


@router.post("/reactions")
def create_reaction(
    reaction: ReactionData,
    nearby: bool = False,
    user: dict = Depends(require_telegram_user),
):
    require_username(user)
    telegram_id = user["id"]
    receiver_id = reaction.receiver_id
    reaction_type = reaction.reaction_type

    with get_connection() as conn:
        # Держим блокировки до конца транзакции чтобы одновременные лайки обрабатывались последовательно
        users = _lock_users(conn, telegram_id, receiver_id)
        sender = next((row for row in users if row[1] == telegram_id), None)
        if not _is_active_adult(sender):
            raise HTTPException(403, "Reactions unavailable")

        sender_id = sender[0]
        if sender_id == receiver_id:
            raise HTTPException(422, "Self reaction forbidden")

        receiver = next((row for row in users if row[0] == receiver_id), None)
        if not _is_active_adult(receiver):
            raise HTTPException(409, "Candidate unavailable")

        # Меньший ID всегда идёт первым поэтому у пары один ключ
        pair = (min(sender_id, receiver_id), max(sender_id, receiver_id))

        # Проверяем существующую взаимную симпатию
        match = conn.execute(
            """
            SELECT 1 FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            pair,
        ).fetchone()

        if match is not None:
            if reaction_type == 1:
                return {"matched": True}

            raise HTTPException(409, "Match already exists")

        # Проверяем предыдущую реакцию
        previous = conn.execute(
            """
            SELECT reaction_type
            FROM reactions
            WHERE sender_id = %s AND receiver_id = %s
            """,
            (sender_id, receiver_id),
        ).fetchone()

        if previous is not None and previous[0] in (1, 2):
            if previous[0] == reaction_type:
                return {"matched": False}

            raise HTTPException(409, "Reaction already exists")

        if not get_feed_candidates(conn, sender_id, receiver_id, nearby=nearby):
            raise HTTPException(409, "Candidate unavailable")

        # Сохраняем реакцию и возможный мэтч в одной транзакции
        _save_reaction(conn, sender_id, receiver_id, reaction_type)
        matched = False

        if reaction_type == 1:
            matched = _create_match_if_mutual(conn, sender_id, receiver_id, pair)

    return {"matched": matched}


# Для сброса дизлайков и отложенных анкет используется один запрос
# Тип реакции выбирает соответствующий обработчик ниже.
def reset_reactions(user: dict, reaction_type: int) -> None:
    require_username(user)

    with get_connection() as conn:

        owner = conn.execute(
            """
            SELECT id FROM users
            WHERE telegram_id = %s
                AND status = 1
                AND EXTRACT(YEAR FROM AGE(
                    CURRENT_DATE, birth_date
                )) >= 18
            FOR UPDATE
            """,
            (user["id"],),
        ).fetchone()

        if owner is None:
            raise HTTPException(403, "Reset unavailable")

        # Удаляем только исходящие реакции нужного типа
        conn.execute(
            """
            DELETE FROM reactions
            WHERE sender_id = %s
                AND reaction_type = %s
            """,
            (owner[0], reaction_type),
        )


@router.delete("/reactions/dislikes", status_code=204)
def reset_dislikes(user: dict = Depends(require_telegram_user)):
    reset_reactions(user, 2)


@router.delete("/reactions/postponed", status_code=204)
def reset_postponed(user: dict = Depends(require_telegram_user)):
    reset_reactions(user, 3)
