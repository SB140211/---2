"""Проверка сторожа простоя без Telegram и без 15-минутного ожидания.

Запуск:  python tools/test_idle.py
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))

import main  # noqa: E402
from idle import IdleTimer, run_watchdog  # noqa: E402


def check_timer_math() -> None:
    timer = IdleTimer(timeout=0.6)
    assert not timer.is_expired, "свежий таймер не должен быть просрочен"
    left = timer.remaining()
    assert 0.4 < left <= 0.6, left

    time.sleep(0.25)
    assert timer.remaining() < left, "remaining() должен уменьшаться"

    # «пинг» продлевает жизнь
    timer.touch()
    assert timer.remaining() > 0.5, "touch() должен сбрасывать таймер"

    time.sleep(0.7)
    assert timer.is_expired, "после простоя таймер должен истечь"
    assert timer.remaining() == 0.0, "remaining() не бывает отрицательным"
    print("OK  арифметика таймера: отсчёт, сброс, истечение")


async def check_watchdog() -> None:
    timer = IdleTimer(timeout=0.4)
    fired: list[float] = []

    async def on_timeout() -> None:
        fired.append(timer.uptime())

    task = asyncio.create_task(run_watchdog(timer, on_timeout, interval=0.05))
    await asyncio.sleep(0.1)
    assert not fired, "сторож сработал слишком рано"

    # активность до истечения — сторож не должен срабатывать
    timer.touch()
    await asyncio.sleep(0.2)
    assert not fired, "сторож сработал, хотя таймер продлили"

    await asyncio.wait_for(task, timeout=2)
    assert len(fired) == 1, f"сторож должен сработать ровно один раз, было {len(fired)}"
    print("OK  сторож: ждёт простой, продлевается от /ping, срабатывает один раз")


async def check_handlers_touch() -> None:
    """Реальные хэндлеры /ping и /uptime должны продлевать таймер."""
    sent: list[str] = []

    def make_message() -> SimpleFakeMessage:
        return SimpleFakeMessage(sent)

    main.timer.timeout = 900
    main.timer.touch()
    time.sleep(0.05)
    before = main.timer.remaining()

    await main.cmd_ping(make_message())
    assert main.timer.remaining() >= before, "/ping не продлил работу бота"
    assert any("Понг" in text for text in sent), sent

    time.sleep(0.05)
    before = main.timer.remaining()
    await main.cmd_uptime(make_message())
    assert main.timer.remaining() >= before, "/uptime не продлил работу бота"
    assert any("До выключения" in text for text in sent), sent
    print("OK  /ping и /uptime продлевают таймер и отвечают")


class SimpleFakeMessage:
    def __init__(self, sink: list[str]) -> None:
        from types import SimpleNamespace

        self.chat = SimpleNamespace(id=1)
        self.from_user = SimpleNamespace(id=1)
        self._sink = sink

    async def answer(self, text=None, **kwargs):
        self._sink.append(text or "")
        return None


async def go() -> int:
    check_timer_math()
    await check_watchdog()
    await check_handlers_touch()
    print("\nСторож простоя работает: пинг продлевает, простой выключает.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(go()))