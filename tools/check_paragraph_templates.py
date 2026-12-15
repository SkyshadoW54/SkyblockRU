# -*- coding: utf-8 -*-
"""
Абзацы-шаблоны с дыркой имени — настоящей Java, без игры, на всём корпусе.

Зачем. С 13.12 мод закрывает СЕМЬЮ абзацев одной записью: «Upgrades the item
to a {x} ✪! …» переводит абзац с любым именем предмета
(`core/ParagraphTemplates.java`). Инструменты знают о том же через копию на
Python (`tools/para_templates.py`) — по ней `translate_tooltips` не покупает
уже закрытое. Копия признака — записанная грабля проекта: копии расходились
трижды, и всякий раз молча. Этот сторож сверяет их буква в букву.

Что проверяется:
  1. подсадка — случаи ОБОИХ краёв с заранее известным ответом:
     имя подставилось, похожий абзац другой семьи НЕ подошёл, узкий шаблон
     победил общий, кривой шаблон отбракован, ник с рангом, порядок чисел,
     область (`only`);
  2. Java и Python отвечают одинаково на КАЖДОМ абзаце корпуса (числа
     подставлены, как их видит мод) по шаблонам из настоящих словарей;
  3. ни один шаблон словаря не отбракован загрузкой (иначе он мёртв молча).

Запуск:  python tools/check_paragraph_templates.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import para_templates as pt  # noqa: E402
from check_list_cuts import find_java  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "main" / "java" / "ru" / "skyblockru" / "core" / "ParagraphTemplates.java"
CORPUS = ROOT / "data" / "work" / "paragraphs.json"
SEP = "\u0001"
# Потолок холодного поиска по шаблонам на абзац. Кадр у игроков 3–7 мс,
# подсказка — до десятка абзацев; 50 мкс × 10 = 0.5 мс один раз (дальше кэш).
SLOW_US = 50
NONE = "\u0002"

RUNNER = r'''
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import ru.skyblockru.core.ParagraphTemplates;

public class TemplateRun {
	public static void main(String[] args) throws Exception {
		List<String> lines = Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8);
		ParagraphTemplates.Index index = new ParagraphTemplates.Index();
		List<String> out = new ArrayList<>();
		boolean sealed = false;
		long spent = 0;
		int asked = 0;
		for (String line : lines) {
			String[] f = line.split("\u0001", -1);
			if (f[0].equals("T")) {
				Set<String> only = f[3].isEmpty() ? null : new HashSet<>(Arrays.asList(f[3].split(",")));
				ParagraphTemplates.Template t = ParagraphTemplates.compile(f[1], f[2], only);
				out.add("T" + "\u0001" + (t == null ? "rejected" : "ok"));
				if (t != null) index.add(t);
			} else {
				if (!sealed) { index.seal(); sealed = true; }
				long start = System.nanoTime();
				String found = index.lookup(f[1], f[2].isEmpty() ? null : f[2]);
				spent += System.nanoTime() - start;
				asked++;
				out.add("S" + "\u0001" + (found == null ? "\u0002" : found));
			}
		}
		out.add("N" + "\u0001" + asked + "\u0001" + spent);
		Files.write(Path.of(args[1]), out, StandardCharsets.UTF_8);
	}
}
'''

# ⚠️ Подсадка: (ключ, перевод, only) и (абзац, область, ожидаемый ответ).
PLANT_TEMPLATES = [
    ("Upgrades the item to a {x} ✪! This grants an additional {n}% stat bonus.",
     "Улучшает вещь до {x} ✪! Это даёт ещё +{n}% к характеристикам.", "item_lore"),
    ("Item sold to {x} for a marvelous {n} coins, gg!",
     "Предмет продан {x} за целых {n} монет, gg!", "item_lore"),
    ("Item sold to {x}", "Продано: {x}", "item_lore"),
    ("Automatically compacts {n}x {x} from your sacks into {n}x {x}.",
     "Автоматически сжимает {n}x {x} из мешков в {n}x {x}.", "item_lore"),
    ("Player: {s} Mode: Ⓑ Bingo", "Игрок: {s} Режим: Ⓑ Bingo", "item_lore"),
    # кривые: дырок в переводе нет; своего текста меньше MIN_LITERAL
    ("Kills {x} with style.", "Убивает со вкусом.", "item_lore"),
    ("{x}.", "{x}.", "item_lore"),
]
PLANT_REJECTED = {"Kills {x} with style.", "{x}."}
PLANT_SOURCES = [
    ("Upgrades the item to a Wise Shadow Goggles ✪! This grants an additional 2% stat bonus.",
     "item_lore", "Улучшает вещь до Wise Shadow Goggles ✪! Это даёт ещё +2% к характеристикам."),
    # другая семья (две звезды) — однозвёздный шаблон обязан промолчать
    ("Upgrades the item to a Hyperion ✪✪! This grants an additional 4% stat bonus.",
     "item_lore", None),
    # узкий шаблон побеждает общий «Item sold to {x}»
    ("Item sold to SampleNicky for a marvelous 1,250 coins, gg!",
     "item_lore", "Предмет продан SampleNicky за целых 1,250 монет, gg!"),
    ("Item sold to Bob", "item_lore", "Продано: Bob"),
    # числа и имена — каждый вид по своему порядку
    ("Automatically compacts 160x Bone from your sacks into 1x Enchanted Bone.",
     "item_lore", "Автоматически сжимает 160x Bone из мешков в 1x Enchanted Bone."),
    ("Player: [MVP+] Skyshadow Mode: Ⓑ Bingo", "item_lore", "Игрок: [MVP+] Skyshadow Режим: Ⓑ Bingo"),
    ("Player: two words Mode: Ⓑ Bingo", "item_lore", None),
    # область: шаблон описаний не трогает чат
    ("Item sold to Bob", "chat", None),
]


def feed_line(*fields: str) -> str:
    return SEP.join(f.replace("\n", " ").replace(SEP, " ") for f in fields)


def run_java(templates, sources):
    javac, java = find_java("javac"), find_java("java")
    if not javac or not java:
        print("не нашёл javac/java — а без них логику проверять нечем")
        return None
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / "TemplateRun.java").write_text(RUNNER, encoding="utf-8")
        build = subprocess.run(
            [javac, "-encoding", "UTF-8", "-d", str(work), str(SRC), str(work / "TemplateRun.java")],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if build.returncode != 0:
            print("Java не собрала ParagraphTemplates:\n" + build.stderr.strip()[:2000])
            return None
        feed = work / "feed.txt"
        lines = [feed_line("T", k, v, ",".join(sorted(o)) if o else "") for k, v, o in templates]
        lines += [feed_line("S", s, o or "") for s, o in sources]
        feed.write_text("\n".join(lines), encoding="utf-8")
        result = work / "out.txt"
        done = subprocess.run([java, "-cp", str(work), "TemplateRun", str(feed), str(result)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode != 0:
            print("Java упала:\n" + done.stderr.strip()[:2000])
            return None
        rows = result.read_text(encoding="utf-8").split("\n")
    marks = [r.split(SEP, 1)[1] for r in rows if r.startswith("T" + SEP)]
    found = [r.split(SEP, 1)[1] for r in rows if r.startswith("S" + SEP)]
    timing = [r.split(SEP) for r in rows if r.startswith("N" + SEP)]
    run_java.timing = (int(timing[0][1]), int(timing[0][2])) if timing else (0, 0)
    return marks, [None if f == NONE else f for f in found]


def python_side(templates, sources):
    index = pt.Index()
    marks = []
    for key, value, only in templates:
        t = pt.compile_template(key, value, only)
        marks.append("rejected" if t is None else "ok")
        if t is not None:
            index.add(t)
    index.seal()
    return marks, [index.lookup(s, o) for s, o in sources]


def live_templates():
    """Шаблоны настоящих словарей (обычный режим) в порядке загрузки мода."""
    index = pt.Index.from_packs()
    return [(t.key, t.value, t.only) for t in index.by_key.values()], index.rejected


def corpus_sources(limit: int | None = None):
    """Абзацы корпуса, как их видит мод: вместо {n} — настоящие числа."""
    if not CORPUS.exists():
        return []
    paras = json.loads(CORPUS.read_text(encoding="utf-8")).get("paragraphs") or []
    out = []
    for i, p in enumerate(paras[:limit] if limit else paras):
        text = p.get("text") or ""
        if "{s}" in text or "{x}" in text:
            continue
        counter = iter(range(2, 10_000))
        out.append((re.sub(r"\{n\}", lambda _m: str(next(counter)), text), "item_lore"))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    problems = 0

    # 1. подсадка
    plant_t = [(k, v, {o}) for k, v, o in PLANT_TEMPLATES]
    plant_s = [(s, o) for s, o, _ in PLANT_SOURCES]
    java = run_java(plant_t, plant_s)
    if java is None:
        return 1
    py = python_side(plant_t, plant_s)
    for side, (marks, found) in (("Java", java), ("Python", py)):
        for (key, _v, _o), mark in zip(PLANT_TEMPLATES, marks):
            want = "rejected" if key in PLANT_REJECTED else "ok"
            if mark != want:
                problems += 1
                print(f"  ПОДСАДКА {side}: шаблон {key!r} — {mark}, ждали {want}")
        for (source, origin, want), got in zip(PLANT_SOURCES, found):
            if got != want:
                problems += 1
                print(f"  ПОДСАДКА {side}: {source[:60]!r} [{origin}] → {got!r}, ждали {want!r}")
    if not problems:
        print(f"подсадка: {len(PLANT_TEMPLATES)} шаблонов и {len(PLANT_SOURCES)} абзацев "
              f"обоих краёв — Java и Python ответили как ждали")

    # 2. настоящие словари на всём корпусе
    templates, rejected = live_templates()
    sources = corpus_sources()
    java = run_java(templates, sources)
    if java is None:
        return 1
    py = python_side(templates, sources)
    if java[0] != py[0]:
        diff = [k for (k, _v, _o), a, b in zip(templates, java[0], py[0]) if a != b]
        problems += len(diff)
        print(f"  РАЗОШЛИСЬ при сборке шаблонов: {len(diff)}", diff[:5])
    mismatch = [(s, a, b) for (s, _o), a, b in zip(sources, java[1], py[1]) if a != b]
    hits = sum(1 for f in java[1] if f is not None)
    print(f"словари: шаблонов {len(templates)}; абзацев корпуса {len(sources)}; "
          f"закрыто шаблонами {hits}; Java и Python разошлись: {len(mismatch)}")
    asked, spent = run_java.timing
    if asked:
        # ⚠️ Каждый абзац корпуса — новый текст, значит это ХОЛОДНЫЙ путь
        # (промах кэша). Повторный показ той же подсказки берёт ответ из кэша.
        per = spent / asked / 1000
        print(f"поиск по шаблонам (Java, холодный): {per:.1f} мкс на абзац, "
              f"{len(templates)} шаблонов")
        if per > SLOW_US:
            problems += 1
            print(f"  МЕДЛЕННО: больше {SLOW_US} мкс — подсказка из 10 абзацев "
                  f"впервые обойдётся в {per * 10 / 1000:.2f} мс кадра")
    for s, a, b in mismatch[:10]:
        print(f"    {s[:70]!r}\n      Java:   {a!r}\n      Python: {b!r}")
    problems += len(mismatch)

    # 3. отбракованные загрузкой — мёртвые записи
    if rejected:
        problems += len(rejected)
        print(f"  ШАБЛОНЫ ОТБРАКОВАНЫ (мод их не загрузит): {len(rejected)}")
        for name in rejected[:10]:
            print("    ", name[:120])

    print(f"\nитого замечаний: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
