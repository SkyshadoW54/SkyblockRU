# -*- coding: utf-8 -*-
"""
Отбор строк очереди, которые СТОИТ покупать, в отдельный файл-заготовку.

Зачем отдельный файл: очередь держит вперемешку то, за что платить надо,
и то, за что платить ВРЕДНО. Прогон по всей очереди покупает и обрывки —
полфразы, разрезанной переносом, — а у обрывка нет своего смысла: каждая
половина переводится «на глазок» и на стыке рождается «и даёт щит щит».
Это записанная беда Hyperion, и стоила она реальных денег дважды.

Что отсеиваем и почему (замер 31.07 на живой очереди, 459 строк):

  обрывок фразы        209   покупать вредно — лечится абзацем, а не строкой
  техническое / ники    68   «Sending to server mini5M», «Visit fakeword»
  жаргон                 8   решение игрока: остаётся английским
  зачарования            -   выключенный словарь, решение игрока

Остаётся законченная фраза и короткая метка — 174 строки, за них и платим.

    python tools/pick_queue.py                  показать, что отберётся
    python tools/pick_queue.py --out FILE.json  записать заготовку
    python tools/pick_queue.py --merge FILE.json  влить переводы обратно
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import status  # noqa: E402
import terms  # noqa: E402

QUEUE = ROOT / "data" / "work" / "from_game.json"

TECH = re.compile(r"^(minecraft:|/|\{s\}\.|Sending to server|Server:|Visit |FAST Portal)")
NICK = re.compile(r"^\S+ \(Offline \{n\}[dhm]\)$|\(More\.\.\.\)$")
# ⚠️ КАДРЫ БЕГУЩЕЙ НАДПИСИ на полосе босса (12.12). Hypixel прокручивает там
# текст между значками ☬/❣, и мод собирает каждый кадр: «Pri         ☬»,
# «☬   Joe», «❣The». В телеметрии 12.12 таких строк было 10 936 из 33 569
# «к покупке» — треть списка, и все — кусок слова плюс пробелы.
# Значок + не больше 4 знаков: «☬ Kuudra» или «☬ Divine» под признак не идут.
FRAME = re.compile(r"^(?:[☬❣]\s*\S{0,4}|\S{0,4}\s*[☬❣])$")
# Тот же кадр, у которого значок уже уехал за край: «Kev», «Nie», «Twi»
# (1 335 строк 12.12). По одному виду строки это не отличить от подписи
# («Six», «Off»), поэтому признак срабатывает ТОЛЬКО по источнику — боссбар.
BOSSBAR_CUT = re.compile(r"^[^\sA-Za-z]*[A-Za-z]{1,4}[^\sA-Za-z]*$")
# Состав группы в подземелье на боковой панели: «[B] nick 300❤», «[M] Fake7».
# Буква класса в скобках + ник + здоровье — это данные, а не текст.
DUNGEON_MATE = re.compile(r"^\[[ABHMT]\] [A-Za-z0-9_{}]{2,24}(?: \{n\}❤?)?$")
# ⚠️ Двоеточие — тоже конец строки, а не разрыв. «Select an option:» и «Награды:»
# законченны сами по себе: это подпись, за которой идёт список. Без двоеточия
# в наборе они считались обрывками (три слова, точки нет) и молча выпадали
# из покупки — при том, что подпись видна на экране чаще любого описания.
ENDS = re.compile(r"[.!?:»)\]]\s*$")
# ⚠️ ИСТОЧНИКИ, ГДЕ ПЕРЕНОСА НЕТ (13.12). Полоса босса и крупный титр — одна
# строка целиком, сервер её по ширине не режет. Значит «нет точки на конце»
# там не признак обрывка: так пишутся задания («Claim the Stone Pickaxe from
# Lazy Miner», «Travel to the Dark Thicket»). До правки 13.12 все они шли в
# слой «обрывок» и ни разу не попали ни в платный, ни в ручной перевод —
# «Задание: …» в полосе босса оставалось английским (снимок игрока).
# Чат сюда НЕ входит: Hypixel режет длинные сообщения сам («Place this
# Crystal in the Crystal Nucleus and» — отдельная строка чата).
WHOLE_LINE = frozenset({"boss_bar", "title"})


# ⚠️ Слово, на котором фраза оборвана ТОЧНО. Только строго служебные:
# предлоги, союзы, артикли, связки, притяжательные.
#
# ⚠️ БЕЗ флага IGNORECASE, и это не мелочь. Артикль пишется строчной,
# а заглавная «A» в конце — БУКВА: «▶ Z to A» это пункт сортировки, и с
# регистронезависимой проверкой следующий пункт списка («Mob Level»,
# «Pet Exp») объявлялся хвостом переноса.
#
# ⚠️ Слова «all», «every», «more», «than» сюда НЕ ВХОДЯТ: ими фраза законно
# кончается («▶ Show All»), и признак записывал в хвосты соседний пункт.
_SERVICE_END = re.compile(
    r"\b(and|or|but|the|a|an|to|of|for|with|by|from|in|on|per|that|which"
    r"|while|when|if|is|are|was|were|be|been|this|these|their|its|your|his"
    r"|her|at|as|into|onto|upon)\s*$")

_CONTEXT: dict[str, list[str]] | None = None


def _context() -> dict[str, list[str]]:
    """Карта «строка -> строки, стоявшие перед ней в подсказке».

    ⚠️ Строится из ЖИВЫХ подсказок (`dump/tooltips.json`): только там видно,
    что за чем идёт. В очереди строки лежат вразнобой, и соседство по ней
    не восстановить.
    """
    global _CONTEXT
    if _CONTEXT is not None:
        return _CONTEXT
    found: dict[str, set[str]] = {}
    for path in glob.glob(
            r"C:\MultiMC\instances\*\.minecraft\config\skyblockru\dump\tooltips.json"):
        try:
            doc = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for block in doc.get("tooltips") or []:
            rows = [str(x).strip() for x in (block.get("lines") or [])]
            for i in range(1, len(rows)):
                if rows[i] and rows[i - 1]:
                    found.setdefault(rows[i], set()).add(rows[i - 1])
    _CONTEXT = {key: sorted(value) for key, value in found.items()}
    return _CONTEXT


def prev_broken(line: str) -> bool:
    """Предыдущая строка подсказки оборвана на служебном слове?

    ⚠️ ШИРОКИЙ вариант этого признака («предыдущая просто без точки») уже
    пробовали и ВЫБРОСИЛИ: он задевал 1307 оплаченных строк — обычные пункты
    списков, у которых предыдущая строка тоже без точки. Замер 10.08:
    узкий вариант задевает 70, и все 70 — настоящие хвосты переноса.

    ⚠️ Нет дампа — признак молчит. Он уточняющий, и его отсутствие возвращает
    прежнее поведение, а не ломает отбор.
    """
    return any(_SERVICE_END.search(prev) for prev in _context().get(line.strip(), ()))


def words_only(text: str) -> list[str]:
    """Слова строки — БЕЗ значков, стрелок и дырок.

    ⚠️ Порог «три слова и нет точки — значит обрывок» считал словами всё,
    что отделено пробелом, и записывал в обрывки короткие МЕТКИ КНОПОК:
    «← Previous Page», «« First Page», «▶ Show Rankings». У них ровно три
    «слова», из которых одно — стрелка. Замер 10.08 по данным 34 игроков:
    так терялись 20 показов «← Previous Page» и столько же «« First Page» —
    кнопки листания, которые видит КАЖДЫЙ, открывая любое меню.

    ⚠️ Дырки тоже не слова: «Empty Backpack Slot {n}» — законченная надпись
    слота, а не половина фразы.
    """
    out = []
    for word in text.split():
        core = "".join(ch for ch in word if ch.isalpha())
        if core and not word.startswith("{"):
            out.append(core)
    return out
# имя зачарованной книги: «Angler {n}», «Feast {n}-{n}»
BOOK = re.compile(r"^([A-Z][A-Za-z' \-]+?) (?:\d+(?:-\d+)?|\{n\}(?:-\{n\})?)$")
# ⚠️ Уровень бывает и РИМСКИЙ: у книги базара он арабский («Angler 6»), а на
# предмете — римский («Absorb IX», «Flowstate III»). BOOK знал только первый,
# и половина зачарований числилась работой, хотя sb_enchants выключен решением
# игрока. Замер 01.08: 516 таких строк в отчёте, все ложные.
LEVELLED = re.compile(r"^(.+?)\s+(?:[IVXLC]+|\d+(?:-\d+)?|\{n\}(?:-\{n\})?)$")
# Строка начинается с ДЫРКИ (с точностью до значков и знаков перед ней):
# «{s} joined the lobby!», «+{n} Foraging Experience», «({n}/{n}) Emblems»
STARTS_WITH_HOLE = re.compile(r"^[^\w{]*\{[ns]\}")


def is_enchant(text: str, enchants: set[str]) -> bool:
    """
    «Имя + уровень», где имя значится зачарованием У СЕРВЕРА.

    ⚠️ Признак по ФОРМЕ («имя + римский уровень») тут не годится в одиночку:
    под него попадают коллекции («Melon Slice VII»), уровни навыков и миньоны —
    правка по форме уже стоила проекту 179 абзацев. Поэтому имя обязано быть
    в списке зачарований, а список берётся у сервера, а не сочиняется.
    """
    match = LEVELLED.match(text.strip())
    return bool(match) and match.group(1).lower() in enchants


_PERKS: frozenset[str] | None = None


def perk_names() -> frozenset[str]:
    """Перки деревьев HotM и HotF — берём у реестра, своей копии не заводим."""
    global _PERKS
    if _PERKS is None:
        try:
            _PERKS = frozenset(terms.of("perk"))
        except (ImportError, OSError):
            _PERKS = frozenset()
    return _PERKS


NICK_LAYER = "чужой ник"


def classify(line: str, enchants: set[str], origin: str | None = None,
             whole: bool = False, blocked=None) -> str:
    """К какому слою относится строка. Слои не пересекаются — иначе счёт врёт.

    `origin` — откуда строка (`boss_bar`, `chat`…), если вызывающий знает.
    Нужен признаку, который по одному виду строки не решить (обрезки кадров).
    `whole` — строку видели ЦЕЛИКОМ там, где переноса нет (`queue_whole`):
    тогда она законченная фраза, где бы ни встретилась ещё.
    `blocked` — ворота сторожа ников (`check_nicknames.gate()`): строку, которая
    иначе пошла бы в покупку, они уводят в слой «чужой ник». Спрашиваем их
    ПОСЛЕДНИМИ и только про покупку: остальные слои и так не покупаются, а их
    счёт от ворот не зависит — тем, кто слоями только меряет, ворота не нужны.
    """
    text = line.strip()
    whole = whole or origin in WHOLE_LINE
    if FRAME.match(text) or DUNGEON_MATE.match(text):
        return "техническое"
    if origin == "boss_bar" and BOSSBAR_CUT.match(text):
        return "техническое"
    book = BOOK.match(text)
    if book and book.group(1).lower() in enchants:
        return "зачарование"
    # ⚠️ На предмете зачарования идут СПИСКОМ через запятую («Critical VII,
    # Cubism V, Drain V»), и каждый набор — новая строка: их столько, сколько
    # собрали игроки. Считать это работой значит гнаться за комбинаторикой.
    # Требуем, чтобы ВСЕ части были зачарованиями: одна чужая — и это уже
    # не набор, а перечисление чего-то другого.
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) > 1 and all(is_enchant(part, enchants) for part in parts):
        return "зачарование"
    if is_enchant(text, enchants):
        return "зачарование"
    if TECH.search(text) or NICK.search(text):
        return "техническое"
    if any(word in text for word in terms.STAT_JARGON):
        return "жаргон"
    # ⚠️ ПЕРК ДЕРЕВА HotM/HotF — решение игрока 13.08: не переводим, как
    # зачарования. Сверяем строку ЦЕЛИКОМ, а не вхождением: перк «Mole»
    # в список не входит именно потому, что вхождением задел бы прозу,
    # а вот заголовок «Quick Forge» — это ровно перк и ничего больше.
    if text in perk_names():
        return "решение игрока"
    # ⚠️ Обрывок узнаём по тому, что фраза НЕ ЗАВЕРШЕНА: перенос Hypixel режет
    # предложение посреди, и вторая половина начинается со строчной буквы или
    # служебного слова. Короткие метки («Back», «Diversity») сюда не попадают —
    # у них меньше трёх слов, и это осознанная граница: метка без точки
    # законченна сама по себе, а «Grants +5 Speed for» — нет.
    if not whole and not ENDS.search(text) and len(words_only(text)) >= 3:
        return "обрывок"
    # ⚠️ ХВОСТ ВИДЕН ПО СОСЕДУ, а не по себе. «Catacombs Level.» кончается
    # точкой и начинается с заглавной — по своему виду это законченная фраза.
    # Но в подсказке перед ней стоит «shield that scales based on your»,
    # и значит перенос разрезал предложение ровно здесь.
    if not whole and prev_broken(text):
        return "обрывок"
    # ⚠️ У обрывка ДВА края, и раньше проверялся только правый. Хвост переноса
    # кончается точкой и потому выглядел законченной фразой: «loot.», «up!»,
    # «them.», «water.» — 96 таких строк в отчёте 01.08. Английское предложение
    # со строчной буквы не начинается, значит начало — верный признак хвоста.
    #
    # ⚠️ Строка, НАЧИНАЮЩАЯСЯ с дырки, под этот признак не идёт: дырка стоит
    # вместо слова, и регистр следующего за ней ничего не говорит о разрыве.
    # «{s} joined the lobby!» и «+{n} Foraging Experience» законченны, а по
    # букве после дырки выглядели бы обрывками — проверено на 4564 купленных
    # переводах, ложных срабатываний было бы 2210.
    if not STARTS_WITH_HOLE.match(text):
        first = next((ch for ch in text if ch.isalpha()), "")
        if first and first.islower():
            return "обрывок"
    # ⚠️ ВОРОТА ОТ ЧУЖИХ НИКОВ (18.12). Признаки TECH/NICK/DUNGEON_MATE выше —
    # свои и узкие: «[B] ник [Lv{n}]», «ник: {n}M», «ник picked up an Energy
    # Crystal!» они не знают, и 469 таких строк из 11 951 стояли в покупке.
    # Спрашиваем сторож тем же признаком, каким он потом судит словарь.
    if blocked is not None and blocked(text):
        return NICK_LAYER
    return "покупка"


def waiting_lines() -> list[str]:
    doc = json.loads(QUEUE.read_text(encoding="utf-8"))
    exact = doc.get("exact") or {}
    asis = set(doc.get("_asis") or [])
    rest = [k for k, v in exact.items() if not v and k not in asis]
    dictionaries = status.Dictionaries()
    queue, corpus = status.load_queue(), status.load_corpus()
    # ⚠️ Спрашиваем ДВИЖОК, а не свои признаки: строка, закрытая правилом или
    # купленным абзацем, до построчного перевода не доходит вовсе.
    return [line for line in rest
            if status.verdict(line, dictionaries, queue, corpus)["status"] == "ЖДЁТ В ОЧЕРЕДИ"]


# Место строки по-человечески — для подсказки модели («откуда: чат»).
PLACE = {
    "chat": "чат", "item_lore": "описание предмета", "item_name": "имя предмета",
    "scoreboard": "боковая панель", "tab": "список игроков (Tab)",
    "screen": "экран меню", "menu_title": "заголовок меню",
    "boss_bar": "полоса босса", "title": "крупная надпись на экране",
    "action_bar": "строка над хотбаром", "name_tag": "надпись над головой",
}


def queue_origins() -> dict[str, str]:
    """Строка -> откуда она (`boss_bar`, `chat`…), по `_contexts` очереди.

    В очереди контекст записан строкой «boss_bar, встречается 3x …»; берём
    первое слово. Нет записи — нет и источника, признаки по нему молчат.
    """
    try:
        contexts = json.loads(QUEUE.read_text(encoding="utf-8")).get("_contexts") or {}
    except (OSError, json.JSONDecodeError):
        return {}
    out = {}
    for line, value in contexts.items():
        if isinstance(value, list):
            value = value[0] if value else ""
        if isinstance(value, dict):
            value = value.get("origin", "")
        out[line] = str(value or "").split(",")[0].strip()
    return out


def queue_whole() -> set[str]:
    """Строки очереди, виденные целиком там, где переноса нет (`WHOLE_LINE`).

    `make_queue` пишет в подсказку первый источник и остальные: «chat,
    встречается 7x, ещё в: boss_bar 95x». Задание приходит и в чат, и в полосу
    босса; первым записан чат, и по одному `queue_origins` оно выглядело бы
    обрывком.
    """
    try:
        contexts = json.loads(QUEUE.read_text(encoding="utf-8")).get("_contexts") or {}
    except (OSError, json.JSONDecodeError):
        return set()
    out = set()
    for line, value in contexts.items():
        hint = str(value or "")
        first = hint.split(",")[0].strip()
        rest = hint.split("ещё в:", 1)[1] if "ещё в:" in hint else ""
        also = {part.strip().split(" ")[0] for part in rest.split(",") if part.strip()}
        if first in WHOLE_LINE or also & WHOLE_LINE:
            out.add(line)
    return out


def merge_back(source: Path) -> int:
    """Влить переводы из заготовки обратно в очередь."""
    picked = json.loads(source.read_text(encoding="utf-8"))
    done = picked.get("exact") or {}
    doc = json.loads(QUEUE.read_text(encoding="utf-8"))
    exact = doc.setdefault("exact", {})
    # ⚠️ ВОРОТА И НА ВХОДЕ В ОЧЕРЕДЬ (18.12): сюда приходят и купленные переводы,
    # и ручные пачки, а заготовку мог собрать кто угодно в обход отбора.
    # Перевод строки с чужим ником не вливаем — сторож снял бы его из словаря.
    import check_nicknames
    blocked = check_nicknames.gate()
    added = held = 0
    for key, value in done.items():
        if value and key in exact and not exact[key]:
            if blocked(key):
                held += 1
                continue
            exact[key] = value
            added += 1
    # ⚠️ «Как есть» от translate_ai (13.12): раньше терялся — модель отвечала
    # «переводить нечего», а строка оставалась пустой в очереди и попадала
    # в следующий платный отбор снова. Кладём в `_asis` очереди: его уважают
    # make_queue (архив), export_pack и отчёты.
    asis = doc.get("_asis") or []
    known = set(asis)
    fresh = [key for key in picked.get("_asis") or []
             if key in exact and not exact[key] and key not in known]
    if fresh:
        doc["_asis"] = sorted(known | set(fresh))
    QUEUE.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"влито переводов: {added} из {sum(1 for v in done.values() if v)}; "
          f"«как есть»: +{len(fresh)}")
    if held:
        print(f"не влито: {held} — в строке чужой ник или ввод игрока (tools/check_nicknames.py)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="куда записать заготовку")
    parser.add_argument("--merge", help="влить переводы из заготовки обратно в очередь")
    args = parser.parse_args()

    if args.merge:
        return merge_back(Path(args.merge))

    enchants = {name.lower() for name in terms.of("enchant")}
    origins = queue_origins()
    whole = queue_whole()
    import check_nicknames
    blocked = check_nicknames.gate()
    groups: dict[str, list[str]] = {}
    for line in waiting_lines():
        groups.setdefault(classify(line, enchants, origins.get(line), line in whole, blocked),
                          []).append(line)

    for name, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        mark = "  <- ПОКУПАЕМ" if name == "покупка" else ""
        print("  %-14s %4d%s" % (name, len(rows), mark))

    picked = sorted(groups.get("покупка", []))
    print("\nк покупке: %d строк" % len(picked))
    if not args.out:
        print("\nзаписать: python tools/pick_queue.py --out data/work/queue_pick.json")
        return 0

    # ⚠️ КОНТЕКСТ — В ФАЙЛ ОТБОРА. `translate_ai` читает `_contexts` из СВОЕГО
    # входа, а не из очереди; без этой секции все строки уходили модели голыми,
    # хотя в очереди место есть у каждой (замер 12.12: 21 043 из 21 043).
    # Пишем «откуда: чат», а не сырое «chat, встречается 3x»: одинаковая
    # пометка у соседей по правилам переводчика значит «одна подсказка»,
    # поэтому у места своя форма, и правило переводчика про неё знает.
    contexts = {line: "откуда: " + PLACE.get(origins.get(line, ""), origins.get(line, ""))
                for line in picked if origins.get(line)}
    Path(args.out).write_text(
        json.dumps({"_comment": "отобранные строки очереди, см. tools/pick_queue.py",
                    "_contexts": contexts,
                    "exact": {line: "" for line in picked}},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print("записано:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
