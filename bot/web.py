"""HTTP-сервер для режима webhook: принимает апдейты Telegram и отвечает на health-check.

Telegram обращается к приложению по HTTPS. Сервер слушает 0.0.0.0:PORT
и передаёт входящие апдейты в aiogram Dispatcher. Обработчиков Telegram-логики
здесь нет — только транспорт.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiohttp import web

log = logging.getLogger("iron-grandpa")


def create_app(*, feed_update: Any, secret: str = "") -> web.Application:
    """Создаёт aiohttp-приложение.

    feed_update — асинхронная функция, которой передаётся уже разобранный
    словарь апдейта (обычно dp.feed_webhook_update).
    secret — если задан, каждый запрос обязан прийти с заголовком
    X-Telegram-Bot-Api-Secret-Token ровно с таким значением.
    """
    app = web.Application()
    tasks: set[asyncio.Task[Any]] = set()
    app["tasks"] = tasks

    def spawn(coro: Any) -> None:
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        task.add_done_callback(_log_task_error)

    async def health(_: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def webhook(request: web.Request) -> web.Response:
        if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
            log.warning("Отклонён запрос с неверным секретом webhook")
            return web.Response(status=401, text="unauthorized")
        try:
            update = await request.json()
        except Exception:  # noqa: BLE001 — битый JSON не должен ронять сервер
            return web.Response(status=400, text="bad request")
        # Telegram ждёт быстрый 200 OK; обработка идёт в фоне.
        try:
            spawn(feed_update(update))
        except Exception as exc:  # noqa: BLE001
            log.error("Не удалось запустить обработку апдейта: %s", exc)
        return web.Response(text="ok")

    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_post("/webhook", webhook)
    return app


def _log_task_error(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("Ошибка обработки апдейта: %s", exc)
