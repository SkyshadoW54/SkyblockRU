# -*- coding: utf-8 -*-
"""
МАРКЕРЫ РАЗМЕТКИ — чиним искажённые, не трогаем чужое.

Зачем. Перевод уходит модели с масками: {c1}…{/c1} для цвета, {i1} для
значка, {n}/{s} для чисел и ников. Раньше `accept()` бракова́л абзац целиком,
если маркер вернулся хоть чуть-чуть не таким, — то есть оплаченный перевод
выбрасывался из-за одного знака.

Приём взят у чужого мода (fridorin/Skyblock-Translator-Mod): он восстанавливает
свои метки регуляркой, принимающей {F0}, (F0), [F0], _F0_ и даже {ф0}
с кириллической буквой. Машинный переводчик метку корёжит, и жёсткая сверка
теряла бы каждый такой ответ.

⚠️ Для НАШЕГО языка риск особый: маркер {c1} пишется ЛАТИНСКОЙ «c», а перевод
русский — кириллическая «с» неотличима на глаз ни в редакторе, ни в дифе.

⚠️ Опасность правки — обратная: слишком жадная регулярка съест ЧУЖОЕ.
Рядом живут дырки {n} и {s}, размеры «стена {n}x{n}», сноски «(c)».
Поэтому проверяем оба края: чинится искажённое И не трогается остальное.

    python tools/check_marks.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from translate_tooltips import normalize_marks  # noqa: E402

# (что пришло, что должно стать, пояснение)
CASES = [
    ("{c1}текст{/c1}", "{c1}текст{/c1}", "целый маркер не трогаем"),
    ("{с1}текст{/с1}", "{c1}текст{/c1}", "КИРИЛЛИЧЕСКАЯ с -> латинская"),
    ("(c1)текст(/c1)", "{c1}текст{/c1}", "круглые скобки"),
    ("[c1]текст[/c1]", "{c1}текст{/c1}", "квадратные скобки"),
    ("{ c1 }текст{ /c1 }", "{c1}текст{/c1}", "пробелы внутри"),
    ("{_c1_}текст{_/c1_}", "{c1}текст{/c1}", "подчёркивания с обеих сторон"),
    ("{C1}текст{/C1}", "{c1}текст{/c1}", "заглавная C"),
    ("{i1} значок", "{i1} значок", "целый маркер значка"),
    ("(i2) значок", "{i2} значок", "значок в круглых скобках"),
    ("{і3} значок", "{i3} значок", "КИРИЛЛИЧЕСКАЯ і в значке"),
    # ⚠️ Второй край: чужое трогать нельзя.
    ("Даёт {n} монет", "Даёт {n} монет", "дырка {n} — не маркер"),
    ("Урон {s} игроку", "Урон {s} игроку", "дырка {s} — не маркер"),
    ("стена {n}x{n}", "стена {n}x{n}", "размеры не маркеры"),
    ("Стоимость: 10 (c)", "Стоимость: 10 (c)", "буква без цифры не маркер"),
    ("шанс 5% (2)", "шанс 5% (2)", "цифра без буквы не маркер"),
]


# Разметка цвета обязана пережить значки (12.12). accept() снимал маски {i1}
# только с плоской копии перевода, размеченная оставалась с масками, сверка
# копий не сходилась — и абзац со значком И цветом ложился в корпус плоским.
# Замер: 300 из 300 таких абзацев. Значок — символ личной области Unicode.
ICON = chr(0xE022)
PARA = {
    "text": "Grants +{n}" + ICON + " Speed for {n} seconds.",
    "_marked": "Grants {c1}+{n}" + ICON + " Speed{/c1} for {n} seconds.",
    "_codes": {1: "§a"},
    "_body": "§7",
    "item": "",
}
# (перевод с масками, ждём ли §-разметку, пояснение)
ACCEPT_CASES = [
    ("Даёт {c1}+{n}{i1} к скорости{/c1} на {n} с.", True,
     "значок и цвет вместе — цвет цел"),
    ("Даёт {c1}+{n} к скорости{/c1} на {n} с.", False,
     "значок выброшен — цвет не выдумываем"),
]


def check_accept() -> int:
    from translate_tooltips import accept
    bad = 0
    for russian, want, why in ACCEPT_CASES:
        out, reason = accept(dict(PARA), russian, set())
        coloured = bool(out) and "§a" in out and ICON in out
        ok = coloured == want
        note = "" if ok else f"  вышло {out!r} ({reason})"
        print("%s %-36s%s" % ("  [ok]  " if ok else "  [ПЛОХО]", why, note))
        bad += not ok
    return bad


# Закреплённые термины (18.12): раздел в заголовке атрибута остаётся английским,
# подпись категорий — «Тип моба / Типы мобов», Combat в тексте не переводится.
# (оригинал, перевод модели, что должно выйти — None значит «не берём», пояснение)
TERM_CASES = [
    ("Zealot Tracker (Combat) Grants {n}→+{n} Tracking towards Special Zealots.",
     "Zealot Tracker (Бой) Даёт {n}→+{n} Tracking против особых зилотов.",
     "Zealot Tracker (Combat) Даёт {n}→+{n} Tracking против особых зилотов.",
     "раздел «(Бой)» -> «(Combat)»"),
    ("Visitor Dung III (Farming) Garden Visitors have a {n}%→+{n}% chance to bring Dung.",
     "Visitor Dung III (Фермерство) Посетители Garden с шансом {n}%→+{n}% приносят Dung.",
     "Visitor Dung III (Farming) Посетители Garden с шансом {n}%→+{n}% приносят Dung.",
     "раздел «(Фермерство)» -> «(Farming)»"),
    ("Cavernous Tracker (Hunting) Grants {n}→+{n} Tracking while on Mining Islands.",
     "Cavernous Tracker (Hunting) Даёт {n}→+{n} Tracking, пока ты на Mining Islands.",
     "Cavernous Tracker (Hunting) Даёт {n}→+{n} Tracking, пока ты на Mining Islands.",
     "раздел уже английский — не трогаем"),
    ("Necrotic (Legendary) Grants +{n} Intelligence to the wearer.",
     "Necrotic (Легендарный) Даёт носителю +{n} к интеллекту.",
     "Necrotic (Легендарный) Даёт носителю +{n} к интеллекту.",
     "редкость в скобках — не раздел, перевод цел"),
    ("Grants +{n} Defense for {n}s. (Max {n} Defense).",
     "Даёт +{n} Защиты на {n} с. (Макс. {n} Защиты).",
     "Даёт +{n} Защиты на {n} с. (Макс. {n} Защиты).",
     "скобка посреди текста — не заголовок"),
    ("Mob Types: Humanoid, Arcane First of his class. Found in the Catacombs.",
     "Типы существ: Гуманоид, Магический Первый в своём классе. Обитает в Catacombs.",
     "Типы мобов: Гуманоид, Магический Первый в своём классе. Обитает в Catacombs.",
     "«Типы существ:» -> «Типы мобов:»"),
    ("Mob Type: Undead Just more grunts in the platoon.",
     "Тип существа: Нежить Просто очередные рядовые взвода.",
     "Тип моба: Нежить Просто очередные рядовые взвода.",
     "единственное число — «Тип моба:»"),
    ("Collect these Mob Types for Ike to earn rewards.",
     "Собери эти типы существ для Ike и получи награды.",
     "Собери эти типы существ для Ike и получи награды.",
     "не подпись в начале абзаца — не трогаем"),
    ("Increases Combat stats by {n}% while on the Crimson Isle.",
     "Увеличивает боевые характеристики на {n}%, пока ты на Crimson Isle.",
     None,
     "Combat в тексте переведён — не берём"),
    ("Increases Combat stats by {n}% while on the Crimson Isle.",
     "Увеличивает Combat stats на {n}%, пока ты на Crimson Isle.",
     "Увеличивает Combat stats на {n}%, пока ты на Crimson Isle.",
     "Combat в тексте английский — берём"),
    ("Grants +{n} Strength to nearby players for {n} seconds.",
     "Даёт +{n} к силе игрокам рядом на {n} секунд.",
     "Даёт +{n} к силе игрокам рядом на {n} секунд.",
     "обычный абзац — как было"),
]


def check_terms() -> int:
    from translate_tooltips import accept, settle_terms
    bad = 0
    for source, russian, want, why in TERM_CASES:
        out, reason = accept({"text": source, "item": ""}, russian, set())
        ok = out == want
        note = "" if ok else f"  вышло {out!r} ({reason})"
        print("%s %-44s%s" % ("  [ok]  " if ok else "  [ПЛОХО]", why, note))
        bad += not ok
    # размеченная копия правится так же: маркер цвета вокруг заголовка и подписи
    marked = [
        ("Zealot Tracker (Combat) Grants +{n} Tracking.",
         "{c1}Zealot Tracker{/c1} ({c2}Бой{/c2}) Даёт +{n} Tracking.",
         "{c1}Zealot Tracker{/c1} ({c2}Combat{/c2}) Даёт +{n} Tracking."),
        ("Mob Types: Undead Some text.", "{c1}Типы существ:{/c1} Нежить Какой-то текст.",
         "{c1}Типы мобов:{/c1} Нежить Какой-то текст."),
    ]
    for source, russian, want in marked:
        got, _reason = settle_terms(source, russian)
        ok = got == want
        print("%s %-44s%s" % ("  [ok]  " if ok else "  [ПЛОХО]", "маркер цвета не мешает правке",
                              "" if ok else f"  вышло {got!r}"))
        bad += not ok
    return bad


def main():
    bad = check_accept() + check_terms()
    for given, want, why in CASES:
        got = normalize_marks(given)
        ok = got == want
        note = "" if ok else f"  {given!r} -> {got!r}, ждали {want!r}"
        print("%s %-36s%s" % ("  [ok]  " if ok else "  [ПЛОХО]", why, note))
        if not ok:
            bad += 1

    print()
    if bad:
        print(f"СЛОМАНО: {bad}")
        return 1
    print(f"маркеры: чинится искажённое ({len(CASES)} случаев), чужое цело;"
          f" разметка переживает значки ({len(ACCEPT_CASES)} случая);"
          f" закреплённые термины ({len(TERM_CASES) + 2} случаев)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
