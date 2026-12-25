# -*- coding: utf-8 -*-
"""
Двойники обычных правил для режима полного перевода: то же правило, но имя внутри строки спрашивается у словаря.

    python tools/gen_full_twins.py               сухой прогон: сколько двойников, каких правил больше нет
    python tools/gen_full_twins.py --write       собрать `07-full-rule-twins.json`
    python tools/gen_full_twins.py --look 40     стенд по строкам дампа (≈15 с): где режим знает имя, а двойника нет, и
                                                 какие частные правила перебил широкий двойник; --fix вписывает их в `first`

Зачем (25.12). Обычное правило «64x Ender Pearl for 128 coins» → «64x Ender Pearl за 128 монет» оставляет имя
английским нарочно: в обычном режиме названия предметов не переводим. В полном режиме имя обязано быть русским, и
словарь его знает, — но правило без `tg` словарь не спрашивает. Замер по строкам дампа: 256 таких правил, 1,6 млн
показов (вся история базара, «Прогресс до …», «Рецепт …»).

Таблица — `data/work/full_rule_twins.json`, правится руками: шаблон обычного правила → «=» (та же фраза) или своя
фраза. Своя нужна там, где русское имя стоит в именительном падеже: «Прогресс до «Порох I»», «Разговор: Бармен».
Правила, где захват — ник игрока или набранный им текст, лежат в `skip` с причиной: ник по словарю не переводят.

Словарь стоит между обычными правилами (priority ≤ 30) и ручными правилами режима (`05-full-rules`, 36). Поэтому
широкий двойник («^(.+) Rewards:$») перебил бы частное обычное правило («Level VI Rewards:»): такие частные правила
лежат в `first` и едут в словарь как есть. Порядок внутри словаря — порядок самого движка: сперва больший priority.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from gen_full_rows import latin, visible  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
TABLE = ROOT / "data" / "work" / "full_rule_twins.json"
NAME = "07-full-rule-twins.json"
OUT = PACKS / "ru_ru" / NAME
PRIORITY = 35
SEC = re.compile("§.")
GROUPS = re.compile(r"\$(\d)")

JAVA = r'''
import ru.skyblockru.core.*;
import ru.skyblockru.config.RuConfig;
import net.minecraft.locale.Language;
import net.minecraft.network.chat.FormattedText;
import net.minecraft.util.FormattedCharSequence;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;

/** Какое правило сработало на строке в обычном и в полном режиме, и что дал бы словарь внутри захватов: resources lines lang out */
public class TwinRun {
    static Method pattern, replacement, allows, maybe, expand;

    public static void main(String[] args) throws Exception {
        Map<String, String> words = new HashMap<>();
        for (String row : Files.readAllLines(Path.of(args[2]), StandardCharsets.UTF_8)) {
            int tab = row.indexOf('\t');
            if (tab > 0) {
                words.put(row.substring(0, tab), row.substring(tab + 1));
            }
        }
        Language was = Language.getInstance();
        Language.inject(new Language() {
            public String getOrDefault(String key, String other) {
                String got = words.get(key);
                return got != null ? got : was.getOrDefault(key, other);
            }
            public boolean has(String key) { return words.containsKey(key) || was.has(key); }
            public boolean isDefaultRightToLeft() { return false; }
            public FormattedCharSequence getVisualOrder(FormattedText text) { return was.getVisualOrder(text); }
        });
        RuConfig.get().language = "ru_ru";
        RuConfig.get().onlyOnHypixel = false;
        RuConfig.get().onlySkyBlock = false;
        List<String> lines = Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8);
        expand = open(Translator.class.getDeclaredMethod("expandGroups", String.class, Matcher.class, String.class));
        List<?> ordinary = rules(args[0], false);
        String[] first = new String[lines.size()];
        for (int i = 0; i < first.length; i++) {
            Object rule = winner(ordinary, lines.get(i));
            first[i] = rule == null ? "" : ((Pattern) pattern.invoke(rule)).pattern();
        }
        List<?> full = rules(args[0], true);
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < first.length; i++) {
            String text = lines.get(i);
            Translator.Match now = Translator.lookup(text, "item_lore", null);
            Object rule = now == null ? null : winner(full, text);
            if (rule == null) {
                continue;
            }
            Matcher matcher = ((Pattern) pattern.invoke(rule)).matcher(text);
            matcher.matches();
            out.append(text).append('\t').append(((Pattern) pattern.invoke(rule)).pattern()).append('\t').append(now.text()).append('\t')
               .append((String) expand.invoke(null, (String) replacement.invoke(rule), matcher, "item_lore")).append('\t')
               .append(first[i]).append('\t').append(now.kind()).append('\n');
        }
        Files.writeString(Path.of(args[3]), out.toString(), StandardCharsets.UTF_8);
    }

    static List<?> rules(String resources, boolean full) throws Exception {
        RuConfig.get().groups.put(Translator.FULL_GROUP, full);
        Translator.reload(Path.of(resources));
        Field field = Translator.class.getDeclaredField("REGEX");
        field.setAccessible(true);
        List<?> rules = (List<?>) field.get(null);
        Class<?> kind = rules.get(0).getClass();
        pattern = open(kind.getDeclaredMethod("pattern"));
        replacement = open(kind.getDeclaredMethod("replacement"));
        allows = open(kind.getDeclaredMethod("allows", String.class));
        maybe = open(kind.getDeclaredMethod("maybe", String.class));
        return rules;
    }

    static Object winner(List<?> rules, String text) throws Exception {
        for (Object rule : rules) {
            if ((boolean) allows.invoke(rule, "item_lore") && (boolean) maybe.invoke(rule, text)
                    && ((Pattern) pattern.invoke(rule)).matcher(text).matches()) {
                return rule;
            }
        }
        return null;
    }

    static Method open(Method method) {
        method.setAccessible(true);
        return method;
    }
}
'''


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def ordinary_rules() -> dict[str, dict]:
    """Правила обычных словарей в порядке движка (больший priority раньше, внутри — порядок файлов и записей)."""
    packs = []
    for name in load(PACKS / "index.json")["languages"]["ru_ru"]:
        path = PACKS / "ru_ru" / name
        pack = load(path) if path.exists() else {}
        if not pack.get("group") and pack.get("default") is not False:
            packs.append(pack)
    found: dict[str, dict] = {}
    for pack in sorted(packs, key=lambda one: -one.get("priority", 100)):
        for rule in pack.get("regex") or []:
            if rule.get("p"):
                found.setdefault(rule["p"], rule)
    return found


def build(table: dict) -> tuple[list[dict], list[str], list[str]]:
    """Правила словаря; шаблоны, которых в обычных словарях больше нет; фразы, потерявшие захват."""
    twins, first = table.get("twins") or {}, set(table.get("first") or [])
    rules = ordinary_rules()
    made, lost = [], []
    for pattern, rule in rules.items():
        if pattern in twins:
            text = rule["r"] if twins[pattern] == "=" else twins[pattern]
            if set(GROUPS.findall(rule["r"])) != set(GROUPS.findall(text)):
                lost.append(f"{pattern}  →  {text}")
                continue
            made.append({"p": pattern, "r": text, "tg": True})
        elif pattern in first:
            made.append({key: rule[key] for key in ("p", "r", "tg") if key in rule})
    return made, [one for one in [*twins, *sorted(first)] if one not in rules], lost


def look(limit: int, table: dict, fix: bool, extra: str) -> int:
    """Стенд: где имя осталось английским, хотя словарь его знает, и какие частные правила перебил двойник."""
    import check_contract
    import engine_ab as ab
    import gen_paragraph_rows as rows
    import status

    counts: dict[str, int] = defaultdict(int)
    for source in check_contract.SOURCES:
        path = Path(source)
        if not path.exists() or path.stat().st_size > 200_000_000:
            continue                       # сборку от игроков (741 МБ) не берём: живого дампа и базы хватает
        for block in load(path).get("tooltips") or []:
            for line in block.get("lines") or []:
                text = SEC.sub("", rows.fill_marks(str(line))[0]).strip()
                if text and "\t" not in text:
                    counts[text] += int(block.get("count") or 1)
    if extra:                              # свой список строк: «показы<TAB>строка с {n}»
        for row in Path(extra).read_text(encoding="utf-8").split("\n"):
            count, _tab, line = row.partition("\t")
            if line:
                counts[SEC.sub("", rows.fill_marks(line)[0]).strip()] = int(count)
    classes = ab.classpath()
    if classes is None:
        print("нет классов игры — сперва сборка (python tools/build_all.py)")
        return 1
    with tempfile.TemporaryDirectory(prefix="twins_") as tmp:
        work = Path(tmp)
        (work / "TwinRun.java").write_text(JAVA, encoding="utf-8")
        (work / "lines.txt").write_text("\n".join(sorted(counts)), encoding="utf-8")
        (work / "lang.tsv").write_text("\n".join(
            f"{key}\t" + value.replace("\t", " ").replace("\n", " ") for key, value in status.vanilla_lang().items()),
            encoding="utf-8")
        path = (";" if sys.platform == "win32" else ":").join([str(work), str(ab.CLASSES), str(ab.RESOURCES), *classes])
        for command in ([ab.tool("javac"), "-encoding", "UTF-8", "-cp", path, "-d", str(work), str(work / "TwinRun.java")],
                        [ab.tool("java"), "-Dfile.encoding=UTF-8", "-cp", path, "TwinRun", str(ab.RESOURCES),
                         str(work / "lines.txt"), str(work / "lang.tsv"), str(work / "out.tsv")]):
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if done.returncode:
                print("стенд упал:\n" + done.stderr[-3000:])
                return 1
        answers = [row.split("\t") for row in (work / "out.tsv").read_text(encoding="utf-8").split("\n")]
    answers = [row for row in answers if len(row) == 6]
    known = set(table.get("twins") or {}) | set(table.get("skip") or {})
    hidden: dict[str, list] = defaultdict(list)
    beaten: dict[str, list] = defaultdict(list)
    for text, pattern, now, better, before, kind in answers:
        if pattern not in known and latin(now) and len(latin(better)) < len(latin(now)):
            hidden[pattern].append((counts[text], now, better))
        if pattern in (table.get("twins") or {}) and before != pattern and kind == "regex":
            beaten[before].append((counts[text], text, now))
    for title, found in (("правил, прячущих известное имя", hidden), ("частных правил перебито двойником", beaten)):
        order = sorted(found.items(), key=lambda item: -sum(case[0] for case in item[1]))
        print(f"{title}: {len(order)}, показов {sum(case[0] for _p, cases in order for case in cases)}")
        for pattern, cases in order[:limit]:
            count, one, other = max(cases)
            print(f"  {sum(case[0] for case in cases)}  {visible(pattern)[:110]}")
            print(f"       {visible(SEC.sub('', one))[:90]}  →  {visible(SEC.sub('', other))[:90]}")
    if fix and beaten:
        rules = ordinary_rules()
        table["first"] = sorted(set(table.get("first") or []) | {one for one in beaten if one in rules})
        TABLE.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"вписано в first: {len(table['first'])}; не из раздела правил: {[one[:60] for one in beaten if one not in rules]}")
        print("теперь собрать: --write")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Двойники обычных правил для режима полного перевода")
    parser.add_argument("--write", action="store_true", help=f"собрать {NAME}")
    parser.add_argument("--look", type=int, default=0, metavar="N", help="стенд по строкам дампа: первые N правил каждого вида")
    parser.add_argument("--lines", default="", metavar="ФАЙЛ", help="вместе с --look: ещё строки, «показы<TAB>строка»")
    parser.add_argument("--fix", action="store_true", help="вместе с --look: вписать перебитые частные правила в таблицу")
    args = parser.parse_args()

    table = load(TABLE)
    if args.look:
        return look(args.look, table, args.fix, args.lines)
    made, orphans, lost = build(table)
    print(f"правил: {len(made)}, из них двойников {sum(one['p'] in table['twins'] for one in made)}; "
          f"пропущено с причиной: {len(table.get('skip') or {})}")
    for pattern in orphans:
        print("  ⚠️ обычного правила больше нет:", visible(pattern))
    for row in lost:
        print("  ⚠️ захваты фразы не те, что у правила:", visible(row))
    if lost:
        print("НЕ ПИШУ: сперва исправить фразы")
        return 1
    if not args.write:
        print("сухой прогон. Записать: --write")
        return 0
    pack = {
        "id": "full_rule_twins",
        "priority": PRIORITY,
        "default": False,
        "group": "full",
        "about": "Имена предметов, мобов и мест внутри служебных строк: история базара, рецепты, прогресс коллекций.",
        "_comment": "СГЕНЕРИРОВАНО tools/gen_full_twins.py из data/work/full_rule_twins.json — править таблицу. "
                    "Режим полного перевода: словарь остаётся на этой машине.",
        "regex": made,
    }
    OUT.write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
    index = load(PACKS / "index.json")
    files = index["languages"]["ru_ru"]
    if NAME not in files:
        files.append(NAME)
        files.sort()
        (PACKS / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        print("имя вписано в index.json")
    print(f"записано: {NAME}, правил {len(made)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
