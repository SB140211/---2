"""Проверка сценария и «прогон» всех прохождений без Telegram.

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

TO_DOOR = ["start", "memory", "inspect"]


def path(first: str, final: str) -> list[str]:
    """Короткий путь до выбора в финале (без ловушки)."""
    return [
        *TO_DOOR,
        first,
        "corridor",
        "corridor_light",
        "stairs",
        "upper_hall",
        "kitchen",
        "hallway2",
        "hall2",
        "radio",
        "trap_prep",
        final,
    ]


PATHS = {
    "force/open": path("scene_force", "ending_open"),
    "force/block": path("scene_force", "ending_block"),
    "mind/open": path("scene_mind", "ending_open"),
    "mind/block": path("scene_mind", "ending_block"),
    "trap": [
        *TO_DOOR,
        "scene_mind",
        "corridor",
        "corridor_light",
        "stairs",
        "upper_hall",
        "kitchen",
        "hallway2",
        "shed",
        "hall2",
        "radio",
        "trap_prep",
        "trap_built",
        "door",
        "ending_block",
    ],
}


def walk(game: Game, route: list[str]) -> str:
    for node_key in route:
        shown = game.step(node_key)
        if game.is_ending(shown):
            if shown != node_key:
                raise AssertionError(f"путь оборвался раньше: {shown}")
            break
    return game.render_ending()


def main() -> int:
    problems = check()
    if problems:
        print("ОШИБКИ СЦЕНАРИЯ:")
        for problem in problems:
            print("  -", problem)
        return 1

    total = len(ORDER)
    for expected, route in PATHS.items():
        game = Game()
        text = walk(game, route)
        title = text.split("\n", 1)[0]
        num = ORDER.index(expected) + 1
        mark = "OK " if f"концовка {num} из {total}" in text else "BAD"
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
