# -*- coding: utf-8 -*-
"""Ники игроков в словарях — найти и убрать.

Зачем. Словари собираются из ЖИВОЙ игры, и вместе с надписями туда попадают
ники: «[NPC] Rosetta: Hey Player_123!!!», «Unlocked by: Player_123».
Такая запись бесполезна всем, кроме одного человека — у остальных другой
ник, и совпадения не будет НИКОГДА. А ещё это персональные данные, которые
уезжают в jar каждому игроку и в публичный репозиторий.

⚠️ Признак не «слово с большой буквы»: половина имён NPC выглядит так же
(Agatha, Arachne, Bartender). Ник опознаётся по ДВУМ условиям сразу:
  * содержит цифру или подчёркивание — у имён NPC такого не бывает;
  * не значится в protected (там NPC и локации с вики).
Пропустить ник не страшно — он останется мёртвой записью. Удалить лишнее
дороже, поэтому признак нарочно узкий.

⚠️ Чистить надо в ТРЁХ местах: словарь, корпус и архив очереди. Правка
только в словаре живёт до первой пересборки — записанная грабля проекта.

⚠️ С 16.12 сторож ловит и ТЕКСТ, НАБРАННЫЙ ИГРОКОМ (поисковый запрос,
команда) — признак `TYPED` ниже: в запросе может стоять чужой ник, и никакое
«слово, похожее на ник» его не опознает.

  python tools/check_nicknames.py             показать
  python tools/check_nicknames.py --fix       убрать
  python tools/check_nicknames.py --selftest  только самопроверка признака ввода
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "src" / "main" / "resources" / "assets" / "skyblockru" / "packs"
WORK = ROOT / "data" / "work"

# слово, похожее на ник: латиница с цифрой или подчёркиванием
NICK = re.compile(r"\b(?=[A-Za-z0-9_]{3,16}\b)(?=[A-Za-z0-9_]*[0-9_])[A-Za-z_][A-Za-z0-9_]*\b")

# ⚠️ ПРИЗНАК «ПО ВИДУ НИКА» СЛЕП К ИМЕНАМ ИЗ ОДНИХ БУКВ.
#
# NICK требует цифру или подчёркивание, иначе он записывал бы в ники обычные
# слова. Но у половины игроков ник — просто слово: Demonick, wordik,
# wordynicks, samplenick. Они прошли сторожа и уехали в раздачу: 56 записей
# в 90-from-game.json, а сторож при этом печатал «чисто».
#
# Ловим по СТРУКТУРЕ СТРОКИ: там, где Hypixel ставит ник, стоит ник — каким бы
# он ни был. Тот же приём, что в TelemetryFilter (реплика игрока = метка уровня
# в начале) и в report.OWNER (владелец из притяжательной формы).
#
# Группа 2 — сам ник; чинится он ОБОБЩЕНИЕМ в «{s}», а не удалением записи:
# «RARE REWARD! {s} found …» полезен всем и никого не называет.
STRUCTURAL = [
    re.compile(r"^(RARE REWARD! )(\S+)( found )"),
    re.compile(r"^(RNG DROP! )(\S+)( just found )"),
    re.compile(r"^(☠ )(\S+)( (?:was |fell |drowned|died|burned|starved|suffocated|fainted))"),
    # ⚠️ ЧЕТЫРЕ ФОРМЫ ОДНОЙ СТРОКИ, и прежний шаблон знал одну. Замер 07.08
    # по раздаваемому 90-from-game.json: чужих ников там девять, а ловилось
    # ноль. Расходятся они мелочами, каждая из которых убивает совпадение:
    #   «Fakenameous' Profile»        апостроф БЕЗ второй «s» — ник на «s»
    #   «To Testnick's Profile»       кнопка перехода, префикс «To »
    #   «sample1's Profile [GUEST]»   хвост после слова Profile
    # Отсюда «.*» в хвосте и отдельные варианты префикса: «\S+» пробел
    # не переходит, значит «To Имя» одним шаблоном с безпрефиксным не собрать.
    re.compile(r"^(To )(\S+?)('s Profile.*)$"),
    re.compile(r"^(To )(\S+?s)(' Profile.*)$"),
    re.compile(r"^()(\S+?)('s Profile.*)$"),
    re.compile(r"^()(\S+?s)(' Profile.*)$"),
    # 17.12: «LOOT SHARE!» бывает с восклицательным знаком, а вместо «loot» стоит
    # сама добыча («…received {n} Shellwise Shards for assisting <ник>!») — прежняя
    # форма знала одно слово «loot».
    re.compile(r"^(LOOT SHARE!? You received .+ for assisting )(\S+?)(!?)$"),
    re.compile(r"^()(\S+)( invited .* to visit )"),
    # 24.12: музей ДРУГОГО игрока и приглашение в профиль. «Nickname» — слово без
    # цифр и подчёркиваний, написание его не выдаёт: два таких перевода лежали в облаке.
    re.compile(r"^(View all of the .+ that )(?!you\b)(\S+)( has donated to the Museum!)$"),
    re.compile(r"^(You are viewing )(\S+)('s Museum\. .*)$"),
    re.compile(r"^(Player: )(\S+)($)"),
    # ⚠️ Ник в ПРИТЯЖАТЕЛЬНОЙ форме — вторая сторона приглашения:
    # «{s} accepted _Skyshadow_'s invite!». Первую («X invited …») признак
    # ловил, а эту нет, и строка уезжала в покупку вместе с чужим именем.
    re.compile(r"^(\{s\} accepted )(\S+?)('s invite)"),
    # ⚠️ ЗАПРОС ОБМЕНА. Форму ловило ПРАВИЛО (60-chat-rules), но не признак,
    # и разница вылезла 17.08: строка с живым ником осела в 90-from-game
    # и дошла до сборки релиза — сторож `check_release` её и остановил.
    # Обобщаем, а не выбрасываем: «Ты отправил запрос на обмен игроку {s}»
    # работает у всех, а поштучная запись — только у одного человека
    # на свете и вдобавок раздаёт его имя.
    re.compile(r"^(You have sent a trade request to )(\S+?)(\.?$)"),
    re.compile(r"^()(\S+?)( has sent you a trade request)"),
    # ⚠️ КОМАНДА С НИКОМ: «Players can find your auctions using the
    # Auctions Browser or typing /ah FakNa9!». Ник стоит после команды, и
    # признак «буквы с цифрой» его не берёт — у половины игроков ник просто
    # слово. Нашлось 25.08 при ручном переводе абзацев: перевод с чужим
    # именем уже лежал в корпусе и уехал бы в раздачу.
    # ⚠️ У СТРОКИ это чинится обобщением («/ah {s}» полезен всем), а у АБЗАЦА
    # нет: lookupParagraph знает только числа — такой абзац помечаем «нечего».
    re.compile(r"^(.*typing /ah )(\S+?)(!?$)"),
    # ⚠️ ЕЩЁ ОДИННАДЦАТЬ ФОРМ, найденных 26.08 замером по строкам от игроков:
    # из 10 933 строк чата ник виден в 32, а обобщался НИ ОДИН. Каждая —
    # шаблон СЕРВЕРА, где на этом месте стоит только ник игрока, поэтому
    # обобщение безопасно: NPC не заходит в пати и не побеждает в гонке.
    # Без них строки уходили в ПЛАТНУЮ покупку вместе с чужим именем —
    # `pick_queue` звал работой три из них.
    re.compile(r"^()(\S+)( launched a )"),
    re.compile(r"^()(\S+)( is now ready!)"),
    re.compile(r"^()(\S+)( has obtained )"),
    re.compile(r"^()(\S+)( has spawned the )"),
    re.compile(r"^()(\S+)( (?:joined|left) (?:SkyBlock|the party))"),
    re.compile(r"^(» )(\S+)( is traveling to )"),
    re.compile(r"^(☬ )(\S+)( (?:destroyed|placed) )"),
    re.compile(r"^(DUNGEON BUFF! )(\S+)( found )"),
    re.compile(r"^(Party Finder > )(\S+)( joined )"),
    re.compile(r"^(Trade completed with )(\S+?)(!?$)"),
    re.compile(r"^(\{n\}(?:st|nd|rd|th) Place - )(\S+)( - )"),
    # второй ник в приглашении: первый уже обобщён модом
    re.compile(r"^(.*\{s\} invited )(\S+)( to the party)"),
    # ⚠️ 13.12: ДВА АБЗАЦА С НИКОМ, КУПЛЕННЫЕ ВМЕСТЕ С ИМЕНЕМ. «Co-op: Invited
    # <ник>» и «A letter of recommendation from Dean advocating for
    # <ник> to join the Mage faction!» лежали в `96-paragraphs` с переводом
    # (14 записей) и были выложены: ник из одних строчных букв признаку
    # «буквы с цифрой» не виден, а этих структур здесь не было. Нашла ревизия
    # экрана (английская проза в купленном переводе), а не этот сторож.
    re.compile(r"^(Co-op: Invited )(\S+)($)"),
    # «Invited you!» — обращение к игроку, а не ник
    re.compile(r"^(Invited )(?!you\b)(\S+)($)"),
    re.compile(r"^(A letter of recommendation from \S+ advocating for )(\S+)( to join )"),
    # ⚠️ ЕЩЁ ОДИННАДЦАТЬ ФОРМ — 13.12, после основного прогона API. Очередь
    # держала эти строки непереведёнными, и в словарь они не попадали; перевод
    # их купил, и `export_pack` понёс бы чужие имена в 90-from-game. Признак
    # «буквы с цифрой» видел только часть («AMETHYST_MINION»), а «ESSENCE!
    # ifakedthisone found…», «DemosNamesGo died.» и «/guild accept wordnick!»
    # проходили. Нашлось сравнением: та же фраза в очереди стоит с РАЗНЫМИ
    # словами на этом месте (`_run_20261212/nick_shape_hits.json`).
    re.compile(r"^()(\S+)( (?:died|drowned|suffocated|reconnected|disconnected|fainted from pressure)\.)$"),
    re.compile(r"^(Trading with )(\S+?)(\. .*)$"),
    re.compile(r"^(ESSENCE! )(\S+)( found )"),
    re.compile(r"^(Click here to accept or type /guild accept )(\S+?)(!?)$"),
    re.compile(r"^(The friend request (?:from|to) )(\S+)( has expired)"),
    re.compile(r"^()(\S+)( selected the \S+ Class!)"),
    re.compile(r"^()(\S+)( has already bid this amount)"),
    re.compile(r"^(Your tether with )(\S+)( healed you)"),
    re.compile(r"^(\{s\} the Omniscient: )(\S+)( (?:answered|chose) )"),
    # окно обмена/дуэли: «You», пробелы до столбца, ник соперника
    re.compile(r"^(You {2,})(\S+)()$"),
    # ⚠️ 16.12, вечер — ЕЩЁ ТРИНАДЦАТЬ ФОРМ, и в выложенном `90-from-game` под ними
    # лежало 38 записей с чужими никами (подземелья: «<ник> found a Wither
    # Essence!…», «<ник> disconnected and became a ghost.»). Ник с цифрой внутри
    # дамп обобщает в «Abcde{n}fg» — признак NICK такое слово не узнаёт (цифры
    # больше нет), а этих структур здесь не было; ники из одних букв шли следом.
    # Нашёл `typed_shapes.py` второй мерой — строчное слово на месте имени.
    re.compile(r"^()(\S+)( found a Wither Essence! Everyone gains an extra essence!)"),
    re.compile(r"^()(\S+)( (?:disconnected|died to a mob|died to a trap|died|suffocated|burned to death"
               r"|was crushed|fell to (?:his|her|their) death) and became a ghost\.)"),
    re.compile(r"^()(\S+)( (?:burned|froze) to death\.)$"),
    re.compile(r"^()(\S+)( fell into the void\.)$"),
    re.compile(r"^()(\S+)( healed you for \{n\} health!)"),
    re.compile(r"^()(\S+)(: (?:Healer|Mage|Berserk|Archer|Tank) \(\{n\}\))$"),
    re.compile(r"^(.* Master: Wow! )(\S+)( is bad!)"),
    re.compile(r"^(◕ )(\S+)( picked up your )"),
    re.compile(r"^(☬ ♲ )(\S+)( (?:destroyed|placed) )"),
    re.compile(r"^(❣ )(\S+)( is reviving )"),
    re.compile(r"^(❣ \{s\} is reviving )(\S+?)(!)$"),        # второй ник — вторым заходом --fix
    re.compile(r"^()(\S+)( \(Offline \{n\})"),
    re.compile(r"^(Online Guild Members: )(\S+)($)"),
    # ⚠️ 17.12 — ЕЩЁ ДВАДЦАТЬ ФОРМ; под ними в выложенных `90` и `96` лежало 42
    # записи с чужими никами, и сторож печатал «чисто». Нашёл не он, а сквозной
    # поиск при чистке истории git: ник, виденный в ЗНАКОМОЙ форме, искали целым
    # словом по всем записям — и он нашёлся в формах, которых здесь не было
    # (теперь это раздел «ник из данных», `seen_nicks`). Ники из одних букв в
    # форме, встреченной раз-два, добраны мерой «редкое слово в записи».
    # Каждая форма примерена по всем данным из игры (393 тыс. строк): обычное
    # слово на месте ника стоит только у «Visit Island» — оно названо явно.
    re.compile(r"^(Visit )(?!Island\b)(\S+)((?: \(More\.\.\.\))?)$"),
    re.compile(r"^(Teleported you to )(\S+?)(!)$"),
    re.compile(r"^(You have teleported to )(\S+?)(!)$"),
    re.compile(r"^()(\S+)( failed their training session with )"),
    re.compile(r"^()(\S+?)('s Wish healed you for )"),
    re.compile(r"^()(\S+)( formed a tether with you!)"),
    re.compile(r"^(You gained \{n\} HP worth of absorption for \{n\}s from )(\S+?)(!)$"),
    re.compile(r"^()(\S+)( (?:activated a (?:lever|terminal)|completed a device)! \(\{n\}/\{n\}\))"),
    re.compile(r"^(Done! )(\S+)( was kicked from the co-op!)"),
    re.compile(r"^()(\S+)( fell to (?:his|her|their) death with help from )"),
    re.compile(r"^(WOAH! )(\S+)( summoned (?:a|TWO) Reindrakes? from the depths!)"),
    re.compile(r"^(You have \{n\} hours to /coopsalvage )(\S+?)(!)$"),
    re.compile(r"^(You were granted \{n\} Coins by )(\S+?)('s Gilded reforge!)"),
    re.compile(r"^(.*Watcher: Welcome back to the realm of the living )(\S+?)(\.)$"),
    re.compile(r"^(SkyBlock Report )(\S+?)('s chat| for .*)$"),
    re.compile(r"^(The guild invite from )(\S+)( has expired)"),
    re.compile(r"^(This gift is for )(\S+?)(, sorry!)"),
    re.compile(r"^()(\S+)( disconnected, your .+ was refunded!)"),
    re.compile(r"^(\+\{n\} Unique Gifts? given! To )(\S+?)(!)$"),
    re.compile(r"^(☄ )(\S+)( placed an Arachne)"),          # лежала в режимном 04-full-strings
    # Те же меры по абзацам корпуса, ЖДУЩИМ ПОКУПКИ (17.12): лор проданного лота,
    # кнопка приглашения в кооператив. Сторож видел в них только ник с цифрой —
    # 673 абзаца; с ником из одних букв такие же ушли бы в покупку.
    re.compile(r"^(Item sold to )(\S+)( for )"),
    re.compile(r"^(You sold your item to )(\S+)( for )"),
    re.compile(r"^(Press this button to invite )(\S+)( to your )"),
    re.compile(r"^(New player: )(\S+)( Has been in this co-op before!)"),
    re.compile(r"^(Joining )(\S+)( and \{n\} other player)"),
    # ⚠️ 22.12 — три записи с чужими никами лежали в выложенных `90` и `42`: ник — одно слово из букв, признаки
    # формы и «слово с дыркой» его не видят. Нашлись замером «на месте {s} записи-двойника стоит живое слово».
    re.compile(r"^(PUZZLE FAIL! )(\S+)( was fooled by )"),
    re.compile(r"^(PUZZLE FAIL! )(\S+)( (?:lost |killed a ))"),
    re.compile(r"^(Co-op with )(?!Friends?\b|friends?\b|your\b|you\b|other\b|the\b|a\b)(\S+)($)"),
    re.compile(r"^((?:[✔✖] )?)(\S+)( is not on Hypixel!)"),
    re.compile(r"^()(\S+)( is currently Hunting this monster with a Huntaxe)"),
    re.compile(r"^(SHINING! |RIBBIT! )(\S+)( caught their first )"),
    re.compile(r"^()(\S+)( fell to their death\.)$"),
    re.compile(r"^(\[NPC\] Sirius: )(\S+)( placed a bid of )"),
]

# ⚠️ 16.12 — НИК С ЦИФРОЙ ВНУТРИ, КОТОРУЮ ДАМП ЗАМЕНИЛ НА «{n}»: «Abcde{n}fg».
# Признак NICK требует цифру, а её в записи уже нет. Буквы по обе стороны дырки,
# слитно, — в тексте игры так не бывает: число там отделено («Tier {n}», «x{n}»)
# либо стоит с краю слова («Lv{n}», «{n}th»). Сеть на формы, которых нет в
# STRUCTURAL: такая запись не обобщается, а снимается (--fix).
#
# ⚠️ 17.12 — А НИК С ЦИФРОЙ У КРАЯ («Abcde{n}», «{n}abcde», «{n}a{n}Bcde») этот
# признак не видел: он требовал букв ПО ОБЕ стороны дырки. В выложенных `90` и
# `96` так лежало 25 записей с чужими никами — в формах, которых нет в
# STRUCTURAL. Теперь признак один: СЛОВО С ДЫРКОЙ — латинские буквы и «{n}»
# слитно. Ником считается, если дырка стоит между буквами (как раньше) либо у
# края слова из трёх и более букв. Короче трёх — единицы и метки игры: «Lv{n}»,
# «x{n}», «{n}th», «{n}k», «T{n}». Замер по словарям из игры 17.12: кроме ников
# такую форму имеют время («{n}m{n}s», «{n}h{n}m{n}s»), «{n}min», моб «{n}ball»
# и цвет после «#» («#FFE{n}») — названы явно; одна битая строка панели
# («Talk to Susa{n}») попала под признак и снята — запись мёртвая.
# ⚠️ Буква или дырка — ПО ОДНОЙ в повторе: «(?:[A-Za-z_]+|\{n\})+» на длинном
# слове перед цифрой перебирает все разбиения и вешает сторож.
HOLED = re.compile(r"(?<![\w{}#])(?:[A-Za-z_]|\{n\})+(?![\w{}])")
LETTER_RUN = re.compile(r"[A-Za-z_]+")
# Не ники (замер по словарям 16.12): имя сервера «mini{n}CD», «mega{n}A», «m{n}B»
# и цвет «ACE{n}AF».
GLUED_NOT = re.compile(r"^(?:(?:mini|mega|m)\{n\}[A-Z]{1,3}|(?:\{n\})?[A-F]+(?:\{n\}[A-F]+)+(?:\{n\})?)$")
# Не ники (замер 17.12): время, минуты и моб, говорящий репликой босса.
HOLED_NOT = re.compile(r"^(?:(?:\{n\}(?:ms|[dhms]))+|\{n\}(?:min|ball))$")


def holed_nicks(text: str, known: set[str]) -> set[str]:
    """Слова с дыркой «{n}», похожие на ник: «Abc{n}de», «Abcde{n}», «{n}abcde».

    Текст — уже без цветовых кодов и ключей локализации.
    """
    out = set()
    for match in HOLED.finditer(text):
        word = match.group(0)
        if "{n}" not in word:
            continue
        # ⚠️ дырка сама содержит букву «n» — снимаем её до счёта букв
        runs = LETTER_RUN.findall(word.replace("{n}", " "))
        if not runs or GLUED_NOT.match(word) or HOLED_NOT.match(word):
            continue
        if word.lower() in known:
            continue
        # ⚠️ Меньше трёх букв на всё слово — не ник, а счёт: «{n}x{n}x{n}» в задаче
        # «QUICK MATHS! Solve:», «{n}k{n}k». У ника Minecraft не меньше трёх знаков.
        if sum(len(run) for run in runs) < 3:
            continue
        if len(runs) >= 2 or len(runs[0]) >= 3:
            out.add(word)
    return out

# служебные слова, которые под признак попадают, но ником не являются
NOT_NICK = {
    "item_lore", "item_name", "name_tag", "action_bar", "boss_bar",
    "skyblockru", "ru_ru", "en_us", "sb_stats", "sb_enchants",
    "vanilla_names", "sidebar_test", "stat_jargon", "co_op", "co_ops",
    # ⚠️ C418 — композитор Minecraft, его имя стоит в названиях музыкальных
    # дисков («C418 - cat»). Под признак «буквы с цифрой» попадает, ником
    # не является, и удалять такие записи нельзя.
    "c418",
    # ⚠️ ИМЯ ПОЛЯ, а не ник: «Click to inspect! collected_coins: {n}L».
    # 13.12 сторож удалил этот переведённый абзац из корпуса, и check_shrink
    # поймал пропажу перевода, бывшего в jar 0.2.40.
    "collected_coins",
    # ⚠️ «☠ You died.» — это САМ ИГРОК, а не ник: Hypixel пишет так о твоей
    # смерти, о чужой пишет «☠ <ник> died». Структурный признак их не
    # различает, поэтому слово названо явно.
    "you", "your",
}

# ⚠️ КОЛИЧЕСТВО, А НЕ НИК: «Dark Oak Log x512», «Gave you: … x32».
COUNT = re.compile(r"^x\d+$", re.I)

# Ключ локализации: «@enchantment.minecraft.fire_protection», «@item.minecraft.bow».
LOCALE_KEY = re.compile(r"@[A-Za-z0-9_.]+")

# Знак, записанный кодом внутри шаблона правила («\u222E»), — не ник: `11-stat-forms` перечисляет так
# значки характеристик, и сторож отправки принял 34 таких кода за чужие имена (25.12).
UNICODE_ESCAPE = re.compile(r"\\u[0-9A-Fa-f]{4}")
# ⚠️ ЦВЕТОВОЙ КОД — не буква слова. Ключи в словарях плоские, а ПЕРЕВОДЫ
# размечены: «§a{n}x§7 урона» — зелёное «{n}x». Признаки написания читали
# букву кода как начало слова, и «a{n}x» выходило «ником с цифрой внутри».
# 16.12 это остановило выкладку архивов: `check_release` смотрит и переводы,
# а новый признак `GLUED` объявил никами 175 значений словаря 96. Код меняем
# на ПРОБЕЛ, а не на пустоту: «Deals§c{n}x» иначе слиплось бы в «Deals{n}x».
COLOR_CODE = re.compile(r"§[0-9A-FK-ORa-fk-or]")

# ⚠️ УРОВЕНЬ, А НЕ НИК: «Bladesoul Lv200», «Wither Spectre Lv70» — так Hypixel
# подписывает поглощённые души в Soul Eater. Под признак «буквы с цифрой»
# такое попадает целиком, и сторож объявлял никами Lv25, Lv200, Lv750 —
# 12 «имён» из 27 в одном заходе.
LEVEL = re.compile(r"^Lv\d+$", re.I)

# ⚠️ КОД ОШИБКИ HYPIXEL, А НЕ НИК: «(INVALID_BID)», «(WRONG_TOKEN)»,
# «(PLAYER_TRANSFER_COOLDOWN)». Сервер пишет их В СКОБКАХ и ЗАГЛАВНЫМИ, а под
# признак «латиница с подчёркиванием» они подходят целиком — 13.08 сторож
# на них остановил круг сборки, объявив никами INVALID_BID и WRONG_TOKEN.
#
# ⚠️ Признак узкий НАРОЧНО: требуется И скобка, И сплошные заглавные с
# подчёркиванием. Ник заглавными существует, но в круглых скобках Hypixel
# его не печатает — там либо код ошибки, либо пометка вроде «(Offline 5d)».
ERROR_CODE = re.compile(r"\(([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\)")

# ⚠️ 16.12 — ТЕКСТ, НАБРАННЫЙ САМИМ ИГРОКОМ: поисковый запрос, команда.
#
# В релиз 0.2.41 уехал купленный абзац «Could not find any Bestiary mobs
# matching the query '<ник>'.»: игрок искал в бестиарии чужой ник, и абзац
# купили вместе с запросом (147 таких переводов в `96-paragraphs`). Ни один
# признак выше его не видел: ник из одних строчных букв, а «слово в кавычках
# после query» — не структура ника. Нашла проверка перед коммитом, не сторож.
#
# Признак — ФОРМА СТРОКИ СЕРВЕРА, в которую подставлен ввод игрока. Что там
# набрано, неважно: имя предмета, обрывок слова или чей-то ник — запись в
# любом случае годится одному человеку и раздаёт то, что он печатал. Поэтому
# точной записью такие строки не держим вовсе:
#   строка  — закрывается ПРАВИЛОМ с захватом («^To Auctions: (.+)$»);
#   абзац   — помечается «переводить нечего» (`mark_data_paragraphs`, класс
#             «запрос игрока»; `translate_tooltips.mark_typed` перед покупкой).
#
# Формы взяты ЗАМЕРОМ по дампу 16.12 (корпус абзацев и очередь строк, семьи
# с разным текстом в кавычках): абзацы — 112 + 47; строки — «To Auctions:»
# 761, «Recipes» 54, «Can't find item» 38, «Invalid recipe» 15, «Unknown
# command» 4. Новая форма сюда попадёт только после такого же замера: кавычки
# сами по себе признаком НЕ являются («Your "Box" Attributes are…», «Requires
# completing "Harvest for Shania"…» — имена из игры, а не ввод).
#
# ⚠️ Без «$» в конце: `check_release` спрашивает склейкой «ключ + перевод».
# ⚠️ Первые две формы — без закрывающей кавычки и без начала фразы: сервер
# рвёт сообщение на строки где придётся («…shards matching / the query 'x'.»,
# «…for 'wise / dragon'.»), и в очереди строк лежат именно обрывки
# («matching the query 'Habanero», «the query 'Breaking Power'.»). Купленный
# обрывок — такая же запись с вводом игрока, как целый абзац.
# Группа 1 — набранный текст.
#
# ⚠️ «Preset: <имя>» — имя набора участка сада, которое игрок ПРИДУМЫВАЕТ САМ
# («my pumpkins», «Farm two»; стандартные «Wheat», «Carrot» стоят на том же
# месте и от придуманных неотличимы). Кавычек у этой формы нет, и замер по
# кавычкам (`typed_shapes.py`) её не видит — нашёл `rule_mix`: захват правила
# «^Preset: (.+)$» на каждой строке свой. Купленных абзацев «Preset: <имя> /
# ⟨значок⟩ This plot has {n} ⟨значок⟩ Pests!» в выложенном `96` оказалось 34.
TYPED = [
    # апостроф перед буквой — часть запроса («miner's»), а не закрывающая кавычка
    re.compile(r"\bquery '((?:[^']|'(?=\w))+)"),
    re.compile(r"\bmuseum items for '((?:[^']|'(?=\w))+)"),
    re.compile(r"^Preset: (.+?)(?= [-]|$)"),
    # 16.12, вечер: то же имя набора в двух других формах — нашёл разбор семей
    # абзацев (в выложенном `96` лежало 18 купленных «You are pasting the <имя>
    # preset on Plot…», 10 из них с придуманными именами: строчными буквами, как слова).
    # Абзац закрывает шаблон семьи с дыркой {x}, строку чата — правило `30-chat`.
    re.compile(r"^You are pasting the (.+?) preset\b"),
    # Заметка группы в Party Finder: её пишет ЧУЖОЙ игрок («Note: lf carry»).
    # В выложенных `90` и `96` таких купленных лежало 29; ждали покупки ещё 1 064.
    # ⚠️ «Note:» бывает и ТЕКСТОМ ИГРЫ — шесть таких названы явно (замер 16.12:
    # все абзацы корпуса, начинающиеся с «Note:», и строка про рюкзак). Первая
    # версия знала три и объявила вводом «Note: Bids automatically increase…».
    # Новая игровая заметка сюда попадёт как «ввод» — тогда дописать начало.
    # ⚠️ 17.12: седьмая — «…when killing a monster. Note: Monsters already grant time
    # on death.» (способность Wyld Helmet). Она стоит В СЕРЕДИНЕ абзаца, замер 16.12
    # смотрел только абзацы, начинающиеся с «Note:», и `--fix` снял настоящий перевод
    # из выложенного `96`. Замер 17.12 — по всем абзацам корпуса с « Note: » где
    # угодно: перед заметкой игрока стоит «Floor …», «Tier» или «Current», иное — игра.
    re.compile(r"(?:^| )Note: (?!Some portals|Bids automatically|activating this will|Permanent fuel"
               r"|Subsequent attempts|If you have any items|Monsters already grant)(.+)"),
    re.compile(r"^Saved your preset named ([^.]+)"),
    re.compile(r"^(?:To )?Auctions: \"(.*?)\""),
    re.compile(r"^(?:To |\((?:\{n\}|[\d,]+)/(?:\{n\}|[\d,]+)\) )?\"(.*?)\" Recipes\b"),
    re.compile(r"^Can't find item with name '(.*?)'"),
    re.compile(r"^Invalid recipe '(.*?)'"),
    re.compile(r"^Unknown command\. Type \"/help\" for help\. \('(.*?)'\)"),
    # 17.12: НАЗВАНИЕ ГИЛЬДИИ придумывает чужой игрок («…join their guild, Some
    # Guild Name!» — рассылка приглашений; в выложенном `90` лежало 5 купленных).
    # Имя из нескольких слов, поэтому это не форма ника, а ввод: строку закрывает
    # правило `30-chat`. Замер по данным из игры: 67 разных названий в первой
    # форме, 2 во второй; «You joined …!» в других сообщениях сервера не встречен.
    re.compile(r" has invited you to join their guild, ([^!]+)!"),
    re.compile(r"^You joined (?!the |a |an )([^!]+)!"),
    # Чужой мод (шейдеры) пишет имя ФАЙЛА игрока; «(off)» — текст мода, не имя.
    re.compile(r"^Toggled shaders to (?!\(off\))([^!]+)!"),
]
# В кавычках только дырка («{x}» у шаблона семьи, «$1» у правила) — это не ввод.
# «Note: None» пишет сам сервер, когда заметки нет, — тоже не ввод (25.12).
TYPED_HOLE = re.compile(r"(?:\{[nsx]\}|\$\d|\s)+|None!?")
TYPED_MARK = "набрано игроком: "


def typed_text(text: str) -> str | None:
    """Текст, набранный игроком, если строка — одна из форм TYPED; иначе None.

    Пустые кавычки («Unknown command. … ('')») — ничего не набрано, такая
    запись одна на всех и остаётся законной.
    """
    for rule in TYPED:
        match = rule.search(text)
        if not match:
            continue
        value = match.group(1).strip()
        if value and not TYPED_HOLE.fullmatch(value):
            return value
    return None


# ⚠️ ЧИСТИМ ТОЛЬКО ТО, ЧТО СОБРАНО В ЖИВОЙ ИГРЕ. В остальных словарях ник
# внутри строки — часть ТЕКСТА HYPIXEL, а не данные игрока: реплики NPC
# упоминают ютуберов, названия дисков — композитора. Такие записи законны.
FROM_GAME = {"90-from-game.json", "96-paragraphs.json", "95-tooltips.json",
             # ⚠️ РЕЖИМНЫЕ СЛОВАРИ ЗАВЕЛИ ПОЗЖЕ, а список не пополнили —
             # и сторож печатал «чисто» при восьми чужих никах внутри.
             # Это записанная семья: список наблюдаемых не ломается,
             # он просто перестаёт покрывать то, что правят сегодня.
             # Условие для списка одно: словарь собран из ЖИВОЙ ИГРЫ.
             # `81-item-names` сюда НЕ берём — он из каталога сервера,
             # и признак даёт там ложное («Mithril Drill SX-R326»).
             # ⚠️ 22.12 — чек-лист собирается из ТОЙ ЖЕ очереди, что `90`, а в списке его не было: две
             # записи с чужим ником уехали к игрокам, и сторож печатал «чисто».
             "42-checklist.json",
             "01-full-icons.json", "02-full-names.json",
             "03-full-jargon.json", "04-full-strings.json"}
# Собраны из живой игры, но их ключи — ещё и источник имён (NPC, кнопки): в FROM_GAME их вносить нельзя,
# пропадут известные имена. Сторож их СМОТРИТ, а правит не он — рабочий файл и генератор.
LOOK_ONLY = {"29-nametags.json", "31-buttons.json", "41-headers.json",
             "98-paragraph-templates.json", "99-paragraph-rows.json"}

# ⚠️ НО У ЭТОГО ПРАВИЛА ЕСТЬ ВТОРАЯ ПОЛОВИНА, и она вскрылась 16.08. Реплика
# «[NPC] Goon: [MVP+] Invented_Name has betrayed us all by removing Mayor
# Aura's Work Harder perk» — это не текст про человека, а ШАБЛОН СЕРВЕРА,
# куда подставляется имя того, кто снял перк. С живым ником запись
# не совпадёт ни у кого, кроме одного игрока на свете: то есть чужое имя
# раздаётся вместе с модом, а пользы от записи ноль.
#
# Отличает их не словарь, а РОЛЬ имени в строке:
#   сюжет     «[NPC] Detective Amos: … [YOUTUBE] GDColon: sorry guys…»
#             имя часть сценки, обобщение сломало бы шутку — НЕ ТРОГАЕМ
#   подстановка «[MVP+] X has betrayed us all by removing …»
#             имя переменная — ОБОБЩАЕМ, и запись начинает работать у всех
#
# Машинно эти два случая не различить, поэтому раздел ниже НЕ ЧИНИТ и не
# роняет сборку: он показывает найденное, а решение принимают глаза.
RANKED = re.compile(r"\[(?:MVP\+*|VIP\+*|YOUTUBE|ADMIN|MOD|HELPER|GM|OWNER|PIG\+*)\]"
                    r"\s*([A-Za-z][A-Za-z0-9_]{2,15})")


def ranked_nicks() -> list[tuple[str, str, str]]:
    """
    Ник С РАНГОМ в любом словаре: (файл, ник, ключ).

    Ранг — признак железный: Hypixel печатает его только перед именем
    игрока. Поэтому смотреть можно ВСЕ словари, не боясь задеть прозу, —
    в отличие от признака «латиница с подчёркиванием», который однажды
    записал в ники C418 и код ошибки INVALID_BID.
    """
    out: list[tuple[str, str, str]] = []
    for path in sorted(PACKS.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for section in ("exact", "paragraphs", "glossary"):
            for key, value in (data.get(section) or {}).items():
                if not isinstance(value, str):
                    continue
                for nick in RANKED.findall(key):
                    if nick == "{s}" or nick.lower() in ("https", "http", "team"):
                        continue
                    out.append((path.name, nick, key))
    return out


def known_names() -> set[str]:
    """Имена NPC и локаций — их трогать нельзя.

    ⚠️ ГРУППУ «highlight» СЮДА БРАТЬ НЕЛЬЗЯ, и это стоило сторожу зрения.
    Она собрана из слов, которые Hypixel подсветил в чате, — а в строках
    «RARE REWARD! Demonick found …» подсвечен НИК ИГРОКА. Ники попадали
    в защищённые имена, сторож считал их законными и печатал «чисто»,
    пока в словаре лежали Demonick, NicksAreNamed, Fakename.
    Структурный признак сильнее: «highlight» говорит лишь «слово выделено»,
    а структура — «на этом месте стоит ник».
    """
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import protected
        groups = protected.collect_groups()
    except Exception:
        return set()
    out: set[str] = set()
    for group, items in groups.items():
        if group == "highlight":
            continue
        out |= {str(n).lower() for n in items}
    return out


def structural_nick(text: str) -> str | None:
    """Ник, найденный ПО СТРУКТУРЕ строки, а не по написанию.

    Возвращает само имя — его место в строке задано форматом Hypixel,
    поэтому признак не зависит от того, есть ли в нике цифры.
    """
    for rule in STRUCTURAL:
        match = rule.match(text)
        if match:
            name = match.group(2)
            # «{s}» уже обобщён — это не ник, а дырка.
            if name and "{s}" not in name and not HOLE_ONLY.fullmatch(name):
                return name
    return None


# ⚠️ 17.12 — «НИК» ИЗ ОДНИХ ЦИФР дамп уже превратил в «{n}»: «+{n} Unique Gift
# given! To {n}!». Имени в такой записи нет, обобщать нечего — а замена «{n}» на
# «{s}» в переводе перебила бы все числа («Вручено подарков: +{s}!»).
HOLE_ONLY = re.compile(r"(?:\{n\}|[\d.,])+")


# ⚠️ 17.12 — НИК ИЗ ДАННЫХ В НЕЗНАКОМОЙ ФОРМЕ. Дыру 17.12 показал не сторож,
# а сквозной поиск: ник, который хоть раз встретился в ЗНАКОМОЙ форме («<ник>
# found a Wither Essence!»), искали целым словом по всем записям — и он нашёлся
# в «Visit <ник>», «Teleported you to <ник>!», «<ник> activated a lever!», форм
# которых тут не было. Теперь этот поиск — часть сторожа. Он ничего не чинит и
# красит круг: находка — это НОВАЯ ФОРМА, её заводят в STRUCTURAL руками (тогда
# `--fix` обобщит запись), а слово игры, принятое за ник, — в NOT_NICK.
# Ники берутся из личных данных этой машины (дамп, очередь, архив) и наружу не
# идут: список лежит в `data/work` (закрыто от git), на экран — только «‹N›».
DUMP = Path("C:/MultiMC/instances/26.2/.minecraft/config/skyblockru/dump")
SEEN_CACHE = WORK / "nick_vocab_cache.json"
# Имена, которые сквозной поиск пропускает, но называть их в этом (открытом) файле
# нельзя: имя чужого острова голой записью в режимном словаре. Список — в закрытой
# от git папке; слово игры, принятое за ник, по-прежнему идёт в NOT_NICK.
SEEN_SKIP = WORK / "nick_vocab_skip.json"
DIGITS = re.compile(r"\d+")
NICK_SHAPE = re.compile(r"[A-Za-z0-9_{}]+")
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def strings_of(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from strings_of(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from strings_of(value)


def seen_nicks() -> set[str]:
    """Ники, виденные ПО СТРУКТУРЕ строки где угодно в данных из игры.

    Считается раз на состояние источников: подпись (время и размер файлов плюс
    сами формы) лежит рядом со списком, без перемен берётся готовый.
    """
    sources = [DUMP / "collected.json", DUMP / "untranslated.json",
               WORK / "from_game.json", WORK / "queue_archive.json", WORK / "queue_pick.json"]
    if DUMP.is_dir():
        sources += sorted(DUMP.glob("collected.json.before-*"))
    sources.append(WORK / "paragraphs.json")      # корпус: в счёт идёт только поле text
    sources = [p for p in sources if p.is_file()]
    stamp = [[p.name, p.stat().st_mtime_ns, p.stat().st_size] for p in sources]
    stamp.append([rule.pattern for rule in STRUCTURAL])
    try:
        cache = json.loads(SEEN_CACHE.read_text(encoding="utf-8"))
        if cache.get("stamp") == stamp:
            return set(cache.get("nicks") or [])
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    nicks: set[str] = set()
    for path in sources:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if path.name == "paragraphs.json":
            data = [str(row.get("text") or "") for row in (data.get("paragraphs") or [])]
        for text in strings_of(data):
            if not text or len(text) > 400:
                continue
            name = structural_nick(DIGITS.sub("{n}", COLOR_CODE.sub("", text)))
            if name:
                nicks.add(name.strip(".,!?:;'\"()[]"))
    try:
        SEEN_CACHE.write_text(json.dumps({"stamp": stamp, "nicks": sorted(nicks)},
                                         ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return nicks


def nick_vocab(known: set[str], packs: Path | None = None,
               vocab: set[str] | None = None) -> set[str]:
    """Ники для сквозного поиска: виденные по структуре минус слова самой игры.

    Слово ручного словаря или известное имя — текст игры, даже если оно однажды
    стояло на месте ника. `packs` и `vocab` подменяет проверка с подсаженной бедой.
    """
    packs = packs or PACKS
    vocab = seen_nicks() if vocab is None else vocab
    hand: set[str] = set()
    for path in sorted(packs.rglob("*.json")):
        if path.name in FROM_GAME:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        for section in ("exact", "paragraphs", "glossary"):
            for key in (data.get(section) or {}):
                hand.update(WORD.findall(key))
    try:
        skip = {str(n).lower() for n in json.loads(SEEN_SKIP.read_text(encoding="utf-8"))}
    except (OSError, json.JSONDecodeError, TypeError):
        skip = set()
    return {n for n in vocab
            if len(n.replace("{n}", "")) >= 4 and NICK_SHAPE.fullmatch(n)
            and n.lower() not in known and n.lower() not in NOT_NICK and n not in hand
            and n.lower() not in skip}


def has_seen_nick(text: str, vocab: set[str]) -> bool:
    """В тексте целым словом стоит ник из `nick_vocab`."""
    return not vocab.isdisjoint(NICK_SHAPE.findall(text))


def foreign_form_hits(known: set[str], packs: Path | None = None,
                      vocab: set[str] | None = None) -> list[tuple[str, str, str]]:
    """Записи словарей из игры, где стоит ник из данных, а `nicks_in` молчит.

    Возвращает (файл, раздел, запись с «‹N›» на месте ника). `packs` и `vocab`
    подменяет самопроверка — подсаженная беда не должна трогать настоящие файлы.
    """
    packs = packs or PACKS
    vocab = nick_vocab(known, packs, vocab)
    if not vocab:
        return []
    # ⚠️ Слово целиком, поиском по множеству: одно выражение на семьсот ников
    # перебирает их в каждой позиции каждого ключа — это десять секунд на круг.
    hits = []
    for path in sorted(packs.rglob("*.json")):
        if path.name not in FROM_GAME:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        for section in ("exact", "paragraphs", "glossary"):
            block = data.get(section)
            if not isinstance(block, dict):
                continue
            for key in block:
                if not has_seen_nick(key, vocab) or nicks_in(key, known):
                    continue
                hits.append((path.name, section, NICK_SHAPE.sub(
                    lambda m: "‹N›" if m.group(0) in vocab else m.group(0), key)))
    return hits


# Слева от ника — не буква, либо ЦВЕТОВОЙ КОД: в размеченном переводе ник стоит
# сразу за ним («§rНик §r§eустановил…»), и буква кода — не часть слова. Без этой
# оговорки 17.12 ключ обобщился, а ник в переводе режимного словаря остался.
NICK_LEFT = r"(?:(?<=§[0-9A-FK-ORa-fk-or])|(?<![A-Za-z0-9_{}]))"
NICK_RIGHT = r"(?![A-Za-z0-9_{}])"


def swap_nick(text: str, nick: str, flags: int = 0) -> str:
    """Ник -> «{s}» ЦЕЛЫМ СЛОВОМ: короткий ник иначе правит и чужие слова."""
    return re.sub(NICK_LEFT + re.escape(nick) + NICK_RIGHT, "{s}", text, flags=flags)


def generalized(text: str) -> str:
    """Строка с ником, заменённым на дырку «{s}».

    ⚠️ NOT_NICK СПРАШИВАЕМ И ЗДЕСЬ. Признак структурный, то есть слепой
    к написанию: «☠ You fainted from pressure.» подходит под форму смерти,
    а «You» — это САМ ИГРОК, и обобщать его нельзя. `nicks_in` этот список
    спрашивал, а `generalized` — нет, и расхождение вылезло 26.08 при
    расширении форм: строка про свою смерть превращалась в чужую.
    """
    for rule in STRUCTURAL:
        match = rule.match(text)
        name = match.group(2) if match else None
        if not name or "{s}" in name or HOLE_ONLY.fullmatch(name):
            continue
        if name.lower() in NOT_NICK:
            continue
        start, end = match.span(2)
        return text[:start] + "{s}" + text[end:]
    return text


def nicks_in(text: str, known: set[str]) -> set[str]:
    out = set()
    # ⚠️ Ввод игрока ищем ПЕРВЫМ и по сырому тексту: это не «слово, похожее на
    # ник», а форма строки, и список известных имён её не оправдывает —
    # «To Auctions: "Aspect of the End"» такая же поштучная запись.
    typed = typed_text(text)
    if typed:
        out.add(TYPED_MARK + typed[:32])
    # ⚠️ КЛЮЧ ЛОКАЛИЗАЦИИ — не ник. Ванильные зачарования лежат в переводе
    # как «@enchantment.minecraft.fire_protection VII»: мод разворачивает
    # такой ключ через клиент игрока. Признак «буквы с подчёркиванием»
    # принимал «fire_protection» за имя игрока и 10.08 остановил релиз.
    text = LOCALE_KEY.sub(" ", text)
    # ⚠️ КОД ОШИБКИ в скобках — тоже не ник, и снимается ДО поиска, как ключ
    # локализации выше: иначе «(INVALID_BID)» останавливает сборку.
    text = ERROR_CODE.sub(" ", text)
    text = UNICODE_ESCAPE.sub(" ", text)
    # Структурный признак идёт ПЕРВЫМ: он видит то, чего не видит написание.
    structural = structural_nick(text)
    if structural:
        low = structural.lower()
        if low not in known and low not in NOT_NICK:
            out.add(structural)
    # признаки НАПИСАНИЯ — по тексту без цветовых кодов (см. COLOR_CODE)
    text = COLOR_CODE.sub(" ", text)
    out |= holed_nicks(text, known)
    for word in NICK.findall(text):
        low = word.lower()
        if low in known or low in NOT_NICK:
            continue
        if COUNT.match(word) or LEVEL.match(word):
            continue
        # «{n}» и «{s}» — наши дырки, а не ники
        if word.startswith("{") or "_" == word or word.isdigit():
            continue
        out.add(word)
    return out


def safe_key(line: str, translated: str, known: set[str]) -> str | None:
    """Ключ для словаря из ЖИВОЙ строки — обобщённый и без чужого ника.

    ⚠️ ЗАЧЕМ ОДНА ФУНКЦИЯ НА ВСЕХ. Режимные генераторы (`gen_full_names`,
    `gen_full_icons`, `gen_full_jargon`) строят точную запись ИЗ СТРОКИ ДАМПА,
    то есть из того, что игрок реально видел. А видел он и чужие ники:
    «☠ Fakey_Example was killed by Old Wolf.» Перевод при этом пришёл ПРАВИЛОМ
    и годится всем, а точная запись замораживает его на одном человеке —
    совпадения не будет ни у кого, зато чужое имя уедет в раздачу.

    Чиним ОБОБЩЕНИЕМ, а не пропуском (записанное правило проекта): обобщённая
    запись работает у всех и никого не называет. Не обобщилось — не берём.

    Возвращает ключ либо None, если строку брать нельзя.
    """
    key = generalized(line)
    if nicks_in(key, known):
        return None
    # дырок должно быть поровну: `fillNumbers` подставляет их ПО ПОРЯДКУ,
    # и лишняя дырка в ключе получила бы чужое значение
    if any(key.count(hole) != translated.count(hole) for hole in ("{s}", "{n}")):
        return None
    return key


GATE_NICK, GATE_TYPED, GATE_SEEN = "чужой ник", "ввод игрока", "ник из данных"


def gate(known: set[str] | None = None, vocab: set[str] | None = None):
    """Ворота покупки: функция «текст -> почему не покупаем» (None — можно).

    ⚠️ ЗАЧЕМ ОДНА ФУНКЦИЯ НА ВСЕХ (18.12). Покупка абзацев спрашивала сторож
    сама, покупка строк не спрашивала вовсе: строка с чужим ником уходила на
    перевод, и сторож ловил запись уже в словаре — после денег. Замер 18.12:
    в слое «покупка» 469 таких строк из 11 951 (составы групп подземелий
    «[класс] ник [Lv{n}]», счёт игроков в панели, фразы чата с ником).

    Признак РОВНО тот, которым сторож потом судит ключи словарей из игры:
    `nicks_in` (ник по написанию и по форме строки, ввод игрока) плюс ник из
    данных в незнакомой форме (`has_seen_nick`). Разойдутся — купленное снова
    будет сниматься после покупки.

    Ворота не помечают и не обобщают: строку с ником правильно обобщить в «{s}»
    формой STRUCTURAL и купить один раз на всех. Ложное срабатывание чинится
    здесь же (NOT_NICK, известные имена), а не обходом ворот: запись, которую
    сторож считает ником, до раздачи всё равно не дойдёт.

    `known` и `vocab` подменяет самопроверка; обычный вызов — без аргументов
    (сбор известных имён — около десяти секунд, поэтому звать один раз).
    """
    known = known_names() if known is None else known
    vocab = nick_vocab(known) if vocab is None else vocab

    def blocked(text: str) -> str | None:
        hits = nicks_in(text, known)
        if hits:
            typed_only = all(hit.startswith(TYPED_MARK) for hit in hits)
            return GATE_TYPED if typed_only else GATE_NICK
        if has_seen_nick(text, vocab):
            return GATE_SEEN
        return None

    return blocked


# ⚠️ ВОРОТА — НА КАЖДОМ ПУТИ, и это проверяется, а не помнится. Инструмент, который
# шлёт текст модели (вызов создания сообщения или пачки) либо отбирает и вливает
# строки очереди, обязан звать `check_nicknames.gate()`. Кому ворота не нужны —
# записан здесь с причиной; новый инструмент сюда сам не попадёт, и сторож
# покажет его, пока в нём не появятся ворота или причина в этом списке.
API_CALL = re.compile(r"\.messages\.(?:batches\.)?create\(")
GATE_CALL = re.compile(r"check_nicknames\.gate\(")
GATED_PATHS = ("pick_queue.py",)      # в API не ходит, но отбирает строки и вливает переводы
NO_GATE = {
    "translate_dialogues.py": "реплики NPC взяты с вики, а не из живой игры",
    "color_chat.py": "красит готовые переводы, текст не меняется — сторож их уже видел",
    "color_lore.py": "красит готовые переводы, текст не меняется — сторож их уже видел",
    "gen_enchants.py": "названия и описания зачарований, имён игроков там нет",
}


def ungated_buyers(tools: Path | None = None) -> list[str]:
    """Инструменты, которым ворота покупки положены, а вызова `gate()` в них нет."""
    tools = tools or Path(__file__).resolve().parent
    out = []
    for path in sorted(tools.glob("*.py")):
        try:
            source = path.read_text(encoding="utf-8")
        except OSError:
            continue
        needs = bool(API_CALL.search(source)) or path.name in GATED_PATHS
        if needs and path.name not in NO_GATE and not GATE_CALL.search(source):
            out.append(path.name)
    return out


def scan_pack(path: Path, known: set[str]) -> list[tuple[str, str, set[str]]]:
    """Записи словаря, в ключе которых есть ник."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    found = []
    for section in ("exact", "paragraphs", "glossary"):
        block = data.get(section)
        if not isinstance(block, dict):
            continue
        for key in block:
            hits = nicks_in(key, known)
            if hits:
                found.append((section, key, hits))
    return found


def drop_from(path: Path, keys: set[str], sections: tuple[str, ...]) -> int:
    """Убрать ключи из указанных секций файла."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0
    removed = 0
    for section in sections:
        block = data.get(section)
        if not isinstance(block, dict):
            continue
        for key in list(block):
            if key in keys:
                del block[key]
                removed += 1
    if removed:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return removed


def generalize_in(path: Path, sections: tuple[str, ...], known: set[str],
                  warn: bool = True) -> tuple[int, int]:
    """Ник -> «{s}» там, где он найден ПО СТРУКТУРЕ. Возвращает (обобщено, слито).

    ⚠️ Обобщение лучше удаления: «RARE REWARD! {s} found …» полезен ВСЕМ
    игрокам и никого не называет, а удалённая запись — просто потерянный
    перевод, который завтра купят заново.

    ⚠️ Ник меняем И В ПЕРЕВОДЕ: движок подставляет «{s}» по порядку, и если
    дырка есть в ключе, а в переводе стоит чужое имя — на экране будет чужой
    ник вместо своего.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return 0, 0
    changed = merged = 0
    for section in sections:
        block = data.get(section)
        if not isinstance(block, dict):
            continue
        for key in list(block):
            nick = structural_nick(key)
            if not nick or nick.lower() in known or nick.lower() in NOT_NICK:
                continue
            fresh = generalized(key)
            if fresh == key:
                continue
            value = block.pop(key)
            if isinstance(value, str) and nick in value:
                value = swap_nick(value, nick)
            if fresh in block:
                merged += 1          # такой шаблон уже есть — лишняя копия
                continue             # и перевод у него свой, проверенный: не затираем
            changed += 1
            block[fresh] = value
            # ⚠️ Дырок в ключе и переводе должно быть поровну: перевод, в котором
            # ника не было («Приглашение в гильдию истекло.»), после обобщения
            # теряет имя — такое правят руками в рабочем файле.
            if warn and isinstance(value, str) and fresh.count("{s}") != value.count("{s}"):
                print("      ⚠️ %s: в переводе другое число {s} — поправить руками: %s"
                      % (path.name, fresh[:70]))
    if changed or merged:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return changed, merged


# Самопроверка признака «ввод игрока»: подсаженная беда и обратный край.
# ⚠️ Механика, а не данные: строки свои, словари не читаются. Идёт при КАЖДОМ
# запуске — сторож стоит в круге `refresh.py`, значит и проверка в круге.
TYPED_CASES = [
    # беда 16.12: ник из одних строчных букв в запросе — прежние признаки слепы
    ("Could not find any Bestiary mobs matching the query 'somelowercasename'.", True),
    ("Could not find any museum items matching the query 'gal's'.", True),
    ("View all of the museum items for 'ancestral spade'.", True),
    # обрывки того же сообщения — так оно лежит в очереди СТРОК
    ("matching the query 'Habanero", True),
    ("the query 'Breaking Power'.", True),
    ("query 'Sea'.", True),
    ("View all of the museum items for 'wise", True),
    ("matching the query 'miner's'.", True),
    # имя набора участка сада: строка и купленный абзац целиком
    ("Preset: my pumpkins", True),
    ("Preset: Wheat", True),
    ("Preset: Farm two  This plot has {n}  Pests!", True),
    ("You are pasting the melon rows preset on Plot - {n} using Inventory resources.", True),
    ("You are pasting the Cactus preset on Plot - {n} using Bazaar resources.", True),
    ("You are pasting the Wild Rose preset", True),                      # обрывок из очереди строк
    ("Saved your preset named spare.", True),
    ("Saved your preset named spare. Набор spare сохранён.", True),      # ключ с переводом одной строкой
    ("Note: lf carry", True),
    ("Dungeon: The Catacombs Floor: Floor V Note: need healer", True),
    ("Current Note: stun", True),
    ("Note: lf carry Заметка: lf carry", True),                         # так спрашивает check_release
    ('To Auctions: "wise dragon"', True),
    ('Auctions: "aspect"', True),
    ('"sack" Recipes', True),
    ('To "Fish Bait" Recipes', True),
    ('({n}/{n}) "sack" Recipes', True),
    ('(2/3) "sack" Recipes', True),
    ("Can't find item with name 'Torrhus Belt'", True),
    ("Unknown command. Type \"/help\" for help. ('statd')", True),
    # так спрашивает check_release: ключ и перевод одной строкой
    ("Invalid recipe 'CHEST'. Неверный рецепт 'CHEST'.", True),
    ('To Auctions: "glacite" К аукционам: "glacite"', True),
    # 17.12: название гильдии и имя файла шейдеров
    ("{s} has invited you to join their guild, Some Guild Name!", True),
    ("Somenick has invited you to join their guild, SomeGuild!", True),
    ("You joined Some Guild Name!", True),
    ("Toggled shaders to SomePack_r{n}.zip!", True),
    # --- обратный край: похоже, но не ввод ---
    ("Toggled shaders to (off)!", False),                                # текст мода
    ("{s} has invited you to join their guild, $2!", False),            # правило
    ("You joined the party!", False),
    ("You joined a rift instance {n} time using this infusion.", False),
    ("Unknown command. Type \"/help\" for help. ('')", False),          # ничего не набрано
    ("Could not find any shards matching the query '{x}'.", False),     # дырка шаблона
    ("View all of the museum items for '{s}'.", False),
    ("You are pasting the {x} preset on Plot - {n} using Inventory resources.", False),   # шаблон семьи
    ("Saved your preset named {n}.", False),                             # имя — число, запись одна на всех
    ("You can't change the preset of this plot!", False),
    ("Store the selected plot as a custom preset that can be copied over to a different plot.", False),
    ("Note: If you have any items stored in a legacy backpack, they will be safely transferred.", False),
    ("Note: Some portals are available in various collections with cheap recipes!", False),
    ("Note: {x}", False),
    ("Note: Bids automatically increase the duration of auctions.", False),
    ("Note: Subsequent attempts today will cost XP levels.", False),
    ("Ability: Helmets All The Way Down Regain +{n} when killing a monster. Note: Monsters already grant time on death.", False),
    ("Notes about this item", False),
    ("To Auctions Browser", False),
    ("Auctions: Sellers", False),                                        # без кавычек — не запрос
    ("Enchanting Recipes", False),
    ("Enchanted Diamond Minion Recipes", False),
    ('Your "Box" Attributes are {n}%→+{n}% stronger.', False),          # имя из игры
    ('Requires completing "Harvest for Shania" in order to complete by yourself...', False),
    ("Search through all of the mobs in the Bestiary.", False),
    ("Unknown command. Did you mean:", False),
    ("Could not find any Forge Recipes matching that query.", False),    # запроса в тексте нет
    ("Could not find any shards matching", False),                       # первая строка без ввода
    ("Query:", False),
    ("Current search: None!", False),
    ("Preset: {x}  This plot has {n}  Pests!", False),      # шаблон семьи
    ("Click to change the Preset: of this plot", False),                # не с начала строки
    (" This plot has {n}  Pests!", False),
]


# Ник по структуре и ник с «{n}» внутри: беда 16.12 и обратный край. Ники свои.
NICK_CASES = [
    ("Abcde{n}fg found a Wither Essence! Everyone gains an extra essence!", True),
    ("lowercasenick found a Wither Essence! Everyone gains an extra essence!", True),
    ("Abcde{n}fg disconnected and became a ghost.", True),
    ("somenick fell into the void.", True),
    ("❣ Somenick is reviving Othernick!", True),
    ("❣ {s} is reviving Othernick!", True),
    ("Online Guild Members: somenick", True),
    ("Hello Abcde{n}fg, welcome", True),                   # формы нет — ловит слитная дырка
    ("§7Привет, §bAbcde{n}fg§7, заходи", True),            # ник за цветовым кодом виден
    # беда 17.12: ник из одних букв в форме, которой не было, и цифра у края слова
    ("Visit somenick", True),
    ("Visit Somenick (More...)", True),
    ("Teleported you to somenick!", True),
    ("Somenick activated a lever! ({n}/{n})", True),
    ("somenick completed a device! ({n}/{n})", True),
    ("LOOT SHARE! You received {n} Titanoboa Shards for assisting somenick!", True),
    ("LOOT SHARE You received a Miner Zombie Shard for assisting Somenick!", True),
    ("SkyBlock Report somenick for cross teaming", True),
    ("SkyBlock Report somenick's chat", True),
    ("Somenick suffocated.", True),
    ("The guild invite from Somenick has expired.", True),
    ("Hello Abcde{n}, welcome", True),                     # формы нет — цифра в конце ника
    ("Hello {n}abcde, welcome", True),                     # цифра в начале
    ("{n}a{n}Bcde formed a tether with you!", True),
    ("Item sold to somenick for a marvelous {n} coins, gg!", True),
    ("Press this button to invite Somenick to your Lime profile!", True),
    ("Привет, §bAbcde{n}§7!", True),
    # беда 22.12: ник — одно слово из букв, на месте {s} у записи-двойника
    ("PUZZLE FAIL! somenick was fooled by Melrose! Yikes!", True),
    ("Co-op with Somenick", True),
    ("✖ Somenick is not on Hypixel!", True),
    ("somenick is currently Hunting this monster with a Huntaxe. Don't kill it!", True),
    ("SHINING! Somenick caught their first DIAMOND Gusher!", True),
    ("Somenick fell to their death.", True),
    ("[NPC] Sirius: Somenick placed a bid of {n} Coins!", True),
    # --- обратный край ---
    ("PUZZLE FAIL! {s} was fooled by Melrose! Yikes!", False),
    ("Co-op with {s}", False),
    ("{s} fell to their death.", False),
    ("[NPC] Sirius: {s} placed a bid of {n} Coins!", False),
    ("Co-op with friends", False),
    ("✖ {s} is not on Hypixel!", False),
    ("Visit Island", False),                               # кнопка, а не ник
    ("Visit {s}", False),
    ("Teleported you to {s}!", False),
    ("Item sold to {s} for a marvelous {n} coins, gg!", False),
    ("+{n} Unique Gift given! To {n}!", False),            # «ник» из одних цифр — имени нет
    ("You suffocated.", False),                            # сам игрок
    ("Use cost: {n}m{n}s  Rift Time", False),              # время
    ("Until ready: {n}h{n}m{n}s", False),
    ("grants +{n} Stack to all players on the island for {n}min.", False),
    ("{n}ball: You cannot damage me that way! Muahaha.", False),   # моб, а не игрок
    ("Changes the color of an armor piece to #FFE{n}!", False),    # цвет
    ("Animates the color of an armor piece between #{n}B{n}C{n}D and #{n}E{n}B{n}C!", False),
    ("Enchanting Lv{n} {n}th x{n} {n}k T{n}", False),      # короче трёх букв — метки игры
    ("{n}RD SPOOKY FESTIVAL", False),
    ("QUICK MATHS! Solve: {n}x{n}x{n}", False),            # счёт, а не слово
    ("HOTF: {n}k{n}k (+{n})", False),
    ("Даёт §b{n}x§7 опыта против §aзомби§7.", False),      # цветовой код, а не буква слова
    ("до уровня {n}:§e {n}% {n}§6/§e{n}M", False),
    ("{s} found a Wither Essence! Everyone gains an extra essence!", False),
    ("❣ {s} is reviving {s}!", False),
    ("You died and became a ghost.", False),
    ("Request join for Hub #{n} (mini{n}CD)...", False),   # имя сервера
    ("Color: ACE{n}AF", False),                            # цвет
    ("Current: mega{n}C ({n}/{n})", False),
    ("Server closing: {n}:{n} m{n}B", False),
    ("Mithril Drill SX-R{n}", False),                      # число с краю слова
    ("Tier {n} of {n}", False),
    ("Online Guild Members: {s}", False),
]


# Замена ника на «{s}» в переводе: (текст, ник, что должно выйти).
SWAP_CASES = [
    ("Игрок Somenick вышел", "Somenick", "Игрок {s} вышел"),
    ("§4☄ §rSomenick §r§eустановил кристалл", "Somenick", "§4☄ §r{s} §r§eустановил кристалл"),
    ("§bAbc{n}§7 вышел", "Abc{n}", "§b{s}§7 вышел"),
    ("Maximum для Max", "Max", "Maximum для {s}"),              # целым словом
    ("Подарков: +{n}! Игроку Somenick!", "Somenick", "Подарков: +{n}! Игроку {s}!"),
]


def selftest_foreign() -> int:
    """Сквозной поиск «ник из данных»: подсаженная беда и обратный край.

    Словари и ники свои, во временной папке — настоящие файлы не читаются.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "ru_ru"
        base.mkdir()
        (base / "90-from-game.json").write_text(json.dumps({"exact": {
            "Hello there Plantednick how are you": "-",          # беда: формы такой нет
            "Hello there Gameword how are you": "-",             # слово игры, не ник
            "Plantednick found a Wither Essence! Everyone gains an extra essence!": "-",
            "Nothing to see here": "-",
        }}), encoding="utf-8")
        (base / "20-ui.json").write_text(json.dumps({"exact": {"Gameword of the day": "-"}}),
                                         encoding="utf-8")
        hits = foreign_form_hits(set(), Path(tmp), {"Plantednick", "Gameword", "Abc"})
    got = sorted(form for _name, _section, form in hits)
    want = ["Hello there ‹N› how are you"]     # знакомую форму ловит nicks_in, сюда она не идёт
    if got != want:
        print(f"  ⚠️ ник из данных: ждали {want}, вышло {got}")
        return 1
    return 0


# Ворота покупки: (текст, что должны ответить). Ники придуманы; «Plantednick»
# подсажен в словарь ников самопроверки, имён игры в ней нет.
GATE_CASES = [
    ("[B] Abcde{n} [Lv{n}]", GATE_NICK),                       # цифра у края ника
    ("[M] Some_nick [Lv{n}]", GATE_NICK),                      # подчёркивание
    ("Somenick suffocated.", GATE_NICK),                       # форма строки
    ("You joined Some Guild Name!", GATE_TYPED),               # название гильдии
    ("Plantednick picked up an Energy Crystal!", GATE_SEEN),   # одни буквы, формы такой нет
    ("[B] Plantednick [Lv{n}]", GATE_SEEN),
    ("You picked up an Energy Crystal!", None),
    ("{s} picked up an Energy Crystal!", None),
    ("[B] {s} [Lv{n}]", None),
    ("+{n} Foraging Experience", None),
    ("You joined the party!", None),
    ("Plantednickname is not that nick", None),                # целым словом, а не куском
]


def selftest_gate() -> int:
    """Ворота покупки и сторож «покупка без ворот»: подсадка и обратный край."""
    import tempfile

    bad = 0
    blocked = gate(set(), {"Plantednick"})
    for text, expect in GATE_CASES:
        got = blocked(text)
        if got != expect:
            bad += 1
            print(f"  ⚠️ ворота покупки: ждали {expect}, вышло {got}: {text}")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        call = "client.messages." + "create(model=MODEL)\n"
        batch = "client.messages.batches." + "create(requests=requests)\n"
        (base / "buys_bare.py").write_text(call, encoding="utf-8")                  # беда
        (base / "buys_batch_bare.py").write_text(batch, encoding="utf-8")           # беда
        (base / "buys_gated.py").write_text(
            "import check_nicknames\nblocked = check_nicknames." + "gate()\n" + call, encoding="utf-8")
        (base / "color_lore.py").write_text(call, encoding="utf-8")                 # в списке причин
        (base / "pick_queue.py").write_text("print('отбор без ворот')\n", encoding="utf-8")  # беда
        (base / "reads_only.py").write_text("print('в API не ходит')\n", encoding="utf-8")
        got = ungated_buyers(base)
    want = ["buys_bare.py", "buys_batch_bare.py", "pick_queue.py"]
    if got != want:
        bad += 1
        print(f"  ⚠️ покупка без ворот: ждали {want}, вышло {got}")
    return bad


def selftest() -> int:
    """Число сломанных случаев признака «ввод игрока» и признаков ника."""
    bad = selftest_foreign() + selftest_gate()
    for text, nick, expect in SWAP_CASES:
        got = swap_nick(text, nick)
        if got != expect:
            bad += 1
            print(f"  ⚠️ замена ника: ждали {expect!r}, вышло {got!r}")
    for text, expect in NICK_CASES:
        got = bool(nicks_in(text, set()))
        if got != expect:
            bad += 1
            print(f"  ⚠️ ник: ждали {expect}, вышло {got}: {text}")
    for text, expect in TYPED_CASES:
        got = bool(typed_text(text))
        seen = any(hit.startswith(TYPED_MARK) for hit in nicks_in(text, set()))
        if got != expect or seen != expect:
            bad += 1
            print("  СЛОМАНО признак ввода: %s — ждали %s, typed_text %s, nicks_in %s"
                  % (text[:70], "находку" if expect else "тишину", got, seen))
    return bad


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    fix = "--fix" in sys.argv
    broken = selftest()
    if broken or "--selftest" in sys.argv:
        print("самопроверка признака «ввод игрока»: случаев %d, сломано %d"
              % (len(TYPED_CASES), broken))
        if broken:
            return 2
        if "--selftest" in sys.argv:
            return 0
    known = known_names()

    total_keys: set[str] = set()
    all_nicks: set[str] = set()
    print("=== НИКИ В СЛОВАРЯХ ===")
    for path in sorted(PACKS.rglob("*.json")):
        if path.name not in FROM_GAME | LOOK_ONLY:
            continue
        found = scan_pack(path, known)
        if not found:
            continue
        print("  %s — записей %d" % (path.name, len(found)))
        for section, key, hits in found[:6]:
            all_nicks |= hits
            print("      [%s] %s" % (section, key[:64]))
        if len(found) > 6:
            print("      ... ещё %d" % (len(found) - 6))
        for section, key, hits in found:
            total_keys.add(key)
            all_nicks |= hits

    ranked = ranked_nicks()
    if ranked:
        print()
        print("=== НИК С РАНГОМ (смотреть глазами: сюжет или подстановка?) ===")
        for name, nick, key in ranked[:12]:
            print("  %-24s %-18s %s" % (name, nick, key[:60]))
        if len(ranked) > 12:
            print("  ... ещё %d" % (len(ranked) - 12))
        print("  Шаблон сервера («[MVP+] X has betrayed us all…») — обобщить в {s}:")
        print("  с живым ником он не совпадёт ни у кого. Сюжетную сценку — оставить.")

    foreign = foreign_form_hits(known)
    if foreign:
        print()
        print("=== НИК ИЗ ДАННЫХ В НЕЗНАКОМОЙ ФОРМЕ: записей %d ===" % len(foreign))
        forms: dict[str, int] = {}
        for name, _section, form in foreign:
            forms[name[:2] + " " + form] = forms.get(name[:2] + " " + form, 0) + 1
        for form, count in sorted(forms.items(), key=lambda kv: -kv[1])[:15]:
            print("  %3d  %s" % (count, form[:110].replace("\n", " ⏎ ")))
        if len(forms) > 15:
            print("  ... ещё форм: %d" % (len(forms) - 15))
        print("  Сторож такую запись не чинит. Это новая форма строки с ником — завести её")
        print("  в STRUCTURAL (тогда --fix обобщит запись в {s}); слово игры — в NOT_NICK.")

    stale = archive_hits(known)
    if stale:
        print()
        print("=== АРХИВ ОЧЕРЕДИ: переводов с ником или вводом игрока — %d ===" % len(stale))
        print("  В словаре их уже нет, но `export_pack` берёт переводы отсюда: строка вернётся")
        print("  в словарь, как только снова попадёт в очередь.")

    ungated = ungated_buyers()
    if ungated:
        print()
        print("=== ПОКУПКА БЕЗ ВОРОТ: %s ===" % ", ".join(ungated))
        print("  Инструмент шлёт текст на перевод (или отбирает строки) и не спрашивает")
        print("  `check_nicknames.gate()`: строка с чужим ником будет куплена, а запись снимется")
        print("  уже после денег. Поставить ворота или записать причину в NO_GATE.")

    if not total_keys and not stale:
        if foreign or ungated:
            return 1
        print("  чисто — ников не найдено")
        return 0

    if total_keys:
        print()
        print("ников: %d — %s" % (len(all_nicks), ", ".join(sorted(all_nicks))))
        print("записей к удалению: %d" % len(total_keys))

    if not fix:
        print("\nпоказ — ничего не изменено (--fix уберёт)")
        return 1

    # ⚠️ СПЕРВА ОБОБЩАЕМ, ПОТОМ УДАЛЯЕМ. Порядок важен: обобщённая запись
    # («RARE REWARD! {s} found …») перестаёт содержать ник и в список
    # на удаление уже не попадает — то есть перевод сохраняется.
    print("\n=== ОБОБЩАЮ (ник -> {s}) ===")
    targets = [p for p in sorted(PACKS.rglob("*.json")) if p.name in FROM_GAME]
    for path in targets:
        did, dup = generalize_in(path, ("exact", "paragraphs", "glossary"), known)
        if did or dup:
            print("  %-28s +%d обобщено%s"
                  % (path.name, did, (", %d слито с готовым" % dup) if dup else ""))
    for name, sections in (("from_game.json", ("exact",)),
                           ("queue_archive.json", ("ru",)),
                           ("queue_pick.json", ("exact",))):
        path = WORK / name
        if path.is_file():
            # у очереди значение — не перевод, а откуда строка: дырки там не сверяем
            did, dup = generalize_in(path, sections, known, warn=(name == "queue_archive.json"))
            if did or dup:
                print("  %-28s +%d обобщено  (источник)" % (name, did))
    added, joined = generalize_corpus(known)
    if added or joined:
        print("  %-28s +%d обобщённых абзацев, %d слито с готовым  (источник)"
              % ("paragraphs.json", added, joined))
    gone = drop_generalized_from_corpus(targets, known)
    if gone:
        print("  %-28s %d заглушено  (источник: обобщённая форма уже в словаре)"
              % ("paragraphs.json", gone))

    # Что осталось после обобщения — ник не на своём месте, такое удаляем.
    total_keys = set()
    for path in targets:
        for _section, key, _hits in scan_pack(path, known):
            total_keys.add(key)
    # обобщение прошло и по архиву — что в нём осталось, снимаем вместе с остатком
    stale = archive_hits(known)
    if not total_keys and not stale:
        print("\nвсё обобщено — удалять нечего")
        return 1 if foreign or ungated else 0

    print("\n=== УБИРАЮ ОСТАТОК ===")
    total_keys |= stale
    for path in targets:
        gone = drop_from(path, total_keys, ("exact", "paragraphs", "glossary"))
        if gone:
            print("  %-28s -%d" % (path.name, gone))

    # ⚠️ И в источниках: словарь пересобирается из них, иначе ники вернутся
    for name, sections in (("from_game.json", ("exact",)),
                           ("queue_archive.json", ("ru", "exact")),
                           ("queue_pick.json", ("exact",))):
        path = WORK / name
        if path.is_file():
            gone = drop_from(path, total_keys, sections)
            if gone:
                print("  %-28s -%d  (источник)" % (name, gone))
    gone = drop_from_corpus(total_keys)
    if gone:
        print("  %-28s %d заглушено  (источник)" % ("paragraphs.json", gone))
    return 1 if foreign or ungated else 0


def archive_hits(known: set[str]) -> set[str]:
    """Переводы в архиве очереди, в ключе которых сторож видит ник или ввод игрока.

    ⚠️ 17.12: `--fix` чистил источники только по ключам, найденным В СЛОВАРЕ. Запись,
    снятая из словаря раньше (или не попавшая в него), оставалась в архиве с
    переводом — 11 таких лежало с 16.12 — и ждала случая вернуться.
    """
    path = WORK / "queue_archive.json"
    try:
        block = json.loads(path.read_text(encoding="utf-8")).get("ru")
    except (OSError, json.JSONDecodeError, AttributeError):
        return set()
    if not isinstance(block, dict):
        return set()
    return {key for key in block if nicks_in(key, known)}


def drop_from_corpus(keys: set[str]) -> int:
    """Убирает абзацы с никами из КОРПУСА.

    ⚠️⚠️ Без этого чистка не держится. `96-paragraphs.json` собирается из
    корпуса (`merge_paragraphs`), поэтому вычищенные из словаря ники
    возвращались при первой же пересборке — за один вечер трижды, и каждый
    раз сторож честно краснел, а я честно чистил не то место.
    ⚠️ Абзац УДАЛЯЕМ целиком, а не обобщаем: там списки игроков
    («Players: - X - Y - Z»), у другого игрока в них другие имена, и перевод
    ему бесполезен.
    """
    path = WORK / "paragraphs.json"
    if not path.is_file():
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    paras = data.get("paragraphs")
    if not isinstance(paras, list):
        return 0
    stripped = {k.strip() for k in keys}
    left = []
    gone = 0
    for p in paras:
        text = str(p.get("text") or "")
        if not (text in keys or text.strip() in stripped):
            left.append(p)
            continue
        gone += 1
        # ⚠️ Абзац не удаляем, а ГЛУШИМ: удалённый вернётся из дампа при первой
        # пересборке корпуса уже без пометки — и встанет в очередь на покупку.
        # Перевод снимаем, «переводить нечего» ставим. С 16.12 так обходились
        # только с вводом игрока, с 17.12 — и с ником: 4 таблицы «You | <ник> |
        # R{n}» купили как раз после такого возвращения.
        p.pop("ru", None)
        p["nothing"] = True
        left.append(p)
    if gone:
        data["paragraphs"] = left
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
    return gone


def drop_generalized_from_corpus(targets: list[Path], known: set[str]) -> int:
    """Убирает из КОРПУСА однострочные абзацы с ником ПО СТРУКТУРЕ, чья
    обобщённая форма («{s} has already bid this amount!») уже есть в словаре.

    ⚠️ 13.12: без этого чистка 96-paragraphs не держалась. Обобщение правило
    словарь, а `merge_paragraphs` собирает `exact` из корпуса — и 54 записи
    «userbadder has already bid…» возвращались при каждой пересборке. Перевод
    не теряется: обобщённая форма уже в словаре и годится всем. Абзацы,
    у которых обобщённой формы нигде нет, не трогаем.
    """
    path = WORK / "paragraphs.json"
    if not path.is_file():
        return 0
    have: set[str] = set()
    for pack in targets:
        try:
            pack_data = json.loads(pack.read_text(encoding="utf-8"))
            have |= set(pack_data.get("exact") or {}) | set(pack_data.get("paragraphs") or {})
        except (json.JSONDecodeError, OSError):
            continue
    data = json.loads(path.read_text(encoding="utf-8"))
    paras = data.get("paragraphs")
    if not isinstance(paras, list):
        return 0
    # ⚠️ 17.12: не удаляем, а глушим — по той же причине, что в drop_from_corpus:
    # удалённый абзац возвращается из дампа без пометки и ждёт покупки.
    gone = 0
    for p in paras:
        text = str(p.get("text") or "")
        nick = structural_nick(text)
        if (nick and nick.lower() not in known and nick.lower() not in NOT_NICK
                and generalized(text) != text and generalized(text) in have
                and (p.get("ru") or not p.get("nothing"))):
            p.pop("ru", None)
            p["nothing"] = True
            gone += 1
    if gone:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
    return gone


GENERALIZED_SOURCE = "обобщено из абзаца с ником (check_nicknames --fix)"


def generalize_corpus(known: set[str]) -> tuple[int, int]:
    """ПЕРЕВЕДЁННЫЙ абзац корпуса с ником по структуре -> ещё и обобщённая запись «{s}».

    Возвращает (заведено обобщённых, слито с готовой).

    ⚠️ 17.12. `96-paragraphs` собирается из корпуса, и обобщение, сделанное только
    в словаре, жило до первой пересборки: записи с «{s}» в корпусе не было. Теперь
    обобщённая запись заводится в корпусе с полем `source` — `make_paragraphs`
    такие переносит целиком, хотя в дампе их нет. Исходный абзац с ником глушит
    `drop_generalized_from_corpus` следующим шагом.
    """
    path = WORK / "paragraphs.json"
    if not path.is_file():
        return 0, 0
    data = json.loads(path.read_text(encoding="utf-8"))
    paras = data.get("paragraphs")
    if not isinstance(paras, list):
        return 0, 0
    by_text = {str(p.get("text") or ""): p for p in paras}
    added = merged = 0
    for p in list(paras):
        text = str(p.get("text") or "")
        ru = p.get("ru")
        if not isinstance(ru, str) or not ru:
            continue
        nick = structural_nick(text)
        if not nick or nick.lower() in known or nick.lower() in NOT_NICK:
            continue
        fresh = generalized(text)
        new_ru = swap_nick(ru, nick)
        if fresh == text or fresh.count("{s}") != new_ru.count("{s}"):
            continue                     # чисто не обобщается — абзац заглушат ниже
        twin = by_text.get(fresh)
        if twin is not None:
            if not twin.get("ru"):
                twin["ru"] = new_ru
                twin.pop("nothing", None)
            merged += 1
            continue
        twin = {
            "text": fresh,
            "lines": [swap_nick(str(line), nick) for line in (p.get("lines") or [])],
            "item": swap_nick(str(p.get("item") or ""), nick, re.I),     # «/report Ник» — регистр свой
            "count": p.get("count", 0),
            "live": p.get("live", 0),
            "ru": new_ru,
            "source": GENERALIZED_SOURCE,
        }
        paras.append(twin)
        by_text[fresh] = twin
        added += 1
    if added or merged:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
    return added, merged


if __name__ == "__main__":
    raise SystemExit(main())
