# -*- coding: utf-8 -*-
"""
Кэш перебора правил НЕ СМЕЕТ менять перевод — проверка настоящей Java.

    python tools/check_rule_cache.py

⚠️ ЗАЧЕМ. `Translator.lookup` запоминает, что дал перебор для строки ТАКОГО
ВИДА (числа обобщены), и на строке с другим числом подставляет запомненное
вместо повторного перебора. Выигрыш большой (перебор — 213 мкс на строку),
а цена ошибки высокая и ТИХАЯ: перевод не пропадает, а становится НЕ ТЕМ —
чужое число, потерянная дырка, съеденный хвост. На экране это выглядит
работающим модом.

⚠️ ЧТО ПРОВЕРЯЕТСЯ. Для каждой живой строки берутся НЕСКОЛЬКО значений числа,
и ответ с кэшем сверяется с ответом БЕЗ кэша (`Translator.clearRuleCache`
перед каждым вызовом). Расхождение хоть на знак — поломка.

⚠️ С 24.12 запоминаются и строки БЕЗ ЧИСЕЛ, и сторож спрашивает три вещи, на которых
такая память может соврать:
  1. та же строка из ДРУГОГО источника (словари с `only` отвечают по-разному);
  2. КУСОК строки сразу после неё самой: правило переводит захваченный кусок
     отдельным вопросом, на уровень глубже, и ответ там бывает короче;
  3. сами строки без чисел — раньше в выборку шли только строки с «{n}».

⚠️ ПРОВЕРЕН НА УМЕНИЕ НАХОДИТЬ: без подсадки «молчит» и «ослеп» неотличимы.
    python tools/check_rule_cache.py --probe
ломает ключ кэша нарочно (`PLANTS`: забыт источник, забыта глубина) в копии
исходника и ждёт расхождений на каждой подсадке. Прежний сторож обе пропускал.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# ⚠️ Консоль Windows — cp1251, и «⚠️» роняет скрипт на печати.
# У СТОРОЖА это хуже вдвое: он молчит, пока всё хорошо, и падает
# ровно тогда, когда нашёл беду.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
CLASSES = ROOT / "versions" / "26.2" / "build" / "classes" / "java" / "main"
RESOURCES = ROOT / "src" / "main" / "resources"
DUMP = Path("C:/MultiMC/instances/26.2/.minecraft/config/skyblockru/dump/collected.json")

SOURCE = ROOT / "src" / "main" / "java" / "ru" / "skyblockru" / "core" / "Translator.java"

# Что сломать в копии исходника, чтобы проверить самого сторожа: (название, было, стало)
PLANTS = [
    ("ключ без источника",
     "return place + origin + SEP + (shape == null ? source : shape);",
     "return place + SEP + (shape == null ? source : shape);"),
    ("ключ без глубины",
     'String place = GROUP_DEPTH.get()[0] > 0 ? "" + SEP : "";',
     'String place = "";'),
]

# ⚠️ ГЛУБИНУ на живых строках не проверить: пары «правило переводит кусок, кусок сам
# попадает под правило, а внутри него слово из словаря» в дампе нет. Поэтому у сторожа
# свой словарик. На верхнем уровне кусок переводится до конца («ВНУТРИ лист»), внутри
# чужой строки — на уровень меньше («ВНУТРИ PROBELEAF one»), и оба ответа верны.
PROBE_PACK = {
    "id": "rule_cache_probe", "priority": 1,
    "exact": {"PROBELEAF one": "лист", "PROBELEAF two": "лист"},
    "regex": [{"p": "^PROBEOUTER (.+)$", "r": "СНАРУЖИ $1", "tg": True},
              {"p": "^PROBEINNER (.+)$", "r": "ВНУТРИ $1", "tg": True}],
}
PROBE_LINES = [("item_lore", "PROBEOUTER PROBEINNER PROBELEAF one"),
               ("item_lore", "PROBEINNER PROBELEAF one"),
               ("item_lore", "PROBEINNER PROBELEAF two"),
               ("item_lore", "PROBEOUTER PROBEINNER PROBELEAF two")]

# Другой источник для той же строки — по кругу
ORIGINS = ["item_lore", "tab", "scoreboard", "name_tag", "screen", "item_name"]
PIECES = 5          # сколько кусков спрашиваем после строки

# ⚠️ Числа берём РАЗНОЙ длины и с разделителем тысяч: подстановка обязана
# пережить и «1», и «1,234,567» — именно на длине ломается резка по позициям.
VALUES = ["1", "7", "42", "999", "1,234", "12,345,678", "0"]

JAVA_SRC = r'''
import ru.skyblockru.core.Translator;
import ru.skyblockru.config.RuConfig;
import java.nio.file.*;
import java.util.*;

public class RuleCacheRun {
    public static void main(String[] args) throws Exception {
        List<String> rows = Files.readAllLines(Path.of(args[0]));
        RuConfig.get().language = "ru_ru";
        RuConfig.get().onlyOnHypixel = false;
        RuConfig.get().onlySkyBlock = false;
        Translator.reload(Path.of(args[1]));

        List<String> origins = new ArrayList<>();
        List<String> lines = new ArrayList<>();
        for (String row : rows) {
            int tab = row.indexOf('\t');
            origins.add(row.substring(0, tab));
            lines.add(row.substring(tab + 1));
        }

        // ЭТАЛОН: честный перебор. Кэш чистится ПЕРЕД КАЖДОЙ строкой,
        // поэтому ответ не может прийти из него.
        String[] want = new String[lines.size()];
        for (int i = 0; i < lines.size(); i++) {
            Translator.clearRuleCache();
            Translator.Match m = Translator.lookup(lines.get(i), origins.get(i), null);
            want[i] = m == null ? "\u0000none" : m.text();
        }

        // С КЭШЕМ: чистим ОДИН раз и дальше идём подряд — так кэш живёт
        // по-настоящему, накапливая виды строк, как это происходит в игре.
        Translator.clearRuleCache();
        StringBuilder out = new StringBuilder();
        int bad = 0;
        for (int i = 0; i < lines.size(); i++) {
            Translator.Match m = Translator.lookup(lines.get(i), origins.get(i), null);
            String got = m == null ? "\u0000none" : m.text();
            if (!want[i].equals(got)) {
                bad++;
                if (bad <= 40) {
                    out.append("MISMATCH\t").append(origins.get(i)).append('\t')
                       .append(lines.get(i)).append('\t').append(want[i])
                       .append('\t').append(got).append('\n');
                }
            }
        }
        out.append("BAD\t").append(bad).append('\n');
        out.append("CACHE\t").append(Translator.ruleCacheSize()).append('\n');
        Files.writeString(Path.of(args[args.length - 1]), out.toString());
    }
}
'''


def classpath() -> list[str] | None:
    import check_click_events as helper
    cp = helper.classpath()
    if cp is None:
        return None
    # ⚠️ NETTY НУЖЕН, и это не прихоть: `Translator.match` разворачивает
    # «@ключ» через `Component.translatable`, а тот тянет сериализацию чата.
    # Без него проверка падает на ПЕРВОЙ же записи с ванильным именем —
    # то есть молчит ровно там, где данных больше всего.
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "io.netty"
    for jar in sorted(root.rglob("*.jar")):
        if "sources" in jar.name or "javadoc" in jar.name:
            continue
        cp.append(str(jar))
    return cp


def sample() -> list[tuple[str, str]]:
    """Живые строки из дампа — по всем источникам, где кэш работает."""
    if not DUMP.exists():
        return []
    data = json.loads(DUMP.read_text(encoding="utf-8"))
    rows: list[tuple[str, str]] = []
    for origin, lines in data.get("sources", {}).items():
        if origin == "chat":           # чат из кэша исключён нарочно
            continue
        for line in lines:
            if not isinstance(line, str) or "\t" in line or "\n" in line:
                continue
            # ⚠️ В ДАМПЕ ЧИСЛА УЖЕ ОБОБЩЕНЫ в «{n}» — цифр там почти нет.
            # В дырку подставляем живые значения (`variants`): именно такие
            # строки и приходят от сервера каждый кадр.
            rows.append((origin, line))
    return rows


def pieces(line: str) -> list[str]:
    """Хвосты и начала строки по пробелам — то, что правило могло захватить куском."""
    at = [i for i, c in enumerate(line) if c == " "][:PIECES]
    return [p for i in at for p in (line[i + 1:].strip(), line[:i].strip(" :")) if len(p) > 2]


def variants(rows: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Строка с несколькими числами, она же из другого источника и её куски — подряд."""
    out: list[tuple[str, str]] = []
    for at, (origin, line) in enumerate(rows):
        for value in (VALUES if "{n}" in line else VALUES[:1]):
            out.append((origin, line.replace("{n}", value)))
        shown = line.replace("{n}", VALUES[1])
        other = ORIGINS[at % len(ORIGINS)]
        out.append((other if other != origin else ORIGINS[(at + 1) % len(ORIGINS)], shown))
        out.extend((origin, piece) for piece in pieces(shown))
    return out


def plant(old: str, new: str, into: Path, cp: list[str]) -> None:
    """Скомпилировать копию Translator с нарочной поломкой."""
    text = SOURCE.read_bytes().decode("utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"подсадка не легла: в исходнике {text.count(old)} мест «{old}»")
    into.mkdir()
    (into / SOURCE.name).write_bytes(text.replace(old, new).encode("utf-8"))
    rc = subprocess.run(["javac", "-nowarn", "-encoding", "UTF-8", "-cp",
                         (";" if sys.platform == "win32" else ":").join([str(CLASSES), *cp]),
                         "-d", str(into), str(into / SOURCE.name)],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if rc.returncode:
        raise SystemExit("подсадка не собралась: " + rc.stderr[-800:])


def main() -> int:
    if "--probe" in sys.argv:
        missed = 0
        for name, old, new in PLANTS:
            print(f"=== подсадка: {name}")
            missed += check((old, new)) == 0
        print(f"\nподсадок {len(PLANTS)}, пропущено {missed}")
        return 1 if missed else 0
    return check(None)


def check(planted: tuple[str, str] | None) -> int:
    cp = classpath()
    if cp is None:
        print("нет классов игры — сперва сборка")
        return 0
    rows = variants(sample())
    if not rows:
        print("дампа нет — проверять нечего")
        return 0
    rows += PROBE_LINES
    print(f"строк для сверки: {len(rows)}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "RuleCacheRun.java").write_text(JAVA_SRC, encoding="utf-8")
        data = tmp / "lines.txt"
        data.write_text("\n".join(f"{o}\t{l}" for o, l in rows), encoding="utf-8")
        result = tmp / "out.txt"
        full = [str(CLASSES), str(RESOURCES), *cp]
        sep = ";" if sys.platform == "win32" else ":"
        if planted:
            plant(*planted, tmp / "planted", cp)
            full.insert(0, str(tmp / "planted"))
        rc = subprocess.run(
            ["javac", "-encoding", "UTF-8", "-cp", sep.join(full),
             "-d", str(tmp), str(tmp / "RuleCacheRun.java")],
            capture_output=True, text=True)
        if rc.returncode != 0:
            print(rc.stderr[-2000:])
            return 1
        packs = tmp / "packs"
        packs.mkdir()
        (packs / "probe.json").write_text(json.dumps(PROBE_PACK, ensure_ascii=False), encoding="utf-8")
        args = ["java", "-Dstdout.encoding=UTF-8", "-cp", sep.join([str(tmp), *full]),
                "RuleCacheRun", str(data), str(packs)]
        args.append(str(result))
        rc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
        if rc.returncode != 0:
            print(rc.stdout[-2000:], rc.stderr[-2000:])
            return 1
        report = result.read_text(encoding="utf-8").splitlines()

    shown = [r for r in report if r.startswith("MISMATCH")]
    total = next((int(r.split("	")[1]) for r in report if r.startswith("BAD")), 0)
    bad = shown
    size = next((r.split("\t")[1] for r in report if r.startswith("CACHE")), "?")
    print(f"видов строк в кэше: {size}")
    if bad:
        print(f"\n⚠️ КЭШ МЕНЯЕТ ПЕРЕВОД: {total} (показаны первые {len(bad)})")
        for row in bad[:15]:
            _, origin, line, want, got = row.split("\t")
            print(f"  [{origin}] {line}")
            print(f"      без кэша: {want}")
            print(f"      с кэшем:  {got}")
        return 1
    print("расхождений 0 — кэш перевод не меняет")
    return 0


if __name__ == "__main__":
    sys.exit(main())
