"""Telegram-бот квеста «Железный дед».

Запуск:
    1) pip install -r requirements.txt
    2) получить токен у @BotFather и положить в .env: BOT_TOKEN=123:ABC
    3) python bot/main.py
"""

from __future__ import annotations

import asyncio
import logging
import sys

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
from config import TOKEN, media
from game import Game, callback
from story import NODES, check

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("iron-grandpa")

router = Router()
games: dict[int, Game] = {}
# file_id уже загруженных картинок: повторная отправка не тратит трафик
photo_cache: dict[str, str] = {}

INTRO = (
    "🧨 <b>«ЖЕЛЕЗНЫЙ ДЕД»</b>\n\n"
    "Ты — Григорий Петрович. Тебе 93 года. У тебя болезнь Альцгеймера, "
    "ты всё забываешь.\n\n"
    "Мир кончился три года назад. В дом престарелых пришли грабители. "
    "Спасти всех можешь только ты, потому что только ты сильный.\n\n"
    "🎮 <b>Как играть:</b> просто нажимай кнопки под сообщением. "
    "В игре два выбора и четыре концовки. Прохождение займёт 2–3 минуты.\n\n"
    "Жми «Начать квест»."
)


def game_of(user_id: int) -> Game:
    game = games.get(user_id)
    if game is None:
        game = games[user_id] = Game()
    return game


def keyboard(node_key: str) -> InlineKeyboardMarkup:
    """Кнопки перехода; в финале добавляется кнопка нового прохождения."""
    rows = [
        [InlineKeyboardButton(text=button.label, callback_data=callback(button.target, i))]
        for i, button in enumerate(NODES[node_key].buttons)
    ]
    if Game.is_ending(node_key):
        rows.append([InlineKeyboardButton(text="🔁 Пройти заново", callback_data="restart")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_scene(message: Message, bot: Bot, node_key: str, game: Game) -> None:
    node = NODES[node_key]
    text = game.render_ending() if Game.is_ending(node_key) else node.text
    markup = keyboard(node_key)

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


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    game_of(message.from_user.id).restart()
    await message.answer(INTRO, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="▶️ Начать квест", callback_data="go:start:0")]]
    ))


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "<b>Как играть</b>\n\n"
        "Нажимай кнопки под сообщениями. Ничего писать не нужно.\n\n"
        "В игре два выбора. Каждый выбор меняет финал. "
        "Всего четыре разных финала — попробуй пройти несколько раз.\n\n"
        "<b>Команды:</b>\n"
        "/start — начать заново\n"
        "/help — эта справка\n"
        "/credits — откуда взялись фото и звуки"
    )


@router.message(Command("credits"))
async def cmd_credits(message: Message) -> None:
    await message.answer(
        "📷 Все фото и звуки взяты с сайта Wikimedia Commons. "
        "У них свободные лицензии, ими можно пользоваться бесплатно.\n\n"
        "Авторы и лицензии перечислены в файле <code>media/CREDITS.md</code> "
        "рядом с ботом.\n\n"
        "Сценарий и код — учебный проект. Возраст 12+."
    )


@router.callback_query(F.data == "restart")
async def on_restart(call: CallbackQuery, bot: Bot) -> None:
    game_of(call.from_user.id).restart()
    await call.answer("Новая игра")
    try:
        await call.message.delete()
    except Exception:  # noqa: BLE001 - сообщение могло быть удалено вручную
        pass
    await send_scene(call.message, bot, "start", games[call.from_user.id])


@router.callback_query(F.data.startswith("go:"))
async def on_go(call: CallbackQuery, bot: Bot) -> None:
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
    game.step(node_key)
    await send_scene(call.message, bot, node_key, game)


async def main() -> None:
    if not TOKEN:
        raise SystemExit("Нет токена: положи BOT_TOKEN=... в файл .env рядом с ботом")

    problems = check()
    if problems:
        raise SystemExit("Сценарий сломан:\n  " + "\n  ".join(problems))

    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    log.info("Бот запущен")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit) as exc:
        if str(exc):
            print(exc)
        sys.exit(1)
