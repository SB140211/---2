"""Ход квеста: состояние игрока и сборка экранов.

Вынесено из main.py, чтобы логику можно было проверить без Telegram
(см. tools/check_story.py).

Механики состояния:
  * hp        — здоровье, 0..MAX_HP; при нуле наступает концовка «collapse»;
  * memory    — память, 0..MAX_MEMORY; влияет на текст и финал;
  * time      — минуты до прихода грабителей; каждый шаг −1, при нуле «timeout»;
  * items     — инвентарь; кнопки с needs показываются, только если предмет есть;
  * flags     — сделанные выборы для выбора концовки.
"""

from __future__ import annotations

from story import (
    BLOCK,
    COLLAPSE,
    ENDINGS,
    NODES,
    NODE_FLAGS,
    OPEN,
    TIMEOUT,
    TRAP,
    Node,
    ending,
    ending_key,
)

ORDER = ["force/open", "force/block", "mind/open", "mind/block", "trap", "timeout", "collapse"]

MAX_HP = 10
MAX_MEMORY = 5
START_TIME = 30


class Game:
    """Состояние одного игрока."""

    def __init__(self) -> None:
        self.flags: set[str] = set()
        self.items: set[str] = set()
        self.hp = MAX_HP
        self.memory = 0
        self.time = START_TIME

    def restart(self) -> None:
        self.flags.clear()
        self.items.clear()
        self.hp = MAX_HP
        self.memory = 0
        self.time = START_TIME

    def step(self, node_key: str) -> str:
        """Переход в сцену: применяет эффекты и возвращает реальный ключ сцены.

        Если по пути кончилось время или здоровье, возвращается ключ
        соответствующей финальной сцены.
        """
        node = NODES[node_key]

        flag = NODE_FLAGS.get(node_key)
        if flag:
            self.flags.add(flag)

        self.hp = max(0, min(MAX_HP, self.hp + node.hp))
        self.memory = max(0, min(MAX_MEMORY, self.memory + node.memory))
        self.time += node.minutes
        if node.item:
            self.items.add(node.item)

        if self.is_ending(node_key):
            return node_key

        self.time -= 1

        if self.hp <= 0:
            self.flags.add(COLLAPSE)
            return "ending_collapse"
        if self.time <= 0:
            self.flags.add(TIMEOUT)
            return "ending_timeout"
        return node_key

    @staticmethod
    def is_ending(node_key: str) -> bool:
        return NODE_FLAGS.get(node_key) in (OPEN, BLOCK, TIMEOUT, COLLAPSE)

    def render_ending(self) -> str:
        key = ending_key(self.flags)
        data = ending(key)
        num = ORDER.index(key) + 1
        return (
            f"<b>{data['title']}</b>\n\n{data['text']}\n\n"
            f"<i>Это концовка {num} из {len(ENDINGS)}. "
            f"Нажми «Пройти заново», чтобы попробовать другой путь.</i>"
        )

    def status(self) -> str:
        """Короткая строка состояния, которая добавляется под каждым экраном."""
        inventory = ", ".join(sorted(self.items)) or "пусто"
        return (
            f"❤️ Здоровье {self.hp}/{MAX_HP} · "
            f"🧠 Память {self.memory}/{MAX_MEMORY} · "
            f"⏳ {max(0, self.time)} мин до прихода · "
            f"🎒 {inventory}"
        )


def callback(node_key: str, index: int) -> str:
    """payload кнопки: лимит Telegram — 64 байта, поэтому только ключ и индекс."""
    return f"go:{node_key}:{index}"
