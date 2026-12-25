# -*- coding: utf-8 -*-
"""
Тексты режима полного перевода, собранные ПО РЯДАМ обычных, — в заготовку `full_paragraphs_ru.json`.

    python tools/gen_full_rows.py              сухой прогон: что соберётся и какие ряды ещё без русского текста
    python tools/gen_full_rows.py --left 60    первые 60 рядов без текста (по показам)
    python tools/gen_full_rows.py --write      записать в заготовку

Зачем (25.12). Обычный перевод оставляет жаргон английским («Farming Fortune»), и режим обязан показать свой текст.
Описание способности обычного режима складывает `gen_abilities.py` из рядов, и одинаковый ряд стоит у десятков
вещей: «Даёт +{n}☘ Farming Fortune…» с шапкой, без шапки, с хвостом. Переводить целые абзацы — делать одно и то же
сорок раз и сорок раз ошибиться. Поэтому таблица `data/work/full_rows_ru.json` держит пару «ряд обычного перевода →
ряд режима», а инструмент собирает из неё целые абзацы:
  * ряд, который мод оставляет строке сервера («=»), берётся из построчного перевода РЕЖИМА;
  * ряд с латиницей — из таблицы; характеристика сразу после числа подставляется сама (`STATS`); нет ни того,
    ни другого — абзац не собирается (останется обычный) и виден в `--left`;
  * ряд без латиницы — как есть.
Описание не способности (поля `cut` нет) — один ряд целиком.

Готовую запись заготовки, сделанную руками или моделью, инструмент не трогает; свои (`"source": "rows"`) пересобирает.
Дальше: `gen_full_paragraphs.py --write` (86) → `gen_paragraph_rows.py --full --yes` (88).

⚠️ Новый абзац обычного режима без режимной пары возвращает в полный режим английский жаргон: 25.12 сборщик
способностей так ухудшил 210 описаний, 15 279 показов. После `gen_abilities.py` — сюда.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import gen_paragraph_rows as rows_gen  # noqa: E402
from enchant_bodies import FULL_TERMS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "work"
TABLE = WORK / "full_rows_ru.json"
TEXTS = WORK / "full_paragraphs_ru.json"

# Латиница, которой в режиме место: римские числа, аббревиатуры, клавиши, подстановки.
KEPT = re.compile(r"^(?:[IVXLCDM]+|ID|BIN|HOTM|HOTF|XP|AFK|DPS|EHP|NPC|PvP|PVP|HP|SHIFT|Shift|CTRL|Ctrl|Q|F|Hypixel|"
                  r"SkyBlock|Minecraft|MVP|VIP|TNT|n|s|i|k|M|x|Lvl|Lv|MP|GUI|OK|AH|BZ|UI|TPS|FPS|YouTube|Discord|"
                  r"Twitch|Twitter|X|R|C|L|E|U|B|T|S|Mk)$")
WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
COMMAND = re.compile(r"/[a-z]+")                     # «/call», «/reclaim» — команды не переводим
HOLE = re.compile(r"\{n\}")
SIGN = re.compile("[\ue000-\uf8ff❤❈❁☘☠✦✎⚔☯✯⸕⫽ൠ⸎∮❣☣☂✧⚚♨]")


def latin(text: str) -> list[str]:
    """Английские слова ряда, которым в режиме не место."""
    text = COMMAND.sub(" ", re.sub(r"@[a-z_.]+", " ", re.sub("§.", "", text)))
    # «I-V», «AFK-неуязвимость», «Shift-клик»: слово с дефисом — по частям
    return [w for w in WORD.findall(text) if not all(KEPT.match(x) for x in w.split("-") if x)]


# «Даёт +{n}<знак> Fig Fortune» → «… Удачи инжира»: после числа характеристика всегда в родительном падеже,
# поэтому подставляется без человека. Всё остальное — только таблицей.
STATS = {**FULL_TERMS, "Fishing Speed": "Скорости рыбалки", "Hunting Fortune": "Удачи охотника", "Ore Fortune": "Удачи руды",
         "Hunting Wisdom": "Мудрости охотника", "Alchemy Wisdom": "Мудрости алхимика", "Enchanting Wisdom": "Мудрости зачарователя",
         "Taming Wisdom": "Мудрости укротителя", "Treasure Chance": "Шанса сокровищ", "Charm Chance": "Шанса очарования",
         "Mining Spread": "Разброса добычи", "Gemstone Spread": "Разброса самоцветов", "Rift Damage": "Урона Разлома",
         "Cold Resistance": "Сопротивления холоду", "Heat Resistance": "Сопротивления жаре", "Trophy Chance": "Шанса трофея",
         "Pressure Resistance": "Сопротивления давлению", "Pet Luck": "Удачи питомцев", "Fig Fortune": "Удачи инжира",
         "Mangrove Fortune": "Удачи мангра", "Tracking": "Отслеживания"}
STAT = re.compile(r"(\{n\}%?(?:§.)* ?(?:§.)*" + SIGN.pattern + r"? ?(?:§.)*)(" +
                  "|".join(sorted(map(re.escape, STATS), key=len, reverse=True)) + r")(?![A-Za-z])")


SEC = re.compile("§.")


def with_stats(text: str) -> str:
    """Ряд с характеристиками после чисел по-русски."""
    return STAT.sub(lambda m: m.group(1) + STATS[m.group(2)], text)


def visible(text: str) -> str:
    return re.sub("[\ue000-\uf8ff]", lambda m: f"<{ord(m.group()) - 0xe000:02x}>", str(text))


def rows_of(para: dict, won: dict[str, str], table: dict[str, str] | None = None) -> list[tuple[int, bool, str]] | None:
    """Ряды обычного перевода: [(число слов ключа, строка сервера?, текст)]; без разреза — один ряд."""
    whole = won.get(para["text"]) if para.get("ru") else para.get("ru_held")
    if not whole:
        return None
    if para.get("cut") and para.get("rows"):
        got, _ = rows_gen.cut_known(para, whole, *rows_gen.ranges_of(para))
        if got:
            marked = with_codes(whole, [part.lstrip("=") for _, part in got])
            return [(size, part.startswith("="), text) for (size, part), text in zip(got, marked)]
    size, head = len(para["text"].split()), str(para["lines"][0]).strip()
    # Обычный перевод оставил заголовок сервера как есть («Fig Sharpening I (Foraging) Даёт…»): имя атрибута или
    # зачарования. Это строка сервера, и в режиме её переводит построчный словарь.
    if len(para["lines"]) > 1 and latin(head) and len(head.split()) < size and whole not in (table or {}):
        end = head_end(whole, head)
        if end:
            rest = re.sub(r"^((?:§.)*)\s+", r"\1", whole[end:].strip())      # «§7 Даёт» → «§7Даёт»: пробел ставит стык
            return [(len(head.split()), True, whole[:end]), (size - len(head.split()), False, rest)]
    return [(size, False, whole)]


def spots(text: str) -> tuple[str, list[int]]:
    """Видимые знаки размеченного текста и место каждого в нём."""
    where, at = [], 0
    while at < len(text):
        if text[at] == "§":
            at += 2
            continue
        where.append(at)
        at += 1
    return "".join(text[i] for i in where), where


def with_codes(whole: str, parts: list[str]) -> list[str]:
    """
    Ряды вместе с цветом, который у них в целом переводе.

    Разрез хранит строку сервера («=») без кодов: на экране её красит сервер. Но если ряды и так не слипаются,
    записи по рядам нет, мод показывает целый текст — и «Перезарядка: 360 с» выходила серой целиком (25.12).
    """
    shown, where = spots(whole)
    out, start = [], 0
    for part in parts:
        piece = SEC.sub("", part).strip()
        found = shown.find(piece, start) if piece else -1
        if found < 0:
            out.append(part)
            continue
        start, begin = found + len(piece), where[found]
        while begin >= 2 and whole[begin - 2] == "§":
            begin -= 2
        raw = whole[begin:where[start - 1] + 1]
        if not raw.startswith("§"):                     # цвет начался раньше ряда
            raw = "".join(re.findall("§.", whole[:begin])[-1:]) + raw
        out.append(raw)
    return out


def recoloured(marked: str, shown: str) -> str:
    """Строка режима цветами обычного ряда: общие начало и хвост («: {n} с») — как там, середина — цветом, что шёл следом."""
    if "§" in shown:
        return shown
    plain, where = spots(marked)
    if plain == shown:
        return marked
    where.append(len(marked))
    limit = min(len(plain), len(shown))
    head = 0
    while head < limit and plain[head] == shown[head]:
        head += 1
    while head and shown[head - 1].isalnum() and (shown[head:head + 1].isalnum() or plain[head:head + 1].isalnum()):
        head -= 1                                       # режем только между словами
    tail = 0
    while tail < limit - head and plain[-1 - tail] == shown[-1 - tail]:
        tail += 1
    while tail and (shown[-tail].isalnum() and (shown[-tail - 1:-tail] or " ").isalnum() or shown[-tail] == " "):
        tail -= 1
    begin = where[len(plain) - tail]
    while tail and begin >= 2 and marked[begin - 2] == "§":
        begin -= 2
    return marked[:where[head]] + shown[head:len(shown) - tail] + (marked[begin:] if tail else "")


def head_end(whole: str, head: str) -> int:
    """Где в размеченном переводе кончается заголовок, стоящий дословно; 0 — перевод начинается не с него."""
    at = seen = 0
    while at < len(whole) and seen < len(head):
        if whole[at] == "§":
            at += 2
        elif whole[at] == head[seen]:
            at, seen = at + 1, seen + 1
        else:
            return 0
    return at if seen == len(head) and re.match(r"(?:§.)*\s", whole[at:]) else 0


def same_marks(one: str, two: str) -> bool:
    """Дырок и значков поровну: иначе мод подставит число не туда или перевод не найдётся."""
    return len(HOLE.findall(one)) == len(HOLE.findall(two)) and sorted(SIGN.findall(one)) == sorted(SIGN.findall(two))


def main() -> int:
    parser = argparse.ArgumentParser(description="Тексты режима полного перевода из рядов")
    parser.add_argument("--write", action="store_true", help="записать в заготовку режима")
    parser.add_argument("--left", type=int, default=0, metavar="N", help="показать N рядов без русского текста")
    args = parser.parse_args()

    table = json.loads(TABLE.read_text(encoding="utf-8"))["rows"]
    data = json.loads(TEXTS.read_text(encoding="utf-8"))
    ready = data["rows"]
    won = rows_gen.winning_paragraphs()
    corpus = json.loads((WORK / "paragraphs.json").read_text(encoding="utf-8"))["paragraphs"]

    bad = [f"{visible(a)[:110]}  →  {visible(b)[:110]}" for a, b in table.items() if not same_marks(a, b)]
    if bad:
        print(f"⚠️ в таблице {len(bad)} рядов, где число дырок или значков не то:")
        print("\n".join("   " + x for x in bad[:20]))
        return 1

    todo, asks = [], set()
    used: set[str] = set()
    left: collections.Counter = collections.Counter()
    for para in corpus:
        key = para["text"]
        was = ready.get(key) or {}
        if "{s}" in key or "{x}" in key or was.get("done") and was.get("source") != "rows":
            continue
        rows = rows_of(para, won, table)
        if not rows:
            continue
        needs = [text for _, own, text in rows if not own and (text in table or latin(text))]
        used.update(x for x in needs if x in table)
        missing = [x for x in needs if x not in table and latin(with_stats(x))]
        for text in missing:
            left[text] += para.get("count") or 1
        if missing or not needs and not (len(rows) == 2 and rows[0][1] and not para.get("cut")):
            continue
        todo.append((para, rows))
        at = 0
        for size, own, _text in rows:
            lines, took = [], 0
            while took < size:
                lines.append(str(para["lines"][at]).strip())
                took += len(lines[-1].split())
                at += 1
            if own and len(lines) == 1:
                asks.add(lines[0])
    print(f"рядов в таблице: {len(table)}, из них ни к чему не подошли: {len(set(table) - used)}")
    filled = {line: rows_gen.flat(rows_gen.fill_marks(line)[0]) for line in asks}
    by_line = rows_gen.line_lookups(list(filled.values()), full=True)
    if by_line is None:
        return 1

    made, views = {}, 0
    for para, rows in todo:
        parts, cut, at = [], [], 0
        for size, own, text in rows:
            first, took = at, 0
            while took < size:
                took += len(str(para["lines"][at]).split())
                at += 1
            if own and at - first == 1:
                shown = by_line.get(filled[str(para["lines"][first]).strip()])
                shown = rows_gen.unmark(shown) if shown else None
                # построчный перевод режима берём, только если дырки в нём те же: ряд «=» мод ищет в целом тексте
                if shown and same_marks(text, shown):
                    text = recoloured(text, shown)
            elif not own:
                text = table[text] if text in table else with_stats(text)
            parts.append(text)
            cut.append(len(rows_gen.flat(text).split()))
        whole = " ".join(parts)
        if whole == " ".join(text for _, _, text in rows):
            continue                                    # сказать нечего сверх обычного перевода
        if not same_marks(para["text"], whole) and same_marks(para["text"], " ".join(t for _, _, t in rows)):
            print("⚠️ дырки или значки разошлись с ключом:", visible(para["text"])[:160])
            continue
        made[para["text"]] = {"ru": whole, "base": won.get(para["text"]) if para.get("ru") else para["ru_held"],
                              "terms": [], "live": para.get("live") or 0, "done": True, "source": "rows"}
        if len(rows) > 1:
            made[para["text"]]["cut"] = cut
        views += para.get("count") or 1

    old = {k for k, row in ready.items() if row.get("source") == "rows"}
    changed = sum(1 for k in old & set(made) if ready[k]["ru"] != made[k]["ru"])
    print(f"абзацев собрано: {len(made)}, показов {views}; было своих {len(old)}, "
          f"новых {len(set(made) - old)}, изменятся {changed}, уйдут {len(old - set(made))}")
    print(f"рядов без русского текста: {len(left)}, показов {sum(left.values())}")
    for text, count in left.most_common(args.left):
        print(f"  {count:6}  {visible(text)}")
    if not args.write:
        print("сухой прогон. Записать: --write")
        return 0
    for key in old - set(made):
        del ready[key]
    ready.update(made)
    TEXTS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"записано: {TEXTS.relative_to(ROOT)} — строк {len(ready)}. Дальше gen_full_paragraphs.py --write, "
          f"gen_paragraph_rows.py --full --yes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
