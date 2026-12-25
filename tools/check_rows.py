# -*- coding: utf-8 -*-
"""
ПЕРЕВОД АБЗАЦА ПО РЯДАМ — сторож: механика мода (настоящая Java) и словарь записей.

    python tools/check_rows.py

Зачем (20.12, версия 0.2.42). Запись «по рядам» (`core/RowLayout.java`) говорит моду, где у
абзаца ряды, и каждый переносится сам. Ошибка тут не выглядит ошибкой: текст верный, а на экране
либо ряды снова слиплись (запись молча не применилась), либо встал чужой текст (запись перебила
режим full или свежую правку словаря). Поэтому проверяется ВЫВОД, на оба края:

  механика (подсадка, свои абзацы «Zzzrows…», пробный словарь):
    * ряды остаются рядами, пустой ряд остаётся как пришёл;
    * перечень «⇨», который мод без записи не клеит и не режет, по записи переводится;
    * числа из абзаца встают в дырки рядов;
    * размеры не легли на строки — запись НЕ применяется, вывод прежний;
    * запись не является разрезом победившего перевода — НЕ применяется;
    * испорченное значение (нет размеров, рядов не столько) — НЕ применяется;
  словарь (`99-paragraph-rows.json` и режимный `88-full-paragraph-rows.json`, если они есть):
    * ключ — пометка + ключ абзаца корпуса из двух и более строк, без {s} и {x};
    * размеры ложатся на строки корпуса, рядов столько же, сколько размеров;
    * дырок {n} в рядах столько же, сколько в ключе;
    * где у абзаца есть обычный перевод — запись его разрез (то же правило, что в моде);
    * настоящий мод на каждом абзаце словаря даёт ровно эти ряды;
  секции зачарований (`97-enchant-sections.json` и режимный `87-…`, записи `gen_enchant_sections.py`):
    * у записи по рядам есть обычная запись того же ключа, и ряды — её разрез;
    * размеров столько же, сколько рядов, вместе они дают все слова ключа;
    * в каждом ряду дырок {n} столько же, сколько в его словах ключа;
    * настоящий мод даёт эти ряды и одной секцией, и рядом с соседним зачарованием.

В круге `refresh.py`. Нужны собранные классы (`versions/26.2/build/classes`).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import paragraph_layout as pl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"
PACK = PACKS / "99-paragraph-rows.json"
FULL_PACK = PACKS / "88-full-paragraph-rows.json"       # то же для режима полного перевода, словарь местный
SECTIONS = ("97-enchant-sections.json", "87-full-enchant-sections.json")
CORPUS = ROOT / "data" / "work" / "paragraphs.json"

PREFIX = "\u23ce"          # RowLayout.PREFIX
SEC = re.compile("§.")
HOLE = re.compile(r"\{n\}")


def tokens(line: str) -> int:
    """Слова строки — как `RowLayout.tokens`."""
    return len(str(line).split())


def parse(value: str) -> tuple[list[int], list[str]] | None:
    """Размеры и ряды — как `RowLayout.parse`."""
    head, sep, rest = value.partition("\n")
    if not sep:
        return None
    sizes = head.split(",")
    if len(sizes) < 2 or not all(s.strip().isdigit() and 0 < len(s.strip()) <= 4 and int(s) >= 1 for s in sizes):
        return None
    raw = [p.strip() for p in rest.split("\n")]
    if len(raw) != len(sizes):
        return None
    # «=текст» — ряд оставить как пришёл; текст — как ряд стоит в целом переводе (для сверки)
    return [int(s) for s in sizes], raw


def kept(part: str) -> bool:
    return not part or part.startswith("=")


def text_of(part: str) -> str:
    return part[1:].strip() if part.startswith("=") else part


def holes_in_value(value: str) -> int:
    """Дырки {n} значения — вместе с теми, что стоят за «=» у пропущенных рядов."""
    return len(HOLE.findall(value.partition("\n")[2]))


def group(line_tokens: list[int], sizes: list[int]) -> list[int] | None:
    """Номер строки за последней строкой каждого ряда — как `RowLayout.group`."""
    ends, line = [], 0
    for size in sizes:
        left = size
        while left > 0 and line < len(line_tokens):
            left -= line_tokens[line]
            line += 1
        if left != 0:
            return None
        ends.append(line)
    if any(line_tokens[line:]):
        return None
    return ends


def flat(text: str) -> str:
    return " ".join(SEC.sub("", text).split())


KEY = re.compile(r"@[a-z_.]+[a-z_]")


def same(want: str, got: str) -> bool:
    """Ряд совпал. «@ключ» клиента в ожидаемом мод разворачивает в название — на его месте любое слово."""
    if KEY.search(want) is None:
        return want == got
    pattern = "".join(".+?" if i % 2 else re.escape(piece) for i, piece in enumerate(re.split("(" + KEY.pattern + ")", want)))
    return re.fullmatch(pattern, got) is not None


def cut_of(whole: str, parts: list[str]) -> bool:
    """Ряды дословно и по порядку стоят в целом переводе — как `RowLayout.cutOf`."""
    text, at = flat(whole), 0
    for part in parts:
        piece = flat(text_of(part))
        if not piece:
            continue
        found = text.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return True


def entry(sizes: list[int], parts: list[str]) -> str:
    return ",".join(str(s) for s in sizes) + "\n" + "\n".join(parts)


# --- механика: (название, строки, словарь, что обязано выйти) ---
ROWS = ["Zzzrows you have missed some rewards", "from the previous events!", "Zzzrows Flask x16", "Zzzrows Ticket x4"]
ROWS_KEY = " ".join(ROWS)
PROSE_RU = "Zzzrows: ты пропустил некоторые награды прошлых событий!"
WHOLE_RU = PROSE_RU + " Zzzrows Flask x16 Zzzrows Ticket x4"
LIST = ["Zzzrows things to do:", "⇨ Help out the first one", "⇨ Talk to the second one of them all"]
LIST_KEY = " ".join(LIST)
NUMS = ["Zzzrows limit is 25 points for every run", "Zzzrows cost: 1,250 coins"]
NUMS_KEY = "Zzzrows limit is {n} points for every run Zzzrows cost: {n} coins"

MECHANICS = [
    ("ряды остаются рядами, пустой ряд — как пришёл", ROWS,
     {PREFIX + ROWS_KEY: entry([10, 3, 3], [PROSE_RU, "=", "="])},
     [PROSE_RU, "Zzzrows Flask x16", "Zzzrows Ticket x4"]),
    ("обычный перевод есть, запись — его разрез: применяется", ROWS,
     {ROWS_KEY: WHOLE_RU, PREFIX + ROWS_KEY: entry([10, 3, 3], [PROSE_RU, "Zzzrows Flask x16", "Zzzrows Ticket x4"])},
     [PROSE_RU, "Zzzrows Flask x16", "Zzzrows Ticket x4"]),
    ("перечень «⇨» по записи переводится (без неё мод его не трогает)", LIST,
     {PREFIX + LIST_KEY: entry([4, 6, 9], ["Zzzrows чем заняться:", "⇨ Помоги первому", "⇨ Поговори со вторым из них"])},
     ["Zzzrows чем заняться:", "⇨ Помоги первому", "⇨ Поговори со вторым из них"]),
    ("числа абзаца встают в дырки рядов", NUMS,
     {PREFIX + NUMS_KEY: entry([8, 4], ["Zzzrows лимит: {n} очков за забег", "Zzzrows цена: {n} монет"])},
     ["Zzzrows лимит: 25 очков за забег", "Zzzrows цена: 1,250 монет"]),
    ("оставленный ряд с числом не сдвигает числа следующего («=…{n}…»)", NUMS,
     {PREFIX + NUMS_KEY: entry([8, 4], ["=Zzzrows лимит {n}", "Zzzrows цена: {n} монет"])},
     ["Zzzrows limit is 25 points for every run", "Zzzrows цена: 1,250 монет"]),
    ("все ряды оставлены — абзац не клеится, обычный перевод не применяется", ROWS,
     {ROWS_KEY: PROSE_RU + " Zzzrows Flask x16 Zzzrows Ticket x4",
      PREFIX + ROWS_KEY: entry([10, 3, 3], ["=" + PROSE_RU, "=Zzzrows Flask x16", "=Zzzrows Ticket x4"])},
     ROWS),
    ("оставленный ряд расходится с победившим переводом — запись не применяется", ROWS,
     {ROWS_KEY: PROSE_RU + " Zzzrows Flask x16 Zzzrows Ticket x4",
      PREFIX + ROWS_KEY: entry([10, 3, 3], ["=Zzzrows СТАРЫЙ текст ряда", "=Zzzrows Flask x16", "=Zzzrows Ticket x4"])},
     None),
    # --- обратный край: запись НЕ применяется, вывод как без неё ---
    ("размеры не легли на строки — не применяется", ROWS,
     {PREFIX + ROWS_KEY: entry([9, 4, 3], [PROSE_RU, "", ""])},
     ROWS),
    ("слов в записи меньше, чем в абзаце, — не применяется", ROWS,
     {PREFIX + ROWS_KEY: entry([10, 3], [PROSE_RU, ""])},
     ROWS),
    ("запись — не разрез победившего перевода (режим full, свежая правка) — идёт обычный перевод",
     ["Zzzrows gives a bonus.", "Zzzrows also makes the island a bit nicer to live on."],
     {"Zzzrows gives a bonus. Zzzrows also makes the island a bit nicer to live on.":
          "Zzzrows даёт бонус. С Zzzrows на острове жить немного приятнее, чем было.",
      PREFIX + "Zzzrows gives a bonus. Zzzrows also makes the island a bit nicer to live on.":
          entry([4, 11], ["Zzzrows даёт СТАРЫЙ бонус.", "С Zzzrows на острове жить приятнее."])},
     None),
    ("значение без размеров — не применяется", ROWS,
     {PREFIX + ROWS_KEY: PROSE_RU + "\n\n"},
     ROWS),
    ("рядов не столько, сколько размеров, — не применяется", ROWS,
     {PREFIX + ROWS_KEY: entry([10, 3, 3], [PROSE_RU, ""])},
     ROWS),
]


def switch() -> int:
    """Выключатель `RuConfig.paragraphRows`: с ним запись не применяется вовсе (оба края)."""
    cases = [{"text": ROWS_KEY, "lines": ROWS, "ru": "", "item": ""}]
    probe = {ROWS_KEY: WHOLE_RU, PREFIX + ROWS_KEY: entry([10, 3, 3], [PROSE_RU, "=Zzzrows Flask x16", "=Zzzrows Ticket x4"])}
    on = pl.lay_out(cases, probe, with_rows=True)
    off = pl.lay_out(cases, probe, with_rows=False)
    if on is None or off is None:
        return 1
    with_rows = [flat(x) for x in on[0][0]]
    without = [flat(x) for x in off[0][0]]
    # с записью имя стоит своей строкой; без неё перевод тот же, но ряды слиты переносом
    good = ("Zzzrows Flask x16" in with_rows and "Zzzrows Flask x16" not in without
            and flat(" ".join(without)) == flat(WHOLE_RU))
    print(f"  [{'ok' if good else 'СЛОМАНО'}] выключатель в конфиге: с ним абзац идёт прежним путём")
    if not good:
        print("        с записью :", " / ".join(with_rows))
        print("        без записи:", " / ".join(without))
    return 0 if good else 1


def mechanics() -> int:
    bad = switch()
    for title, lines, probe, want in MECHANICS:
        cases = [{"text": " ".join(lines), "lines": lines, "ru": "", "item": ""}]
        shown = pl.lay_out(cases, probe)
        if shown is None:
            print("  стенд не собрался")
            return 1
        got = [x.strip() for x in shown[0][0]]
        if want is None:
            # обычный перевод: строк не две (перенос свой), но текст — целиком он, без СТАРОГО
            whole = next(v for k, v in probe.items() if not k.startswith(PREFIX))
            ok = flat(" ".join(got)) == flat(pl.fill(whole))
        else:
            ok = flat(" ".join(got)) == flat(" ".join(want)) and all(
                any(flat(row) == flat(w) or flat(row).startswith(flat(w)[:12]) for row in got) for w in want)
            # ряд обязан НАЧИНАТЬ строку: слипшиеся ряды дают тот же текст подряд
            starts = [flat(row) for row in got]
            ok = ok and all(any(s.startswith(flat(w)[:10]) for s in starts) for w in want if w)
        bad += 0 if ok else 1
        print(f"  [{'ok' if ok else 'СЛОМАНО'}] {title}")
        if not ok:
            print("        вышло:", " / ".join(got))
            if want:
                print("        ждали:", " / ".join(want))
    return bad


def dictionary(target: Path = PACK, full: bool = False) -> int:
    """Записи словаря против корпуса и против настоящего мода; `full` — при включённом режиме полного перевода."""
    if not target.exists():
        print(f"  словаря {target.name} ещё нет — проверена только механика")
        return 0
    pack = json.loads(target.read_text(encoding="utf-8"))
    rows = pack.get("paragraphs") or {}
    corpus = {p["text"]: p for p in json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]}
    # целый перевод — тот, что победит в моде: из собранного 96 (у режима — 86), а не из корпуса
    import gen_paragraph_rows
    shipped = gen_paragraph_rows.winning_paragraphs(full)
    problems: list[str] = []
    cases, expect = [], []
    for key, value in rows.items():
        if not key.startswith(PREFIX):
            problems.append(f"ключ без пометки: {key[:70]}")
            continue
        text = key[len(PREFIX):]
        para = corpus.get(text)
        if para is None or len(para.get("lines") or []) < 2:
            problems.append(f"нет такого абзаца в корпусе (2+ строк): {text[:70]}")
            continue
        if "{s}" in text or "{x}" in text:
            problems.append(f"ключ с {{s}}/{{x}} по рядам не делаем: {text[:70]}")
            continue
        parsed = parse(value)
        if parsed is None:
            problems.append(f"значение не разбирается: {text[:70]}")
            continue
        sizes, raw_rows = parsed
        parts = ["" if kept(p) else p for p in raw_rows]
        ends = group([tokens(x) for x in para["lines"]], sizes)
        if ends is None:
            problems.append(f"размеры {sizes} не легли на строки корпуса: {text[:70]}")
            continue
        if len(HOLE.findall(text)) != holes_in_value(value):
            problems.append(f"дырок {{n}} в значении не столько, сколько в ключе: {text[:70]}")
            continue
        raw_parts = value.partition("\n")[2].split("\n")
        shifted = [i for i, ((a, b), raw) in enumerate(zip(zip([0] + ends[:-1], ends), raw_parts))
                   if len(HOLE.findall(raw)) != len(HOLE.findall(" ".join(map(str, para["lines"][a:b]))))]
        if shifted:
            problems.append(f"в ряду {shifted[0] + 1} дырок не столько, сколько в его строках — числа уедут: {text[:70]}")
            continue
        whole = shipped.get(text)
        if full and not whole:
            # в моде победит обычный перевод, а ряды режима ему не разрез: запись мертва
            problems.append(f"у режима нет текста этого абзаца: {text[:70]}")
            continue
        if whole and not cut_of(whole, raw_rows):
            problems.append(f"запись — не разрез {'режимного' if full else 'обычного'} перевода: {text[:70]}")
            continue
        cases.append({"text": text, "lines": para["lines"], "ru": "", "item": para.get("item") or ""})
        expect.append((ends, parts))
    print(f"  {target.name}: записей {len(rows)}; замечаний к данным: {len(problems)}")
    for line in problems[:12]:
        print("     ", line)
    wrong = 0
    if cases:
        shown = pl.lay_out(cases, {}, full=full)
        if shown is None:
            return len(problems) + 1
        for case, (ends, parts), (gray, _gold) in zip(cases, expect, shown):
            got = [flat(x) for x in gray]
            lines = [pl.fill(str(x)) for x in case["lines"]]
            at = 0
            good = True
            for (a, b), part in zip(zip([0] + ends[:-1], ends), parts):
                want = flat(pl.fill(part)) if part else flat(" ".join(lines[a:b]))
                # ряд занимает одну или несколько строк вывода ПОДРЯД, начиная с `at`
                # берём строки вывода, пока ряд не сойдётся (длина с «@ключом» заранее неизвестна)
                taken, joined = at, ""
                while taken < len(got):
                    joined = (joined + " " + got[taken]).strip()
                    taken += 1
                    if same(want, joined) or (KEY.search(want) is None and len(joined) >= len(want)):
                        break
                if not same(want, joined):
                    good = False
                    break
                at = taken
            if not good or at != len(got):
                wrong += 1
                if wrong <= 6:
                    print("      мод дал другое:", case["text"][:90])
                    print("         вышло:", " / ".join(got)[:260])
                    print("         ждали:", " / ".join(flat(pl.fill(p)) if p else "(как пришёл)" for p in parts)[:260])
        print(f"  на настоящем моде проверено {len(cases)}; расхождений: {wrong}")
    return len(problems) + wrong


def section_problem(text: str, value: str, whole: str | None) -> tuple[str | None, list[str], list[str]]:
    """Запись секции по рядам: (что не так, строки ключа по рядам, ряды перевода)."""
    parsed = parse(value)
    if parsed is None:
        return "значение не разбирается", [], []
    sizes, rows = parsed
    words = text.split()
    if sum(sizes) != len(words):
        return f"размеры {sizes} не дают слов ключа ({len(words)})", [], []
    lines, at = [], 0
    for size in sizes:
        lines.append(" ".join(words[at:at + size]))
        at += size
    for number, (line, row) in enumerate(zip(lines, rows), 1):
        if len(HOLE.findall(line)) != len(HOLE.findall(row)):
            return f"в ряду {number} дырок не столько, сколько в его словах", [], []
    if whole is None:
        return "нет обычной записи того же ключа — прежние моды останутся без перевода", [], []
    if not cut_of(whole, rows):
        return "ряды — не разрез обычной записи", [], []
    return None, lines, rows


SECTION_TRAPS = [
    # (что испорчено, ключ, ряды, обычная запись, должна ли быть беда)
    ("всё верно", "Zzzone V Gain {n} coins. {n}k runs to tier up!",
     "2,3,5\n=Zzzone V\n§7Даёт §6{n}§7 монет.\n§8До следующей ступени — {n}k забегов!",
     "Zzzone V§7 Даёт §6{n}§7 монет.§7 §8До следующей ступени — {n}k забегов!", False),
    ("размеры не сходятся со словами", "Zzzone V Gain {n} coins. {n}k runs to tier up!",
     "2,4,5\n=Zzzone V\n§7Даёт §6{n}§7 монет.\n§8До следующей ступени — {n}k забегов!",
     "Zzzone V§7 Даёт §6{n}§7 монет.§7 §8До следующей ступени — {n}k забегов!", True),
    ("число уехало в чужой ряд", "Zzzone V Gain {n} coins. {n}k runs to tier up!",
     "2,3,5\n=Zzzone V\n§7Даёт §6{n}§7 монет, {n}k.\n§8До следующей ступени!",
     "Zzzone V§7 Даёт §6{n}§7 монет, {n}k.§7 §8До следующей ступени!", True),
    ("обычной записи нет", "Zzzone V Gain {n} coins. {n}k runs to tier up!",
     "2,3,5\n=Zzzone V\n§7Даёт §6{n}§7 монет.\n§8До следующей ступени — {n}k забегов!", None, True),
    ("текст рядов разошёлся с обычной записью", "Zzzone V Gain {n} coins. {n}k runs to tier up!",
     "2,3,5\n=Zzzone V\n§7Приносит §6{n}§7 монет.\n§8До следующей ступени — {n}k забегов!",
     "Zzzone V§7 Даёт §6{n}§7 монет.§7 §8До следующей ступени — {n}k забегов!", True),
]


def sections() -> int:
    """Записи по рядам внутри словарей секций: данные и вывод мода, каждый словарь — в своём режиме."""
    bad = 0
    for title, key, value, whole, trouble in SECTION_TRAPS:
        good = (section_problem(key, value, whole)[0] is not None) == trouble
        bad += not good
        print(f"  [{'ok' if good else 'СЛОМАНО'}] подсадка: {title}")
    for name in SECTIONS:
        path = PACKS / name
        if not path.exists():
            continue
        entries = json.loads(path.read_text(encoding="utf-8")).get("paragraphs") or {}
        marked = [k for k in entries if k.startswith(PREFIX)]
        problems, ready = [], []
        for key in marked:
            text = key[len(PREFIX):]
            what, lines, rows = section_problem(text, entries[key], entries.get(text))
            if what:
                problems.append(f"{what}: {text[:90]}")
            else:
                ready.append((lines, rows))
        print(f"  {name}: записей по рядам {len(marked)}, замечаний: {len(problems)}")
        for line in problems[:6]:
            print("     ", line)
        bad += len(problems)
        if not ready:
            continue
        full = name != SECTIONS[0]                  # второй словарь — режима полного перевода
        # одна секция и та же секция рядом с соседним зачарованием: второе идёт через `bySections`
        cases, want = [], []
        for number, (lines, rows) in enumerate(ready):
            # сосед — ДРУГОЕ зачарование: одно и то же дважды на предмете не бывает
            name = lines[0].rsplit(" ", 1)[0]
            mate_lines, mate_rows = next((ready[(number + step) % len(ready)] for step in range(1, len(ready))
                                          if ready[(number + step) % len(ready)][0][0].split()[0] != name.split()[0]),
                                         (lines, rows))
            for case_lines, case_rows in ((lines, rows), (lines + mate_lines, rows + mate_rows)):
                cases.append({"text": " ".join(case_lines), "lines": case_lines, "ru": "", "item": ""})
                want.append((case_lines, case_rows))
        shown = pl.lay_out(cases, {}, full=full)
        if shown is None:
            return bad + 1
        wrong = 0
        for (lines, rows), (_gray, gold) in zip(want, shown):
            # «=» — ряд остаётся строкой сервера: её перевёл бы построчный проход, которого в стенде нет
            must = [flat(pl.fill(line if r.startswith("=") else r)) for line, r in zip(lines, rows)]
            expected = " ".join(must)
            got = [flat(x) for x in gold]
            starts = all(any(row.startswith(piece[:14]) for row in got) for piece in must)
            if flat(" ".join(got)) != expected or not starts:
                wrong += 1
                if wrong <= 4:
                    print("      мод дал другое:", " / ".join(lines)[:120])
                    print("         вышло:", " / ".join(got)[:300])
        print(f"  на настоящем моде проверено {len(cases)} (одна секция и с соседом); расхождений: {wrong}")
        bad += wrong
    return bad


def main() -> int:
    print("=== механика (подсадка, оба края) ===")
    bad = mechanics()
    print("\n=== словарь записей по рядам ===")
    bad += dictionary()
    bad += dictionary(FULL_PACK, full=True)
    print("\n=== секции зачарований по рядам ===")
    bad += sections()
    print(f"\n{'СЛОМАНО: ' + str(bad) if bad else 'СЛОМАНО: 0 — ряды остаются рядами, чужой текст не перебивается'}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
