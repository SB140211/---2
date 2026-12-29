"""Прогон квеста через настоящие хэндлеры бота без Telegram.

Telegram заменяется заглушками, а кнопки нажимаются по их реальному
callback_data, поэтому проверяется и сценарий, и сборка клавиатур, и
отправка картинок/звуков, и механики (предметы, здоровье, время, мини-игра).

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

    @property
    def game(self):
        return main.games[self.message.chat.id]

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
        raise AssertionError(
            f"на экране нет кнопки «{label_start}»: {buttons(self.message.last['markup'])}"
        )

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


async def play(force: bool, open_door: bool, trap: bool = False) -> Player:
    """Проходит квест по короткому пути до выбранной концовки."""
    player = Player(user_id=hash((force, open_door, trap)) % 100000)
    await player.start()
    assert [t for t, _ in buttons(player.message.last["markup"])] == ["▶️ Начать квест"]
    await player.press_text("▶️")
    assert "ГРИГОРИЙ ПЕТРОВИЧ" in player.text
    await player.press_text("🔥")        # start -> memory
    await player.press_text("⚙️")        # memory -> inspect
    await player.press_text("💪" if force else "🧠")   # ВЫБОР 1
    await player.press_text("🚪")        # scene -> corridor
    await player.press_text("🔦")        # -> corridor_light
    await player.press_text("🪜")        # -> stairs
    await player.press_text("🪜")        # -> upper_hall
    await player.press_text("🍳")        # -> kitchen (даёт ключ)
    await player.press_text("🚶")        # -> hallway2
    if trap:
        await player.press_text("🔓")    # -> shed (даёт трос)
        await player.press_text("🚶")    # -> hall2
    else:
        await player.press_text("🚶")    # -> hall2
    await player.press_text("📻")        # -> radio
    await player.press_text("🤫")        # -> trap_prep
    if trap:
        await player.press_text("🔧")    # -> trap_built
        await player.press_text("🚪")    # -> door
    else:
        await player.press_text("🚪")    # -> door
    await player.press_text("🔓" if open_door else "🚫")
    return player


EXPECTED = {
    (True, True, False): ("ДЕД МОРОЗ АПОКАЛИПСИСА", "концовка 1 из 7"),
    (True, False, False): ("ПОСЛЕДНИЙ ПОДХОД", "концовка 2 из 7"),
    (False, True, False): ("НАЙДЕННЫЙ", "концовка 3 из 7"),
    (False, False, False): ("ШАХ И МАТ", "концовка 4 из 7"),
    (False, False, True): ("КАПКАН", "концовка 5 из 7"),
}


async def run() -> int:
    for combo, (title, number) in EXPECTED.items():
        player = await play(*combo)
        assert title in player.text, f"{combo}: ожидалось «{title}», пришло:\n{player.text[:200]}"
        assert number in player.text, f"{combo}: неверный номер концовки:\n{player.text[:200]}"
        assert [t for t, _ in buttons(player.message.last["markup"])] == ["🔁 Пройти заново"]
        kinds = [c["kind"] for c in player.message.calls]
        assert kinds.count("photo") >= 5, f"{combo}: мало картинок — {kinds}"
        assert player.bot.audio_sent.count("heartbeat.ogg") == 2, combo
        assert "metal.ogg" in player.bot.audio_sent, combo
        print(f"OK  {title}")

    # механики: статы и инвентарь
    player = await play(False, False, False)
    assert player.game.hp == 10, player.game.hp
    assert player.game.time < 30, "время не уменьшалось"
    assert "ключ" in player.game.items
    assert not player.game.flags & {"timeout", "collapse"}
    print("OK  здоровье, время и предметы работают")

    # ключ и трос: гейтинг кнопок
    player = Player(user_id=555001)
    await player.start()
    await player.press_text("▶️")
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("🚪")
    await player.press_text("🔦")
    await player.press_text("🪜")
    labels = [t for t, _ in buttons(player.message.last["markup"])]
    assert any(t.startswith("📖") for t in labels), "блокнот Зои не дал новую кнопку"
    await player.press_text("🪜")
    await player.press_text("🍳")
    await player.press_text("🚶")
    labels = [t for t, _ in buttons(player.message.last["markup"])]
    assert any(t.startswith("🔓") for t in labels), "ключ не открыл кладовку"
    print("OK  предметы открывают новые кнопки")

    # шахматная мини-игра: неверный ход бьёт по здоровью, верный даёт память
    player = Player(user_id=555002)
    await player.start()
    await player.press_text("▶️")
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("🚪")
    await player.press_text("🔦")
    await player.press_text("🪜")
    await player.press_text("🪜")
    await player.press_text("🍳")
    await player.press_text("🚶")
    await player.press_text("🚶")
    await player.press_text("♟")
    hp_before = player.game.hp
    await player.press_text("♛")         # неверный ход
    assert player.game.hp == hp_before - 1, "неверный ход не снял здоровье"
    assert "НЕ ТОТ ХОД" in player.text
    await player.press_text("🔁")
    mem_before = player.game.memory
    await player.press_text("♞")         # верный ход
    assert player.game.memory > mem_before, "верный ход не добавил память"
    assert "МАТ В ДВА ХОДА" in player.text
    print("OK  шахматная мини-игра: ошибка стоит здоровья, победа даёт память")

    # таймаут: много неверных ходов в шахматы — время кончается
    player = Player(user_id=555003)
    await player.start()
    await player.press_text("▶️")
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("🚪")
    await player.press_text("🔦")
    await player.press_text("🪜")
    await player.press_text("🪜")
    await player.press_text("🍳")
    await player.press_text("🚶")
    await player.press_text("🚶")
    await player.press_text("♟")
    for _ in range(20):
        if "ОНИ ВОШЛИ ПЕРВЫМИ" in player.text:
            break
        await player.press_text("♛")
        if "ОНИ ВОШЛИ ПЕРВЫМИ" in player.text:
            break
        await player.press_text("🔁")
    assert "ОНИ ВОШЛИ ПЕРВЫМИ" in player.text, "таймаут не сработал"
    assert "концовка 6 из 7" in player.text
    print("OK  таймаут: время вышло — концовка «Они вошли первыми»")

    # коллапс: тёмный коридор + бег по лестнице + неверные ходы
    player = Player(user_id=555004)
    await player.start()
    await player.press_text("▶️")
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("🚪")
    await player.press_text("🌑")
    await player.press_text("🪜")
    await player.press_text("🏃")
    await player.press_text("🚶")
    await player.press_text("🍳")
    await player.press_text("🚶")
    await player.press_text("🚶")
    await player.press_text("♟")
    for _ in range(10):
        if "СЕРДЦЕ" in player.text:
            break
        await player.press_text("♜")
        if "СЕРДЦЕ" in player.text:
            break
        await player.press_text("🔁")
    assert "СЕРДЦЕ" in player.text, "коллапс не сработал"
    assert "концовка 7 из 7" in player.text
    print("OK  коллапс: здоровье кончилось — концовка «Сердце»")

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

    # перезапуск очищает состояние: restart сразу присылает первую сцену
    player = await play(True, True)
    await player.restart()
    assert "ГРИГОРИЙ ПЕТРОВИЧ" in player.text, "после рестарта нет первой сцены"
    assert player.game.hp == 10 and player.game.time == 30 and not player.game.items
    await player.press_text("🔥")
    await player.press_text("⚙️")
    await player.press_text("🧠")
    await player.press_text("🚪")
    await player.press_text("🔦")
    await player.press_text("🪜")
    await player.press_text("🪜")
    await player.press_text("🍳")
    await player.press_text("🚶")
    await player.press_text("🚶")
    await player.press_text("📻")
    await player.press_text("🤫")
    await player.press_text("🚪")
    await player.press_text("🚫")
    assert "концовка 4 из 7" in player.text, "после рестарта остались старые флаги"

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

    # справка, статус и авторы
    await main.cmd_help(player.message)
    assert "7 разных финалов" in player.message.last["text"]
    await main.cmd_status(player.message)
    assert "Здоровье" in player.message.last["text"]
    await main.cmd_credits(player.message)
    assert "Wikimedia" in player.text

    # картинки всех сцен на месте
    missing = [n for n in (NODES[k].image for k in NODES) if n and not media(n)]
    assert not missing, f"нет файлов: {missing}"

    print("\nВсе 7 концовок, механики, рестарт, битые кнопки и ошибки отправки — в порядке.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
