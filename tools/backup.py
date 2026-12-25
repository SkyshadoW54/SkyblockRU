# -*- coding: utf-8 -*-
"""Собрать в один архив то, что НЕЛЬЗЯ восстановить.

Зачем. Почти всё в проекте воспроизводится: код лежит в репозитории, лор
аукциона и вики качаются скриптами, сборки пересобираются. А вот ПЕРЕВОДЫ
восстановить нечем — только перевести заново за деньги. Они живут в двух
местах, и оба стоит унести:

  переводы (data/work)  — черновики: ключи, пометки «переводить нечего»,
                          архив очереди. Их нет ни в репозитории, ни в jar;
  словари (packs, wiki) — готовый перевод, тот же, что уезжает игрокам.
                          Он есть в репозитории, но копия лишней не бывает.

Что НЕ берём: дампы из игры (рабочие данные, завтра там окажется чужой ник),
скачанное из чужих источников (одна команда — и оно снова тут), сборки.

  python tools/backup.py            собрать в release/backup/
  python tools/backup.py --list     показать состав, не собирая
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "release" / "backup"
ASSETS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru"

# ⚠️ Список ИМЕНОВАННЫЙ, а не «всё из data/work»: там 138 МБ, и 130 из них —
# скачанное. Файл с переводами добавляется сюда руками, когда появляется:
# лучше забыть один, чем возить гигабайты и перестать делать копии вовсе.
TRANSLATIONS = [
    "paragraphs.json",       # корпус абзацев: перевод + пометки «нечего»
    "from_game.json",        # очередь строк: чат, меню, панель
    "queue_archive.json",    # архив очереди — переводы, выпавшие из состава
    "chat_rules.json",       # правила чата: ИСТОЧНИК для 60-chat-rules.json.
                             # ⚠️ Словарь собирается из него и переписывается
                             # целиком, а сам файл в репозиторий не идёт
                             # (папка data/ исключена). Без этой строки
                             # 101 правило жило бы в одном экземпляре.
    "lore_blocks.json",
    "enchants.json",
    "election_perks.json",
    "enchant_articles.json",
    # ⚠️⚠️ ЗАГОТОВКИ РЕЖИМА FULL — их тут НЕ БЫЛО, а это тысячи переводов
    # руками. Замер 03.09: копия несла 7 файлов из 15, и вне её остались
    # 2601 режимный абзац, 7313 имён предметов, 2009 строк режима и 9300
    # реплик NPC. Записанная грабля этого же файла — «список ИМЕНОВАННЫЙ,
    # появился новый файл с переводами — впиши руками» — и она сработала:
    # заготовки режима завели в августе, а в список не внесли.
    "full_strings.json",         # источник 04-full-strings (gen_full_strings)
    "full_paragraphs_ru.json",   # режимные абзацы (gen_full_paragraphs)
    "item_names_ru.json",        # имена предметов (gen_item_names)
    "npc_places_ru.json",        # NPC и локации (gen_npc_places)
    "mob_names_ru.json",         # имена существ (gen_mob_names)
    "npc_dialogues.json",        # реплики NPC (merge_dialogues)
    # ⚠️ Эти два собираются `export_pack`, и ИМЯ ФАЙЛА идёт ему АРГУМЕНТОМ —
    # поэтому поиск «кто читает файл» по коду их не находит. Признак искать
    # незачем, список именной: смотреть надо вызовы export_pack.
    "buttons.json",              # 31-buttons
    "nametags.json",             # 29-nametags
    # ⚠️ Эти два нашлись только взглядом на `data/work/*_ru.json`: признак
    # «кто читает файл» их пропустил. В самом `reforges_ru.json` написано
    # прямым текстом «ИСТОЧНИК ПРАВДЫ — этот файл».
    "reforges_ru.json",          # 144 перековки в 4 формах рода (gen_reforges)
    "_jargon_ru.json",           # русские формы жаргона характеристик
    # ⚠️ Нашёлся 11.11 при уборке `data/work`: источник `94-menus`
    # (`merge_menu_paragraphs`), 2 694 знака кириллицы, правится
    # `fix_split_name_colors`. В копии его не было.
    "menu_paragraphs.json",      # абзацы меню (merge_menu_paragraphs)
    # 25.12 — таблицы, написанные руками при проверке всех предметов: каждая — единственный источник.
    "item_bodies.json",          # описания способностей и бонусов (gen_abilities)
    "repaint_pairs.json",        # пары «слово оригинала — слово перевода» для перекраски (repaint)
    "full_rows_ru.json",         # ряды описаний режима full (gen_full_rows)
    "full_rule_twins.json",      # какие обычные правила повторить в режиме full (gen_full_twins)
    "paragraph_templates.json",  # ручные решения о шаблонах описаний (gen_paragraph_templates)
    "color-cases-known.json",    # принятые случаи раскраски (check_colors)
    "screen_audit_baseline.json",  # точка отсчёта ревизии экрана (screen_audit --accept)
]


def collect() -> list[tuple[Path, str]]:
    """Пары «файл на диске -> путь внутри архива»."""
    out: list[tuple[Path, str]] = []
    work = ROOT / "data" / "work"
    for name in TRANSLATIONS:
        path = work / name
        if path.is_file():
            out.append((path, "переводы/" + name))
    for folder in ("packs", "wiki"):
        base = ASSETS / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.json")):
            out.append((path, "словари/" + path.relative_to(base).as_posix()))

    # ⚠️ CLAUDE.md — САМЫЙ НЕВОССТАНОВИМЫЙ ФАЙЛ ПРОЕКТА, и лежал он в одном
    # экземпляре. В публичный репозиторий он не идёт намеренно (там разбор
    # ошибок, суммы расходов, адреса), в `data/` его нет — значит ни git,
    # ни эта копия его не берегли. А написан он за месяцы и содержит всё,
    # что известно о граблях: потеряй его — проект начнёт наступать на них
    # заново.
    #
    # ⚠️ Копия уезжает в ЛИЧНОЕ облако игрока, а не в раздачу, — поэтому
    # то, из-за чего файл исключён из репозитория, тут значения не имеет.
    notes = ROOT / "CLAUDE.md"
    if notes.is_file():
        out.append((notes, "CLAUDE.md"))

    # ⚠️ С 03.10 ЖУРНАЛ ЛЕЖИТ НЕ В ОДНОМ ФАЙЛЕ. CLAUDE.md похудел до памятки,
    # а полный текст (решения, грабли, замеры) переехал в notes/, выжимка
    # правил — в .claude/rules/. Всё это закрыто от git так же, как сам
    # CLAUDE.md, значит единственная копия — эта. HISTORY.md не брался
    # с самого его появления 02.09, хотя закрыт от git по той же причине.
    history = ROOT / "HISTORY.md"
    if history.is_file():
        out.append((history, "HISTORY.md"))
    for folder, inner in ((ROOT / "notes", "notes"),
                          (ROOT / ".claude" / "rules", ".claude/rules")):
        if folder.is_dir():
            for path in sorted(folder.rglob("*.md")):
                out.append((path, inner + "/" + path.relative_to(folder).as_posix()))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    items = collect()
    if not items:
        print("нечего собирать — проверь пути")
        return 1

    groups: dict[str, list[int]] = {}
    for path, inner in items:
        groups.setdefault(inner.split("/")[0], []).append(path.stat().st_size)
    for name, sizes in groups.items():
        print("  %-10s %3d файлов  %6.1f МБ"
              % (name, len(sizes), sum(sizes) / 1024 / 1024))

    if "--list" in sys.argv:
        print("\nтолько показ — архив не собран")
        return 0

    OUT.mkdir(parents=True, exist_ok=True)
    # ⚠️ Имя БЕЗ даты: иначе в папке копится десяток архивов, и непонятно,
    # какой свежий. Нужна история — её ведёт то облако, куда вы его кладёте.
    archive = OUT / "SkyblockRU-переводы.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ЧТО ЭТО.txt", (
            "Резервная копия перевода SkyblockRU.\r\n"
            "\r\n"
            "переводы/  — черновики: корпус абзацев, очередь строк, архив.\r\n"
            "             Восстановить их можно только повторным переводом,\r\n"
            "             то есть за деньги. Класть обратно в data/work/.\r\n"
            "\r\n"
            "словари/   — готовый перевод, который видит игрок.\r\n"
            "             Класть в src/main/resources/assets/skyblockru/.\r\n"
            "\r\n"
            "CLAUDE.md, HISTORY.md, notes/, .claude/rules/ — журнал проекта:\r\n"
            "             решения, грабли, замеры. В git его нет. Класть\r\n"
            "             в корень проекта, на те же места.\r\n"
            "\r\n"
            "Всё остальное в проекте восстанавливается само: код лежит\r\n"
            "в репозитории, лор и вики качаются скриптами, сборки\r\n"
            "пересобираются одной командой.\r\n"
        ).encode("utf-8"))
        for path, inner in items:
            zf.write(path, inner)

    print("\n-> %s  (%.1f МБ)" % (archive, archive.stat().st_size / 1024 / 1024))
    print("   положить в любое облако; историю версий ведёт само облако")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
