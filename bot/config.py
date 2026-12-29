"""Настройки бота: токен, режим работы и пути к медиа.

Все настройки читаются из переменных окружения. На хостинге (Render)
их задают в панели Environment, локально — в файле .env рядом с ботом.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEDIA_DIR = ROOT / "media"

try:  # python-dotenv не обязателен
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _port() -> int:
    """Render сам передаёт нужный порт в переменной PORT."""
    try:
        return int(_env("PORT", "8080"))
    except ValueError:
        return 8080


# Токен от @BotFather.
TOKEN = _env("BOT_TOKEN")

# Внешний URL приложения на Render, например https://iron-grandpa.onrender.com.
# Если он задан — бот работает через webhook (HTTP-сервер), иначе — через polling.
WEBHOOK_URL = _env("WEBHOOK_URL").rstrip("/")

# Секретная строка для проверки заголовка X-Telegram-Bot-Api-Secret-Token.
# Если пустая — заголовок не проверяется.
WEBHOOK_SECRET = _env("WEBHOOK_SECRET")

# Адрес и порт HTTP-сервера (0.0.0.0 нужен, чтобы Render мог достучаться).
HOST = _env("HOST", "0.0.0.0")
PORT = _port()

# Через сколько минут без единого апдейта бот выключается.
# Любое сообщение, нажатие кнопки или /ping сбрасывает таймер.
# 0 (или отрицательное число) — сторож выключен, бот работает бесконечно.
# На Render этот сторож включать не нужно: там бот и так работает постоянно.
try:
    IDLE_TIMEOUT_MIN = float(_env("IDLE_TIMEOUT_MIN", "15"))
except ValueError:
    IDLE_TIMEOUT_MIN = 15.0

# Как часто пинговать собственный /health в webhook-режиме, чтобы бесплатный
# Render не уснул (он засыпает после ~15 минут без запросов). 0 — выключить.
try:
    KEEPALIVE_MIN = float(_env("KEEPALIVE_MIN", "10"))
except ValueError:
    KEEPALIVE_MIN = 10.0


def media(name: str | None) -> Path | None:
    """Путь к файлу медиа или None, если файла нет (бот тогда работает без него)."""
    if not name:
        return None
    path = MEDIA_DIR / name
    return path if path.is_file() else None
