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

    if text == "/start":
        return {
            "method": "sendMessage",
            "chat_id": message["chat"]["id"],
            "text": "Добро пожаловать в DAM — Dating App by Music!"
        }

    return {"ok": True}