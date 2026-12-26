"""Сторож простоя: гасит бота, если его долго не используют.

Любой апдейт от Telegram (сообщение, нажатие кнопки, /ping) сдвигает таймер.
Если апдейтов не было дольше IDLE_TIMEOUT_MIN минут, бот выключается.
Модуль не зависит от aiogram, поэтому логику можно проверить отдельно
(см. tools/test_idle.py).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable


class IdleTimer:
    """Хранит время последней активности и считает, сколько осталось до выключения."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self.started = time.monotonic()
        self.last = self.started
        self.last_chat_id: int | None = None

    def touch(self, chat_id: int | None = None) -> None:
        """Отмечает активность — таймер начинается заново."""
        self.last = time.monotonic()
        if chat_id is not None:
            self.last_chat_id = chat_id

    def remaining(self) -> float:
        """Сколько секунд осталось до выключения (не меньше нуля)."""
        return max(0.0, self.timeout - (time.monotonic() - self.last))

    def uptime(self) -> float:
        return time.monotonic() - self.started

    @property
    def is_expired(self) -> bool:
        return self.remaining() <= 0


async def run_watchdog(
    timer: IdleTimer,
    on_timeout: Callable[[], Awaitable[None]],
    interval: float = 15.0,
) -> None:
    """Ждёт, пока таймер истечёт, и вызывает on_timeout.

    Проверяет таймер раз в interval секунд (или раньше, если до конца меньше).
    Завершается сам после вызова on_timeout — повторно ничего не дёргает.
    """
    while True:
        left = timer.remaining()
        if left <= 0:
            await on_timeout()
            return
        await asyncio.sleep(max(0.05, min(interval, left)))
