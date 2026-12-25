# -*- coding: utf-8 -*-
"""
Описания СПОСОБНОСТЕЙ и БОНУСОВ вместе с их шапкой и хвостом — абзацами целиком.

ЗАЧЕМ (25.12). Мод ищет перевод КУСКА между пустыми строками, а у способностей в одном куске с описанием
стоят шапка «Ability: Explode  RIGHT CLICK» и хвост «Mana Cost: 270 / Cooldown: 5s». Корпус такие куски
не брал («таблица», `make_paragraphs.is_structural`), поэтому целиком они не переводились никогда, и мод
собирал описание построчно: «…поджигая всех мобов в / в радиусе 4 блоков в течение 1 с». Замер 25.12:
100 042 показа у игроков, целиком переведён 51.

КАК. Кусок раскладывается на РЯДЫ (шапка, хвост, строки «подпись: значение») и ТЕКСТ (описание). Ряд
остаётся строкой сервера, его переводит построчный проход — цвет и число точные. Текст берётся из
перевода описания, где бы оно ни встретилось: одно и то же описание стоит в десятках кусков (другая
цена маны, пробел, «⦾», значок). Источники перевода:
  1) `data/work/item_bodies.json` — переведённые руками: описание БЕЗ ЗНАЧКОВ -> перевод, значки в нём
     метками {i1}, {i2} (новый вид «», старый «❤» и вид без значка закрывает одна запись; значков
     бывает разное число — тогда перевод списком);
  2) уже переведённые абзацы корпуса «шапка + описание» и «описание».

Там же, в разделе `whole`, — ЦЕЛЫЕ куски, переведённые руками: умения питомцев, скины, торты, предметы
питомцев. Запись — ряды через « ⏎ »: «Earth Surfer ⏎ The Armadillo moves faster…» -> «§6Earth Surfer ⏎
§7Броненосец…»; «=» в переводе — ряд сервера как есть. Границы рядов ищутся по буквам, поэтому неважно,
где сервер перенёс строку, а значки ({i1}, {i2}… — подряд по всем переведённым рядам) бывают любого вида.

Готовое уходит в корпус (`data/work/paragraphs.json`) абзацами с `source: abilities` и полем `rows` —
сколько строк в каждом ряду («=1» — ряд сервера). Дальше обычный путь: `merge_paragraphs` (96) и
`gen_paragraph_rows` (99: по `rows` мод держит ряды отдельными строками).

⚠️ Кусок, у которого всё переводится построчно, не берём: абзац там ничего не меняет.
⚠️ Записи по рядам понимает мод 0.2.42+. У большинства игроков стоит 0.2.40 (замер 12.12), и он клеит
«…на 7 с. Стоимость маны: 50» в одну строку. Поэтому каждый собранный абзац раскладываем классами 0.2.40:
ряды остались своими строками — перевод идёт всем (`ru`), слиплись — только новым jar (`ru_held`: в
словарь 96 не попадает, его покажет одна запись по рядам), а старый по-прежнему переводит построчно.
⚠️ Записи пересобираются при каждом запуске: поправил описание — поправились все куски с ним.

    python tools/gen_abilities.py                 — сухой прогон: сколько собирается, чего не хватает
    python tools/gen_abilities.py --missing 40    — и первые 40 описаний без перевода
    python tools/gen_abilities.py --write         — записать в корпус
"""
from __future__ import annotations

import argparse
import collections
import functools
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import color_lore                                                                    # noqa: E402
import gen_paragraph_rows as rows_gen                                                # noqa: E402
import make_paragraphs as corpus_maker                                               # noqa: E402
import paragraph_layout as layout                                                    # noqa: E402
import pkey                                                                          # noqa: E402
import repaint                                                                       # noqa: E402
from check_contract import SOURCES, java_runs                                        # noqa: E402

CORPUS = ROOT / "data" / "work" / "paragraphs.json"
BODIES = ROOT / "data" / "work" / "item_bodies.json"
SOURCE = "abilities"
# Старый мод, который стоит у большинства: им проверяем, не слипнутся ли ряды без записи `99`.
OLD_JAR = ROOT / "release" / "archive-0.2.40" / "skyblockru-0.2.40+26.2.jar"
HELD = "0.2.40 клеит ряды: перевод — только записью по рядам (99)"

# Значок: приватная зона сервера, знаки от стрелок до «⸕» и буквы письменностей, которыми Hypixel рисует
# («ൠ», «४», «α», «ﬗ»). ⚠️ Набор `fill_variants.ICON` короче: «⸎», «⫽» и «ൠ» он значками не считает.
ICON = re.compile("[\ue000-\uf8ff\u2190\u2191\u2193-\u2e7f\ua000-\uabff\u0180-\u024f\u0370-\u03ff\u0530-\u1fff\ufb00-\ufb4f]"
                  "|\U0001f9b4"                           # старый значок костяных мобов — эмодзи «кость»
                  "|(?<![А-Яа-яЁё])Ж(?![А-Яа-яЁё])")      # старый значок членистоногих — кириллическая «Ж»
# Знаки списка из того же ряда Юникода: в целом куске их пишут в перевод как есть, метками не считают.
LIST_SIGN = "▶⋗■➜⊳"
ROW = " ⏎ "
assert not ICON.search("Удача шахтёра ёЁ Жар ВЖух — «…» • ⁍ ‣ '’ ф →"), "ICON задевает буквы или знаки списка"

SEC = re.compile("§.")
CYRILLIC = re.compile("[А-Яа-яЁё]")
LATIN_WORD = re.compile(r"[A-Za-z]{3,}")

# Шапка: «Ability: X  RIGHT CLICK», «⦾ Ability: …», «Full Set Bonus: X ({n}/{n})», «Stellar Bonus».
HEAD = re.compile(r"^(?:[⦾∙•] )?(?:(?:[A-Z][a-z]+ )?Ability|Class Passive|Full Set Bonus|Piece Bonus|Tiered Bonus"
                  r"|Orb Buff|Flare Buff): \S.{0,60}$"
                  r"|^Scroll Abilities:$|^[A-Z][a-z]+ Bonus(?: SNEAK)?$")
# Хвост: цена, перезарядка, заряды.
FOOT = re.compile(r"^(?:Mana Cost|Cooldown(?: on hit)?|Shot Cooldown|Soulflow Cost|Vitality Cost|Health Cost|Coin Cost"
                  r"|Cost|Charges|Mana Drain|Vitality Drain|Next Charge|Next charge in|Max Souls|Max duration)\s?: .{1,40}$")
# Служебные строки под описанием: редкость, условие, «можно перековать».
OWN = re.compile(r"^(?:This item can be reforged!|This item is \w+ \S!|[❣☠] Requires .*|Dungeons only!|MAXED OUT! NICE!"
                 r"|(?:a )?(?:VERY )?(?:COMMON|UNCOMMON|RARE|EPIC|LEGENDARY|MYTHIC|DIVINE|SPECIAL|SUPREME|ULTIMATE)"
                 r"(?: [A-Z ]+)?(?: a)?|-{5,})$")
# «Current Bonus: +{n}», «Zombies Killed: {n}», «Fishing: Level XLVII» — подпись и короткое значение.
LABEL = re.compile(r"^[A-Z][A-Za-z' ]{2,28}: \S+(?: \S+){0,3}$")
# «+{n} Strength» под строкой с двоеточием.
STAT = re.compile(r"^\+?\{n\}[%x]?\s?\S?\s?[A-Z][A-Za-z ]+$")
BULLET = re.compile(r"^[•⁍■‣⋗▶] \S")
# Что в наборе «зачарования» режет сам мод (`Paragraphs.bySections`), — не наше.
ENCHANT = pkey.ENCHANT_HEAD
# Строки чужих модов посреди куска: ключ с ними у каждого свой.
FOREIGN = re.compile(r"^◆ |^Come back at:|^Available at:|^Finishes at:|^Seller:|^Buy it now:|^Ends in:|^Starting bid:|^Top bid:")

VALUE_COLOR = {"Mana Cost": "§b", "Cooldown": "§a", "Shot Cooldown": "§a", "Cooldown on hit": "§a",
               "Soulflow Cost": "§3", "Vitality Cost": "§4", "Health Cost": "§c", "Coin Cost": "§6",
               "Charges": "§e", "Mana Drain": "§3", "Vitality Drain": "§4"}
HEAD_COLOR = {"Scroll Abilities": "§a", "Class Passive": "§a", "Ghost Ability": "§f"}      # прочие шапки золотые


def flat(text: str) -> str:
    return " ".join(SEC.sub("", text).split())


def canon(text: str) -> str:
    """Описание без значков и лишних пробелов: по нему ищем перевод (значок у сервера бывает трёх видов)."""
    text = re.sub(r"\s+", " ", ICON.sub(" ", text)).strip()
    return re.sub(r" (?=[.,!?;:)/](?:\s|$|s\b))", "", text)


def without_marks(russian: str) -> str:
    """Снять метки значков вместе с их пробелом: «его §4{i1} Bloodfrenzy» → «его §4Bloodfrenzy»."""
    return re.sub(r"\{i\d+\}", "", re.sub(r"(?<=\s)((?:§.)*)\{i\d+\}\s", r"\1", russian))


def put_icons(russian: str, original: str) -> str | None:
    """Значки оригинала — на места {i1}, {i2}…; у вида без значков метки просто снимаются. None — не сошлось."""
    icons = ICON.findall(original)
    marks = sorted({int(x) for x in re.findall(r"\{i(\d+)\}", russian)})
    if not icons:
        return without_marks(russian)
    if marks != list(range(1, len(icons) + 1)):
        return None
    for number, icon in enumerate(icons, 1):
        russian = russian.replace("{i%d}" % number, icon)
    return russian


# ----- куски -----------------------------------------------------------------------------------------

def is_row(lines: list[str], at: int, before: bool) -> bool:
    """Строка — ряд сама по себе? `before` — был ли рядом рядом стоящий сверху."""
    line = lines[at]
    if HEAD.match(line) or FOOT.match(line) or OWN.match(line):
        return True
    above = lines[at - 1] if at else ""
    below = lines[at + 1] if at + 1 < len(lines) else ""
    if LABEL.match(line) and not re.search(r"[.,;!]$", line) and not re.match(r"[a-z(]", below) \
            and line.split()[-1].lower() not in rows_gen.FUNCTION \
            and (not above or before or re.search(r"[.!?)]$", above)):
        return True
    return bool(STAT.match(line) and (before or above.endswith(":")) and not re.match(r"[a-z]", below)
                and (above.endswith(":") or STAT.match(above) or HEAD.match(above) or LABEL.match(above)))


def split(lines: list[str]) -> list[tuple[str, list[str]]]:
    """Кусок -> [("row", [строка]) | ("text", строки описания)]."""
    out: list[tuple[str, list[str]]] = []
    for at, line in enumerate(lines):
        if is_row(lines, at, bool(out) and out[-1][0] == "row"):
            out.append(("row", [line]))
        elif out and out[-1][0] == "text":
            out[-1][1].append(line)
        else:
            out.append(("text", [line]))
    return out


def worth(lines: list[str]) -> bool:
    """Наш ли это кусок: есть шапка или хвост, нет чужих строк, наборов зачарований и нелатинских вставок."""
    if not any(FOOT.match(x) for x in lines) and not HEAD.match(lines[0]):
        return False
    return not any(FOREIGN.match(x) or ENCHANT.match(x) or CYRILLIC.search(ICON.sub("", x).replace("ф", "")) or "\t" in x for x in lines)


@functools.lru_cache(maxsize=None)
def opening(first: str, second: str) -> str:
    return " ".join(canon(first + " " + second).split()[:2])


def gather(whole: dict[str, list]) -> dict[tuple[str, ...], dict]:
    """Разные куски из всех источников: обобщённые строки -> {n: показов у игроков, src, item, colour}."""
    found: dict[tuple[str, ...], dict] = {}
    openings = {" ".join(key.split()[:2]) for key in whole}

    def feed(lines: list, item: str, where: str) -> None:
        plain = [pkey.strip_codes(str(x)) for x in lines]
        for a, b in java_runs(plain):
            run = tuple(pkey.generalize(x.strip()) for x in plain[a:b])
            if run not in found and not worth(list(run)) and not (
                    opening(run[0], run[1] if len(run) > 1 else "") in openings and canon(" ".join(run)) in whole):
                continue
            entry = found.setdefault(run, {"n": 0, "src": set(), "item": item, "colour": None})
            entry["n"] += where in ("игроки", "дамп")
            entry["src"].add(where)
            if where in ("аукцион", "база") and not entry["colour"]:
                entry["colour"] = [str(x) for x in lines[a:b]]

    for number, path in enumerate(SOURCES[1:]):
        if path.exists():
            where = "игроки" if number else "дамп"
            for block in json.loads(path.read_text(encoding="utf-8")).get("tooltips") or []:
                feed(corpus_maker.without_name(corpus_maker.strip_foreign_tail(block["lines"]), block.get("item", "")),
                     block.get("item", ""), where)
    for name, lines in color_lore.auction_lore().items():
        feed(lines, name if isinstance(name, str) else "", "аукцион")
    if color_lore.REPO.exists():
        import all_items
        with zipfile.ZipFile(color_lore.REPO) as repo:
            for path in repo.namelist():
                if "/items/" not in path or not path.endswith(".json"):
                    continue
                item = json.loads(repo.read(path))
                if item.get("lore") and not all_items.NOT_ITEM.search(item["internalname"]):
                    feed([all_items.STUB.sub("5", x) for x in item["lore"]], flat(item.get("displayname") or ""), "база")
    return found


# ----- переводы описаний -----------------------------------------------------------------------------

def head_length(translated: str, head: str, by_line: str | None) -> int | None:
    """Сколько плоских знаков занимает шапка в начале перевода абзаца."""
    whole = flat(translated)
    if by_line and whole.startswith(flat(by_line) + " "):
        return len(flat(by_line))
    name = re.sub(r"^(?:[⦾∙•] )?[A-Za-z ]+: ", "", head)
    name = re.split(r"  | (?:RIGHT|LEFT) CLICK| SNEAK| DOUBLE TAP", name)[0].strip()
    match = re.match(r"^(?:\W+ )?[А-ЯЁ][А-Яа-яЁё ]+: " + re.escape(name)
                     + r"(?: (?:ПКМ|ЛКМ|Shift(?:\+[ПЛ]КМ)?|\(\{n\}/\{n\}\)|ДВОЙНОЕ НАЖАТИЕ ПРЫЖКА))* ", whole)
    return len(match.group()) - 1 if match else None


def known_bodies(corpus: list[dict]) -> dict[str, list[tuple[str, str]]]:
    """Описание без значков -> [(оригинал, перевод)] — из абзацев корпуса, которые переводил человек или модель."""
    won = rows_gen.winning_paragraphs()
    out: dict[str, list[tuple[str, str]]] = {}
    headed = []
    for para in corpus:
        key = para.get("text") or ""
        if para.get("source") == SOURCE or key not in won or not para.get("lines"):
            continue
        out.setdefault(canon(key), []).append((key, won[key]))
        lines = [pkey.generalize(str(x).strip()) for x in para["lines"]]
        parts = split(lines)
        if len(parts) == 2 and parts[0][0] == "row" and parts[1][0] == "text" and HEAD.match(parts[0][1][0]):
            headed.append((key, parts[0][1][0], " ".join(parts[1][1])))
    lookups = by_line([head for _key, head, _text in headed]) or {}
    lost = 0
    for key, head, text in headed:
        length = head_length(won[key], head, lookups.get(head))
        if length is None:
            lost += 1
            continue
        marked = rows_gen.Marked(won[key])
        out.setdefault(canon(text), []).append((text, marked.cut(length + 1, len(marked.flat))))
    if lost:
        print(f"  у {lost} переведённых абзацев не нашёл, где кончается шапка")
    return out


def by_line(texts: list[str]) -> dict[str, str]:
    """
    Как строку переведёт построчный проход мода: обобщённая строка -> перевод с {n}.

    ⚠️ Пробелы ВНУТРИ строки не трогать: мод их не сжимает, и «Level 3 -> 4   (12k/20k)» с одним пробелом вместо трёх
    — уже другая строка, правило на неё не отзовётся (25.12: 4 717 показов числились без перевода).
    """
    ask = {}
    for text in set(texts):
        ask[text] = re.sub("§.", "", rows_gen.fill_marks(text)[0]).strip()
    got = rows_gen.line_lookups(list(ask.values()))
    if got is None:
        raise SystemExit("нет классов игры — сперва сборка")
    return {text: rows_gen.unmark(got[asked]) for text, asked in ask.items() if got.get(asked)}


class Bodies:
    def __init__(self, corpus: list[dict]):
        data = json.loads(BODIES.read_text(encoding="utf-8")) if BODIES.exists() else {}
        self.hand = {canon(k): v for k, v in (data.get("bodies") or {}).items()}
        self.known = known_bodies(corpus)
        self.used: set[str] = set()
        # целые куски: плоский оригинал -> [[(ряд оригинала, ряд перевода)…] — варианты с другим числом значков]
        self.whole: dict[str, list[list[tuple[str, str]]]] = {}
        for english, russian in (data.get("whole") or {}).items():
            for variant in russian if isinstance(russian, list) else [russian]:
                pairs = list(zip(english.split(ROW), variant.split(ROW)))
                if len(english.split(ROW)) != len(variant.split(ROW)):
                    raise SystemExit(f"{BODIES.name}, whole: рядов в переводе не столько же: {english[:90]}")
                self.whole.setdefault(canon(english.replace(ROW, " ")), []).append(pairs)

    def find(self, text: str) -> str | None:
        key = canon(text)
        if key in self.hand:
            self.used.add(key)
            # одно описание бывает с разным числом значков («Galatea» и « Galatea»): вариантов тогда несколько
            variants = self.hand[key] if isinstance(self.hand[key], list) else [self.hand[key]]
            for variant in variants:
                ready = put_icons(variant, text)
                if ready is not None:
                    return ready
        for original, translated in self.known.get(key) or []:
            if original == text or " ".join(original.split()) == " ".join(text.split()):
                return translated
            # те же значки другим видом: ставим свои на место чужих, если их поровну и порядок тот же
            theirs, ours = ICON.findall(original), ICON.findall(text)
            if ICON.findall(translated) == theirs and len(theirs) == len(ours):
                at = iter(ours)
                return ICON.sub(lambda _m: next(at), translated)
        return None


# ----- сборка ----------------------------------------------------------------------------------------

def paint_row(line: str, russian: str | None) -> str:
    """Ряд сервера внутри склеенного перевода (его увидит только jar без записи по рядам) — с цветом."""
    text = flat(russian or line)
    if HEAD.match(line):
        click = re.search(r" ((?:[ПЛ]КМ|Shift\+[ПЛ]КМ|Shift|ДВОЙНОЕ НАЖАТИЕ ПРЫЖКА))$", text)
        head, tail = (text[:click.start()], f"§7 §e§l{click.group(1)}") if click else (text, "")
        color = "§9" if ":" not in line else next((c for word, c in HEAD_COLOR.items() if word in line), "§6")
        mark = re.match(r"([⦾∙•]) ", head)
        if mark:
            return f"{'§8' if mark.group(1) == '∙' else '§b'}{mark.group(1)} {color}{head[2:]}{tail}§7"
        return f"{color}{head}{tail}§7"
    label = line.split(":")[0].strip()
    if FOOT.match(line) and ":" in text:
        name, _, value = text.partition(":")
        return f"§8{name}:{VALUE_COLOR.get(label, '§8')}{value}§7"
    return f"§7{text}"


def words(text: str) -> int:
    return len(flat(text.lstrip("=")).split())


def finer(lines: list[str], russian: str) -> tuple[list[str], list[int]]:
    """
    Ряды внутри описания («+{n} Walk Speed Cap», «(+{n}s per Perfect Gemstone)») — если перевод по ним режется.
    Второе — сколько слов перевода в каждом ряду.
    """
    ranges = rows_gen.row_ranges(lines)
    parts = rows_gen.cut_translation(lines, russian, {}, ranges)[0] if len(ranges) > 1 else None
    if parts and sum(words(part) for _size, part in parts) == words(russian):
        return [str(b - a) for a, b in ranges], [words(part) for _size, part in parts]
    return [str(len(lines))], [words(russian)]


def letters(text: str) -> int:
    return len(re.sub(r"\s", "", ICON.sub("", text)))


def first_color(line: str | None) -> str | None:
    """Цвет строки сервера, если она вся одного вида; иначе None."""
    codes, seen = "", set()
    for code, text in re.findall(r"((?:§.)*)([^§]*)", line or ""):
        for one in re.findall("§.", code):
            codes = one if one[1] in "0123456789abcdefr" else codes + one
        if text.strip():
            seen.add(codes)
    return seen.pop() if len(seen) == 1 else None


def whole_rows(run: tuple[str, ...], entry: dict, bodies: Bodies, lines_ru: dict[str, str]) \
        -> tuple[list[str], list[str], bool] | None:
    """Целый кусок по рядам: (куски, размеры, точен ли цвет склеенного перевода) — или None, если ряды не легли."""
    ends, total = {}, 0
    for number, line in enumerate(run, 1):
        total += letters(line)
        ends[total] = number
    for pairs in bodies.whole.get(canon(" ".join(run))) or []:
        spans, at, done = [], 0, 0
        for english, _russian in pairs:
            done += letters(english)
            if done not in ends:
                break
            spans.append((at, ends[done]))
            at = ends[done]
        if len(spans) != len(pairs) or at != len(run):
            continue
        icons = [c for (a, b), (_en, russian) in zip(spans, pairs) if russian != "="
                 for c in ICON.findall(" ".join(run[a:b])) if c not in LIST_SIGN]
        marks = sorted({int(x) for _en, russian in pairs for x in re.findall(r"\{i(\d+)\}", russian)})
        if icons and marks != list(range(1, len(icons) + 1)):
            continue
        pieces, sizes, exact = [], [], True
        for (a, b), (_english, russian) in zip(spans, pairs):
            by_line_pass = lines_ru.get(run[a]) if b - a == 1 else None
            if russian == "=":
                if b - a != 1:
                    raise SystemExit(f"«=» — это одна строка сервера: {run[a:b]}")
                color = first_color(entry["colour"][a]) if entry.get("colour") else None
                exact &= color is not None
                pieces.append((color or "§7") + flat(by_line_pass or run[a]))
                sizes.append("=1")
                continue
            if not icons:
                russian = without_marks(russian)
            for number, icon in enumerate(icons, 1):
                russian = russian.replace("{i%d}" % number, icon)
            pieces.append(russian)
            sizes.append("=1" if by_line_pass and flat(by_line_pass) == flat(russian) else str(b - a))
        return pieces, sizes, exact
    return None


def compose(run: tuple[str, ...], bodies: Bodies, lines_ru: dict[str, str]) \
        -> tuple[list[str] | None, list[str], list[int], list[str]]:
    """(куски перевода, ряды для `rows`, слов перевода в каждом ряду для `cut`, чего не хватило)."""
    pieces, sizes, cut, lack, whole_text = [], [], [], [], False

    def by_server(ready: str) -> None:
        pieces.append(ready)
        sizes.append("=1")
        cut.append(words(ready))

    def put(lines: list[str], ready: str) -> None:
        nonlocal whole_text
        if len(lines) == 1 and flat(lines_ru.get(lines[0]) or "") == flat(ready):
            by_server(ready)            # построчный проход даёт то же самое
            return
        pieces.append(ready)
        rows, counts = finer(lines, ready)
        sizes.extend(rows)
        cut.extend(counts)
        whole_text = True

    for kind, lines in split(list(run)):
        if kind == "row":
            by_server(paint_row(lines[0], lines_ru.get(lines[0])))
            continue
        text = " ".join(lines)
        ready = bodies.find(text)
        if ready is not None:
            put(lines, ready)
            continue
        # по пунктам списка, а одиночную строку — построчным проходом
        items: list[list[str]] = []
        for line in lines:
            if not items or BULLET.match(line):
                items.append([line])
            else:
                items[-1].append(line)
        for item in items:
            own = " ".join(item)
            ready = bodies.find(own)
            if ready is not None:
                put(item, ready)
            elif len(item) == 1 and CYRILLIC.search(lines_ru.get(own) or ""):
                by_server("§7" + flat(lines_ru[own]))
            else:
                lack.append(own)
    if lack or not whole_text:
        return None, sizes, cut, lack
    return pieces, sizes, cut, []


def glue(pieces: list[str]) -> str:
    out = " ".join(x if x.startswith("§") else "§7" + x for x in pieces)
    out = re.sub(r"(?:§7)+(?=§[0-9a-f])", "", out)
    return "§7" + out if not out.startswith("§7") else out


def recolour(made: dict[str, dict], corpus: list[dict]) -> int:
    """
    Цвет чисел и слов описания — каким его прислал Hypixel (`repaint`). Описание одно на десятки кусков, и руками
    его часто записывали без цвета: у 112 собранных кусков, 38 718 показов, число стояло серым (25.12).
    Знаки перевода не меняются, поэтому границы рядов (`cut`) остаются верны.
    """
    source = repaint.originals()
    loose = repaint.loosely(source)
    known = [(p["text"], repaint.told(p)) for p in corpus if repaint.told(p) and p.get("source") != SOURCE]
    memory = repaint.learned(source, known + [(key, para["ru"]) for key, para in made.items()])
    changed = 0
    for key, para in made.items():
        lines, thick = repaint.witness(key, source, loose)
        fresh = repaint.polished(para["ru"], lines, thick, memory) if lines else para["ru"]
        assert flat(fresh) == flat(para["ru"]), key
        changed += fresh != para["ru"]
        para["ru"] = fresh
    return changed


def glued_by_old(made: dict[str, dict]) -> set[str]:
    """Ключи, у которых мод 0.2.40 сливает соседние ряды в одну строку."""
    if not OLD_JAR.exists():
        print(f"⚠️ нет {OLD_JAR.relative_to(ROOT)} — проверить старым модом нечем, всё отдаём только записью по рядам")
        return set(made)
    keys = list(made)
    cases = [{"text": k, "lines": made[k]["lines"], "ru": made[k]["ru"], "item": made[k]["item"]} for k in keys]
    with tempfile.TemporaryDirectory(prefix="skyru_040_") as folder:
        with zipfile.ZipFile(OLD_JAR) as jar:
            jar.extractall(folder)
        shown = layout.lay_out(cases, {k: made[k]["ru"] for k in keys}, classes=Path(folder))
    if shown is None:
        raise SystemExit("стенд раскладки не отработал")
    out = set()
    for key, (_gray, coloured) in zip(keys, shown):
        ends, words = set(), 0
        for line in coloured:
            words += len(flat(line).split())
            ends.add(words)
        at = 0
        for piece in made[key]["pieces"][:-1]:
            at += len(flat(layout.fill(piece)).split())
            if at not in ends:
                out.add(key)
                break
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Описания способностей с шапкой и хвостом — абзацами")
    parser.add_argument("--write", action="store_true", help="записать в корпус")
    parser.add_argument("--missing", type=int, default=0, metavar="N", help="показать N описаний без перевода")
    parser.add_argument("--min", type=int, default=2, help="сколько показов нужно куску, которого нет ни на аукционе, ни в базе")
    parser.add_argument("--dump", help="собранное и недостающее — в json")
    args = parser.parse_args()

    document = json.loads(CORPUS.read_text(encoding="utf-8"))
    corpus = document["paragraphs"]
    print(f"корпус: абзацев {len(corpus)}, с переводом {sum(1 for p in corpus if p.get('ru'))}, "
          f"из них собранных здесь {sum(1 for p in corpus if p.get('source') == SOURCE)}")
    bodies = Bodies(corpus)
    print(f"описаний: руками {len(bodies.hand)}, из корпуса {len(bodies.known)}")
    found = gather(bodies.whole)
    print(f"кусков с шапкой или хвостом: {len(found)}, показов у игроков {sum(e['n'] for e in found.values())}")

    lines_ru = by_line([line for run in found for line in run])
    ready_before = {p["text"] for p in corpus if p.get("ru") and p.get("source") != SOURCE}
    made: dict[str, dict] = {}
    missing: dict[str, dict] = {}
    astray, loose, used_whole = [], set(), set()
    count, shows = collections.Counter(), collections.Counter()
    for run, entry in found.items():
        key = " ".join(run)
        if key in ready_before:
            verdict = "переведён в корпусе"
        elif entry["n"] < args.min and entry["src"] == {"игроки"}:
            verdict = f"меньше {args.min} показов — не берём"
        elif canon(key) in bodies.whole:
            ready = whole_rows(run, entry, bodies, lines_ru)
            if ready is None:
                verdict = "целый кусок: ряды или значки не легли"
                astray.append(key)
            elif set(ready[1]) == {"=1"}:
                verdict = "всё переводится построчно"
            else:
                verdict = "целый кусок"
                pieces, sizes, exact = ready
                used_whole.add(canon(key))
                made[key] = {"text": key, "lines": list(run), "item": entry["item"], "count": max(entry["n"], 1),
                             "live": entry["n"], "ru": glue(pieces), "source": SOURCE, "rows": sizes,
                             "cut": [words(x) for x in pieces], "pieces": pieces}
                if not exact:
                    loose.add(key)
        else:
            pieces, sizes, cut, lack = compose(run, bodies, lines_ru)
            if pieces:
                verdict = "собран"
                made[key] = {"text": key, "lines": list(run), "item": entry["item"], "count": max(entry["n"], 1),
                             "live": entry["n"], "ru": glue(pieces), "source": SOURCE, "rows": sizes, "cut": cut,
                             "pieces": pieces}
            elif lack:
                verdict = "не хватает описания"
                for text in lack:
                    hole = missing.setdefault(canon(text), {"n": 0, "text": text, "run": run, "src": set()})
                    hole["n"] += entry["n"]
                    hole["src"] |= entry["src"]
            else:
                verdict = "всё переводится построчно"
        count[verdict] += 1
        shows[verdict] += entry["n"]
    print("\nприговоры:")
    for verdict, number in count.most_common():
        print(f"  {verdict:36s} кусков {number:5d}  показов {shows[verdict]}")
    print(f"не хватает описаний: {len(missing)}, показов {sum(m['n'] for m in missing.values())}")
    repainted = recolour(made, corpus)
    print(f"цвет чисел и слов поправлен по оригиналу: {repainted}")
    held = glued_by_old(made) | loose
    for key in astray:
        print(f"  ⚠️ целый кусок не лёг: {key[:150]}")
    lost = set(bodies.whole) - used_whole - {canon(k) for k in ready_before}
    if lost:
        print(f"⚠️ целых кусков, которых нет в источниках: {len(lost)}: " + "; ".join(x[:60] for x in sorted(lost)[:args.missing or 4]))
    print(f"собрано {len(made)}, показов {sum(m['live'] for m in made.values())}: всем — {len(made) - len(held)} "
          f"({sum(m['live'] for k, m in made.items() if k not in held)}), только моду 0.2.42+ — {len(held)} "
          f"({sum(made[k]['live'] for k in held)})")
    for key, para in made.items():
        para.pop("pieces")
        if key in held:
            para["ru_held"], para["held"] = para.pop("ru"), HELD
    idle = set(bodies.hand) - bodies.used
    if idle:
        print(f"⚠️ описаний, не понадобившихся ни разу: {len(idle)}: " + "; ".join(sorted(idle)[:4]))
    order = sorted(missing.values(), key=lambda m: (-m["n"], m["text"]))
    for hole in order[:args.missing]:
        print(f"  [{hole['n']} {'+'.join(sorted(hole['src']))}] {hole['run'][0][:40]} ‖ {hole['text'][:240]}")
    if args.dump:
        Path(args.dump).write_text(json.dumps(
            {"made": list(made.values()), "missing": [dict(m, src=sorted(m["src"])) for m in order]},
            ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.write:
        print("\nсухой прогон. Записать: --write")
        return 0

    before = sum(1 for p in corpus if p.get("ru") or p.get("ru_held"))
    had = {p["text"] for p in corpus if p.get("source") == SOURCE}
    if len(made) < len(had) * 0.9:
        print(f"СТОП: было собранных {len(had)}, стало бы {len(made)} — источник пропал?")
        return 1
    kept, dropped = [], 0
    seen_now = {" ".join(run) for run in found}
    for para in corpus:
        if para.get("source") == SOURCE and para["text"] not in made:
            # кусок ушёл из источников (дамп редеет) — прежняя запись остаётся; кусок на месте, а собирать
            # его больше не нужно (всё переводится построчно) — записи тоже не нужно
            if para["text"] not in seen_now:
                kept.append(para)
            else:
                dropped += 1
            continue
        if para["text"] in made:
            clean = {k: v for k, v in para.items() if k not in ("ru", "ru_held", "held", "rows", "cut", "nothing")}
            kept.append({**clean, **made.pop(para["text"])})
            continue
        kept.append(para)
    kept.extend(made.values())
    document["paragraphs"] = kept
    with CORPUS.open("w", encoding="utf-8", newline="\r\n") as out:
        out.write(json.dumps(document, ensure_ascii=False, indent=1))
    after = sum(1 for p in kept if p.get("ru") or p.get("ru_held"))
    print(f"записано: переводов в корпусе {before} → {after}, собранных {len(had)} → "
          f"{sum(1 for p in kept if p.get('source') == SOURCE)}")
    if dropped:
        print(f"снято ненужных (построчный проход даёт то же): {dropped}")
    return 0 if after >= before - dropped else 1


if __name__ == "__main__":
    raise SystemExit(main())
