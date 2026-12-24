# -*- coding: utf-8 -*-
"""
ЦВЕТ КАЖДОГО СЛОВА НА ЭКРАНЕ — против разметки перевода и против оригинала.

Зачем (24.12, снимок игрока — Festive Thunder Chestplate): «Защита V / Даёт +20 к
защите» — «Даёт» синее, хотя у Hypixel и в НАШЕЙ ЖЕ разметке («§9Защита V§7 Даёт»)
оно серое. Данные были верны, цвет терял КОД при резке. Остальные сторожа цвета
сверяют разметку с оригиналом, то есть данные; что мод в итоге нарисовал, не
сверял никто. А стенды с настоящей Java беду не видели: «Защита V» даёт клиент
игры (`@enchantment…`), языка клиента у них нет — и ветка резки не включалась.

Как: каждая подсказка живого дампа (`dump/paragraph-colors.json`, настоящие цвета)
проходит весь абзацный путь мода (`Paragraphs.applyWith`) С ЯЗЫКОМ КЛИЕНТА, в
обычном режиме и в full. Два правила, оба точные, без порогов:

  РАЗМЕТКА   перевод с §-кодами нарисован ровно теми цветами, что в нём записаны.
             Исключение — строка-заголовок целиком: её цвет мод берёт у сервера.
  ОПИСАНИЕ   первое слово под заголовком («Protection V» / «Grants…») того же
             цвета, что первое слово под этим заголовком у Hypixel.

Второе правило ловит и плоские переводы, и собранные из секций; первое — любую
потерю цвета при резке, на любом слове и любом цвете.

⚠️ Чего НЕ видит: неверную РАЗМЕТКУ (это `check_color_markup`, `screen_audit`) и
строки вне абзацев (переводятся построчно).

  python tools/check_drawn_colors.py            сторож (≈40 с)
  python tools/check_drawn_colors.py --show 30  больше примеров
  python tools/check_drawn_colors.py --classes <папка>  другие классы (до правки)
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paragraph_layout as pl  # noqa: E402
import status  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
CLASSES = ROOT / "versions" / "26.2" / "build" / "classes" / "java" / "main"
LIVE = Path("C:/MultiMC/instances/26.2/.minecraft/config/skyblockru/dump/paragraph-colors.json")
L, P, Q = "\x01", "\x02", "\x03"

JAVA = r'''
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import net.minecraft.locale.Language;
import net.minecraft.network.chat.*;
import net.minecraft.util.FormattedCharSequence;
import ru.skyblockru.config.RuConfig;
import ru.skyblockru.core.*;

public class DrawnColors {
    static final String L = String.valueOf((char) 1), P = String.valueOf((char) 2), Q = String.valueOf((char) 3);

    static String dump(Component c) {
        StringBuilder m = new StringBuilder();
        c.visit((s, t) -> {
            if (!t.isEmpty()) {
                m.append(P).append(s.getColor() == null ? "-" : s.getColor().serialize())
                        .append(Q).append(t.replace("\t", " ").replace("\n", " "));
            }
            return Optional.empty();
        }, Style.EMPTY);
        return m.toString();
    }

    public static void main(String[] a) throws Exception {
        RuConfig.get().language = "ru_ru";
        RuConfig.get().onlyOnHypixel = false;
        RuConfig.get().onlySkyBlock = false;
        if (a[4].equals("full")) {
            RuConfig.get().groups.put(Translator.FULL_GROUP, true);
        }
        // язык клиента: без него «@enchantment…» не раскрывается, и стенд слеп
        Map<String, String> words = new HashMap<>();
        for (String row : Files.readAllLines(Path.of(a[3]), StandardCharsets.UTF_8)) {
            int tab = row.indexOf('\t');
            words.put(row.substring(0, tab), row.substring(tab + 1));
        }
        Language was = Language.getInstance();
        Language.inject(new Language() {
            public String getOrDefault(String key, String other) {
                String got = words.get(key);
                return got != null ? got : was.getOrDefault(key, other);
            }
            public boolean has(String key) { return words.containsKey(key) || was.has(key); }
            public boolean isDefaultRightToLeft() { return false; }
            public FormattedCharSequence getVisualOrder(FormattedText t) { return was.getVisualOrder(t); }
        });
        Translator.reload(Path.of(a[0]));
        Method key = Paragraphs.class.getDeclaredMethod("key", List.class, Paragraphs.Run.class);
        key.setAccessible(true);
        Paragraphs.Widths widths = new Paragraphs.Widths(x -> x.getString().length() * 6, t -> t.length() * 6);
        StringBuilder out = new StringBuilder();
        for (String row : Files.readAllLines(Path.of(a[1]), StandardCharsets.UTF_8)) {
            String[] c = row.split("\t", -1);
            String item = c[0].isEmpty() ? null : c[0];
            List<Component> lines = new ArrayList<>();
            for (String l : c[1].split(L, -1)) {
                MutableComponent m = null;
                for (String p : l.split(P, -1)) {
                    int at = p.indexOf(Q);
                    Style s = Style.EMPTY.withColor(TextColor.parseColor(p.substring(0, at)).result().orElse(null));
                    MutableComponent piece = Component.literal(p.substring(at + 1)).setStyle(s);
                    // цвет первого куска — и на корне: так приходит часть строк, и наследование видно
                    m = m == null ? Component.empty().setStyle(s) : m;
                    m.append(piece);
                }
                lines.add(m);
            }
            Translator.Match found = Translator.lookupParagraph(
                    (String) key.invoke(null, lines, new Paragraphs.Run(0, lines.size())), "item_lore", item);
            Set<Component> made = Paragraphs.applyWith(lines, "item_lore", item, widths);
            out.append(found == null ? "" : dump(LegacyText.parse(found.text(), Style.EMPTY)))
                    .append("\t").append(found != null && LegacyText.hasCodes(found.text()) ? "1" : "0").append("\t");
            for (int i = 0; i < lines.size(); i++) {
                out.append(i > 0 ? L : "").append(made.contains(lines.get(i)) ? "M" : "L").append(dump(lines.get(i)));
            }
            out.append("\n");
        }
        Files.writeString(Path.of(a[2]), out.toString(), StandardCharsets.UTF_8);
    }
}
'''


def live() -> tuple[list[dict], int]:
    """Подсказки дампа: строки из кусков (цвет, текст). Границы строк — по пробелам ключа."""
    data = json.loads(LIVE.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
    out, lost = [], 0
    for row in rows:
        key, at, lines, ok = row["key"], 0, [[]], True
        for color, text in row["pieces"]:
            if at < len(key) and key[at] == " " and not text.startswith(" "):
                lines.append([])
                at += 1
            elif lines[-1] and text.strip() == lines[-1][0][1].strip() and not text.strip().isalnum():
                lines.append([])   # пробел в конце строки: новый пункт с тем же знаком
            body = next((t for t in (text, text.rstrip(), text.lstrip()) if key.startswith(t, at)), None)
            if body is None:
                ok = False
                break
            at += len(body)
            lines[-1].append((color or "white", text))
        lines = [x for x in lines if x]
        if not ok or at < len(key.rstrip()):
            lost += 1
        elif len(lines) > 1:
            out.append({"item": (row.get("name") or "").strip(), "lines": lines})
    return out, lost


def draw(cases: list[dict], mode: str, classes: Path, cp: list[str]) -> list[tuple]:
    """[(разметка [(цвет, текст)], размечен ли, [(наша ли строка, [(цвет, текст)])])]"""
    with tempfile.TemporaryDirectory(prefix="drawn_colors_") as tmp:
        t = Path(tmp)
        (t / "user").mkdir()
        (t / "DrawnColors.java").write_text(JAVA, encoding="utf-8")
        clean = lambda s: s.replace("\t", " ").replace("\n", " ")  # noqa: E731
        (t / "in.tsv").write_text("\n".join(
            clean(c["item"]) + "\t" + L.join(P.join(k + Q + clean(x) for k, x in line) for line in c["lines"])
            for c in cases), encoding="utf-8")
        (t / "lang.tsv").write_text("\n".join(
            f"{k}\t{clean(v)}" for k, v in status.vanilla_lang().items()), encoding="utf-8")
        full = ";".join([str(t), str(classes), str(pl.RESOURCES), *cp])
        for cmd in (["javac", "-encoding", "UTF-8", "-cp", full, "-d", str(t), str(t / "DrawnColors.java")],
                    ["java", "-Xmx2g", "-cp", full, "DrawnColors", str(t / "user"), str(t / "in.tsv"),
                     str(t / "out.tsv"), str(t / "lang.tsv"), mode]):
            done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if done.returncode:
                raise SystemExit("стенд упал:\n" + done.stderr[-3000:])
        pieces = lambda s: [tuple(x.split(Q, 1)) for x in s.split(P)[1:]]  # noqa: E731
        out = []
        for row in (t / "out.tsv").read_text(encoding="utf-8").split("\n"):
            if row:
                want, marked, got = row.split("\t")
                out.append((pieces(want), marked == "1", [(x[:1] == "M", pieces(x)) for x in got.split(L)]))
        assert len(out) == len(cases), "стенд вернул не все случаи"
        return out


def glyphs(pieces) -> list[tuple[str, str]]:
    return [(color, ch) for color, text in pieces for ch in text if not ch.isspace()]


def word_at(pieces, at: int) -> str:
    """Слово, в котором стоит значимый знак номер at (пробелы не в счёт)."""
    whole = "".join(t for _, t in pieces)
    place = [i for i, ch in enumerate(whole) if not ch.isspace()][at]
    return next((m.group() for m in re.finditer(r"\w+", whole) if m.start() <= place < m.end()), whole[place])


def judge(source: list, want: list, marked: bool, got: list) -> list[tuple[str, str, str, str]]:
    """Беды: (правило, слово, должно быть, нарисовано)."""
    bad = []
    text = lambda ps: "".join(t for _, t in ps).strip()  # noqa: E731
    if marked:
        same = {(w, c) for line in source for c, t in line for w in re.findall(r"\w+", t)}
        flat = [(c, ch, i) for i, (_, ps) in enumerate(got) for c, ch in glyphs(ps)]
        need = glyphs(want)
        # сверяем, только если нарисован ИМЕННО этот перевод, знак в знак
        if [x[1] for x in flat] == [x[1] for x in need]:
            rows: dict[int, list[int]] = collections.defaultdict(list)
            for n, (color, _, i) in enumerate(flat):
                rows[i].append(n)
            for i, places in rows.items():
                off = [n for n in places if need[n][0] not in ("-", flat[n][0])]
                # строка-заголовок одним цветом: цвет сервера главнее разметки
                if not off or (len({flat[n][0] for n in places}) == 1 and len(off) == len(places)
                               and any({c for c, _ in line} == {flat[places[0]][0]} for line in source)):
                    continue
                row = got[i][1]
                for n in off:
                    # слово уцелело дословно и стоит цветом ОРИГИНАЛА («(I)» зелёным, хотя
                    # разметка его забыла) — вышло лучше разметки, а не хуже
                    if flat[n][1].isalnum() and (word_at(row, n - places[0]), flat[n][0]) not in same:
                        bad.append(("разметка", word_at(row, n - places[0]), need[n][0], flat[n][0]))
                        break
    heads = [i for i in range(len(source) - 1) if pl_head(text(source[i])) and len({c for c, _ in source[i]}) == 1]
    if heads and any(ours for ours, _ in got):
        # заголовки в выводе идут в том же порядке; имя переведено, а номер ступени — нет
        at = 0
        for i in heads:
            number = text(source[i]).rsplit(" ", 1)[1]
            for j in range(at, len(got) - 1):
                line = text(got[j][1])
                if line.endswith(" " + number) and len(line) < 45 and len({c for c, _ in got[j][1]}) == 1:
                    at = j + 1
                    # знак пункта («ℏ») — не слово: сверяем текст за ним
                    below, drawn = (glyphs([(c, re.sub(r"^\s*\w(?=\s|$)", "", t) if n == 0 else t)
                                            for n, (c, t) in enumerate(ps)]) for ps in (source[i + 1], got[at][1]))
                    if got[at][0] and below and drawn and drawn[0][1].isalpha() and below[0][1].isalpha() \
                            and below[0][0] != drawn[0][0] and not pl_head(text(source[i + 1])):
                        bad.append(("описание", next(iter(re.findall(r"\w{2,}", text(got[at][1]))), ""), below[0][0], drawn[0][0]))
                    break
    return bad


def pl_head(line: str) -> bool:
    return bool(re.fullmatch(r"[A-Z][A-Za-z' -]*\s[IVXLC]+", line))


def selftest() -> int:
    src = [[("blue", "Protection V")], [("gray", "Grants "), ("green", "+20")]]
    want = [("blue", "Защита V"), ("gray", " Даёт "), ("green", "+20")]
    cases = [
        ("синее «Даёт» под синим именем", src, want, True,
         [(True, [("blue", "Защита V")]), (True, [("blue", "Даёт "), ("green", "+20")])], {"разметка", "описание"}),
        ("то же у плоского перевода", src, [("-", "Защита V Даёт +20")], False,
         [(True, [("blue", "Защита V")]), (True, [("blue", "Даёт "), ("green", "+20")])], {"описание"}),
        ("верный цвет", src, want, True,
         [(True, [("blue", "Защита V")]), (True, [("gray", "Даёт "), ("green", "+20")])], set()),
        ("цвет заголовка от сервера — не беда", [[("light_purple", "Wisdom V")], src[1]],
         [("blue", "Wisdom V"), ("gray", " Даёт "), ("green", "+20")], True,
         [(True, [("light_purple", "Wisdom V")]), (True, [("gray", "Даёт "), ("green", "+20")])], set()),
        ("текст пункта цветом знака", [[("gold", "Buff:")], [("dark_gray", "‣ "), ("gray", "Keep coins")]],
         [("gold", "Бонус:"), ("gray", " ‣ Сохранение монет")], True,
         [(True, [("gold", "Бонус:")]), (True, [("dark_gray", "‣ Сохранение монет")])], {"разметка"}),
        ("уцелевшее «I» зелёное, как в оригинале, — не беда",
         [[("gold", "Sources:")], [("gray", "- Events ("), ("green", "I"), ("gray", ")")]],
         [("gold", "Источники:"), ("gray", " - События (I)")], True,
         [(True, [("gold", "Источники:")]), (True, [("gray", "- События ("), ("green", "I"), ("gray", ")")])], set()),
    ]
    bad = 0
    for name, s, w, m, g, expect in cases:
        found = {x[0] for x in judge(s, w, m, g)}
        if found != expect:
            bad += 1
            print(f"  ПОДСАДКА не сошлась: {name}: {found}, ждали {expect}")
    print(f"подсадка: {len(cases)} случаев, не сошлось {bad}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, default=8)
    ap.add_argument("--classes", type=Path, default=CLASSES)
    args = ap.parse_args()
    if selftest():
        return 1
    cp = pl.classpath()
    if cp is None or not args.classes.exists() or not LIVE.exists():
        print("нет классов игры, сборки или дампа — проверить нечем")
        return 0
    if not status.vanilla_lang():
        print("СЛОМАНО: язык клиента не найден — без него проверка слепа")
        return 1
    cases, lost = live()
    print(f"подсказок с настоящими цветами: {len(cases)} (не разобрано {lost})")
    total = 0
    with cf.ThreadPoolExecutor(2) as pool:
        drawn = dict(zip(("обычный", "full"),
                         pool.map(lambda m: draw(cases, m, args.classes.resolve(), cp), ("plain", "full"))))
    for mode, rows in drawn.items():
        found = collections.defaultdict(list)
        hit = set()
        checked = 0
        for n, (case, (want, marked, got)) in enumerate(zip(cases, rows)):
            checked += any(ours for ours, _ in got)
            for rule, word, need, have in judge(case["lines"], want, marked, got):
                found[(rule, need, have)].append((word, case, got))
                hit.add(n)
        total += len(hit)
        print(f"\n=== режим {mode}: нарисовано нами {checked}, с чужим цветом {len(hit)}")
        for (rule, need, have), items in sorted(found.items(), key=lambda x: -len(x[1]))[:args.show]:
            words = collections.Counter(w for w, _, _ in items).most_common(5)
            print(f"  {len(items):5}  {rule}: {need} -> {have}   " + ", ".join(f"{w} ×{c}" for w, c in words))
            _, case, got = items[0]
            print(f"         {case['item']}: " + " / ".join(
                "".join(f"[{c}]{t}" for c, t in ps) for _, ps in got)[:330])
    print(f"\nСЛОМАНО: {total}" + (" — цвет слов на экране не тот" if total else " — слова нарисованы своим цветом"))
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
