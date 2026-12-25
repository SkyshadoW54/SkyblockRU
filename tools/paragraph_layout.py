# -*- coding: utf-8 -*-
"""
РАСКЛАДКА ПЕРЕВОДА АБЗАЦА — что мод покажет на месте абзаца. Настоящей Java, без игры.

    python tools/paragraph_layout.py                    все переведённые абзацы корпуса
    python tools/paragraph_layout.py --since КОПИЯ.json только переводы, которых не было в копии корпуса
    python tools/paragraph_layout.py --only СПИСОК.json  только эти ключи (json-список текстов)
    python tools/paragraph_layout.py --show 20          больше примеров
    python tools/paragraph_layout.py --out ФАЙЛ.json    все случаи с вердиктом
    python tools/paragraph_layout.py --selftest         подсадка беды и обратный край

ЗАЧЕМ (19.12). Мод перекладывает перевод абзаца ЗАНОВО по ширине самой длинной исходной строки
(`Paragraphs.width` -> `wrap`): для связного текста это верно, а где Hypixel переносил строку
НАМЕРЕННО (подпись и значения, имена столбиком, строка редкости под описанием), склейка
перемешивает строки. 15.12 так вышло «Cost / Green Candy x16» -> «Стоит Green / Candy / x16»,
597 купленных абзацев пришлось снять. Проверки перевода (`check_translation`, дырки, имена)
этого не видят: текст верный, беда в раскладке.

Как меряет. Каждый абзац корпуса со своим переводом идёт через `Paragraphs.applyWith` (тот же
путь, что в игре: вердикт о склейке, таблица, список, заголовок, приписка, перенос). Перевод
подкладывается пробным словарём (priority 0) — поэтому раскладку видно ДО сборки `96`.

Вердикты:
  ок          связный текст, либо ряды оригинала уцелели (заголовок отрезан, список порезан)
  не склеено  мод сам отказался клеить (таблица, перечисление) — перевод абзаца на экран
              не попадёт, строки пойдут построчно; раскладка цела, но покупка впустую
  заголовок   слился только заголовок, и только когда он одного цвета с телом: отрезает его
              мод по ЦВЕТУ (`ParagraphColors.headerCut`), а цветов у стенда нет. С цветным
              заголовком раскладка цела — бедой не считаем, но число показываем
  сломано     в оригинале есть РЯД БЕЗ ТОЧКИ (подпись, значение, имя — строка кончилась раньше
              ширины и не концом предложения), а в выводе мода жёстких переносов меньше, чем
              таких рядов: ряд слит со следующим («Feast Flask x7 Carnival Ticket x7»)

Как считает. Жёсткий перенос — строка кончилась, хотя первое слово следующей помещалось.
В ОРИГИНАЛЕ это оценка: ширину знаем в знаках, а Hypixel меряет пикселями (жирный шире),
и дырка «{n}» скрывает число неизвестной длины — поэтому запас `SLACK` и по два знака на
дырку. В ВЫВОДЕ это точно: стенд меряет ширину той же меркой, что и переносит, и жадный
перенос сам короткой строки не оставит — значит каждый жёсткий перенос вывода мод сделал
намеренно (заголовок, пункт списка, приписка). Конец предложения («.», «!», «?») рядом без
точки не считается: два предложения, слитые в абзац, — это и есть работа абзацного пути.

⚠️ Чего стенд НЕ знает: настоящих цветов. Телеметрия шлёт только текст. Поэтому проходов два:
все строки серые (худший случай) и первая строка золотая (заголовок цветной, как у Hypixel
обычно). Приписку в конце мод тоже отделяет по цвету — её стенд не видит, и последний ряд
«сломанного» абзаца в игре может уцелеть. Ширина — 6 пикселей на знак, как у
`check_paragraph_path`.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
CLASSES = ROOT / "versions" / "26.2" / "build" / "classes" / "java" / "main"
RESOURCES = ROOT / "src" / "main" / "resources"
CORPUS = ROOT / "data" / "work" / "paragraphs.json"

SEP = "\u0001"      # между строками одного абзаца
PX = 6              # пикселей на знак — та же мерка, что у check_paragraph_path
SLACK = 4           # запас в знаках: шрифт не моноширинный, жирный шире (замер 19.12: при 2 ловился обычный перенос перед жирным словом)

# Ширину переноса мод берёт по ВСЕЙ подсказке (`Paragraphs.widthWith`), а случай стенда — один абзац: у пары
# коротких строк («Furniture / Halloween Cosmetic», 18 знаков) перенос сам ставил «Мебель» отдельно, и склейка,
# видная в игре, числилась целой. Поэтому под абзацем стоит ещё строка обычной ширины подсказки:
# медиана самой длинной строки по 7 558 предметам NEU — 35 знаков (25% — 31, 75% — 37; замер 25.12).
ROOM = 35

JAVA_SRC = r'''
import ru.skyblockru.core.*;
import ru.skyblockru.config.RuConfig;
import net.minecraft.ChatFormatting;
import net.minecraft.locale.Language;
import net.minecraft.network.chat.*;
import net.minecraft.util.FormattedCharSequence;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class LayoutRun {
    public static void main(String[] args) throws Exception {
        RuConfig.get().language = "ru_ru";
        RuConfig.get().onlyOnHypixel = false;
        RuConfig.get().onlySkyBlock = false;
        // «как было»: записи по рядам выключены конфигом (поле появилось в 0.2.42 — у старых классов его нет)
        if (args[3].equals("norows")) {
            RuConfig.class.getField("paragraphRows").setBoolean(RuConfig.get(), false);
        }
        // режим полного перевода: словари с "group": "full" грузятся только при включённой группе
        if (args.length > 5 && args[5].equals("full")) {
            RuConfig.get().groups.put(Translator.FULL_GROUP, true);
        }
        // язык клиента: без него «@enchantment…» не раскрывается, и заголовок «Эффективность I» стенд
        // видел слитым с описанием — у игрока с русским клиентом он стоит своей строкой
        Map<String, String> words = new HashMap<>();
        for (String row : Files.readAllLines(Path.of(args[4]), StandardCharsets.UTF_8)) {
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
        Translator.reload(Path.of(args[0]));
        String sep = String.valueOf((char) 1);
        StringBuilder out = new StringBuilder();
        for (String row : Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8)) {
            String[] cut = row.split("\t", -1);
            if (cut.length < 3) {
                continue;
            }
            for (int pass = 0; pass < 2; pass++) {
                List<Component> lines = new ArrayList<>();
                String[] source = cut[2].split(sep, -1);
                // второй проход случая, чей цвет известен, — настоящими цветами (заголовок бывает и одного
                // цвета с описанием: «Furniture / Halloween Cosmetic» серые обе, и мод их не разрежет)
                String[] painted = pass == 1 && cut.length > 3 && !cut[3].isEmpty() ? cut[3].split(sep, -1) : null;
                for (int i = 0; i < source.length; i++) {
                    if (painted != null) {
                        lines.add(LegacyText.parse(painted[i], Style.EMPTY));
                        continue;
                    }
                    // второй проход: первая строка золотая — заголовок, выделенный цветом
                    ChatFormatting color = pass == 1 && i == 0 ? ChatFormatting.GOLD : ChatFormatting.GRAY;
                    lines.add(Component.literal(source[i]).withStyle(color));
                }
                lines.add(Component.literal(""));
                lines.add(Component.literal("x".repeat(ROOM_)));
                String shown;
                try {
                    Paragraphs.applyWith(lines, "item_lore", cut[1].isEmpty() ? null : cut[1],
                            new Paragraphs.Widths(c -> c.getString().length() * PX_, t -> t.length() * PX_));
                    StringBuilder made = new StringBuilder();
                    for (Component c : lines.subList(0, lines.size() - 2)) {
                        if (made.length() > 0) {
                            made.append(sep);
                        }
                        made.append(c.getString().replace("\t", " "));
                    }
                    shown = made.toString();
                } catch (Throwable failure) {
                    shown = "!!" + failure;
                }
                out.append(cut[0]).append("\t").append(pass).append("\t").append(shown).append("\n");
            }
        }
        Files.writeString(Path.of(args[2]), out.toString(), StandardCharsets.UTF_8);
    }
}
'''.replace("PX_", str(PX)).replace("ROOM_", str(ROOM))

CODES = re.compile(r"§.")
CYR = re.compile(r"[А-Яа-яЁё]")
HOLE = re.compile(r"\{[nsx]\}")
# Конец предложения: точка, «!», «?», многоточие — и, может быть, закрывающая кавычка или скобка.
SENTENCE_END = re.compile(r"[.!?…][\"'»”)\]]*$")
# Строка, которая продолжается на следующей: запятая, тире — это не ряд. И двоеточие: подпись,
# за которой идёт текст («Except if: / You have…» -> «Кроме случая: у тебя…»), сливается
# без вреда; а если за ней ряды-значения, их поймают сами ряды.
CONTINUES = re.compile(r"[,;:—–-]$")
WIDTH_SLACK_PX = 2   # Paragraphs.WIDTH_SLACK: на столько мод разрешает строке быть шире


COLOR_CODE = re.compile("§.")


def fill(text: str) -> str:
    """Дырки — теми же значениями, что у `engine_ab.fill`: движок обобщит их обратно."""
    return text.replace("{n}", "7").replace("{s}", "Steve").replace("{x}", "Thing")


def first_word(line: str) -> str:
    parts = line.split()
    return parts[0] if parts else ""


def hard_breaks(lines: list[str]) -> list[int]:
    """
    Номера строк ОРИГИНАЛА, после которых Hypixel перенёс намеренно. Оценка, см. шапку.

    Строки берём с дырками как есть: «{n}» — три знака, ближе к настоящему числу, чем одна цифра.
    """
    lines = [str(x).strip() for x in lines]
    longest = max(lines, key=len, default="")
    # дырки самой длинной строки тоже в запас: ширина абзаца известна с той же ошибкой
    widest = len(longest) - 2 * len(HOLE.findall(longest))
    out = []
    for i in range(len(lines) - 1):
        word = first_word(lines[i + 1])
        slack = SLACK + 2 * len(HOLE.findall(lines[i])) + 2 * len(HOLE.findall(word))
        if len(lines[i]) + 1 + len(word) <= widest - slack:
            out.append(i)
    return out


def loose_rows(lines: list[str]) -> list[int]:
    """
    Ряды БЕЗ ТОЧКИ: номера строк, после которых перенос намеренный, а предложение не кончилось.

    Это и есть «подпись + строки-значения» (правило 15.12): подпись, значение, имя, заголовок.
    """
    lines = [str(x).strip() for x in lines]
    return [i for i in hard_breaks(lines)
            if lines[i] and not SENTENCE_END.search(lines[i]) and not CONTINUES.search(lines[i])]


def kept_breaks(shown: list[str], width_px: int, merged: list[str] | None = None,
                head: str = "") -> int:
    """
    Сколько жёстких переносов оставил мод.

    В выводе мерка та же, что у переноса, и жадный перенос сам короткой строки не оставит:
    короткая строка — намеренный разрез. ⚠️ Обратное неверно: разрез, за которым идёт длинное
    слово, от обычного переноса не отличить («Fancy Visit (Farming)» + «Посетители» в ширину
    не лезут). Для заголовка это видно иначе — сравнением с проходом, где он НЕ отрезан
    (`merged`): первая строка стала короче, значит отрезали.
    """
    shown = [x.strip() for x in shown]
    hard = {i for i in range(len(shown) - 1)
            if (len(shown[i]) + 1 + len(first_word(shown[i + 1]))) * PX <= width_px + WIDTH_SLACK_PX}
    if merged and shown and 0 not in hard:
        first = merged[0].strip()
        if first != shown[0] and first.startswith(shown[0]):
            hard.add(0)
    # и дословно: первая строка вывода равна первой строке оригинала — заголовок (имя осталось
    # английским) стоит своей строкой, отрезали его или слово за ним просто не поместилось
    if head and shown and len(shown) > 1 and 0 not in hard and shown[0] == head:
        hard.add(0)
    return len(hard)


def judge(lines: list[str], gray: list[str], gold: list[str]) -> tuple[str, str]:
    """(вердикт, причина) — см. шапку. lines — оригинал с дырками, gray/gold — вывод двух проходов."""
    # ⚠️ Коды цвета внутри строки («Способность: Zzz§7 §e§lПКМ») на экране места не занимают, а здесь считались
    # знаками: заголовок казался длиннее, чем есть, и целый ряд числился слитым (25.12).
    gray, gold = ([COLOR_CODE.sub("", x) for x in shown] for shown in (gray, gold))
    lines = [str(x).strip() for x in lines]
    filled = [fill(x) for x in lines]
    if [x.strip() for x in gray] == filled:
        return "не склеено", "мод оставил строки как есть"
    loose = loose_rows(lines)
    if not loose:
        return "ок", ""
    width_px = max(ROOM, *(len(x) for x in filled)) * PX
    lost_gray = len(loose) - kept_breaks(gray, width_px, head=filled[0])
    lost_gold = len(loose) - kept_breaks(gold, width_px, gray, head=filled[0])
    if lost_gold > 0:
        rows = "; ".join("«" + lines[i][:40] + "»" for i in loose[:4])
        more = f" … ещё {len(loose) - 4}" if len(loose) > 4 else ""
        return "сломано", f"рядов без точки {len(loose)}, слилось {lost_gold}: {rows}{more}"
    if lost_gray > 0:
        return "заголовок", "заголовок отделится, только если он другого цвета"
    return "ок", ""


def classpath() -> list[str] | None:
    import check_click_events as helper
    cp = helper.classpath()
    if cp is None:
        return None
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "io.netty"
    for jar in sorted(root.rglob("*.jar")):
        if "sources" not in jar.name and "javadoc" not in jar.name:
            cp.append(str(jar))
    return cp


def lay_out(cases: list[dict], probe_paragraphs: dict | None = None,
            classes: Path | None = None, with_rows: bool = True,
            client_language: bool = True, full: bool = False) -> list[tuple[list[str], list[str]]] | None:
    """
    Вывод мода для каждого случая: {"text", "lines", "ru", "item"} -> (серый проход, с цветным заголовком).

    Поле `painted` (строки с §-кодами, `color_lore.paint_lines`) заменяет второй проход настоящим цветом.
    `client_language=False` — клиент на английском: «@enchantment…» раскрыть нечем.
    `full=True` — режим полного перевода (`/skyblockru full on`): грузятся и его словари.
    """
    cp = classpath()
    if cp is None:
        print("нет классов игры — сперва сборка (python tools/build_all.py)")
        return None
    with tempfile.TemporaryDirectory(prefix="paragraph_layout_") as tmp:
        work = Path(tmp)
        packs = work / "user"
        packs.mkdir()
        probe = {"id": "layout-probe", "priority": 0, "only": ["item_lore"],
                 # свой набор записей — когда примеряют ШАБЛОН семьи: в словарь идёт сам шаблон
                 # («… {x} …»), а случаи — члены семьи, которые он закроет
                 "paragraphs": probe_paragraphs if probe_paragraphs is not None
                 else {c["text"]: c["ru"] for c in cases}}
        (packs / "00-layout-probe.json").write_text(json.dumps(probe, ensure_ascii=False), encoding="utf-8")
        rows = []
        for number, case in enumerate(cases):
            lines = [fill(str(x)).replace("\t", " ").replace(SEP, " ") for x in case["lines"]]
            item = fill(str(case.get("item") or "")).replace("\t", " ").strip()
            painted = [fill(str(x)).replace("\t", " ").replace(SEP, " ") for x in case.get("painted") or []]
            rows.append(f"{number}\t{item}\t{SEP.join(lines)}\t{SEP.join(painted) if len(painted) == len(lines) else ''}")
        (work / "cases.tsv").write_text("\n".join(rows), encoding="utf-8")
        (work / "LayoutRun.java").write_text(JAVA_SRC, encoding="utf-8")
        import status  # ленивый: status тянет за собой словари
        (work / "lang.tsv").write_text("\n".join(
            f"{key}\t" + value.replace("\t", " ").replace("\n", " ") for key, value in status.vanilla_lang().items())
            if client_language else "", encoding="utf-8")
        # `classes` — чужая сборка мода (снимок `engine_ab --snapshot`): так сравнивают раскладку ДО и ПОСЛЕ
        # правки кода на одних и тех же словарях
        path = [str(classes or CLASSES), str(RESOURCES), *cp]
        sep = ";" if sys.platform == "win32" else ":"
        rc = subprocess.run(["javac", "-encoding", "UTF-8", "-cp", sep.join(path),
                             "-d", str(work), str(work / "LayoutRun.java")],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if rc.returncode != 0:
            print(rc.stderr[-2000:])
            return None
        result = work / "out.tsv"
        rc = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-Xmx2g",
                             "-cp", sep.join([str(work), *path]),
                             "LayoutRun", str(packs), str(work / "cases.tsv"), str(result),
                             "rows" if with_rows else "norows", str(work / "lang.tsv"), "full" if full else "plain"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if rc.returncode != 0 or not result.exists():
            print(rc.stdout[-1500:])
            print(rc.stderr[-1500:])
            return None
        shown: dict[tuple[int, int], list[str]] = {}
        for row in result.read_text(encoding="utf-8").split("\n"):
            cut = row.split("\t", 2)
            if len(cut) < 3:
                continue
            shown[int(cut[0]), int(cut[1])] = cut[2].split(SEP)
        if len(shown) != 2 * len(cases):
            print(f"стенд вернул {len(shown)} раскладок, ждали {2 * len(cases)}")
            return None
        return [(shown[i, 0], shown[i, 1]) for i in range(len(cases))]


def examine(cases: list[dict], probe_paragraphs: dict | None = None,
            classes: Path | None = None) -> list[dict] | None:
    """Случаи с вердиктом: добавляет shown (серый проход), shown_head (цветной заголовок), verdict, reason."""
    shown = lay_out(cases, probe_paragraphs, classes)
    if shown is None:
        return None
    out = []
    for case, (gray, gold) in zip(cases, shown):
        failed = next((x[0] for x in (gray, gold) if x and x[0].startswith("!!")), None)
        if failed:
            verdict, reason = "сломано", "мод упал: " + failed[2:120]
        else:
            verdict, reason = judge(case["lines"], gray, gold)
        out.append({**case, "shown": gray, "shown_head": gold, "verdict": verdict, "reason": reason})
    return out


SELFTEST = [
    # (название, строки, перевод, ждём)
    ("связный текст — ок",
     ["Grants a 7% chance to get 7x XP", "Orbs from killing mobs and mining."],
     "Даёт шанс 7% получить 7x сфер опыта за убийство мобов и добычу.", "ок"),
    ("два предложения, перенос после точки, — ок: слить их и есть работа абзаца",
     ["Zzzlayout gives a bonus.", "It also makes the island a little bit nicer to live on."],
     "Zzzlayout даёт бонус. А ещё с ним на острове жить чуть приятнее, чем раньше.", "ок"),
    ("подпись и строки-имена — сломано (беда 15.12)",
     ["Zzzlayout cost", "Green Candy x16", "Purple Candy x4", "Enchanted Pumpkin from the old farm x8"],
     "Стоимость Green Candy x16 Purple Candy x4 Enchanted Pumpkin со старой фермы x8", "сломано"),
    ("описание, а под ним ряды-значения — сломано",
     ["Zzzlayout is a mob that was added to make this paragraph wide.", "Mob Type: Zzzwoodland",
      "Health: 7", "Damage: 7"],
     "Zzzlayout — моб, добавленный, чтобы этот абзац был широким. Тип моба: Zzzwoodland Здоровье: 7 Урон: 7",
     "сломано"),
    ("заголовок над описанием: отрезается по цвету — «заголовок», не беда",
     ["Zzzlayout Farmer", "Pig minions work 7% faster while on your", "island and a bit more."],
     "Zzzlayout Farmer Миньоны Pig работают на 7% быстрее, пока ты на своём острове, и ещё немного.",
     "заголовок"),
    ("список со знаком, по которому мод режет (✧), — ок",
     ["Zzzlayout bonus depends on the season.", "✧ First gives a little", "✧ Second gives more",
      "✧ This item is long enough to set the width"],
     "Zzzlayout бонус зависит от сезона. ✧ Первый даёт немного ✧ Второй даёт больше "
     "✧ Этот пункт длинный ради ширины", "ок"),
    # До 24.12 мод резал только по своему списку знаков, и «⇨» в него не входил: перевод такого абзаца на экран
    # не выходил вовсе. С 0.2.43 список режется по любому знаку, с которого начинаются пункты.
    ("список с любым знаком впереди (⇨) — ок",
     ["Zzzlayout things to do:", "⇨ Help out the first one", "⇨ Talk to the second one",
      "⇨ This item is long enough to set the width"],
     "Zzzlayout чем заняться: ⇨ Помоги первому ⇨ Поговори со вторым ⇨ Этот пункт длинный ради ширины",
     "ок"),
]

# (название, строки, что показал мод, ждём) — судья без мода: коды цвета внутри строки ширины не прибавляют
JUDGED = [
    ("заголовок с кодами цвета внутри — ок",
     ["Ability: Zzz RIGHT CLICK", "Does a thing for a very long time and"],
     ["Способность: Zzz§7 §e§lПКМ§7§8§7§8§7§8§7§8", "Делает что-то очень долго и даже"], "ок"),
    ("тот же заголовок, слитый с описанием, — сломано",
     ["Ability: Zzz RIGHT CLICK", "Does a thing for a very long time and"],
     ["Способность: Zzz§7 §e§lПКМ§7 Делает что-то", "очень долго и даже"], "сломано"),
]


def selftest() -> bool:
    cases = [{"text": " ".join(lines), "lines": lines, "ru": ru, "item": ""} for _, lines, ru, _ in SELFTEST]
    got = examine(cases)
    if got is None:
        return False
    ok = True
    for (title, _, _, want), row in zip(SELFTEST, got):
        good = row["verdict"] == want
        ok &= good
        print(f"  [{'ok' if good else 'СЛОМАНО'}] {title}: {row['verdict']}"
              + (f" ({row['reason']})" if row["reason"] else ""))
        if not good:
            for line in row["shown_head"]:
                print("        ", line)
    for title, lines, shown, want in JUDGED:
        verdict, reason = judge(lines, shown, shown)
        ok &= verdict == want
        print(f"  [{'ok' if verdict == want else 'СЛОМАНО'}] {title}: {verdict}" + (f" ({reason})" if reason else ""))
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Раскладка переводов абзацев настоящим движком")
    parser.add_argument("--since", help="копия корпуса: смотреть только переводы, которых в ней не было")
    parser.add_argument("--only", help="json-список ключей (текстов) абзацев")
    parser.add_argument("--show", type=int, default=8, help="сколько примеров показать")
    parser.add_argument("--out", help="все случаи с вердиктом в json")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()

    print("=== подсадка ===")
    if not selftest():
        print("\nподсадка не прошла — вердиктам ниже верить нельзя")
        return 1
    if args.selftest:
        return 0

    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]
    done = [p for p in corpus if p.get("ru") and p.get("lines")]
    if args.since:
        old = json.loads(Path(args.since).read_text(encoding="utf-8"))["paragraphs"]
        had = {p["text"] for p in old if p.get("ru")}
        done = [p for p in done if p["text"] not in had]
    if args.only:
        wanted = set(json.loads(Path(args.only).read_text(encoding="utf-8")))
        done = [p for p in done if p["text"] in wanted]
    cases = [{"text": p["text"], "lines": p["lines"], "ru": p["ru"], "item": p.get("item") or "",
              "count": p.get("count") or 1} for p in done]
    print(f"\n=== раскладка: {len(cases)} переведённых абзацев ===")
    if not cases:
        return 0
    got = examine(cases)
    if got is None:
        return 1

    tally = collections.Counter(row["verdict"] for row in got)
    shows = collections.Counter()
    for row in got:
        shows[row["verdict"]] += row["count"]
    for verdict in ("ок", "заголовок", "не склеено", "сломано"):
        print(f"  {verdict:11} {tally[verdict]:6}  показов {shows[verdict]}")
    print(f"  с рядом без точки в оригинале: {sum(1 for row in got if loose_rows(row['lines']))}")

    broken = sorted((row for row in got if row["verdict"] == "сломано"), key=lambda r: -r["count"])
    for row in broken[:args.show]:
        print(f"\n  [{row['count']} показ.] {row['reason']}")
        for line in row["lines"]:
            print("      было:", line)
        for line in row["shown_head"]:
            print("      стало:", line)
    if args.out:
        Path(args.out).write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nвсе случаи: {args.out}")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
