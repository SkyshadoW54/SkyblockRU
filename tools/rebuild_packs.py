# -*- coding: utf-8 -*-
"""
Пересобрать словари после правки данных — все, в верном порядке, одной командой.

Беда, ради которой написано (25.12). Словари берутся друг из друга: чек-лист — из `90`, записи
по рядам (`99`) — из победивших описаний, строки режима full — из имён, двойники правил — из
обычных правил. Шагов двенадцать, порядок важен, и пропущенный ошибкой не выглядит: перевод
просто старый. Круг `refresh.py` звал три шага из двенадцати, остальные помнил я.

    python tools/rebuild_packs.py              всё (≈9 мин: четыре из них — шаблоны `98`)
    python tools/rebuild_packs.py --fast       без шаблонов: новых описаний не было (≈5 мин)
    python tools/rebuild_packs.py --no-full    без режима полного перевода
    python tools/rebuild_packs.py --start 4    продолжить с шага 4 (номера — в выводе)

Денег не тратит, игру и сборку jar не трогает. После — `build_all.py` и сторожа. Число записей
в каждом словаре печатает «было → стало»; словарь потерял больше сотой доли — останавливаемся:
это почти всегда пропавший источник.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"
FULL, SLOW = "full", "долгий"
# (что собираем, команда, словарь на выходе, когда пропустить)
STEPS = [
    ("описания способностей", ["gen_abilities.py", "--write"], None, None),
    ("описания", ["merge_paragraphs.py"], "96-paragraphs.json", None),
    ("строки из игры", ["export_pack.py", "from_game", "90-from-game.json"], "90-from-game.json", None),
    ("чек-лист", ["gen_checklist.py", "--write", "--show", "0"], "42-checklist.json", None),
    ("шаблоны описаний", ["gen_paragraph_templates.py", "--yes"], "98-paragraph-templates.json", SLOW),
    ("описания по рядам", ["gen_paragraph_rows.py", "--yes"], "99-paragraph-rows.json", None),
    ("имена внутри строк режима", ["gen_full_named.py", "--write"], None, FULL),
    ("строки режима", ["gen_full_strings.py", "--write"], "04-full-strings.json", FULL),
    ("двойники правил", ["gen_full_twins.py", "--write"], "07-full-rule-twins.json", FULL),
    ("ряды режима", ["gen_full_rows.py", "--write"], None, FULL),
    ("заготовка описаний режима", ["gen_full_paragraphs.py", "--skeleton"], None, FULL),
    ("описания режима", ["gen_full_paragraphs.py", "--write"], "86-full-paragraphs.json", FULL),
    ("описания режима по рядам", ["gen_paragraph_rows.py", "--full", "--yes"], "88-full-paragraph-rows.json", FULL),
]


def size(name: str | None) -> int:
    """Сколько записей в словаре (описания, строки и правила вместе); нет файла — 0."""
    path = PACKS / name if name else None
    if not path or not path.exists():
        return 0
    pack = json.loads(path.read_text(encoding="utf-8"))
    return sum(len(pack.get(part) or ()) for part in ("exact", "paragraphs", "regex"))


def rebuild(full: bool = True, fast: bool = False, start: int = 1) -> int:
    for number, (title, command, pack, skip) in enumerate(STEPS, 1):
        if number < start or (skip == FULL and not full) or (skip == SLOW and fast):
            continue
        before, started = size(pack), time.time()
        done = subprocess.run([sys.executable, str(ROOT / "tools" / command[0]), *command[1:]], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        after = size(pack)
        # печатаем сразу: шаги долгие, а в трубу Python копит вывод до конца
        print(f"  {number:2} {title:28} {time.time() - started:4.0f} с" + (f"   {before} → {after}" if pack else ""), flush=True)
        if done.returncode or after < before * 0.99:
            print("\n".join("      " + line for line in (done.stdout + done.stderr).splitlines()[-8:]))
            print(f"СЛОМАНО: {command[0]} — " + (f"код {done.returncode}" if done.returncode else "словарь усох"))
            return 1
    print("СЛОМАНО: 0 — словари собраны; дальше build_all.py и сторожа")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true", help="без шаблонов 98")
    parser.add_argument("--no-full", action="store_true", help="без режима полного перевода")
    parser.add_argument("--start", type=int, default=1, help="с какого шага")
    args = parser.parse_args()
    return rebuild(full=not args.no_full, fast=args.fast, start=args.start)


if __name__ == "__main__":
    raise SystemExit(main())
