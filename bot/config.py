"""Настройки бота: токен и пути к медиа.

Токен берётся из переменной окружения BOT_TOKEN или из файла .env
рядом с ботом. Файл .env в .gitignore, поэтому на GitHub он не попадёт.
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

TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Через сколько минут без единого апдейта бот выключается.
# Любое сообщение, нажатие кнопки или /ping сбрасывает таймер.
# 0 (или отрицательное число) — сторож выключен, бот работает бесконечно.
IDLE_TIMEOUT_MIN = float(os.getenv("IDLE_TIMEOUT_MIN", "15"))


def media(name: str | None) -> Path | None:
    """Путь к файлу медиа или None, если файла нет (бот тогда работает без него)."""
    if not name:
        return None
    path = MEDIA_DIR / name
    return path if path.is_file() else None
