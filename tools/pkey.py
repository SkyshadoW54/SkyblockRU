"""
Ключ абзаца и обобщение чисел — ОДНА реализация на весь проект.

⚠️ Зачем. Ключ абзаца строят ДВОЕ: мод в игре (`Paragraphs.key`) и скрипты
при сборке корпуса. Разойдутся хоть на пробел — перевод не найдётся НИ РАЗУ,
и беда будет тихой: ошибок нет, подсказки просто английские, будто словарь пуст.

Со стороны скриптов копий накопилось шесть, и одна уже разошлась: в
`measure_color.py` обобщение было `\\d+(?:[.,]\\d+)*%?` — с процентом на конце,
то есть «+20%» превращалось в «{n}», а у всех остальных в «{n}%». Такое
расхождение не ловится ничем, кроме случайного взгляда.

Здесь правила ровно те же, что в моде:
  * ЧИСЛО — цифры с разделителями внутри: «1,234», «2.5», «1,018.6»;
  * процент и значок в число НЕ входят: «+20%» -> «+{n}%»;
  * строки склеиваются ОДНИМ пробелом;
  * кусок короче двух строк абзацем не считается.

Сверяет обе стороны `tools/check_contract.py` — правишь тут, прогони его.
"""
from __future__ import annotations

import re
import unicodedata

# ⚠️ Ровно как в моде: цифры и разделители ВНУТРИ числа. Знак процента,
# значок и скобки остаются снаружи — они часть текста, а не значения.
# ⚠️ re.ASCII ОБЯЗАТЕЛЕН (11.11): питоновский `\d` ловит ЛЮБУЮ десятичную
# цифру Юникода, джавовский — только 0-9. Hypixel рисует значки цифрами
# чужих алфавитов («Applies the ४ Fighting booster» — деванагари, «Golden
# Chili Pepper ৫» — бенгальская). Без флага ключ корпуса получал `{n}`, мод
# держал «४» — перевод с дыркой лёг на живой ключ, и на экране вышло «{n}».
NUMBER = re.compile(r"\d+(?:[.,]\d+)*", re.ASCII)

# §-коды: в ключ они не входят никогда — один и тот же текст Hypixel красит
# по-разному у разных предметов, и с кодами словарь не совпал бы.
CODE = re.compile("§.")

MIN_LINES = 2

# Строка-заголовок зачарования: имя, римский уровень и, бывает, счётчик до следующей ступени
# («Compact VII 103,406», «Champion IX 2.7M») — ровно `Paragraphs.ENCHANT_HEAD`, сверяет check_contract.
# Число — как в строке или уже дыркой {n}: инструменты держат и то и другое. Группы: имя, уровень.
# ⚠️ Одна строка ничего не доказывает: «Sheep Minion I» неотличим от «Sharpness I». Мод ещё спрашивает
# зачарования предмета, а инструменты требуют ДВУХ таких строк в куске.
# ⚠️ До 25.12 копий было десять, и две из них уже разошлись с модом по счётчику.
ENCHANT_HEAD = re.compile(r"^([A-Z][A-Za-z' -]*)\s([IVXLC]+)(?: (?:[\d,.]+|\{n\})[kM]?)?$", re.ASCII)


def strip_codes(text: str) -> str:
    """Снять §-коды: ключ строится по чистому тексту."""
    return CODE.sub("", text)


def generalize(text: str) -> str:
    """Числа -> {n}. То же самое делает Translator при поиске."""
    return NUMBER.sub("{n}", text)


def key_of(lines: list[str], generalise: bool = True) -> str:
    """
    Ключ абзаца из его строк: снять коды, склеить пробелом, обобщить числа.

    ⚠️ Склейка ИМЕННО одним пробелом и ИМЕННО после снятия кодов — иначе ключ
    разойдётся с модом. Пустые строки сюда не передают: по ним кусок режется.
    """
    joined = " ".join(strip_codes(str(line)).strip() for line in lines).strip()
    # ⚠️ Двойные пробелы ВНУТРИ строки НЕ схлопываем (12.12, ревизия пары 2):
    # мод (`Paragraphs.key`) их хранит — «Ability: X  RIGHT CLICK». Схлопывание
    # давало 581 ключ корпуса и 195 ключей словарей, которых мод не строит.
    return generalize(joined) if generalise else joined


def is_paragraph(lines: list[str]) -> bool:
    """Годится ли кусок в абзац: не короче двух непустых строк."""
    return len([l for l in lines if strip_codes(str(l)).strip()]) >= MIN_LINES


def runs(lines: list[str]) -> list[list[str]]:
    """
    Режет строки на абзацы ПО ПУСТЫМ СТРОКАМ — единственный признак, который
    знает и мод. Строку-характеристику он обойти не умеет и вклеит её в абзац,
    поэтому и скрипты режут только так.
    """
    out: list[list[str]] = []
    run: list[str] = []
    for line in list(lines) + [""]:
        if strip_codes(str(line)).strip():
            run.append(str(line))
            continue
        if is_paragraph(run):
            out.append(run.copy())
        run = []
    return out


def every_line_marked(lines) -> bool:
    """Все ли строки куска начинаются со ЗНАЧКА — то есть это перечисление.

    ⚠️ ОДНА реализация на весь проект: тот же признак живёт в моде
    (`ColorLayout`: «у каждой строки свой знак — это перечисление»). Копии
    в этом проекте расходились молча уже трижды, а цена расхождения тут
    высокая: мод такой абзац НЕ склеивает, и если очередь считает его строки
    «закрытыми абзацем», они проваливаются между двумя системами — перевод
    куплен, а на экране английский.

    ⚠️ Знаком считается не-буква ЛИБО буква чужого алфавита: Hypixel берёт
    под иконки сингальскую «ථ», чамскую «ꨃ», тибетскую «࿉». За знаком обязан
    идти ПРОБЕЛ — иначе под правило попадают «[Lvl {n}] Frog Man» и «{s}»,
    где первый символ просто часть текста.
    """
    rows = [str(line).strip() for line in lines]
    if len(rows) < 2:
        return False
    for row in rows:
        if len(row) < 2 or row[1] != " ":
            return False
        first = row[0]
        if first.isdigit() or first.isspace():
            return False
        if first.isalpha():
            try:
                script = unicodedata.name(first).split()[0]
            except ValueError:
                script = ""
            if script in ("LATIN", "CYRILLIC"):
                return False
    return True


def moved_icons(ru: str, have: list[str], want: list[str], icon: re.Pattern, skip: str = "") -> str | None:
    """
    Перевод, где значки ключа `have` заменены значками ключа `want` (тот же текст, другой набор значков).

    Порядок значков в переводе тот же, что в ключе, — меняем по порядку. Другой (по-русски слова
    переставлены) — по самому значку, если он в ключе всегда заменяется одним и тем же. Иначе None.
    """
    marks = [c for c in ru if icon.match(c) and c not in skip]
    if len(have) != len(want):
        return None
    if marks == have:
        turn = iter(want)
        return "".join(next(turn) if icon.match(c) and c not in skip else c for c in ru)
    pairs: dict[str, set[str]] = {}
    for old, new in zip(have, want):
        pairs.setdefault(old, set()).add(new)
    if sorted(marks) != sorted(have) or any(len(new) > 1 for new in pairs.values()):
        return None
    return "".join(next(iter(pairs[c])) if icon.match(c) and c not in skip else c for c in ru)


_ICONS = re.compile("[❁❈❤✦ab]")
assert moved_icons("❈ защита от ❁ силы", ["❁", "❈"], ["a", "b"], _ICONS) == "b защита от a силы"
assert moved_icons("❁ сила и ❈ защита", ["❁", "❈"], ["a", "b"], _ICONS) == "a сила и b защита"
assert moved_icons("❤ и ❤ ✦", ["❤", "✦", "❤"], ["a", "✦", "b"], _ICONS) is None
assert moved_icons("❤ одно", ["❤", "✦"], ["a", "b"], _ICONS) is None


def main() -> int:
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    samples = [
        (["§7Grants §a+20%§7 chance", "§7to catch §dSea Creatures§7."],
         "Grants +{n}% chance to catch Sea Creatures."),
        (["Health: +293 (+40)"], "Health: +{n} (+{n})"),
        # двойной пробел внутри строки — как в моде, не схлопывать
        (["§6Ability: Instant Heal  §e§lRIGHT CLICK", "§7Heal for §c42"],
         "Ability: Instant Heal  RIGHT CLICK Heal for {n}"),
        (["You will earn 2% interest", "for your first 2 million coins."],
         "You will earn {n}% interest for your first {n} million coins."),
    ]
    bad = 0
    for lines, expect in samples:
        got = key_of(lines)
        ok = got == expect
        bad += not ok
        print(("  [ok] " if ok else "  [ПРОВАЛ] ") + got)
        if not ok:
            print("     ждали: " + expect)
    print()
    print("замечаний:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
