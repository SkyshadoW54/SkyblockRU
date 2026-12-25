# -*- coding: utf-8 -*-
"""
ВСЕ ПРЕДМЕТЫ SKYBLOCK глазами игрока: настоящий Minecraft, наш мод, сверка с оригиналом.

Зачем (24.12, мысль игрока): «может, мы установим мод, который показывает все предметы,
и ты будешь проверять переводы таким образом… находить ошибки в цветах или недостатке
перевода». Заходить для этого на сервер не нужно: моды со списком предметов берут его из
открытой базы NEU, а она лежит у нас. Прежние ревизии (`screen_audit`,
`check_color_markup`) сверяют СЛОВАРЬ с оригиналом и не знают, что мод делает дальше:
заголовок он красит цветом сервера, плоский перевод — догадкой, текст режет на строки.
Здесь судится то, что НАРИСОВАНО.

Как: предметы трёх источников — база NEU (целые подсказки), аукцион, запись живой игры
(абзацы) — кладутся в настоящий клиент (`tools/bench_game`, без сервера и аккаунта).
Словари — нынешние, из `src`, даже если jar собран раньше. Оба режима за один запуск.

Правила точные, без порогов (кроме «лишку»):

  ЧИСЛО     каждое число того же цвета, что в оригинале
  СЛОВО     слово, уцелевшее дословно (имя, термин), того же цвета, что в оригинале
  ЗНАЧОК    то же для значка
  ПОТЕРЯ    цвет, которым в оригинале написано слово, на экране не встречается
  БЕЗ СЛОВА цвет остался только на числе, хотя в оригинале красил и слово
  ЧУЖОЙ     на экране цвет, которого в оригинале нет
  ЛИШКУ     цвет разлился: его доля выросла в разы (порог — `check_color_markup`)
  ЖИРНЫЙ    жирное в оригинале не жирное на экране или наоборот
  АНГЛИЙСКИЙ  на экране осталась английская проза (не имя и не термин)

Одно описание встречается в двух раскрасках (в базе NEU лежат и старые): словарь хранит одну,
и бедой считается только расхождение с НЫНЕШНЕЙ — строки «двоится» идут отдельным счётом.

    python tools/all_items.py                прогон и сводка (≈1 мин)
    python tools/all_items.py --judge        пересудить прошлый прогон без запуска игры (≈20 с)
    python tools/all_items.py --show 40      больше примеров
    python tools/all_items.py --key "кусок"  одна подсказка: оригинал и экран, оба режима

Итог — `data/work/all_items.json`.
⚠️ Чего не видит: меню, квесты и личные вещи, которых нет ни в базе, ни в записи игры, и
смысл перевода. База NEU отстаёт от игры: старые значки и старые тексты там бывают.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_game as bg  # noqa: E402
import check_color_markup as ccm  # noqa: E402
import check_drawn_colors as cdc  # noqa: E402
import color_lore as cl  # noqa: E402
import pkey  # noqa: E402
import screen_audit as sa  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "src" / "main" / "resources"
PACKS = "assets/skyblockru/packs/"
RESULT = ROOT / "data" / "work" / "all_items.json"
MODES = (("normal", "обычный"), ("full", "full"))

NAME_OF = {code[1]: name for name, code in cl.COLOR_CODES.items()}
CODE_OF = {name: code for name, code in cl.COLOR_CODES.items()}
# мобы и NPC базы: их «описание» написали составители базы, в игре его нет
NOT_ITEM = re.compile(r"_(NPC|MONSTER|ANIMAL|MINIBOSS|BOSS|SC|MAYOR|EVENT)$")
LATIN = re.compile(r"[A-Za-z][A-Za-z'\-]{2,}|(?<![A-Za-z])[IVXL]+(?![A-Za-z])")
LETTERS = re.compile(r"[A-Za-zА-Яа-яЁё]{2,}")
# Hypixel берёт значки и из чужих азбук (ථ, ꨃ, ࿉): буква не латиница и не кириллица — тоже значок
ICON = re.compile("[^\\w\\s\x00-\x7f§«»—–…“”‘’№]|[\ue000-\uf8ff]|[^\\W\\d_\x00-\u024f\u0370-\u052f]")
BODY = ("gray", "dark_gray")
FRESH = {"neu": 0, "auction": 1, "live": 2}   # чья раскраска новее: база NEU отстаёт от игры
# приписка самого мода под подсказкой: «Shift — подробности», «Alt — зачарования»
# ник игрока — не английский текст: «Seller: [VIP] steve_x», «[MVP+] steve_x», «- steve_x Lv25» (душа)
NICK = re.compile(r"((?:Seller|Bidder|Buyer|Creator|Продавец|Ставящий|Покупатель|Создатель): (?:\[[^\]]+\] )?"
                  r"|\[(?:VIP|MVP|YOUTUBE|ADMIN|GM)\+{0,2}\] |(?:^| )- (?=\w+ (?:Lv|Ур\.)\d))\w+")
# в базе NEU у питомцев вместо чисел заглушки: «+{1}», «Lvl {LVL}» — в игре там число
STUB = re.compile(r"\{(?:\d|LVL)\}")
# «24 hours» → «24 ч»: слово ушло в сокращение; предлог бывает в одну букву («from» → «с»)
UNIT = re.compile(r"(?:day|hour|minute|second)s?$")
SMALL = {"from", "with", "and", "for", "the", "per", "of", "to", "by", "in", "on"}
HINT = re.compile(r"(?:Shift|Alt) — [а-яё ]+(?:, (?:Shift|Alt) — [а-яё ]+)?$")


# ---------------------------------------------------------------- ЧТО ПОКАЗЫВАЕМ

def parse(line: str) -> list[tuple[str, str]]:
    """Строка с §-кодами -> куски (цвет[+b], текст), как их рисует игра."""
    color, bold, out = "white", False, []
    for part in re.split("(§.)", line):
        if re.fullmatch("§.", part):
            code = part[1].lower()
            if code in NAME_OF:
                color, bold = NAME_OF[code], False
            elif code == "l":
                bold = True
            elif code == "r":
                color, bold = "white", False
        elif part:
            out.append((color + ("+b" if bold else ""), part))
    return out


def gather() -> list[dict]:
    """Все предметы: источник, номер, строки (первая — имя) кусками (цвет, текст)."""
    out = []
    with zipfile.ZipFile(cl.REPO) as repo:
        for path in repo.namelist():
            if "/items/" not in path or not path.endswith(".json"):
                continue
            item = json.loads(repo.read(path))
            if NOT_ITEM.search(item["internalname"]) or not item.get("lore"):
                continue
            out.append({"src": "neu", "id": item["internalname"].split(";")[0], "name": item["displayname"],
                        "lines": [parse(STUB.sub("5", x)) for x in [item["displayname"], *item["lore"]]]})
    for key, lines in cl.auction_lore().items():
        out.append({"src": "auction", "id": "", "name": "", "lines": [[("white", "Paper")]] + [parse(x) for x in lines]})
    cases, _ = cdc.live()
    for case in cases:
        name = case["item"]
        out.append({"src": "live", "id": "", "name": name,
                    "lines": [[("white", name or "Paper")]] + [list(map(tuple, x)) for x in case["lines"]]})
    return out


def same_look(item: dict) -> str:
    """Одинаковые на вид предметы показываем один раз: числа не в счёт, цвета — в счёт."""
    return pkey.generalize("\n".join("|".join(f"{c}:{t}" for c, t in line) for line in item["lines"][1:])) + item["name"]


def jar_with_packs(jar: Path, packs: Path) -> Path:
    """Копия jar с НЫНЕШНИМИ словарями (или с чужими, `--packs`): правка словаря видна без сборки."""
    out = bg.WORK / ("items-" + jar.name)
    with zipfile.ZipFile(jar) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as new:
        for info in old.infolist():
            if not info.filename.startswith(PACKS):
                new.writestr(info, old.read(info))
        for path in sorted(packs.rglob("*.json")):
            new.write(path, PACKS + path.relative_to(packs).as_posix())
    return out


def draw(items: list[dict], packs: Path) -> dict[str, list[list[list[tuple[str, str]]]]]:
    """Режим -> нарисованные строки каждого предмета."""
    bg.WORK.mkdir(parents=True, exist_ok=True)
    libs = bg.libraries()
    bench = bg.build_bench(libs)
    bg.prepare_data()
    clean = lambda s: re.sub("[\t\n\r\x02-\x05]", " ", s)  # noqa: E731
    (bg.DATA / "items-all.tsv").write_text("\n".join(
        item["id"] + "\t" + "\x04".join("\x02".join(f"{c}\x03{clean(t)}" for c, t in line) for line in item["lines"])
        for item in items), encoding="utf-8")
    builds = sorted((ROOT / "versions/26.2/build/libs").glob("skyblockru-*.jar"), key=lambda p: p.stat().st_mtime)
    result = bg.run("items", jar_with_packs(builds[-1], packs), bench, libs, limit=400, window=(640, 360))
    print("  " + " | ".join(result.read_text(encoding="utf-8").splitlines()))
    return {mode: read(Path(f"{result}.items-{mode}")) for mode, _ in MODES}


def read(path: Path) -> list[list[list[tuple[str, str]]]]:
    out = []
    for row in path.read_text(encoding="utf-8").rstrip("\n").split("\n"):
        out.append([[tuple(piece.split("\x03", 1)) for piece in line.split("\x02")[1:]]
                    for line in row.split("\x04")[:-1]])
    return out


# ---------------------------------------------------------------- СУД

def letters(lines) -> tuple[str, list[str], list[bool]]:
    """Текст блока одной строкой, цвет и жирность каждого знака; §-коды внутри куска учтены."""
    text, color, bold = [], [], []
    for n, line in enumerate(lines):
        if n:
            text.append(" "); color.append(""); bold.append(False)
        for look, piece in line:
            name, *marks = look.split("+")
            own = now = (name or "white", "b" in marks)
            for part in re.split("(§.)", piece):
                if re.fullmatch("§.", part):
                    code = part[1].lower()
                    now = (NAME_OF[code], False) if code in NAME_OF else (now[0], True) if code == "l" else own if code == "r" else now
                    continue
                for ch in part:
                    text.append(ch); color.append(now[0]); bold.append(now[1])
    return "".join(text), color, bold


def plain(line) -> str:
    return pkey.CODE.sub("", "".join(t for _, t in line))


def blocks(lines) -> list[list]:
    """Подсказка -> куски между пустыми строками; приписка мода не в счёт."""
    out, run = [], []
    for line in list(lines) + [[]]:
        if HINT.match(plain(line).strip()):
            continue
        if plain(line).strip():
            run.append(line)
        elif run:
            out.append(run)
            run = []
    return out


def stem(word: str) -> str:
    """«Kuudra's», «Drones», «crux» и «Crux» — одно слово: форма цвета не меняет."""
    word = word.lower()
    return re.sub(r"(?:'s|s'|s)$", "", word) if len(word) > 3 else word


def spots(regex, text, color):
    """[(слово, цвет)] — цвет по первому знаку слова."""
    return [(m.group(), color[m.start()]) for m in regex.finditer(text)]


def judge(source: list, got: list, bold_known: bool = True) -> list[tuple[str, str, str, str]]:
    """Беды куска: (правило, слово, должно быть, нарисовано)."""
    st, sc, sb = letters(source)
    gt, gc, gb = letters(got)
    bad = []

    def expect(rule, had, have):
        colors = collections.defaultdict(dict)
        for word, c in had:
            colors[stem(word)][c] = True
        seen = set()
        for word, c in have:
            if stem(word) in colors and c not in colors[stem(word)] and (word, c) not in seen:
                seen.add((word, c))
                bad.append((rule, word, next(iter(colors[stem(word)])), c))

    sn, gn = spots(pkey.NUMBER, st, sc), spots(pkey.NUMBER, gt, gc)
    if [w for w, _ in sn] == [w for w, _ in gn]:
        bad += [("число", w, need, c) for (w, need), (_, c) in zip(sn, gn) if need != c]
    else:
        expect("число", sn, gn)
    expect("слово", spots(LATIN, st, sc), spots(LATIN, gt, gc))
    expect("значок", spots(ICON, st, sc), spots(ICON, gt, gc))

    with_word, words = {}, collections.defaultdict(set)          # цвет -> слово оригинала; слово -> его цвета
    for m in LETTERS.finditer(st):
        words[stem(m.group())].add(sc[m.start()])
    for m in LETTERS.finditer(st):
        word = m.group()
        # число перед словом сказало всё само: «2 bids» → «Ставок: 2», «24 hours» → «24 ч»
        told = st[:m.start()].rstrip()[-1:].isdigit() and (UNIT.match(word) or len(words[stem(word)]) > 1)
        if len(word) > 2 and word.lower() not in SMALL and not told:
            with_word.setdefault(sc[m.start()], word)
    ours, numbers = {}, {c for _, c in gn}
    for m in LETTERS.finditer(gt):
        ours.setdefault(gc[m.start()], m.group())
    for c, word in with_word.items():
        if c not in ours:
            bad.append(("без слова" if c in numbers else "потеря", word, c, ""))
    known = {c for ch, c in zip(st, sc) if not ch.isspace()}
    for c, word in ours.items():
        if c not in known:
            bad.append(("чужой", word, "", c))
    if len(known) > 1:
        size = lambda t, cs: collections.Counter(c for ch, c in zip(t, cs) if not ch.isspace())  # noqa: E731
        a, b = size(st, sc), size(gt, gc)
        for c in b:
            if c in a and c not in BODY and b[c] / sum(b.values()) > a[c] / sum(a.values()) * ccm.LEAK_RATIO + ccm.LEAK_PAD:
                bad.append(("лишку", ours.get(c, ""), "", c))
    if bold_known:
        thick = lambda t, bs: next((m.group() for m in LETTERS.finditer(t) if bs[m.start()]), "")  # noqa: E731
        was, now = thick(st, sb), thick(gt, gb)
        if bool(was) != bool(now):
            bad.append(("жирный", was or now, "жирный" if was else "обычный", "обычный" if was else "жирный"))
    return bad


# ---------------------------------------------------------------- СВОДКА

def paint(lines) -> str:
    """Куски -> строка с §-кодами, чтобы читать глазами."""
    out, last = [], None
    for n, line in enumerate(lines):
        out.append(" ⏎ " if n else "")
        for look, text in line:
            name, *marks = look.split("+")
            code = CODE_OF.get(name, "§f") + ("§l" if "b" in marks else "")
            out.append((code if code != last else "") + text)
            last = code
    return "".join(out)


def shown_counts() -> dict[str, int]:
    """Сколько раз абзац показан в игре — по корпусу, ключ ТОЧНЫЙ.

    ⚠️ Считали по ключу без значков, и редкому описанию со старым значком («☘») доставались показы
    его близнеца с новым: 21 545 «английских показов» оказались 2 298 (25.12).
    """
    return {para["text"]: para["count"] for para in json.loads(cl.CORPUS.read_text(encoding="utf-8"))["paragraphs"]
            if para.get("count")}


def judge_part(job: tuple[list, list, dict]) -> tuple[dict, dict, collections.Counter]:
    """Суд доли предметов — отдельным процессом: беды по кускам, верные раскраски и счёт."""
    items, drawn, counts = job
    index = sa.protected.mode_name_index()
    found, fine, keys, prose_memo, tally = {}, {}, {}, {}, collections.Counter()

    def key_of(source) -> str:
        rows = tuple(plain(x) for x in source)
        if rows not in keys:
            keys[rows] = pkey.key_of(list(rows))
        return keys[rows]

    for item, got in zip(items, drawn):
        src_blocks, got_blocks = blocks(item["lines"][1:]), blocks(got[1:])
        pairs = list(zip(src_blocks, got_blocks))
        if len(src_blocks) != len(got_blocks):
            tally["не сошлись"] += 1
            pairs = [([x for b in src_blocks for x in b], [x for b in got_blocks for x in b])]
        pairs.append(([item["lines"][0]], [got[0]]))
        for source, ours in pairs:
            tally["кусков"] += 1
            bad = judge(source, ours, item["src"] != "live")
            if not bad:
                key = key_of(source)
                fine[key] = max(fine.get(key, 0), FRESH[item["src"]])
            text = NICK.sub(r"\1Steve", " ".join(plain(x).strip() for x in ours))
            if re.search(r"(?<![A-Za-z])[a-z]{2,}", text):
                memo = pkey.generalize(text)
                if memo not in prose_memo:
                    theirs = NICK.sub(r"\1Steve", " ".join(plain(x).strip() for x in source))
                    prose_memo[memo] = sa.prose_left(theirs, text, index)
                if prose_memo[memo]:
                    bad = bad + [("английский", " ".join(prose_memo[memo][:6]), "", "")]
            if not bad:
                continue
            key = key_of(source)
            look = tuple(sorted({(r, need, have) for r, _, need, have in bad}))
            row = found.setdefault((key, look), {
                "key": key, "bad": bad, "items": 0, "src": item["src"], "name": item["name"],
                "shows": counts.get(key, 0), "source": paint(source), "drawn": paint(ours)})
            row["items"] += 1
    return found, fine, tally


def verdicts(items: list[dict], drawn: dict, counts: dict[str, int], pool) -> dict:
    """Оба режима, каждый в две доли: четыре процесса разом."""
    half = len(items) // 2
    parts = [(mode, slice(0, half) if first else slice(half, None)) for mode, _ in MODES for first in (True, False)]
    done = list(pool.map(judge_part, [(items[cut], drawn[mode][cut], counts) for mode, cut in parts]))
    report = {}
    for mode, title in MODES:
        found, fine, tally = {}, {}, collections.Counter()
        for (own, _), (rows, good, count) in zip(parts, done):
            if own != mode:
                continue
            tally += count
            for key, fresh in good.items():
                fine[key] = max(fine.get(key, 0), fresh)
            for key, row in rows.items():
                if key in found:
                    found[key]["items"] += row["items"]
                else:
                    found[key] = row
        twice = [r for r in found.values() if fine.get(r["key"], -1) >= FRESH[r["src"]]
                 and any(b[0] != "английский" for b in r["bad"])]
        for row in twice:                            # цвет верен для другой, не более старой раскраски того же текста
            row["bad"] = [b for b in row["bad"] if b[0] == "английский"]
        rows = sorted((r for r in found.values() if r["bad"]), key=lambda r: (-r["shows"], -r["items"]))
        report[mode] = {"tally": dict(tally), "rows": rows}
        rules, shows = collections.Counter(), collections.Counter()
        for row in rows:
            for rule in {b[0] for b in row["bad"]}:
                rules[rule] += 1
                shows[rule] += row["shows"]
        print(f"\nрежим {title}: кусков {tally['кусков']}, с бедой {len(rows)} разных; "
              f"раскраска двоится в самой игре: {len(twice)}; "
              f"подсказок, где число кусков не сошлось: {tally['не сошлись']}")
        for rule, n in rules.most_common():
            print(f"    {rule:11s} {n:6d}   показов в игре {shows[rule]}")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="все предметы SkyBlock через настоящий клиент с нашим модом")
    ap.add_argument("--judge", action="store_true", help="пересудить прошлый прогон, игру не запускать")
    ap.add_argument("--show", type=int, default=12)
    ap.add_argument("--key", help="показать подсказки, где встречается кусок текста")
    ap.add_argument("--packs", type=Path, default=RESOURCES / PACKS, help="словари из другой папки (копия «до») — сравнить")
    ap.add_argument("--out", type=Path, default=RESULT, help="куда записать итог")
    args = ap.parse_args()
    start = time.time()
    items, seen = [], set()
    for item in gather():
        look = same_look(item)
        if look not in seen:
            seen.add(look)
            items.append(item)
    print(f"предметов и описаний: {len(items)} разных ("
          + ", ".join(f"{k} {v}" for k, v in collections.Counter(x["src"] for x in items).items()) + ")")
    pool = cf.ProcessPoolExecutor(4)
    counts = pool.submit(shown_counts)               # корпус читается, пока грузится игра
    if args.judge or args.key:
        drawn = {mode: read(Path(f"{bg.WORK / 'result-26.2.txt'}.items-{mode}")) for mode, _ in MODES}
    else:
        drawn = draw(items, args.packs)
    for mode, _ in MODES:
        assert len(drawn[mode]) == len(items), f"прогон старый: {len(drawn[mode])} из {len(items)} — запустите без --judge"
    if args.key:
        for n, item in enumerate(items):
            if args.key.lower() in " ".join(plain(x) for x in item["lines"]).lower():
                print(f"\n[{item['src']}] {item['name']}\n  игра:    {paint(item['lines'])}")
                for mode, title in MODES:
                    print(f"  {title:8s} {paint(drawn[mode][n])}")
        return 0
    report = verdicts(items, drawn, counts.result(), pool)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for mode, title in MODES:
        print(f"\n--- {title}: чаще всего на экране")
        for row in report[mode]["rows"][:args.show]:
            print(f"  [{row['shows']}] " + "; ".join(f"{r} «{w}» {need}→{have}" for r, w, need, have in row["bad"][:4]))
            print(f"      игра:  {row['source'][:230]}\n      экран: {row['drawn'][:230]}")
    print(f"\n{time.time() - start:.0f} с, полный список — {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
