# -*- coding: utf-8 -*-
"""Ждущие абзацы ПО СЛОЯМ: сколько из них настоящая работа, а сколько — данные.

    python tools/layer_paragraphs.py              раскладка и примеры
    python tools/layer_paragraphs.py --show 12    больше примеров на слой
    python tools/layer_paragraphs.py --out FILE   ключи по слоям в json (для ручных пачек)

Только читает. Зачем: число «ждут перевода» из `refresh.pending` — размер
данных, а не работа (правило проекта; 12.12 «$593» оказались ~$35–70).
Раскладывали уже трижды временными скриптами (12.12, 19.10, 13.12) — теперь
это инструмент.

Слои — по порядку, первый подошедший забирает абзац:
  1. «русский построчно» — КАЖДАЯ строка переводится словарями строк
     (`gen_paragraph_templates.LineCover`: та же проверка, что у генератора
     шаблонов) либо состоит из одних имён, чисел и значков. На экране уже
     русское; абзацный перевод — улучшение, не дыра.
  2. «данные» — класс `mark_data_paragraphs` (история Bazaar, списки, даты…),
     но с непокрытой строкой: это подписи для словаря строк, не абзац.
  3. «семья с переводом» — в семье (`gen_paragraph_templates.family`) есть
     переведённый член, а шаблон не вышел (не имя, жадный, отбракован).
  4. «семья без перевода» — 2+ ждущих члена: хватит ОДНОГО представителя,
     дальше генератор шаблонов (если меняется имя).
  5. «одиночки» — уникальный текст: настоящая работа.
Цена — по ставке прогона 13.12 (Opus 5.5, Batch): $9.78 за 6 048 абзацев,
пересчёт по длине текста.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

CORPUS = ROOT / "data" / "work" / "paragraphs.json"
# прогон 13.12: абзацев переведено 6 048 за $9.78 (notes/translation-workflow.md)
PRICE_PER_PARAGRAPH = 9.78 / 6048

LAYERS = ("русский построчно", "данные", "семья с переводом", "семья без перевода", "одиночки")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=int, default=6)
    ap.add_argument("--out", help="записать ключи по слоям в json")
    args = ap.parse_args()

    import para_templates
    import status
    from gen_paragraph_templates import LineCover, family
    from mark_data_paragraphs import NUM, SEPARATOR, classify, covered, only_names

    paragraphs = json.loads(CORPUS.read_text(encoding="utf-8"))["paragraphs"]
    index = para_templates.shipped()
    waiting = [p for p in paragraphs
               if not p.get("ru") and not p.get("nothing") and not para_templates.closes(p, index)]
    print(f"ждут перевода (как refresh.pending): {len(waiting)}")

    translated_families = {family(p["text"]) for p in paragraphs if p.get("ru")}
    waiting_families = collections.Counter(family(p["text"]) for p in waiting)
    avg_bought = sum(len(p["text"]) for p in paragraphs if p.get("ru")) / max(
        1, sum(1 for p in paragraphs if p.get("ru")))

    cover = LineCover()
    dic = status.Dictionaries()
    layer_of: dict[int, str] = {}
    def closed_by_lines(p: dict) -> bool:
        """Каждая строка либо переводится построчно, либо в ней одни имена, числа и значки.

        15.12: `LineCover` требует перевода у КАЖДОЙ строки, и абзац «Hunter» / «Grants +5 Speed
        Cap.» уходил в «семьи»: имя способности не переводится по решению, а вторая строка на
        экране уже русская. Такой абзац — не работа.
        """
        seen = False
        for raw in p.get("lines") or []:
            line = str(raw).strip()
            if not line or NUM.fullmatch(line.replace("{n}", "0")) or SEPARATOR.fullmatch(line):
                continue
            seen = True
            if not (covered(line, dic) or only_names(line)):
                return False
        return seen

    for p in waiting:
        if cover(p) or closed_by_lines(p):
            layer_of[id(p)] = LAYERS[0]
            continue
        name, _left = classify(p, dic)
        if name is not None:
            layer_of[id(p)] = LAYERS[1]
            continue
        fam = family(p["text"])
        if fam in translated_families:
            layer_of[id(p)] = LAYERS[2]
        elif waiting_families[fam] >= 2:
            layer_of[id(p)] = LAYERS[3]
        else:
            layer_of[id(p)] = LAYERS[4]

    by = collections.defaultdict(list)
    for p in waiting:
        by[layer_of[id(p)]].append(p)
    print(f"\n{'слой':22s} {'абзацев':>8s} {'показов':>9s} {'знаков':>9s}  цена всех")
    for name in LAYERS:
        rows = by[name]
        chars = sum(len(p["text"]) for p in rows)
        cost = len(rows) * PRICE_PER_PARAGRAPH * (chars / max(1, len(rows))) / avg_bought if rows else 0
        print(f"{name:22s} {len(rows):8d} {sum(p.get('count') or 0 for p in rows):9d} {chars:9d}  ${cost:.2f}")

    # семьи без перевода: сколько представителей купить
    fam_rows = collections.defaultdict(list)
    for p in by[LAYERS[3]]:
        fam_rows[family(p["text"])].append(p)
    heads = [max(rows, key=lambda r: r.get("count") or 0) for rows in fam_rows.values()]
    chars = sum(len(p["text"]) for p in heads)
    print(f"\nсемей без перевода: {len(fam_rows)} (членов {len(by[LAYERS[3]])}); "
          f"по ОДНОМУ представителю — ${len(heads) * PRICE_PER_PARAGRAPH * (chars / max(1, len(heads))) / avg_bought:.2f}")
    sizes = collections.Counter(min(len(v), 20) for v in fam_rows.values())
    print("  размеры семей (20 = 20+):", dict(sorted(sizes.items())))

    for name in LAYERS:
        rows = sorted(by[name], key=lambda r: -(r.get("count") or 0))
        print(f"\n== {name}: верхушка по показам")
        for p in rows[: args.show]:
            print(f"  {p.get('count') or 0:6d}  {p['text'][:110]}")
    print(f"\n== семьи без перевода: крупнейшие")
    for fam, rows in sorted(fam_rows.items(), key=lambda kv: -len(kv[1]))[: args.show]:
        print(f"  {len(rows):5d} чл., {sum(r.get('count') or 0 for r in rows):6d} пок.  {rows[0]['text'][:95]}")

    # одиночки по показам: где верхушка
    single = sorted(by[LAYERS[4]], key=lambda r: -(r.get("count") or 0))
    for limit in (100, 10, 3, 1):
        n = sum(1 for p in single if (p.get("count") or 0) >= limit)
        print(f"одиночек с {limit}+ показами: {n}")

    if args.out:
        Path(args.out).write_text(json.dumps(
            {name: [p["text"] for p in by[name]] for name in LAYERS}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print("ключи по слоям —", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
