# -*- coding: utf-8 -*-
"""Где в дампе стоит ТЕКСТ, НАБРАННЫЙ ИГРОКОМ: семьи строк с разным текстом в кавычках.

    python tools/typed_shapes.py             семьи от 3 разных значений
    python tools/typed_shapes.py --min 2     порог ниже
    python tools/typed_shapes.py --all       и те, что признак уже знает

Зачем (16.12). В релиз 0.2.41 уехал купленный абзац «Could not find any Bestiary
mobs matching the query '<ник>'.»: запросом игрока был чужой ник. Сторож ников
теперь знает такие формы (`check_nicknames.TYPED`), но список форм — закрытый:
новая форма сервера («Search results for "…"») пройдёт мимо, пока её не впишут.
Этот инструмент и показывает, чего в списке не хватает.

Как считает. Содержимое кавычек заменяется на <Q>; строки с одинаковым остатком —
семья. Много РАЗНЫХ значений на одном месте — значит, туда что-то подставляется:
либо ввод игрока, либо имя из игры. Различить их может только человек, поэтому
инструмент ничего не правит и сборку не роняет:

  ввод игрока    «To Auctions: "wise dragon"», «"sack" Recipes»   -> в TYPED и правило с захватом
  имя из игры    «Your "Box" Attributes are…», «What starts with: 'A'?»   -> ничего не делать

Вторая мера (16.12, вечер) — СТРОЧНОЕ СЛОВО НА МЕСТЕ ИМЕНИ. Имя набора участка
сада игрок придумывает сам, и кавычек вокруг него нет: «Preset: my pumpkins»,
«You are pasting the melonrows preset on Plot…». Обе формы первая мера
пропустила, нашлись случайно (`rule_mix` и разбор семей абзацев). Признак: есть
большая семья «… X …» (на этом месте заглавное имя из игры: Wheat, Carrot), и
есть тексты, которые отличаются от неё ровно одним строчным словом на том же
месте. Имена игры строчными не пишутся — строчное там набрал человек.

Источники: корпус абзацев (`paragraphs.json`) и очередь строк (`from_game.json`).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_nicknames  # noqa: E402
from gen_paragraph_templates import family  # noqa: E402  — тот же скелет, что делит семьи абзацев

WORK = ROOT / "data" / "work"
# одинарная кавычка — только как кавычка, а не апостроф внутри слова («Jacob's»)
SINGLE = re.compile(r"(?<![A-Za-z0-9])'([^']{1,60})'(?![A-Za-z])")
DOUBLE = re.compile(r"\"([^\"]{1,60})\"")


# Семьи, которые уже СМОТРЕЛИ ГЛАЗАМИ и признали текстом игры (начало формы).
# Список исключений — то место, где решение записано: без него инструмент
# показывал бы одни и те же три строки вечно, и на новую никто бы не глянул.
GAME_TEXT = (
    'Your "<Q>" Attributes are',      # 16.12: семья атрибутов — Box, Bucket, Echo
    "What starts with: '<Q>'?",       # 16.12: загадка NPC, буква алфавита
)


def shape(text: str) -> tuple[str, list[str]]:
    values = SINGLE.findall(text) + DOUBLE.findall(text)
    return DOUBLE.sub('"<Q>"', SINGLE.sub("'<Q>'", text)), values


def families(texts: list[tuple[str, bool]]) -> list[tuple[str, int, set[str], int, bool]]:
    """(форма, записей, значения, из них с переводом, знает ли признак)."""
    found: dict[str, list] = collections.defaultdict(lambda: [0, set(), 0, False])
    for text, translated in texts:
        form, values = shape(text)
        if not values:
            continue
        item = found[form[:150]]
        item[0] += 1
        item[1].update(values)
        item[2] += 1 if translated else 0
        item[3] = item[3] or bool(check_nicknames.typed_text(text))
    rows = [(form, n, values, done, known) for form, (n, values, done, known) in found.items()]
    return sorted(rows, key=lambda row: -len(row[2]))


# Строчное слово в скелете: не дырка, не обрывок с апострофом, от трёх букв.
LOWER = re.compile(r"(?<![\w'’{])[a-z]{3,}(?![\w'’}])")
# Длиннее — проза, а не подпись с именем: там строчных слов десятки, и каждое
# пришлось бы примерять (корпус — 277 тысяч абзацев).
SLOT_LIMIT = 110
# Семьи, которые СМОТРЕЛИ ГЛАЗАМИ: слово на месте имени — текст игры (начало скелета).
GAME_SLOTS: tuple[str, ...] = (
)


def row_is_game(skeleton: str) -> bool:
    return bool(GAME_SLOTS) and skeleton.startswith(GAME_SLOTS)


def lowercase_slots(texts: list[tuple[str, bool]], big: int) -> list[tuple[str, set[str], str, int, bool]]:
    """(скелет семьи, строчные слова на месте имени, пример, из них с переводом, знает ли признак)."""
    skeletons = [(family(text), text, translated) for text, translated in texts if len(text) <= SLOT_LIMIT]
    size = collections.Counter(skel for skel, _text, _done in skeletons)
    found: dict[str, list] = collections.defaultdict(lambda: [set(), "", 0, False])
    for skel, text, translated in skeletons:
        for word in LOWER.finditer(skel):
            wider = skel[:word.start()] + "X" + skel[word.end():]
            wider = re.sub(r"\s+", " ", re.sub(r"(X[\s,]*)+", "X ", wider)).strip()
            if wider == skel or size.get(wider, 0) < big:
                continue
            item = found[wider]
            item[0].add(word.group())
            item[1] = item[1] or text
            item[2] += 1 if translated else 0
            item[3] = item[3] or bool(check_nicknames.typed_text(text))
    rows = [(skel, words, example, done, known) for skel, (words, example, done, known) in found.items()]
    return sorted(rows, key=lambda row: -len(row[1]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min", type=int, default=3, help="сколько разных значений считать семьёй")
    ap.add_argument("--all", action="store_true", help="показать и формы, которые признак уже знает")
    ap.add_argument("--big", type=int, default=5,
                    help="сколько записей с заглавным именем делает семью (вторая мера)")
    args = ap.parse_args()

    corpus = json.loads((WORK / "paragraphs.json").read_text(encoding="utf-8"))["paragraphs"]
    queue = json.loads((WORK / "from_game.json").read_text(encoding="utf-8"))
    exact = queue.get("exact") or {}
    sources = (
        ("корпус абзацев", [(str(r.get("text") or ""), bool(r.get("ru"))) for r in corpus]),
        ("очередь строк", [(k, bool(v) and v != k) for k, v in exact.items()]),
    )
    candidates = 0
    for title, texts in sources:
        rows = [row for row in families(texts) if len(row[2]) >= args.min]
        known = [row for row in rows if row[4]]
        game = [row for row in rows if not row[4] and row[0].startswith(GAME_TEXT)]
        fresh = [row for row in rows if not row[4] and not row[0].startswith(GAME_TEXT)]
        candidates += len(fresh)
        print(f"=== {title}: записей {len(texts)}, семей с {args.min}+ значениями в кавычках {len(rows)}"
              f" (признак знает {len(known)}, текст игры {len(game)}) ===")
        for form, n, values, done, is_known in (rows if args.all else fresh):
            mark = ("в признаке" if is_known
                    else "текст игры" if form.startswith(GAME_TEXT) else "КАНДИДАТ  ")
            sample = ", ".join(sorted(values)[:3])
            print(f"  {mark} {len(values):4d} знач., {n:4d} зап., с переводом {done:3d}  {form[:100]}")
            print(f"             напр.: {sample[:110]}")
    for title, texts in sources:
        rows = [row for row in lowercase_slots(texts, args.big) if len(row[1]) >= args.min]
        known = [row for row in rows if row[4]]
        game = [row for row in rows if not row[4] and row[0].startswith(GAME_SLOTS)] if GAME_SLOTS else []
        fresh = [row for row in rows if not row[4] and row not in game]
        candidates += len(fresh)
        print(f"=== {title}: семей, где на месте имени стоит строчное слово ({args.min}+ разных): {len(rows)}"
              f" (признак знает {len(known)}, текст игры {len(game)}) ===")
        for skel, words, example, done, is_known in (rows if args.all else fresh):
            mark = "в признаке" if is_known else "текст игры" if row_is_game(skel) else "КАНДИДАТ  "
            print(f"  {mark} {len(words):4d} слов, с переводом {done:3d}  {skel[:100]}")
            print(f"             слова: {', '.join(sorted(words)[:8])[:110]}")
            print(f"             напр.: {example[:110]}")
    print()
    if candidates:
        print(f"кандидатов: {candidates} — смотреть глазами: ввод игрока (вписать форму в"
              f" check_nicknames.TYPED и закрыть правилом) или имя из игры (ничего не делать)")
    else:
        print("кандидатов нет: все семьи с кавычками и со строчным словом на месте имени признак уже знает")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
