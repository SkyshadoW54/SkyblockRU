# -*- coding: utf-8 -*-
"""
Записи абзацев ПО РЯДАМ из уже готовых переводов — словарь `99-paragraph-rows.json`.

    python tools/gen_paragraph_rows.py            сухой прогон: сколько выйдет и почему нет
    python tools/gen_paragraph_rows.py --yes      записать словарь
    python tools/gen_paragraph_rows.py --dump F   все абзацы с рядами и приговором в json

Зачем (20.12, мод 0.2.42, `core/RowLayout.java`). Мод перекладывает перевод абзаца заново и
жёсткие переносы оригинала не хранит: ряды без точки сливаются («Feast Flask x7 Carnival
Ticket x7»), таблицы и перечни «⇨» не показываются вовсе. Запись по рядам говорит моду, где ряды.
Переводы уже куплены — их надо только РАЗРЕЗАТЬ; этим и занят инструмент.

Что такое ряд (по строкам оригинала, оценка — настоящих ширин и цветов тут нет):
  * каждая строка таблицы (три и больше строк одной формы с числом — как `looksLikeTable` мода);
  * строка, начинающаяся со знака (⇨, ✧, ❤, «- »…), если перед ней ряд кончился;
  * строка после намеренного переноса (`paragraph_layout.hard_breaks`): либо предыдущая кончилась
    концом предложения, либо она «ряд без точки» — не кончается служебным словом, запятой или
    двоеточием, а следующая начинается с заглавной, числа, скобки или знака.

Как режется перевод — по порядку рядов, курсором по тексту:
  1. ряд из одной строки, который построчный проход переводит ТАК ЖЕ, как он стоит в переводе
     абзаца (спрашиваем настоящий `Translator.lookup`), — «=»: его оставляем построчному проходу;
  2. ряд стоит в переводе дословно (имя, заголовок) — тоже «=», если построчный проход его не тронет;
  3. иначе это проза: конец её перевода — начало следующего ряда (пункты 1–2) либо столько же
     концов предложений, сколько в ряду оригинала.
  Разрез принимается, только если сошлось ВСЁ: числа ряда (подставлены разные, 9001, 9002…) стоят
  в его части и только в ней; значки и имена, уцелевшие в переводе дословно, — в части своего
  ряда; текст перевода израсходован целиком. Не сошлось — записи НЕТ, абзац идёт прежним путём:
  ошибиться здесь дороже, чем не разрезать.

⚠️ Что НЕ делается: ключи с {s} и {x} (размеры ряда — в словах, а имя бывает из двух слов);
абзацы, где все ряды — «=» (абзацный перевод там не нужен вовсе); абзацы из одного ряда.

Автосборный: руками не править. Источник — корпус (`ru` и придержанные `ru_held`).
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import engine_ab as ab  # noqa: E402
import paragraph_layout as pl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "work" / "paragraphs.json"
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
INDEX = PACKS / "index.json"
PACK_NAME = "99-paragraph-rows.json"
PACK = PACKS / "ru_ru" / PACK_NAME

PREFIX = "\u23ce"                  # RowLayout.PREFIX
SENTINEL = 9001                    # числа-метки на месте дырок {n}: у каждой дырки абзаца своё
SEC = re.compile("§.")
HOLE = re.compile(r"\{n\}")
# ⚠️ Перед меткой может стоять §-код с цифрой («§69001%» — это §6 и 9001): цифра кода — не часть числа.
MARK_NUMBER = re.compile(r"(?:(?<=§.)|(?<![\d.,§]))9[0-9]{3}(?![\d])")
ICON = re.compile(r"[\ue000-\uf8ff]")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]{2,}")
# ⚠️ За точкой обязано начинаться НОВОЕ предложение: заглавная, цифра, знак. «от макс. маны» — сокращение.
SENTENCE_END = re.compile(r"[.!?…]+[\"'»”)\]]*(?=$|\s+(?![a-zа-яё]))")
ENDS_SENTENCE = re.compile(r"[.!?…][\"'»”)\]]*$")
CONTINUES = re.compile(r"[,;:—–-]$")
# Слова, которыми строка не кончается, если предложение на ней не оборвано намеренно.
FUNCTION = {"a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "from", "with", "and", "or", "but",
            "that", "which", "who", "your", "you", "their", "its", "his", "her", "this", "these", "those",
            "is", "are", "was", "be", "been", "has", "have", "will", "can", "as", "if", "when", "while",
            "than", "then", "into", "per", "any", "all", "each", "every", "more", "most", "not", "no", "it"}
# Чем строка НЕ может начинаться, будь она новым рядом: строчная буква продолжает фразу.
STARTS_ROW = re.compile(r"^(?:[A-Z0-9(\[\"'«]|\{n\}|[^\w\s])")
# Знак в начале строки: не буква, не цифра и не то, чем начинается обычная фраза.
NOT_MARK = set("{([«\"'+−.,:;!?%/\\<>=*#@&$^~`|_")
# Строка-заголовок зачарования: «Growth V», «Compact II {n}» — как `Paragraphs.ENCHANT_HEAD`.
ENCHANT_HEAD = re.compile(r"^[A-Z][A-Za-z' -]*\s[IVXLC]+(?: \{n\})?$")
# «Подпись: значение» — короткая подпись, двоеточие, значение, и строка не кончается точкой.
# Не кончается и запятой: «I-V: Enchantment Table,» продолжается на следующей строке.
LABEL_VALUE = re.compile(r"^[^:.!?]{1,32}:\s+\S.*[^.!?…,;:—–-]$")
SHAPE_NUMBER = re.compile(r"\{[ns]\}|\d[\d,.]*")
SHAPE_WORD = re.compile(r"[^\W\d_][^\W\d_'\-]*")


def flat(text: str) -> str:
    return " ".join(SEC.sub("", text).split())


def marker(line: str) -> str | None:
    """Знак, с которого начинается строка-пункт («⇨», «✧», «❤», «- »), иначе None."""
    line = line.strip()
    if not line:
        return None
    first = line[0]
    if first == "-":
        return "-" if line.startswith("- ") else None
    if first.isalnum() or first.isspace() or first in NOT_MARK:
        return None
    return first


def shape(line: str) -> str:
    """Форма строки — как `Paragraphs.shapeOf`: числа -> #, слова -> W."""
    text = SHAPE_NUMBER.sub("#", SEC.sub("", line).strip())
    return " ".join(SHAPE_WORD.sub("W", text).split())


def is_table(lines: list[str]) -> bool:
    """Три и больше строк одной формы с числом, и их больше половины — как `looksLikeTable`."""
    rows = [x for x in lines if x.strip()]
    if len(rows) < 3:
        return False
    for form, count in collections.Counter(shape(x) for x in rows).items():
        if count >= 3 and count * 10 >= len(rows) * 6 and "#" in form:
            return True
    return False


def row_ranges(lines: list[str]) -> list[tuple[int, int]]:
    """Ряды оригинала: пары [с, по) номеров строк."""
    lines = [str(x).strip() for x in lines]
    count = len(lines)
    if is_table(lines):
        return [(i, i + 1) for i in range(count)]
    hard = set(pl.hard_breaks(lines))
    marks = [marker(x) for x in lines]
    repeated = {m for m, n in collections.Counter(m for m in marks if m).items() if n >= 2}
    starts = {0}
    # Абзац из нескольких зачарований: каждое имя с уровнем — свой ряд, описание под ним — свой.
    # По ширине это не поймать: «{n}k crops to tier up!» и следом «Replenish I» в строку влезли бы.
    heads = [i for i, x in enumerate(lines) if ENCHANT_HEAD.match(x)]
    if len(heads) >= 2:
        for i in heads:
            starts.add(i)
            if i + 1 < count:
                starts.add(i + 1)
    labels = [bool(LABEL_VALUE.match(x)) for x in lines]
    # Строка без единой строчной буквы, но с буквами: «RARE FOREST SHARD (ID R{n})», «a LEGENDARY HELMET a» —
    # редкость под описанием. Строка вовсе без букв и цифр — рамка или линия («+--------+»).
    caps = [bool(re.search(r"[A-Z]{3}", x)) and not re.search(r"[a-z]{2}", x.replace("{n}", "")) for x in lines]
    art = [len(x) >= 3 and "{n}" not in x and not re.search(r"[^\W_]", x) for x in lines]
    for i in range(count):
        if art[i] or (caps[i] and i > 0 and ENDS_SENTENCE.search(lines[i - 1])):
            starts.add(i)
            if art[i] and i + 1 < count:
                starts.add(i + 1)
    # Заголовок первой строкой: короткая строка без точки, за ней фраза с заглавной. По ширине его не
    # видно («Spicy Goblin Omelette Module» + «Earn» в строку влезли бы), а мод его отрезает по цвету —
    # ряд из заголовка с описанием слил бы то, что сейчас стоит раздельно.
    if count > 1 and lines[0] and len(lines[0].split()) <= 6 and not ENDS_SENTENCE.search(lines[0]) \
            and not CONTINUES.search(lines[0]) and lines[0].split()[-1].lower() not in FUNCTION \
            and re.match(r"[A-Z]", lines[1]):
        starts.add(1)
    for i in range(count - 1):
        current, following = lines[i], lines[i + 1]
        ended = bool(ENDS_SENTENCE.search(current))
        # «Подпись: значение» — ряд сам по себе: следом другая подпись либо новая фраза с заглавной.
        # По ширине это не видно: подписи бывают самыми длинными строками абзаца.
        if labels[i] and (labels[i + 1] or (STARTS_ROW.match(following) and marks[i + 1] is None)):
            starts.add(i + 1)
            continue
        if labels[i + 1] and (ended or labels[i] or current.endswith(":")):
            starts.add(i + 1)
            continue
        # примечание в скобках под описанием: «(Strength resets after each run)»
        if ended and following.startswith("("):
            starts.add(i + 1)
            continue
        # хвост перечня: за пунктом идёт строка без знака, с заглавной («And {n} more!»)
        if (marks[i] in repeated and marks[i + 1] is None and re.match(r"[A-Z]", following)
                and not CONTINUES.search(current)
                and (current.split()[-1].lower() if current.split() else "") not in FUNCTION):
            starts.add(i + 1)
            continue
        if marks[i + 1] is not None:
            # пункт перечня или строка-характеристика: перед ней ряд обязан был кончиться
            if marks[i + 1] in repeated or i in hard or ended or current.endswith(":") or marks[i] is not None:
                starts.add(i + 1)
            continue
        if i not in hard:
            continue
        if ended:
            starts.add(i + 1)
            continue
        last = current.split()[-1].lower().strip("\"'()[]") if current.split() else ""
        if CONTINUES.search(current) or last in FUNCTION or not STARTS_ROW.match(following):
            continue
        starts.add(i + 1)
    ordered = sorted(starts)
    return [(a, b) for a, b in zip(ordered, ordered[1:] + [count])]


def fill_marks(text: str, start: int = 0) -> tuple[str, int]:
    """Дырки {n} -> числа-метки по порядку. Возвращает текст и число дырок."""
    used = [0]

    def number(_m):
        used[0] += 1
        return str(SENTINEL + start + used[0] - 1)

    return HOLE.sub(number, text), used[0]


def unmark(text: str) -> str:
    return MARK_NUMBER.sub("{n}", text)


def line_lookups(texts: list[str]) -> dict[str, str | None] | None:
    """Что построчный проход даст на каждой строке: настоящий `Translator.lookup`, обычный режим."""
    cp = ab.classpath()
    if cp is None:
        print("нет классов игры — сперва сборка (python tools/build_all.py)")
        return None
    unique = sorted({t for t in texts if "\t" not in t and "\n" not in t})
    with tempfile.TemporaryDirectory(prefix="gen_rows_") as tmp:
        work = Path(tmp)
        if not ab.compile_runner(work, cp):
            return None
        source = work / "lines.tsv"
        source.write_text("\n".join("item_lore\t" + t for t in unique), encoding="utf-8")
        out = ab.run(work, cp, ab.CLASSES, "lookup", source, "off", "rows")
        if out is None:
            return None
        found: dict[str, str | None] = {}
        for row in out.read_text(encoding="utf-8").split("\n"):
            if "\t->\t" not in row:
                continue
            head, _, answer = row.partition("\t->\t")
            text = head.partition("\t")[2]
            found[text] = None if answer == "null" else answer.partition(" | ")[2]
    return found


class Marked:
    """Перевод с §-кодами и его плоский вид: режем по плоскому, отдаём размеченное."""

    def __init__(self, text: str):
        self.text = text
        flat_chars: list[str] = []
        positions: list[int] = []
        i, space = 0, False
        while i < len(text):
            c = text[i]
            if c == "§" and i + 1 < len(text):
                i += 2
                continue
            if c.isspace():
                space = bool(flat_chars)
                i += 1
                continue
            if space:
                flat_chars.append(" ")
                positions.append(i - 1)
                space = False
            flat_chars.append(c)
            positions.append(i)
            i += 1
        self.flat = "".join(flat_chars)
        self.positions = positions

    def cut(self, a: int, b: int) -> str:
        """Кусок [a, b) плоского текста — в размеченном виде, с цветом, действующим в его начале."""
        if not self.positions or a >= b:
            return ""
        start = self.positions[a - 1] + 1 if a > 0 else 0
        end = self.positions[b - 1] + 1
        piece = self.text[start:end].strip()
        if "§" not in self.text:
            return piece
        lead = re.match(r"(?:§.)*", piece).group(0)
        if not re.search(r"§[0-9a-fA-F]", lead):
            piece = self.active(start) + piece
        return piece

    def color_at(self, index: int) -> str:
        """Цвет плоского знака `index` (код вроде «§9»; пусто — цвета нет)."""
        color = ""
        for match in SEC.finditer(self.text[:self.positions[index]]):
            code = match.group()[1].lower()
            if code in "0123456789abcdef":
                color = match.group().lower()
            elif code == "r":
                color = ""
        return color

    def title_end(self, start: int) -> int | None:
        """
        Длина заголовка, ВЫДЕЛЕННОГО цветом, от плоской позиции `start`: до первой смены цвета.

        ⚠️ Только если заголовок окрашен не цветом тела (первый код перевода). «§7Защита V Даёт
        §a+{n}…» — заголовок серый, как тело, и первая смена цвета стоит уже за словом «Даёт»:
        по ней ряд заголовка забирал чужое слово (20.12, найдено чтением образцов).
        """
        if "§" not in self.text or start >= len(self.flat):
            return None
        body = re.search(r"§[0-9a-fA-F]", self.text)
        own = self.color_at(start)
        if not own or body is None or own == body.group().lower():
            return None
        for index in range(start + 1, len(self.flat)):
            if self.flat[index] == " ":
                continue
            if self.color_at(index) != own:
                # граница — пробел перед этим знаком; посреди слова цвет не режем
                return index - 1 - start if self.flat[index - 1] == " " else None
        return None

    def active(self, at: int) -> str:
        """Цвет и модификаторы, действующие перед позицией `at`."""
        color, mods = "", ""
        for match in SEC.finditer(self.text[:at]):
            code = match.group()[1].lower()
            if code in "0123456789abcdef":
                color, mods = match.group(), ""
            elif code == "r":
                color, mods = "", ""
            else:
                mods += match.group()
        return color + mods


def names_of(text: str) -> collections.Counter:
    return collections.Counter(WORD.findall(text))


def cut_translation(lines: list[str], translated: str, lookups: dict[str, str | None]) -> tuple[list | None, str]:
    """
    (ряды, причина). Ряд — (число слов, часть значения). Причина пуста, если разрез принят.
    """
    ranges = row_ranges(lines)
    if len(ranges) < 2:
        return None, "один ряд"
    # числа-метки: в строках — по порядку ключа, в переводе — по порядку его дырок (так их раздаёт мод)
    filled_lines, used = [], 0
    for line in lines:
        text, count = fill_marks(str(line).strip(), used)
        used += count
        filled_lines.append(text)
    target, holes = fill_marks(translated)
    if holes != used:
        return None, "дырок {n} в переводе не столько, сколько в ключе"
    marked = Marked(target)
    whole = marked.flat
    source_names = names_of(" ".join(filled_lines))
    whole_names = names_of(whole)
    kept = {name for name, count in source_names.items() if whole_names.get(name) == count}

    rows = []
    for a, b in ranges:
        text = " ".join(filled_lines[a:b])
        rows.append({"from": a, "to": b, "text": flat(text), "single": b - a == 1,
                     "tokens": sum(len(x.split()) for x in filled_lines[a:b]),
                     "marks": sorted(MARK_NUMBER.findall(text)), "icons": sorted(ICON.findall(text)),
                     "names": {n: c for n, c in names_of(text).items() if n in kept}})

    def rendering(row: dict, rest: str) -> tuple[int, bool] | None:
        """Как ряд стоит в начале `rest` БЕЗ перевода абзаца: (длина, оставить построчному проходу)."""
        line = lookups.get(row["text"]) if row["single"] else None
        line_flat = flat(line) if line else None
        if line_flat and rest.startswith(line_flat) and boundary(rest, len(line_flat)):
            return len(line_flat), True
        if rest.startswith(row["text"]) and boundary(rest, len(row["text"])):
            # дословно: построчный проход либо не тронет ряд, либо даст то же самое
            return len(row["text"]), line_flat is None or line_flat == row["text"]
        return None

    def fits(row: dict, part: str) -> bool:
        if not part.strip():
            return False
        if sorted(MARK_NUMBER.findall(part)) != row["marks"]:
            return False
        if sorted(ICON.findall(part)) != row["icons"]:
            return False
        got = names_of(part)
        return all(got.get(name) == count for name, count in row["names"].items())

    out: list[tuple[int, str]] = []
    evidence: list[str] = []
    by_color: set[int] = set()
    cursor = 0
    for index, row in enumerate(rows):
        rest = whole[cursor:]
        if not rest:
            return None, f"ряд {index + 1}: перевод кончился раньше рядов"
        last = index == len(rows) - 1
        as_is = rendering(row, rest)
        if as_is is not None and (last is False or as_is[0] == len(rest)):
            length, leave = as_is
            part_flat = rest[:length]
            if not fits(row, part_flat):
                return None, f"ряд {index + 1}: числа или имена не сошлись"
            # оставленному ряду пишем его вид в переводе: по нему мод сверит запись с победившим
            # переводом, и в нём же дырки {n} этого ряда
            out.append((row["tokens"], "=" + unmark(part_flat) if leave
                        else unmark(marked.cut(cursor, cursor + length))))
            evidence.append("как есть")
            cursor += length + (1 if cursor + length < len(whole) else 0)
            continue
        how = "конец"
        if last:
            length = len(rest)
        else:
            length = None
            by_color.clear()
            by_mark: set[int] = set()
            by_next: set[int] = set()
            # начало следующего ряда, если он стоит без перевода абзаца
            following = rows[index + 1]
            candidates = []
            for needle in filter(None, [flat(lookups.get(following["text"]) or "") if following["single"] else "",
                                        following["text"]]):
                at = rest.find(" " + needle)
                while at >= 0:
                    if boundary(rest, at + 1 + len(needle)):
                        candidates.append(at)
                        by_next.add(at)
                    at = rest.find(" " + needle, at + 1)
            # следующий ряд начинается со знака («⇨», «◌◌◌», «❌»), и знак уцелел в переводе
            mark = following["text"].split()[0] if following["text"].split() else ""
            if mark and not mark[0].isalnum() and mark[0] not in NOT_MARK:
                at = rest.find(" " + mark + " ")
                while at >= 0:
                    candidates.append(at)
                    by_mark.add(at)
                    at = rest.find(" " + mark + " ", at + 1)
            # ряд-заголовок без точки в РАЗМЕЧЕННОМ переводе: кончается там, где кончается его цвет
            if not ENDS_SENTENCE.search(row["text"]) and row["single"] and row["tokens"] <= 6 \
                    and ":" not in row["text"]:
                span = marked.title_end(cursor)
                # за заголовком обязана начинаться новая фраза: «§aI-V:§7 стол зачарования» — это подпись,
                # цвет кончился посреди ряда (20.12, найдено чтением «было — стало»)
                if span is not None and not re.match(r"\s*[A-ZА-ЯЁ0-9+\-−«\"(\[]", rest[span:]):
                    span = None
                if span is not None:
                    candidates.append(span)
                    by_color.add(span)
            # столько же концов предложений, сколько в ряду оригинала
            ends = [m.end() for m in SENTENCE_END.finditer(rest)]
            sentences = len(SENTENCE_END.findall(row["text"]))
            closed = bool(ENDS_SENTENCE.search(row["text"]))
            if closed and 0 < sentences <= len(ends):
                candidates.append(ends[sentences - 1])
            elif not closed and row["marks"] and sentences + 1 <= len(ends):
                # ряд без точки, а модель её поставила: верим, только если ряд привязан числами
                candidates.append(ends[sentences])
            for at in sorted(set(candidates)):
                if 0 < at < len(rest) and fits(row, rest[:at]):
                    length = at
                    how = ("следующий ряд как есть" if at in by_next else "знак следующего ряда" if at in by_mark
                           else "цвет заголовка" if at in by_color else "конец предложения")
                    break
            if length is None:
                return None, f"ряд {index + 1}: конец его перевода не найден"
        part_flat = rest[:length]
        if not fits(row, part_flat):
            return None, f"ряд {index + 1}: числа или имена не сошлись"
        # заголовок зачарования обязан кончаться своим уровнем: «Защита V», а не «Защита V Даёт»
        level = re.search(r"\s([IVXLC]+)(?: 9[0-9]{3})?$", row["text"]) if ENCHANT_HEAD.match(unmark(row["text"])) else None
        if level and not re.search(r"(?:^|\s)" + level.group(1) + r"(?: 9[0-9]{3})?$", part_flat.strip()):
            return None, f"ряд {index + 1}: заголовок зачарования кончается не своим уровнем"
        out.append((row["tokens"], unmark(marked.cut(cursor, cursor + length))))
        evidence.append(how)
        cursor += length
        while cursor < len(whole) and whole[cursor] == " ":
            cursor += 1
    if cursor < len(whole):
        return None, "перевод длиннее рядов"
    EVIDENCE[id(out)] = evidence
    return out, ""


# Чем поставлена граница каждого ряда последнего разреза — для выгрузки и ревизии слабых признаков.
EVIDENCE: dict[int, list[str]] = {}


def winning_paragraphs() -> dict[str, str]:
    """
    Ключ абзаца -> перевод, который победит в моде в ОБЫЧНОМ режиме.

    Словари — как их грузит мод: по списку index.json, устойчивая сортировка по priority по
    убыванию, позже применённый перекрывает (значит побеждает МЕНЬШИЙ priority, а при равных —
    тот, что ниже в списке). Режимные (`group`, `default: false`) и сам словарь рядов не в счёт.
    ⚠️ Не только 96: у 13 абзацев тот же ключ лежит в 97-enchant-sections (priority 20) с другим
    текстом — запись, разрезанная из 96, с победителем расходилась, и мод её отвергал (20.12).
    """
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    listed = []
    for name in index.get("languages", {}).get("ru_ru", []):
        path = PACKS / "ru_ru" / name
        if not path.exists() or name == PACK_NAME:
            continue
        pack = json.loads(path.read_text(encoding="utf-8"))
        if pack.get("group") or pack.get("default") is False or not pack.get("paragraphs"):
            continue
        listed.append((pack.get("priority", 100), pack["paragraphs"]))
    won: dict[str, str] = {}
    for _priority, paragraphs in sorted(listed, key=lambda item: -item[0]):
        for key, value in paragraphs.items():
            if not key.startswith(PREFIX) and "{x}" not in key and "{s}" not in key:
                won[key] = value
    return won


def only_useful(entries: dict[str, str], paragraphs: dict[str, dict]):
    """
    Оставляет записи, которые МЕНЯЮТ раскладку против нынешней, и только к лучшему.

    Настоящий мод, два прогона: записи выключены (`RuConfig.paragraphRows = false` — как 0.2.41) и
    включены. Для каждого абзаца сравниваем, что вышло бы на экране (оставленный ряд берём в том
    виде, в каком его даст построчный проход — он записан за «=»).
      * раскладка та же — запись не нужна: заголовок мод и так отрезает, двухстрочная пара и так
        остаётся парой. Лишняя запись — лишний путь для абзаца, который работает;
      * мод сейчас абзац НЕ клеит (список, таблица), а запись склеила бы две его строки в один
        ряд — хуже: «▶ Uncommon / Rare» -> «▶ Необычный Редкий»;
      * строк стало меньше, чем было, — запись что-то слила, а не разделила.
    Возвращает (записи, {причина: (сколько, показов)}).
    """
    keys = sorted(entries)
    cases = []
    for key in keys:
        para = paragraphs[key[len(PREFIX):]]
        cases.append({"text": para["text"], "lines": para["lines"], "ru": "", "item": para.get("item") or "",
                      "count": para.get("count") or 1})
    probe = dict(entries)
    was = pl.lay_out(cases, probe, with_rows=False)
    now = pl.lay_out(cases, probe, with_rows=True)
    # ⚠️ Строку, которую абзацный путь оставил как пришла, на экране переведёт построчный проход.
    # Без этого запись «заголовок оставить строкам» считалась меняющей раскладку: слева стояло
    # «Ancient Bonus», справа «Бонус Ancient», а на экране в обоих случаях второе.
    by_line = line_lookups([pl.fill(str(x)).strip() for case in cases for x in case["lines"]])
    if was is None or now is None or by_line is None:
        return None, {}

    def on_screen(shown: list[str], originals: list[str]) -> list[str]:
        known = {flat(x) for x in originals}
        return [flat(by_line.get(flat(x)) or x) if flat(x) in known else flat(x) for x in shown]
    useful: dict[str, str] = {}
    dropped: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for key, case, (_gray_was, old), (_gray_now, new) in zip(keys, cases, was, now):
        # придержанный абзац: обычного перевода у него нет вовсе, «как было» — английский текст.
        # Запись по рядам — единственное, что его покажет; отсеивать её не за что.
        # ⚠️ Но только если она дефект СНИМАЕТ: придержали абзац за слитые ряды, и запись, после
        # которой стенд всё ещё видит слитый ряд (служебный блок с редкостью, заголовок без
        # словарной пары), выпускать незачем — пусть ждёт.
        if not paragraphs[key[len(PREFIX):]].get("ru"):
            if pl.judge([str(x) for x in case["lines"]], _gray_now, new)[0] == "сломано":
                dropped["придержанный абзац: ряды слиты и по записи"][0] += 1
                dropped["придержанный абзац: ряды слиты и по записи"][1] += case["count"]
            else:
                useful[key] = entries[key]
            continue
        lines = [pl.fill(str(x)).strip() for x in case["lines"]]
        sizes = [int(x) for x in entries[key].partition("\n")[0].split(",")]
        parts = entries[key].partition("\n")[2].split("\n")
        # как абзац выглядит по записи: оставленный ряд — одной строкой, как его даст построчный проход
        shown, at, cursor = [], 0, 0
        new_flat = [flat(x) for x in new]
        for size, part in zip(sizes, parts):
            count = 0
            while count < len(lines) - cursor and sum(len(x.split()) for x in lines[cursor:cursor + count]) < size:
                count += 1
            if part.startswith("="):
                shown.append(flat(pl.fill(part[1:])) or flat(" ".join(lines[cursor:cursor + count])))
                at += count
            else:
                want = flat(pl.fill(part))
                joined, took = "", 0
                while at + took < len(new_flat) and len(joined) < len(want):
                    joined = (joined + " " + new_flat[at + took]).strip()
                    shown.append(new_flat[at + took])
                    took += 1
                at += took
            cursor += count
        unmerged = [flat(x) for x in old] == [flat(x) for x in lines]
        old_flat = on_screen(old, lines)
        shown = on_screen(shown, lines)
        reason = None
        # мод сейчас держит заголовок своей строкой, а первый ряд записи — заголовок вместе с описанием
        head = flat(lines[0])
        head_cut = bool(old_flat) and old_flat[0] in (head, flat(by_line.get(head) or ""))
        if head_cut and row_line_counts(lines, sizes)[0] > 1:
            reason = "мод сейчас отрезает заголовок, а по записи он слился бы с описанием"
        elif shown == old_flat:
            reason = "раскладка та же, что без записи"
        if reason:
            pass
        elif unmerged and any(not p.startswith("=") and n > 1 for p, n in zip(parts, row_line_counts(lines, sizes))):
            reason = "мод сейчас абзац не клеит, а запись склеила бы строки в ряд"
        elif unmerged and all(p.startswith("=") for p in parts):
            reason = "мод сейчас абзац не клеит — запись «не клеить» ничего не меняет"
        elif len(shown) < len(old_flat):
            reason = "по записи строк меньше, чем сейчас: она сливает, а не разделяет"
        if reason:
            dropped[reason][0] += 1
            dropped[reason][1] += case["count"]
        else:
            useful[key] = entries[key]
    return useful, {k: tuple(v) for k, v in dropped.items()}


def row_line_counts(lines: list[str], sizes: list[int]) -> list[int]:
    """Сколько строк абзаца занимает каждый ряд."""
    out, cursor = [], 0
    for size in sizes:
        count, words = 0, 0
        while cursor + count < len(lines) and words < size:
            words += len(lines[cursor + count].split())
            count += 1
        out.append(count)
        cursor += count
    return out


def boundary(text: str, at: int) -> bool:
    """Позиция `at` — конец текста или граница слова."""
    return at >= len(text) or text[at] == " "


def value_of(rows: list[tuple[int, str]]) -> str:
    return ",".join(str(size) for size, _ in rows) + "\n" + "\n".join(part for _, part in rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Записи абзацев по рядам из готовых переводов")
    parser.add_argument("--yes", action="store_true", help="записать словарь")
    parser.add_argument("--dump", help="все абзацы с рядами и приговором в json")
    args = parser.parse_args()

    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]
    # ⚠️ Режем то, что ПОБЕДИТ В МОДЕ, а не то, что лежит в корпусе: `merge_paragraphs` по дороге в 96
    # подтягивает имена зачарований к словарю («Growth V» -> ключ клиента), и запись, разрезанная
    # из корпуса, с победившим переводом расходилась — мод её отвергал (20.12, 33 записи).
    shipped = winning_paragraphs()
    import merge_paragraphs
    names = merge_paragraphs.enchant_names()
    todo = []
    skipped = collections.Counter()
    for para in corpus:
        translated = shipped.get(para["text"]) if para.get("ru") else None
        if translated is None and para.get("ru_held"):
            translated = merge_paragraphs.keep_enchants_consistent(para["text"], para["ru_held"], names)[0]
        para = dict(para, _whole=translated)
        lines = para.get("lines") or []
        if not translated or len(lines) < 2:
            continue
        if "{s}" in para["text"] or "{x}" in para["text"]:
            skipped["ключ с {s}/{x}"] += 1
            continue
        if len(row_ranges([str(x) for x in lines])) < 2:
            skipped["один ряд"] += 1
            continue
        todo.append(para)
    print(f"переведённых абзацев с двумя и более рядами: {len(todo)}"
          f" (один ряд — {skipped['один ряд']}, ключ с {{s}}/{{x}} — {skipped['ключ с {s}/{x}']})")

    # строки-ряды — построчному движку, с теми же числами-метками, что встанут при резке
    asks = []
    for para in todo:
        lines, used = [], 0
        for line in para["lines"]:
            text, count = fill_marks(str(line).strip(), used)
            used += count
            lines.append(text)
        for a, b in row_ranges([str(x) for x in para["lines"]]):
            if b - a == 1:
                asks.append(flat(lines[a]))
    lookups = line_lookups(asks)
    if lookups is None:
        return 1
    print(f"строк-рядов спрошено у построчного движка: {len(set(asks))}, переводит {sum(1 for v in lookups.values() if v)}")

    entries: dict[str, str] = {}
    reasons = collections.Counter()
    shows = collections.Counter()
    dump = []
    for para in todo:
        translated = para["_whole"]
        rows, reason = cut_translation([str(x) for x in para["lines"]], translated, lookups)
        key = "по рядам" if rows else re.sub(r"ряд \d+: ", "", reason)
        state = "придержан" if para.get("ru_held") else "переведён"
        reasons[key, state] += 1
        shows[key] += para.get("count") or 1
        if rows:
            entries[PREFIX + para["text"]] = value_of(rows)
        if args.dump:
            dump.append({"text": para["text"], "lines": para["lines"], "ru": translated, "state": state,
                         "count": para.get("count") or 1, "verdict": key,
                         "value": value_of(rows) if rows else None,
                         "evidence": EVIDENCE.get(id(rows)) if rows else None})
    print("\nприговоры (абзацев; из них придержанных):")
    for key in sorted({k for k, _ in reasons}, key=lambda k: -(reasons[k, "переведён"] + reasons[k, "придержан"])):
        print(f"  {reasons[key, 'переведён'] + reasons[key, 'придержан']:6}  {reasons[key, 'придержан']:4}   {key}   (показов {shows[key]})")

    cut = dict(entries)
    entries, dropped = only_useful(entries, {p["text"]: p for p in todo})
    if entries is None:
        return 1
    # ⚠️ Запись, которая УЖЕ у людей, не снимаем только потому, что НОВЫЙ код в ней не нуждается:
    # словарь едет облаком и к старым jar. 24.12 починили резку в `Paragraphs` — отсев (он меряет
    # своими классами) выбросил 139 записей, и у игроков с 0.2.42 ряды слиплись бы обратно.
    # Условие одно — разрез по-прежнему сходится с переводом (`cut`), вреда новому коду от неё нет.
    held = 0
    if PACK.exists():
        for key in json.loads(PACK.read_text(encoding="utf-8")).get("paragraphs") or {}:
            if key in cut and key not in entries:
                entries[key] = cut[key]
                held += 1
    print(f"\nоставлено ради старых jar (новому коду не нужны): {held}")
    print("\nотсев записей, которые ничего не чинят или делают хуже:")
    for reason, (count, views) in sorted(dropped.items(), key=lambda item: -item[1][0]):
        print(f"  {count:6}  {reason}   (показов {views})")
    if args.dump:
        kept_keys = set(entries)
        for row in dump:
            if row["verdict"] == "по рядам" and PREFIX + row["text"] not in kept_keys:
                row["verdict"] = "по рядам, но запись не нужна"
    before = {}
    if PACK.exists():
        before = json.loads(PACK.read_text(encoding="utf-8")).get("paragraphs") or {}
    gone = set(before) - set(entries)
    changed = [k for k in set(before) & set(entries) if before[k] != entries[k]]
    print(f"\nсловарь: записей {len(before)} → {len(entries)} "
          f"(новых {len(set(entries) - set(before))}, уйдут {len(gone)}, изменятся {len(changed)})")
    if args.dump:
        Path(args.dump).write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"все абзацы с приговором — {args.dump} ({len(dump)})")
    if not args.yes:
        print("\nсухой прогон. Записать: --yes")
        return 0

    pack = {
        "id": "paragraph-rows",
        "priority": 21,
        "_comment": "Переводы абзацев ПО РЯДАМ (мод 0.2.42+, core/RowLayout.java): ключ — ⏎ + ключ абзаца, "
                    "значение — размеры рядов в словах и по строке на ряд («=» — оставить построчному проходу). "
                    "Собирается автоматически tools/gen_paragraph_rows.py из data/work/paragraphs.json — "
                    "правь корпус, а не этот файл. Старый jar такие ключи не находит (вреда нет).",
        "only": ["item_lore"],
        "paragraphs": dict(sorted(entries.items())),
    }
    PACK.write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"записано: {PACK.relative_to(ROOT)} — записей {len(before)} → {len(entries)}")
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    listing = index.setdefault("languages", {}).setdefault("ru_ru", [])
    if PACK_NAME not in listing:
        listing.append(PACK_NAME)
        listing.sort()
        INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"добавил {PACK_NAME} в index.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
