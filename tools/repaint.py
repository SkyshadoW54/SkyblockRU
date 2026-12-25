# -*- coding: utf-8 -*-
"""
ПЕРЕКРАСКА РАЗМЕТКИ ПО ОРИГИНАЛУ: цвета перевода — такие, как прислал Hypixel. Без модели, $0.

Зачем (24.12). `all_items.py` показал настоящему моду все предметы: на экране тысячи кусков
с чужим цветом. Прежние чинилки (`fix_number_colors`, `fix_icon_color`, `fix_hole_colors`)
правят каждая свой узкий признак и только там, где стоит цвет ТЕЛА; место, где уже вписан
НЕВЕРНЫЙ цвет («+2%» красным вместо зелёного), не чинил никто.

Как. У абзаца есть цветной оригинал — из живой игры, с аукциона или из базы NEU. По нему:

  1. ЧИСЛА — по порядку: их в переводе столько же, и порядок тот же (иначе мод подставил бы
     чужие значения). Со знаком, процентом и значком, если те стоят вплотную и там, и тут.
  2. ЗНАЧКИ и СЛОВА, уцелевшие дословно, — цветом оригинала, если он у них один.
  3. ПЕРЕВЕДЁННЫЕ СЛОВА — по памяти: из всех верно размеченных абзацев собраны пары
     «кусок оригинала → кусок перевода» («+{n} Strength» → «+{n} к силе»), вместе с падежами.
     Кусок, которого память не знает, остаётся как был и попадает в список «руками».
  4. ЗАГОЛОВОК — цветом первой строки; счётчик «(0/4)» — своим (у ступенчатых бонусов он
     всегда цвета заголовка, у полного комплекта серый, пока комплект не собран).

⚠️ Текст не меняется: после снятия кодов старый и новый перевод совпадают знак в знак, иначе
запись не трогается. Новый вариант берётся, только если бед по `all_items.judge` стало МЕНЬШЕ
и ни одной новой не появилось.

    python tools/repaint.py                    сухой прогон по корпусу
    python tools/repaint.py --yes              записать (рядом ляжет копия .bak-repaint)
    python tools/repaint.py --full [--yes]     то же для заготовки режима full
    python tools/repaint.py --left ФАЙЛ        что осталось чинить руками — списком
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import all_items as ai  # noqa: E402
import pkey  # noqa: E402
import screen_audit as sa  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "work" / "paragraphs.json"
SKELETON = ROOT / "data" / "work" / "full_paragraphs_ru.json"
PAIRS = ROOT / "data" / "work" / "repaint_pairs.json"      # {"кусок оригинала": ["кусок перевода", …]} — руками
WEIGHT = {"live": 100, "auction": 10, "neu": 1}
BODY = ("gray", "dark_gray")

# неделимое: место подстановки и ключ клиента — код внутри них ломает и то и другое
ATOM = re.compile(r"\{[a-z]\d*\}|@[a-z_]+(?:\.[a-z_0-9]+)+")
HOLE = re.compile(r"\{n\}")
# единица времени вплотную к числу в оригинале («100s») и через пробел в переводе («100 с») — одного цвета с числом
UNIT = {"s": re.compile(r"\s(?:с|сек)(?![\w])"), "m": re.compile(r"\s(?:м|мин)(?![\w])"),
        "h": re.compile(r"\s(?:ч|час[а-я]*)(?![\w])"), "d": re.compile(r"\s(?:д|дн|дн[а-я]+|день)(?![\w])")}
UNIT_AT = re.compile(r"[smhd](?![A-Za-z])")
WORDS = re.compile(r"[^\W\d_]{2,}")


class Marked:
    """Перевод как знаки с цветом: текст, цвет и жирность каждого знака. "" — цвет ещё не задан."""

    def __init__(self, ru: str):
        self.text, self.color, self.bold = [], [], []
        color, bold = "", False
        for part in re.split("(§.)", ru):
            if re.fullmatch("§.", part):
                code = part[1].lower()
                if code in ai.NAME_OF:
                    color, bold = ai.NAME_OF[code], False
                elif code == "l":
                    bold = True
                elif code == "r":
                    color, bold = "", False
                continue
            for ch in part:
                self.text.append(ch)
                self.color.append(color)
                self.bold.append(bold)
        self.plain = "".join(self.text)
        self.cut = 0                                  # где кончается заголовок (0 — его нет), см. write

    def body(self) -> str:
        return body_of(self.text, self.color)

    def paint(self, start: int, end: int, color: str) -> None:
        for i in range(start, end):
            self.color[i] = color

    def write(self, body: str) -> str:
        """Обратно в строку с §-кодами.

        ⚠️ Порядок кодов — ДОГОВОР с модом, а не вкус. `ParagraphColors.bodyCodeOf` считает
        телом САМЫЙ ЧАСТЫЙ код, а заголовок режет по возврату к нему. Поэтому строка начинается
        кодом тела, и после каждого цветного куска к нему возвращаемся, даже если дальше снова
        цвет: «§7§6Бонус X§7 Даёт §a+{n}§7 §cк силе§7». Экономная запись («§a+{n} §cк силе»)
        на экране та же, но тело проигрывает по счёту — и заголовок слипается с описанием.
        По той же причине возврат стоит и там, где строка под заголовком начинается ЕГО цветом
        («§9Orb Buff: X ⏎ • §7Grants…»): без него мод счёл бы «•» концом заголовка (`cut`).
        """
        code = lambda look: ai.CODE_OF.get(look[0], "§7") + ("§l" if look[1] else "")  # noqa: E731
        rest = (body, False)
        out, now, wait, cut = [code(rest)], rest, "", self.cut
        for i, (ch, color, bold) in enumerate(zip(self.text, self.color, self.bold)):
            if ch.isspace():
                wait += ch
                continue
            look = (color or body, bold)
            if look != now or 0 < cut <= i:
                if now != rest:
                    out.append(code(rest))
                out.append(wait)
                if look != rest:
                    out.append(code(look))
                now = look
            else:
                out.append(wait)
            if i >= cut:
                cut = 0
            wait = ""
            out.append(ch)
        if now != rest:
            out.append(code(rest))
        return "".join(out) + wait


def body_of(text, color) -> str:
    """Цвет тела: каких КУСКОВ среди серых больше, при ничьей — серый (так же считает мод).

    ⚠️ Не по знакам: у «§8Ступенчатый бонус … §8Теряешь заряд, если…» тёмно-серого написано
    больше, но фраза между ними серая, и телом обязана быть она.
    """
    pieces, now = collections.Counter(), None
    for ch, c in zip(text, color):
        if not ch.isspace() and c != now:
            pieces[c] += 1
            now = c
    if not any(pieces[c] for c in BODY) and pieces:      # задания квестов белые целиком
        pieces.pop("", None)
        return pieces.most_common(1)[0][0] if pieces else "gray"
    return "dark_gray" if pieces["dark_gray"] > pieces["gray"] else "gray"


def spans(text: str, color: list[str], body: str) -> list[tuple[int, int, str]]:
    """Куски одного цвета, кроме тела: (начало, конец, цвет) без пробелов по краям."""
    out, start = [], None
    n = len(text)
    for i in range(n + 1):
        here = None if i == n else ("space" if text[i].isspace() else color[i])
        if start is not None and here != "space" and here != color[start]:
            end = i
            while text[end - 1].isspace():
                end -= 1
            out.append((start, end, color[start]))
            start = None
        if start is None and here not in (None, "space", body, ""):
            start = i
    return out


def source_of(lines: list) -> tuple[str, list[str], str, int]:
    """Оригинал: (текст с дырками вместо чисел, цвета знаков, цвет тела, длина первой строки)."""
    text, color, _ = ai.letters(lines)
    out_t, out_c, at, head = [], [], 0, 0
    first = len(ai.plain(lines[0]))
    for m in list(pkey.NUMBER.finditer(text)) + [None]:
        stop = m.start() if m else len(text)
        if not head and stop >= first:
            head = len(out_t) + first - at
        out_t += text[at:stop]
        out_c += color[at:stop]
        if m:
            out_t += "{n}"
            out_c += [color[m.start()]] * 3
            at = m.end()
    first = re.sub(r"\(\{n\}/\{n\}\)\s*$", "", "".join(out_t[:head]))
    grey = any(c in BODY for ch, c in zip(first, out_c) if not ch.isspace())
    rest = any(c in BODY for ch, c in zip(out_t[head:], out_c[head:]) if not ch.isspace())
    body = body_of(out_t[head:], out_c[head:]) if rest and not grey else body_of(out_t, out_c)
    return "".join(out_t), out_c, body, head


def originals() -> dict[str, tuple[list, list | None]]:
    """Ключ абзаца -> (строки оригинала, жирные куски).

    Цвет — тот, который встречается чаще, живая игра главнее. Жирные куски — `None`, когда
    неизвестны: запись живой игры жирности не хранит, её знают только аукцион и база NEU.
    """
    votes: dict[str, dict[str, list]] = collections.defaultdict(dict)
    thick: dict[str, list] = {}
    for item in ai.gather():
        for block in ai.blocks(item["lines"][1:]):
            if len(block) < 2:
                continue
            key = pkey.key_of([ai.plain(x) for x in block])
            text, color, body, _ = source_of(block)
            row = votes[key].setdefault(json.dumps(spans(text, color, body)), [0, block])
            row[0] += WEIGHT[item["src"]]
            if item["src"] != "live" and key not in thick:
                flat, _, bold = ai.letters(block)
                thick[key] = [norm(pkey.NUMBER.sub("{n}", flat[s:e])) for s, e, _ in
                              spans(flat, ["b" if b else "" for b in bold], "")]
    return {key: (max(rows.values(), key=lambda r: r[0])[1], thick.get(key)) for key, rows in votes.items()}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def bare(text: str) -> str:
    """Только слова куска: «+{n}❁ Strength» → «Strength»."""
    text = ai.ICON.sub(" ", HOLE.sub(" ", text))
    return norm(re.sub(r"^[^\w@]+|[^\w]+$", "", re.sub(r"(?<!\w)[+\-−%x/]+|[+%]+(?!\w)", " ", text)))


class Memory:
    """Пары «кусок оригинала → кусок перевода» из верно размеченных абзацев."""

    def __init__(self):
        self.pairs: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.hand: dict[str, list[str]] = json.loads(PAIRS.read_text(encoding="utf-8")) if PAIRS.exists() else {}
        self.silent = {a for a, forms in self.hand.items() if not forms}   # слова, которых в переводе нет намеренно

    def learn(self, st: str, sc: list[str], sb: str, tt: str, tc: list[str], tb: str) -> None:
        src, dst = collections.defaultdict(list), collections.defaultdict(list)
        for s, e, c in spans(st, sc, sb):
            src[c].append(norm(st[s:e]))
        for s, e, c in spans(tt, tc, tb):
            dst[c].append(norm(tt[s:e]))
        for c, ours in dst.items():
            if len(src[c]) == len(ours):
                for a, b in zip(src[c], ours):
                    self.pair(a, b)
        # кусок с числом: то же по счёту число и там, и тут — пара, сколько бы кусков ни было
        if len(HOLE.findall(st)) == len(HOLE.findall(tt)):
            def by_hole(text, color, body):
                holes = [m.start() for m in HOLE.finditer(text)]
                return {tuple(i for i, h in enumerate(holes) if s <= h < e): (norm(text[s:e]), c)
                        for s, e, c in spans(text, color, body)}
            ours = by_hole(tt, tc, tb)
            for holes, (a, c) in by_hole(st, sc, sb).items():
                if holes and holes in ours and ours[holes][1] == c:
                    self.pair(a, ours[holes][0])

    def pair(self, a: str, b: str) -> None:
        if HOLE.findall(a) == HOLE.findall(b) and ai.ICON.findall(a) == ai.ICON.findall(b) \
                and WORDS.search(HOLE.sub("", a)) and WORDS.search(HOLE.sub("", b)):
            self.pairs[a][b] += 1
            if bare(a) != a:
                self.pairs[bare(a)][bare(b)] += 1

    def settle(self) -> None:
        """Случайные пары — прочь: порядок слов в языках разный, и «Speed → к силе» тоже попадалось."""
        best = collections.Counter()
        for known in self.pairs.values():
            for b, n in known.items():
                best[b] = max(best[b], n)
        for a, known in self.pairs.items():
            top = max(known.values())
            self.pairs[a] = collections.Counter({b: n for b, n in known.items() if n * 5 >= best[b] or n * 5 >= top})

    def forms(self, piece: str) -> list[str]:
        """Как этот кусок переводили, от длинного к короткому; первым — он сам, если уцелел дословно."""
        out = []
        for piece in dict.fromkeys((norm(piece), bare(piece))):
            if WORDS.search(HOLE.sub("", piece)):
                known = self.pairs.get(piece) or {}
                top = max(known.values(), default=0)
                forms = {b for b, n in known.items() if n * 20 >= top} | set(self.hand.get(piece) or ())
                out += [piece] + sorted(forms - {piece}, key=lambda b: (-len(b), b))
        return out


def tokens(text: str, color: list[str]) -> list[tuple[str, int, int, str]]:
    """Числа, значки и латинские слова: (вид, начало, конец, цвет)."""
    out = [("число", m.start(), m.end(), color[m.start()]) for m in HOLE.finditer(text)]
    busy = {i for m in ATOM.finditer(text) for i in range(m.start(), m.end())}
    out += [("значок", m.start(), m.end(), color[m.start()]) for m in ai.ICON.finditer(text)]
    out += [("слово", m.start(), m.end(), color[m.start()]) for m in ai.LATIN.finditer(text) if m.start() not in busy]
    return out


def headed(st: str, sc: list[str], body: str, head: int) -> bool:
    """Первая строка — заголовок: вся цветная (кроме счётчика «(0/4)»), а за ней есть описание."""
    line = re.sub(r"\(\{n\}/\{n\}\)\s*$", lambda m: " " * len(m.group()), st[:head])
    return head < len(st.rstrip()) and bool(line.strip()) \
        and all(c != body for ch, c in zip(line, sc) if not ch.isspace())


def lead_color(st: str, sc: list[str], text: str) -> str:
    """Каким цветом сервер начинает заголовок: значок, которого в переводе нет («✯»), не в счёт."""
    icon = bool(ai.ICON.match(text.lstrip()[:1]))
    return next((c for ch, c in zip(st, sc) if not ch.isspace() and (icon or not ai.ICON.match(ch))), "gray")


def head_end(source: str, text: str, out: Marked, body: str, flat: bool, memory: Memory) -> int:
    """Где в переводе кончается заголовок: по разметке, а у плоского — по имени, оставшемуся английским."""
    end = 0
    if not flat and out.color and out.color[0] != body:
        while end < len(text) and (text[end].isspace() or out.color[end] == out.color[0]):
            end += 1
    if source.strip():
        name = re.sub(r"\s*\(\{n\}/\{n\}\)\s*$", "", source)
        name = re.sub(r"\s+[A-Z ]*(?:CLICK|SNEAK|KEYBIND|KEY)$", "", name.strip())
        name = re.sub(r"^(?:Full Set Bonus|Tiered Bonus|Piece Bonus|Ability|Held Item|Item Ability): ", "", name)
        name = re.sub(r" Bonus$", "", name)
        for form in dict.fromkeys(memory.forms(source) + memory.forms(re.sub(r"\s*\(\{n\}/\{n\}\)\s*$", "", source))
                                  + [name, bare(name)]):
            at = text.find(form, 0, 60 + len(form)) if WORDS.search(form) else -1
            # до имени — только подпись («Бонус», «Способность:»), а не начало фразы
            if at >= 0 and len(re.findall(r"\w+", text[:at])) <= 3 and not re.search(r"[.!?,] ", text[:at]):
                end = max(end, at + len(form))
                break
    counter = re.match(r"\s*\(\{n\}/\{n\}\)", text[end:]) if end else None
    if counter:
        end += counter.end()
    return len(text[:end].rstrip())


KEY = re.compile(r"\s*(?:[А-ЯЁ]{4,}\s+)*(?:Shift(?:\+[ПЛС]КМ)?|[ПЛС]КМ|[А-ЯЁ]{5,}(?:\s+[А-ЯЁ]{4,})*)(?!\w)")


def line_end(source: str, colors: list[str], text: str, end: int, memory: Memory) -> int:
    """Где в переводе кончается вся ПЕРВАЯ СТРОКА: за подписью идёт имя вещи («§6Held Item: §9X») или клавиша."""
    parts = spans(source, [c or "gray" for c in colors], "")
    for s, e, _ in parts[1:] if end else []:
        rest = text[end:]
        found = next((m for form in memory.forms(source[s:e]) or [norm(source[s:e])]
                      if (m := re.match(r"\s*" + r"\s+".join(re.escape(w) for w in form.split()) + (r"(?!\w)" if WORDS.search(form) else ""), rest))), None) \
            or (KEY.match(rest) if re.fullmatch(r"[A-Z /+]+", source[s:e].strip()) else None)
        end += found.end() if found else 0
    return end


SENTENCE = re.compile(r"(?<=[.!?])[)»\"']*\s+(?=[(«\"'A-ZА-ЯЁ])")
GROUP = re.compile(r"\([^()]*[A-Za-zА-Яа-яЁё]{2}[^()]*\)")


def sentences(text: str) -> list[tuple[int, int]]:
    out, at = [], 0
    for m in list(SENTENCE.finditer(text)) + [None]:
        stop = m.start() if m else len(text.rstrip())
        out.append((at, stop))
        at = m.end() if m else stop
    return out


def paint_over(ru: str, lines: list, thick: list | None, memory: Memory, scratch: bool) -> tuple[str, list[str]]:
    """(перевод с цветами оригинала, НЕОПОЗНАННЫЕ куски оригинала — пусто, если известен каждый).

    `scratch` — красить с чистого листа: на экране только то, что доказано оригиналом.
    Иначе — поверх прежней разметки: чего не знаем, того не трогаем.
    """
    st, sc, body, head = source_of(lines)
    out = Marked(ru)
    text = out.plain
    flat = "§" not in ru
    own = body if flat else out.body()
    out.color = [body if flat or c in ("", own) else c for c in out.color]
    sn, tn = list(HOLE.finditer(st)), list(HOLE.finditer(text))
    even = len(sn) == len(tn)
    unknown = [] if even else ["чисел не поровну"]

    # 1. заголовок: первая строка своего цвета
    head_color = lead_color(st, sc, text)
    end = head_end(st[:head], text, out, body, flat, memory) if headed(st, sc, body, head) else 0
    if scratch:
        out.color = [body] * len(text)
    if end:
        out.paint(0, end, head_color)
    end = line_end(st[:head], sc[:head], text, end, memory)    # дальше это граница «заголовок / описание», а не цвет
    head = head if end else 0
    out.cut = end if text[end:end + 1].isspace() else 0

    # 2. числа по порядку, вместе с приросшими знаками
    if even:
        for a, b in zip(sn, tn):
            out.paint(b.start(), b.end(), sc[a.start()])
            i, j = a.start() - 1, b.start() - 1
            while i >= 0 and j >= 0 and st[i] == text[j] and st[i] in "+-−x×~$(/":
                out.color[j] = sc[i]
                i, j = i - 1, j - 1
            i, j = a.end(), b.end()
            while i < len(st) and j < len(text) and st[i] == text[j] and st[i] in "%xX×sSmMhHdDkKbBtT+/):":
                out.color[j] = sc[i]
                i, j = i + 1, j + 1
            unit = UNIT_AT.match(st, a.end())
            ours = unit and UNIT[unit.group()].match(text, b.end())
            if ours:
                out.paint(ours.start(), ours.end(), sc[unit.start()])
    for m in re.finditer(r"\(\{n\}/\{n\}\)", text):
        n = sum(h.start() < m.start() for h in tn)
        a = sn[n].start() - 1 if even else -1
        if a >= 0 and st[a:a + len(m.group())] == m.group():
            out.color[m.start():m.end()] = sc[a:a + len(m.group())]
        else:
            out.paint(m.start(), m.end(), out.color[m.start() + 1])

    # 3. куски оригинала: дословно, по памяти, скобка к скобке, предложение к предложению
    taken, spent = [False] * len(text), [False] * len(st)
    bold = [False] * len(text)
    groups = [[m.span() for m in GROUP.finditer(t)] for t in (st, text)]
    phrases = [sentences(st), sentences(text)]
    thick_left = list(thick or [])
    for s, e, c in sorted(spans(st, sc, body), key=lambda x: x[0] - x[1]):
        piece = st[s:e]
        words = WORDS.findall(HOLE.sub("", piece))
        fat = next((t for t in thick_left if t in norm(piece)), None)
        if not words or end and e <= head and not st[:s].strip():
            continue
        holes = [n for n, m in enumerate(sn) if s <= m.start() < e]
        by = tn[holes[-1]].end() if even and holes else None
        place = None
        for form in memory.forms(piece):
            pattern = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in form.split(" ")) + r"(?!\w)",
                                 0 if re.search("[A-Za-z]", HOLE.sub("", form)) else re.I)
            for m in pattern.finditer(text):
                if any(taken[m.start():m.end()]) or end and (m.start() < end) != (s < head):
                    continue
                if even and "{n}" in form and holes != [n for n, h in enumerate(tn) if m.start() <= h.start() < m.end()]:
                    continue
                mine = sum(out.color[i] == c for i in range(m.start(), m.end()))
                near = -abs(m.start() / max(1, len(text)) - s / max(1, len(st))) if by is None else -abs(m.start() - by)
                rank = (mine, near) if by is None else (near, mine)
                if place is None or rank > place[0]:
                    place = (rank, m.start(), m.end())
            if place:
                break
        whole = not place
        if whole:
            for theirs, ours in (groups, phrases):
                hit = [n for n, (x, y) in enumerate(theirs) if s <= x and y <= e + 1]
                if hit and len(theirs) == len(ours) and (theirs is groups[0] or len(theirs) > 1):
                    place = (None, ours[hit[0]][0], ours[hit[-1]][1])
                    break
        if place:
            _, x, y = place
            if x > 1 and text[x - 1] == "-" and text[x - 2].isalpha():
                while x and (text[x - 1].isalpha() or text[x - 1] == "-"):
                    x -= 1
            for i in range(x, y):                     # внутри предложения свои цвета уже стоят
                if not whole or out.color[i] in (body, c):
                    out.color[i] = c
                    taken[i] = True
            spent[s:e] = [True] * (e - s)
            if fat:
                bold[x:y] = [True] * (y - x)
                thick_left.remove(fat)
        elif bare(piece) not in memory.silent and any(not re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in words):
            unknown.append(norm(piece))               # слово перевели, а во что — не знаем

    for s, e, c in spans(st, sc, body):
        piece = st[s:e]
        if re.search("[A-Za-z]", HOLE.sub("", piece)) and not WORDS.search(HOLE.sub("", piece)) and "{n}" not in piece \
                and st.count(piece) == text.count(piece) == 1:
            out.paint(text.index(piece), text.index(piece) + len(piece), c)
    for m in re.finditer(r"\[(?:VIP|MVP)\+*\]", text):
        if st.count(m.group()) == text.count(m.group()) == 1:
            at = st.index(m.group())
            out.color[m.start():m.end()] = sc[at:at + len(m.group())]
            taken[m.start():m.end()] = [True] * len(m.group())

    # 4. значки и слова, уцелевшие дословно; заголовок сверяем с заголовком, описание с описанием
    icons = [[(m.group(), m.start()) for m in ai.ICON.finditer(t)] for t in (st, text)]
    if len(icons[0]) == len(icons[1]) and sorted(w for w, _ in icons[0]) != sorted(w for w, _ in icons[1]):
        for (_, a), (_, b) in zip(*icons):            # у Hypixel сменился шрифт значков: сверяем по порядку
            out.color[b] = sc[a]
    for theirs, ours in (((0, head), (0, end)), ((head, len(st)), (end, len(text)))):
        have, mine = collections.defaultdict(list), collections.defaultdict(list)
        for kind, s, e, c in tokens(st, sc):
            if kind != "число" and theirs[0] <= s < theirs[1]:
                have[st[s:e]].append((c, spent[s] and kind == "слово"))
        for kind, s, e, _ in tokens(text, out.color):
            if kind != "число" and ours[0] <= s < ours[1]:
                mine[text[s:e]].append((s, e, taken[s]))
        for word, places in mine.items():
            if word not in have:
                continue
            free = [(s, e) for s, e, busy in places if not busy]
            colors = [c for c, used in have[word] if not used] if len(places) != len(have[word]) else [c for c, _ in have[word]]
            if len(places) == len(have[word]):
                pairs = [((s, e), c) for (s, e, busy), c in zip(places, colors) if not busy]
            elif len(set(colors)) == 1:
                pairs = [(at, colors[0]) for at in free]
            else:
                if free and colors:
                    unknown.append(word)              # чьё это место в переводе — не ясно
                continue
            for (s, e), c in pairs:
                out.paint(s, e, c)

    # 4а. число ВПЛОТНУЮ к значку («+45☘») в игре всегда одного цвета с ним (2 440 против 3, 25.12). У похожего
    #     оригинала со старым значком между ними стоит пробел и цвета разные — тут он не свидетель
    if even:
        for a, b in zip(sn, tn):
            if ai.ICON.match(text[b.end():b.end() + 1]) and not ai.ICON.match(st[a.end():a.end() + 1]):
                out.paint(b.start() - (text[b.start() - 1:b.start()] in tuple("+-−")), b.end(), out.color[b.end()])

    # 5. чёрточки списка
    marks = [[m.start() + 1 for m in re.finditer(r"(?:^| )[-•∙]\s", " " + t)] for t in (st, text)]
    marks = [[i - 1 for i in row] for row in marks]
    if marks[0] and len(marks[0]) == len(marks[1]):
        for a, b in zip(*marks):
            out.color[b] = sc[a]

    # 6. один кусок оригинала — один кусок перевода: «§5+{n}§7 к §5Pristine» → «§5+{n} к Pristine»
    parts = lambda t: collections.Counter(re.findall(r"\{n\}|[A-Za-z']{3,}", t))  # noqa: E731
    whole = [(parts(st[s:e]), c) for s, e, c in spans(st, sc, body)]
    while True:
        mine = spans(text, out.color, body)
        extra = collections.Counter(c for *_, c in mine) - collections.Counter(c for _, c in whole)
        for (s1, e1, c1), (s2, e2, c2) in zip(mine, mine[1:]):
            gap, both = text[e1:s2], parts(text[s1:e1]) + parts(text[s2:e2])
            if c1 == c2 and extra[c1] and gap in ("-", "/"):
                out.paint(e1, s2, c1)
                break
            if c1 == c2 and extra[c1] and gap.strip() and len(gap.split()) <= 3 and not re.search(r"[.,;:!?()⋗⁍•∙]", gap) \
                    and parts(text[s1:e1]) and parts(text[s2:e2]) and any(c == c1 and not both - p for p, c in whole):
                out.paint(e1, s2, c1)
                break
        else:
            break
    for m in re.finditer(r"(?<=[^\w\s])\s*((?:к|ко|на|в|во|от|с|за)\s+)(?=[А-Яа-яЁё])", text):
        x, y = m.start() - 1, m.end()                 # «+2✎ к интеллекту» — связка того же цвета
        if x >= 0 and out.color[x] == out.color[y] != body and ai.ICON.match(text[x]):
            out.paint(m.start(), m.end(), out.color[y])

    # 7. знак препинания по краю цветного куска — серый, если у оригинала такой кусок им не кончается
    edge = {(st[e - 1], c) for s, e, c in spans(st, sc, body)}
    for s, e, c in spans(text, out.color, body):
        while e > s and text[e - 1] in ".,;:!?" and (text[e - 1], c) not in edge and not (e <= end and text[e - 1] == ":"):
            out.color[e - 1] = body
            e -= 1

    a, b = len(st.rstrip()) - 1, len(text.rstrip()) - 1
    if a > 0 and b > 0 and st[a] == text[b] and st[a] in ".!?" and sc[a - 1] != sc[a]:
        out.color[b] = sc[a]

    # 8. жирность: по оригиналу, когда она известна; неделимое — одним цветом
    if thick is not None and not thick_left:
        out.bold = bold
    for m in ATOM.finditer(text):
        out.paint(m.start(), m.end(), out.color[m.start()])
        out.bold[m.start():m.end()] = [out.bold[m.start()]] * (m.end() - m.start())
    return out.write(body), unknown


def repaint(ru: str, lines: list, thick: list | None, memory: Memory) -> str:
    """Лучший из двух: начисто (если опознано всё) или поверх прежней разметки."""
    clean, unknown = paint_over(ru, lines, thick, memory, True)
    if not unknown and not faults(clean, lines):
        return clean
    over, _ = paint_over(ru, lines, thick, memory, False)
    return clean if not unknown and sum(faults(clean, lines).values()) < sum(faults(over, lines).values()) else over


def drawn_like(ru: str, lines: list) -> list:
    """Как эта разметка ляжет на экран: числа оригинала на местах, заголовок цветом сервера."""
    st, sc, body, head = source_of(lines)
    numbers = iter(pkey.NUMBER.findall(ai.letters(lines)[0]))
    mark = Marked(ru)
    mark.color = [c or "gray" for c in mark.color]
    if mark.plain and mark.color[0] != "gray" and headed(st, sc, body, head):
        lead = mark.color[0]
        for i, ch in enumerate(mark.plain):           # ведущий код мод берёт у сервера
            if not ch.isspace() and mark.color[i] != lead:
                break
            mark.color[i] = lead_color(st, sc, mark.plain)
    for m in reversed(list(re.finditer(r"@[a-z_]+(?:\.[a-z_0-9]+)+", mark.plain))):
        for row in (mark.color, mark.bold):
            row[m.start() + 6:m.end()] = []
        mark.plain = mark.plain[:m.start()] + "Защита" + mark.plain[m.end():]
    row, at = [], 0
    for m in list(HOLE.finditer(mark.plain)) + [None]:
        stop = m.start() if m else len(mark.plain)
        row += [(mark.color[i] + ("+b" if mark.bold[i] else ""), mark.plain[i]) for i in range(at, stop)]
        if m:
            row.append((mark.color[m.start()], next(numbers, "1")))
            at = m.end()
    return [row]


def faults(ru: str, lines: list) -> collections.Counter:
    """Беды разметки теми же правилами, что на экране (жирность — не здесь: у живой игры её нет)."""
    return collections.Counter((r, w) for r, w, _, _ in ai.judge(lines, drawn_like(ru, lines), False))


# Знаки СОСТОЯНИЯ: от них зависит цвет не только знака, но и текста рядом. ✔ и ✖ всегда одного цвета
# (80 из 80 и 46 из 46 цветных оригиналов, 24.12), остальные — как решит игра.
STATE = set("✔✖✓✗✘●○◌◆◇★☆✦✧")
SURE = {"✔": "green", "✖": "red"}


def signs(key: str) -> list[str]:
    return [ch for ch in key if ord(ch) > 0x2000 and not ch.isalnum() and not ch.isspace()]


def near(key: str, others: list) -> tuple | None:
    """
    Цветной оригинал того же текста с ДРУГИМИ значками: (строки, жирность) или None.

    Чаще всего это тот же знак другим шрифтом («❤» и знак ресурспака) — раскраска та же.
    ⚠️ Но бывает другое СОСТОЯНИЕ: «✖ Play Music» против «✔ Play Music», «●●◌ Wheat» против «◌◌◌ Wheat».
    24.12 перекраска по такому «похожему» покрасила крестики в зелёный (25 записей) и список медалей
    сада — как пустой (204). Поэтому ✔ и ✖ меняем на свои, а с остальными знаками состояния такой
    оригинал не свидетель.
    """
    mine = signs(key)
    swapped = None
    for other, lines, thick in others:
        theirs = signs(other)
        if len(mine) != len(theirs):
            differ = [("", "")] if [c for c in mine if c in STATE - {"✦"}] != [c for c in theirs if c in STATE - {"✦"}] else []
        else:
            differ = [(a, b) for a, b in zip(mine, theirs) if a != b and a in STATE and b in STATE]
        if not differ:
            return lines, thick
        if swapped or not all(a in SURE and b in SURE for a, b in differ):
            continue
        # каждый знак обязан стоять в оригинале отдельным куском: иначе с ним сменил бы цвет и текст
        queue = [c for c in mine if c in SURE]
        fresh = []
        for line in lines:
            row = []
            for color, text in line:
                if any(c in SURE for c in text):
                    if len(text.strip()) != 1 or not queue:
                        break
                    sign = queue.pop(0)
                    color, text = SURE[sign], text.replace(text.strip(), sign)
                row.append((color, text))
            else:
                fresh.append(row)
                continue
            break
        if len(fresh) == len(lines) and not queue:
            swapped = fresh, thick
    return swapped


QUEST = re.compile(r"(?:[✔✖] (?!Requirement|LVL)[A-Z][^✔✖]*?[.!](?: \(\{n\}k?/\{n\}k?\))? *)+")
COUNTER = re.compile(r"\((\{n\}k?)/(\{n\}k?)\)")


def quest(key: str, ru: str) -> str | None:
    """Список задания раскрашен в игре по одному правилу — оригинал в цвете не нужен.

    «§a✔ §fKill Zombies. (§b10§f/§b10§f) ⏎ §c✖ §eTalk to Haymitch.» — так у всех 11 цветных оригиналов
    (24.12). Без него вторая галочка и дальше были белыми: 48 записей, 900 показов.
    """
    if not QUEST.fullmatch(key):
        return None
    mark = Marked(ru)
    at = [i for i, ch in enumerate(mark.plain) if ch in SURE]
    if [mark.plain[i] for i in at] != [ch for ch in key if ch in SURE] or mark.plain[:at[0]].strip():
        return None
    for start, end in zip(at, at[1:] + [len(mark.plain)]):
        mark.paint(start, end, "white" if mark.plain[start] == "✔" else "yellow")
        mark.color[start] = SURE[mark.plain[start]]
        for m in COUNTER.finditer(mark.plain, start, end):
            mark.paint(*m.span(1), "aqua")
            mark.paint(*m.span(2), "aqua")
    mark.bold = [False] * len(mark.plain)
    return mark.write("white")


def own_signs(ru: str) -> str:
    """Оригинала в цвете нет, но цвет ✔ и ✖ известен и так: «§f✔ Внеси монеты» -> «§a✔§f Внеси монеты».

    Плоский перевод не трогаем: его мод красит сам по строке сервера, а частичная разметка это выключила бы.
    """
    mark = Marked(ru)
    if "§" not in ru or all(mark.color[i] == SURE.get(ch, mark.color[i]) for i, ch in enumerate(mark.plain)):
        return ru
    rest = body_of(*zip(*((ch, c) for ch, c in zip(mark.plain, mark.color) if ch not in SURE)))
    mark.color = [SURE.get(ch, c) for ch, c in zip(mark.plain, mark.color)]
    return mark.write(rest)


def loosely(source: dict) -> dict[str, list]:
    """Оригиналы по ключу без значков: для `witness`."""
    out: dict[str, list] = {}
    for key, row in source.items():
        out.setdefault(sa.loose(key), []).append((key, *row))
    return out


def witness(key: str, source: dict, loose: dict) -> tuple:
    """Цветной оригинал абзаца: свой или того же текста с другим видом значков; нет — (None, None)."""
    return source.get(key) or near(key, loose.get(sa.loose(key)) or []) or (None, None)


def told(row: dict) -> str:
    """Перевод записи: общий или придержанный для мода с рядами (`ru_held`, см. gen_abilities)."""
    return row.get("ru") or row.get("ru_held")


def learned(source: dict, rows: list) -> Memory:
    """Память «кусок оригинала → кусок перевода» по всем верно размеченным записям `(ключ, перевод)`."""
    memory = Memory()

    def learn(ru: str, lines: list) -> None:
        st, sc, sb, _ = source_of(lines)
        mark = Marked(ru)
        memory.learn(st, sc, sb, mark.plain, [c or mark.body() for c in mark.color], mark.body())

    wrong = []
    for key, ru in rows:
        lines, thick = source.get(key) or (None, None)
        if lines and faults(ru, lines):
            wrong.append((ru, lines, thick))
        elif lines and "§" in ru:
            learn(ru, lines)
    memory.settle()
    memory.first = len(memory.pairs)
    fresh = [(repaint(ru, lines, thick, memory), lines) for ru, lines, thick in wrong]
    for ru, lines in fresh:                          # исправленное целиком тоже учит
        if not faults(ru, lines):
            learn(ru, lines)
    return memory


def opening(lines: list) -> str:
    """Каким цветом Hypixel начинает кусок: цвет первой буквы."""
    text, color, _, _ = source_of(lines)
    return next((c for ch, c in zip(text, color) if ch.isalpha()), "")


def opening_ru(ru: str) -> str:
    """Каким цветом начинается перевод: цвет первой буквы, без разметки — пусто."""
    mark = Marked(ru)
    return next((c or mark.body() for ch, c in zip(mark.plain, mark.color) if ch.isalpha()), "")


def polished(old: str, lines: list, thick: list | None, memory: Memory) -> str:
    """Перевод с цветом оригинала — если бед стало меньше и ни одной новой; иначе прежний."""
    was = faults(old, lines)
    if not was:
        return old
    new = repaint(old, lines, thick, memory)
    # ⚠️ Телом считается цвет, которым среди серых больше КУСКОВ: у «§7Grants buffs … §8• … §8• … §8• …»
    # это точки списка, и фраза выходила тёмно-серой. Начало перевода обязано остаться цветом начала оригинала.
    first = opening(lines)
    if first in BODY and opening_ru(old) == first != opening_ru(new):
        return old
    now = faults(new, lines)
    return new if sum(now.values()) < sum(was.values()) and not now - was else old


def main() -> int:
    ap = argparse.ArgumentParser(description="перекраска разметки переводов по цветному оригиналу")
    ap.add_argument("--yes", action="store_true", help="записать")
    ap.add_argument("--full", action="store_true", help="заготовка режима full вместо корпуса")
    ap.add_argument("--left", type=Path, help="куда выписать то, что осталось руками")
    ap.add_argument("--show", type=int, default=20)
    args = ap.parse_args()
    start = time.time()
    source = originals()
    loose = loosely(source)

    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    skeleton = json.loads(SKELETON.read_text(encoding="utf-8"))
    normal = [(p["text"], p, p.get("count") or 0) for p in corpus["paragraphs"] if told(p)]
    shows = {k: n for k, _, n in normal}
    full = [(k, r, shows.get(k, 0)) for k, r in skeleton["rows"].items() if r.get("done") and r.get("ru")]
    memory = learned(source, [(key, told(row)) for key, row, _ in normal + full])
    print(f"оригиналов {len(source)}, память: {memory.first} -> {len(memory.pairs)} кусков, {time.time() - start:.0f} с")

    tally, fixed, left = collections.Counter(), [], []
    gaps = collections.defaultdict(lambda: [0, 0, None])  # кусок -> показы, записи, пример
    for key, row, count in full if args.full else normal:
        ready = quest(key, told(row))
        if ready:
            tally["задание" + (" (верно)" if ready == told(row) else "")] += 1
            if ready != told(row):
                fixed.append((count, key, told(row), ready, {("задание", ""): 1}, {}, row, []))
            continue
        lines, thick = witness(key, source, loose)
        if not lines:
            new = own_signs(told(row))
            if new != told(row):
                fixed.append((count, key, told(row), new, {("знак", "✔✖"): 1}, {}, row, []))
            tally["нет цветного оригинала" + ("" if new == told(row) else ", свой цвет ✔ и ✖")] += 1
            continue
        if len({c for _, c in zip(*ai.letters(lines)[:2]) if c}) < 2:
            tally["оригинал одного цвета"] += 1
            continue
        old = told(row)
        was = faults(old, lines)
        if was and args.left:
            for piece in paint_over(old, lines, thick, memory, True)[1]:
                gaps[piece][0] += count
                gaps[piece][1] += 1
                gaps[piece][2] = gaps[piece][2] or (key, old)
        if not was:
            tally["верно"] += 1
            continue
        if "§" not in old:
            tally["плоский перевод (красит мод)"] += 1
        new = repaint(old, lines, thick, memory)
        assert pkey.CODE.sub("", new) == pkey.CODE.sub("", old), key
        now = faults(new, lines)
        better = sum(now.values()) < sum(was.values()) and not now - was
        if better:
            fixed.append((count, key, old, new, was, now, row, lines))
            tally["исправлено целиком" if not now else "исправлено частью"] += 1
        else:
            tally["не взялось"] += 1
        if now or not better:
            left.append((count, key, new if better else old, now if better else was, lines))
    for name, n in tally.most_common():
        print(f"  {n:6d}  {name}")
    fixed.sort(key=lambda x: -x[0])
    for count, key, old, new, was, now, _, lines in fixed[:args.show]:
        print(f"\n[{count}] {dict(was)} -> {dict(now)}\n  И {ai.paint(lines)[:260]}\n  - {old[:260]}\n  + {new[:260]}")
    if args.left:
        left.sort(key=lambda x: -x[0])
        args.left.write_text(json.dumps([{"shows": n, "key": k, "ru": ru, "bad": [list(x) for x in bad],
                                          "source": ai.paint(lines)} for n, k, ru, bad, lines in left],
                                        ensure_ascii=False, indent=1), encoding="utf-8")
        args.left.with_suffix(".gaps.json").write_text(json.dumps(
            [[k, *v] for k, v in sorted(gaps.items(), key=lambda x: (-x[1][0], -x[1][1]))], ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"\nруками: {len(left)} -> {args.left}; неопознанных кусков {len(gaps)}")
    if args.yes and fixed:
        target = SKELETON if args.full else CORPUS
        shutil.copy2(target, str(target) + ".bak-repaint")
        for _, _, _, new, *_, row, _ in fixed:
            row["ru" if row.get("ru") else "ru_held"] = new
        end = "\r\n" if b"\r\n" in target.read_bytes()[:4096] else "\n"
        target.write_text(json.dumps(skeleton if args.full else corpus, ensure_ascii=False, indent=1), encoding="utf-8", newline=end)
        print(f"\nзаписано: {target.relative_to(ROOT)}, абзацев {len(fixed)}")
    elif fixed:
        print("\nсухой прогон. Записать: --yes")
    print(f"{time.time() - start:.0f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
