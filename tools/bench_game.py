# -*- coding: utf-8 -*-
"""
FPS с модом и без — в НАСТОЯЩЕМ клиенте, одной командой.

Беда, ради которой написано (24.12). Игрок в четвёртый раз спросил, не мод ли режет
FPS. Прежние ответы опирались на `check_speed.py`, а он зовёт переводчик без игры:
отрисовки, подсказок и видеокарты не видит. На деле вышло две находки, и обе — вне его
поля зрения: игра шла на встроенной Intel вместо NVIDIA (40 FPS с модом и без него), а
подсказка под курсором стоила 2,8 мс на кадр.

Что делает: собирает маленький мод-стенд (`tools/bench_game/`), кладёт его рядом с нашим
jar во ВРЕМЕННУЮ папку (`data/work/_bench`, не в git) и запускает клиент MultiMC без
аккаунта и без сервера. Одиночный мир, сцена «хаб» из живых строк дампа: 150 надписей,
60 фигур, боковая панель. Мод включается и выключается раундами вперемешку.

    python tools/bench_game.py                 лобби, сундук, подсказка — с модом и без (≈2,5 мин)
    python tools/bench_game.py --system-gpu    на той видеокарте, какую даёт Windows (как у игрока)
    python tools/bench_game.py --tips СТАРЫЙ.jar [--full on|off]
                                               вывод ВСЕХ подсказок дампа, с цветами: старая
                                               сборка против нынешней, оба режима (≈3 мин)
    python tools/bench_game.py --profile       какой наш метод ест время подсказки
    python tools/bench_game.py --look --game 26.4.1
                                               СНИМКИ экрана: чат, панель, таб, босс, подсказки у краёв,
                                               подсказка без мода — глазами проверить новую версию игры (≈1 мин)

⚠️ Пока идёт замер, ничего тяжёлого не запускать: числа поплывут.
⚠️ Смотреть на РАЗНИЦУ «ВКЛ/ВЫКЛ» внутри одного запуска. Сам FPS между запусками гуляет:
   нагрев, фоновые программы, чем занят ноутбук.
⚠️ Правил `TextHooks`, `TooltipMemo`, `Paragraphs`, `Translator` — прогнать `--tips` со
   старым jar: `engine_ab.py` сверяет поиск перевода, а здесь — то, что видно на экране.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
MULTIMC = Path("C:/MultiMC")
VERSION = "26.2"         # --game: любая, на которую едет наш jar
# дамп, настройки и ресурспаки — всегда из инстанса, где игрок играет
INSTANCE = MULTIMC / "instances" / "26.2" / ".minecraft"
DUMP = INSTANCE / "config" / "skyblockru" / "dump"
SOURCE = ROOT / "tools" / "bench_game"
WORK = ROOT / "data" / "work" / "_bench"
DATA = WORK / "data"
META = "https://meta.multimc.org/v1"
UA = "SkyblockRU/dev"
# ⚠️ Так драйвер NVIDIA отдаёт процессу дискретную видеокарту. Проверено здесь же, по строке
# «Using graphics device» в логе; документации у переменной нет, поэтому печатаем, что вышло.
NVIDIA = {"SHIM_MCCOMPAT": "0x800000001"}
TIP_LIMIT = 1600         # подсказок в смешанной выборке
BIG = 30                 # с какого числа строк подсказка «большая»


def game_dir() -> Path:
    """У каждой версии игры своя папка: мир, поднятый новой версией, старая не откроет."""
    return WORK / ("game" if VERSION == "26.2" else f"game-{VERSION}")


def build_of() -> str:
    """Какая из НАШИХ сборок едет на эту версию игры: 26.4.1 играет на jar 26.4."""
    from check_mixin_gate import built_range, declared_versions
    from pack import in_range
    for version, _ in declared_versions():
        if in_range(VERSION, built_range(version) or f"~{version}"):
            return version
    raise SystemExit(f"под Minecraft {VERSION} сборки нет — смотрите settings.gradle.kts")


def meta(uid: str, version: str) -> dict:
    """Описание части сборки: из MultiMC, а чего он ещё не качал — с его же сервера."""
    here = MULTIMC / "meta" / uid / f"{version}.json"
    if not here.exists():
        here = WORK / "meta" / uid / f"{version}.json"
    if not here.exists():
        here.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(f"{META}/{uid}/{version}.json", headers={"User-Agent": UA})
        here.write_bytes(urllib.request.urlopen(request, timeout=60).read())
    return json.loads(here.read_text(encoding="utf-8"))


def library(lib: dict, path: str) -> Path:
    """Файл библиотеки: из MultiMC либо скачанный по адресу из описания, с проверкой sha1."""
    ready = MULTIMC / "libraries" / path
    if ready.exists():
        return ready
    ready = WORK / "libraries" / path
    if not ready.exists():
        artifact = (lib.get("downloads") or {}).get("artifact")
        if not artifact:
            raise SystemExit(f"нет библиотеки {path} — запустите инстанс {VERSION} один раз из MultiMC")
        raw = urllib.request.urlopen(urllib.request.Request(artifact["url"], headers={"User-Agent": UA}),
                                     timeout=60).read()
        if hashlib.sha1(raw).hexdigest() != artifact["sha1"]:
            raise SystemExit(f"sha1 не сошёлся: {artifact['url']}")
        ready.parent.mkdir(parents=True, exist_ok=True)
        ready.write_bytes(raw)
    return ready


def java_home() -> Path:
    """Java, которой MultiMC запускает игру: замер другой мерил бы другую игру."""
    text = (MULTIMC / "multimc.cfg").read_text(encoding="utf-8", errors="replace")
    return Path(re.search(r"^JavaPath=(.+)$", text, re.M).group(1).strip()).parent


def libraries() -> list[str]:
    """Тот же набор, что собирает MultiMC, — из его же описаний версий."""
    pack = json.loads((MULTIMC / "instances" / VERSION / "mmc-pack.json").read_text(encoding="utf-8"))
    out = []
    for part in reversed(pack["components"]):
        for lib in meta(part["uid"], part["version"]).get("libraries", []):
            group, name, version, *kind = lib["name"].split(":")
            if kind and kind[0].startswith("natives") and kind[0] != "natives-windows":
                continue
            rules = lib.get("rules", [])
            if rules and not any(r["action"] == "allow" and r.get("os", {}).get("name") in (None, "windows")
                                 for r in rules):
                continue
            tail = f"-{kind[0]}" if kind else ""
            out.append(str(library(lib, f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}{tail}.jar")))
    out.append(str(MULTIMC / "libraries/com/mojang/minecraft" / VERSION / f"minecraft-{VERSION}-client.jar"))
    return out


def fabric_api() -> Path:
    if VERSION == "26.2":
        return next((INSTANCE / "mods").glob("fabric-api-*.jar"))
    import pack
    found, _ = pack.api_for(VERSION, offline=False)
    if not found:
        raise SystemExit(f"нет Fabric API под Minecraft {VERSION}")
    return found


def build_bench(libs: list[str]) -> Path:
    api = fabric_api()
    inner = WORK / api.stem
    if not inner.exists():
        with zipfile.ZipFile(api) as jar:
            jar.extractall(inner, [n for n in jar.namelist() if n.startswith("META-INF/jars/")])
    out = WORK / f"classes-{VERSION}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    classes = ROOT / "versions" / build_of() / "build" / "classes" / "java" / "main"
    path = libs + [str(classes)] + [str(p) for p in inner.rglob("*.jar")]
    done = subprocess.run([str(java_home() / "javac.exe"), "-nowarn", "-proc:none", "-encoding", "UTF-8",
                           "-cp", ";".join(path), "-d", str(out), *map(str, SOURCE.rglob("*.java"))],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise SystemExit("стенд не собрался:\n" + done.stderr[-2500:])
    jar = WORK / f"skyrubench-{VERSION}.jar"
    with zipfile.ZipFile(jar, "w") as zipped:
        for one in out.rglob("*.class"):
            zipped.write(one, one.relative_to(out).as_posix())
        for name in ("fabric.mod.json", "skyrubench.mixins.json"):
            zipped.write(SOURCE / name, name)
    return jar


def prepare_data() -> None:
    """Живые строки дампа в простой формат: кусок «цвет\\x03текст», куски через \\x02, строки через \\x04."""
    DATA.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(5)

    def clean(text: str) -> str:
        text = text.replace("\t", " ").replace("\n", " ").replace("{s}", "Steve")
        return re.sub(r"\{n\}", lambda _: str(rnd.randint(1, 9999)), text)

    def write(name: str, rows: list[str]) -> None:
        (DATA / name).write_text("\n".join(rows), encoding="utf-8")

    def join(pieces) -> str:
        return "\x02".join(f"{clean(color)}\x03{clean(text)}" for color, text in pieces)

    def paint(line: str) -> str:
        # в дампе подсказок цвета нет: красим числа и имена, иначе путь раскраски стоял бы без дела
        parts = re.split(r"([+\-]?\d[\d,.]*%?|(?<= )[A-Z][a-z]+ [A-Z][a-z]+(?= |\.|$))", clean(line))
        colors = ["green", "gold", "aqua", "red", "blue", "yellow"]
        return "\x02".join((rnd.choice(colors) if re.match(r"[+\-]?\d|[A-Z][a-z]+ [A-Z]", p) else "gray") + "\x03" + p
                           for p in parts if p)

    panels = json.loads((DUMP / "panel-colors.json").read_text(encoding="utf-8"))["cases"]
    write("rows.tsv", [f"{c['source']}\t{join(c['pieces'])}" for c in panels])
    seen = json.loads((DUMP / "preview.json").read_text(encoding="utf-8"))["cases"]
    seen = ["\x04".join(join(row) for row in c["before"]) for c in seen if len(c["before"]) > 1]
    tips = [t for t in json.loads((DUMP / "tooltips.json").read_text(encoding="utf-8"))["tooltips"]
            if len(t["lines"]) > 1 and t["item"]]
    drawn = [(len(t["lines"]), "\x04".join(["gold\x03" + clean(t["lines"][0])] + [paint(x) for x in t["lines"][1:]]))
             for t in tips]
    write("tips-seen.tsv", seen)
    write("tips-all.tsv", seen + [row for _, row in drawn])
    mix = [row for size, row in drawn if size >= 6]
    rnd.shuffle(mix)
    write("tips-mix.tsv", mix[:TIP_LIMIT])
    write("tips-big.tsv", [row for size, row in drawn if size >= BIG][:120])
    samples = json.loads((DUMP / "item-ids.json").read_text(encoding="utf-8")).get("samples", {})
    write("nbt.txt", [clean(v) for v in samples.values() if 400 < len(v) < 1990])


def prepare_look() -> None:
    """Что показать на снимках: пояс с бонусом комплекта (снимок игрока, 24.12) и вещи дампа с их цветами."""
    def row(*pieces) -> str:
        return "\x02".join(f"{color}\x03{text}" for color, text in pieces)

    empty = row(("gray", ""))
    belt = [row(("green", "Mithril Belt")), row(("gray", "Mining Speed: "), ("gold", "+10")),
            row(("gray", "Mining Fortune: "), ("gold", "+5")), empty,
            row(("gray", "Grants "), ("gold", "+10\ue053 Mining Fortune"), ("gray", " while")),
            row(("gray", "mining "), ("dark_green", "Mithril"), ("gray", ".")), empty,
            row(("gold", "Full Set Bonus: Dwarf Wannabe "), ("gray", "(2/4)")),
            row(("gray", "Grants "), ("gold", "+30\ue015 Mining Speed"), ("gray", " and "), ("gold", "+15\ue053")),
            row(("gold", "Mining Fortune"), ("gray", " while in the "), ("dark_green", "\ue067 Dwarven")),
            row(("dark_green", "Mines"), ("gray", ".")), empty, row(("yellow", "Right-click to equip!")), empty,
            row(("dark_gray", "This item can be reforged!")), row(("green+b", "UNCOMMON BELT"))]
    seen = [c["before"] for c in json.loads((DUMP / "preview.json").read_text(encoding="utf-8"))["cases"]]
    seen = sorted((c for c in seen if len(c) > 12), key=len, reverse=True)[:12]
    fill = lambda text: re.sub(r"\{n\}", "7", text.replace("{s}", "Steve"))
    rows = ["\x04".join(belt)] + ["\x04".join(row(*((c, fill(t)) for c, t in line)) for line in c) for c in seen]
    (DATA / "look-items.tsv").write_text("\n".join(rows), encoding="utf-8")
    hud = {"chat0": ("gray", "Warping..."), "chat1": ("red", "Your inventory is full!"),
           "title": ("gold", "SKYBLOCK LEVEL UP"), "subtitle": ("green", "Quest Complete!"),
           "boss": ("yellow", "Objective: Enter the Security Hall"),
           "header": ("aqua", "You are playing on MC.HYPIXEL.NET"),
           "footer": ("green", "Ranks, Boosters & MORE! STORE.HYPIXEL.NET")}
    out = [f"{name}\t{row(piece)}" for name, piece in hud.items()]
    out.append("bar\t" + row(("red", "249/249\ue010     "), ("gray", "\ue067 "), ("dark_green", "Forest     "),
                             ("aqua", "109/109\ue003 Mana     ")))
    (DATA / "look-hud.tsv").write_text("\n".join(out), encoding="utf-8")


def prepare_game(mod: Path, bench: Path, full: bool | None) -> None:
    GAME = game_dir()
    for name in ("mods", "config/skyblockru/dump", "config/skyblockru/packs", "resourcepacks"):
        (GAME / name).mkdir(parents=True, exist_ok=True)
    for old in (GAME / "mods").iterdir():
        old.unlink()
    for jar in (fabric_api(), mod, bench):
        shutil.copy2(jar, GAME / "mods")
    for pack in (INSTANCE / "resourcepacks").glob("*.zip"):
        if not (GAME / "resourcepacks" / pack.name).exists():
            shutil.copy2(pack, GAME / "resourcepacks")
    options = dict(line.split(":", 1) for line in
                   (INSTANCE / "options.txt").read_text(encoding="utf-8").splitlines() if ":" in line)
    options |= {"enableVsync": "false", "maxFps": "260", "fullscreen": "false", "pauseOnLostFocus": "false",
                "soundCategory_master": "0.0", "tutorialStep": "none"}
    (GAME / "options.txt").write_text("\n".join(f"{k}:{v}" for k, v in options.items()), encoding="utf-8")
    config = json.loads((INSTANCE / "config/skyblockru/config.json").read_text(encoding="utf-8"))
    # ⚠️ Стенд никуда не ходит: ни телеметрии, ни обновления, ни метки установки игрока.
    config |= {"enabled": True, "onlyOnHypixel": False, "telemetry": False, "autoUpdate": False,
               "telemetryNotified": True, "betaNotified": True, "installId": ""}
    if full is not None:
        config["groups"] = {"full": full}
    (GAME / "config/skyblockru/config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    for one in DUMP.glob("*.json"):
        shutil.copy2(one, GAME / "config/skyblockru/dump")


def run(mode: str, mod: Path, bench: Path, libs: list[str], full: bool | None = None,
        system_gpu: bool = False, limit: int = 240, window: tuple[int, int] = (1920, 1080)) -> Path:
    GAME = game_dir()
    prepare_game(mod, bench, full)
    result = WORK / f"result-{VERSION}.txt"
    result.unlink(missing_ok=True)
    memory = re.search(r"^MaxMemAlloc=(\d+)", (MULTIMC / "multimc.cfg").read_text(encoding="utf-8", errors="replace"),
                       re.M)
    command = [str(java_home() / "javaw.exe"), f"-Xmx{memory.group(1) if memory else 2048}m",
               f"-Dbench.mode={mode}", f"-Dbench.out={result}", f"-Dbench.data={DATA}",
               "-cp", ";".join(libs), "net.fabricmc.loader.impl.launch.knot.KnotClient",
               "--username", "Bench", "--version", VERSION, "--gameDir", str(GAME),
               "--assetsDir", str(MULTIMC / "assets"), "--assetIndex", "32", "--uuid", "0" * 31 + "1",
               "--accessToken", "0", "--versionType", "release", "--width", str(window[0]), "--height", str(window[1])]
    command[command.index("--assetIndex") + 1] = json.loads(
        (MULTIMC / "meta/net.minecraft" / f"{VERSION}.json").read_text(encoding="utf-8"))["assetIndex"]["id"]
    env = dict(os.environ) | ({} if system_gpu else NVIDIA)
    game = subprocess.Popen(command, cwd=GAME, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    start = time.time()
    while game.poll() is None:
        if time.time() - start > limit:
            game.kill()
            raise SystemExit(f"стенд не уложился в {limit} с — смотрите {GAME / 'logs/latest.log'}")
        time.sleep(1)
    if not result.exists() or "ОШИБКА" in result.read_text(encoding="utf-8"):
        raise SystemExit(f"стенд не отработал: {result.read_text(encoding='utf-8') if result.exists() else ''}"
                         f"\nлог: {GAME / 'logs/latest.log'}")
    return result


CODES = dict(zip("0123456789abcdef", (
    "black dark_blue dark_green dark_aqua dark_red dark_purple gold gray dark_gray blue green aqua red "
    "light_purple yellow white").split()))


def letters(rows: list[str]) -> collections.Counter:
    """Цвет -> сколько букв на экране; §-коды внутри куска считаем, как их рисует игра."""
    out = collections.Counter()
    for piece in "\x02".join(rows).split("\x02"):
        own, _, text = piece.partition("\x03")
        now = own = own.split("+")[0] or "white"
        for part in re.split("(§.)", text):
            if part[:1] == "§":
                now = CODES.get(part[1:].lower(), own if part[1:].lower() == "r" else now)
            else:
                out[now] += sum(map(str.isalpha, part))
    return +out


def nearness(source: list[str], got: list[str]) -> float:
    """Доля букв перевода, чей цвет есть среди цветов БУКВ оригинала (цвет числа за слово не отвечает)."""
    known, drawn = letters(source), letters(got)
    return sum(n for color, n in drawn.items() if color in known) / max(1, sum(drawn.values()))


def changed_parts(source: str, old: str, new: str):
    """Изменившиеся куски подсказки рядом со своим оригиналом: строка, а где строк стало иначе — весь абзац."""
    def blocks(text: str) -> list[list[str]]:
        out = [[]]
        for row in text.rstrip("\x04").split("\x04"):
            if re.sub("[^\x02\x03]*\x03|\x02", "", row).strip():
                out[-1].append(row)
            else:
                out.append([])
        return [x for x in out if x]

    three = [blocks(x) for x in (source, old, new)]
    if len(set(map(len, three))) > 1 and len(three[1]) == len(three[2]) == len(three[0]) + 1:
        three = [three[0], three[1][:-1], three[2][:-1]]      # последней стоит наша подпись «Shift — подробности»
    if len(set(map(len, three))) > 1:
        three = [[[row for block in x for row in block]] for x in three]
    for src, a, b in zip(*three):
        if a == b:
            continue
        if len(src) == len(a) == len(b):
            yield from (([x], [y], [z]) for x, y, z in zip(src, a, b) if y != z)
        else:
            yield src, a, b


def compare_tips(old: Path, new: Path, bench: Path, libs: list[str], modes=(False, True)) -> int:
    """Весь вывод двух сборок. Изменилось — ещё не беда: рядом сказано, ближе к оригиналу стало или дальше."""
    def show(rows: list[str]) -> str:
        return " / ".join(re.sub("\x02?([^\x02\x03]*)\x03", r"<\1>", row) for row in rows).replace("+i>", ">")[:260]

    broken = 0
    source = (DATA / "tips-all.tsv").read_text(encoding="utf-8").split("\n")
    for full in modes:
        got, mode = [], "full" if full else "обычный"
        for name, jar in (("старый", old), ("новый", new)):
            result = run("tips", jar, bench, libs, full)
            print(f"{mode:7} {name}: " + " | ".join(result.read_text(encoding="utf-8").splitlines()))
            text = Path(str(result) + ".tips").read_text(encoding="utf-8")
            (WORK / f"tips-{VERSION}-{mode}-{name}.txt").write_text(text, encoding="utf-8")
            got.append(text.rstrip("\n").split("\n"))
        assert len(source) == len(got[0]) == len(got[1]), (len(source), len(got[0]), len(got[1]))
        differ = [x for x in zip(source, *got) if x[1] != x[2]]
        broken += len(differ)
        parts: dict[tuple, list] = {}
        for x in differ:
            for src, a, b in changed_parts(*x):
                shape = tuple(re.sub(r"\d[\d,.]*", "0", "\x04".join(y)) for y in (src, a, b))
                parts.setdefault(shape, [0, src, a, b])[0] += 1
        near = {"ДАЛЬШЕ от оригинала": [], "поровну": [], "ближе к оригиналу": []}
        for n, src, a, b in parts.values():
            was, now = nearness(src, a), nearness(src, b)
            near["ДАЛЬШЕ от оригинала" if now < was - 1e-9 else "ближе к оригиналу" if now > was + 1e-9 else
                 "поровну"].append((n, src, a, b))
        print(f"   подсказок {len(source)}, вывод отличается у {len(differ)}; разных кусков {len(parts)}: "
              + ", ".join(f"{name} {len(rows)}" for name, rows in near.items()))
        for (name, rows), limit in zip(near.items(), (25, 12, 4)):
            for n, src, a, b in sorted(rows, key=lambda x: -x[0])[:limit]:
                print(f"   {name}, ×{n}\n      игра:  {show(src)}\n      было:  {show(a)}\n      стало: {show(b)}")
    print(f"СЛОМАНО: {broken}" + (" — подсказки на экране изменились" if broken else " — подсказки те же до знака"))
    return 1 if broken else 0


def show_profile() -> None:
    for what in ("hover", "cold"):
        text = subprocess.run([str(java_home() / "jfr.exe"), "print", "--events", "jdk.ExecutionSample",
                               "--stack-depth", "64", str(WORK / f"profile-{what}.jfr")],
                              capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        stacks = []
        for event in text.split("jdk.ExecutionSample {")[1:]:
            frames = re.findall(r"^\s+([\w.$]+)\.([\w$<>]+)\(", event.split("stackTrace = [")[-1], re.M)
            if any(name == "getTooltipLines" for _, name in frames):
                stacks.append([f"{c.split('.')[-1]}.{m}" for c, m in frames if c.startswith("ru.skyblockru")])
        whole = collections.Counter(name for stack in stacks for name in set(stack))
        own = collections.Counter(stack[0] for stack in stacks if stack)
        print(f"\n=== {'та же вещь кадр за кадром' if what == 'hover' else 'каждая вещь впервые'}: проб {len(stacks)}")
        print(f"   {'вместе с вложенным':44} сам метод")
        for (a, x), (b, y) in list(zip(whole.most_common(24), own.most_common(24) + [("", 0)] * 24)):
            print(f"   {100 * x / len(stacks):4.0f}%  {a:37} {100 * y / len(stacks):4.0f}%  {b}")


def main() -> int:
    parser = argparse.ArgumentParser(description="FPS с модом и без — в настоящем клиенте")
    parser.add_argument("--jar", type=Path, help="чей jar мерить (по умолчанию — последняя сборка)")
    parser.add_argument("--tips", type=Path, metavar="СТАРЫЙ.jar", help="сверить вывод всех подсказок")
    parser.add_argument("--profile", action="store_true", help="профиль подсказок")
    parser.add_argument("--system-gpu", action="store_true", help="видеокарта — какую даст Windows")
    parser.add_argument("--look", action="store_true", help="снимки экрана: всё, что мод подменяет")
    parser.add_argument("--game", default="26.2", help="версия игры: 26.2, 26.3, 26.4, 26.4.1")
    parser.add_argument("--full", choices=("on", "off"), help="режим full (по умолчанию — как у игрока)")
    args = parser.parse_args()
    global VERSION
    VERSION = args.game
    # ⚠️ «Последний» — по времени файла, а не по имени: 0.2.9 идёт после 0.2.28
    builds = sorted((ROOT / "versions" / build_of() / "build/libs").glob("skyblockru-*.jar"),
                    key=lambda p: p.stat().st_mtime)
    mod = args.jar or builds[-1]
    print(f"jar: {mod.name} ({time.strftime('%d.%m %H:%M', time.localtime(mod.stat().st_mtime))})")
    WORK.mkdir(parents=True, exist_ok=True)
    libs = libraries()
    bench = build_bench(libs)
    prepare_data()
    if args.look:
        prepare_look()
        shots = game_dir() / "screenshots"
        shutil.rmtree(shots, ignore_errors=True)
        result = run("look", mod, bench, libs, {"on": True, "off": False}.get(args.full), args.system_gpu, 180)
        print(result.read_text(encoding="utf-8"))
        ours = [x for x in (game_dir() / "logs/latest.log").read_text(encoding="utf-8", errors="replace").splitlines()
                if re.search(r"/(ERROR|FATAL)\]|Mixin.*(fail|error)|InvalidInjection|Using graphics", x, re.I)]
        print("\n".join(x[:230] for x in ours[:15]) + f"\nснимки: {shots}")
        return 0
    if args.tips:
        modes = {"on": (True,), "off": (False,)}.get(args.full, (False, True))
        return compare_tips(args.tips, mod, bench, libs, modes)
    result = run("profile" if args.profile else "fps", mod, bench, libs, system_gpu=args.system_gpu)
    print(result.read_text(encoding="utf-8"))
    if args.profile:
        show_profile()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
