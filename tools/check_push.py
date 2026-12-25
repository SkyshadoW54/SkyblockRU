# -*- coding: utf-8 -*-
"""
Что уйдёт в публичный GitHub следующим `git push`: чужие ники, почта, пути, ключи.

    python tools/check_push.py                неотправленные коммиты и рабочая папка
    python tools/check_push.py --range A..B   другой диапазон коммитов
    python tools/check_push.py --probe        проверить самого сторожа, подробно

⚠️ Зачем. `check_nicknames` сторожит СЛОВАРИ, а 24.12 чужой ник стоял примером
в КОММЕНТАРИИ инструмента: коммит уже был сделан, следующим шагом шёл push.

⚠️ Смотрим КАЖДЫЙ коммит, а не итоговую разницу. Что один коммит добавил, а
следующий убрал, в итоге не видно, но в истории остаётся навсегда: её чистка —
отдельная работа и решение игрока (20.12 так уже было).

Смотрим и словари: у текущих есть свой сторож, у промежуточных коммитов — нет.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_nicknames as cn  # noqa: E402

DATA = "src/main/resources/assets/skyblockru/"
# Личное и секретное. Свои адреса сервисов (noreply) — не личные данные, а
# «@enchantment.minecraft.…» в словарях — ключ клиента, не почта.
PRIVATE = [
    ("почта", re.compile(r"(?!noreply@)\b[\w.+-]+@(?!users\.noreply\.|\w+\.minecraft\b)[\w-]+\.[A-Za-z]{2,}\b")),
    ("папка пользователя", re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?!<)\w+", re.I)),
    ("ключ", re.compile(r"sk-ant-[\w-]{8,}|gh[opsu]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{12,}"
                        r"|\by0_[\w-]{20,}|BEGIN [A-Z ]*PRIVATE KEY")),
]

# Ник с «_» в коде: словарь виденных ников его не знает, если он стоял ВНУТРИ описания, а не на месте
# имени, — так в комментарий попал игрок с аукциона (25.12, до коммита). Имена в коде — snake_case и
# CONST_CASE, смешанный регистр с «_» бывает только у ника. Свои примеры — с пометкой, что выдуманы.
UNDERSCORED = re.compile(r"(?<![\w.$/{])(?=\w*[A-Z])(?=\w*[a-z])[A-Za-z0-9]\w*_\w*(?![\w(/}])", re.A)
INVENTED = re.compile(r"example|invented|player|nick|some|dark_aqua|n_i_c_k", re.I)


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode:
        raise SystemExit(f"СЛОМАНО: git {' '.join(args)}: {done.stderr.strip()[:200]}")
    return done.stdout


def added(diff: str) -> list[tuple[str, str]]:
    """(файл, добавленная строка) из вывода diff."""
    rows, current = [], ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and current:
            rows.append((current, line[1:]))
    return rows


def texts_of(line: str) -> list[str]:
    """Строка словаря — ключ и перевод отдельно, как их видит сторож словарей."""
    try:
        return [part for pair in json.loads("{" + line.strip().rstrip(",") + "}").items()
                for part in pair if isinstance(part, str)]
    except ValueError:
        return []


COMMENT = re.compile(r'\s*"_(?:[a-z_]*comment)?":')


def findings(rows: list[tuple[str, str]], known: set[str], words: set[str]) -> list[tuple[str, str, str]]:
    """(файл, что нашли, образец) по добавленным строкам."""
    found = []
    for name, line in rows:
        # пояснение внутри словаря — наш текст, как комментарий в коде: «enchant_bodies.py» не ник, а чужое имя ловит словарь имён
        if name.startswith(DATA) and not COMMENT.match(line):
            for text in texts_of(line):
                for nick in cn.nicks_in(text, known):
                    found.append((name, "ник", nick))
        else:
            for word in cn.NICK_SHAPE.findall(line):
                if word in words:
                    found.append((name, "ник", word))
            for word in UNDERSCORED.findall(line):
                if 3 <= len(word) <= 16 and not INVENTED.search(word):
                    found.append((name, "похоже на ник (выдуманный — назови Example)", word))
        for kind, rule in PRIVATE:
            for hit in rule.finditer(line):
                found.append((name, kind, hit.group(0)))
    return sorted(set(found))


def probe(known: set[str], words: set[str], loud: bool) -> bool:
    """Подсадки обоих краёв: беда обязана найтись, обычный код — нет."""
    nick = sorted(w for w in words if w.isalpha())[0]
    slash = chr(92)  # примеры собраны из частей: иначе сторож найдёт их в самом себе
    bad = {
        "ник в комментарии": [("tools/x.py", f"    # форма «{nick}» — слово без цифр")],
        "ник в пояснении словаря": [(DATA + "packs/ru_ru/40-lore.json", f'    "_": "форма «{nick}»",')],
        "ник с «_», которого сторож не видел": [("src/main/java/A.java", "/** «Zorble" + "_Quax» — игрок. */")],
        "почта": [("tools/x.py", 'WHO = "someone.else@' + 'mail.test"')],
        "папка пользователя": [("notes.md", "лежит в C:" + slash + "Users" + slash + "someone")],
        "ключ": [("tools/x.py", 'KEY = "sk-ant-' + "a1b2c3d4e5" + '"')],
    }
    good = [("tools/x.py", "import json  # разбираем словарь"),
            ("src/main/java/A.java", "return client.getWindow().getGuiScaledWidth();"),
            ("tools/x.py", "RETRY_PAUSES = seen_nicks()  # «Flame_Example» и «Player_12» — выдуманы"),
            ("README.md", "Co-Authored-By: Claude <noreply@anthropic.com>"),
            (DATA + "packs/ru_ru/40-lore.json", '    "Grants {n} Defense.": "Даёт {n} к Defense.",'),
            (DATA + "packs/ru_ru/97-enchant-sections.json", ' "_comment": "собран gen_enchant_sections.py из enchant_bodies.py",'),
            (DATA + "packs/ru_ru/11-stat-forms.json", '   "p": "^([' + slash * 2 + 'u222E' + slash * 2 + 'u2E15] ?)Cold Resistance$",'),
            (DATA + "packs/ru_ru/99-paragraph-rows.json", '    "Protection V": "@enchantment.minecraft.protection V",')]
    # строка, которую добавил один коммит и убрал следующий, обязана быть видна
    middle = added(f"+++ b/tools/x.py\n+# {nick}\n") + added(f"+++ b/tools/x.py\n-# {nick}\n+# пусто\n")
    results = {name: bool(findings(rows, known, words)) for name, rows in bad.items()}
    results["добавлено и убрано следующим коммитом"] = bool(findings(middle, known, words))
    results["обычный код не задет"] = not findings(good, known, words)
    for name, ok in results.items():
        if loud or not ok:
            print(f"  {'ок ' if ok else 'СЛОМАНО'}  подсадка: {name}")
    return all(results.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--range", default="", help="диапазон коммитов вместо «origin/main..HEAD»")
    parser.add_argument("--probe", action="store_true", help="показать подсадки сторожа")
    args = parser.parse_args()

    known = cn.known_names()
    words = {w for w in cn.nick_vocab(known) if len(w) >= 4}
    if not probe(known, words, args.probe):
        print("СЛОМАНО: сторож не ловит подсаженную беду")
        return 1

    commits = git("rev-list", "--reverse", args.range or "origin/main..HEAD").split()
    parts = [(git("log", "-1", "--format=%h %s", c).strip()[:70],
              added(git("show", "--format=", "--unified=0", c))
              + [("описание коммита", line) for line in git("log", "-1", "--format=%B", c).splitlines()])
             for c in commits]
    if not args.range:
        rows = added(git("diff", "--unified=0", "HEAD"))
        # новые файлы показываем только текстовые: картинки и звук сторож не читает
        for name in git("ls-files", "--others", "--exclude-standard", "-z").split("\0"):
            if name and Path(name).suffix in {".py", ".java", ".json", ".md", ".txt", ".kts", ".properties"}:
                rows += [(name, line) for line in (ROOT / name).read_text(encoding="utf-8", errors="replace").splitlines()]
        parts.append(("рабочая папка", rows))

    total = 0
    for title, rows in parts:
        hits = findings(rows, known, words)
        total += len(hits)
        print(f"  {'!!' if hits else 'ок'}  {title} — добавлено строк {len(rows)}")
        for name, kind, sample in hits[:12]:
            print(f"        {kind}: {sample}   ({name})")
    print(f"\nСЛОМАНО: {total}" + (" — убрать ДО push: в коммите это останется навсегда" if total
                                   else " — ни ников, ни личного в отправляемом нет"))
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
