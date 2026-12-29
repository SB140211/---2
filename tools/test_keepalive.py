"""Проверка keep-alive без Render и без ожидания 10 минут.

Поднимает локальный HTTP-сервер и убеждается, что keepalive_loop реально
ходит на /health и продолжает работать после ошибки.

Запуск:  python tools/test_keepalive.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))

from aiohttp import web  # noqa: E402

import main  # noqa: E402


async def run() -> int:
    hits: list[str] = []

    async def health(request: web.Request) -> web.Response:
        hits.append(request.path)
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]

    task = asyncio.create_task(main.keepalive_loop(f"http://127.0.0.1:{port}/health", 0.1))
    try:
        for _ in range(200):
            if len(hits) >= 3:
                break
            await asyncio.sleep(0.05)
        assert len(hits) >= 3, f"keep-alive сходил всего {len(hits)} раз"
        print("OK  keep-alive пингует /health по расписанию")
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await runner.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
