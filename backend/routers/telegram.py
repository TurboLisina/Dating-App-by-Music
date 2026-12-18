import os
import secrets

from fastapi import APIRouter, Header, HTTPException

router = APIRouter()


@router.post("/telegram/webhook")
def telegram_webhook(
    update: dict,
    x_telegram_bot_api_secret_token: str = Header(default="")
):
    secret = os.getenv("WEBHOOK_SECRET", "")

    if not secret or not secrets.compare_digest(
        secret, x_telegram_bot_api_secret_token
    ):
        raise HTTPException(403, "Invalid webhook secret")

    message = update.get("message", {})
    text = message.get("text", "")

    if text.split(maxsplit=1)[:1] != ["/start"]:
        return {"ok": True}

    chat = message["chat"]
    reply = {
        "method": "sendMessage",
        "chat_id": chat["id"],
        "text": "Добро пожаловать в DAM — Dating App by Music!",
    }

    if chat.get("type") == "private":
        url = os.getenv("MINI_APP_URL", "").strip()
        if url.startswith("https://"):
            button = {"text": "Открыть DAM", "web_app": {"url": url}}
            reply["reply_markup"] = {"inline_keyboard": [[button]]}

    return reply
