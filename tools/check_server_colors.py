# -*- coding: utf-8 -*-
"""
ЦВЕТ ЧИСЕЛ, ЗНАЧКОВ И ИМЁН — всегда от сервера: проверка `core/SameTokens.java`
настоящей Java, без игры.

Зачем (25.12). Прогон всех предметов (`all_items.py`) показал: 830 видов подсказок теряли
цвет числа, 119 — значка. Перенос искал в переводе КУСОК оригинала целиком, и кусок терялся,
стоило переводу вставить слово («+7α Sea Creature Chance» → «+7α к Sea Creature Chance»),
а скобки гнёзд под самоцветы («§9[§d⚔§9] §6[§3§6]») красились все одним цветом — пустое
гнездо выглядело как занятое. Теперь пары ищет SameTokens, и этот сторож держит его правила:

  число, знак и «%» — одно место;  значок и скобка — каждый сам по себе;
  k-е вхождение отвечает k-му, если их поровну;  не поровну — только когда в оригинале
  они все одного цвета;  перестановка, уже раскрашенная словарём теми же цветами, — его;
  русские слова не трогаем никогда.

⚠️ Подсадка: те же случаи, но с выключенным переносом, ОБЯЗАНЫ упасть — иначе случай
ничего не проверяет. Обратный край — случаи, где менять цвет НЕЛЬЗЯ (`KEEP`).

    python tools/check_server_colors.py
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_paragraph_colors import find_java  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
CORE = Path(__file__).resolve().parent.parent / "src" / "main" / "java" / "ru" / "skyblockru" / "core"

# (что прислал сервер, что нарисовал бы словарь, что обязано выйти). «\\n» — граница строк
FIX = [
    ("слово вставлено внутрь", "§3+7α Sea Creature Chance", "§7+7α к Sea Creature Chance", "§3+7α к Sea Creature Chance"),
    ("число внутри серого", "§7Grants §a+5 §7Health.", "§7Даёт +5 к здоровью.", "§7Даёт §a+5§7 к здоровью."),
    ("одинокая цифра", "§7Shoots §a3§7 arrows.", "§7Стреляет 3 стрелами.", "§7Стреляет §a3§7 стрелами."),
    ("повтор", "§7A: §a(+20) §9(+20)", "§7А: §a(+20) §a(+20)", "§7А: §a(+20) §9(+20)"),
    ("гнёзда под самоцветы", "§7G: §9[§d⚔§9] §6[§3☂§6] §8[]", "§7Г: §6[§d⚔§6] §6[§3☂§6] §6[]", "§7Г: §9[§d⚔§9] §6[§3☂§6] §8[]"),
    ("плюс потерян переводом", "§7Heals §c+100§7!", "§7Лечит на 100!", "§7Лечит на §c100§7!"),
    ("сокращение времени", "§7Lasts §a7h§7!", "§7Длится §a7§7 ч!", "§7Длится §a7§7 §aч§7!"),
    ("дефис внутри имени", "§7Has §aAuto-Smelt§7.", "§7Имеет Auto-Smelt.", "§7Имеет §aAuto-Smelt§7."),
    ("точка после числа", "§7Up to §a50§7.", "§7До §a50.", "§7До §a50§7."),
    ("знак пункта", "§8- §7Farm §aWheat", "§7- Собирай §aWheat", "§8-§7 Собирай §aWheat"),
    ("граница строк не мешает", "§7Gain §6Mining\n§6Speed §7now", "§7Получи Mining Speed сейчас", "§7Получи §6Mining§7 §6Speed§7 сейчас"),
    ("весь оригинал одного цвета", "§bBonus Power 5", "§7Бонусная §aсила 5", "§bБонусная сила 5"),
    ("перечень зачарований", "§9Growth V, §d§lWisdom V, §9Thorns III",
     "§7Рост V, Мудрость V, Шипы III", "§9Рост V, §d§lМудрость V, §9Шипы III"),
    ("слово одним куском с числом", "§7Earn §a+5 XP Orbs §7whenever", "§7Даёт §a+5§7 сфер опыта каждый раз", "§7Даёт §a+5 сфер опыта§7 каждый раз"),
    ("связка «к»", "§7Gain §c+5 Strength §7now", "§7Даёт §c+5§7 к силе сейчас", "§7Даёт §c+5 к силе§7 сейчас"),
    ("слово за значком", "§7Hurts §2☠ Undead§7, §f☠ Bones §7mobs", "§7Бьёт §2☠§7 нежить, §f☠§7 кости мобов", "§7Бьёт §2☠ нежить§7, §f☠ кости§7 мобов"),
    ("«2x» — число с буквой", "§7Gives §a2x XP Orbs §7now", "§7Даёт §a2x§7 сфер опыта сейчас", "§7Даёт §a2x сфер опыта§7 сейчас"),
    ("«к характеристике» — связка", "§7Gives §6+5 Mining Luck §7per hit", "§7Даёт §6+5§7 к характеристике Удача шахтёра за удар", "§7Даёт §6+5 к характеристике Удача шахтёра§7 за удар"),
    ("точка сокращения", "§7Gives §2+5 Bonus Pest Chance§7.", "§7Даёт §2+5§7 доп. шанс вредителя.", "§7Даёт §2+5 доп. шанс вредителя§7."),
    ("скобка одного вида", "§7Per log. §8(max 20)", "§7За бревно. §8(§7макс. §820)", "§7За бревно. §8(макс. 20)"),
    ("число в скобке переехало", "§7Heals. §8(0.5s Cooldown).", "§7Лечит. §8(§7Перезарядка §80.5 с).", "§7Лечит. §8(Перезарядка 0.5 с)."),
    ("разные числа не путаются", "§7Deal §c5 §7in §a10§7 blocks", "§7В радиусе 10 блоков нанеси 5", "§7В радиусе §a10§7 блоков нанеси §c5"),
]
KEEP = [
    ("русские слова — словарю", "§7Grants §a+5 §7Health", "§7Даёт §a+5§7 к §cздоровью"),
    ("число дописано переводом", "§7Deal §c2x §7more for §a2 §7hits", "§7Вдвое (2) больше: §c2x§7 на §a2§7 удара"),
    ("своё число рядом с чужим", "§7Deal §c2x §7damage", "§7Урон в 2 раза больше: §c2x"),
    ("перестановка раскрашена", "§a5§7 coins every §c5§7 days", "§7Каждые §c5§7 дней — §a5§7 монет"),
    ("повтор разных цветов не поровну", "§7Get §6Crux §7and §8Crux", "§7Получи Crux"),
    ("число без слова — слово серое", "§7Lasts §a5§7 seconds", "§7Длится §a5§7 секунд"),
    ("у слова свой цвет", "§7Grants §a+5 Health §7now", "§7Даёт §a+5 §cздоровья§7 сейчас"),
    ("дальше другая фраза", "§7Heals §a5 Health §7hourly", "§7Лечит на §a5§7 в час"),
    ("имя уцелело — русское за ним не красим", "§7Get §b+5 Magic Find §7while here", "§7Даёт §b+5 Magic Find§7 пока ты тут"),
    ("скобка двух цветов — словарю", "§7Done §8(§a5§8/§c9 left§8)", "§7Готово §8(§a5§8/§c9§8, осталось)"),
    ("вложенная скобка — словарю", "§7Now §8(max (5) of)", "§7Уже §8(§7из §8(5))"),
    ("число внутри имени", "§7The §5Magic 8 Ball §7rolls", "§7А §5Волшебный шар 8§7 даёт ответ"),
    ("за именем порядок слов другой", "§9Blessed Bonus §7Grants §a5%", "§9Бонус Blessed §7Даёт §a5%"),
    ("знаки предложения — словарю", "§7Wow! §cStop!", "§7Стой! §cХватит!"),
    ("пробел не место", "§7A §aB§7 C", "§7Я §aТы§7 Он"),
]

RUNNER = r'''
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import ru.skyblockru.core.SameTokens;

public class ServerColorsRun {
    static final Map<String, Integer> LOOKS = new HashMap<>();
    static final List<String> NAMES = new ArrayList<>();

    /** §-строка -> чистый текст и номер вида каждого знака. */
    static String flat(String coded, List<Integer> looks) {
        StringBuilder text = new StringBuilder();
        String now = "";
        for (int i = 0; i < coded.length(); i++) {
            char c = coded.charAt(i);
            if (c == '\u00a7' && i + 1 < coded.length()) {
                String code = coded.substring(i, i + 2);
                now = "klmno".indexOf(coded.charAt(i + 1)) >= 0 ? now + code : code;
                i++;
                continue;
            }
            text.append(c);
            String look = now;
            looks.add(LOOKS.computeIfAbsent(look, key -> { NAMES.add(key); return NAMES.size() - 1; }));
        }
        return text.toString();
    }

    public static void main(String[] args) throws Exception {
        boolean off = args.length > 2;
        StringBuilder out = new StringBuilder();
        for (String line : Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8)) {
            String[] pair = line.replace('\u0001', '\n').split("\t", -1);
            List<Integer> a = new ArrayList<>(), b = new ArrayList<>();
            String source = flat(pair[0], a), made = flat(pair[1], b);
            int[] look = a.stream().mapToInt(x -> x).toArray(), own = b.stream().mapToInt(x -> x).toArray();
            int[] twins = SameTokens.match(source, made, look, own);
            String last = "";
            for (int i = 0; i < made.length(); i++) {
                String now = NAMES.get(!off && twins[i] >= 0 ? look[twins[i]] : own[i]);
                // цвет пробела не виден: оставляем прежний, чтобы ждать понятную строку
                if (!now.equals(last) && !Character.isWhitespace(made.charAt(i))) {
                    out.append(now);
                    last = now;
                }
                out.append(made.charAt(i));
            }
            out.append('\n');
        }
        Files.writeString(Path.of(args[1]), out.toString(), StandardCharsets.UTF_8);
    }
}
'''


def tidy(coded: str) -> str:
    """Код ставим перед первым ВИДИМЫМ знаком своего цвета — так же пишет Java выше."""
    out, last, now, i = [], "", "", 0
    while i < len(coded):
        if coded[i] == "§" and i + 1 < len(coded):
            code = coded[i:i + 2]
            now = now + code if code[1] in "klmno" else code
            i += 2
            continue
        if now != last and not coded[i].isspace():
            out.append(now)
            last = now
        out.append(coded[i])
        i += 1
    return "".join(out)


def main() -> int:
    javac, java = find_java("javac"), find_java("java")
    if not javac or not java:
        print("нет java/javac — проверка пропущена")
        return 0
    cases = [(n, s, m, w, True) for n, s, m, w in FIX] + [(n, s, m, m, False) for n, s, m in KEEP]
    with tempfile.TemporaryDirectory() as work:
        t = Path(work)
        (t / "ServerColorsRun.java").write_text(RUNNER, encoding="utf-8")
        (t / "in.txt").write_text("\n".join(f"{s}\t{m}".replace("\n", "\x01") for _, s, m, _, _ in cases) + "\n",
                                  encoding="utf-8")
        subprocess.run([javac, "-encoding", "UTF-8", "-d", str(t), str(CORE / "SameTokens.java"),
                        str(t / "ServerColorsRun.java")], check=True)
        for name, extra in (("on.txt", []), ("off.txt", ["off"])):
            subprocess.run([java, "-cp", str(t), "ServerColorsRun", str(t / "in.txt"), str(t / name), *extra], check=True)
        made, off = ((t / name).read_text(encoding="utf-8").split("\n") for name in ("on.txt", "off.txt"))
    bad = 0
    for (name, source, before, want, fixes), got, without in zip(cases, made, off):
        if got != tidy(want):
            bad += 1
            print(f"СЛОМАНО «{name}»\n   сервер {source!r}\n   вышло  {got}\n   ждали  {tidy(want)}")
        elif fixes and without == got:
            bad += 1
            print(f"СЛУЧАЙ ПУСТ «{name}»: без переноса цвета выходит то же самое")
    print(f"случаев: {len(cases)} (чинит {len(FIX)}, не трогает {len(KEEP)}); сломано: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
