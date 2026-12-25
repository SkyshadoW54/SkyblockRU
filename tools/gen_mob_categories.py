"""
Категории существ поштучно — чтобы мод возвращал ЦВЕТ каждому слову.

Беда, которую это лечит. Строки вида «✦ Aquatic, ✿ Animal, ○ Elusive» куплены
ЦЕЛИКОМ, сочетание за сочетанием. Перевод на экране есть, а цвет пропадает:
мод красит переведённый кусок, только если знает его пару ПОШТУЧНО
(`Paragraphs.aliases` спрашивает точный словарь). «Animal» там был — зелёный
уцелел; «Aquatic» и «Elusive» лежали лишь внутри целых строк — синий
и фиолетовый пропали.

Замер по живому preview.json: из 30 строк категорий цвет теряли 19.

⚠️ Пары берём ИЗ НАШИХ ЖЕ купленных переводов, а не выдумываем: тогда они
заведомо совпадают с тем, что уже на экране, и разнобоя не будет.

⚠️ Ключ сохраняем СО ЗНАЧКОМ (` Aquatic`): мод сопоставляет кусок строки
целиком, а значок входит в кусок. Без него пара не найдётся.

Запуск:  python tools/gen_mob_categories.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK = (ROOT / "src" / "main" / "resources" / "assets" / "skyblockru"
        / "packs" / "ru_ru" / "46-mob-categories.json")
INDEX = (ROOT / "src" / "main" / "resources" / "assets" / "skyblockru"
         / "packs" / "index.json")

sys.path.insert(0, str(Path(__file__).resolve().parent))

SPLIT = re.compile(r"\s*,\s*")

# ⚠️ Признак категории — ЗНАЧОК Hypixel впереди, а не «слово с запятой».
# Без него фильтр нахватал реплик NPC: «friend!», «buddy.», «which» — там
# запятые тоже есть, и число кусков случайно совпадало. Значок из приватной
# зоны Unicode стоит у КАЖДОЙ категории и больше нигде так не встречается.
CATEGORY = re.compile(r"^[-]\s*([A-Z][a-z]+)$")


# ⚠️ Категории, которых автосбор НЕ НАЙДЁТ, — и это не его изъян.
#
# Пары он берёт из купленных строк-сочетаний, а сочетания с этими двумя либо
# не покупались, либо куплены СО СМЕСЬЮ: в 90-from-game.json лежит
# «Skeletal,  Wither and  Undead» -> «Skeletal,  Wither и
#  Undead», где переведён ровно один союз. Такую пару брать нельзя,
# а без неё категория остаётся английской посреди русской фразы — ровно это
# игрок и увидел на книге Smite.
#
# Нашлись сверкой с лором аукциона: Wither встречается 20 раз, Ender 11.
# Значки взяты С СЕРВЕРА, а не подобраны на глаз. В исходнике они невидимы
# (приватная зона Unicode), поэтому проверять их надо не глазами, а прогоном:
# после генерации ключи обязаны совпасть с тем, что лежит в лоре аукциона.
#
# ⚠️ «Wither» переводим ванильным именем из самой игры («Иссушитель»): это моб,
# и игрок видит то же слово в своём клиенте. Форма — как у соседей по словарю
# («Ледяной», «Лесной», «Нежить»), то есть именительный единственного числа.
EXTRA = {
    " Wither": " Иссушитель",
    " Ender": " Эндерский",
    # ⚠️ Четыре категории, которых сервер шлёт сотнями, а в словаре их не было
    # (04.09): сочетаний с ними в купленных строках не встретилось, поэтому
    # автосбор их не видел. Переводы взяты ИЗ ПРОЕКТА, а не выдуманы:
    # «Зверёк» стоит в 50-rarity (ОБЫЧНЫЙ ЗВЕРЁК) и в кнопках, «Летающий» —
    # в 41-headers («Тип моба: ⸙ Лесной, ✈ Летающий»), «Инфернальный» — в
    # кнопках бестиария.
    # ⚠️ Glacial — «Ледниковый», а НЕ «Ледяной»: «Ледяной» уже занят Frozen,
    # и оба существа игрок видит в одном меню бестиария. Та же развязка, что
    # у Slime/Slug/Sludge/Ooze.
    " Airborne": " Летающий",
    " Critter": " Зверёк",
    " Glacial": " Ледниковый",
    " Infernal": " Инфернальный",
    # ⚠️ Ещё две (18.12, проба покупки абзацев): «against <значок> Mythological mobs» модель
    # оставляла английским — в глоссарии категории не было, а «Ender» в том же прогоне
    # стал «Эндерский». В корпусе Mythological стоит 114 раз, Timid — 86, и купленное
    # 13.12 разошлось: «Mythological» 78, «мифологических» 21, «Мифический» 11; «Робкий» 7,
    # «Пугливый» 7. Переводы взяты ИЗ ПРОЕКТА: «Мифологический ритуал» (`41-headers`),
    # «мифологические существа» (`90`), «Пугливые мобы …» (`96`). Значки — из корпуса
    # (\ue07e у 81 вхождения из 81, \ue088 у 86 из 86); записаны КОДАМИ, а не символами:
    # символ личной зоны Unicode в исходнике невидим.
    # «Pest» сюда НЕ вносим: `Pests` остаётся английским (решение 01.08).
    "\ue07e Mythological": "\ue07e Мифологический",
    "\ue088 Timid": "\ue088 Пугливый",
}


# ⚠️ СТАРЫЕ ЗНАЧКИ (25.12). До ресурспака Hypixel у категорий стояли обычные символы («⚓ Aquatic, ☮ Animal»), и такие
# подсказки живы: их показывают старые предметы и люди без ресурспака. Автосбор знает только личную зону Unicode, поэтому
# пара «старый значок + слово» получает перевод своей новой пары — слово одно, меняется лишь значок. Соответствие снято со
# строк «Mob Types: …» игроков (замер 25.12: 44 вида кусков, старых — 23), а не подобрано на глаз.
OLD_ICONS = {
    "⚓": "Aquatic", "☮": "Animal", "✰": "Humanoid", "❃": "Elusive", "♣": "Elusive", "☽": "Spooky", "✿": "Mythological",
    "♆": "Magmatic", "⛨": "Shielded", "⛏": "Subterranean", "⸙": "Woodland", "༕": "Undead", "♃": "Arcane", "🦴": "Skeletal",
    "⚂": "Cubic", "⚙": "Construct", "✈": "Airborne", "Ж": "Arthropod", "♨": "Infernal", "❄": "Glacial", "☃": "Frozen",
    "⊙": "Ender", "☠": "Wither",
}


CODE = re.compile(r"§.")

# ⚠️ НИЧЬЯ в купленных сочетаниях решается ЗДЕСЬ, записью, а не жребием (18.12).
SETTLED = {
    # «Защищённый» 2 : «Со щитом» 2. У соседей по словарю прилагательные в именительном
    # («Ледяной», «Лесной»), и в словаре с 04.09 стоит «Защищённый».
    "\ue080 Shielded": "\ue080 Защищённый",
}


def collect() -> tuple[dict[str, str], dict[str, set[str]]]:
    import collections

    import packs

    votes: dict[str, collections.Counter] = {}
    for pack in packs.load():
        for key, value in (pack.exact or {}).items():
            if "," not in key or not value or "," not in value:
                continue
            left = [part.strip() for part in SPLIT.split(key)]
            right = [part.strip() for part in SPLIT.split(value)]
            if len(left) != len(right) or len(left) < 2:
                continue
            for source, target in zip(left, right):
                # Категория — «значок + ОДНО слово». Всё прочее (фразы,
                # варианты ответа, перечисления предметов) не берём.
                if not CATEGORY.match(source):
                    continue
                # ⚠️ С 13.12 переводы сочетаний лежат С §-КОДАМИ цвета: «§e<значок> Гуманоид§7»
                # и «<значок> Гуманоид» — одна пара. Без снятия кодов генератор видел
                # «разнобой» у 12 категорий из 18 и не писал словарь вовсе (нашёл 18.12).
                target = " ".join(CODE.sub("", target).split())
                if not target or source == target:
                    continue
                votes.setdefault(source, collections.Counter())[target] += 1

    # ⚠️ Настоящий разнобой в купленном есть (строчная буква, падеж, синоним: «костяным»,
    # «человекоподобный»), и он в меньшинстве. Берём вариант БОЛЬШИНСТВА и печатаем, что
    # отброшено; останавливаемся только на ничьей, которой нет в SETTLED.
    pairs: dict[str, str] = {}
    conflicts: dict[str, set[str]] = {}
    for source, counter in sorted(votes.items()):
        ranked = counter.most_common()
        if source in SETTLED:
            pairs[source] = SETTLED[source]
        elif len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            pairs[source] = ranked[0][0]
        else:
            conflicts[source] = {variant for variant, _count in ranked}
            continue
        if len(ranked) > 1:
            print(f"  разнобой в купленном, взято «{pairs[source]}»: "
                  + ", ".join(f"{variant} ×{count}" for variant, count in ranked))
    return pairs, conflicts


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pairs, conflicts = collect()
    if conflicts:
        print("⚠️ РАЗНОБОЙ — сперва решить, как переводим:")
        for source, variants in conflicts.items():
            print(f"  {source.encode('unicode_escape').decode()}: {', '.join(sorted(variants))}")
        return 1
    if not pairs:
        print("пар не нашлось")
        return 1

    # Ручные пары ДОПОЛНЯЮТ собранные, а не перебивают: если сочетание с этой
    # категорией однажды купят чисто, автосбор возьмёт пару из него, и наш
    # список отойдёт в сторону сам.
    added = [name for name in EXTRA if name not in pairs]
    for name in added:
        pairs[name] = EXTRA[name]
    words = {source.split(" ", 1)[1]: target.split(" ", 1)[1] for source, target in pairs.items()}
    for sign, word in OLD_ICONS.items():
        pairs[f"{sign} {word}"] = f"{sign} {words[word]}"      # нет слова в паре — упасть, а не промолчать

    PACK.parent.mkdir(parents=True, exist_ok=True)
    PACK.write_text(json.dumps({
        "id": "mob_categories",
        "priority": 28,
        "_comment": "Категории существ ПОШТУЧНО. Собирается tools/gen_mob_categories.py "
                    "из купленных строк-сочетаний — править надо ИХ, а не этот файл. "
                    "Нужен не ради перевода (сочетания и так куплены целиком), а ради "
                    "ЦВЕТА: мод красит переведённый кусок, только если знает его пару.",
        # ⚠️ `menu_title` тоже: в меню бестиария категория стоит
        # ЗАГОЛОВКОМ кнопки («᠅ Aquatic»), и без области она
        # оставалась английской при готовом переводе.
        # ⚠️ `item_name` добавлен 25.08: в меню БЕСТИАРИЯ категория стоит
        # заголовком кнопки (« Ender», « Spooky»). Проверено по блоку
        # подсказки — там «Enemies of this type are typically found in
        # The End», то есть это категория, а не кролик Chocolate Factory
        # с тем же словом. Мы (28) победим `81-item-names` (61), и это
        # ВЕРНО: два варианта со значком попали туда по ошибке.
        "only": ["item_lore", "menu_title", "screen", "item_name"],
        "exact": dict(sorted(pairs.items())),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"записано пар: {len(pairs)}")
    for source, target in sorted(pairs.items()):
        print(f"  {source.encode('unicode_escape').decode()} = {target}")

    index = json.loads(INDEX.read_text(encoding="utf-8"))
    files = index.setdefault("languages", {}).setdefault("ru_ru", [])
    if PACK.name not in files:
        files.append(PACK.name)
        INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        print("  вписан в index.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
