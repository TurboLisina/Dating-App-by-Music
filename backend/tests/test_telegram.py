import pytest

from backend.routers.telegram import telegram_webhook
from fastapi import HTTPException


@pytest.mark.parametrize("text", ["/start", "/start invite"])
def test_start_button(monkeypatch, text):
    monkeypatch.setenv("WEBHOOK_SECRET", "test")
    monkeypatch.setenv("MINI_APP_URL", "https://example.org/")
    update = {"message": {"chat": {"id": 42, "type": "private"}, "text": text}}
    reply = telegram_webhook(update, "test")
    assert reply["method"] == "sendMessage"
    assert reply["chat_id"] == 42
    assert reply["reply_markup"]["inline_keyboard"] == [[
        {"text": "Открыть DAM", "web_app": {"url": "https://example.org/"}}
    ]]


@pytest.mark.parametrize("kind,url", [("group", "https://example.org/"), ("private", "")])
def test_start_without_button(monkeypatch, kind, url):
    monkeypatch.setenv("WEBHOOK_SECRET", "test")
    monkeypatch.setenv("MINI_APP_URL", url)
    update = {"message": {"chat": {"id": 42, "type": kind}, "text": "/start"}}
    assert "reply_markup" not in telegram_webhook(update, "test")


def test_wrong_webhook_secret(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "test")
    with pytest.raises(HTTPException) as error:
        telegram_webhook({}, "wrong")
    assert error.value.status_code == 403
