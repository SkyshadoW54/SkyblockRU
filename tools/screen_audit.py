# -*- coding: utf-8 -*-
"""
РЕВИЗИЯ ЭКРАНА — что игрок ВИДИТ, а не что лежит в словарях.

Зачем (13.12, снимок игрока — Ancient Sorrow Chestplate). На одной подсказке
сразу три беды: «Даёт +1 Crit Damage per / Catacombs skill level you have.»
(полуперевод), «интеллекта» без цвета, имя зачарования слиплось с текстом.
Каждую по отдельности умел показать `why.py --item`, мод сам писал смесь
языков в `dump/mixed.json` — но вопроса «СКОЛЬКО таких у всех игроков, какие
самые частые и какое правило их плодит» не задавал никто. Сторожа проверяют
данные (разметку, ключи, дырки), а экран — никто. Этот инструмент проверяет
ВЫВОД по двум правилам, которые обязаны выполняться всегда:

  ЯЗЫК  в строке, которую мод перевёл, не остаётся английской прозы
        (слова со строчной: per, while, towards, you, have…). Имена, жаргон
        характеристик, команды и адреса — законная латиница, их не считаем.
  ЦВЕТ  у каждого цветного куска оригинала есть цветной кусок в переводе:
        цвет не пропал, не растёкся и не остался на одном числе, уйдя со слова.

Что смотрит:
  * ждущие абзацы корпуса (`data/work/paragraphs.json`, показы — поле count):
    мод показывает их ПОСТРОЧНО, и каждая строка даёт «русская / английская /
    смесь». Абзац целиком: смесь, наполовину, английский, построчно русский;
  * купленные переводы абзацев — нет ли английской прозы в самом переводе;
  * смесь, которую мод записал в игре (`dump/mixed.json` всех инстансов), —
    жива ли она на сегодняшних словарях;
  * цвет в `96-paragraphs`, `97-enchant-sections` и `86-full-paragraphs`
    против цветных оригиналов (живые дампы, аукцион, NEU — те же источники,
    что у `check_color_markup`). Перевод с §-кодами судится по ним; ПЛОСКИЙ
    раскрашивается настоящей Java мода (`ParagraphColors.layout`, стенд
    `check_paragraph_colors`) с теми же подсказками-псевдонимами, что строит
    `Paragraphs.aliases`, и судится результат догадки.

Причина пишется рядом: какое правило какого словаря дало смесь — одно правило
плодит сотни строк, и чинить надо его, а не строки.

Сторож (в круге `refresh.py`): ругается только на УХУДШЕНИЕ — строка или
абзац, которые в прошлый раз были в порядке, а теперь дефект. Новые данные
(телеметрия принесла новые подсказки) — не ухудшение, а новые находки.
Планка — `data/work/screen_audit_baseline.json`, принять текущее: `--accept`.
Итог последнего прогона — `data/work/screen_audit.json`, его читает `report.py`.

⚠️ Чего инструмент НЕ видит (записано, чтобы не искать тут):
  * абзацы-данные (`nothing`) и одиночные строки вне абзацев — их строк нет
    в корпусе; смесь в чате и на панели видна только через `mixed.json`;
  * цвет у переводов без цветного оригинала (в `96` таких больше половины) —
    оригинал есть только у мода в момент отрисовки;
  * `status.lookup` повторяет движок не целиком (нет глоссария) — строка,
    закрытая глоссарием, посчитается английской;
  * заголовок абзаца перед раскраской не отрезается (в моде — `headerCut`).

Запуск:
  python tools/screen_audit.py               ревизия + сторож (≈4 мин)
  python tools/screen_audit.py --show 20     больше примеров
  python tools/screen_audit.py --accept      принять текущее за планку
  python tools/screen_audit.py --only язык   только язык (или «цвет»); планку не трогает
  python tools/screen_audit.py --selftest    только подсадка бед
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_color_markup as ccm  # noqa: E402
import check_nicknames  # noqa: E402
import color_lore  # noqa: E402
import para_templates  # noqa: E402
import pick_queue  # noqa: E402
import pkey  # noqa: E402
import protected  # noqa: E402
import status  # noqa: E402
import terms  # noqa: E402
# ⚠️ Признаки «законной латиницы» — у `report.py`, своей копии не заводим:
# владелец из притяжательной формы, адрес сайта, имя сервера.
from report import DOMAIN, OWNER, SERVER  # noqa: E402

WORK = ROOT / "data" / "work"
CORPUS = WORK / "paragraphs.json"
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"
BASELINE = WORK / "screen_audit_baseline.json"
RESULT = WORK / "screen_audit.json"
MIXED_DUMPS = r"C:\MultiMC\instances\*\.minecraft\config\skyblockru\dump\mixed.json"

CODES = re.compile("§.")
CYR = re.compile("[а-яёА-ЯЁ]")
HOLE = re.compile(r"\{[nsx]\}")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*$")
COMMAND = re.compile(r"/[A-Za-z]\w*")
FROM_CLIENT = re.compile(r"⟨[^⟩]*⟩")
# Ванильный @ключ прямо в переводе («@enchantment.minecraft.feather_falling VI») — текст даст клиент
CLIENT_KEY = re.compile(r"@[a-z][a-z0-9_.]+")
# Адрес со схемой («https://store.hypixel.net») и отладочное имя с подчёркиванием («collected_coins»)
URL = re.compile(r"https?://\S+")
SNAKE = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")
# Суффикс тысячи/миллиона у числа перед тире: «{n}k-{n}k»
UNIT_DASH = re.compile(r"(?:\{n\}|\d)[kKmMbB]-")
# Связки, которые бывают ВНУТРИ имени: «Heart of the Mountain», «One with the
# Fish», «Blessing from the Dark». Законны, только когда по обе стороны в той же
# латинской цепочке стоит слово с Заглавной; «Crit Damage per» — уже проза.
CONNECT = frozenset({"of", "the", "de", "and", "a", "an", "x", "in", "on", "at", "to", "for",
                     "from", "with", "by", "or", "vs", "is", "are", "o'"})
# Слова, которые перевод оставляет латиницей НАРОЧНО: углы обзора игроки зовут «yaw» и
# «pitch», «gg» — оно и есть «gg», «C'est magnifique» — французская шутка оригинала.
AS_IS = frozenset({"yaw", "pitch", "gg", "magnifique"})
# Имя способности или бонуса стоит сразу за заголовком, и пишет его Hypixel как попало:
# «Passive: Stuck in goo», «Full Set Bonus: Efficient training», «Ability: A bit of
# Impalement». По виду такое имя от брошенной прозы не отличить — отличает место.
NAME_HEAD = re.compile(r"(?:Full Set Bonus|Piece Bonus|Extra Bonus|Tiered Bonus|Item Ability|Pet Ability|Ability|Passive): ")
# Отладочное имя предмета («minecraft:barrier»), заглушка цены («xxxxxxx»), пластинка
# («C418 - cat»: имена дорожек строчные) и «am»/«pm» после времени — данные, не проза.
IDENT = re.compile(r"\b[a-z_]+:[a-z_][a-z0-9_/.]*")
PLACEHOLDER = re.compile(r"\bx{3,}\b")
DISC = re.compile(r"\bC(?:\{n\}|\d+) [—–-] [a-z]+")
AMPM = re.compile(r"(?:(?<=\{n\})|(?<=\d)) ?[ap]m\b")
# Слово, сросшееся с числом или дыркой: ник («player{n}», «alex3»), имя сервера
# («mini{n}CQ»), порядковое («{n}th»). Это данные, а не проза.
GLUED = re.compile(r"[A-Za-z_]+(?:\{n\}|\d)[\w{}]*|(?:\{n\}|\d)[\d{}n]*[A-Za-z_]{2,}[\w{}]*")
# слои отбора, где английская строка — решение или данные, а не дыра
LEGIT_LAYERS = frozenset({"техническое", "зачарование", "жаргон", "решение игрока"})

# словарь -> режим, в котором он виден игроку
COLOUR_PACKS = (("96-paragraphs.json", "обычный"), ("97-enchant-sections.json", "обычный"),
                ("86-full-paragraphs.json", "full"))
COLOUR_DEFECTS = ("потеря", "утечка", "слово без цвета",
                  "догадка: потеря", "догадка: утечка", "догадка: слово без цвета")


# ------------------------------------------------------------------ ЯЗЫК

def _inside_name(pos: int, tokens: list[str]) -> bool:
    """Связка внутри имени: по обе стороны в той же латинской цепочке есть слово с Заглавной."""
    def capital(i: int, step: int) -> bool:
        while 0 <= i < len(tokens) and WORD.match(tokens[i]):
            if tokens[i][0].isupper():
                return True
            i += step
        return False
    return capital(pos - 1, -1) and capital(pos + 1, 1)


def _header_names(source: str, text: str) -> str:
    """Убрать из выдачи имя за заголовком: самое длинное начало (до 6 слов), дословно уцелевшее в переводе."""
    for match in NAME_HEAD.finditer(source):
        words = source[match.end():].split()[:6]
        for size in range(len(words), 0, -1):
            name = re.compile(r"(?<![A-Za-z])" + r"\s+".join(re.escape(w) for w in words[:size]) + r"(?![A-Za-z])")
            if name.search(text):
                text = name.sub(" ", text, count=1)
                break
    return text


def prose_left(source: str, result: str, index) -> list[str]:
    """Английская ПРОЗА в выдаче мода: слова со строчной вне имён, команд и адресов.

    Слово с Заглавной не считаем вовсе: имя, которого нет в нашем списке, от
    непереведённого заголовка по виду не отличить, а решение проекта — имена
    английские. Ложная находка здесь дороже пропуска: список должен читаться.
    """
    text = CODES.sub("", result)
    # «⟨из игры: respiration⟩» — так `status` показывает ванильный @ключ: текст даст клиент, по-русски
    text = FROM_CLIENT.sub(" ", text)
    # IDENT раньше SNAKE: иначе от «minecraft:waxed_copper_chain» останется голое «minecraft:»
    text = URL.sub(" ", CLIENT_KEY.sub(" ", text))
    text = UNIT_DASH.sub(" ", SNAKE.sub(" ", IDENT.sub(" ", text)))
    text = AMPM.sub(" ", DISC.sub(" ", PLACEHOLDER.sub(" ", text)))
    text = _header_names(source, text)
    # Текст, набранный игроком («To Auctions: "wise dragon"», «…the query 'god potion'.»), —
    # не проза: перевести его нельзя, правило обязано отдать его как набран. Признак общий
    # со сторожем ников; без него замер правил звал смесью 80 строк честного перевода (16.12).
    typed = check_nicknames.typed_text(source)
    if typed:
        text = text.replace(typed, " ")
    # «Piñata», «Ävaeìkx»: буква с диакритикой — та же буква, иначе имя рвётся на «Pi» и «ata»
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    text = GLUED.sub(" ", COMMAND.sub(" ", SERVER.sub(" ", DOMAIN.sub(" ", text))))
    owners = {w.lower() for w in OWNER.findall(source)}
    out = []
    for pos, word, tokens in protected.unmatched_words(text, index):
        if len(word) < 2 or not word[0].islower() or word.lower() in owners or word in AS_IS:
            continue
        if word in CONNECT and _inside_name(pos, tokens):
            continue
        out.append(word)
    return out


class Lines:
    """Что мод отдаст на строку лора: ok / ru / en / mixed — и кто в этом виноват."""

    def __init__(self, dic, index):
        self.dic, self.index = dic, index
        self.enchants = {name.lower() for name in terms.of("enchant")}
        self.cache: dict[str, tuple[str, str, str]] = {}
        self._rules: dict[str, list] = {}

    def lookup(self, line: str, origin: str | None = "item_lore"):
        for probe in dict.fromkeys([line, *status.probes(line)]):
            got = status.lookup(probe, self.dic, origin=origin)
            if got:
                text = CODES.sub("", str(got[0]))
                if text.strip() not in (probe.strip(), line.strip()):
                    return probe, text, str(got[1])
        return None

    def rule_of(self, pack: str, line: str) -> str:
        """Правило словаря, поймавшее строку (или «точная запись»)."""
        if pack not in self._rules:
            rules = []
            path = PACKS / pack
            if path.exists():
                for rule in json.loads(path.read_text(encoding="utf-8")).get("regex") or []:
                    if not rule.get("p"):          # запись-комментарий: пустой шаблон ловит всё
                        continue
                    try:
                        rules.append((re.compile(rule.get("p", "")), rule.get("p", "")))
                    except re.error:
                        continue
            self._rules[pack] = rules
        for probe in dict.fromkeys([line, *status.probes(line)]):
            for compiled, pattern in self._rules[pack]:
                if compiled.search(probe):
                    return pattern
        return "(точная запись или шаблон)"

    def kind(self, line: str) -> tuple[str, str, str]:
        """(вид, выдача, причина). Вид: ok — переводить нечего; ru; en; mixed."""
        if line in self.cache:
            return self.cache[line]
        hit = self.lookup(line)
        if hit is None:
            bare = HOLE.sub("", line)
            if (not re.search("[A-Za-z]{2,}", bare) or protected.only_names(line, self.index)
                    or pick_queue.classify(line, self.enchants, "item_lore") in LEGIT_LAYERS):
                out = ("ok", line, "")
            else:
                out = ("en", line, "")
        else:
            _probe, text, pack = hit
            if CYR.search(text) and prose_left(line, text, self.index):
                out = ("mixed", text, f"{pack}: {self.rule_of(pack, line)}")
            else:
                out = ("ru", text, pack)
        self.cache[line] = out
        return out


def audit_language(paragraphs: list[dict], show: int) -> dict:
    index = protected.mode_name_index()
    lines = Lines(status.Dictionaries(), index)
    templates = para_templates.shipped()

    verdicts = collections.Counter()
    shows = collections.Counter()
    top: dict[str, list] = collections.defaultdict(list)
    mixed: dict[str, dict] = {}
    seen: set[str] = set()
    bought_mixed = []
    for para in paragraphs:
        count = para.get("count") or 0
        if para.get("ru"):
            seen.add("P|" + para["text"])
            left = prose_left(para["text"], para["ru"], index)
            if left:
                bought_mixed.append({"key": para["text"], "ru": para["ru"], "left": left, "shows": count})
            continue
        if para.get("nothing") or para_templates.closes(para, templates):
            continue
        kinds = []
        for raw in para.get("lines") or []:
            line = str(raw).strip()
            if not line:
                continue
            kind, text, cause = lines.kind(line)
            seen.add("L|" + line)
            kinds.append(kind)
            if kind == "mixed":
                row = mixed.setdefault(line, {"line": line, "gives": text, "cause": cause,
                                              "left": prose_left(line, text, index), "shows": 0, "paragraphs": 0})
                row["shows"] += count
                row["paragraphs"] += 1
        if "mixed" in kinds:
            verdict = "есть строка-смесь"
        elif "en" in kinds and "ru" in kinds:
            verdict = "наполовину: часть строк русская, часть английская"
        elif "en" in kinds:
            verdict = "целиком английский"
        else:
            verdict = "построчно русский"
        verdicts[verdict] += 1
        shows[verdict] += count
        top[verdict].append((count, para["text"]))

    causes: dict[str, dict] = {}
    for row in mixed.values():
        c = causes.setdefault(row["cause"], {"cause": row["cause"], "lines": 0, "shows": 0, "example": row["line"],
                                             "gives": row["gives"], "_best": -1})
        c["lines"] += 1
        c["shows"] += row["shows"]
        if row["shows"] > c["_best"]:
            c["_best"], c["example"], c["gives"] = row["shows"], row["line"], row["gives"]
    for c in causes.values():
        c.pop("_best")

    # смесь, записанная модом в игре: жива ли на сегодняшних словарях
    runtime = collections.Counter()
    alive = []
    recorded_lines: dict[str, None] = {}          # одна строка из шестнадцати инстансов — одна находка
    for path in glob.glob(MIXED_DUMPS):
        try:
            recorded_lines.update(dict.fromkeys(
                json.loads(Path(path).read_text(encoding="utf-8")).get("lines") or {}))
        except (OSError, json.JSONDecodeError):
            continue
    for recorded in (recorded_lines,):
        for source in recorded:
            hit = lines.lookup(source, origin=None)
            if hit is None:
                runtime["теперь не переводится вовсе"] += 1
            elif CYR.search(hit[1]) and prose_left(source, hit[1], index):
                runtime["всё ещё смесь"] += 1
                alive.append({"line": source, "gives": hit[1], "cause": f"{hit[2]}: {lines.rule_of(hit[2], source)}"})
            else:
                runtime["исправлено"] += 1

    print("=== ЯЗЫК: ждущие абзацы (мод показывает их построчно) ===")
    order = ("есть строка-смесь", "наполовину: часть строк русская, часть английская",
             "целиком английский", "построчно русский")
    for verdict in order:
        print(f"  {verdict:52s} {verdicts[verdict]:6d} абз., {shows[verdict]:7d} показов")
    print(f"\n  разных строк-смесей: {len(mixed)}; причин (правил): {len(causes)}")
    print("  КТО ПЛОДИТ СМЕСЬ — сверху по показам:")
    for c in sorted(causes.values(), key=lambda c: -c["shows"])[:show]:
        print(f"    {c['shows']:7d} пок., {c['lines']:4d} строк  {c['cause'][:78]}")
        print(f"             «{c['example'][:58]}» -> «{c['gives'][:58]}»")
    for verdict in order[:3]:
        print(f"\n  {verdict} — верхушка:")
        for count, text in sorted(top[verdict], reverse=True)[:show]:
            print(f"    {count:7d}  {text[:104]}")
    print(f"\n  английская проза В КУПЛЕННЫХ переводах абзацев: {len(bought_mixed)}")
    for row in sorted(bought_mixed, key=lambda r: -r["shows"])[:show]:
        print(f"    {row['shows']:7d}  {row['left']}  {CODES.sub('', row['ru'])[:84]}")
    print(f"\n  смесь, записанная модом в игре (mixed.json, обычный режим): {dict(runtime) or 'файлов нет'}")
    for row in alive[:show]:
        print(f"    «{row['line'][:50]}» -> «{row['gives'][:50]}»  [{row['cause'][:44]}]")

    return {
        "verdicts": {v: {"paragraphs": verdicts[v], "shows": shows[v]} for v in order},
        "causes": sorted(causes.values(), key=lambda c: -c["shows"]),
        "mixed_lines": sorted(mixed.values(), key=lambda r: -r["shows"]),
        "top": {v: [{"shows": c, "text": t} for c, t in sorted(top[v], reverse=True)[:500]] for v in order[:3]},
        "bought_mixed": sorted(bought_mixed, key=lambda r: -r["shows"]),
        "runtime_mixed": dict(runtime),
        "runtime_alive": alive,
        "_seen": seen,
        "_defects": {"mixed_line": {"L|" + line for line in mixed},
                     "mixed_translation": {"P|" + row["key"] for row in bought_mixed}},
    }


# ------------------------------------------------------------------ ЦВЕТ

NAME_OF_CODE = {code: name for name, code in color_lore.COLOR_CODES.items()}
ICONS = re.compile("[\ue000-\uf8ff]|[^\x00-\x7fа-яёА-ЯЁ{}]")


def loose(key: str) -> str:
    """Ключ без значков: `97-enchant-sections` хранит секции со снятыми значками."""
    return re.sub(r"\s+", " ", ICONS.sub("", key)).strip()


def tight(key: str) -> str:
    """Ключ без значков и БЕЗ пробелов: куски оригинала не хранят пробел на месте переноса строки."""
    return re.sub(r"\s+", "", ICONS.sub("", key))


KEY_TAIL = re.compile(r"@[a-z_]+(?:\.[a-z_]+)*\.([a-z_]+)")   # последнее звено ключа клиента
HEAD_EN = re.compile(r"^(.+?) ([IVXLCDM]+)$")
HEAD_RU = re.compile(r"^(?:§.)*[^§]+?\s[IVXLCDM]+(?=§|\s)")


def is_enchant_head(text: str, enchants: set[str]) -> bool:
    match = HEAD_EN.match(text.strip())
    return bool(match) and match.group(1).lower() in enchants


def enchant_names() -> set[str]:
    """Имена зачарований строчными: SkyBlock (`terms`), ванильные (`76`) и все, у кого есть секция в `97`.

    ⚠️ `terms.of("enchant")` знает только зачарования SkyBlock: Protection,
    Respiration и Fortune туда не входят, и их секции не узнавались.
    """
    names = {name.lower() for name in terms.of("enchant")}
    for pack_name in ("76-enchant-names.json", "77-sb-enchants.json"):
        path = PACKS / pack_name
        if path.exists():
            pack = json.loads(path.read_text(encoding="utf-8"))
            for section in ("exact", "glossary"):
                names.update(key.lower() for key in (pack.get(section) or {}))
    path = PACKS / "97-enchant-sections.json"
    if path.exists():
        for key in json.loads(path.read_text(encoding="utf-8")).get("paragraphs") or {}:
            match = re.match(r"^(.+?) [IVXLCDM]+ ", key)
            if match:
                names.add(match.group(1).lower())
    return names


def section_originals(originals: dict, enchants: set[str]) -> dict[str, list]:
    """Цветные оригиналы СЕКЦИЙ зачарований, вырезанные из оригиналов целых блоков.

    Мод пишет в дамп блок зачарований одним абзацем («Growth V … Protection V …
    Reflection V …»), а перевод секции лежит в `97-enchant-sections` отдельно.
    Режем куски блока по заголовкам — имя зачарования и римский уровень — и
    получаем оригинал каждой секции. Ключ — без значков и пробелов (`tight`).
    """
    out: dict[str, list] = {}
    for pieces in originals.values():
        heads = [i for i, (_code, text) in enumerate(pieces) if is_enchant_head(text, enchants)]
        if not heads or heads[0] != 0:
            continue
        for start, end in zip(heads, heads[1:] + [len(pieces)]):
            part = pieces[start:end]
            key = tight(pkey.generalize("".join(text for _code, text in part)))
            out.setdefault(key, part)
    return out


def segments_of_markup(text: str) -> list[tuple[str, str]]:
    """Перевод с §-кодами -> куски (код цвета, текст). Жирный и курсив цвет не меняют."""
    out: list[tuple[str, str]] = []
    colour, buffer, i = "§7", "", 0
    while i < len(text):
        ch = text[i]
        if ch == "§" and i + 1 < len(text):
            letter = text[i + 1].lower()
            new = "§" + letter if letter in ccm.COLORS else "§7" if letter == "r" else colour
            if new != colour and buffer:
                out.append((colour, buffer))
                buffer = ""
            colour = new
            i += 2
            continue
        buffer += ch
        i += 1
    if buffer:
        out.append((colour, buffer))
    return out


def norm_code(code: str) -> str:
    return code[:2] if code.startswith("§") else "§7"


def wordless(pieces: list[tuple[str, str]], segments: list[tuple[str, str]]) -> str:
    """Цвет, который в оригинале красит СЛОВО, а в переводе остался только на числе или значке."""
    for colour in dict.fromkeys(norm_code(code) for code, _ in pieces):
        if colour in ("§7", "§8"):
            continue
        source_word = any(re.search("[A-Za-z]{3,}", HOLE.sub("", text))
                          for code, text in pieces if norm_code(code) == colour)
        ours = [text for code, text in segments if code == colour and text.strip()]
        if source_word and ours and not any(re.search("[A-Za-zА-Яа-яЁё]{2,}", HOLE.sub("", t)) for t in ours):
            return colour
    return ""


def judge(pieces: list[tuple[str, str]], segments: list[tuple[str, str]]) -> tuple[str, str]:
    """(вердикт, цвет): в порядке / потеря / утечка / слово без цвета / одноцветный.

    Потерю и утечку считает `check_color_markup.judge` — признак один на оба
    инструмента; здесь к нему добавлено только «слово без цвета».
    """
    marked = "".join(code + text for code, text in segments)
    verdict, colour = ccm.judge(pieces, marked)
    if verdict == "mono":
        return "одноцветный", ""
    if verdict == "loss":
        return "потеря", colour
    if verdict == "leak":
        return "утечка", colour
    gone = wordless(pieces, segments)
    if gone:
        return "слово без цвета", gone
    return "в порядке", ""


def fill_numbers(ru: str, pieces: list[tuple[str, str]]) -> str:
    """Перевод с дырками -> с живыми числами оригинала, как его видит раскраска в игре."""
    numbers = [m.group() for m in pkey.NUMBER.finditer("".join(text for _, text in pieces))]
    it = iter(numbers)
    return re.sub(r"\{n\}", lambda _m: next(it, "1"), ru)


def guess_cases(flat: list[dict], lines: Lines) -> None:
    """Раскрасить плоские переводы настоящей Java мода; результат кладёт в row["segments"]."""
    import check_paragraph_colors as stand
    cases = []
    for row in flat:
        pieces = [(NAME_OF_CODE.get(norm_code(code), "gray"), text) for code, text in row["pieces"]]
        body = collections.Counter()
        for name, text in pieces:
            body[name] += len(text.strip())
        body_name = body.most_common(1)[0][0] if body else "gray"
        aliases = {}
        for name, text in pieces:                      # как Paragraphs.aliases
            core = text.strip()
            if len(core) < 3 or name == body_name or core in aliases:
                continue
            hit = lines.lookup(core)
            if hit and hit[1].strip():
                aliases[core] = hit[1]
        cases.append({"pieces": pieces, "ru": fill_numbers(row["ru"], row["pieces"]), "aliases": aliases})
    result = stand.run_java(cases) if cases else []
    if result is None or len(result) != len(flat):
        print("  ⚠️ стенд Java не отработал — плоские переводы остались без вердикта")
        return
    for row, (_body, _painted, laid, _head) in zip(flat, result):
        row["segments"] = [(color_lore.COLOR_CODES.get(name, "§7"), text) for name, text in laid]


def audit_colour(paragraphs: list[dict], show: int) -> dict:
    originals = ccm.originals()
    by_loose: dict[str, list] = {}
    for key, pieces in originals.items():
        by_loose.setdefault(loose(key), pieces)
    enchants = enchant_names()
    by_section = section_originals(originals, enchants)
    counts = {p["text"]: p.get("count") or 0 for p in paragraphs}
    loose_counts: dict[str, int] = collections.Counter()
    for text, count in counts.items():
        loose_counts[loose(text)] += count

    report: dict[str, dict] = {}
    seen: set[str] = set()
    defects: dict[str, set[str]] = {}
    print("\n=== ЦВЕТ: переводы против цветных оригиналов ===")
    print(f"  оригиналов с цветными кусками: {len(originals)}")
    for name, mode in COLOUR_PACKS:
        path = PACKS / name
        if not path.exists():
            continue
        pack = json.loads(path.read_text(encoding="utf-8")).get("paragraphs") or {}
        lines = Lines(status.Dictionaries(groups={"full"}) if mode == "full" else status.Dictionaries(),
                      protected.mode_name_index())
        rows, flat = [], []
        tally = collections.Counter()
        sections = name.startswith("97-")
        for key, ru in pack.items():
            pieces = originals.get(key) or by_loose.get(loose(key))
            if not pieces and sections:
                pieces = by_section.get(tight(key))
            if not pieces:
                tally["нет цветного оригинала — проверить нечем"] += 1
                continue
            if sections and is_enchant_head(pieces[0][1], enchants):
                # ⚠️ Заголовок секции (имя зачарования) мод красит САМ, цветом
                # оригинала: он режет секцию на заголовок и тело. Судим тело —
                # иначе «потерей» выглядел бы синий цвет имени, которого в
                # переводе тела и быть не должно.
                pieces = pieces[1:]
                ru = HEAD_RU.sub("", ru, count=1).lstrip()
            row = {"key": key, "ru": ru, "pieces": pieces,
                   "shows": counts.get(key) or loose_counts.get(loose(key), 0)}
            if "§" in ru:
                # ⚠️ Ключ клиента («@enchantment.minecraft.smite») на экране — одно слово: «Небесная кара».
                # Доля цвета меряется по знакам, и 27 знаков ключа против семи у «Smite I» давали «утечку»
                # у верно размеченного имени (21.12). Меряем по последнему звену ключа.
                row["segments"] = segments_of_markup(KEY_TAIL.sub(lambda m: m.group(1), ru))
                row["guess"] = False
            else:
                row["guess"] = True
                flat.append(row)
            rows.append(row)
        guess_cases(flat, lines)
        bad = []
        for row in rows:
            unit = f"C|{name}|{row['key']}"
            if "segments" not in row:
                tally["плоский, догадка не посчитана"] += 1
                continue
            verdict, colour = judge(row["pieces"], row["segments"])
            if verdict == "одноцветный":
                tally["оригинал одноцветный"] += 1
                continue
            seen.add(unit)
            label = ("догадка: " if row["guess"] else "") + verdict
            tally[label] += 1
            if verdict != "в порядке":
                bad.append({"pack": name, "verdict": label, "colour": colour, "key": row["key"],
                            "ru": row["ru"], "shows": row["shows"]})
                defects.setdefault("colour:" + name, set()).add(unit)
        print(f"\n  {name} (режим {mode}): записей {len(pack)}")
        for label, n in tally.most_common():
            print(f"    {label:44s} {n:6d}")
        for row in sorted(bad, key=lambda r: -r["shows"])[:show]:
            print(f"      {row['shows']:6d} пок. [{row['verdict']} {row['colour']}] {row['key'][:70]}")
            print(f"             -> {row['ru'][:96]}")
        report[name] = {"mode": mode, "tally": dict(tally), "defects": sorted(bad, key=lambda r: -r["shows"])}
    return {"packs": report, "_seen": seen, "_defects": defects}


# ------------------------------------------------------------------ ПОДСАДКА

def selftest() -> bool:
    index = protected.name_index({"Crit Damage", "Catacombs", "Magic Find"})
    language = [
        ("Grants +1 Crit Damage per", "Даёт +1 Crit Damage per", ["per"]),            # беда со снимка
        ("x", "Даёт +5 Magic Find and +5% to", ["and", "to"]),                        # связка без имени справа
        ("x", "Продавай предметы прямо в меню обменов и cookie", ["cookie"]),
        ("x", "Нужна ступень Heart of the Mountain 5.", []),                          # связки внутри имени
        ("x", "Также доступно через /huntingtoolkit", []),                            # команда
        ("steve's Profile", "Профиль steve", []),                                       # владелец
        ("x", "Заходи на store.hypixel.net!", []),                                    # адрес
        ("x", "Даёт +5 к силе на 10 с", []),                                          # чистый русский
        ("x", "Достигни уровня Combat 5", []),                                        # слово с Заглавной — не проза
        ("x", "Бонус комплекта: One with the Fish (2/4)", []),                        # связка внутри имени
        ("x", "Сервер: mini{n}CQ", []),                                               # имя сервера с дыркой
        ("x", "{n} д назад player{n} начал: Island Size I", []),                     # ник с числом
        ("alex3's Profile", "Профиль alex3", []),
        ("x", "Даёт +5 ⟨из игры: respiration⟩ в", []),                              # ванильный @ключ
        ("x", "Содержимое Enchanted Book (@enchantment.minecraft.feather_falling VI)", []),
        ("x", "Добыча с Bat Piñata не засчитывается", []),                            # диакритика в имени
        ("x", "Возможные пары: {n}k-{n}k опыта", []),                                 # суффикс числа
        ("x", "Требуется: [MVP+] https://store.hypixel.net", []),
        ("x", "Нажми, чтобы осмотреть! collected_coins: {n}L", []),
        ("x", "Открывается покупкой у Oruo The Almighty в the Rift.", ["the"]),       # настоящая проза остаётся находкой
        # имя за заголовком — по месту, а не по виду
        ("Passive: Stuck in goo Prevents victims from walking", "Пассивно: Stuck in goo Не даёт жертве двигаться", []),
        ("Full Set Bonus: Efficient training ({n}/{n}) Every {n} Catacombs levels",
         "Бонус полного комплекта: Efficient training ({n}/{n}) За каждые {n} уровней Catacombs", []),
        ("Ability: Set  RIGHT CLICK Set your yaw and pitch.", "Способность: Set ПКМ Задаёт твои углы обзора (yaw и pitch).", []),
        ("Ability: Bone Shield Reduces the cooldown of bone plating", "Способность: Bone Shield Сокращает перезарядку bone plating",
         ["bone", "plating"]),                                                         # за именем — уже проза
        ("x", "Orbs are Fun Даёт +{n}% опыта из сфер опыта.", []),                     # связка внутри имени
        ("x", "Редко выпадает за убийство босса Vampire slayer.", ["slayer"]),         # хвост имени со строчной — находка
        ("x", "minecraft:barrier {n} компонент(ов)", []),
        ("x", "minecraft:waxed_oxidized_copper_chain {", []),
        ("x", "Стоимость xxxxxxx монет", []),
        ("x", "{n}:{n} am: начинается {n}-я Hoppity's Hunt", []),
        ("x", "C{n} — cat Помести это в проигрыватель", []),
        # ввод игрока — по форме ИСХОДНОЙ строки; тот же текст без такой формы остаётся находкой
        ('To Auctions: "wise dragon"', 'К аукционам: "wise dragon"', []),
        ("the query 'god potion'.", "по запросу 'god potion'.", []),
        ("matching the query 'Armor stand'.", "по запросу 'Armor stand'.", []),
        ("x", 'К аукционам: "wise dragon"', ["wise", "dragon"]),
        ("matching the query 'miner's'.", "по запросу 'miner's'.", []),                # апостроф внутри запроса
        ("Preset: my pumpkins", "Набор: my pumpkins", []),                                 # имя набора участка
    ]
    ok = True
    for source, result, want in language:
        got = prose_left(source, result, index)
        if got != want:
            print(f"  ПОДСАДКА (язык) не сошлась: «{result}» -> {got}, ждали {want}")
            ok = False
    stat = [("§7", "Grants "), ("§b", "+10✎ Intelligence"), ("§7", ".")]
    timed = [("§7", "Deals damage for "), ("§c", "5"), ("§7", " seconds to all nearby mobs around you")]
    click = [("§e", "RIGHT CLICK"), ("§7", " Shoots an arrow far away")]
    colour = [
        (stat, "§7Даёт §b+10✎ к интеллекту§7.", "в порядке"),
        (stat, "§7Даёт §b+10✎§7 к интеллекту.", "слово без цвета"),                   # беда со снимка
        (stat, "§7Даёт §f+10✎ к интеллекту§7.", "потеря"),
        (timed, "§7Наносит урон §c5 секунд всем мобам рядом с тобой", "утечка"),
        (click, "§eПКМ§7 Выпускает стрелу далеко", "в порядке"),                      # перевод короче — не дефект
        ([("§7", "Just gray text here")], "§7Просто серый текст", "одноцветный"),
    ]
    for pieces, ru, want in colour:
        got = judge(pieces, segments_of_markup(ru))[0]
        if got != want:
            print(f"  ПОДСАДКА (цвет) не сошлась: «{ru}» -> {got}, ждали {want}")
            ok = False
    if segments_of_markup("§7§9Имя§7 текст §lжирный") != [("§9", "Имя"), ("§7", " текст жирный")]:
        print("  ПОДСАДКА: разбор §-кодов разошёлся")
        ok = False
    # планка: ухудшение ловится, новое из данных ухудшением не считается
    global BASELINE
    import tempfile
    real = BASELINE
    with tempfile.TemporaryDirectory() as temp:
        BASELINE = Path(temp) / "baseline.json"
        accept({"L|a", "L|b", "L|c"}, {"mixed_line": {"L|a"}})
        worse, fresh = compare({"L|a", "L|b", "L|c", "L|d"}, {"mixed_line": {"L|a", "L|b", "L|d"}})
        calm = compare({"L|a", "L|b", "L|c"}, {"mixed_line": {"L|a"}})
    BASELINE = real
    if worse != {"mixed_line": ["L|b"]} or fresh != {"mixed_line": ["L|d"]} or calm != ({}, {}):
        print(f"  ПОДСАДКА (планка) не сошлась: ухудшения {worse}, новое {fresh}, покой {calm}")
        ok = False
    print(f"подсадка: {len(language)} случаев языка и {len(colour)} цвета, планка — "
          + ("все сошлись" if ok else "ЕСТЬ РАСХОЖДЕНИЯ"))
    return ok


# ------------------------------------------------------------------ ПЛАНКА

def digest(unit: str) -> str:
    return hashlib.sha1(unit.encode("utf-8")).hexdigest()[:12]


def compare(seen: set[str], defects: dict[str, set[str]]) -> tuple[dict, dict] | None:
    """(ухудшения, новые из данных) по категориям — или None, если планки нет."""
    if not BASELINE.exists():
        return None
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    base_seen = set(base.get("seen") or [])
    worse, fresh = {}, {}
    for category, units in defects.items():
        known = set((base.get("defects") or {}).get(category) or [])
        for unit in units:
            code = digest(unit)
            if code in known:
                continue
            (worse if code in base_seen else fresh).setdefault(category, []).append(unit)
    return worse, fresh


def accept(seen: set[str], defects: dict[str, set[str]]) -> None:
    BASELINE.write_text(json.dumps({
        "_comment": "Планка ревизии экрана (tools/screen_audit.py): хэши всего проверенного и "
                    "известных дефектов. Сторож ругается, когда проверенное в прошлый раз и бывшее "
                    "в порядке стало дефектом. Принять текущее: --accept.",
        "date": datetime.date.today().isoformat(),
        "seen": sorted(digest(unit) for unit in seen),
        "defects": {category: sorted(digest(unit) for unit in units) for category, units in defects.items()},
    }, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=int, default=8)
    ap.add_argument("--accept", action="store_true")
    ap.add_argument("--only", choices=("язык", "цвет"))
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if not selftest():
        return 2
    if args.selftest:
        return 0
    if args.accept and args.only:
        print("--accept только после полного прогона (без --only)")
        return 2

    paragraphs = json.loads(CORPUS.read_text(encoding="utf-8")).get("paragraphs") or []
    seen: set[str] = set()
    defects: dict[str, set[str]] = {}
    result: dict = {"date": datetime.datetime.now().isoformat(timespec="minutes")}
    if args.only != "цвет":
        language = audit_language(paragraphs, args.show)
        seen |= language.pop("_seen")
        defects.update(language.pop("_defects"))
        result["language"] = language
    if args.only != "язык":
        colour = audit_colour(paragraphs, args.show)
        seen |= colour.pop("_seen")
        defects.update(colour.pop("_defects"))
        result["colour"] = colour

    print("\n=== ИТОГ ===")
    for category in sorted(defects):
        print(f"  {category:36s} {len(defects[category]):6d}")
    if args.only:
        print(f"\nчастичный прогон (--only {args.only}): итог и планка не тронуты")
        return 0

    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nитог записан: {RESULT.relative_to(ROOT)}")
    if args.accept:
        accept(seen, defects)
        print(f"планка принята: {BASELINE.relative_to(ROOT)}")
        return 0
    verdict = compare(seen, defects)
    if verdict is None:
        print("планки нет — сторож молчит. Принять текущее: python tools/screen_audit.py --accept")
        return 0
    worse, fresh = verdict
    for category, units in sorted(fresh.items()):
        print(f"  новое из данных  {category:30s} +{len(units)}")
    if not worse:
        print("ухудшений нет: всё, что было в порядке, в порядке и сейчас")
        return 0
    print("\n⚠️ УХУДШЕНИЕ — было в порядке, стало дефектом:")
    for category, units in sorted(worse.items()):
        print(f"  {category}: {len(units)}")
        for unit in units[:args.show]:
            print(f"      {unit[:110]}")
    print("\nчинить причину; осознанно принять новое состояние: --accept")
    return 1


if __name__ == "__main__":
    sys.exit(main())
