# -*- coding: utf-8 -*-
"""
Какие ПРАВИЛА словарей дают смесь языков — замер по ВСЕМ известным строкам.

    python tools/rule_mix.py                 таблица правил-виновников (≈ несколько минут)
    python tools/rule_mix.py --show 6        с примерами строк
    python tools/rule_mix.py --rule "^(.+) Collection$"   все строки одного правила
    python tools/rule_mix.py --pack 40-lore.json          только правила одного словаря
    python tools/rule_mix.py --try FILE      примерка сужения правил: ДО/ПОСЛЕ, файлы словарей не трогает
    python tools/rule_mix.py --selftest

Файл примерки — список `[{"pack": "40-lore.json", "old": "<шаблон>", "new": "<шаблон>"}]`
(необязательное `"r"` — новая замена; `"new": null` — правило убрать). Правила меняются
В ПАМЯТИ, и по всем строкам, которые брал старый шаблон, печатается, что стало. Главная
строка отчёта — «было по-русски -> английская строка»: это ПОТЕРЯ, её быть не должно.

⚠️ ЗАЧЕМ ОТДЕЛЬНО ОТ РЕВИЗИИ ЭКРАНА. `screen_audit.py` смотрит ЖДУЩИЕ абзацы, а
правило с широким захватом («^(.+) Collection$» → «Коллекция $1») портит любую
строку с тем же хвостом: «View all your Cobblestone Collection» → «Коллекция
View all your Cobblestone». Обычно такая строка закрыта переводом абзаца, и
мусор вылезает, только когда абзац не совпал, — в ревизии это 6 показов, по всем
подсказкам 28 тысяч (13.12). Здесь единица счёта — ПРАВИЛО: сколько строк оно
берёт, сколько из них выходит чисто и сколько смесью.

Что считаем: для каждой известной строки (строки абзацев корпуса с показами,
строки очереди с их областью) — кто её возьмёт в порядке движка
(`status.rule_hit`: точная запись и шаблон раньше правил), что выйдет
(`status.lookup`) и осталась ли в выдаче английская проза
(`screen_audit.prose_left` — тот же признак, что у ревизии).

Режим — обычный: режимные словари (`"group": "full"`) не грузятся.
Итог — `data/work/rule_mix.json`.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import protected  # noqa: E402
import screen_audit as sa  # noqa: E402
import status  # noqa: E402

CORPUS = ROOT / "data/work/paragraphs.json"
QUEUE = ROOT / "data/work/from_game.json"
OUT = ROOT / "data/work/rule_mix.json"
AREAS = frozenset({"item_lore", "item_name", "chat", "menu_title", "screen", "name_tag", "tab",
                   "scoreboard", "action_bar", "boss_bar", "title"})
SEEN = re.compile(r"встречается (\d+)x")
CODES = re.compile("§.")
WORDS = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def known_lines() -> dict[str, tuple[int, str]]:
    """строка -> (показы, область). Строки абзацев — `item_lore`; у очереди область своя."""
    shows: dict[str, int] = collections.Counter()
    area: dict[str, str] = {}
    for para in json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]:
        for raw in para.get("lines") or []:
            line = str(raw).strip()
            if line:
                shows[line] += para.get("count") or 0
                area.setdefault(line, "item_lore")
    queue = json.loads(QUEUE.read_text(encoding="utf-8"))
    contexts = queue.get("_contexts") or {}
    for line in queue.get("exact") or {}:
        hint = str(contexts.get(line, ""))
        origin = hint.split(",")[0].strip()
        if line not in area:
            area[line] = origin if origin in AREAS else "item_lore"
            seen = SEEN.search(hint)
            shows[line] = int(seen.group(1)) if seen else 0
    return {line: (shows[line], area[line]) for line in area}


def judge(line: str, origin: str, dic, index):
    """(правило, выдача, английские слова) — либо None, если строку берёт не правило."""
    rule, match = status.rule_hit(line, dic, origin)
    if rule is None or match is None:
        return None
    got = status.lookup(line, dic, origin=origin)
    if not got or got[1] != rule.where:
        return None                     # точная запись или шаблон раньше правила
    text = CODES.sub("", str(got[0]))
    if text.strip() == line.strip():
        return rule, text, [], False    # правило ничего не изменило — не смесь
    left = sa.prose_left(line, text, index)
    # ⚠️ НИК В ЗАХВАТЕ — НЕ ПРОЗА. «by coolplayer» → «— coolplayer»: слово строчное и английское,
    # но это данные. Признак: каждое оставшееся слово пришло из захвата БЕЗ пробела (одно слово).
    single = {w for g in match.groups() if g and " " not in g.strip() for w in WORDS.findall(g)}
    return rule, text, left, bool(left) and all(w in single for w in left)


def measure(lines: dict[str, tuple[int, str]], only_pack: str | None = None, tick: bool = True) -> dict:
    dic = status.Dictionaries()
    index = protected.mode_name_index()
    rules: dict[tuple[str, str], dict] = {}
    started = time.time()
    for n, (line, (shows, origin)) in enumerate(lines.items(), 1):
        if tick and n % 20000 == 0:
            print(f"  … {n} из {len(lines)} строк, {time.time() - started:.0f} с", flush=True)
        if line in dic.exact:
            continue
        verdict = judge(line, origin, dic, index)
        if verdict is None:
            continue
        rule, text, left, token = verdict
        if only_pack and rule.where != only_pack:
            continue
        row = rules.setdefault((rule.where, rule.pattern.pattern), {
            "pack": rule.where, "pattern": rule.pattern.pattern, "replacement": rule.replacement,
            "tg": bool(rule.tg), "clean": 0, "clean_shows": 0, "mix": 0, "mix_shows": 0,
            "token": 0, "token_shows": 0, "mix_examples": [], "clean_examples": [], "token_examples": []})
        kind = "token" if token else "mix" if left else "clean"
        row[kind] += 1
        row[kind + "_shows"] += shows
        row[kind + "_examples"].append((shows, line, text, " ".join(left)))
    for row in rules.values():
        for kind in ("mix_examples", "clean_examples", "token_examples"):
            row[kind] = sorted(row[kind], key=lambda e: (-e[0], e[1]))[:40 if kind == "mix_examples" else 8]
    return rules


def try_on(path: Path, show: int) -> int:
    """Примерка: меняем правила в памяти и сравниваем выдачу ДО и ПОСЛЕ."""
    changes = json.loads(path.read_text(encoding="utf-8"))
    olds = [re.compile(c["old"]) for c in changes]
    lines = {line: v for line, v in known_lines().items()
             if any(rx.fullmatch(probe) for probe in dict.fromkeys([line, *status.probes(line)]) for rx in olds)}
    dic = status.Dictionaries()
    index = protected.mode_name_index()

    def outcome() -> dict:
        out = {}
        for line, (_shows, origin) in lines.items():
            got = status.lookup(line, dic, origin=origin)
            text = None if not got else CODES.sub("", str(got[0]))
            if text is not None and text.strip() == line.strip():
                text = None
            out[line] = (text, bool(text) and bool(sa.prose_left(line, text, index)))
        return out

    before = outcome()
    swapped = 0
    for i in range(len(dic.rules) - 1, -1, -1):
        rule = dic.rules[i]
        for change in changes:
            if rule.where == change["pack"] and rule.pattern.pattern == change["old"]:
                swapped += 1
                if change.get("new") is None:
                    del dic.rules[i]
                else:
                    dic.rules[i] = rule._replace(pattern=re.compile(change["new"]),
                                                 replacement=change.get("r", rule.replacement),
                                                 anchor=status.anchor_of(change["new"]))
    if swapped != len(changes):
        print(f"⚠️ правил в примерке {len(changes)}, найдено в словарях {swapped} — шаблон «old» должен совпадать буква в букву")
    after = outcome()
    kinds = collections.defaultdict(list)
    for line, (shows, _origin) in lines.items():
        (b, bm), (a, am) = before[line], after[line]
        if b == a:
            kind = "без изменений: смесь ОСТАЛАСЬ" if bm else "без изменений"
        elif a is None:
            kind = "смесь -> английская строка" if bm else "ПОТЕРЯ: было по-русски -> английская строка"
        elif am:
            kind = "другой вывод, смесь"
        else:
            kind = "смесь -> чисто" if bm else "другой вывод, чисто"
        kinds[kind].append((shows, line, b, a))
    vis = lambda s: re.sub("[\ue000-\uf8ff]", "◆", str(s))
    print(f"правил: {swapped}; строк под старыми шаблонами: {len(lines)}")
    for kind, rows in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
        print(f"\n{kind}: {len(rows)} строк, {sum(r[0] for r in rows)} показов")
        many = max(show, 8) if kind.startswith("ПОТЕРЯ") else show
        for shows, line, b, a in sorted(rows, key=lambda r: (-r[0], r[1]))[:many]:
            print(f"   {shows:6d} {vis(line)[:54]!r}: {vis(b)[:50]!r} -> {vis(a)[:50]!r}")
    lost = len(kinds.get("ПОТЕРЯ: было по-русски -> английская строка", []))
    print(f"\nПРИМЕРКА: словари не тронуты. Потерь: {lost}")
    return 1 if lost else 0


def selftest() -> int:
    """Подсадка: правило с перестановкой слов обязано выйти виновником, чистое — нет."""
    dic = status.Dictionaries()
    index = protected.mode_name_index()
    bad = 0
    cases = [
        # строка, область, ждём ли смесь (None — строку вообще не должно брать правило)
        ("Wheat Collection", "item_lore", False),
        ("Requires Combat Skill 12", "item_lore", False),
    ]
    for line, origin, want_mix in cases:
        verdict = judge(line, origin, dic, index)
        got = None if verdict is None else bool(verdict[2]) and not verdict[3]
        if verdict is not None and got != want_mix:
            print(f"  ПОДСАДКА НЕ СОШЛАСЬ: {line!r}: смесь={got}, ждали {want_mix} ({verdict[1]!r})")
            bad += 1
    # собственное правило с широким захватом и перестановкой: обязано дать смесь
    fake = status.Rule(re.compile(r"^(.+) Zzqx$"), "Проверка $1", "selftest.json", False)
    dic.rules.insert(0, fake)
    # «coolplayer Zzqx» — одно строчное слово в захвате: ник, а не смесь
    for line, want in (("View all your Zzqx", True), ("Wheat Zzqx", False), ("coolplayer Zzqx", False)):
        verdict = judge(line, "item_lore", dic, index)
        got = None if verdict is None else bool(verdict[2]) and not verdict[3]
        if got != want:
            print(f"  ПОДСАДКА НЕ СОШЛАСЬ: {line!r}: смесь={got}, ждали {want}")
            bad += 1
    print(f"подсадка: {'сошлась' if not bad else 'НЕ СОШЛАСЬ: ' + str(bad)}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=int, default=0, help="сколько примеров смеси печатать на правило")
    ap.add_argument("--rule", help="показать все строки одного правила (шаблон целиком)")
    ap.add_argument("--pack", help="только правила этого словаря")
    ap.add_argument("--limit", type=int, default=0, help="взять первые N строк (проба скорости)")
    ap.add_argument("--top", type=int, default=40, help="сколько правил в таблице")
    ap.add_argument("--try", dest="try_file", help="файл примерки сужения правил")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.try_file:
        return try_on(Path(args.try_file), args.show or 6)

    lines = known_lines()
    if args.limit:
        lines = dict(list(lines.items())[:args.limit])
    print(f"известных строк: {len(lines)}")
    rules = measure(lines, only_pack=args.pack)
    rows = sorted(rules.values(), key=lambda r: (-r["mix_shows"], -r["mix"]))
    vis = lambda s: re.sub("[-]", "◆", str(s))

    if args.rule:
        row = rules.get(next((k for k in rules if k[1] == args.rule), None))
        if not row:
            print("такое правило не взяло ни одной строки")
            return 0
        print(f"{row['pack']}: {row['pattern']} -> {row['replacement']}")
        print(f"  чисто {row['clean']} строк ({row['clean_shows']} показов), смесь {row['mix']} ({row['mix_shows']}), "
              f"одно слово в захвате {row['token']} ({row['token_shows']})")
        for kind in ("mix_examples", "token_examples", "clean_examples"):
            print({"mix_examples": "  СМЕСЬ:", "token_examples": "  одно слово в захвате (ник, имя):", "clean_examples": "  чисто:"}[kind])
            for shows, line, text, left in row[kind]:
                print(f"    {shows:6d} {vis(line)[:60]!r} -> {vis(text)[:60]!r}" + (f"   [{left}]" if left else ""))
        return 0

    guilty = [r for r in rows if r["mix"]]
    print(f"\nправил, взявших хоть одну строку: {len(rows)}; из них дают смесь: {len(guilty)}")
    print(f"строк-смесей: {sum(r['mix'] for r in guilty)}, показов: {sum(r['mix_shows'] for r in guilty)}\n")
    print(f"  {'смесь: строк/показов':>22}  {'чисто: строк/показов':>22}  словарь и правило")
    for row in guilty[:args.top]:
        print(f"  {row['mix']:8d} / {row['mix_shows']:<11d}  {row['clean']:8d} / {row['clean_shows']:<11d}  "
              f"{row['pack']}: {row['pattern'][:70]}  ->  {vis(row['replacement'])[:40]}")
        for shows, line, text, left in row["mix_examples"][:args.show]:
            print(f"        {shows:6d} {vis(line)[:56]!r} -> {vis(text)[:56]!r}  [{left}]")
    if not (args.limit or args.pack):
        OUT.write_text(json.dumps({"lines": len(lines), "rules": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nитог записан: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
