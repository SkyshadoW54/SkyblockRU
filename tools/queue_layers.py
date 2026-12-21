# -*- coding: utf-8 -*-
"""
Слой «покупка» очереди строк — ПО СЛОЯМ: что из него работа для модели, а что нет.

Зачем. `pick_queue.py` отсеивает обрывки, техническое, жаргон и чужие ники и называет остальное
«покупкой». Но число «к покупке» — размер данных, а не работа (правило проекта, записано трижды):
в нём часы и адрес сервера из боковой панели, обрезки панели и полосы босса, перечни имён
предметов (в обычном режиме английские), состав группы подземелья с чужими никами и семьи строк,
где меняется только имя («You will obtain x{n} Bal.» — это одно правило, а не сорок покупок).
Замер 21.12: из 11 471 строки «покупки» модели нужна меньшая часть — её инструмент и называет.

Слои (первый подошедший):
  панель: часы, дата, адрес     «{n}:{n}am », «{n}/{n}/{n} m{n}BJ -{n},-{n}» — данные, не текст
  состав группы (ник)           «[B] ник [Lv{n}]», «ник DEAD», «[VIP] ник: …» — чужие ники, НЕ покупать
  полоса босса: обрезки         «☬ …», «M{n}x» — куски рамки и мерцающего имени
  панель: локация               « Bazaar Al» — имя места (английское), часто обрезано
  панель: прочее                обрезки («Collect farmin»), строки чужих лобби — смотреть руками
  чужой мод                     текст SBO, SkyHanni… — не Hypixel
  имена                         строка целиком из известных имён, уровней и чисел → `_asis`
  данные                        дата и время, шестнадцатеричный цвет, график — не текст
  имя в рамке                   3+ строк «{n}x ◊», «✔ ◊», «◊: {n}»: в рамке нет слов — имя или подпись
  семья                         3+ строк с одной рамкой («To ◊», «You retrieved your ◊ from the Museum!»):
                                меняется одно место → правило руками, $0
  реплика                       «[NPC] Имя: …», «{s} Моб: …» — законченная фраза, покупка
  метка                         одна-три слова без конца фразы — покупка (или руками)
  фраза                         всё остальное — покупка

    python tools/queue_layers.py                 таблица слоёв и цена покупки
    python tools/queue_layers.py --show 12       ещё и по 12 примеров каждого слоя
    python tools/queue_layers.py --out FILE.json заготовка покупки (формат `pick_queue --out`)
    python tools/queue_layers.py --dump FILE     все строки с приговором (для разбора руками)

Ничего в проекте не меняет. Признаки — эвристика: список покупки перед прогоном читать глазами.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import check_nicknames  # noqa: E402
import pick_queue  # noqa: E402
import protected  # noqa: E402
import terms  # noqa: E402

# Цена строки по покупке 13.12 (Opus 5.5, Batch): 6 090 строк — $4,39.
PRICE_PER_LINE = 4.39 / 6090
FAMILY_FLOOR = 3

PANEL = frozenset({"scoreboard", "tab"})
CLOCK = re.compile(r"^:?\s*\{n\}:\{n\}(?:am|pm)?(?![A-Za-z])|^\{n\}/\{n\}/\{n\}(?=\s|$)")
# адрес сервера «m{n}BJ», «{n}DQ», «CC» и хвост: координаты, этаж, имя босса строчными
ADDRESS = re.compile(r"^m?(?:\{n\})?[A-Z]{1,2}(?:\s+(?:-?\{n\}(?:,-?\{n\})*|f\{n\}|[a-z]{3,8}))?$")
MATE = re.compile(r"^(?:\[[A-Z]\] )?[A-Za-z0-9_{}]{2,24} (?:\[Lv\{n\}\]|DEAD|\{n\}❤?)$")
BOSS_FRAME = re.compile(r"[☬❣]|^[A-Za-z]{1,3}\{n\}[A-Za-z]{0,3}\b|^You\s+\{s\}$")
PRIVATE = re.compile(r"^\s*[\ue000-\uf8ff⏣ф]")
FOREIGN_MOD = re.compile(r"\b(?:SBO|SkyHanni|Skyblocker|NEU|NotEnoughUpdates|Odin|Bobby|Firmament|Skytils|HUD Editor)\b")
# «[VIP] ник: текст», «[B] ник …» — строка игрока; «[SomeMod] текст» — приставка чужого мода
PLAYER_TAG = re.compile(r"^\[(?:[A-Z]|VIP|MVP|YOUTUBE|ADMIN|GM|OWNER|MOD|HELPER)\+*\] ")
MOD_TAG = re.compile(r"^\[[A-Za-z-]{3,}\] ")
SPEAKER = re.compile(r"^(?:\[NPC\] |\{s\} )[^:]{1,40}: \S")
ENDS = re.compile(r"[.!?…]['\"»)]*\s*$")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
# Данные, а не текст: дата и время, шестнадцатеричный цвет («(EXOTIC - #DB{n}B{n})»), график из
# псевдографики, адрес сервера («Current: mini{n}AK ({n}/{n})» — своя семья, но переводить в ней одно слово).
DATA = re.compile(
    r"^(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \{n\}"
    r"|#[0-9A-F{}n]{3,}\)?$"
    r"|[│┤├┼+·-]{6,}"
    r"|^[IVXLCDM]+\s*➡\s*[IVXLCDM]+$")
PART = re.compile(r"[A-Za-z][A-Za-z'’-]*|\{[ns]\}|\s+|.")
CAPITAL = re.compile(r"^[A-Z][A-Za-z'’-]*$")
ROMAN = re.compile(r"^[IVXLCDM]+$")
FILLER = frozenset({"of", "the", "and", "de", "a"})
SLOT = "◊"
SLOT_WORDS = 4


def frames(line: str) -> list[tuple[str, str]]:
    """Все «рамка, значение»: строка, где кусок из 1–4 заглавных слов подряд заменён на ◊.

    Остов `family()` заменяет КАЖДОЕ заглавное слово и число, поэтому под «X : X» попадает любая подпись, а
    «To Champion» и «To Onyx» семьёй не выглядят: постоянное слово «To» тоже заглавное. Рамка заменяет ОДНО
    место — постоянный текст остаётся виден, каким бы регистром он ни был набран.
    """
    parts = PART.findall(line)
    words = [i for i, part in enumerate(parts) if CAPITAL.match(part) and not ROMAN.match(part)]
    out = []
    for at, start in enumerate(words):
        end = start
        for count in range(SLOT_WORDS):
            if count:
                following = words[at + count] if at + count < len(words) else None
                between = parts[end + 1:following] if following is not None else None
                # между словами значения — только пробелы и служебные «of», «the»
                if between is None or any(piece.strip() and piece not in FILLER for piece in between):
                    break
                end = following
            out.append(("".join(parts[:start]) + SLOT + "".join(parts[end + 1:]), "".join(parts[start:end + 1])))
    return out


def fixed_words(frame: str) -> list[str]:
    """Слова рамки, которые есть что переводить: не дырки, не римские уровни, от двух букв."""
    return [word for word in WORD.findall(frame.replace("{n}", " ").replace("{s}", " "))
            if len(word) >= 2 and not ROMAN.match(word)]


def load() -> list[dict]:
    """Строки слоя «покупка» с местом и числом показов."""
    enchants = {name.lower() for name in terms.of("enchant")}
    origins, whole = pick_queue.queue_origins(), pick_queue.queue_whole()
    blocked = check_nicknames.gate()
    contexts = json.loads(pick_queue.QUEUE.read_text(encoding="utf-8")).get("_contexts") or {}
    rows = []
    for line in pick_queue.waiting_lines():
        if pick_queue.classify(line, enchants, origins.get(line), line in whole, blocked) != "покупка":
            continue
        hint = str(contexts.get(line) or "")
        rows.append({"line": line, "origin": origins.get(line) or "",
                     "shows": sum(int(n) for n in re.findall(r"(\d+)x", hint)) or 1})
    return rows


def first_layer(line: str, origin: str, index) -> str | None:
    """Слой, который виден по одной строке; None — судить по семье и форме."""
    text = line.strip()
    if origin in PANEL or origin == "boss_bar":
        if CLOCK.search(text) or ADDRESS.match(text):
            return "панель: часы, дата, адрес"
    if MATE.match(text) and origin in ("scoreboard", "tab", "chat", ""):
        if origin != "chat" or text.startswith("["):
            return "состав группы (ник)"
    if origin == "boss_bar" and BOSS_FRAME.search(text):
        return "полоса босса: обрезки"
    if origin == "scoreboard" and PRIVATE.match(line):
        return "панель: локация"
    if PLAYER_TAG.match(text):
        return "состав группы (ник)"
    if FOREIGN_MOD.search(text) or (MOD_TAG.match(text) and not text.startswith("[NPC]")):
        return "чужой мод"
    if DATA.search(text):
        return "данные"
    if protected.only_names(text, index):
        return "имена"
    if origin == "scoreboard":
        return "панель: прочее"
    return None


def shape_layer(line: str) -> str:
    text = line.strip()
    if SPEAKER.match(text):
        return "реплика"
    words = WORD.findall(text.replace("{n}", " ").replace("{s}", " "))
    if len(words) <= 3 and not ENDS.search(text):
        return "метка"
    return "фраза"


def classify(rows: list[dict]) -> None:
    """Дописывает каждой строке `layer` (и `family` — остов, если она из семьи)."""
    index = protected.mode_name_index()
    rest = []
    for row in rows:
        row["layer"] = first_layer(row["line"], row["origin"], index)
        if row["layer"] is None:
            rest.append(row)
    values = collections.defaultdict(set)
    mine = {}
    for row in rest:
        mine[row["line"]] = frames(row["line"])
        for frame, value in mine[row["line"]]:
            values[frame].add(value)
    for row in rest:
        # своя рамка — та, где значений больше всего; при равенстве — где постоянного текста больше
        best = max(mine[row["line"]], key=lambda fv: (len(values[fv[0]]), len(fv[0])), default=None)
        if best is None or len(values[best[0]]) < FAMILY_FLOOR:
            row["layer"] = shape_layer(row["line"])
            continue
        row["family"] = best[0]
        row["layer"] = "семья" if fixed_words(best[0]) else "имя в рамке"


def selftest() -> bool:
    """Оба края каждого признака: что обязано попасть в слой и что обязано пройти мимо."""
    cases = [
        (CLOCK, "{n}:{n}am ", True), (CLOCK, "{n}/{n}/{n} m{n}BJ -{n},-{n}", True),
        (CLOCK, "Time: {n}:{n}", False), (CLOCK, "{n}/{n} Mages", False),
        (ADDRESS, "m{n}BJ", True), (ADDRESS, "{n}DQ sadan", True), (ADDRESS, "CC -{n},-{n}", True),
        (ADDRESS, "Show Jeff", False), (ADDRESS, "PVP Run", False), (ADDRESS, "Purse: {n}", False),
        (MATE, "[B] SomeOne [Lv{n}]", True), (MATE, "SomeOne DEAD", True), (MATE, "SomeOne {n}❤", True),
        (MATE, "Plant carrots", False), (MATE, "Friends Online: {n}", False),
        (PLAYER_TAG, "[VIP+] SomeOne: hello", True), (PLAYER_TAG, "[NPC] Trevor: Hi!", False),
        (MOD_TAG, "[SomeMod] Found an egg", True), (MOD_TAG, "[B] SomeOne", False),
        (DATA, "Aug {n}, {n} {n}:{n}PM", True), (DATA, "Mon Nov {n} {n} {n}:{n}:{n}", True),
        (DATA, "(EXOTIC - #DB{n}B{n})", True), (DATA, "XLIII ➡ XLV", True),
        (DATA, "│··{n}│{n}k+-------------+", True),
        (DATA, "May the odds be with you", False), (DATA, "Marching orders", False), (DATA, "Decoy - best", False),
    ]
    ok = True
    for pattern, text, want in cases:
        got = bool((pattern.search if pattern in (CLOCK, DATA) else pattern.match)(text))
        if got != want:
            print(f"  ПОДСАДКА не сошлась: {pattern.pattern[:30]}… на «{text}» -> {got}, ждали {want}")
            ok = False
    found = dict(frames("You retrieved your Rogue Sword from the Museum!"))
    if found.get("You retrieved your ◊ from the Museum!") != "Rogue Sword":
        print("  ПОДСАДКА: рамка «You retrieved your ◊ from the Museum!» не построилась")
        ok = False
    if dict(frames("Heart of the Mountain is locked")).get("◊ is locked") != "Heart of the Mountain":
        print("  ПОДСАДКА: имя со служебными словами не собралось в одно значение")
        ok = False
    if fixed_words("{n}x ◊") or fixed_words("◊ III") or fixed_words("To ◊") != ["To"]:
        print("  ПОДСАДКА: слова рамки посчитаны неверно")
        ok = False
    return ok


BUY = ("реплика", "метка", "фраза")
FAMILIES = ("семья", "имя в рамке")
ORDER = ("панель: часы, дата, адрес", "состав группы (ник)", "полоса босса: обрезки", "панель: локация",
         "панель: прочее", "чужой мод", "данные", "имена", "имя в рамке", "семья", "реплика", "метка", "фраза")
WHAT = {
    "панель: часы, дата, адрес": "данные — не текст",
    "состав группы (ник)": "чужие ники — не покупать",
    "полоса босса: обрезки": "куски рамки — не текст",
    "панель: локация": "имя места, английское; часто обрезано",
    "панель: прочее": "обрезки и чужие лобби — руками",
    "чужой мод": "не Hypixel",
    "данные": "даты, цвета, графики — не текст",
    "имя в рамке": "«{n}x ◊», «✔ ◊», «◊: {n}» — имя или подпись, смотреть семьями",
    "имена": "`_asis`: в обычном режиме английские",
    "семья": "правило руками, $0",
    "реплика": "ПОКУПКА",
    "метка": "ПОКУПКА (или руками)",
    "фраза": "ПОКУПКА",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Слой «покупка» очереди строк по слоям")
    parser.add_argument("--show", type=int, default=0, help="сколько примеров каждого слоя показать")
    parser.add_argument("--out", help="записать заготовку покупки (формат pick_queue --out)")
    parser.add_argument("--dump", help="записать все строки с приговором")
    args = parser.parse_args()

    if not selftest():
        return 1
    rows = load()
    classify(rows)
    by = collections.defaultdict(list)
    for row in rows:
        by[row["layer"]].append(row)

    print(f"слой «покупка» очереди: {len(rows)} строк, {sum(r['shows'] for r in rows)} показов\n")
    print(f"  {'слой':28} {'строк':>6} {'показов':>8}  что с ним делать")
    for name in ORDER:
        part = by.get(name) or []
        extra = ""
        if name in FAMILIES:
            extra = f" — семей {len({r['family'] for r in part})}"
        print(f"  {name:28} {len(part):6} {sum(r['shows'] for r in part):8}  {WHAT[name]}{extra}")
    buy = [row for row in rows if row["layer"] in BUY]
    chars = sum(len(row["line"]) for row in buy)
    print(f"\nк покупке: {len(buy)} строк, {chars} знаков, {sum(r['shows'] for r in buy)} показов"
          f" — ≈ ${len(buy) * PRICE_PER_LINE:.2f} через Batch по ставке 13.12")
    places = collections.Counter(row["origin"] or "(нет)" for row in buy)
    print("  по месту: " + ", ".join(f"{place} {n}" for place, n in places.most_common()))

    if args.show:
        rng = random.Random(7)
        for name in ORDER:
            part = by.get(name) or []
            if not part:
                continue
            print(f"\n=== {name}: {len(part)}")
            if name in FAMILIES:
                groups = collections.defaultdict(list)
                for row in part:
                    groups[row["family"]].append(row)
                top = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:args.show]
                for skeleton, members in top:
                    print(f"  {len(members):4} × {skeleton[:110]}")
                    print(f"         напр.: {members[0]['line'][:100]}")
                continue
            top = sorted(part, key=lambda r: -r["shows"])[:args.show // 2]
            more = rng.sample(part, min(len(part), args.show - len(top)))
            for row in top + more:
                print(f"  {row['shows']:5} {row['origin']:10} {row['line'][:120]}")

    if args.dump:
        Path(args.dump).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nвсе строки с приговором: {args.dump}")
    if args.out:
        picked = sorted(row["line"] for row in buy)
        origin_of = {row["line"]: row["origin"] for row in buy}
        contexts = {line: "откуда: " + pick_queue.PLACE.get(origin_of[line], origin_of[line])
                    for line in picked if origin_of[line]}
        Path(args.out).write_text(
            json.dumps({"_comment": "строки очереди к покупке, см. tools/queue_layers.py",
                        "_contexts": contexts, "exact": {line: "" for line in picked}},
                       ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"заготовка покупки: {args.out} ({len(picked)} строк)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
