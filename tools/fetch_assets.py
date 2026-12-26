"""Скачивает фото и звуки для квеста «Железный дед» с Wikimedia Commons.

Файлы там под свободными лицензиями (CC0 / CC BY / CC BY-SA), поэтому их можно
использовать в учебном проекте. Скрипт кладёт материалы в media/ и заново
пишет media/CREDITS.md с авторами и лицензиями (это требование CC BY / CC BY-SA).

Запуск:  python tools/fetch_assets.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "QuestBot/1.0 (educational school project)"}
ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "media"

# имя файла -> (название на Commons, ширина превью)
IMAGES = {
    "gym.jpg": ("File:10 Wrestling gym (Poly Haven).jpg", 1280),
    "barbell.jpg": ("File:Barbell.jpg", 1280),
    "door.jpg": (
        "File:Detail of Door in Old City - Gaziantep (Antep) - Turkey (5768978976) (2).jpg",
        1280,
    ),
    "cat.jpg": ("File:Black cat sitting on concrete stairs.jpg", 1280),
}

# имя файла -> (название на Commons, сколько секунд оставить)
SOUNDS = {
    "heartbeat.ogg": ("File:Heartbeat mitral valve 150 bpm.ogg", 11),
    "metal.ogg": ("File:Metal Clanging Noises.ogg", 6),
}


def api(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    last_error = "неизвестная ошибка"
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.load(r)
            # Commons умеет отвечать 200 с описанием ошибки (например, при лимите запросов)
            if "error" in data:
                last_error = str(data["error"].get("info") or data["error"])
                time.sleep(6 * (attempt + 1))
                continue
            return data
        except urllib.error.HTTPError as e:
            last_error = f"HTTP {e.code}"
            if e.code != 429:
                raise
            time.sleep(6 * (attempt + 1))
    raise RuntimeError(f"Wikimedia недоступен: {last_error}")


def strip_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", "", value or "").strip()
    return re.sub(r"\s+", " ", text) or "неизвестен"


def info(title: str, width: int | None = None) -> dict:
    params = {
        "action": "query",
        "format": "json",
        "titles": title,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
    }
    if width:
        params["iiurlwidth"] = str(width)
    data = api(params)
    page = next(iter(data["query"]["pages"].values()))
    if page.get("missing") is not None:
        raise RuntimeError(f"файл не найден на Commons: {title}")
    raw = page["imageinfo"][0]
    meta = raw.get("extmetadata") or {}
    return {
        "title": title,
        "url": raw.get("thumburl") or raw["url"],
        "license": (meta.get("LicenseShortName") or {}).get("value", "?"),
        "artist": strip_html((meta.get("Artist") or {}).get("value", "")),
        "page": raw.get("descriptionurl", ""),
    }


def download(url: str, dest: Path) -> bool:
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
            return dest.stat().st_size > 1024
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return False
            time.sleep(6 * (attempt + 1))
        except OSError:
            time.sleep(3)
    return False


def ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    return imageio_ffmpeg.get_ffmpeg_exe()


def trim(source: Path, dest: Path, seconds: int) -> bool:
    """Обрезает звук и перекодирует в OGG/Opus mono — формат голосовых Telegram.

    Именно голосовые сообщения (sendVoice) Telegram включает автоматически;
    обычный аудиофайл игроку пришлось бы запускать вручную.
    """
    exe = ffmpeg()
    if not exe:
        print("    ffmpeg не найден — звук копируется без обработки")
        shutil.copyfile(source, dest)
        return True
    fade_out = max(seconds - 1.5, 0.5)
    filters = f"volume=1.4,afade=t=in:st=0:d=1,afade=t=out:st={fade_out}:d=1.5"
    cmd = [
        exe, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-t", str(seconds),
        "-af", filters,
        "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "48k",
        str(dest),
    ]
    return subprocess.run(cmd, capture_output=True).returncode == 0


def write_credits(rows: list[dict]) -> None:
    lines = [
        "# Источники медиа",
        "",
        "Все файлы взяты с [Wikimedia Commons](https://commons.wikimedia.org) под свободными",
        "лицензиями. Для лицензий CC BY / CC BY-SA указание автора и лицензии обязательно —",
        "поэтому список продублирован в боте командой `/credits`.",
        "",
        "| Файл | Автор | Лицензия | Оригинал |",
        "|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| `{row['file']}` | {row['artist']} | {row['license']} | {row['page']} |")
    lines += ["", "Пересобрать всё заново: `python tools/fetch_assets.py`", ""]
    (MEDIA / "CREDITS.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    MEDIA.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    problems: list[str] = []

    print("Изображения:")
    for name, (title, width) in IMAGES.items():
        dest = MEDIA / name
        try:
            meta = info(title, width)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{name}: {e}")
            continue
        if dest.exists() and dest.stat().st_size > 1024:
            print(f"  = {name} уже есть")
        elif download(meta["url"], dest):
            print(f"  + {name}  ({meta['license']})")
        else:
            problems.append(f"{name}: не скачался")
            continue
        rows.append({**meta, "file": name})
        time.sleep(1.5)

    print("Звуки:")
    for name, (title, seconds) in SOUNDS.items():
        dest = MEDIA / name
        try:
            meta = info(title)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{name}: {e}")
            continue
        if dest.exists() and dest.stat().st_size > 1024:
            print(f"  = {name} уже есть")
        else:
            tmp = MEDIA / (name + ".src")
            if download(meta["url"], tmp) and trim(tmp, dest, seconds):
                print(f"  + {name}  ({meta['license']}, {seconds} с)")
            else:
                problems.append(f"{name}: не скачался")
                tmp.unlink(missing_ok=True)
                continue
            tmp.unlink(missing_ok=True)
        rows.append({**meta, "file": name})
        time.sleep(1.5)

    if rows:
        write_credits(rows)
    if problems:
        print("Не получилось добрать:")
        for problem in problems:
            print("  -", problem)
        return 1
    print("Готово: все файлы на месте, CREDITS.md обновлён.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
