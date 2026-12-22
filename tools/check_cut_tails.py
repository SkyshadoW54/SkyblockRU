# -*- coding: utf-8 -*-
"""
ОБРЫВЫ ПЕРЕВОДОВ — перевод абзаца кончается на полуслове.

Беда, ради которой написано (12.12). Бонус комплекта Skeletor игрок видел
109 раз, и все 109 — «…за каждые 1000 Skelet»: у оплаченного перевода
отрезан хвост. Поиском по словарям нашлось ещё 22 таких же («…чтобы
раскрыть его полную», «…у многих остров», «…и при откр», «…к твоему Worn
Hun») — 10 в обычном переводе, то есть у всех игроков, 13 в режиме full.
Ни один сторож их не видел: дырки {n} на месте, значки на месте, имена
на месте — проверки смотрят СОСТАВ, а не КОНЕЦ.

Признаки (все три — по сравнению с ключом, а не по одному переводу):
  * обрубок английского слова: последнее латинское слово перевода — НАЧАЛО
    слова из ключа, а не слово целиком («Skelet» при «Skeletor»);
  * перевод кончается служебным словом («в», «и», «от», «полную»…), а ключ —
    нет (ключ «…for every» оборван сам — тогда и перевод вправе);
  * у ключа точка в конце, у перевода — буква (длинный абзац, не надпись).
Время «{n} с», «{n}м» служебным словом не считается — это секунды.

⚠️ Третий признак шумит: в коротких надписях точку убирают нарочно
(правило проекта), и полный перевод без точки от обрыва не отличить.
Такие записи — в KNOWN_OK, ПО КЛЮЧУ и с причиной. Новая ложная находка —
туда же, но только посмотрев перевод глазами целиком.

Чинить находку — в ИСТОЧНИКЕ: обычный режим — `data/work/paragraphs.json`
(поле ru) и `merge_paragraphs.py`; режим full — `data/work/full_paragraphs_ru.json`
и `gen_full_paragraphs.py --write`. Словарь руками не править.

    python tools/check_cut_tails.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"
FILES = ("96-paragraphs.json", "86-full-paragraphs.json")

CODE = re.compile("§.")
ICONS = "".join(chr(c) for c in range(0xE000, 0xF900))
WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+")
END = ".!?…)»\"'"
TIME_TAIL = re.compile(r"(\{n\}|\d)\s?(с|мин|м|ч|д|%)$")
SERVICE = {"в", "и", "на", "к", "ко", "с", "со", "по", "за", "у", "о", "об", "для", "от",
           "до", "из", "при", "над", "под", "что", "чтобы", "а", "но", "или", "его", "её",
           "их", "твой", "твоего", "твоей", "твоему", "свою", "своей", "полную", "каждую",
           "каждый", "каждые", "этого"}
EN_SERVICE = {"in", "and", "of", "the", "for", "every", "to", "a", "an", "with", "on",
              "at", "by", "from", "your", "its", "each", "per", "or", "into", "near"}

# Ложные находки третьего признака: перевод ПОЛНЫЙ, точку убрали нарочно.
# ключ -> причина
KNOWN_OK = {
    "Blue Cheese Goblin Omelette Part Adds +{n} Level to all of your unlocked "
    "Heart of the Mountain perks.": "полный перевод, без точки (проверено 12.12)",
    # Оборван САМ КЛЮЧ (подсказку сняли на полуслове) — перевод обрывается вместе с ним (22.12)
    "Ability: Ether Transmission  SNEAK RIGHT CLICK Teleport to your targeted block up":
        "ключ оборван на «up to»",
    "This item can be reclaimed! Use /reclaim to take back what's": "ключ оборван на «what's»",
    "▶ Special Fragments ▶ Mob Drops ▶ Secret Drops ▶ Catacombs Misc.":
        "пункты меню, точка не нужна",
    "Piece Bonus: Florist Complete Garden Visitor Offers to gain ☘ Farming Fortune.":
        "полный перевод, без точки (проверено 12.12)",
    "Piece Bonus: Florist Complete Garden Visitor Offers to gain " + chr(0xE051) +
    " Farming Fortune.": "полный перевод, без точки (проверено 12.12)",
}


def clean(text: str) -> str:
    return CODE.sub("", text).rstrip().rstrip(ICONS + " ")


def verdict(key: str, ru: str) -> str | None:
    """Причина считать перевод оборванным или None."""
    k, r = clean(key), clean(ru)
    if not k or not r or r[-1] in END or TIME_TAIL.search(r):
        return None
    key_words = WORD.findall(k)
    last_ru = (WORD.findall(r) or [""])[-1]
    last_key = (key_words or [""])[-1].lower()
    if re.fullmatch(r"[A-Za-z]+", last_ru) and last_ru not in key_words \
            and any(w.startswith(last_ru) for w in key_words) and last_ru + "s" not in key_words:
        return "обрубок английского слова «%s»" % last_ru
    if last_ru.lower() in SERVICE and r.endswith(last_ru) and last_key not in EN_SERVICE:
        return "кончается служебным словом «%s»" % last_ru
    if k[-1] == "." and r[-1].isalpha() and len(k) > 60:
        return "у ключа точка, перевод кончается буквой"
    return None


# Подсадка: сторож обязан ловить живые обрывы 12.12 и молчать на законном.
SEED = [
    ("Full Set Bonus: Skeletor ({n}/{n}) Grants +{n} Strength for every {n} Skeletor kills",
     "Бонус полного комплекта: Skeletor ({n}/{n}) Даёт +{n} к силе за каждые {n} Skelet", True),
    ("Reach {n} kills to unlock its full potential.",
     "Набери {n} убийств, чтобы раскрыть его полную", True),
    ("Fishing Hotspots grant bonus stats when fishing in them. They can be found around many islands.",
     "Горячие точки дают дополнительные характеристики. Их можно найти у многих остров", True),
    ("Grants +{n} Strength and +{n} Defense every minute spent in the Dungeon.",
     "Даёт +{n} к силе и +{n} к защите за каждую минуту в", True),
    ("Converts your Intelligence into Mining Speed.", "Превращает твой интеллект в", True),
    # законное: ключ оборван сам, единственное число имени, секунды, оборванный ключ, точка на месте
    ("Converts your Intelligence into", "Превращает твой интеллект в", False),
    ("Tunnels are contested by many creatures, Groundhogs included",
     "За туннели борются многие существа, в том числе и Groundhog", False),
    ("Take {n}% less damage from \u2299 Ender mobs", "Получай на {n}% меньше урона от \u2299 мобов End", True),
    ("Active Events: Jacob's Farming Contest {n}m {n}s",
     "Идут события: Jacob's Farming Contest {n}м {n}с", False),
    ("Ability: Stored Potential Grants +{n} Mining Speed for every",
     "Способность: Stored Potential Даёт +{n} Mining Speed за каждый", False),
    ("Reach {n} kills to unlock its full potential.",
     "Набери {n} убийств, чтобы раскрыть его полную силу.", False),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bad = 0
    for key, ru, expect in SEED:
        got = verdict(key, ru) is not None
        if got != expect:
            bad += 1
            print(f"  СЛОМАН САМ СТОРОЖ: ждали {'находку' if expect else 'тишину'} на …{ru[-50:]!r}")

    found = 0
    for name in FILES:
        path = PACKS / name
        if not path.exists():          # режимный словарь есть только на машине разработки
            continue
        pack = json.loads(path.read_text(encoding="utf-8"))
        for section in ("paragraphs", "exact"):
            for key, ru in (pack.get(section) or {}).items():
                if key in KNOWN_OK or not isinstance(ru, str):
                    continue
                why = verdict(key, ru)
                if why:
                    found += 1
                    print(f"  {name} [{section}] {why}")
                    print(f"     EN …{clean(key)[-90:]}")
                    print(f"     RU …{clean(ru)[-90:]}")

    print()
    if bad or found:
        print(f"СЛОМАНО: {bad + found}" + (f" (обрывов {found})" if found else ""))
        return 1
    print(f"обрывов переводов нет ({len(SEED)} случаев подсадки, ложных по ключу {len(KNOWN_OK)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
