# -*- coding: utf-8 -*-
"""
Описание зачарования под строкой «Оригинал» — из готовых переводов.

Беда (24.12, живой дамп игрока). Книги зачарований в меню Hypixel — это «написанная
книга», и клиент сам дописывает под именем её поколение: `book.generation.0`,
«Оригинал» в русском клиенте, «Original» в английском. Пустой строки после неё нет,
мод клеит её к описанию, и ключ «Оригинал Increases…» не совпадает ни с чем: 40
описаний на экране были английскими при 38 готовых переводах.

Берём переведённые абзацы корпуса «Имя V / описание», срезаем заголовок и кладём
описание под обоими вариантами строки в `40-lore.json` → `paragraphs`. Уже
лежащее не трогаем.

  python tools/gen_book_lines.py          сторож: чего не хватает (красный, если есть)
  python tools/gen_book_lines.py --yes    дописать
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"
PACK = PACKS / "40-lore.json"
CORPUS = ROOT / "data" / "work" / "paragraphs.json"
HEADS = ("Оригинал", "Original")
HEAD = re.compile(r"([A-Z][A-Za-z' -]+ [IVXL]+) (.+)$", re.S)
RU = re.compile(r"((?:§.)*)(.+? [IVXL]+)((?:§.)*) ?(.+)$", re.S)
# второе зачарование внутри, хвосты осколков, атрибутов и требований — не описание книги
OTHER = re.compile(r"(?:^|[.!)] )[A-Z][A-Za-z' -]+ [IVXL]+ [A-Z]|SHARD|Your Attribute|Requires|Sources:")
LONGEST = 520


def body_of(text: str, lines: list, ru: str) -> tuple[str, str] | None:
    """(описание, его перевод) или None: абзац не «имя зачарования + описание»."""
    m = HEAD.match(text)
    if not m or len(text) > LONGEST or not lines or str(lines[0]).strip() != m[1] or OTHER.search(m[2]):
        return None
    k = RU.match(ru)
    if not k or len(k[4]) < 8 or k[4].count("{n}") != m[2].count("{n}"):
        return None
    return m[2], ("§7" if "§" in ru and not k[4].startswith("§") else "") + k[4]


def wanted() -> dict[str, str]:
    rows = json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]
    done = {p["text"] for p in rows if p.get("ru")}
    bodies: dict[str, str] = {}
    for p in sorted((p for p in rows if p.get("ru")), key=lambda p: -int(p.get("count") or 1)):
        got = body_of(p["text"], p.get("lines") or [], p["ru"])
        if got:
            bodies.setdefault(*got)
    return {f"{h} {b}": ("§7Оригинал " if "§" in ru else "Оригинал ") + ru
            for b, ru in bodies.items() for h in HEADS if f"{h} {b}" not in done}


def selftest() -> int:
    cases = [
        ("Smite V Deals more.", ["Smite V", "Deals more."], "§7§9Кара V§7 Наносит больше.", ("Deals more.", "§7Наносит больше.")),
        ("Smite V Deals more.", ["Smite V Deals", "more."], "Кара V Наносит больше.", None),          # заголовок не своей строкой
        ("Growth V Grants a. Smite V Deals b.", ["Growth V", "Grants a."], "Рост V А. Кара V Б.", None),  # два зачарования
        ("Smite V Deals {n}.", ["Smite V", "Deals {n}."], "Кара V Наносит больше.", None),            # потеряна дырка
    ]
    bad = [c for c in cases if body_of(*c[:3]) != c[3]]
    print(f"подсадка: {len(cases)} случаев, не сошлось {len(bad)}")
    return len(bad)


def main() -> int:
    if selftest():
        return 1
    raw = PACK.read_bytes().decode("utf-8")
    pack = json.loads(raw)
    nl = "\r\n" if "\r\n" in raw else "\n"
    want = wanted()
    fresh = {k: v for k, v in want.items() if k not in pack["paragraphs"]}
    print(f"описаний под строкой книги: {len(want)}, в словаре нет {len(fresh)}")
    for k, v in list(fresh.items())[:5]:
        print(f"   {k[:80]} => {v[:80]}")
    if fresh and "--yes" in sys.argv:
        pack["paragraphs"].update(fresh)
        PACK.write_bytes((json.dumps(pack, ensure_ascii=False, indent=1).replace("\n", nl)
                          + (nl if raw.endswith("\n") else "")).encode("utf-8"))
        print("записано")
        fresh = {}
    print(f"СЛОМАНО: {len(fresh)}" + (" — python tools/gen_book_lines.py --yes" if fresh else " — все описания на месте"))
    return 1 if fresh else 0


if __name__ == "__main__":
    raise SystemExit(main())
