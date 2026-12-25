"""
Описания зачарований, переведённые руками: одна таблица на обычный режим и режим full.

Берёт её `tools/gen_enchant_sections.py`: перемножает с именами и уровнями, расставляет
значки оригинала и пишет `97-enchant-sections.json` (обычный) и `87-…` (full, местный).

Как читать запись
  ключ      — английское описание БЕЗ значков (`gen_abilities.canon`: значок у сервера бывает
              двух видов, а текст один). « ⏎ » — здесь сервер начинает новый ряд НАМЕРЕННО
              (пункт списка, «Cooldown», «Requires …», второе предложение с новой строки);
              обычный перенос по ширине так не помечать;
  значение  — русский текст с цветом ОРИГИНАЛА (образец — `color_lore.auction_lore()`),
              « ⏎ » на тех же местах;
  {i1} {i2} — значки оригинала по порядку, стоят вплотную к числу там же, где в оригинале;
  {p}       — значок места перед названием острова: у сервера он то есть, то нет;
  {n}       — числа В ТОМ ЖЕ ПОРЯДКЕ, что в оригинале: мод раздаёт их подряд;
  [а|б]     — слева обычный режим, справа full. Одинокий жаргон (Mining Speed, Magic Find…)
              в скобки не брать: для full его меняет `FULL_TERMS` на родительный падеж
              («Даёт +{n} Скорости добычи»).
Заголовок («Growth V») и хвост «58k blocks to tier up!» в таблицу не пишутся: их добавляет сборщик.

⚠️ Имена зачарований и жаргон в обычном режиме английские (решение игрока, notes/decisions.md).
⚠️ Возврат к серому после каждого цветного куска обязателен: `ParagraphColors.bodyCodeOf`
считает цветом текста самый частый код.
"""
from __future__ import annotations

import re

ROW = " ⏎ "

BODIES: dict[str, str] = {
    # ----- броня -------------------------------------------------------------------------------
    "Grants +{n} Health.":
        "Даёт §a+{n} §c{i1} к здоровью§7.",
    "Grants +{n} Defense.":
        "Даёт §a+{n} {i1} к защите§7.",
    "Grants a {n}% chance to rebound {n}% of damage dealt back at the attacker.":
        "Даёт §a{n}%§7 шанс отразить §a{n}%§7 полученного урона обратно в атакующего.",
    "Grants a {n}% chance to rebound {n}% of damage dealt back at the attacker. Damage capped at {n}.":
        "Даёт §a{n}%§7 шанс отразить §a{n}%§7 полученного урона обратно в атакующего. Не больше {n} урона.",
    "Grants +{n} Health Regen.":
        "Даёт §c+{n}{i1} к восстановлению здоровья§7.",
    "Grants +{n} Health Regen while out of combat.":
        "Даёт §c+{n}{i1} к восстановлению здоровья§7 вне боя.",
    "Increases your natural regeneration by +{n}%.":
        "Ускоряет естественное восстановление здоровья на §a+{n}%§7.",
    "Reduces how much you are slowed in the water by {n}%.":
        "Уменьшает замедление в воде на §a{n}%§7.",
    "Increases how high you can fall before taking fall damage by {n} and reduces fall damage by {n}%.":
        "Увеличивает высоту падения без урона на §a{n}§7 и снижает урон от падения на §a{n}%§7.",
    "Grants +{n} Respiration, which increases the amount of time you can stay under water.":
        "Даёт §3+{n}{i1} Respiration§7: с ним ты дольше продержишься под водой.",
    "Extends your underwater breathing time by {n}s.":
        "Продлевает дыхание под водой на §a{n} с§7.",
    "Increases your underwater mining rate.":
        "Повышает скорость добычи под водой.",
    "Grants +{n} Defense against projectiles.":
        "Даёт §a+{n} {i1} защиты§7 от снарядов.",
    "Grants +{n} Defense against explosions.":
        "Даёт §a+{n} {i1} защиты§7 от взрывов.",
    "Grants +{n} True Defense against fire and lava.":
        "Даёт §f+{n}{i1} истинной защиты§7 от огня и лавы.",
    "Grants +{n} True Defense.":
        "Даёт §f+{n}{i1} истинной защиты§7.",
    "Grants +{n} Speed.":
        "Даёт §a+{n} §f{i1} к скорости§7.",
    "Grants +{n} Intelligence.":
        "Даёт §b+{n}{i1} к интеллекту§7.",
    "Grants -{n} Intelligence and +{n} True Defense.":
        "Даёт §b-{n}{i1} интеллекта§7 и §f+{n}{i2} истинной защиты§7.",
    "Grants +{n} Intelligence. ⏎ Grants +{n} True Defense. ⏎ When damaged by an arrow, deal {n}x your Intelligence to its shooter.":
        "Даёт §b+{n}{i1} к интеллекту§7. ⏎ Даёт §f+{n}{i2} к истинной защите§7. ⏎ "
        "Когда в тебя попадает стрела, стрелявший получает урон, равный §b{n}x§7 твоего §b{i3} интеллекта§7.",
    "Grants +{n} Cold Resistance.":
        "Даёт §b+{n}{i1} к сопротивлению холоду§7.",
    "Grants +{n} Pressure Resistance.":
        "Даёт §9+{n}{i1} к сопротивлению давлению§7.",
    "Grants +{n} Ferocity.":
        "Даёт §c+{n}{i1} Ferocity§7.",
    "Grants +{n} Attack Speed.":
        "Даёт §e+{n}{i1} к скорости атаки§7.",
    "Grants +{n} Fear on Great Spook Armor.":
        "Даёт §a+{n} §5[Fear|Страха]§7 на §5[Great Spook Armor|броне Большая жуть]§7.",
    "Gain +{n} Defense for {n}s on the first hit from an enemy.":
        "Даёт §a+{n}{i1} защиты§7 на §a{n} с§7 после первого удара врага.",
    "Increases your Defense by +{n}% against Sea Creatures.":
        "Увеличивает твою §a{i1} защиту§7 от морских существ на §a+{n}%§7.",
    "Heal {n}/s per enemy within {n} blocks, up to {n}/s.":
        "Лечит на §c{n}{i1}§7/с за каждого врага в радиусе §a{n}§7 блоков, но не больше §c{n}{i2}§7/с.",
    "Grants +{n} Health and +{n} True Defense per digit in your Accessory Power.":
        "Даёт §c+{n}{i1} здоровья§7 и §f+{n}{i2} истинной защиты§7 за каждую цифру в твоей §6Силе аксессуаров§7.",
    "Grants +{n} Health and +{n} True Defense per digit in your Magical Power.":
        "Даёт §c+{n}{i1} здоровья§7 и §f+{n}{i2} истинной защиты§7 за каждую цифру в твоей §6[Magical Power|Магической силе]§7.",
    "Ice blocks will be created below you when you walk above water in a radius of {n} blocks.":
        "Когда ты идёшь над водой, под тобой появляется лёд в радиусе §a{n}§7 блоков.",

    # ----- Vitality ------------------------------------------------------------------------------
    "Grants +{n} Vitality on weekdays and +{n} of a random Wisdom stat on weekends.":
        "Даёт §4+{n}{i1} Vitality§7 в будни и §3+{n}{i2}§7 случайной характеристики §3[Wisdom|Мудрости]§7 в выходные.",
    "Heal for {n} per Vitality used.":
        "Лечит на §c{n}{i1}§7 за каждую потраченную единицу §4{i2} Vitality§7.",
    "Convert {n}% of Vitality used as Strength for {n}s. (Max {n} Strength).":
        "Превращает §a{n}%§7 потраченной §4{i1} Vitality§7 в §c{i2} силу§7 на §a{n} с§7. §8(Не больше {n}{i3} силы).",
    "Convert {n}% of Vitality used as Defense for {n}s. (Max {n} Defense).":
        "Превращает §a{n}%§7 потраченной §4{i1} Vitality§7 в §a{i2} защиту§7 на §a{n} с§7. §8(Не больше {n}{i3} защиты).",
    "Convert {n}% of Vitality used as Attack Speed for {n}s. (Max {n} Attack Speed).":
        "Превращает §a{n}%§7 потраченной §4{i1} Vitality§7 в §e{i2} скорость атаки§7 на §a{n} с§7. "
        "§8(Не больше {n}{i3} скорости атаки).",
    "Regen +{n} Vitality every time you hit a mob. ⏎ ({n}s Cooldown).":
        "Восстанавливает §4+{n}{i1} Vitality§7 при каждом ударе по мобу. ⏎ §8(Перезарядка {n} с).",

    # ----- мана ----------------------------------------------------------------------------------
    "Reduces the ability mana cost of this item by {n}%.":
        "Снижает стоимость маны способности этого предмета на §a{n}%§7.",
    "Convert {n}% of Mana used as Defense for {n}s. ⏎ (Max {n} Defense)":
        "Превращает §a{n}%§7 потраченной §b{i1} маны§7 в §a{i2} защиту§7 на §a{n} с§7. ⏎ §8(Не больше {n} защиты)",
    "Grants {n}% of the mana used to cast abilities as Defense for {n}s, up to {n} Defense.":
        "Превращает §d{n}%§7 маны, потраченной на способности, в §a{i1} защиту§7 на §a{n} с§7, но не больше §a{n}{i2} защиты§7.",
    "Regain {n}% of your mana on hit.":
        "Восстанавливает §b{n}%§7 твоей маны при ударе.",
    "Gain {n} Intelligence for every {n} levels of exp you have on you. Capped at {n} Intelligence.":
        "Даёт §b{n}§7 к интеллекту за каждые §b{n}§7 уровней опыта при тебе. Не больше §b{n}§7 интеллекта.",
    "When you haven't been damaged in the last {n}s or more, your mana costs are decreased by +{n}%.":
        "Если ты не получал урона §a{n} с§7 или дольше, расход маны меньше на §a{n}%§7.",
    "When you haven't been damaged in the last {n}s or more, your mana costs are decreased by {n}%.":
        "Если ты не получал урона §a{n} с§7 или дольше, расход маны меньше на §a{n}%§7.",
    "Increases your Mana regeneration by +{n}%.":
        "Увеличивает восстановление маны на §b+{n}%§7.",
    "Increases your mana regeneration by {n}%.":
        "Увеличивает восстановление маны на §b{n}%§7.",
    "Gain {n}% of mana used near you as Strength for {n} seconds, capped at {n} Strength.":
        "Превращает §a{n}%§7 маны, потраченной рядом с тобой, в §c{i1} силу§7 на {n} с, не больше {n} §c{i2} силы§7.",
    "Gain {n}% of mana used near you as Defense for {n} seconds, capped at {n} Defense.":
        "Превращает §a{n}%§7 маны, потраченной рядом с тобой, в §a{i1} защиту§7 на {n} с, не больше {n} §a{i2} защиты§7.",
    "Gain {n}% of mana used near you as Ferocity for {n} seconds, capped at {n} Ferocity.":
        "Превращает §a{n}%§7 маны, потраченной рядом с тобой, в §c{i1} [Ferocity|Свирепость]§7 на {n} с, "
        "не больше {n} §c{i2} Ferocity§7.",
    "Heal for {n}% of mana used near you.":
        "Лечит на §a{n}%§7 от маны, потраченной рядом с тобой.",

    # ----- ближний бой ---------------------------------------------------------------------------
    "Increases melee damage dealt by {n}%.":
        "Повышает урон в ближнем бою на §a{n}%§7.",
    "Increases melee damage dealt by {n}% for the first hit on a mob.":
        "Повышает урон в ближнем бою на §a{n}%§7 при первом ударе по мобу.",
    "Increases melee damage dealt by {n}% for the first three hits on a mob.":
        "Повышает урон в ближнем бою на §a{n}%§7 при первых трёх ударах по мобу.",
    "Increases Crit Damage by {n}%.":
        "Повышает §9{i1} урон крита§7 на §a{n}%§7.",
    "Ignites your enemies for {n}s, dealing {n}% of your damage per second.":
        "Поджигает врагов на §a{n} с§7, нанося §a{n}%§7 твоего урона в секунду.",
    "Increases knockback by {n} blocks.":
        "Увеличивает отбрасывание на §a{n}§7 блоков.",
    "Increases damage dealt by {n}% for each percent of extra health that your target has above you up to {n}%.":
        "Повышает наносимый урон на §a{n}%§7 за каждый процент здоровья, на который здоровье цели "
        "превышает твоё, но не больше чем на §a{n}%§7.",
    "Increases damage dealt by {n}% for each percent of health missing on your target.":
        "Повышает наносимый урон на §a{n}%§7 за каждый процент недостающего здоровья цели.",
    "Increases damage dealt by {n}% for each percent of health your target has.":
        "Повышает наносимый урон на §a{n}%§7 за каждый процент здоровья цели.",
    "Increases damage dealt by {n}% for every {n} defense your target has up to {n}%.":
        "Повышает наносимый урон на §a{n}%§7 за каждые {n} защиты цели, но не больше чем на §a{n}%§7.",
    "Deals up to {n}% of your damage dealt to other monsters within {n} blocks of the target.":
        "Наносит до §a{n}%§7 твоего урона другим монстрам в радиусе §a{n}§7 блоков от цели.",
    "Deals {n}% of your damage dealt to other monsters within {n} blocks of the target.":
        "Наносит §a{n}%§7 твоего урона другим монстрам в радиусе §a{n}§7 блоков от цели.",
    "Heal {n} every time you hit a mob.":
        "Лечит на §c{n}{i1}§7 при каждом ударе по мобу.",
    "Heals for {n}% of your max health each time you hit a mob.":
        "Лечит на §a{n}%§7 от максимального здоровья при каждом ударе по мобу.",
    "Heal {n} every time you kill a mob. ⏎ ({n}s Cooldown).":
        "Лечит на §c{n}{i1}§7 за каждое убийство моба. ⏎ §8(Перезарядка {n} с).",
    "Heals for {n}% of your missing health whenever you kill an enemy.":
        "Лечит на §a{n}%§7 от недостающего здоровья за каждое убийство врага.",
    "Heals for {n}% of your max health per {n} Crit Damage you deal per hit, up to {n} Crit Damage.":
        "Лечит на §a{n}%§7 от максимального здоровья за каждые §9{n} {i1} урона крита§7, нанесённого за удар, "
        "но не больше чем за §9{n} {i2} урона крита§7.",
    "Every {n} hits on a monster, strike lightning, dealing {n}% of the hit's damage.":
        "Каждые §c{n}§7 ударов по монстру бьёт §eмолния§7, нанося §a{n}%§7 урона от удара.",
    "Every {n} hits on a monster, strike lightning, dealing {n}% of the hit's damage to up to {n} monsters within {n} blocks.":
        "Каждые §c{n}§7 ударов по монстру бьёт §eмолния§7, нанося §a{n}%§7 урона от удара сразу {n} монстрам "
        "в радиусе {n} блоков.",
    "Reduces the Defense of your target by {n}% for {n}s each time you hit them with melee. Stacks up to {n} times.":
        "Снижает §a{i1} защиту§7 цели на §a{n}%§7 на §6{n} с§7 при каждом ударе в ближнем бою. "
        "Складывается до §a{n}§7 раз.",
    "Reduces the target's walk speed by {n}% and deals +{n}% of your damage per second per hit, stacking globally up to {n} hits. Lasts {n}s.":
        "Замедляет цель на §a{n}%§7 и за каждый удар наносит ещё §2+{n}%§7 твоего урона в секунду; "
        "удары всех игроков складываются, не больше §2{n}§7. Длится §6{n} с§7.",
    "Scavenge {n} Coins per monster level on kill.":
        "Даёт §6{n} монет§7 за каждый уровень убитого монстра.",
    "Increases the chance of a Monster dropping an item by {n}%.":
        "Повышает шанс выпадения предмета с монстра на §a{n}%§7.",
    "Increases the chance for Monsters to drop their armor by {n}%.":
        "Повышает шанс, что монстры уронят свою броню, на §a{n}%§7.",
    "Grants +{n} Magic Find.":
        "Даёт §b+{n}{i1} Magic Find§7.",
    "Grants a {n}% chance for mobs and ores to drop double experience.":
        "Даёт §a{n}%§7 шанс, что мобы и руда дадут вдвое больше опыта.",
    "Grants a {n}% chance to get {n}x XP Orbs from killing mobs and mining.":
        "Даёт §a{n}%§7 шанс получить §a{n}x сфер опыта§7 за убийство мобов и добычу.",
    "Grants +{n} weapon damage if you don't have a Dragon pet equipped.":
        "Даёт §f+{n}§7 к урону оружия, если у тебя не призван питомец-§5дракон§7.",
    "Grants +{n}% more Damage against bosses and mini-bosses.":
        "Повышает §c{i1} урон§7 по §aбоссам§7 и §aмини-боссам§7 на §a+{n}%§7.",

    # ----- лук -----------------------------------------------------------------------------------
    "Increases bow damage by {n}%.":
        "Повышает урон лука на §a{n}%§7.",
    "Saves arrows {n}% of the time when you fire your bow.":
        "С шансом §a{n}%§7 сохраняет стрелу при выстреле из лука.",
    "Saves arrows {n}% of the time when you fire your bow. Disabled while sneaking.":
        "С шансом §a{n}%§7 сохраняет стрелу при выстреле из лука. Не действует, пока ты крадёшься.",
    "Arrows home towards dragons if they are within {n} blocks.":
        "Стрелы наводятся на драконов в радиусе §a{n}§7 блоков.",
    "Arrows deal +{n}% damage for every {n} blocks traveled.":
        "Стрелы наносят на §a+{n}%§7 больше урона за каждые §a{n}§7 блоков полёта.",
    "Arrows deal +{n}% damage for every {n} blocks travelled.":
        "Стрелы наносят на §a+{n}%§7 больше урона за каждые §a{n}§7 блоков полёта.",
    "Arrows ignite your enemies for {n}s, dealing {n}% of your damage per second.":
        "Стрелы поджигают врагов на §a{n} с§7, нанося §a{n}%§7 твоего урона в секунду.",
    "Arrows ignite your enemies for {n}s.":
        "Стрелы поджигают врагов на §a{n} с§7.",
    "Arrows travel through enemies. The extra targets hit take {n}% of the damage.":
        "Стрелы пролетают сквозь врагов. Следующие задетые цели получают §a{n}%§7 урона.",
    "Increases arrow knockback by {n} blocks.":
        "Увеличивает отбрасывание стрелами на §a{n}§7 блоков.",
    "Increases Crit Damage by {n}% and Crit Chance by {n}%. Having a Critical chance above {n}% grants a chance to perform a Mega Critical Hit dealing {n}% extra damage.":
        "Повышает §9{i1} урон крита§7 на §a{n}%§7 и §9{i2} шанс крита§7 на §a{n}%§7. Когда шанс крита выше §9{n}%§7, "
        "есть шанс нанести мегакритический удар, а с ним на §9{n}%§7 больше урона.",

    # ----- абсолютные (ultimate) -----------------------------------------------------------------
    "Removes all other enchants but increases your damage by {n}%.":
        "Снимает все прочие зачарования, но повышает твой урон на §a{n}%§7.",
    "Removes all other enchants but increases your weapon damage by {n}%.":
        "Снимает все прочие зачарования, но повышает урон твоего оружия на §a{n}%§7.",
    "Saves {n}% of your coins on death. Additionally, enemies drop +{n} coins when killed.":
        "Сохраняет §6{n}%§7 твоих монет при смерти. Кроме того, убитые враги роняют §6+{n} монет§7.",
    "Saves {n}% of your coins on death.":
        "Сохраняет §6{n}%§7 твоих монет при смерти.",
    "Increases all Combat stats and Magic Find by {n}% per player within {n} blocks of you, up to {n} players.":
        "Повышает все характеристики §c[Combat|Боя]§7 и §b{i1} [Magic Find|Магический поиск]§7 на §e{n}%§7 "
        "за каждого игрока в радиусе §b{n}§7 блоков от тебя, но не больше чем за §c{n}§7 игроков.",
    "Increases all Combat stats by {n}% per player within {n} blocks of you, up to {n} players.":
        "Повышает все характеристики §c[Combat|Боя]§7 на §e{n}%§7 за каждого игрока в радиусе §b{n}§7 блоков "
        "от тебя, но не больше чем за §c{n}§7 игроков.",
    "When falling below {n}% Health: ⏎ - Gain +{n}% Defense for {n}s. ⏎ - Regen {n} Vitality. ⏎ Cooldown: {n}s":
        "Когда здоровье падает ниже §c{n}% {i1}§7: ⏎ §8- §7Даёт §a+{n}% {i2} защиты§7 на §a{n} с§7. ⏎ "
        "§8- §7Восстанавливает §4{n}{i3} Vitality§7. ⏎ §8Перезарядка: {n} с",
    "Gain +{n}% Defense when hit while below {n}%.":
        "Даёт §a+{n}% {i1} защиты§7 при ударе по тебе, когда здоровья меньше §c{n}%{i2}§7.",
    "During the day, +{n} Overbloom. ⏎ During the night, -{n}% Visitor Cooldown.":
        "Днём §e+{n}{i1} Overbloom§7. ⏎ Ночью §b-{n}% к перезарядке [посетителей|гостей]§7.",
    "Consecutive blocks broken grant +{n} Mining Speed. Stops after {n}s of not mining and caps at {n} blocks.":
        "Каждый сломанный подряд блок даёт §6+{n}{i1} Mining Speed§7. Сбрасывается через §a{n} с§7 без добычи, "
        "предел — §a{n}§7 блоков.",
    "Grants +{n} Sweep on melee Log Breaks, and your first melee Log Break on a tree grants you +{n} Sweep.":
        "Даёт §2+{n}{i1} Sweep§7 при разрушении брёвен в ближнем бою, а первое такое разрушение бревна у дерева "
        "даёт §2+{n}{i2} Sweep§7.",
    "The Log penalty on Throwing Axe is reduced by {n}%.":
        "Штраф за брёвна у [Throwing Axe|Метательного топора] меньше на §a{n}%§7.",
    "Copies {n}% of your active pet's stats.":
        "Копирует §a{n}%§7 характеристик твоего активного питомца.",
    "Copies your active pet's stats.":
        "Копирует характеристики твоего активного питомца.",
    "Increases your damage by +{n}% per kill up to {n} kills within {n}s.":
        "Повышает твой урон на §c+{n}%§7 за каждое убийство, но не больше чем за §a{n}§7 убийств в течение §a{n} с§7.",
    "Increases your damage by {n}% for each enemy within {n} blocks. Maximum of {n} enemies.":
        "Повышает твой урон на §c{n}%§7 за каждого врага в радиусе §e{n}§7 блоков. Не больше §c{n}§7 врагов.",
    "Increases the base damage of Aspect of the Jerry by {n}%.":
        "Повышает базовый урон §f[Aspect of the Jerry|Аспекта Джерри]§7 на §a{n}%§7.",
    "You have {n}% chance to gain {n} experience orbs every time you take hits from mobs.":
        "С шансом §e{n}%§7 даёт §b{n}§7 сфер опыта каждый раз, когда тебя бьют мобы.",
    "You have {n}% chance to gain {n} experience orb every time you take hits from mobs.":
        "С шансом §e{n}%§7 даёт §b{n}§7 сферу опыта каждый раз, когда тебя бьют мобы.",
    "Attacking increases your Ferocity by {n}% per hit, capped at {n}% for {n} seconds after your last attack.":
        "Каждый твой удар повышает §c{i1} [Ferocity|Свирепость]§7 на §c{n}%§7, но не больше чем на §c{n}%§7. "
        "Действует {n} с после последней атаки.",
    "Every {n}th hit on a mob spawns an inferno which traps the mob and deals {n}% of your last hit.":
        "Каждый §c{n}-й§7 удар по мобу создаёт пламя, которое сковывает моба и наносит §c{n}%§7 урона "
        "твоего последнего удара.",
    "Every {n}th hit on a mob traps it for {n}s and deals {n}x of that hit's damage over the trap duration.":
        "Каждый §c{n}-й§7 удар по мобу сковывает его на §a{n} с§7 и за это время наносит §c{n}x§7 урона этого удара.",
    "Shoot an extra arrow dealing {n}% of the first arrow's damage. ⏎ Targets hit take {n}x fire damage for {n}s.":
        "Выпускает ещё одну стрелу, наносящую §c{n}%§7 урона первой. ⏎ Поражённые цели получают §c{n}x§7 урона от огня "
        "в течение §a{n} с§7.",
    "Shoot a second arrow dealing {n}% of the first arrow's damage. ⏎ Targets hit take {n}x fire damage for {n}s.":
        "Выпускает вторую стрелу, наносящую §c{n}%§7 урона первой. ⏎ Поражённые цели получают §c{n}x§7 урона от огня "
        "в течение §a{n} с§7.",
    "Your weapon gains {n}x the Mob Damage of the latest monster killed and adds it as Strength on your next critical hit. (Max {n}k outside Dungeons).":
        "Твоё оружие запоминает §c{n}x§7 урона последнего убитого моба и добавляет его в виде §c{i1} силы§7 "
        "к следующему критическому удару. §8(Не больше {n}k вне подземелий).",
    "Your weapon gains {n}x the Damage of the latest monster killed and adds it at the end of your next critical hit. (Max {n}M outside Dungeons).":
        "Твоё оружие запоминает §c{n}x§7 урона последнего убитого монстра и добавляет его к следующему "
        "критическому удару. §8(Не больше {n}M вне подземелий).",
    "Use Left Click ability to rip your arrows out of nearby enemies. Each arrow deals {n}% of your last critical shot on the target, up to {n} arrows. ⏎ {n}s Cooldown.":
        "Способностью на ЛКМ вырывает твои стрелы из врагов поблизости. Каждая наносит §c{n}%§7 урона последнего "
        "критического выстрела по цели, не больше §c{n}§7 стрел. ⏎ Перезарядка: §a{n} с§7.",
    "Grants +{n} Health and +{n} Strength per maxed out collection. ⏎ You have {n} collections maxed.":
        "Даёт §c+{n}{i1} здоровья§7 и §c+{n}{i2} силы§7 за каждую коллекцию на максимуме. ⏎ "
        "На максимуме §a{n} коллекций§7.",
    "Grants +{n} Health and +{n} Strength per maxed out collection. ⏎ You have {n} collection maxed.":
        "Даёт §c+{n}{i1} здоровья§7 и §c+{n}{i2} силы§7 за каждую коллекцию на максимуме. ⏎ "
        "На максимуме §a{n} коллекция§7.",
    "Every mob kill within {n}s grants +{n} Strength and +{n}% Crit Damage.":
        "Каждое убийство моба в течение §a{n} с§7 даёт §c+{n}{i1} силы§7 и §9+{n}% {i2} урона крита§7.",
    # пункты Habanero Tactics; сервер выводит их столбиком
    "ℏ Heal +{n}% more from wands. ⏎ ℏ Deal +{n}% damage with Slayer weapons. ⏎ ℏ Gain +{n} Combat Wisdom with Slayer weapons. ⏎ ℏ With Smoldering Polarization, gain +{n} Magic Find on your slayer weapon.":
        "§8ℏ §7Лечение от жезлов больше на §a+{n}%§7. ⏎ §8ℏ §7Наносит §c+{n}% урона§7 оружием истребителя. ⏎ "
        "§8ℏ §7Даёт §3+{n}{i1} Combat Wisdom§7 с оружием истребителя. ⏎ §8ℏ §7С §a[Smoldering Polarization|Тлеющей поляризацией]§7 "
        "даёт §b+{n}{i2} Magic Find§7 на оружии истребителя.",
    "ℏ Heal +{n}% more from wands. ⏎ ℏ Deal +{n}% damage against Slayer Bosses with Slayer weapons. ⏎ ℏ Gain +{n} Combat Wisdom with Slayer weapons. ⏎ ℏ With Smoldering Polarization, gain +{n} Magic Find on your slayer weapon.":
        "§8ℏ §7Лечение от жезлов больше на §a+{n}%§7. ⏎ §8ℏ §7Наносит §c+{n}% урона§7 §4боссам истребителя§7 "
        "§4оружием истребителя§7. ⏎ §8ℏ §7Даёт §3+{n}{i1} Combat Wisdom§7 с §4оружием истребителя§7. ⏎ "
        "§8ℏ §7С §a[Smoldering Polarization|Тлеющей поляризацией]§7 даёт §b+{n}{i2} Magic Find§7 на оружии истребителя.",
    "ℏ Heal +{n}% more from wands. ⏎ ℏ Deal +{n}% damage against Slayer Bosses with Slayer Weapons. ⏎ ℏ Gain +{n} Combat Wisdom with Slayer Weapons. ⏎ ℏ Gain +{n} Magic Find while killing Slayer Bosses with Slayer Weapons if Smoldering Polarization is active.":
        "§8ℏ §7Лечение от жезлов больше на §a+{n}%§7. ⏎ §8ℏ §7Наносит §c+{n}% урона§7 §4боссам истребителя§7 "
        "§4оружием истребителя§7. ⏎ §8ℏ §7Даёт §3+{n}{i1} Combat Wisdom§7 с §4оружием истребителя§7. ⏎ "
        "§8ℏ §7Даёт §b+{n}{i2} Magic Find§7 при убийстве §4боссов истребителя§7 §4оружием истребителя§7, "
        "пока действует §a[Smoldering Polarization|Тлеющая поляризация]§7.",
    "Grants the following stats for each bobber within {n} blocks, up to {n} bobbers. ⏎ • +{n}% to all Fishing Stats. ⏎ • +{n} Tracking on Sea Creatures. ⏎ • +{n} Magic Find on Sea Creatures.":
        "Даёт за каждый поплавок в радиусе §a{n} блоков§7, но не больше чем за §b{n}§7 поплавков: ⏎ "
        "§8• §b+{n}%§7 ко всем §bхарактеристикам рыбалки§7. ⏎ §8• §d+{n}{i1} [Tracking|Отслеживания]§7 для §3морских существ§7. ⏎ "
        "§8• §b+{n}{i2} Magic Find§7 для §3морских существ§7.",
    "Increases all Fishing Stats and Magic Find by +{n}% per fishing bobber within {n} blocks, up to {n} bobbers.":
        "Повышает все §bхарактеристики рыбалки§7 и §b{i1} [Magic Find|Магический поиск]§7 на §b+{n}%§7 за каждый поплавок "
        "в радиусе §a{n} блоков§7, но не больше чем за §b{n}§7 поплавков.",
    "Increases all Fishing Stats and Magic Find by {n}% per fishing bobber within {n} blocks, up to {n} bobbers.":
        "Повышает все §bхарактеристики рыбалки§7 и §b{i1} [Magic Find|Магический поиск]§7 на §b{n}%§7 за каждый поплавок "
        "в радиусе §a{n} блоков§7, но не больше чем за §b{n}§7 поплавков.",

    # ----- инструменты ---------------------------------------------------------------------------
    "Increases how quickly your tool breaks blocks.":
        "Увеличивает скорость разрушения блоков твоим инструментом.",
    "Grants +{n} Mining Speed.":
        "Даёт §a+{n} §6{i1} Mining Speed§7.",
    "Grants +{n} Mining Fortune, which increases your chance for multiple drops.":
        "Даёт §6+{n}{i1} Mining Fortune§7, что повышает шанс получить больше добычи.",
    "Automatically smelts broken blocks into their smelted form.":
        "Автоматически переплавляет сломанные блоки.",
    "Allows you to collect normally unobtainable block drops.":
        "Позволяет собирать блоки, которые обычно не выпадают.",
    "Block and mob drops go directly into your inventory.":
        "Добыча с блоков и мобов попадает прямо в твой инвентарь.",
    "Gain +{n} Mining Wisdom and a {n}% chance to drop an enchanted item.":
        "Даёт §3+{n}{i1} Mining Wisdom§7 и §a{n}%§7 шанс получить зачарованный предмет.",
    "Grants +{n} Gemstone Fortune and +{n} Mining Speed while mining Gemstones.":
        "Даёт §6+{n}{i1} Gemstone Fortune§7 и §6+{n}{i2} Mining Speed§7 при добыче самоцветов.",
    "Grants +{n} Pristine, which increases the chance to improve the quality of dropped Gemstones.":
        "Даёт §5+{n} {i1} Pristine§7, что повышает шанс улучшить качество выпадающих §dсамоцветов§7.",
    "Increases chances of finding a Suspicious Scrap when mining in Glacite Mineshafts by {n}%.":
        "Повышает шанс найти §9[Suspicious Scrap|Подозрительный обрывок]§7 при добыче в "
        "{p}§b[Glacite Mineshafts|Глацитовых шахтах]§7 на §a{n}%§7.",

    # ----- лес -----------------------------------------------------------------------------------
    "Grants +{n} Foraging Fortune.":
        "Даёт §6+{n}{i1} Foraging Fortune§7.",
    "Grants +{n} Foraging Wisdom and +{n} Foraging Fortune.":
        "Даёт §3+{n}{i1} Foraging Wisdom§7 и §6+{n}{i2} Foraging Fortune§7.",
    "Grants a {n}% chance for Tree Gifts to contain double loot.":
        "Даёт §a{n}%§7 шанс, что в §2[Tree Gifts|Подарках дерева]§7 будет вдвое больше добычи.",
    "Grants +{n} Timber.":
        "Даёт §4+{n}{i1} Timber§7.",
    "Grants a {n}% chance to fell the entire tree!":
        "Даёт §a{n}%§7 шанс срубить дерево целиком!",
    "Timid mobs have a {n}% chance to remain still instead of fleeing.":
        "§e{i1} Пугливые§7 мобы с шансом §a{n}%§7 замирают на месте, вместо того чтобы убежать.",
    "Causes timid creatures that normally flee to remain still.":
        "Заставляет пугливых существ, которые обычно убегают, оставаться на месте.",

    # ----- ферма ---------------------------------------------------------------------------------
    "Grants +{n} Farming Fortune, which increases your chance for multiple crops.":
        "Даёт §a+{n} §6{i1} Farming Fortune§7, что повышает шанс собрать больше урожая.",
    "Grants a {n}% chance to harvest double crops.":
        "Даёт §a{n}%§7 шанс собрать вдвое больше урожая.",
    "Grants +{n} Farming Fortune and +{n} Bonus Pest Chance, which increases your chance to spawn bonus Pests on The Garden.":
        "Даёт §6+{n}{i1} Farming Fortune§7 и §2+{n}{i2} Bonus Pest Chance§7, что повышает шанс появления "
        "дополнительных §2{i3} [Pests|вредителей]§7 в {p}§a[The Garden|Саду]§7.",
    "Upon breaking crops, nether wart, cocoa, wild rose, or sunflower, automatically replant from materials in your inventory.":
        "Когда ломаешь культуры, незерский нарост, какао, дикую розу или подсолнух, автоматически сажает их заново "
        "из припасов в твоём инвентаре.",
    "Upon breaking crops, nether wart, or cocoa, automatically replant from materials in your inventory.":
        "Когда ломаешь культуры, незерский нарост или какао, автоматически сажает их заново из припасов в твоём инвентаре.",
    "Grants {n} Farming Fortune per unique visitor served.":
        "Даёт §6{n}{i1} Farming Fortune§7 за каждого уникального [посетителя|гостя], которого ты обслужил.",
    "Grants {n} Farming Fortune per unique visitor served. ⏎ (Excludes SPECIAL Visitors)":
        "Даёт §6{n}{i1} Farming Fortune§7 за каждого уникального [посетителя|гостя], которого ты обслужил. ⏎ "
        "§8(Кроме §8§lОСОБЫХ§8 [посетителей|гостей])",
    "Grants +{n} Farming Fortune per unique Visitor you have served. ⏎ (Excludes SPECIAL Visitors)":
        "Даёт §6+{n}{i1} Farming Fortune§7 за каждого уникального §b[посетителя|гостя]§7, которого ты обслужил. ⏎ "
        "§8(Кроме §8§lОСОБЫХ§8 [посетителей|гостей])",
    "Grants +{n} Farming Fortune per unique Visitor you have served.":
        "Даёт §6+{n}{i1} Farming Fortune§7 за каждого уникального §b[посетителя|гостя]§7, которого ты обслужил.",
    "Gain +{n} Farming Wisdom and +{n} Farming Fortune.":
        "Даёт §3+{n}{i1} Farming Wisdom§7 и §6+{n}{i2} Farming Fortune§7.",
    "Grants {n} Farming Fortune for crops, multiplied by your Garden milestone for that crop.":
        "Даёт §6{n}{i1} Farming Fortune§7 для культур, умноженной на твою веху §a[Garden|Сада]§7 по этой культуре.",
    "Grants +{n} Farming Fortune when vacuuming Pests.":
        "Даёт §6+{n}{i1} Farming Fortune§7 при засасывании §2{i2} [Pests|вредителей]§7.",
    "Avoids breaking stems and baby crops.":
        "Не даёт ломать стебли и молодые растения.",
    "Grants +{n} Overbloom.":
        "Даёт §e+{n}{i1} Overbloom§7.",
    "When breaking crops, there is a {n}% chance to trigger Crop Fever for {n}s which grants: ⏎ - Additional crop rolls ⏎ - +{n} Overbloom ⏎ - +{n} Farming Fortune":
        "Когда ломаешь культуры, есть §a{n}%§7 шанс запустить §d[Crop Fever|Урожайную лихорадку]§7 на §a{n} с§7. Пока действует: ⏎ "
        "§8- §7Лишние броски на урожай ⏎ §8- §e+{n}{i1} Overbloom§7 ⏎ §8- §6+{n}{i2} Farming Fortune§7",
    "When breaking crops, there is a {n}% chance to trigger Crop Fever. ⏎ During Crop Fever you roll additional crops for {n}s, with a {n}% increased chance of rare drops and +{n} Farming Fortune.":
        "Когда ломаешь культуры, есть §a{n}%§7 шанс запустить §d[Crop Fever|Урожайную лихорадку]§7. ⏎ "
        "В это время ты §a{n} с§7 получаешь лишние броски на урожай, на §a{n}%§7 больше шанс редкой добычи и §6+{n}{i1} Farming Fortune§7.",

    # ----- рыбалка -------------------------------------------------------------------------------
    "Shortens the maximum time it takes to catch something by {n}%.":
        "Сокращает наибольшее время до поклёвки на §a{n}%§7.",
    "Grants +{n} Treasure Chance, which increases the chance of fishing treasure.":
        "Даёт §6+{n}{i1} [Treasure Chance|Шанса сокровищ]§7, что повышает шанс выловить сокровище.",
    "Increases the chance of fishing treasure by {n}%.":
        "Повышает шанс выловить сокровище на §a{n}%§7.",
    "Grants +{n} Fishing Speed.":
        "Даёт §b+{n}{i1} [Fishing Speed|Скорости рыбалки]§7.",
    "Grants +{n} Sea Creature Chance.":
        "Даёт §3+{n}{i1} Sea Creature Chance§7.",
    "Increase chance to catch sea creatures by {n}%.":
        "Повышает шанс поймать морских существ на §a{n}%§7.",
    "Increases the chance for Treasure catches to be GREAT or OUTSTANDING by {n}%.":
        "Повышает шанс, что улов §6сокровищ§7 будет §6§l[GREAT|ОТЛИЧНЫМ]§7 или §d§l[OUTSTANDING|ВЫДАЮЩИМСЯ]§7, на §a{n}%§7.",
    "{n}% chance to get double drops when fishing.":
        "С шансом §a{n}%§7 рыбалка приносит вдвое больше добычи.",
    "{n}% chance to not consume bait.":
        "С шансом §a{n}%§7 наживка не расходуется.",
    "Earn +{n} XP Orbs whenever you successfully catch a fish.":
        "Даёт §a+{n} сфер опыта§7 каждый раз, когда ты ловишь рыбу.",
    "Grants {n} additional experience orbs every time you successfully catch a fish.":
        "Даёт §a{n}§7 дополнительных сфер опыта каждый раз, когда ты ловишь рыбу.",
    "Grants {n} additional experience orb every time you successfully catch a fish.":
        "Даёт §a{n}§7 дополнительную сферу опыта каждый раз, когда ты ловишь рыбу.",
    "Sea creatures start with {n}% reduced health.":
        "Морские существа появляются с уменьшенным на §a{n}%§7 здоровьем.",
    "Fishing rod deals {n}% more damage to monsters.":
        "Удочка наносит монстрам на §a{n}%§7 больше урона.",
    "Increases the chance to catch higher-tiered Trophies by {n}%.":
        "Повышает шанс поймать §6трофеи§7 более высокой ступени на §a{n}%§7.",
    "Gain a {n}% chance to spawn a Corrupted Sea Creature.":
        "Даёт §a{n}%§7 шанс призвать [Corrupted Sea Creature|Испорченное морское существо].",
    "Makes fish swim {n}% faster towards your bobber.":
        "Рыба плывёт к твоему поплавку на §a{n}%§7 быстрее.",
    "Gain a {n}% chance to instantly attract a fish.":
        "Даёт §a{n}%§7 шанс мгновенно приманить рыбу.",
    "Grants +{n} Sea Creature Chance and +{n} Fishing Wisdom when killing Sea Creatures.":
        "Даёт §3+{n}{i1} Sea Creature Chance§7 и §3+{n}{i2} Fishing Wisdom§7 при убийстве морских существ.",
    "Grants +{n} Double Hook Chance while on Combat Islands.":
        "Даёт §9+{n}{i1} Double Hook Chance§7 на §c[Combat Islands|боевых островах]§7.",

    # ----- со счётчиком до следующей ступени -----------------------------------------------------
    "Gain {n}% extra Combat XP. The {n}nd hit on a mob grants +{n} coins & +{n} exp orbs.":
        "Даёт на §a{n}%§7 больше опыта [Combat|боя]. {n}-й удар по мобу даёт §6+{n} монет§7 и §3+{n}§7 сфер опыта.",
    "Gain {n}% extra Combat XP. Grants +{n} Crit Chance.":
        "Даёт на §a{n}%§7 больше опыта [Combat|боя] и §9+{n}{i1} шанса крита§7.",
    "Gain +{n}% Catacombs XP & +{n}% Class XP, doubled on S+ runs. ⏎ Grants +{n} per {n} Catacombs levels.":
        "Даёт §a+{n}%§7 опыта §c[Catacombs|Катакомб]§7 и §a+{n}%§7 опыта §3класса§7, а на забегах на §b§lS+§7 — вдвое больше. ⏎ "
        "Даёт §c+{n}{i1}§7 за каждые {n} уровней §c[Catacombs|Катакомб]§7.",

    # ----- прочее --------------------------------------------------------------------------------
    "Grants an {n}% chance to change the color of a sheep when shearing it, which will also flip it, of course.":
        "Даёт §a{n}%§7 шанс при стрижке изменить цвет овцы, а заодно, конечно же, перевернуть её.",
    "Causes sheep to drop a random wool color when sheared.":
        "Из овец при стрижке выпадает шерсть случайного цвета.",
    "Causes sheep to drop a random wool colour when sheared.":
        "Из овец при стрижке выпадает шерсть случайного цвета.",

    # ----- атрибуты осколков: тот же вид «Имя Уровень» -------------------------------------------
    "Deal +{n}% more Damage per Grandma Wolf pet combo. ⏎ (Max {n} combo)":
        "Наносит на §c+{n}%§7 больше §c{i1} урона§7 за каждую ступень комбо питомца [Grandma Wolf|Бабушка-волчица]. ⏎ §8(Не больше {n})",
    "When under {n}% maximum HP, your Damage and Defense increase by {n}%.":
        "Когда здоровья меньше §c{n}%§7 от максимума, твои §c{i1} урон§7 и §a{i2} защита§7 выше на §a{n}%§7.",
    "When under {n}% maximum HP, your Damage and Defense increase by +{n}%.":
        "Когда здоровья меньше §c{n}%§7 от максимума, твои §c{i1} урон§7 и §a{i2} защита§7 выше на §a+{n}%§7.",
    "Gain +{n}% damage when at full health.":
        "Даёт §c+{n}%§7 урона при полном здоровье.",
    "Grants +{n} Health and +{n} Defense.":
        "Даёт §c+{n}{i1} здоровья§7 и §a+{n}{i2} защиты§7.",
    "Grants +{n} Combat Wisdom.":
        "Даёт §3+{n}{i1} Combat Wisdom§7.",
    "Grants +{n} Vitality.":
        "Даёт §4+{n}{i1} Vitality§7.",
    "Grants +{n} Defense against mobs in Crimson Isle.":
        "Даёт §a+{n}{i1} защиты§7 от мобов на §a[Crimson Isle|Багровом острове]§7.",
    "Grants +{n} Defense against spiders.":
        "Даёт §a+{n}{i1} защиты§7 от §aпауков§7.",
    "Grants +{n} Defense against the undead.":
        "Даёт §a+{n}{i1} защиты§7 от §aНежити§7.",
    "Gain +{n}% more experience orbs from killing mobs.":
        "Даёт на §a+{n}%§7 больше сфер опыта за убийство мобов.",
    "Grants +{n}% more experience orbs from killing mobs.":
        "Даёт на §a+{n}%§7 больше сфер опыта за убийство мобов.",
    "Earn +{n}% XP Orbs from killing mobs.":
        "Даёт на §a+{n}%§7 больше сфер опыта за убийство мобов.",
}

# Жаргон, который в обычном режиме остаётся английским, — в режиме full. Родительный падеж: «Даёт +{n} …».
FULL_TERMS: dict[str, str] = {
    "Mining Speed": "Скорости добычи", "Mining Fortune": "Удачи шахтёра", "Farming Fortune": "Удачи фермера",
    "Foraging Fortune": "Удачи лесоруба", "Gemstone Fortune": "Удачи самоцветов", "Magic Find": "Магического поиска",
    "Mining Wisdom": "Мудрости шахтёра", "Farming Wisdom": "Мудрости фермера", "Foraging Wisdom": "Мудрости лесоруба",
    "Combat Wisdom": "Мудрости воина", "Fishing Wisdom": "Мудрости рыбака", "Vitality": "живучести",
    "Ferocity": "Свирепости", "Respiration": "Подводного дыхания", "Overbloom": "Редкого урожая", "Sweep": "Размаха",
    "Timber": "Древесины", "Pristine": "Чистоты", "Sea Creature Chance": "Шанса морских существ",
    "Bonus Pest Chance": "Доп. шанса вредителей", "Double Hook Chance": "Шанса двойной поклёвки",
    "Wheat Fortune": "Удачи пшеницы", "Pumpkin Fortune": "Удачи тыквы", "Melon Slice Fortune": "Удачи ломтиков арбуза",
    "Melon Fortune": "Удачи арбуза", "Carrot Fortune": "Удачи моркови", "Potato Fortune": "Удачи картофеля",
    "Sugar Cane Fortune": "Удачи тростника", "Mushroom Fortune": "Удачи грибов", "Cocoa Beans Fortune": "Удачи какао",
    "Nether Wart Fortune": "Удачи незерских наростов", "Cactus Fortune": "Удачи кактусов",
    "Sunflower Fortune": "Удачи подсолнуха", "Moonflower Fortune": "Удачи лунного цветка",
    "Wild Rose Fortune": "Удачи дикой розы",
}

# Состязания фермеров в режиме full: «в состязании по …»
CONTESTS: dict[str, str] = {
    "Wheat": "пшенице", "Pumpkin": "тыкве", "Melon Slice": "ломтикам арбуза", "Melon": "арбузу", "Carrot": "моркови",
    "Potato": "картофелю", "Sugar Cane": "тростнику", "Mushroom": "грибам", "Cocoa Beans": "какао-бобам",
    "Nether Wart": "незерским наростам", "Nether Warts": "незерским наростам", "Cactus": "кактусу",
    "Sunflower": "подсолнуху", "Moonflower": "лунному цветку", "Wild Rose": "дикой розе",
}
MEDALS = {"Silver": "Нужно §fсеребро§7", "Bronze": "Нужна §cбронза§7", "Gold": "Нужно §6золото§7"}

# Типы мобов — как в 46-mob-categories и 96: «по мобам типа §2{i} Нежить§7». Цвет типа — из оригинала.
TYPES: dict[str, tuple[str, str]] = {
    "Wither": ("§8", "Иссушитель"), "Skeletal": ("§f", "Костяной"), "Undead": ("§2", "Нежить"),
    "Ender": ("§5", "Эндерский"), "Arthropod": ("§4", "Членистоногий"), "Cubic": ("§a", "Кубический"),
    "Magmatic": ("§c", "Магматический"), "Infernal": ("§4", "Инфернальный"), "Aquatic": ("§9", "Водный"),
    "Airborne": ("§7", "Летающий"), "Woodland": ("§2", "Лесной"), "Animal": ("§a", "Животное"),
}
# Мобы поимённо (описания старого вида)
MOBS: dict[str, str] = {
    "Skeletons": "скелетам", "Withers": "иссушителям", "Zombies": "зомби", "Zombie Pigmen": "зомби-свиночеловекам",
    "Spiders": "паукам", "Cave Spiders": "пещерным паукам", "Silverfish": "чешуйницам", "Slimes": "слизням",
    "Magma Cubes": "магмовым кубам", "Creepers": "криперам", "Ender Dragons": "драконам Края", "Endermen": "эндерменам",
    "Sea Creatures": "морским существам",
}
CROPS = "|".join(sorted((name[:-len(" Fortune")] for name in FULL_TERMS if name.endswith(" Fortune")
                         and name.split()[0] not in ("Mining", "Farming", "Foraging", "Gemstone")), key=len, reverse=True))
TURBO = re.compile(r"^Grants \+\{n\} (" + CROPS + r") Fortune\.(?: Requires (Silver|Bronze|Gold) in an? (.+) Contest!)?$")
TURBO_OLD = re.compile(r"^Grants \+\{n\} Farming Fortune when breaking (pumpkin|wheat|carrots?|potato(?:es)?|melons?)\.$")
OLD_CROPS = {"pumpkin": "тыквы", "wheat": "пшеницы", "carrot": "моркови", "carrots": "моркови", "potato": "картофеля",
             "potatoes": "картофеля", "melon": "арбуза", "melons": "арбуза"}
AGAINST = re.compile(r"^Increases damage dealt to (.+?)( mobs)? by \{n\}%\.$")
SHIELD = re.compile(r"^Grants \+\{n\} Defense against (\w+) mobs\.$")
# Хвост зачарований со счётчиком: своя строка под описанием
TAIL = re.compile(r"^(\{n\}[kM]?) (.+) to tier up!$")
UNITS = {"blocks": "блоков", "crops": "культур", "logs": "брёвен", "kills": "убийств", "S runs": "забегов на S",
         "Combat XP": "опыта [Combat|боя]"}


def listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " и " + names[-1]


def by_rule(body: str) -> str | None:
    """Описания, которых целая семья: урон по типам мобов, удача культур, состязания."""
    hit = TURBO.match(body)
    if hit:
        crop, medal, contest = hit.groups()
        text = "Даёт §6+{n}{i1} %s Fortune§7." % crop
        if medal:
            if contest not in CONTESTS:
                return None
            text += ROW + "%s в §a[%s Contest|состязании по %s]§7!" % (MEDALS[medal], contest, CONTESTS[contest])
        return text
    hit = TURBO_OLD.match(body)
    if hit:
        return "Даёт §6+{n}{i1} Farming Fortune§7 при сборе %s." % OLD_CROPS[hit.group(1)]
    hit = SHIELD.match(body)
    if hit and hit.group(1) in TYPES:
        code, name = TYPES[hit.group(1)]
        return "Даёт §a+{n}{i1} защиты§7 от мобов типа %s{i2} %s§7." % (code, name)
    hit = AGAINST.match(body)
    if not hit:
        return None
    names = re.split(r", and |, | and ", hit.group(1))
    if hit.group(2) and all(name in TYPES for name in names):
        kinds = ["%s{i%d} %s§7" % (TYPES[name][0], at, TYPES[name][1]) for at, name in enumerate(names, 1)]
        return "Повышает урон по мобам типа " + listed(kinds).replace("§7§7", "§7") + " на §a{n}%§7."
    if not hit.group(2) and all(name in MOBS for name in names):
        return "Повышает урон по " + listed([MOBS[name] for name in names]) + " на §a{n}%§7."
    return None


_FLAT = {key.replace(ROW, " "): key for key in BODIES}


def russian(body: str) -> tuple[str, str] | None:
    """Описание без значков (`gen_abilities.canon`) -> (английское с « ⏎ », русское с « ⏎ »); None — нет перевода."""
    key = _FLAT.get(body)
    if key is not None:
        return key, BODIES[key]
    made = by_rule(body)
    if made is None:
        return None
    english = body
    if ROW in made:                     # медаль — всегда своей строкой
        english = body.replace(" Requires ", ROW + "Requires ", 1)
    return english, made


CHOICE = re.compile(r"\[([^|\]]*)\|([^\]]*)\]")
_TERM = re.compile("|".join(re.escape(name) for name in sorted(FULL_TERMS, key=len, reverse=True)))


def normal(text: str) -> str:
    """Текст обычного режима."""
    return CHOICE.sub(r"\1", text)


def full(text: str) -> str:
    """Текст режима full: правое из скобок, одинокий жаргон — по `FULL_TERMS`."""
    out, at = [], 0
    for hit in CHOICE.finditer(text):
        out.append(_TERM.sub(lambda m: FULL_TERMS[m.group()], text[at:hit.start()]))
        out.append(hit.group(2))
        at = hit.end()
    out.append(_TERM.sub(lambda m: FULL_TERMS[m.group()], text[at:]))
    return "".join(out)


def problems() -> list[str]:
    """Описки самой таблицы: числа, ряды, непарные скобки, английское в режимном тексте."""
    out = []
    allowed = re.compile(r"XP|HP|SkyBlock|S\+|S\b|[IVX]+|\{[in]\d*\}k?M?|k\b|M\b|x\b|ℏ")
    for key, value in BODIES.items():
        for name, text in (("обычный", normal(value)), ("full", full(value))):
            if text.count("{n}") != key.count("{n}"):
                out.append(f"чисел не поровну ({name}): {key}")
            if text.count(ROW) != key.count(ROW):
                out.append(f"рядов не поровну ({name}): {key}")
            if "[" in text or "]" in text or "|" in text:
                out.append(f"непарная скобка ({name}): {key}")
        marks = [int(x) for x in re.findall(r"\{i(\d+)\}", value)]
        if sorted(set(marks)) != list(range(1, len(set(marks)) + 1)):
            out.append(f"метки значков с пропуском: {key}")
        left = allowed.sub("", re.sub("§.", "", full(value)))
        if re.search(r"[A-Za-z]{2,}", left):
            out.append(f"в режимном тексте английское «{re.search(r'[A-Za-z ]{2,}', left).group().strip()}»: {key}")
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    found = problems()
    print("описаний в таблице:", len(BODIES), "; замечаний:", len(found))
    for one in found:
        print("  ", one)
    raise SystemExit(1 if found else 0)
