"""Управление webhook Telegram без запуска бота.

Зачем: на бесплатном Render сервис засыпает через 15 минут простоя, и адрес
webhook в Telegram становится недоступен. После пробуждения сервиса webhook
нужно перерегистрировать. Скрипт делает это одной командой.

Примеры:
    python tools/set_webhook.py --url https://iron-grandpa-bot.onrender.com --token 123:ABC
    python tools/set_webhook.py --url ... --token ... --secret abc123
    python tools/set_webhook.py --info --token 123:ABC
    python tools/set_webhook.py --delete --token 123:ABC

Токен также берётся из .env (BOT_TOKEN), секрет — из WEBHOOK_SECRET.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # pragma: no cover
    pass

from aiogram import Bot  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(description="Настройка webhook Telegram")
    parser.add_argument("--token", default=os.getenv("BOT_TOKEN", "").strip())
    parser.add_argument("--url", default=os.getenv("WEBHOOK_URL", "").strip())
    parser.add_argument("--secret", default=os.getenv("WEBHOOK_SECRET", "").strip())
    parser.add_argument("--info", action="store_true", help="показать текущий webhook")
    parser.add_argument("--delete", action="store_true", help="удалить webhook")
    args = parser.parse_args()

    if not args.token:
        print("Нужен токен: --token 123:ABC или BOT_TOKEN в .env", file=sys.stderr)
        return 2

    bot = Bot(token=args.token)
    try:
        if args.info:
            info = await bot.get_webhook_info()
            print(f"url: {info.url}")
            print(f"pending_update_count: {info.pending_update_count}")
            print(f"last_error_message: {info.last_error_message}")
            return 0
        if args.delete:
            ok = await bot.delete_webhook(drop_pending_updates=True)
            print("webhook удалён" if ok else "Telegram вернул False")
            return 0
        if not args.url:
            print("Нужен адрес: --url https://... или WEBHOOK_URL в .env", file=sys.stderr)
            return 2
        if not args.url.startswith("https://"):
            print("Адрес webhook обязан начинаться с https://", file=sys.stderr)
            return 2

        full_url = args.url.rstrip("/") + "/webhook"
        ok = await bot.set_webhook(
            full_url,
            secret_token=args.secret or None,
            drop_pending_updates=True,
        )
        print("webhook установлен:" if ok else "Telegram вернул False:", full_url)
        return 0
    finally:
        await bot.session.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
