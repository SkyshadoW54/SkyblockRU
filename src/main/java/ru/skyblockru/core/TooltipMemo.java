package ru.skyblockru.core;

import net.minecraft.client.Minecraft;
import net.minecraft.core.component.DataComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.Style;
import net.minecraft.world.item.ItemStack;
import ru.skyblockru.config.RuConfig;

import java.util.ArrayList;
import java.util.List;

/**
 * Готовый перевод подсказки, на которую игрок смотрит.
 *
 * <p><b>Зачем (24.12).</b> Пока курсор стоит на вещи, игра строит её подсказку заново
 * КАЖДЫЙ КАДР, и мод каждый кадр переводил её с нуля: склеивал абзацы, раскладывал
 * цвета, искал строки. Замер в живом клиенте на вещи в 39 строк: 2,8 мс и почти мегабайт
 * мусора на кадр, FPS 109 → 88. А текст всё это время один и тот же.
 *
 * <p><b>Когда ответ годится.</b> Только когда совпало ВСЁ, от чего он зависит: сами строки
 * подсказки (вместе с цветами), имя вещи, данные сервера о ней (NBT, зачарования, лор),
 * поколение словарей, настройки, режим и шрифт. Разошлось хоть что-то — переводим как
 * обычно. Счётчик в подсказке тикнул — строки другие, ответ новый.
 *
 * <p>⚠️ Клавиши сюда не входят, и это не недосмотр. «Показать оригинал» (V) проверяется
 * ДО этой памяти, а справка по Shift и Alt дописывается ПОСЛЕ неё, каждый кадр заново:
 * см. {@code TextHooks}.
 *
 * <p>⚠️ Отдаём ТЕ ЖЕ компоненты, а не копии: игра хранит в них готовую раскладку букв,
 * и с копиями считала бы её заново каждый кадр. Сосед, дописавший что-то прямо в нашу
 * строку, испортил бы память — поэтому перед выдачей сверяем, что строки целы, а
 * испорченный ответ выбрасываем.
 *
 * <p>Живёт только в главном потоке: из чужого потока {@code TextHooks} выходит раньше.
 */
public final class TooltipMemo {
	private TooltipMemo() {
	}

	/** Сколько подсказок помним: соседи за один кадр спрашивают несколько вещей. */
	private static final int SLOTS = 8;

	private static final Entry[] MEMORY = new Entry[SLOTS];

	private static int next;

	/** Всё, кроме самой вещи, от чего зависит перевод. */
	public record World(int generation, boolean active, boolean enabled, boolean names,
	                     boolean mergeRuns, boolean rows, boolean parts, boolean glossary, boolean dump,
	                     int glyphs) {
		public static World now() {
			RuConfig config = RuConfig.get();
			Minecraft client = Minecraft.getInstance();
			// Ширина букв решает, где переносить строки. Сменился шрифт (ресурспак,
			// «юникод» в настройках) — сменилась и она.
			int glyphs = client == null || client.font == null ? 0 : client.font.width("Щ1i☘");
			return new World(TextTranslator.cacheGeneration(), Hypixel.isActive(), config.enabled,
					config.targets.itemName, config.mergeHeaderRuns, config.paragraphRows,
					config.paragraphParts, config.glossaryPass, config.dumpUntranslated, glyphs);
		}
	}

	/** Строка ответа и то, по чему видно, что её не тронули. */
	private record Line(Component text, Style style, int parts) {
		Line(Component text) {
			this(text, text.getStyle(), text.getSiblings().size());
		}

		boolean intact() {
			return text.getStyle() == style && text.getSiblings().size() == parts;
		}
	}

	/** Готовый ответ. */
	public static final class Entry {
		private final World world;
		private final Component name;
		private final Object nbt;
		private final Object enchants;
		private final Object lore;
		private final List<Component> before;
		private final List<Line> after;
		private final List<String> raw;
		private final int tail;

		private Entry(World world, ItemStack stack, List<Component> before, int tail,
		              List<String> raw, List<Component> translated) {
			this.world = world;
			this.name = stack.getHoverName();
			this.nbt = stack.get(DataComponents.CUSTOM_DATA);
			this.enchants = stack.get(DataComponents.ENCHANTMENTS);
			this.lore = stack.get(DataComponents.LORE);
			this.before = before;
			this.tail = tail;
			this.raw = raw;
			this.after = new ArrayList<>(translated.size());
			for (Component line : translated) {
				this.after.add(new Line(line));
			}
		}

		/** Строки, какими их прислал сервер, — их читает справка. */
		public List<String> raw() {
			return raw;
		}

		/** С какой строки начинается чужая приписка. */
		public int tail() {
			return tail;
		}

		/** Переведённые строки — в список подсказки. */
		public void into(List<Component> lines) {
			for (Line line : after) {
				lines.add(line.text());
			}
		}

		/** ⚠️ Данные вещи сравниваем по ссылке: они неизменяемы, новое значение — новый объект. */
		private boolean fits(ItemStack stack, List<Component> lines, World now) {
			if (before.size() != lines.size()
					|| nbt != stack.get(DataComponents.CUSTOM_DATA)
					|| enchants != stack.get(DataComponents.ENCHANTMENTS)
					|| lore != stack.get(DataComponents.LORE)
					|| !world.equals(now)
					|| !name.equals(stack.getHoverName())
					|| !before.equals(lines)) {
				return false;
			}
			for (Line line : after) {
				if (!line.intact()) {
					return false;
				}
			}
			return true;
		}
	}

	/** Ответ для такой же подсказки либо {@code null} — переводить как обычно. */
	public static Entry find(World now, ItemStack stack, List<Component> lines) {
		for (Entry entry : MEMORY) {
			if (entry != null && entry.fits(stack, lines, now)) {
				return entry;
			}
		}
		return null;
	}

	/**
	 * Запомнить ответ.
	 *
	 * @param world      обстановка, снятая ДО перевода: сменись словари посреди работы,
	 *                   ответ по старым не должен выдаться за новый
	 * @param before     подсказка до нас, вместе с чужой припиской
	 * @param tail       с какой строки эта приписка начинается
	 * @param raw        текст строк без приписки
	 * @param translated что вышло — без приписки и без справки
	 */
	public static void keep(World world, ItemStack stack, List<Component> before, int tail,
	                        List<String> raw, List<Component> translated) {
		if (Wiki.isSweeping()) {
			return; // обход сундука вытеснил бы то, на что игрок смотрит
		}
		MEMORY[next] = new Entry(world, stack, before, tail, raw, translated);
		next = (next + 1) % SLOTS;
	}
}
