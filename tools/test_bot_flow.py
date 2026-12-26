"""Прогон квеста через настоящие хэндлеры бота без Telegram.

Telegram заменяется заглушками, а кнопки нажимаются по их реальному
callback_data, поэтому проверяется и сценарий, и сборка клавиатур, и
отправка картинок/звуков.

Запуск:  python tools/test_bot_flow.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))

import main  # noqa: E402
from config import media  # noqa: E402
from story import NODES  # noqa: E402


class FakeBot:
    def __init__(self) -> None:
        self.audio_sent: list[str] = []
        self.audio_replies: list[int | None] = []
        self.fail_audio = False

    async def send_voice(self, chat_id, voice, **kwargs):
        if self.fail_audio:
            raise RuntimeError("telegram отклонил файл")
        reply = kwargs.get("reply_parameters")
        self.audio_sent.append(Path(voice.path).name)
        self.audio_replies.append(getattr(reply, "message_id", None))
        return SimpleNamespace(message_id=0)


class FakeMessage:
    """Одно «сообщение чата»: собирает всё, что бот в него отправил."""

    def __init__(self, chat_id: int) -> None:
        self.chat = SimpleNamespace(id=chat_id)
        self.from_user = SimpleNamespace(id=chat_id)
        self.calls: list[dict] = []

    async def answer(self, text=None, reply_markup=None, **kwargs):
        self.calls.append({"kind": "text", "text": text, "markup": reply_markup})
        return SimpleNamespace(photo=None, message_id=len(self.calls))

    async def answer_photo(self, photo=None, caption=None, reply_markup=None, **kwargs):
        name = Path(photo.path).name if hasattr(photo, "path") else str(photo)
        self.calls.append(
            {"kind": "photo", "text": caption, "markup": reply_markup, "file": name}
        )
        return SimpleNamespace(
            photo=[SimpleNamespace(file_id="cached:" + name)], message_id=len(self.calls)
        )

    async def edit_reply_markup(self, **kwargs):
        self.calls.append({"kind": "edit", "markup": kwargs.get("reply_markup")})

    async def delete(self):
        self.calls.append({"kind": "delete"})

    @property
    def last(self) -> dict:
        return self.calls[-1]


def buttons(markup) -> list[tuple[str, str]]:
    if markup is None:
        return []
    return [(b.text, b.callback_data) for row in markup.inline_keyboard for b in row]


class Player:
    def __init__(self, user_id: int) -> None:
        self.bot = FakeBot()
        self.message = FakeMessage(user_id)

    async def start(self) -> None:
        await main.cmd_start(self.message, self.bot)

    async def press(self, callback_data: str) -> list[str]:
        alerts: list[str] = []

        async def answer(text=None, **kwargs):
            if text:
                alerts.append(text)
            if kwargs.get("show_alert"):
                alerts.append(text or "")

        call = SimpleNamespace(
            data=callback_data,
            from_user=SimpleNamespace(id=self.message.chat.id),
            message=self.message,
            answer=answer,
        )
        await main.on_go(call, self.bot)
        return alerts

    async def press_text(self, label_start: str) -> list[str]:
        for text, data in buttons(self.message.last["markup"]):
            if text.startswith(label_start):
                return await self.press(data)
        raise AssertionError(f"на экране нет кнопки «{label_start}»: {buttons(self.message.last['markup'])}")

    async def restart(self) -> None:
        call = SimpleNamespace(
            data="restart",
            from_user=SimpleNamespace(id=self.message.chat.id),
            message=self.message,
            answer=lambda *a, **k: asyncio.sleep(0),
        )
        await main.on_restart(call, self.bot)

    @property
    def text(self) -> str:
        return self.message.last["text"] or ""


async def play(force: bool, open_door: bool) -> Player:
    player = Player(user_id=hash((force, open_door)) % 100000)
    await player.start()
    assert [t for t, _ in buttons(player.message.last["markup"])] == ["▶️ Начать квест"]
    await player.press_text("▶️")
    await player.press_text("🔥")          # start -> memory
    await player.press_text("⚙️")          # memory -> inspect
    await player.press_text("💪" if force else "🧠")   # ВЫБОР 1
    await player.press_text("👀")          # -> door
    await player.press_text("🔓" if open_door else "🚫")  # ВЫБОР 2
    return player


EXPECTED = {
    (True, True): ("ДЕД МОРОЗ АПОКАЛИПСИСА", "1 из 4"),
    (True, False): ("ПОСЛЕДНИЙ ПОДХОД", "2 из 4"),
    (False, True): ("НАЙДЕННЫЙ", "3 из 4"),
    (False, False): ("ШАХ И МАТ", "концовка 4 из 4"),
}


async def run() -> int:
    for combo, (title, number) in EXPECTED.items():
        player = await play(*combo)
        assert title in player.text, f"{combo}: ожидалось «{title}», пришло:\n{player.text[:200]}"
        assert number in player.text, f"{combo}: неверный номер концовки"
        assert [t for t, _ in buttons(player.message.last["markup"])] == ["🔁 Пройти заново"]
        kinds = [c["kind"] for c in player.message.calls]
        assert kinds.count("photo") >= 5, f"{combo}: мало картинок — {kinds}"
        assert player.bot.audio_sent.count("heartbeat.ogg") == 2, combo
        assert "metal.ogg" in player.bot.audio_sent, combo
        print(f"OK  {'сила' if combo[0] else 'голова':<7}+{'открыть' if combo[1] else 'защита':<9}{title}")

    # финал: подписи и файлы непустые (в кэше имя приходит как cached:<файл>)
    for entry in player.message.calls:
        if entry["kind"] == "photo":
            assert entry["text"], "пустая подпись под фото"
            name = entry["file"].removeprefix("cached:")
            assert media(name), f"нет файла {name}"

    # звук приходит ответом на сообщение сцены — одним блоком с фото
    assert player.bot.audio_replies, "голосовые не отправлялись"
    assert all(mid is not None for mid in player.bot.audio_replies), (
        f"звук ушёл отдельным сообщением: {player.bot.audio_replies}"
    )
    assert len(player.bot.audio_replies) == len(player.bot.audio_sent)

    # перезапуск очищает флаги: restart сразу присылает первую сцену
    player = await play(True, True)
    await player.restart()
    assert "ГРИГОРИЙ ПЕТРОВИЧ" in player.text, "после рестарта нет первой сцены"
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("👀")
    await player.press_text("🚫")
    assert "концовка 4 из 4" in player.text, "после рестарта остались старые флаги"

    # битый callback не роняет бота и не открывает чужую сцену
    alerts = await player.press("go:неттакой:0")
    assert alerts and "нет" in alerts[0].lower(), alerts

    # ошибка отправки звука не мешает прийти сцене
    player = Player(user_id=4242)
    player.bot.fail_audio = True
    logging.disable(logging.WARNING)  # это предупреждение ожидаемо
    await player.start()
    await player.press_text("▶️")
    logging.disable(logging.NOTSET)
    assert "ГРИГОРИЙ ПЕТРОВИЧ" in player.text
    assert not player.bot.audio_sent

    # справка и авторы
    await main.cmd_help(player.message)
    await main.cmd_credits(player.message)
    assert "Как играть" in player.text or "Как играть" in player.message.calls[-2]["text"]
    assert "Wikimedia" in player.text

    # картинки всех сцен на месте
    missing = [n for n in (NODES[k].image for k in NODES) if n and not media(n)]
    assert not missing, f"нет файлов: {missing}"

    print("\nВсе 4 концовки, рестарт, битые кнопки и ошибки отправки — в порядке.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
