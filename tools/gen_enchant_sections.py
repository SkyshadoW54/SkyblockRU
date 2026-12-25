"""
Секции зачарований: «Growth V / Grants +15 ❤ Health.» -> перевод, без покупки.

Абзац зачарований склеен из НАБОРА на предмете, наборов бесконечно много, и целиком он почти
никогда не совпадает. Поэтому мод режет его по заголовкам (`Paragraphs.bySections`) и ищет каждое
зачарование отдельно, а этот сборщик готовит ему все пары «заголовок + описание»:

  * описания переведены руками с цветом оригинала — `tools/enchant_bodies.py`, одна таблица на
    обычный режим и режим full;
  * сами секции (какие значки у описания, есть ли у заголовка счётчик «Compact VII 58,622», какие
    уровни бывают) берутся из ВСЕХ источников: база NEU, живой дамп, подсказки игроков, аукцион;
  * уровень — часть ключа (римские цифры мод не обобщает), поэтому секция размножается на все
    уровни до наибольшего встреченного.

Пишет два словаря:
  97-enchant-sections.json       обычный режим, едет всем (priority 20: сильнее 96, чтобы текст был
                                 один на всех уровнях);
  87-full-enchant-sections.json  режим full, только на этой машине (priority 18: сильнее 86).
Где сервер кладёт пункты столбиком («ℏ …», «- …», «Cooldown», «58k blocks to tier up!»), рядом с
обычной записью лежит запись ПО РЯДАМ («⏎» + ключ, `core/RowLayout.java`): мод после 0.2.44 не
склеивает такие ряды, прежние её не видят.

⚠️ Имя зачарования в обычном режиме английское (по нему ищут на аукционе), ванильное — словом клиента.
⚠️ До 25.12.2026 сборщик читал один живой дамп и резал купленные абзацы: без перевода секцией
оставались 353 описания, 17 254 показа из 257 тысяч (Flowstate, Compact, Absorb, Lapidary…), ещё у 54
терялся цвет. Нарезка больше не нужна: таблица закрывает всё, что она давала.

Запуск:
  python tools/gen_enchant_sections.py              показать, что выйдет (≈40 с)
  python tools/gen_enchant_sections.py --apply      записать оба словаря
  python tools/gen_enchant_sections.py --missing 40 какие описания ещё не в таблице, по показам
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import color_lore  # noqa: E402
import enchant_bodies as table  # noqa: E402
import gen_abilities  # noqa: E402
import pkey  # noqa: E402
from check_contract import SOURCES, java_runs  # noqa: E402

PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
LANG = "ru_ru"
OUT = "97-enchant-sections.json"
FULL_OUT = "87-full-enchant-sections.json"
INDEX = PACKS / "index.json"
PREFIX = "\u23ce"                       # RowLayout.PREFIX — запись по рядам
PLACE = "\ue067"                        # значок места: «on  The Garden»
# до L: с описанием зачарования совпадают и награды навыков («Farmhand L»)
LEVELS = [tens + ones for tens in ("", "X", "XX", "XXX", "XL")
          for ones in ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")]
LEVELS = [{"XXXX": "XL", "XLX": "L"}.get(x, x) for x in LEVELS]
KEY = re.compile(r"^([A-Z][A-Za-z' -]*?) ([IVXLC]+)((?: \{n\}[kM]?)?) (.+)$")
# сколько раз надо увидеть чужое имя с нашим описанием, чтобы делать ему секции: разовые — опечатки и куски меню
ENOUGH = 2

# имена зачарований, которых нет в 77-sb-enchants (или там они переведены наполовину), — для режима full
FULL_NAMES = {
    "Wisdom": "Мудрость", "Bank": "Банк", "Woodsplitter": "Дровокол", "Scuba": "Акваланг", "Charm": "Оберег",
    "Pesterminator": "Истребитель вредителей", "Ultimate Jerry": "Ультимативный Джерри", "Rainbow": "Радуга",
}


class Section:
    """Описание в том виде, как его прислал сервер: значки, счётчик, хвост и разбивка на строки."""

    def __init__(self, counter: str, lines: tuple[str, ...], tail: str):
        self.counter, self.lines, self.tail = counter, lines, tail

    def text(self) -> str:
        return " ".join(self.lines)


def gather() -> tuple[dict, dict, collections.Counter]:
    """
    (имя, счётчик, текст, хвост) -> {показов, разбивки}; имя -> встреченные уровни; описания без перевода -> показы.
    """
    found: dict[tuple[str, str, str, str], dict] = {}
    levels: dict[str, set[int]] = collections.defaultdict(set)
    missing: collections.Counter = collections.Counter()
    glued: collections.Counter = collections.Counter()

    def feed(lines: list, shows: int) -> None:
        plain = [pkey.strip_codes(str(x)).strip() for x in lines]
        for start, end in java_runs(plain):
            run = [pkey.generalize(x) for x in plain[start:end]]
            heads = [i for i, row in enumerate(run) if pkey.ENCHANT_HEAD.match(row)]
            parts = []
            for order, at in enumerate(heads):
                stop = heads[order + 1] if order + 1 < len(heads) else len(run)
                name, level = pkey.ENCHANT_HEAD.match(run[at]).groups()
                counter = run[at][len(name) + 1 + len(level):]
                body = [row for row in run[at + 1:stop] if row]
                if level in LEVELS:
                    levels[name].add(LEVELS.index(level) + 1)
                if not body:
                    parts.append(None)
                    continue
                tail = body.pop() if len(body) > 1 and table.TAIL.match(body[-1]) else ""
                english = gen_abilities.canon(" ".join(body))
                if table.russian(english) is None:
                    missing[(name, english)] += shows
                    parts.append(None)
                    continue
                key = (name, counter, " ".join(body), tail)
                entry = found.setdefault(key, {"shows": 0, "splits": collections.Counter()})
                entry["shows"] += shows
                entry["splits"][tuple(body)] += shows or 1
                parts.append((key, level))
            # мод до 0.2.45 не считал «Compact VII 58,622» заголовком и клеил его к соседу сверху
            for upper, lower in zip(parts, parts[1:]):
                if upper and lower and lower[0][1] and not upper[0][1]:
                    glued[(upper, lower)] += shows

    for path in SOURCES:
        if path.exists():
            for block in json.loads(path.read_text(encoding="utf-8")).get("tooltips") or []:
                feed(block["lines"], 1)
    for lines in color_lore.auction_lore().values():
        feed(lines, 1)
    gather.glued = glued
    return found, levels, missing


def fit_spaces(russian: str, english: str) -> str:
    """
    Пробел между числом и значком — как в этом виде описания.

    «+{n}❤ Health» и «+{n} ❤ Health» — одно описание у разных поколений сервера. Вплотную число ВСЕГДА
    одного цвета со значком (замер 24.12: 2 440 против 3), поэтому вместе с пробелом уходит и чужой код.
    """
    for number, icon in enumerate(gen_abilities.ICON.finditer(english), 1):
        before = english[:icon.start()]
        mark = r"\{i%d\}" % number
        if re.search(r"\{n\}%?$", before):
            russian = re.sub(r"(§.)?([+-]?\{n\}%?) ((?:§.)?)" + mark,
                             lambda m: (m.group(3) or m.group(1) or "") + m.group(2) + "{i%d}" % number, russian, count=1)
        elif re.search(r"\{n\}%? $", before):
            russian = re.sub(r"(\{n\}%?)" + mark, lambda m: m.group(1) + " {i%d}" % number, russian, count=1)
    return russian


def fill(russian: str, english: str) -> str | None:
    """Русское описание со значками ЭТОГО вида описания; None — значки не сошлись."""
    place = PLACE in english
    english = re.sub(PLACE + " ?", "", english)
    russian = russian.replace("{p}", PLACE + " " if place else "")
    marks = len(set(re.findall(r"\{i\d+\}", russian)))
    icons = gen_abilities.ICON.findall(english)
    if icons and len(icons) < marks:    # старый вид: последние значки сервер ещё не ставил («bonus Pests»)
        russian = re.sub(r"\{i(\d+)\} ?", lambda m: m.group() if int(m.group(1)) <= len(icons) else "", russian)
    return gen_abilities.put_icons(fit_spaces(russian, english), english)


def head_translation(head: str) -> str:
    """Имя зачарования: ванильное — словом клиента, остальное как есть (словарь SkyBlock-зачарований выключен)."""
    from check_sections import expand_keys

    dic = _dictionaries()
    hit = dic.exact.get(head)
    if hit and "@" in hit[0]:
        return expand_keys(hit[0]) or head
    for rule in dic.rules:
        pattern, replacement = rule.pattern, rule.replacement
        match = pattern.fullmatch(head)
        if match and "@" in replacement:
            try:
                filled = match.expand(re.sub(r"\$(\d)", r"\\\1", replacement))
            except (re.error, IndexError):
                return head
            return expand_keys(filled) or head
        if match:
            break
    return head


_DIC = None


def _dictionaries():
    global _DIC
    if _DIC is None:
        import status
        _DIC = status.Dictionaries()
    return _DIC


def named(title: str, head: str) -> str:
    """
    Имя в начале перевода. Ванильное, переведённое словом клиента, — с цветом: границу заголовка мод ищет
    сверкой с построчным переводом, а у клиента на английском строка «Efficiency I» остаётся как есть, и
    «Эффективность I» стекала в описание. С цветом граница видна и без сверки (цвет на экране — сервера).
    """
    return title if title == head else "§7§9" + title


def tail_of(tail: str) -> str | None:
    """«150k blocks to tier up!» -> своя строка под описанием."""
    count, unit = table.TAIL.match(tail).groups()
    return "§8До следующей ступени — %s %s!" % (count, table.UNITS[unit]) if unit in table.UNITS else None


def rows_sizes(splits: collections.Counter, english: str) -> list[int] | None:
    """Сколько слов ключа в каждом ряду описания: граница ряда обязана стоять на конце строки сервера."""
    wanted = english.split(table.ROW)
    for split, _shows in splits.most_common():
        sizes, at, done = [], 0, True
        for row in wanted:
            start = at
            while at < len(split) and gen_abilities.canon(" ".join(split[start:at + 1])) != row:
                at += 1
            if at >= len(split):
                done = False
                break
            at += 1
            sizes.append(sum(len(line.split()) for line in split[start:at]))
        if done and at == len(split):
            return sizes
    return None


def build(found: dict, levels: dict[str, set[int]], heads, choose) -> tuple[dict[str, str], dict[str, int], list[str]]:
    """Все секции одного режима: ключ -> перевод (и записи по рядам), показы, замечания. heads(имя, уровень) -> имя."""
    made: dict[str, str] = {}
    shows: dict[str, int] = {}
    notes: list[str] = []
    for (name, counter, body, tail), entry in sorted(found.items(), key=lambda x: -x[1]["shows"]):
        english, russian = table.russian(gen_abilities.canon(body))
        ready = fill(choose(russian), body)
        if ready is None:
            notes.append(f"значки не сошлись ({entry['shows']}): {name}: {body[:110]}")
            continue
        last = tail_of(tail) if tail else None
        if tail and last is None:
            notes.append(f"неизвестный хвост: {tail}")
            continue
        rows = ready.split(table.ROW) + ([choose(last)] if last else [])
        sizes = rows_sizes(entry["splits"], english) if len(rows) > 1 else None
        if sizes and tail:
            sizes = sizes + [len(tail.split())]
        top = max(levels[name]) if entry["shows"] >= ENOUGH else 0
        for number in sorted(set(range(1, top + 1)) | levels[name]):
            head = f"{name} {LEVELS[number - 1]}"
            title = heads(name, LEVELS[number - 1])
            if title is None:
                break
            key = " ".join(x for x in (head + counter, body, tail) if x)
            if key in made:
                continue
            shown = title + (f" §8{counter.strip()}" if counter else "")
            made[key] = f"{named(title, head)}{shown[len(title):]}§7 " + "§7 ".join(rows).replace("§7§7", "§7")
            shows[key] = entry["shows"]
            if sizes:
                first = len((head + counter).split())
                made[PREFIX + key] = ",".join(map(str, [first] + sizes)) + "\n" + "\n".join(
                    ["=" + pkey.strip_codes(shown)] + [row if row.startswith("§") else "§7" + row for row in rows])
    return made, shows, notes


def carry(before: dict[str, str], made: dict[str, str], heads, choose) -> int:
    """
    Прежние записи, которых нет среди собранных (уровень выше встреченных, вид описания ушёл из источников), —
    тем же текстом таблицы. Дамп редеет, а уровни у Hypixel растут: терять их незачем.
    """
    added = 0
    for key in before:
        match = KEY.match(key)
        if key in made or not match:
            continue
        name, level, counter, body = match.groups()
        hit = table.russian(gen_abilities.canon(body))
        title = heads(name, level)
        ready = fill(choose(hit[1]), body) if hit and title else None
        if ready is None:
            continue
        rows = ready.split(table.ROW)
        made[key] = (f"{named(title, f'{name} {level}')}{' §8' + counter.strip() if counter else ''}§7 "
                     + "§7 ".join(rows).replace("§7§7", "§7"))
        added += 1
    return added


def glue_for_old(made: dict[str, str], glued: collections.Counter) -> dict[str, str]:
    """
    Для мода до 0.2.45: «Flowstate III … Compact VII {n} Gain …» — он не узнавал заголовок со счётчиком.

    Берём только встреченные соседства: два описания подряд одной записью, каждое уже готово.
    """
    out: dict[str, str] = {}
    for ((upper, high), (lower, low)), _shows in glued.most_common():
        first = " ".join(x for x in (f"{upper[0]} {high}{upper[1]}", upper[2], upper[3]) if x)
        second = " ".join(x for x in (f"{lower[0]} {low}{lower[1]}", lower[2], lower[3]) if x)
        if first in made and second in made and f"{first} {second}" not in made:
            out[f"{first} {second}"] = f"{made[first]} §9{made[second].removeprefix('§7§9')}"
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Секции зачарований из таблицы описаний")
    parser.add_argument("--apply", action="store_true", help="записать словари 97 и 87")
    parser.add_argument("--missing", type=int, default=0, help="сколько описаний без перевода показать")
    args = parser.parse_args()

    wrong = table.problems()
    if wrong:
        print("⚠️ СТОП: в таблице enchant_bodies ошибки:", *wrong[:10], sep="\n   ")
        return 2

    found, levels, missing = gather()
    books = {name for (name, *_rest), entry in found.items() if entry["shows"] >= ENOUGH}
    if args.missing:
        rest = [(shows, name, body) for (name, body), shows in missing.items() if name in books]
        print(f"описаний без перевода у известных зачарований: {len(rest)}, показов {sum(x[0] for x in rest)}")
        for shows, name, body in sorted(rest, reverse=True)[:args.missing]:
            print(f"  {shows:>5} | {name} | {body[:200]}")
        return 0

    names = json.loads((PACKS / LANG / "77-sb-enchants.json").read_text(encoding="utf-8")).get("exact") or {}
    vanilla: dict[str, str] = {}
    # имя, которое обычный режим переводит строкой («Farmhand III» — награда навыка), и в секции такое же
    by_line = gen_abilities.by_line([f"{name} {level}" for name in levels for level in LEVELS])

    def normal_head(name: str, level: str) -> str:
        head = f"{name} {level}"
        if head not in vanilla:
            vanilla[head] = head_translation(head)
            if vanilla[head] == head and "@" not in by_line.get(head, "@"):
                vanilla[head] = by_line[head]
        return vanilla[head]

    def full_head(name: str, level: str) -> str | None:
        ready = normal_head(name, level)
        if ready != f"{name} {level}":
            return ready                # ванильное: слово клиента одно на оба режима
        russian = FULL_NAMES.get(name) or names.get(name)
        return f"{russian} {level}" if russian and not re.search("[A-Za-z]{2,}", russian) else None

    normal, shows, notes = build(found, levels, normal_head, table.normal)
    full, _shows, full_notes = build(found, levels, full_head, table.full)
    old = glue_for_old(normal, gather.glued)
    for note in notes[:12]:
        print("  ⚠️", note)
    print(f"описаний в таблице: {len(table.BODIES)}; видов описаний у сервера: {len(found)}")
    print(f"обычный режим: секций {sum(not k.startswith(PREFIX) for k in normal)}, из них по рядам "
          f"{sum(k.startswith(PREFIX) for k in normal)}; соседств для мода до 0.2.45: {len(old)}")
    print(f"режим full: секций {sum(not k.startswith(PREFIX) for k in full)}, по рядам "
          f"{sum(k.startswith(PREFIX) for k in full)}")
    normal.update(old)

    code = 0
    for name, made, heads, choose, extra in (
            (OUT, normal, normal_head, table.normal, {
                "id": "enchant_sections", "priority": 20,
                "_comment": "Отдельные зачарования: «заголовок + описание» -> перевод. Собрано tools/gen_enchant_sections.py "
                            "из описаний tools/enchant_bodies.py (правь их, а не этот файл). Ключ с «⏎» — та же секция по рядам."}),
            (FULL_OUT, full, full_head, table.full, {
                "id": "full_enchant_sections", "priority": 18, "default": False, "group": "full",
                "about": "Секции зачарований для режима full: русское имя в заголовке и русские характеристики",
                "_comment": "Собрано tools/gen_enchant_sections.py из описаний tools/enchant_bodies.py (правь их). "
                            "Priority 18 — сильнее 86-full-paragraphs."})):
        path = PACKS / LANG / name
        before = json.loads(path.read_text(encoding="utf-8")).get("paragraphs") or {} if path.exists() else {}
        carried = carry(before, made, heads, choose)
        lost = [key for key in before if key not in made and not key.startswith(PREFIX)]
        print(f"{name}: было {len(before)}, стало {len(made)}, новых {sum(k not in before for k in made)}, "
              f"изменилось {sum(k in before and before[k] != made[k] for k in made)}, "
              f"перенесено прежних {carried}, пропало {len(lost)}")
        if lost:
            print("⚠️ СТОП: секции пропали без замены — словарь не тронут:")
            for key in lost[:8]:
                print("   ", key[:140])
            code = 2
            continue
        if args.apply:
            pack = {**extra, "only": ["item_lore"], "paragraphs": made}
            path.write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
            index = json.loads(INDEX.read_text(encoding="utf-8"))
            if name not in index["languages"][LANG]:       # не вписал в index.json — молча не загрузится
                index["languages"][LANG] = sorted(index["languages"][LANG] + [name])
                INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
            print("  записано:", path.relative_to(ROOT))
    if not args.apply:
        print("\nэто СУХОЙ прогон — чтобы записать, добавь --apply")
        gather.result = (normal, full, shows)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
