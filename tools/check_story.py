"""Проверка сценария и «прогон» всех четырёх прохождений без Telegram.

Запуск:  python tools/check_story.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))
sys.path.insert(0, str(ROOT))

from game import ORDER, Game  # noqa: E402
from story import NODES, check  # noqa: E402

PATHS = {
    "force/open": ["start", "memory", "inspect", "scene_force", "door", "ending_open"],
    "force/block": ["start", "memory", "inspect", "scene_force", "door", "ending_block"],
    "mind/open": ["start", "memory", "inspect", "scene_mind", "door", "ending_open"],
    "mind/block": ["start", "memory", "inspect", "scene_mind", "door", "ending_block"],
}


def walk(game: Game, path: list[str]) -> str:
    for node_key in path:
        game.step(node_key)
    return game.render_ending()


def main() -> int:
    problems = check()
    if problems:
        print("ОШИБКИ СЦЕНАРИЯ:")
        for problem in problems:
            print("  -", problem)
        return 1

    for expected, path in PATHS.items():
        game = Game()
        text = walk(game, path)
        title = text.split("\n", 1)[0]
        num = ORDER.index(expected) + 1
        mark = "OK " if f"концовка {num} из 4" in text else "BAD"
        print(f"{mark} {expected:<12} {title}")

    # проверка всех кнопок: цель существует и текст не пустой (кроме финалов)
    broken = 0
    for name, node in NODES.items():
        if not node.text and not Game.is_ending(name):
            print(f"BAD {name}: пустой текст")
            broken += 1
        for button in node.buttons:
            if button.target not in NODES:
                print(f"BAD {name} -> {button.target}: нет такой сцены")
                broken += 1
    print("\nСценарий в порядке." if not broken else f"\nПроблем: {broken}")
    return 0 if not broken else 1


if __name__ == "__main__":
    sys.exit(main())
