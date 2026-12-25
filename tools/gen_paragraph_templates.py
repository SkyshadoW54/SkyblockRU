# -*- coding: utf-8 -*-
"""
Шаблоны СЕМЕЙ абзацев из уже купленных переводов: `{x}` на месте имени.

Зачем. С 13.12 мод умеет абзац-шаблон (`core/ParagraphTemplates.java`): одна
запись «Upgrades the item to a {x} ✪! …» переводит абзац с ЛЮБЫМ именем,
в том числе с тем, которого ещё нет ни в корпусе, ни в словаре. Замер 13.12:
27 729 ждущих абзацев в 2 633 семьях, и у 562 семей уже есть переведённый
член — шаблон из него закрывает остальных бесплатно.

Семья — абзацы с одним скелетом, если заглавные слова, имена и значки
заменить на X (тот же признак, что делил входы прогона 12.12). Дырка `{x}` —
только то место, что МЕНЯЕТСЯ в семье и стоит в переводе ДОСЛОВНО: имена
в обычном режиме не переводим.

⚠️ ПРОВЕРКА ОБОИХ КРАЁВ, без неё шаблону не верим:
  1. обратная: шаблон, приложенный к КАЖДОМУ переведённому члену семьи,
     обязан дать его перевод знак в знак, вместе с §-кодами цвета. Не дал —
     перевод зависит от имени (род, падеж, цвет редкости, порядок имён),
     и шаблон уходит на ручную проверку;
  2. жадность: на ВСЁМ корпусе (и на абзацах «переводить нечего» тоже —
     в игре они придут так же) каждый захват `{x}` обязан быть именем:
     заглавные слова, значки, числа, запятые. Строчное слово в захвате
     («you», «and») значит, что `(.+?)` съел прозу, — шаблон снимается.

⚠️ Цвет. Перевод держим С §-кодами: плоский мод красит догадкой и заливает
абзац одним цветом, и имя потеряло бы цвет редкости. Цена — код перед именем
одного члена может не подойти другому; это и ловит обратная проверка, если
в семье переведены имена разного цвета. Шаблон из ОДНОГО примера этого знать
не может — поэтому он «на проверке», а не в словаре.

⚠️ Однострочные абзацы мод ищет построчным путём, а не абзацным
(`Paragraphs.MIN_LINES = 2`): шаблон до них не дойдёт, и в «закрыто» они
не считаются.

Что куда:
  src/.../packs/ru_ru/98-paragraph-templates.json — словарь (собирается тут,
      руками не править);
  data/work/paragraph_templates.json — РУЧНЫЕ решения: {ключ: {"status":
      "ok"|"bad", "ru": исправленный перевод, "note": …}} — невосстановимо;
  data/work/paragraph_templates_review.json — что ждёт ручной проверки
      (производный, перезаписывается).

Запуск:
  python tools/gen_paragraph_templates.py          сухой прогон: что выйдет
  python tools/gen_paragraph_templates.py --yes    записать словарь и очередь
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import para_templates as pt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "work"
CORPUS = WORK / "paragraphs.json"
DECISIONS = WORK / "paragraph_templates.json"
REVIEW = WORK / "paragraph_templates_review.json"
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
INDEX = PACKS / "index.json"
PACK_NAME = "98-paragraph-templates.json"
PACK = PACKS / "ru_ru" / PACK_NAME
ORIGIN = "item_lore"

# Имя: заглавные слова (с «of/the/de» между ними), дырки, значки и римские
# цифры. ⚠️ Тот же признак, что делил семьи при замере 13.12 — не менять
# порознь с замером: число семей поплывёт.
CAP = re.compile(r"(?:[A-Z][\w'\-]*|\{[ns]\}|[-✦❤❈☘⸕✧☠❁✎⫽♣☯]+)"
                 r"(?:\s+(?:of|the|de)?\s*(?:[A-Z][\w'\-]*|\{[ns]\}|[IVX]+))*")
# Строчные слова, которые бывают ВНУТРИ имён: «Aspect of the Dragons»,
# «Blizzard in a Bottle», «Salt and Pepper». Любое другое строчное слово
# в захвате — проза («worth», «while», «you»): `(.+?)` съел фразу.
# ⚠️ Первая версия признака (13.12) требовала «только заглавные слова и
# перечисленные значки» и сняла 72 шаблона, почти все — ложно: «of the»,
# значок ™, невидимый значок перед именем. Значки теперь не проверяем вовсе:
# прозу выдают СЛОВА, а не символы.
# 16.12: «to» — «Travel Scroll to the End», «Travel Scroll to Spider's Den».
NAME_LOWER = {"of", "the", "de", "in", "a", "an", "on", "and", "du", "la", "le", "von", "o", "to"}
LETTERS = re.compile(r"[^\W\d_]+")
SEC = re.compile("§.")
CYRILLIC = re.compile(r"[а-яёА-ЯЁ]")

# Сколько шаблонов на одну семью: «a» и «an», две раскладки строк — бывает
# больше одной рамки, но не десятки.
PER_FAMILY = 3
# Сколько переведённых членов семьи пробуем как образец (дальше — то же самое).
SAMPLES = 40


def family(text: str) -> str:
    key = CAP.sub("X", text)
    key = re.sub(r"(X[\s,]*)+", "X ", key)
    return re.sub(r"\s+", " ", key).strip()


def slots(text: str) -> list[str]:
    return [m.group() for m in CAP.finditer(text)]


def in_game(text: str) -> tuple[str, list[str]]:
    """Абзац, как его увидит мод: вместо {n} — разные числа, вместо {s} — ник."""
    numbers: list[str] = []

    def number(_m):
        numbers.append(str(len(numbers) + 2))
        return numbers[-1]

    return re.sub(r"\{n\}", number, text).replace("{s}", "Steve"), numbers


def filled(ru: str, numbers: list[str]) -> str:
    """Готовый перевод члена семьи с теми же числами, по порядку — как fillNumbers."""
    it = iter(numbers)
    return re.sub(r"\{n\}", lambda _m: next(it, "{n}"), ru).replace("{s}", "Steve")


def name_like(capture: str) -> bool:
    """Захват — имя (или список имён), а не кусок фразы."""
    if "{" in capture or not capture.strip() or CYRILLIC.search(capture):
        return False
    # ⚠️ 16.12: слово — это кусок МЕЖДУ ПРОБЕЛАМИ, а не между дефисами. Составное
    # имя «Hop-a-long», «Will-o'-wisp» начинается с заглавной и целиком имя;
    # прежний разбор по буквам видел в нём строчные «long», «wisp» и снимал как
    # жадные шаблоны двух крупнейших семей (350 и 132 ждущих абзаца). Прозу
    # по-прежнему выдаёт отдельное строчное слово: «to», «remove», «you».
    for token in capture.split():
        words = LETTERS.findall(token)
        if not words or words[0][0].isupper():
            continue
        if all(len(word) == 1 or word in NAME_LOWER for word in words):
            continue
        return False
    return True


def build(text: str, ru: str, varying: set[str]) -> tuple[str, str] | None:
    """Ключ и перевод шаблона: каждое меняющееся имя -> {x}, если оно ровно раз
    и в оригинале, и в переводе (с §-кодами: имя, разрезанное кодом, не берём)."""
    en, out, used = text, ru, 0
    for value in sorted((v for v in slots(text) if v in varying), key=len, reverse=True):
        if "{" in value or len(value) < 3:
            continue
        if en.count(value) == 1 and out.count(value) == 1:
            en, out = en.replace(value, "{x}"), out.replace(value, "{x}")
            used += 1
    return (en, out) if used else None


def crosses_frame(template: pt.Template, caught: list[str]) -> bool:
    """Захват содержит кусок текста САМОГО шаблона — значит `(.+?)` проскочил
    границу: «◆ Not maxed enchantments: › {x}→V, {x}→VI» съел в первую дырку
    «Bane Of Arthropods V→VII › Cleave». Заглавные слова и стрелки признак
    имени пропускает, а это не одно имя, а целый список."""
    frame = [part.strip() for part in re.split(r"\{[nsx]\}", template.key)]
    # ⚠️ 16.12: короткое СЛОВО рамки («of», «at», «to») границей не считаем —
    # оно стоит и внутри имён: «There are {n} of {x} for sale…» снимался на
    # «Aspect of the Dragons», «Located in {x} at {x}.» — на «Backwater Bayou»
    # (подстрока «at»). Проскок через такое слово всё равно выдаст `name_like`:
    # вместе с ним в захват попадает строчное слово фразы. Значки и стрелки
    # («→V», «➜») остаются признаком при любой длине.
    frame = [part for part in frame
             if len(part) >= 2 and not (len(part) < 4 and part.replace(" ", "").isalpha())]
    return any(part in x for x in caught for part in frame)


class LineCover:
    """Переводится ли абзац ПОСТРОЧНО — каждой строкой.

    ⚠️ Шаблон абзаца стоит в очереди мода РАНЬШЕ строк (`Paragraphs` ищет
    абзац, и только потом строки), значит он ПЕРЕБЬЁТ построчный перевод.
    А тот часто — решение: заказы Bazaar 12.12 переводятся правилом строки
    «ПРОДАЖА {n}x X по {n} за шт.», а купленные абзацы той же семьи говорят
    «ПРОДАТЬ … по {n} за штуку». Шаблон из них молча заменил бы решение
    на 670 абзацах.

    ⚠️ `make_queue.already_translated` точные записи словарей «из игры» (90)
    не считает — «Your order:» лежит там и в игре переводится, а по его счёту
    нет. Поэтому точные записи берём из ВСЕХ включённых словарей сами
    (кроме своего выхода и режимных).
    """

    def __init__(self):
        from make_queue import already_translated, covered_by_rule
        self._rule = covered_by_rule
        known, _guarded, self._covered = already_translated()
        self._known = set(known)
        for path in sorted((PACKS / "ru_ru").glob("*.json")):
            if path.name == PACK_NAME:
                continue
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or doc.get("group") or doc.get("default") is False:
                continue
            self._known.update((doc.get("exact") or {}).keys())
        self._cache: dict[int, bool] = {}

    def line(self, line: str) -> bool:
        line = line.strip()
        return not line or line in self._known or self._rule(line, self._covered)

    def __call__(self, para: dict) -> bool:
        key = id(para)
        if key not in self._cache:
            lines = para.get("lines") or []
            self._cache[key] = bool(lines) and all(self.line(x) for x in lines)
        return self._cache[key]


_SECTION = re.compile(r"^(?:([A-Z][A-Za-z' -]*?) )?(?:[{]x[}]|[IVXLC]+)(?: [{]n[}][kM]?)? (.+)$")
_SECTION_NAMES: set[str] = set()


def enchant_section(key: str) -> bool:
    """Шаблон — одно описание зачарования («Luck {x} Increases…», «{x} Convert {n}% of…»).

    ⚠️ 25.12: такие шаблоны не нужны и вредны. Секции на все уровни пишет `gen_enchant_sections.py`
    точными ключами и с цветом, а «{x} Convert {n}% of Mana…» в начале абзаца съедал в дырку ВСЕ
    зачарования выше вместе с описаниями: они оставались английскими и слипались в прозу.
    """
    import enchant_bodies
    import gen_abilities

    if not _SECTION_NAMES:
        path = PACKS / "ru_ru" / "97-enchant-sections.json"
        entries = json.loads(path.read_text(encoding="utf-8")).get("paragraphs") or {} if path.exists() else {}
        _SECTION_NAMES.update(m.group(1) for m in map(re.compile(r"^([A-Z][A-Za-z' -]*?) [IVXLC]+ ").match, entries) if m)
        _SECTION_NAMES.add("")
    match = _SECTION.match(key)
    if match is None:
        return False
    name, body = match.groups()
    if name in _SECTION_NAMES:
        return True
    body = gen_abilities.canon(body)
    return enchant_bodies.russian(body) is not None


def captures(template: pt.Template, source: str) -> list[str]:
    m = template.pattern.match(source)
    if not m:
        return []
    return [m.group(i + 1) for i, kind in enumerate(template.kinds) if kind == "x"]


class Candidate:
    __slots__ = ("key", "ru", "template", "family", "covers", "agree", "disagree",
                 "names", "status", "note", "example", "overrides", "typed")


def candidates(paragraphs: list[dict], lines: LineCover) -> list[Candidate]:
    families: dict[str, list[dict]] = collections.defaultdict(list)
    for para in paragraphs:
        if not para.get("nothing") or para.get("ru"):
            families[family(para["text"])].append(para)

    found: list[Candidate] = []
    for skel, members in families.items():
        done = [p for p in members if p.get("ru")]
        todo = [p for p in members if not p.get("ru") and not p.get("nothing")
                and len(p.get("lines") or []) >= 2]
        if not done or not todo:
            continue
        # Закрытое строками — не наша работа (и не повод перебивать решение).
        todo = [p for p in todo if not lines(p)]
        if not todo:
            continue
        cols = [slots(p["text"]) for p in members]
        width = collections.Counter(len(c) for c in cols).most_common(1)[0][0]
        same = [c for c in cols if len(c) == width]
        varying: set[str] = set()
        for i in range(width):
            values = {c[i] for c in same}
            if len(values) > 1:
                varying |= values
        if not varying:
            continue

        games = {id(p): in_game(p["text"]) for p in members}
        seen: set[str] = set()
        options: list[Candidate] = []
        for sample in done[:SAMPLES]:
            made = build(sample["text"], sample["ru"], varying)
            if not made or made[0] in seen or enchant_section(made[0]):
                continue
            seen.add(made[0])
            template = pt.compile_template(made[0], made[1], {ORIGIN})
            if template is None:
                continue
            c = Candidate()
            c.key, c.ru, c.template, c.family = made[0], made[1], template, skel
            c.covers = {id(p) for p in todo if pt.apply(template, games[id(p)][0]) is not None}
            c.agree, c.disagree, c.names, c.overrides, c.typed = 0, [], set(), 0, False
            for q in done:
                source, numbers = games[id(q)]
                out = pt.apply(template, source)
                if out is None:
                    continue
                if out == filled(q["ru"], numbers):
                    c.agree += 1
                    # ⚠️ Кортеж захватов ОДНОГО абзаца, а не имена порознь:
                    # у абзаца с двумя дырками два имени, а образец один.
                    c.names.add(tuple(captures(template, source)))
                else:
                    c.disagree.append({"text": q["text"], "ru": q["ru"], "template_gives": out})
            c.example = sample
            if c.covers:
                options.append(c)

        # Жадно: лучший по охвату, потом следующий — только если закрывает НОВОЕ.
        taken: set[int] = set()
        options.sort(key=lambda c: (-len(c.covers), len(c.disagree), -c.agree))
        for c in options:
            fresh = c.covers - taken
            if not fresh:
                continue
            taken |= c.covers
            found.append(c)
            if sum(1 for f in found if f.family == skel) >= PER_FAMILY:
                break
    return found


# Известные ошибки КУПЛЕННЫХ переводов, которые шаблон размножил бы: словарь
# категорий мобов даёт модели именительный падеж, и вышло «урона против
# Эндерский мобов» (22 абзаца корпуса, 13.12). Такой шаблон — только руками.
def _mob_categories() -> list[str]:
    """Русские названия категорий мобов из `46-mob-categories` (без значка)."""
    path = PACKS / "ru_ru" / "46-mob-categories.json"
    if not path.exists():
        return []
    exact = json.loads(path.read_text(encoding="utf-8")).get("exact") or {}
    return sorted({value.split(" ", 1)[-1] for value in exact.values() if value.strip()}, key=len, reverse=True)


# ⚠️ Признак — по ДАННЫМ (названия категорий из словаря), а не по форме слова:
# первая версия «[А-ЯЁ]… мобов» ловила и «Типы мобов», «Наносит мобам».
_CATEGORIES = _mob_categories()
SUSPECT = [
    (re.compile("(?:" + "|".join(map(re.escape, _CATEGORIES)) + r")\s+моб(?:ы|ов|ам|ами|ах)\b"),
     "«Эндерский мобов»: падеж категории"),
] if _CATEGORIES else []


def hand_made(found: list[Candidate], decisions: dict) -> list[Candidate]:
    """Ручные шаблоны, которых генератор сам не вывел, — тоже кандидаты.

    ⚠️ 16.12: до этого решение «ok» с ключом, которого нет среди найденных,
    уезжало в словарь МИМО проверки жадности — а руками как раз и пишут то,
    что генератор вывести не смог: перевод без рода и падежа («Если снова
    найдёшь {x}…» вместо «За повторную Bertha»), рамку поуже. Проверка обоих
    краёв нужна им больше всех, поэтому они идут тем же кругом, что найденные:
    захват на всём корпусе — имя, построчный перевод не перебит.
    """
    known = {c.key for c in found}
    made: list[Candidate] = []
    for key, decision in decisions.items():
        if decision.get("status") != "ok" or key in known or not decision.get("ru") or enchant_section(key):
            continue
        template = pt.compile_template(key, decision["ru"], {ORIGIN})
        if template is None:
            print(f"  ⚠️ ручной шаблон не собрался (дырки не сходятся или своего текста "
                  f"меньше {pt.MIN_LITERAL} знаков): {key[:90]}")
            continue
        c = Candidate()
        c.key, c.ru, c.template, c.family = key, decision["ru"], template, ""
        c.covers, c.agree, c.disagree, c.names, c.overrides = set(), 0, [], set(), 0
        c.status, c.note, c.example = "ok", decision.get("note") or "написан вручную", None
        c.typed = bool(decision.get("typed"))
        made.append(c)
    return made


def classify(found: list[Candidate], decisions: dict) -> None:
    for c in found:
        decision = decisions.get(c.key) or {}
        # ⚠️ "typed": true — в дырке стоит текст, НАБРАННЫЙ ИГРОКОМ (имя набора
        # участка: строчные слова, несколько слов через пробел). Именем по форме он не
        # выглядит, а шаблон с захватом — единственный законный способ его
        # перевести: точной записью такой абзац держать нельзя
        # (`check_nicknames.TYPED`). Проверку «захват — имя» такому шаблону
        # снимаем, проскок через рамку проверяем по-прежнему.
        c.typed = bool(decision.get("typed"))
        if decision.get("status") == "bad":
            c.status, c.note = "bad", decision.get("note") or "снят вручную"
        elif decision.get("status") == "ok":
            c.status, c.note = "ok", decision.get("note") or "проверен вручную"
            if decision.get("ru"):
                c.ru = decision["ru"]
        elif any(rx.search(SEC.sub("", c.ru)) for rx, _why in SUSPECT):
            c.status, c.note = "review", next(why for rx, why in SUSPECT if rx.search(SEC.sub("", c.ru)))
        elif c.disagree:
            c.status, c.note = "review", f"расходится с {len(c.disagree)} готовыми переводами семьи"
        elif c.overrides:
            c.status, c.note = "review", f"перебьёт построчный перевод {c.overrides} абзацев"
        elif len(c.names) >= 2:
            c.status, c.note = "confirmed", f"подтверждён {c.agree} переводами с разными именами"
        else:
            c.status, c.note = "review", "один образец — род и цвет имени не проверены"


def greedy_pass(found: list[Candidate], paragraphs: list[dict], statuses: set[str],
                lines: LineCover | None = None):
    """Шаблоны, которые на корпусе захватывают не имя, — снять. Возвращает
    (снятые: ключ -> примеры, закрыто ждущих, закрыто «нечего переводить»).
    С `lines` ещё считает у кандидатов `overrides` — сколько построчно
    переведённых абзацев шаблон перебил бы."""
    index = pt.Index()
    by_key = {}
    if lines is not None:
        for c in found:
            c.overrides = 0
    for c in found:
        if c.status in statuses:
            t = pt.compile_template(c.key, c.ru, {ORIGIN})
            if t is not None:
                index.add(t)
                by_key[c.key] = c
    index.seal()
    bad: dict[str, list[str]] = collections.defaultdict(list)
    closed, closed_nothing = [], []
    for para in paragraphs:
        if para.get("ru") or len(para.get("lines") or []) < 2:
            continue
        source, _numbers = in_game(para["text"])
        hit = index.best(source, ORIGIN)
        if hit is None:
            continue
        template, _text = hit
        caught = captures(template, source)
        free = by_key[template.key].typed
        if (not free and not all(name_like(x) for x in caught)) or crosses_frame(template, caught):
            if len(bad[template.key]) < 5:
                bad[template.key].append(" | ".join(caught)[:120])
            continue
        if lines is not None and lines(para):
            by_key[template.key].overrides += 1
            continue
        (closed_nothing if para.get("nothing") else closed).append((para, template.key))
    return bad, closed, closed_nothing


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Шаблоны семей абзацев из готовых переводов")
    parser.add_argument("--yes", action="store_true", help="записать словарь и очередь проверки")
    parser.add_argument("--dump", help="все кандидаты с приговором в json: почему у семьи нет шаблона")
    args = parser.parse_args()

    paragraphs = json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]
    decisions = {}
    if DECISIONS.exists():
        decisions = json.loads(DECISIONS.read_text(encoding="utf-8")).get("templates") or {}

    lines = LineCover()
    found = candidates(paragraphs, lines)
    by_hand = hand_made(found, decisions)
    found += by_hand
    # Сколько построчно переведённых абзацев перебьёт каждый — до разбора:
    # от этого зависит, едет ли шаблон сам или ждёт проверки.
    for c in found:
        c.status = "review"
    greedy_pass(found, paragraphs, {"review"}, lines)
    classify(found, decisions)

    # Жадность — по кругу: снятый шаблон отдаёт абзацы соседям, проверяем снова.
    ship = {"confirmed", "ok"}
    greedy: dict[str, list[str]] = {}
    for _round in range(5):
        bad, closed, closed_nothing = greedy_pass(found, paragraphs, ship | {"review"}, lines)
        if not bad:
            break
        greedy.update(bad)
        for c in found:
            if c.key in bad:
                c.status, c.note = "greedy", "захват на корпусе — не имя: " + "; ".join(bad[c.key][:2])
    # ⚠️ И ЕЩЁ РАЗ — БЕЗ ШАБЛОНОВ НА ПРОВЕРКЕ (20.12). Круг выше ставит рядом кандидатов
    # «review», а в словарь они не едут: точный кандидат забирал у общего шаблона абзацы
    # с прозой в дырке, общий выглядел чистым и уезжал один. 19.12 так вышел
    # «{x} (Mining) Grants {n}→+{n} {x}.»: на экране «Даёт 2→+3 Gemstone Fortune while Mayor
    # Cole's Mining Fiesta perk is active.» — смесь языков, пока точный шаблон ждал проверки.
    # Раньше этот проход только считал закрытое, а найденную жадность выбрасывал.
    for _round in range(5):
        bad, closed, closed_nothing = greedy_pass(found, paragraphs, ship, lines)
        if not bad:
            break
        greedy.update(bad)
        for c in found:
            if c.key in bad:
                c.status = "greedy"
                c.note = "захват на корпусе — не имя (без шаблонов на проверке): " + "; ".join(bad[c.key][:2])

    counts = collections.Counter(c.status for c in found)
    waiting = sum(1 for p in paragraphs if not p.get("ru") and not p.get("nothing")
                  and len(p.get("lines") or []) >= 2)
    print(f"корпус: {len(paragraphs)} абзацев; ждут перевода (2+ строки): {waiting}")
    print(f"шаблонов найдено: {len(found)} — " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
    print(f"  в словарь (confirmed + ok): {counts['confirmed'] + counts['ok']}; "
          f"закроют ждущих абзацев: {len(closed)}; "
          f"переведут «нечего переводить»: {len(closed_nothing)}")
    _b, closed_all, _n = greedy_pass(found, paragraphs, ship | {"review"}, lines)
    print(f"  после ручной проверки ещё {len(closed_all) - len(closed)} "
          f"(шаблонов на проверке: {counts['review']})")
    for key, examples in list(greedy.items())[:8]:
        print(f"  снят как жадный: {key[:80]}\n      захват: {examples[0]}")

    by_template = collections.Counter(key for _p, key in closed)
    print("\nкрупнейшие шаблоны словаря:")
    ru_of = {c.key: c.ru for c in found}
    for key, n in by_template.most_common(12):
        print(f"  {n:5}  {key[:100]}\n         {ru_of[key][:100]}")
    if closed_nothing:
        print("\nабзацы «нечего переводить», которые шаблон переведёт (первые 5):")
        for para, key in closed_nothing[:5]:
            print(f"  {para['text'][:100]}\n      ← {key[:80]}")

    if by_hand:
        print(f"\nручные шаблоны, которых генератор сам не вывел ({len(by_hand)}):")
        for c in sorted(by_hand, key=lambda c: -by_template[c.key]):
            flag = "" if c.status in ship else f"  ⚠️ НЕ ЕДЕТ — {c.status}: {c.note[:90]}"
            over = f"; перебил бы построчный перевод: {c.overrides}" if c.overrides else ""
            print(f"  {by_template[c.key]:5}  {c.key[:90]}{over}{flag}")

    # Ручные шаблоны, которых генератор сам не нашёл, уже стоят среди `found`
    # (`hand_made`) и прошли тот же круг жадности: снятый не едет.
    shipped = {c.key: c.ru for c in found if c.status in ship}
    before = {}
    if PACK.exists():
        before = json.loads(PACK.read_text(encoding="utf-8")).get("paragraphs") or {}
    gone = sorted(set(before) - set(shipped))
    changed = sorted(k for k in set(before) & set(shipped) if before[k] != shipped[k])
    print(f"\nсловарь: шаблонов {len(before)} → {len(shipped)} "
          f"(новых {len(set(shipped) - set(before))}, уйдут {len(gone)}, с другим переводом {len(changed)})")
    status_of = {c.key: f"{c.status}: {c.note}" for c in found}
    for key in gone[:20]:
        print(f"  уйдёт: {key[:90]}\n         {status_of.get(key, 'генератор его больше не находит, ручного перевода нет')[:110]}")
    for key in changed[:20]:
        print(f"  другой перевод: {key[:90]}\n         было:  {before[key][:100]}\n         стало: {shipped[key][:100]}")

    if args.dump:
        # «Почему у семьи нет шаблона»: все кандидаты с приговором, а не только
        # те, что ждут проверки (снятые как жадные и отбракованные в очередь
        # проверки не попадают, и разбирать их приходилось временным скриптом).
        rows = [{"key": c.key, "ru": c.ru, "status": c.status, "note": c.note,
                 "covers": len(c.covers), "closes": by_template[c.key], "agree": c.agree,
                 "disagree": c.disagree[:3], "overrides": c.overrides, "family": c.family}
                for c in sorted(found, key=lambda c: -len(c.covers))]
        Path(args.dump).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"все кандидаты с приговором — {args.dump} ({len(rows)})")

    if not args.yes:
        print("\nсухой прогон. Записать: --yes")
        return 0

    pack = {
        "id": "paragraph-templates",
        "priority": 22,
        "_comment": "Шаблоны СЕМЕЙ абзацев: {x} — имя, {s} — ник, {n} — число. "
                    "Собирается автоматически tools/gen_paragraph_templates.py из "
                    "data/work/paragraphs.json и ручных решений "
                    "data/work/paragraph_templates.json — правь их, а не этот файл. "
                    "Старый jar такие ключи не находит (вреда нет); работает с 0.2.41.",
        "only": [ORIGIN],
        "paragraphs": dict(sorted(shipped.items())),
    }
    PACK.write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nзаписано: {PACK.relative_to(ROOT)} — шаблонов {len(before)} → {len(shipped)}")

    review = []
    for c in sorted(found, key=lambda c: -len(c.covers)):
        if c.status != "review":
            continue
        review.append({
            "key": c.key, "ru": c.ru, "note": c.note, "covers": len(c.covers),
            "example": {"text": c.example["text"], "ru": c.example["ru"]},
            "disagree": c.disagree[:3],
        })
    REVIEW.write_text(json.dumps({"_comment": "Шаблоны на ручную проверку (род, цвет имени). "
                                  "Решение — в paragraph_templates.json: status ok/bad, "
                                  "при нужде ru. Файл производный, перезаписывается.",
                                  "templates": review}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"на проверку: {REVIEW.relative_to(ROOT)} ({len(review)})")

    # Не вписал в index.json — молча не загрузится. Формат — как у
    # merge_paragraphs (indent=1, список по алфавиту), иначе дифф на весь файл.
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    order = index.setdefault("languages", {}).setdefault("ru_ru", [])
    if PACK_NAME not in order:
        order.append(PACK_NAME)
        order.sort()
        INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"вписан в {INDEX.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
