"""Telegram-бот квеста «Железный дед».

Запуск локально (polling):
    1) pip install -r requirements.txt
    2) получить токен у @BotFather и положить в .env: BOT_TOKEN=123:ABC
    3) python -m bot.main  (или python bot/main.py)

Запуск на Render (webhook):
    задать в Environment переменные BOT_TOKEN, WEBHOOK_URL (и при желании
    WEBHOOK_SECRET), затем python -m bot.main — поднимется HTTP-сервер
    с /health и /webhook.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from pathlib import Path

# Позволяет запускать файл как скрипт (python bot/main.py) и как модуль (python -m bot.main).
_BOT_DIR = str(Path(__file__).resolve().parent)
if _BOT_DIR not in sys.path:
    sys.path.insert(0, _BOT_DIR)

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyParameters,
)
from aiohttp import ClientSession, ClientTimeout, web

from config import (
    HOST,
    IDLE_TIMEOUT_MIN,
    KEEPALIVE_MIN,
    PORT,
    TOKEN,
    WEBHOOK_SECRET,
    WEBHOOK_URL,
    media,
)
from game import Game, callback
from idle import IdleTimer, run_watchdog
from story import NODES, check
from web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("iron-grandpa")

router = Router()
games: dict[int, Game] = {}
# file_id уже загруженных картинок: повторная отправка не тратит трафик
photo_cache: dict[str, str] = {}
# сторож простоя: создаётся в main(), обработчики его только «трогают»
timer = IdleTimer(timeout=IDLE_TIMEOUT_MIN * 60)

INTRO = (
    "🧨 <b>«ЖЕЛЕЗНЫЙ ДЕД»</b>\n\n"
    "Ты — Григорий Петрович. Тебе 93 года. У тебя болезнь Альцгеймера, "
    "ты всё забываешь.\n\n"
    "Мир кончился три года назад. В дом престарелых пришли грабители. "
    "Спасти всех можешь только ты, потому что только ты сильный.\n\n"
    "🎮 <b>Как играть:</b> просто нажимай кнопки под сообщением. "
    "Прохождение займёт около 12 минут.\n\n"
    "<b>Механики:</b>\n"
    "❤️ Здоровье и 🧠 память меняются от решений; при нуле здоровья — финал.\n"
    "⏳ Время до прихода грабителей идёт на каждом экране.\n"
    "🎒 Предметы из инвентаря открывают новые кнопки.\n"
    "♟ Шахматная задача и ловушка из троса и гантели.\n"
    "🏁 Всего 7 концовок.\n\n"
    "Жми «Начать квест»."
)


def game_of(user_id: int) -> Game:
    game = games.get(user_id)
    if game is None:
        game = games[user_id] = Game()
    return game


def keyboard(node_key: str, game: Game) -> InlineKeyboardMarkup:
    """Кнопки перехода; в финале добавляется кнопка нового прохождения.

    Кнопки с needs показываются, только если предмет есть в инвентаре.
    """
    rows = [
        [InlineKeyboardButton(text=button.label, callback_data=callback(button.target, i))]
        for i, button in enumerate(NODES[node_key].buttons)
        if not button.needs or button.needs in game.items
    ]
    if Game.is_ending(node_key):
        rows.append([InlineKeyboardButton(text="🔁 Пройти заново", callback_data="restart")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_scene(message: Message, bot: Bot, node_key: str, game: Game) -> None:
    node = NODES[node_key]
    text = game.render_ending() if Game.is_ending(node_key) else node.text
    text = f"{text}\n\n<i>{game.status()}</i>"
    markup = keyboard(node_key, game)

    # Сначала сцена: фото с подписью и кнопками (или просто текст).
    # Telegram не умеет прикреплять звук к сообщению с картинкой, поэтому
    # звук отправляется ответом на это сообщение — визуально один блок.
    image = media(node.image)
    if image and node.image in photo_cache:
        sent = await message.answer_photo(photo_cache[node.image], caption=text, reply_markup=markup)
    elif image:
        sent = await message.answer_photo(FSInputFile(image), caption=text, reply_markup=markup)
        if sent.photo:
            photo_cache[node.image] = sent.photo[-1].file_id
    else:
        sent = await message.answer(text, reply_markup=markup)

    audio_path = media(node.audio)
    if audio_path:
        # голосовое сообщение (OGG/Opus) Telegram проигрывает сразу,
        # обычный аудиофайл пришлось бы открывать вручную
        try:
            await bot.send_voice(
                message.chat.id,
                FSInputFile(audio_path),
                reply_parameters=ReplyParameters(message_id=sent.message_id),
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("звук %s не отправился: %s", node.audio, exc)


def touch(chat_id: int | None = None) -> None:
    """Любой апдейт считается активностью и продлевает жизнь бота."""
    timer.touch(chat_id)


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    touch(message.chat.id)
    game_of(message.from_user.id).restart()
    await message.answer(
        INTRO,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="▶️ Начать квест", callback_data="go:start:0")]]
        ),
    )


@router.message(Command("ping"))
async def cmd_ping(message: Message) -> None:
    touch(message.chat.id)
    await message.answer(
        "🏓 <b>Понг!</b> Я работаю.\n\n"
        f"⏳ Выключусь, если меня не трогать "
        f"{format_left(timer.remaining())}.\n"
        f"🕒 Работаю без перезапуска {format_left(timer.uptime())}."
    )


@router.message(Command("uptime"))
async def cmd_uptime(message: Message) -> None:
    touch(message.chat.id)
    await message.answer(
        f"🕒 Работаю {format_left(timer.uptime())}.\n"
        f"⏳ До выключения: {format_left(timer.remaining())}."
    )


def format_left(seconds: float) -> str:
    total = int(max(0, seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} ч {minutes} мин"
    if minutes:
        return f"{minutes} мин {secs} с"
    return f"{secs} с"


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    touch(message.chat.id)
    await message.answer(
        "<b>Как играть</b>\n\n"
        "Нажимай кнопки под сообщениями. Ничего писать не нужно.\n\n"
        "❤️ Здоровье и 🧠 память меняются от решений. "
        "Кончится здоровье — сразу финал.\n"
        "⏳ Время до прихода грабителей тает на каждом экране — не мешкай.\n"
        "🎒 Найденные предметы открывают новые кнопки: ключ, трос, гантель.\n"
        "♟ У Мирона можно решить шахматную задачу.\n\n"
        "Всего 7 разных финалов — попробуй пройти несколько раз."
        "\n\n"
        "<b>Команды:</b>\n"
        "/start — начать заново\n"
        "/status — здоровье, память, время и инвентарь\n"
        "/help — эта справка\n"
        "/credits — откуда взялись фото и звуки\n"
        "/ping — проверить, что бот жив\n"
        "/uptime — сколько бот работает\n\n"
        f"<i>Бот выключается, если его не трогать "
        f"{format_left(timer.timeout)}.</i>"
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    touch(message.chat.id)
    game = game_of(message.from_user.id)
    await message.answer(f"<b>Твоё состояние</b>\n\n<i>{game.status()}</i>")


@router.message(Command("credits"))
async def cmd_credits(message: Message) -> None:
    touch(message.chat.id)
    await message.answer(
        "📷 Все фото и звуки взяты с сайта Wikimedia Commons. "
        "У них свободные лицензии, ими можно пользоваться бесплатно.\n\n"
        "Авторы и лицензии перечислены в файле <code>media/CREDITS.md</code> "
        "рядом с ботом.\n\n"
        "Сценарий и код — учебный проект. Возраст 12+."
    )


@router.callback_query(F.data == "restart")
async def on_restart(call: CallbackQuery, bot: Bot) -> None:
    touch(call.message.chat.id)
    game_of(call.from_user.id).restart()
    await call.answer("Новая игра")
    try:
        await call.message.delete()
    except Exception:  # noqa: BLE001 - сообщение могло быть удалено вручную
        pass
    await send_scene(call.message, bot, "start", games[call.from_user.id])


@router.callback_query(F.data.startswith("go:"))
async def on_go(call: CallbackQuery, bot: Bot) -> None:
    touch(call.message.chat.id)
    parts = call.data.split(":")
    if len(parts) != 3:
        await call.answer("Кнопка устарела, начни заново: /start", show_alert=True)
        return
    node_key = parts[1]
    if node_key not in NODES:
        await call.answer("Такой сцены нет — начни заново: /start", show_alert=True)
        return

    game = game_of(call.from_user.id)
    await call.answer()
    # убираем кнопки у прошлого сообщения, чтобы нельзя было «переиграть» ход
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:  # noqa: BLE001
        pass
    node_key = game.step(node_key)
    await send_scene(call.message, bot, node_key, game)


async def go_idle(bot: Bot, dp: Dispatcher) -> None:
    """Срабатывает по таймеру: предупреждает игрока и гасит поллинг."""
    log.info("Простой дольше %s — выключаюсь", format_left(timer.timeout))
    if timer.last_chat_id is not None:
        with contextlib.suppress(Exception):
            await bot.send_message(
                timer.last_chat_id,
                "💤 <b>Бот выключился.</b>\n\n"
                f"Меня не трогали {format_left(timer.timeout)}.\n"
                "Запусти его снова командой <code>python bot/main.py</code> — "
                "и напиши /start.",
            )
    with contextlib.suppress(RuntimeError):
        await dp.stop_polling()


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    """Локальный режим: бот сам опрашивает Telegram (polling)."""
    timeout = IDLE_TIMEOUT_MIN * 60
    timer.timeout = timeout
    timer.touch()

    watchdog: asyncio.Task | None = None
    if timeout > 0:
        watchdog = asyncio.create_task(run_watchdog(timer, lambda: go_idle(bot, dp)))
        log.info(
            "Сторож простоя включён: выключение через %s без апдейтов "
            "(любое сообщение, кнопка или /ping продлевают работу)",
            format_left(timeout),
        )
    else:
        log.info("Сторож простоя выключен (IDLE_TIMEOUT_MIN=0) — бот работает постоянно")

    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot)
    finally:
        if watchdog:
            watchdog.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watchdog
    if watchdog and timer.remaining() <= 0:
        log.info("Бот выключен сторожем простоя — процесс завершается")


async def keepalive_loop(url: str, interval: float) -> None:
    """Пингует собственный /health, чтобы Render не считал сервис простаивающим."""
    log.info("Keep-alive включён: %s каждые %s", url, format_left(interval))
    timeout = ClientTimeout(total=15)
    async with ClientSession(timeout=timeout) as session:
        while True:
            try:
                async with session.get(url) as resp:
                    log.info("Keep-alive %s -> %s", url, resp.status)
            except Exception as exc:  # noqa: BLE001 — пинги не должны ронять бота
                log.warning("Keep-alive не удался: %s", exc)
            await asyncio.sleep(interval)


async def register_webhook(bot: Bot, url: str) -> None:
    """Устанавливает webhook с повторами: Telegram может временно не резолвить хост."""
    delay = 5.0
    while True:
        try:
            await bot.set_webhook(
                url,
                secret_token=WEBHOOK_SECRET or None,
                drop_pending_updates=False,
            )
            log.info("Бот запущен через webhook: %s", url)
            return
        except Exception as exc:  # noqa: BLE001 — не даём процессу упасть
            log.warning(
                "Не удалось установить webhook %s: %s; повтор через %s с",
                url,
                exc,
                int(delay),
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)


async def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    """Режим хостинга (Render): бот принимает апдейты по HTTP."""
    webhook_path = "/webhook"
    url = WEBHOOK_URL + webhook_path
    if WEBHOOK_URL.startswith("http://"):
        log.warning(
            "WEBHOOK_URL должен начинаться с https:// — Telegram не примет http"
        )

    app = create_app(
        feed_update=lambda update: dp.feed_webhook_update(bot, update),
        secret=WEBHOOK_SECRET,
    )
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, HOST, PORT)
    await site.start()
    log.info("HTTP-сервер слушает %s:%s", HOST, PORT)

    registration = asyncio.create_task(register_webhook(bot, url))

    keepalive: asyncio.Task | None = None
    if KEEPALIVE_MIN > 0:
        keepalive = asyncio.create_task(
            keepalive_loop(WEBHOOK_URL + "/health", KEEPALIVE_MIN * 60)
        )
    else:
        log.info("Keep-alive выключен (KEEPALIVE_MIN=0)")

    try:
        await asyncio.Event().wait()
    finally:
        registration.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await registration
        if keepalive:
            keepalive.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await keepalive
        with contextlib.suppress(Exception):
            await bot.delete_webhook()
        await runner.cleanup()


async def run() -> None:
    """Запускает бота: webhook, если задан WEBHOOK_URL, иначе polling."""
    if not TOKEN:
        raise SystemExit("Нет токена: положи BOT_TOKEN=... в файл .env рядом с ботом")

    problems = check()
    if problems:
        raise SystemExit("Сценарий сломан:\n  " + "\n  ".join(problems))

    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    log.info("Бот запущен")
    try:
        if WEBHOOK_URL:
            await run_webhook(bot, dp)
        else:
            await run_polling(bot, dp)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemExit) as exc:
        message = str(exc)
        if message:
            print(message)
            sys.exit(1)
