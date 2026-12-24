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
    python tools/bench_game.py --tips СТАРЫЙ.jar
                                               вывод ВСЕХ подсказок дампа, с цветами: старая
                                               сборка против нынешней, оба режима (≈3 мин)
    python tools/bench_game.py --profile       какой наш метод ест время подсказки

⚠️ Пока идёт замер, ничего тяжёлого не запускать: числа поплывут.
⚠️ Смотреть на РАЗНИЦУ «ВКЛ/ВЫКЛ» внутри одного запуска. Сам FPS между запусками гуляет:
   нагрев, фоновые программы, чем занят ноутбук.
⚠️ Правил `TextHooks`, `TooltipMemo`, `Paragraphs`, `Translator` — прогнать `--tips` со
   старым jar: `engine_ab.py` сверяет поиск перевода, а здесь — то, что видно на экране.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
MULTIMC = Path("C:/MultiMC")
VERSION = "26.2"
INSTANCE = MULTIMC / "instances" / VERSION / ".minecraft"
DUMP = INSTANCE / "config" / "skyblockru" / "dump"
SOURCE = ROOT / "tools" / "bench_game"
CLASSES = ROOT / "versions" / VERSION / "build" / "classes" / "java" / "main"
WORK = ROOT / "data" / "work" / "_bench"
DATA = WORK / "data"
GAME = WORK / "game"
# ⚠️ Так драйвер NVIDIA отдаёт процессу дискретную видеокарту. Проверено здесь же, по строке
# «Using graphics device» в логе; документации у переменной нет, поэтому печатаем, что вышло.
NVIDIA = {"SHIM_MCCOMPAT": "0x800000001"}
TIP_LIMIT = 1600         # подсказок в смешанной выборке
BIG = 30                 # с какого числа строк подсказка «большая»


def java_home() -> Path:
    """Java, которой MultiMC запускает игру: замер другой мерил бы другую игру."""
    text = (MULTIMC / "multimc.cfg").read_text(encoding="utf-8", errors="replace")
    return Path(re.search(r"^JavaPath=(.+)$", text, re.M).group(1).strip()).parent


def libraries() -> list[str]:
    """Тот же набор, что собирает MultiMC, — из его же описаний версий."""
    pack = json.loads((MULTIMC / "instances" / VERSION / "mmc-pack.json").read_text(encoding="utf-8"))
    out = []
    for part in reversed(pack["components"]):
        meta = json.loads((MULTIMC / "meta" / part["uid"] / f"{part['version']}.json").read_text(encoding="utf-8"))
        for lib in meta.get("libraries", []):
            group, name, version, *kind = lib["name"].split(":")
            if kind and kind[0].startswith("natives") and kind[0] != "natives-windows":
                continue
            rules = lib.get("rules", [])
            if rules and not any(r["action"] == "allow" and r.get("os", {}).get("name") in (None, "windows")
                                 for r in rules):
                continue
            tail = f"-{kind[0]}" if kind else ""
            path = MULTIMC / "libraries" / Path(*group.split(".")) / name / version / f"{name}-{version}{tail}.jar"
            if not path.exists():
                raise SystemExit(f"нет библиотеки {path} — запустите инстанс {VERSION} один раз из MultiMC")
            out.append(str(path))
    out.append(str(MULTIMC / "libraries/com/mojang/minecraft" / VERSION / f"minecraft-{VERSION}-client.jar"))
    return out


def fabric_api() -> Path:
    return next((INSTANCE / "mods").glob("fabric-api-*.jar"))


def build_bench(libs: list[str]) -> Path:
    inner = WORK / "fabric-api"
    if not inner.exists():
        with zipfile.ZipFile(fabric_api()) as jar:
            jar.extractall(inner, [n for n in jar.namelist() if n.startswith("META-INF/jars/")])
    out = WORK / "classes"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    path = libs + [str(CLASSES)] + [str(p) for p in inner.rglob("*.jar")]
    done = subprocess.run([str(java_home() / "javac.exe"), "-nowarn", "-proc:none", "-encoding", "UTF-8",
                           "-cp", ";".join(path), "-d", str(out), *map(str, SOURCE.rglob("*.java"))],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise SystemExit("стенд не собрался:\n" + done.stderr[-2500:])
    jar = WORK / "skyrubench.jar"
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


def prepare_game(mod: Path, bench: Path, full: bool | None) -> None:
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
        system_gpu: bool = False, limit: int = 240) -> Path:
    prepare_game(mod, bench, full)
    result = WORK / "result.txt"
    result.unlink(missing_ok=True)
    memory = re.search(r"^MaxMemAlloc=(\d+)", (MULTIMC / "multimc.cfg").read_text(encoding="utf-8", errors="replace"),
                       re.M)
    command = [str(java_home() / "javaw.exe"), f"-Xmx{memory.group(1) if memory else 2048}m",
               f"-Dbench.mode={mode}", f"-Dbench.out={result}", f"-Dbench.data={DATA}",
               "-cp", ";".join(libs), "net.fabricmc.loader.impl.launch.knot.KnotClient",
               "--username", "Bench", "--version", VERSION, "--gameDir", str(GAME),
               "--assetsDir", str(MULTIMC / "assets"), "--assetIndex", "32", "--uuid", "0" * 31 + "1",
               "--accessToken", "0", "--versionType", "release", "--width", "1920", "--height", "1080"]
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


def compare_tips(old: Path, new: Path, bench: Path, libs: list[str]) -> int:
    broken = 0
    for full in (False, True):
        got = []
        for name, jar in (("старый", old), ("новый", new)):
            result = run("tips", jar, bench, libs, full)
            print(f"{'full   ' if full else 'обычный'} {name}: " +
                  " | ".join(result.read_text(encoding="utf-8").splitlines()))
            got.append(Path(str(result) + ".tips").read_text(encoding="utf-8").rstrip("\n").split("\n"))
        differ = [(a, b) for a, b in zip(*got) if a != b]
        broken += len(differ) + abs(len(got[0]) - len(got[1]))
        print(f"   подсказок {len(got[0])}, вывод отличается у {len(differ)}")
        for a, b in differ[:5]:
            print(f"      было:  {a[:300]}\n      стало: {b[:300]}")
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
    args = parser.parse_args()
    # ⚠️ «Последний» — по времени файла, а не по имени: 0.2.9 идёт после 0.2.28
    builds = sorted((ROOT / "versions" / VERSION / "build/libs").glob("skyblockru-*.jar"), key=lambda p: p.stat().st_mtime)
    mod = args.jar or builds[-1]
    print(f"jar: {mod.name} ({time.strftime('%d.%m %H:%M', time.localtime(mod.stat().st_mtime))})")
    WORK.mkdir(parents=True, exist_ok=True)
    libs = libraries()
    bench = build_bench(libs)
    prepare_data()
    if args.tips:
        return compare_tips(args.tips, mod, bench, libs)
    result = run("profile" if args.profile else "fps", mod, bench, libs, system_gpu=args.system_gpu)
    print(result.read_text(encoding="utf-8"))
    if args.profile:
        show_profile()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
