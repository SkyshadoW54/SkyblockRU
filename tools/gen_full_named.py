# -*- coding: utf-8 -*-
"""
Строки «подпись: Имя», в которых режим полного перевода оставлял имя английским, хотя знает его.

    python tools/gen_full_named.py             сухой прогон: сколько строк и какие
    python tools/gen_full_named.py --show 60   показать первые 60
    python tools/gen_full_named.py --write     записать в `data/work/full_strings.json`, раздел `named`

Зачем (25.12). `exact` движок ищет РАНЬШЕ правил. Обычный словарь держит точную запись «Held Item: Combat Exp Boost» →
«Предмет в руке: Combat Exp Boost», и она глушит правило режима «Held Item: X» → «Предмет в руке: <имя по словарю>»:
«Ускорение опыта боя» режим знал, а на экране стоял английский. Замер по дампу: 1 980 таких строк, 68 тысяч показов.

Как. Берём все точные записи ОБЫЧНЫХ словарей, где в переводе осталась латиница, и ставим русские имена режима —
только там, где имя стоит само по себе: в начале строки, после «: », скобки, запятой или знака. Посреди фразы падеж
машинно не вывести, такие строки не трогаем. Не закрылось хотя бы одно слово — строку не берём.

Записанное руками (`strings`) сильнее: свою запись инструмент туда не ставит. Дальше — `gen_full_strings.py --write`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from gen_full_rows import latin, visible  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
SOURCE = ROOT / "data" / "work" / "full_strings.json"
SEC = re.compile("§.")
# Словари режима с именами, от слабого к сильному: у точных записей побеждает меньший priority.
NAME_PACKS = ("85-mob-names", "84-reforges", "82-npc-places", "81-item-names", "77-sb-enchants",
              "02-full-names", "03-full-jargon")
NAME = re.compile(r"[A-Z][A-Za-z'’.\-]*(?: [A-Za-z'’.\-&]+)*")
# Имя внутри перевода: слова с заглавной, между ними — служебные; служебным не кончается.
LITTLE = "of|the|from|and|in|for|a|an|to|on"
PHRASE = re.compile(rf"[A-Z][A-Za-z'’.\-]*(?:(?: (?:{LITTLE}))* [A-Z][A-Za-z'’.\-]*)*")
BEFORE = re.compile(r"(?:^|:|»|\(|\]|[-•●■▶⇨‣✔✖∙⦾]|,)\s*$")
# Слово перед именем требует падежа: «Характеристики твоего [Lv5] …».
CASE = re.compile(r"(?:твоего|твоей|твоих|твоему|для|у|от|из|за|с|со|по|о|об)\s+(?:\[[^\]]*\]\s*)?$", re.I)
AFTER = re.compile(r"\s*(?:$|[(\[:,)]|\{n\}|[IVXLC]+\b|x\{n\}|[✔✖\ue000-\uf8ff]|ПКМ|ЛКМ|Shift|КОПАТЬ|ДЕРЖАТЬ)")
# Ценники чужого мода: «▶ Rainbow Feather 3M | 2M».
FOREIGN = re.compile(r"^▶ .*\{n\}[kMB]? \| |^▶ .+ \{n\}[kMB]$")
# Имя говорящего в реплике подставляет сам мод (`core/NpcPrefix`), записи для этого не нужны.
SPEAKER = "[NPC] "


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def names(strings: dict[str, str]) -> dict[str, str]:
    """Имя (с регистром) → русское имя режима."""
    known: dict[str, str] = {}
    sources = [load(PACKS / "ru_ru" / f"{name}.json").get("exact") or {} for name in NAME_PACKS] + [strings]
    for exact in sources:
        for key, value in exact.items():
            text = SEC.sub("", value).strip() if isinstance(value, str) else ""
            if NAME.fullmatch(key) and re.search("[а-яё]", text, re.I) and not re.search(r"[A-Za-z{@]", text):
                known[key] = text
    return known


def with_names(translated: str, known: dict[str, str]) -> str | None:
    """Перевод, где каждое английское слово закрыто именем режима; не закрылось хоть одно — None."""
    out, at = [], 0
    for match in PHRASE.finditer(translated):
        name = match.group()
        if not latin(name):
            continue
        before, after = SEC.sub("", translated[:match.start()]), SEC.sub("", translated[match.end():])
        if name not in known or not BEFORE.search(before) or CASE.search(before) or not AFTER.match(after):
            return None
        out += [translated[at:match.start()], known[name]]
        at = match.end()
    if not out:
        return None
    text = "".join(out) + translated[at:]
    return None if latin(text) else text


def ordinary_exact() -> dict[str, str]:
    """Точные записи обычных словарей, как их видит мод: меньший priority побеждает."""
    listed = []
    for name in load(PACKS / "index.json")["languages"]["ru_ru"]:
        path = PACKS / "ru_ru" / name
        pack = load(path) if path.exists() else {}
        if pack.get("group") or pack.get("default") is False or not pack.get("exact"):
            continue
        listed.append((pack.get("priority", 100), pack["exact"]))
    won: dict[str, str] = {}
    for _priority, exact in sorted(listed, key=lambda item: -item[0]):
        won.update(exact)
    return won


def main() -> int:
    parser = argparse.ArgumentParser(description="Имена режима в строках, где их глушит обычная точная запись")
    parser.add_argument("--write", action="store_true", help="записать раздел named заготовки")
    parser.add_argument("--show", type=int, default=0, metavar="N", help="показать первые N строк")
    args = parser.parse_args()

    data = load(SOURCE)
    strings = {k: v for k, v in (data.get("strings") or {}).items() if v and v != "-"}
    known = names(strings)
    made: dict[str, str] = {}
    for key, value in ordinary_exact().items():
        if key in strings or not isinstance(value, str) or not latin(value):
            continue
        if key.startswith(SPEAKER) or FOREIGN.search(key):
            continue
        text = with_names(value, known)
        if text and text != value:
            made[key] = text
    before = data.get("named") or {}
    print(f"имён режима: {len(known)}; строк с именем вместо английского: {len(made)} (было {len(before)}, "
          f"новых {len(set(made) - set(before))}, уйдут {len(set(before) - set(made))})")
    for key in sorted(made)[:args.show]:
        print(f"  {visible(key)}  →  {visible(made[key])}")
    if not args.write:
        print("сухой прогон. Записать: --write")
        return 0
    data["_named_comment"] = ("Раздел named собирает tools/gen_full_named.py: точные записи обычных словарей с русским "
                              "именем режима. Руками не править — править strings.")
    data["named"] = dict(sorted(made.items()))
    SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"записано: {SOURCE.relative_to(ROOT)}. Дальше gen_full_strings.py --write")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
