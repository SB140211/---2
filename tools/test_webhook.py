"""Проверка HTTP-сервера webhook без Telegram.

Запускает aiohttp-приложение из bot/web.py на случайном порту, шлёт
GET /health и POST /webhook, убеждается, что апдейт уходит в обработчик,
а неверный секрет и битый JSON отклоняются.

Запуск:  python tools/test_webhook.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))

import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402

from web import create_app  # noqa: E402


async def run() -> int:
    received: list[dict] = []

    async def fake_feed(update: dict) -> None:
        received.append(update)

    app = create_app(feed_update=fake_feed, secret="s3cret")
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
    base = f"http://127.0.0.1:{port}"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(base + "/health") as resp:
                assert resp.status == 200, resp.status
                assert await resp.text() == "ok"

            async with session.post(base + "/webhook", json={"update_id": 1}) as resp:
                assert resp.status == 401, "без секрета должно быть 401"

            headers = {"X-Telegram-Bot-Api-Secret-Token": "s3cret"}
            async with session.post(base + "/webhook", json={"update_id": 2}, headers=headers) as resp:
                assert resp.status == 200, resp.status
            async with session.post(
                base + "/webhook", data="not-json", headers=headers
            ) as resp:
                assert resp.status == 400, "битый JSON должен давать 400"

        for _ in range(100):
            if received:
                break
            await asyncio.sleep(0.01)
        assert received == [{"update_id": 2}], received
        print("OK  webhook: health-check, секрет, приём апдейта, отказ на битом JSON")
    finally:
        await runner.cleanup()

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
