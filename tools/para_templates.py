# -*- coding: utf-8 -*-
"""
Абзацы-шаблоны с дыркой имени — то же, что `core/ParagraphTemplates.java`.

Зачем копия на Python. Инструментам надо знать, что абзац УЖЕ закрыт
шаблоном семьи: иначе `translate_tooltips` купит его заново, а отчёты
назовут непереведённым. Копия признака — записанная грабля проекта (копии
расходились трижды и молча), поэтому её сверяет с Java сторож
`tools/check_paragraph_templates.py` на всём корпусе.

Дырки ключа: {n} — число, {s} — ник (с рангом), {x} — имя, любой кусок.
Имя подставляется в перевод как есть. Числа и имена раскладываются каждый
вид по своему порядку.

    from para_templates import Index
    index = Index.from_packs()            # шаблоны включённых словарей
    index.lookup("Upgrades the item to a Hyperion ✪! ...")
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs" / "ru_ru"

# ⚠️ Держать в согласии с ParagraphTemplates.java (NAME, NUMBER, ANY, MIN_LITERAL).
NAME = r"((?:\[[A-Za-z+]{2,10}\]\s*)?[A-Za-z0-9_]{3,16})"
NUMBER = r"(\d+(?:[.,]\d+)*)"
ANY = r"(.+?)"
MIN_LITERAL = 8
HOLE = re.compile(r"\{[nsx]\}")


def is_template(key: str) -> bool:
    return "{x}" in key or "{s}" in key


class Template:
    __slots__ = ("key", "pattern", "kinds", "value", "only", "anchor", "longest", "weight")

    def allows(self, origin: str | None) -> bool:
        return self.only is None or (origin is not None and origin in self.only)


def compile_template(key: str, value: str, only=None) -> Template | None:
    """Шаблон или None (дырки не сходятся, своего текста мало) — как в Java."""
    if not key or value is None or not is_template(key):
        return None
    parts, kinds = [], []
    last, anchor, longest, weight = 0, "", "", 0
    pattern = ["^"]
    for match in HOLE.finditer(key):
        literal = key[last:match.start()]
        if last == 0:
            anchor = literal
        if len(literal) > len(longest):
            longest = literal
        weight += len(literal)
        pattern.append(re.escape(literal))
        kind = match.group()[1]
        pattern.append(NUMBER if kind == "n" else NAME if kind == "s" else ANY)
        kinds.append(kind)
        last = match.end()
    tail = key[last:]
    if len(tail) > len(longest):
        longest = tail
    weight += len(tail)
    pattern.append(re.escape(tail) + "$")
    if len(longest.strip()) < MIN_LITERAL:
        return None
    if (kinds.count("n") != value.count("{n}")
            or kinds.count("s") + kinds.count("x") != value.count("{s}") + value.count("{x}")):
        return None
    try:
        # ⚠️ re.ASCII: в Java \d — только 0-9; питоновский \d без флага
        # ловит и «४» (записанная грабля ключа абзаца).
        compiled = re.compile("".join(pattern), re.ASCII | re.DOTALL)
    except re.error:
        return None
    t = Template()
    t.key, t.pattern, t.kinds, t.value = key, compiled, "".join(kinds), value
    t.only = set(only) if only else None
    t.anchor, t.longest, t.weight = anchor, longest, weight
    return t


def apply(t: Template, source: str) -> str | None:
    if not source.startswith(t.anchor) or t.longest not in source:
        return None
    m = t.pattern.match(source)
    if not m:
        return None
    numbers, names = [], []
    for i, kind in enumerate(t.kinds):
        (numbers if kind == "n" else names).append(m.group(i + 1))
    it_n, it_x = iter(numbers), iter(names)
    return HOLE.sub(lambda h: next(it_n) if h.group()[1] == "n" else next(it_x), t.value)


def game_form(text: str) -> tuple[str, list[str]]:
    """Абзац корпуса, как его увидит мод: вместо {n} — разные числа (2, 3, …),
    вместо {s} — ник. Возвращает текст и подставленные числа по порядку."""
    numbers: list[str] = []

    def number(_m):
        numbers.append(str(len(numbers) + 2))
        return numbers[-1]

    return re.sub(r"\{n\}", number, text).replace("{s}", "Steve"), numbers


# Мод ищет абзацем только кусок из двух строк и больше (Paragraphs.MIN_LINES):
# однострочный идёт построчным путём, и шаблон абзаца до него не дойдёт.
MIN_LINES = 2

_SHIPPED: "Index | None" = None


def shipped() -> "Index":
    """Шаблоны включённых словарей обычного режима — один раз на процесс."""
    global _SHIPPED
    if _SHIPPED is None:
        _SHIPPED = Index.from_packs()
    return _SHIPPED


def closes(para: dict, index: "Index | None" = None, origin: str = "item_lore") -> bool:
    """Абзац корпуса закрыт шаблоном семьи — в игре он уже русский.

    ⚠️ Без этого переводчик купит абзац, который мод и так переводит
    шаблоном, а отчёты назовут его ждущим.
    """
    if para.get("ru") or len(para.get("lines") or []) < MIN_LINES:
        return False
    return (index or shipped()).lookup(game_form(para.get("text") or "")[0], origin) is not None


def first_word(text: str) -> str:
    space = text.find(" ")
    return text if space < 0 else text[:space]


class Index:
    """Набор шаблонов: корзины по первому слову, внутри — от точного к общему."""

    def __init__(self):
        self.by_key: dict[str, Template] = {}
        self.buckets: dict[str, list[Template]] = {}
        self.loose: list[Template] = []
        self.rejected: list[str] = []

    def add(self, t: Template) -> None:
        self.by_key[t.key] = t

    def seal(self) -> "Index":
        self.buckets, self.loose = {}, []
        for t in self.by_key.values():
            if t.anchor.find(" ") > 0:
                self.buckets.setdefault(first_word(t.anchor), []).append(t)
            else:
                self.loose.append(t)
        for bucket in self.buckets.values():
            bucket.sort(key=lambda t: -t.weight)
        self.loose.sort(key=lambda t: -t.weight)
        return self

    def lookup(self, source: str, origin: str | None = "item_lore") -> str | None:
        hit = self.best(source, origin)
        return hit[1] if hit else None

    def best(self, source: str, origin: str | None = "item_lore") -> tuple[Template, str] | None:
        """Шаблон, который выберет мод, и его перевод — или None."""
        if not self.by_key or not source:
            return None
        bucket = self.buckets.get(first_word(source))
        best, best_text = None, None
        for group in ([self.loose] if bucket is None else [bucket, self.loose]):
            for t in group:
                if best is not None and t.weight <= best.weight:
                    break
                if not t.allows(origin):
                    continue
                text = apply(t, source)
                if text is not None:
                    best, best_text = t, text
                    break
        return (best, best_text) if best is not None else None

    @classmethod
    def from_packs(cls, include_mode: bool = False) -> "Index":
        """Шаблоны словарей в порядке мода: `priority` по убыванию, позже —
        сильнее (Translator сортирует так же; у абзацев последняя запись
        побеждает — значит побеждает МЕНЬШИЙ priority, как у `exact`).

        Режимные словари (`group`, `default: false`) — только по просьбе:
        обычный режим их не видит.
        """
        index = cls()
        docs = []
        for path in sorted(PACKS.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or not doc.get("paragraphs"):
                continue
            if not include_mode and (doc.get("group") or doc.get("default") is False):
                continue
            docs.append((int(doc.get("priority") or 0), path.name, doc))
        docs.sort(key=lambda d: -d[0])
        for _priority, name, doc in docs:
            only = doc.get("only")
            for key, value in (doc.get("paragraphs") or {}).items():
                if not is_template(key) or not isinstance(value, str):
                    continue
                t = compile_template(key, value, only)
                if t is None:
                    index.rejected.append(f"{name}: {key}")
                else:
                    index.add(t)
        return index.seal()
