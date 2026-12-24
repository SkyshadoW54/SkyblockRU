# -*- coding: utf-8 -*-
"""
ЗАГОЛОВОК АБЗАЦА — СВОЕЙ СТРОКОЙ: «Бонус полного комплекта: Имя (4/4)», а описание ниже.

Зачем (24.12, снимок игрока — пояс Mithril Belt). У Hypixel «Full Set Bonus: Dwarf Wannabe (4/4)»
стоит отдельной строкой, а у нас вышло «Бонус полного комплекта: Dwarf / Wannabe (4/4) Даёт +30
Mining…». Заголовок отделялся, только если его текст в переводе абзаца совпал с построчным
переводом той же строки; имя бонуса они часто пишут по-разному. Теперь границу ищет
`core/HeadLine.java` — по строке сервера. Ошибка тут не выглядит ошибкой (текст верный), поэтому
сверяется ВЫВОД настоящей Java, оба режима:

  механика   подсадка: свои абзацы «Zzz…» — что обязано отделиться и что отделять нельзя;
  корпус     каждый абзац с «… Bonus: …»: заголовок целиком на одной строке, без описания,
             подпись — одна на весь мод («Бонус полного комплекта», а не «Бонус набора»);
  дамп       подсказки с настоящими цветами: заголовок другого цвета, чем описание,
             не делит с ним строку.

⚠️ Чего НЕ видит: строки, которые мод не склеивал (там заголовок и так своей строкой), и
заголовок, который сам перевод вплёл в предложение («Автоматоны с магнитным носом роняют…»).

    python tools/check_head_lines.py                     сторож (≈20 с)
    python tools/check_head_lines.py --classes <папка>   другие классы (как было до правки)
    python tools/check_head_lines.py --show 40           больше примеров
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_drawn_colors as cd  # noqa: E402
import paragraph_layout as pl  # noqa: E402
import status  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CODE = re.compile("§.")
BONUS = re.compile(r"(?:Full Set|\d+-Piece Set|Tiered|Piece|Extra) Bonus: \S.*")   # HeadLine.BONUS
COUNTER = re.compile(r"\(\d+/\d+\)$")
# подпись — одна на весь мод; другая («Бонус набора: …») читается как другой бонус
LABEL = re.compile(r"^\W{0,3}(?:Бонус полного комплекта|Бонус комплекта из \d+ частей|"
                   r"Ступенчатый бонус|Бонус части|Доп\. бонус): (.+)$")
ANY_LABEL = re.compile(r"^\W{0,3}(?:Доп\. |Ступенчатый )?бонус[^:.]{0,40}: ", re.I)
MODES = ("plain", "full")


def text(pieces) -> str:
    return CODE.sub("", "".join(t for _, t in pieces)).strip()


def size_of(pieces) -> int:
    """Значимых знаков в строке вывода; §-коды внутри куска (двухцветное имя) — не знаки."""
    return len(re.sub(r"\s+", "", CODE.sub("", "".join(t for _, t in pieces))))


def new_phrase(line: str) -> bool:
    """Начинает ли текст новую фразу — как `HeadLine.newPhrase`."""
    line = line.strip()
    return bool(line) and not line[0].islower() and line[0] not in ",.;:)!?%"


def head_end(want: list) -> int:
    """Сколько значимых знаков занимает первый цвет разметки; 0 — заголовка в ней нет."""
    glyphs = cd.glyphs(want)
    if not glyphs or glyphs[0][0] in ("-", "gray", "dark_gray"):
        return 0
    size = next((i for i, (color, _) in enumerate(glyphs) if color != glyphs[0][0]), 0)
    rest = "".join(ch for _, ch in glyphs[size:])
    head = "".join(ch for _, ch in glyphs[:size])
    if re.search(r"[.!?…][А-ЯЁA-Z]", head) and not re.search(r"[.!?…][\"'»)]*$", head):
        return 0                             # цвет сменился посреди фразы: «…можно вернуть! Используй /reclaim»
    return size if size and new_phrase(rest) else 0


def tone_ends(want: list) -> set[int]:
    """Где в разметке меняется цвет — в значимых знаках от начала."""
    glyphs = cd.glyphs(want)
    return {i for i in range(1, len(glyphs)) if glyphs[i][0] != glyphs[i - 1][0]}


def ends_at(got: list, count: int) -> bool:
    """Кончается ли какая-нибудь строка вывода ровно на знаке номер `count`."""
    seen = 0
    for _, pieces in got:
        seen += size_of(pieces)
        if seen >= count:
            return seen == count
    return False


def judge_bonus(lines: list[str], want: list, marked: bool, got: list) -> list[tuple[str, str]]:
    """Беды заголовков-бонусов этого абзаца: (что не так, строка)."""
    shown = [text(p) for _, p in got]
    out, at = [], 0
    for number, source in enumerate(lines):
        if not BONUS.fullmatch(source):
            continue
        if not COUNTER.search(source) and number + 1 < len(lines) and not new_phrase(lines[number + 1]):
            continue                         # описание в этой строке начал сам Hypixel («Zombie Knight Gains +30…»)
        if source in shown[at:]:            # строка осталась английской: её переведёт построчный проход
            at = shown.index(source, at) + 1
            continue
        place = next((i for i in range(at, len(shown)) if ANY_LABEL.match(shown[i])), None)
        if place is None:
            out.append(("подписи бонуса нет в начале строки", " / ".join(shown)[:120]))
            continue
        line = shown[place]
        at = place + 1
        named = LABEL.match(line)
        if not named:
            out.append(("подпись не та", line))
            continue
        counter = COUNTER.search(source)
        name = source.split(": ", 1)[1]
        if counter:
            if not line.endswith(counter.group()):
                out.append(("описание или перенос в строке заголовка", line))
        elif named.group(1) == name:
            continue
        elif marked and place == 0 and head_end(want):
            # имя бывает двухцветным («Springsneak» + «Shift»): годится любая смена цвета, за которой новая фраза
            if size_of(got[0][1]) not in tone_ends(want) or not new_phrase(shown[1] if len(shown) > 1 else ""):
                out.append(("описание или перенос в строке заголовка", line))
        elif re.search(r"[.!?…]\s+\w|(?<![A-Za-z])(?:Даёт|Наносит|Повышает|При|За) ", named.group(1)) \
                or not (place + 1 < len(shown) and new_phrase(shown[place + 1])):
            out.append(("описание или перенос в строке заголовка", line))
    return out


def judge_colored(lines: list, want: list, marked: bool, got: list) -> str | None:
    """Заголовок другого цвета, чем описание: делит ли он строку с описанием."""
    tones = {color for color, t in lines[0] if t.strip()}
    below = next((color for color, t in lines[1] if t.strip()), None)
    if not marked or len(tones) != 1 or tones & {"gray", "dark_gray", "-"} or below in tones \
            or not new_phrase(text(lines[1])):
        return None
    drawn = "".join(ch for _, p in got for _, ch in cd.glyphs(p))
    if drawn != "".join(ch for _, ch in cd.glyphs(want)):
        return None                          # нарисован не этот перевод (секции, построчный проход)
    size = head_end(want)
    return None if not size or ends_at(got, size) else " / ".join(text(p) for _, p in got)[:140]


# --- подсадка: абзац → что обязано стоять первой строкой (None — отделять НЕЛЬЗЯ, рез по этому тексту)
GOLD, GRAY = "gold", "gray"
PROBES = [
    ("имя не то, что в построчном переводе",
     [(GOLD, "Full Set Bonus: Zzzhead Alpha (0/4)"), (GRAY, "Grants +5 Zzzspeed while near any water.")],
     "§7§6Бонус полного комплекта: Ззз Альфа§7 (0/4) Даёт §a+5§7 ззз-скорости у любой воды.",
     ["Бонус полного комплекта: Ззз Альфа (0/4)"], []),
    ("то же без разметки",
     [(GOLD, "Tiered Bonus: Zzzhead Beta (2/4)"), (GRAY, "Grants +5 Zzzspeed while near any lava.")],
     "Ступенчатый бонус: Ззз Бета (2/4) Даёт +5 ззз-скорости у любой лавы.",
     ["Ступенчатый бонус: Ззз Бета (2/4)"], []),
    ("заголовок шире описания — не переносится",
     [(GOLD, "Full Set Bonus: Zzz (0/4)"), (GRAY, "Zzzgives luck."), (GRAY, "Zzzalways.")],
     "§7§6Бонус полного комплекта: Очень длинное имя ззз§7 (0/4) Даёт удачу ззз. Всегда.",
     ["Бонус полного комплекта: Очень длинное имя ззз (0/4)"], []),
    ("заголовок в середине абзаца",
     [(GRAY, "Zzzhead grants +5 speed at all times."), (GOLD, "Full Set Bonus: Zzzhead Gamma (0/4)"),
      (GRAY, "Grants +6 Zzzspeed near any water.")],
     "§7Ззз даёт §a+5§7 скорости всегда. §6Бонус полного комплекта: Ззз Гамма§7 (0/4) Даёт §a+6§7 ззз у воды.",
     ["Бонус полного комплекта: Ззз Гамма (0/4)"], []),
    ("без счётчика, граница по цвету",
     [(GOLD, "Piece Bonus: Zzzhead Delta"), (GRAY, "Earn +5% more Zzzxp when mining.")],
     "§7§6Бонус части: «Ззз Дельта»§7 Даёт §a+5%§7 ззз-опыта при добыче.",
     ["Бонус части: «Ззз Дельта»"], []),
    ("без счётчика и разметки, имя английское",
     [(GOLD, "Extra Bonus: Zzzhead Epsilon"), (GRAY, "Grants +5 Zzzdamage per kill.")],
     "Доп. бонус: Zzzhead Epsilon Даёт +5 ззз-урона за убийство.",
     ["Доп. бонус: Zzzhead Epsilon"], []),
    ("бонус из двух частей",
     [(GOLD, "2-Piece Set Bonus: Zzzhead Zeta"), (GRAY, "Hides the zzzwearer in the mist.")],
     "§7§6Бонус комплекта из 2 частей: Ззз Дзета§7 Скрывает ззз в тумане.",
     ["Бонус комплекта из 2 частей: Ззз Дзета"], []),
    ("любой заголовок своего цвета",
     [("blue", "Zzzpolished Bonus"), (GRAY, "Grants 5% chance to get a zzzitem.")],
     "§7§9Бонус «Ззз»§7 Даёт §a5%§7 шанс получить ззз-предмет.", ["Бонус «Ззз»"], []),
    ("заголовок одного цвета из двух кусков",
     [("red", "ZZZ! The zzzitem will blob away!"), ("dark_gray", "(Zzzitem will be destroyed)")],
     "§7§cЗЗЗ!§7 §cПредмет расплывётся!§8 (Ззз будет уничтожен)", ["ЗЗЗ! Предмет расплывётся!"], []),
    ("ОБРАТНЫЙ КРАЙ: подпись со значением и проза",
     [(GRAY, "Zzzcommission Bonus: 5% extra speed on"), (GRAY, "all zzzminers.")],
     "Бонус ззз-поручений: 5% к скорости всех ззз-шахтёров.", [], ["Бонус ззз-поручений:"]),
    ("ОБРАТНЫЙ КРАЙ: цветная фраза продолжается строчной буквой",
     [("green", "Zzzhead jumps much higher"), (GRAY, "while sneaking near zzzwater.")],
     "§7§aЗзз прыгает намного выше§7, пока крадётся у ззз-воды.", [], ["Ззз прыгает намного выше"]),
    ("ОБРАТНЫЙ КРАЙ: до счётчика стоит проза",
     [(GRAY, "Full Set Bonus: Zzzhead Eta (0/4)"), (GRAY, "Grants zzzluck.")],
     "Бонус полного комплекта: даёт ззз-удачу. Собрано (0/4) частей ззз.", [],
     ["Бонус полного комплекта: даёт ззз-удачу. Собрано (0/4)"]),
]


def probe_cases() -> tuple[list[dict], dict]:
    cases, pack = [], {}
    for _, lines, ru, _, _ in PROBES:
        cases.append({"item": "Zzz Helmet", "lines": [[line] for line in lines]})
        key = re.sub(r"\d+", "{n}", " ".join(t for _, t in lines))
        n = len(re.findall(r"\d+", " ".join(t for _, t in lines)))
        assert len(re.findall(r"\d+", CODE.sub("", ru))) == n, ("подсадка: числа не сошлись", ru)
        pack[key] = re.sub(r"§.|\d+", lambda m: m.group() if m.group()[0] == "§" else "{n}", ru)
    return cases, pack


def judge_probes(rows: list) -> int:
    bad = 0
    for (name, _, ru, need, never), (_, _, got) in zip(PROBES, rows):
        shown = [text(p) for _, p in got]
        if not any(ours for ours, _ in got):
            why = "перевод подсадки не нашёлся"
        elif [x for x in need if x not in shown]:
            why = f"нет строки {need}"
        elif [x for x in never if x in shown]:
            why = "отделено то, что отделять нельзя"
        elif re.sub(r"\s+", "", "".join(shown)) != re.sub(r"\s+", "", CODE.sub("", ru)):
            why = "потерян или задвоен текст"
        else:
            continue
        bad += 1
        print(f"  ПОДСАДКА не сошлась: {name}: {why}\n      вышло: {' / '.join(shown)}")
    return bad


def corpus_cases() -> list[dict]:
    data = json.loads(pl.CORPUS.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
    out = []
    for row in rows:
        lines = [pl.fill(str(x).strip()) for x in row.get("lines") or []]
        if len(lines) > 1 and any(BONUS.fullmatch(x) for x in lines):
            item = row.get("items") or row.get("item") or ""
            out.append({"item": pl.fill(str(item[0] if isinstance(item, list) and item else item or "")),
                        "lines": [[(GOLD if BONUS.fullmatch(x) else GRAY, x)] for x in lines]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, default=6)
    ap.add_argument("--classes", type=Path, default=cd.CLASSES)
    args = ap.parse_args()
    cp = pl.classpath()
    if cp is None or not args.classes.exists():
        print("нет классов игры или сборки — проверить нечем")
        return 0
    # ⚠️ Греем ДО потоков: память языка не потокобезопасна, второй поток получал пустой словарь
    if not status.vanilla_lang():
        print("СЛОМАНО: язык клиента не найден — без него проверка слепа")
        return 1
    probes, pack = probe_cases()
    corpus = corpus_cases()
    live = cd.live()[0] if cd.LIVE.exists() else []
    live = [c for c in live if any(BONUS.fullmatch(text(x)) for x in c["lines"]) or not (
        {color for color, t in c["lines"][0] if t.strip()} & {GRAY, "dark_gray"})]
    print(f"абзацев корпуса с бонусом: {len(corpus)}; подсказок дампа с цветной первой строкой: {len(live)}")
    # подсадка едет в той же игре: её словарь чужих ключей не трогает («Zzz…»)
    everything = probes + corpus + live
    with cf.ThreadPoolExecutor(2) as pool:
        drawn = dict(zip(MODES, pool.map(
            lambda mode: cd.draw(everything, mode, args.classes.resolve(), cp, pack), MODES)))
    total = 0
    for mode, rows in drawn.items():
        broken = judge_probes(rows[:len(probes)])
        found = collections.defaultdict(list)
        ours = 0
        for n, (case, (want, marked, got)) in enumerate(zip(everything, rows)):
            if n < len(probes) or not any(mine for mine, _ in got):
                continue
            ours += 1
            plain = [text(x) for x in case["lines"]]
            for why, line in judge_bonus(plain, want, marked, got):
                found[why].append((case["item"], line))
            if n >= len(probes) + len(corpus) and not BONUS.fullmatch(plain[0]):
                line = judge_colored(case["lines"], want, marked, got)
                if line:
                    found["заголовок другого цвета слит с описанием"].append((case["item"], line))
        bad = sum(map(len, found.values()))
        total += bad + broken
        print(f"\n=== режим {mode}: подсадка — не сошлось {broken} из {len(PROBES)};"
              f" переведено нами {ours}, слито {bad}")
        for why, items in sorted(found.items(), key=lambda x: -len(x[1])):
            print(f"  {len(items):4}  {why}")
            for item, line in list(dict.fromkeys(items))[:args.show]:
                print(f"          {item[:34]:34} {line}")
    print(f"\nСЛОМАНО: {total}" + (" — заголовок делит строку с описанием" if total
                                   else " — каждый заголовок стоит своей строкой"))
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
