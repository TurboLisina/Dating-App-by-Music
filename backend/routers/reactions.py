from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictInt

from backend.database import get_connection
from backend.routers.auth import require_telegram_user
from backend.routers.feed import get_feed_candidates

router = APIRouter()


class ReactionData(BaseModel):
    receiver_id: StrictInt = Field(gt=0, le=2**63 - 1)
    reaction_type: StrictInt = Field(ge=1, le=3)


@router.post("/reactions")
def create_reaction(
    reaction: ReactionData,
    user: dict = Depends(require_telegram_user)
):
    username = user.get("username")

    if not isinstance(username, str) or not username.strip():
        raise HTTPException(403, "Telegram username required")

    with get_connection() as conn:

        # Блокируем обе анкеты в порядке их ID
        users = conn.execute(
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
            (user["id"], reaction.receiver_id)
        ).fetchall()

        sender = next(
            (row for row in users if row[1] == user["id"]),
            None
        )

        if (
            sender is None
            or sender[2] != 1
            or sender[3] is None
            or sender[3] < 18
        ):
            raise HTTPException(403, "Reactions unavailable")

        sender_id = sender[0]
        receiver_id = reaction.receiver_id
        reaction_type = reaction.reaction_type

        if sender_id == receiver_id:
            raise HTTPException(422, "Self reaction forbidden")

        receiver = next(
            (row for row in users if row[0] == receiver_id),
            None
        )

        if (
            receiver is None
            or receiver[2] != 1
            or receiver[3] is None
            or receiver[3] < 18
        ):
            raise HTTPException(409, "Candidate unavailable")

        pair = (
            min(sender_id, receiver_id),
            max(sender_id, receiver_id)
        )

        # Проверяем существующую взаимную симпатию
        match = conn.execute(
            """
            SELECT 1 FROM matches
            WHERE user_a_id = %s AND user_b_id = %s
            """,
            pair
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
            (sender_id, receiver_id)
        ).fetchone()

        if previous is not None and previous[0] in (1, 2):
            if previous[0] == reaction_type:
                return {"matched": False}

            raise HTTPException(409, "Reaction already exists")

        # Повторно проверяем допустимость кандидата
        if not get_feed_candidates(
            conn, sender_id, receiver_id
        ):
            raise HTTPException(409, "Candidate unavailable")

        # Сохраняем или обновляем реакцию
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
            (sender_id, receiver_id, reaction_type)
        )

        matched = False

        # Если поставлен лайк, проверяем встречную реакцию
        if reaction_type == 1:
            incoming = conn.execute(
                """
                SELECT 1 FROM reactions
                WHERE sender_id = %s
                    AND receiver_id = %s
                    AND reaction_type = 1
                """,
                (receiver_id, sender_id)
            ).fetchone()

            if incoming is not None:
                conn.execute(
                    """
                    INSERT INTO matches
                        (user_a_id, user_b_id)
                    VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    pair
                )

                matched = True

    return {"matched": matched}
def reset_reactions(user, reaction_type):
    username = user.get("username")

    if not isinstance(username, str) or not username.strip():
        raise HTTPException(403, "Telegram username required")

    with get_connection() as conn:

        # Проверяем пользователя и блокируем его строку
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
            (user["id"],)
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
            (owner[0], reaction_type)
        )


@router.delete("/reactions/dislikes", status_code=204)
def reset_dislikes(
    user: dict = Depends(require_telegram_user)
):
    reset_reactions(user, 2)


@router.delete("/reactions/postponed", status_code=204)
def reset_postponed(
    user: dict = Depends(require_telegram_user)
):
    reset_reactions(user, 3)