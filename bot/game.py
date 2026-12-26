"""Ход квеста: состояние игрока и сборка экранов.

Вынесено из main.py, чтобы логику можно было проверить без Telegram
(см. tools/check_story.py).
"""

from __future__ import annotations

from story import BLOCK, ENDINGS, NODES, NODE_FLAGS, OPEN, Node, ending, ending_key

ORDER = ["force/open", "force/block", "mind/open", "mind/block"]


class Game:
    """Состояние одного игрока: набор пройденных флагов выборов."""

    def __init__(self) -> None:
        self.flags: set[str] = set()

    def restart(self) -> None:
        self.flags.clear()

    def step(self, node_key: str) -> Node:
        """Переход в сцену с запоминанием её флага."""
        node = NODES[node_key]
        flag = NODE_FLAGS.get(node_key)
        if flag:
            self.flags.add(flag)
        return node

    @staticmethod
    def is_ending(node_key: str) -> bool:
        return NODE_FLAGS.get(node_key) in (OPEN, BLOCK)

    def render_ending(self) -> str:
        key = ending_key(self.flags)
        data = ending(key)
        num = ORDER.index(key) + 1
        return (
            f"<b>{data['title']}</b>\n\n{data['text']}\n\n"
            f"<i>Это концовка {num} из {len(ENDINGS)}. "
            f"Нажми «Пройти заново», чтобы попробовать другой путь.</i>"
        )


def callback(node_key: str, index: int) -> str:
    """payload кнопки: лимит Telegram — 64 байта, поэтому только ключ и индекс."""
    return f"go:{node_key}:{index}"
