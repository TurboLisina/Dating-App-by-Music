import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_bot_token():
    return os.getenv("BOT_TOKEN", "")