package skyrubench;

import net.fabricmc.fabric.api.client.item.v1.ItemTooltipCallback;
import net.minecraft.client.Minecraft;
import net.minecraft.client.MouseHandler;
import net.minecraft.client.gui.screens.inventory.ContainerScreen;
import net.minecraft.core.component.DataComponents;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.TagParser;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.network.chat.TextColor;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.inventory.ChestMenu;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.CustomData;
import net.minecraft.world.item.component.ItemLore;
import ru.skyblockru.SkyblockRuClient;
import ru.skyblockru.core.TextTranslator;
import ru.skyblockru.core.Translator;

import java.lang.management.ManagementFactory;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Подсказки и меню: цена показа, открытие сундука, наведение, сверка двух сборок. */
final class Tips {
	private static final com.sun.management.ThreadMXBean MEMORY =
			(com.sun.management.ThreadMXBean) ManagementFactory.getThreadMXBean();
	/** Куда складываем результат, чтобы JIT не выбросил саму работу. */
	private static Object sink;
	private static List<CompoundTag> nbt;

	private Tips() {
	}

	/** Вещи из файла: имя, лор с цветами и NBT настоящих предметов по кругу. */
	static List<ItemStack> load(String file) throws Exception {
		Path data = Path.of(System.getProperty("bench.data"));
		if (nbt == null) {
			nbt = new ArrayList<>();
			for (String line : Files.readAllLines(data.resolve("nbt.txt"))) {
				try {
					nbt.add(TagParser.parseCompoundFully(line));
				} catch (Exception ignored) {
					// образец в дампе обрезан — берём остальные
				}
			}
		}
		List<ItemStack> out = new ArrayList<>();
		for (String line : Files.readAllLines(data.resolve(file))) {
			List<Component> lore = new ArrayList<>();
			for (String row : line.split("\u0004", -1)) {
				lore.add(Bench.build(new Bench.Row("", Bench.pieces(row)), -1));
			}
			ItemStack stack = new ItemStack(Items.PAPER);
			stack.set(DataComponents.CUSTOM_NAME, lore.remove(0));
			stack.set(DataComponents.LORE, new ItemLore(lore));
			CompoundTag tag = nbt.isEmpty() ? new CompoundTag() : nbt.get(out.size() % nbt.size()).copy();
			tag.putInt("bench", out.size());
			CustomData.set(DataComponents.CUSTOM_DATA, stack, tag);
			out.add(stack);
		}
		return out;
	}

	private static List<Component> tip(Minecraft client, ItemStack stack) {
		return stack.getTooltipLines(Item.TooltipContext.of(client.level), client.player, TooltipFlag.NORMAL);
	}

	private static String flat(List<Component> lines) {
		StringBuilder out = new StringBuilder();
		for (Component line : lines) {
			flat(line, Style.EMPTY, out);
			out.append('\u0004');
		}
		return out.toString();
	}

	/** ⚠️ Свой обход, а не {@code visit}: в 26.4 он другой, а стенд собирается под любую версию. */
	private static void flat(Component piece, Style above, StringBuilder out) {
		Style style = piece.getStyle().applyTo(above);
		String own = piece.plainCopy().getString();
		if (!own.isEmpty()) {
			out.append('\u0002').append(style.getColor() == null ? "" : style.getColor().serialize())
					.append(style.isBold() ? "+b" : "").append(style.isItalic() ? "+i" : "")
					.append('\u0003').append(own);
		}
		for (Component child : piece.getSiblings()) {
			flat(child, style, out);
		}
	}

	/** Весь вывод по всем подсказкам, с цветами: два jar сравнивает {@code bench_game.py}. */
	static void writeAll(Minecraft client) throws Exception {
		List<String> out = new ArrayList<>();
		int differs = 0;
		long start = System.nanoTime();
		for (ItemStack stack : load("tips-all.tsv")) {
			String first = flat(tip(client, stack));
			String again = flat(tip(client, stack));
			differs += first.equals(again) ? 0 : 1;
			out.add(first);
		}
		Files.write(Path.of(System.getProperty("bench.out") + ".tips"), out, StandardCharsets.UTF_8);
		Bench.log("подсказок %d за %.1f с, второй показ отличается у %d", out.size(),
				(System.nanoTime() - start) / 1e9, differs);
		neighbour(client);
	}

	/**
	 * Все предметы игры ({@code tools/all_items.py}): у каждого свой номер, свои цвета и
	 * жирность. Оба режима перевода — за один запуск: старт клиента дороже самого вывода.
	 */
	static void writeItems(Minecraft client) throws Exception {
		List<ItemStack> items = new ArrayList<>();
		for (String line : Files.readAllLines(Path.of(System.getProperty("bench.data")).resolve("items-all.tsv"))) {
			String[] cells = line.split("\t", 2);
			List<Component> lore = new ArrayList<>();
			for (String row : cells[1].split("\u0004", -1)) {
				lore.add(styled(Bench.pieces(row)));
			}
			ItemStack stack = new ItemStack(Items.PAPER);
			stack.set(DataComponents.CUSTOM_NAME, lore.remove(0));
			stack.set(DataComponents.LORE, new ItemLore(lore));
			CompoundTag tag = new CompoundTag();
			tag.putInt("bench", items.size());
			if (!cells[0].isEmpty()) {
				tag.putString("id", cells[0]);
			}
			CustomData.set(DataComponents.CUSTOM_DATA, stack, tag);
			items.add(stack);
		}
		for (boolean full : new boolean[] {false, true}) {
			Translator.setGroup(Translator.FULL_GROUP, full);
			Translator.reload(SkyblockRuClient.packsDir());
			TextTranslator.clearCache();
			long start = System.nanoTime();
			List<String> out = new ArrayList<>();
			for (ItemStack stack : items) {
				out.add(flat(tip(client, stack)));
			}
			Files.write(Path.of(System.getProperty("bench.out") + (full ? ".items-full" : ".items-normal")), out,
					StandardCharsets.UTF_8);
			Bench.log("режим %s: предметов %d за %.1f с", full ? "full" : "обычный", out.size(),
					(System.nanoTime() - start) / 1e9);
		}
	}

	/** Строка предмета с жирностью ({@code gold+b}); курсив сервер снимает сам. */
	private static Component styled(String[][] pieces) {
		MutableComponent out = Component.empty();
		for (String[] piece : pieces) {
			String[] look = piece[0].split("\\+");
			Style style = Style.EMPTY.withItalic(false)
					.withColor(TextColor.parseColor(look[0]).result().orElse(null));
			for (int i = 1; i < look.length; i++) {
				style = look[i].equals("b") ? style.withBold(true) : style;
			}
			out.append(Component.literal(piece[1]).setStyle(style));
		}
		return out;
	}

	/** Сосед дописывает прямо в нашу строку: из кадра в кадр копиться не должно. */
	private static void neighbour(Minecraft client) throws Exception {
		boolean[] active = {true};
		ItemTooltipCallback.EVENT.register((stack, context, type, lines) -> {
			if (!active[0]) {
				return;
			}
			for (int i = 0; i < Math.min(3, lines.size()); i++) {
				if (lines.get(i) instanceof MutableComponent line && line.getSiblings() instanceof ArrayList) {
					line.append("[сосед]");
				}
			}
			lines.add(Component.literal("цена соседа"));
		});
		int grew = 0;
		List<ItemStack> items = load("tips-seen.tsv");
		for (ItemStack stack : items) {
			String first = tip(client, stack).get(0).getString();
			for (int i = 0; i < 5; i++) {
				if (!first.equals(tip(client, stack).get(0).getString())) {
					grew++;
					break;
				}
			}
		}
		active[0] = false;
		Bench.log("сосед дописывает в строку: вещей %d, приписка копится у %d", items.size(), grew);
	}

	private static void warmUp(Minecraft client, List<ItemStack> mix) {
		for (int pass = 0; pass < 12; pass++) {
			for (ItemStack stack : mix.subList(1000, 1400)) {
				sink = tip(client, stack);
			}
		}
	}

	/** Цена одной подсказки: первый показ и показ кадр за кадром. */
	static void price(Minecraft client) throws Exception {
		warmUp(client, load("tips-mix.tsv"));
		long self = Thread.currentThread().threadId();
		for (String file : new String[] {"tips-seen.tsv", "tips-big.tsv"}) {
			List<ItemStack> items = load(file);
			for (boolean on : new boolean[] {true, false}) {
				Bench.enable(on);
				TextTranslator.clearCache();
				Translator.clearRuleCache();
				long[] cold = new long[items.size()];
				for (int i = 0; i < cold.length; i++) {
					long start = System.nanoTime();
					sink = tip(client, items.get(i));
					cold[i] = System.nanoTime() - start;
				}
				long time = 0;
				long bytes = 0;
				int shows = 40;
				for (ItemStack stack : items) {
					long before = MEMORY.getThreadAllocatedBytes(self);
					long start = System.nanoTime();
					for (int i = 0; i < shows; i++) {
						sink = tip(client, stack);
					}
					time += System.nanoTime() - start;
					bytes += MEMORY.getThreadAllocatedBytes(self) - before;
				}
				double lines = items.stream().mapToInt(stack -> tip(client, stack).size()).average().orElse(0);
				Bench.log("подсказка ~%.0f строк, мод %s: первый показ %.2f мс (худший %.1f) | под курсором %.3f мс, "
								+ "мусор %.0f КБ на кадр", lines, on ? "ВКЛ " : "ВЫКЛ",
						Arrays.stream(cold).average().orElse(0) / 1e6, Arrays.stream(cold).max().orElse(0) / 1e6,
						time / 1e6 / items.size() / shows, bytes / 1024.0 / items.size() / shows);
			}
		}
		Bench.enable(true);
	}

	/** Профиль JFR: одна и та же вещь подряд и каждая вещь впервые. */
	static void profile(Minecraft client) throws Exception {
		List<ItemStack> mix = load("tips-mix.tsv");
		List<ItemStack> big = load("tips-big.tsv");
		warmUp(client, mix);
		for (String what : new String[] {"hover", "cold"}) {
			try (jdk.jfr.Recording recording = new jdk.jfr.Recording(
					jdk.jfr.Configuration.getConfiguration("profile"))) {
				recording.start();
				long end = System.nanoTime() + 12_000_000_000L;
				int shows = 0;
				while (System.nanoTime() < end) {
					if (what.equals("cold")) {
						TextTranslator.clearCache();
						Translator.clearRuleCache();
					}
					for (ItemStack stack : what.equals("cold") ? mix : big) {
						for (int i = 0; i < (what.equals("cold") ? 1 : 30); i++) {
							sink = tip(client, stack);
							shows++;
						}
					}
				}
				recording.stop();
				recording.dump(Path.of(System.getProperty("bench.out")).resolveSibling("profile-" + what + ".jfr"));
				Bench.log("профиль %s: %.3f мс на показ", what, 12_000.0 / shows);
			}
		}
	}

	// ---- кадры при открытом меню: заходы 0–7 — новый сундук, 8–15 — курсор на вещи

	private static final int OPENINGS = 8;
	private static final int STEPS = 16;
	private static final long[] TIMES = new long[200_000];
	private static final List<double[]> OPEN_ON = new ArrayList<>();
	private static final List<double[]> OPEN_OFF = new ArrayList<>();
	private static final List<double[]> HOVER_ON = new ArrayList<>();
	private static final List<double[]> HOVER_OFF = new ArrayList<>();
	private static List<ItemStack> pool;
	private static List<ItemStack> large;
	private static int step = -1;
	private static int count;
	private static long at;

	/** @return {@code true} — замер закончен */
	static boolean frames(Minecraft client, long now, long took) throws Exception {
		if (pool == null) {
			pool = load("tips-mix.tsv");
			large = load("tips-big.tsv");
		}
		boolean hover = step >= OPENINGS;
		if (step >= 0) {
			if (hover) {
				mouse(client, 0);
			}
			long passed = now - at;
			if (passed > (hover ? 500_000_000L : 150_000_000L) && count < TIMES.length) {
				TIMES[count++] = took;
			}
			if (passed < (hover ? 2_500_000_000L : 4_200_000_000L)) {
				return false;
			}
			boolean on = step % 2 == 0;
			(hover ? on ? HOVER_ON : HOVER_OFF : on ? OPEN_ON : OPEN_OFF).add(Bench.stat(TIMES, count));
			client.gui.setScreen(null);
		}
		step++;
		if (step >= STEPS) {
			Bench.report("открыт сундук, 54 новые вещи", OPEN_ON, OPEN_OFF);
			Bench.report("курсор на вещи в ~39 строк", HOVER_ON, HOVER_OFF);
			return true;
		}
		Bench.enable(step % 2 == 0);
		int from = step < OPENINGS ? step * 60 : (step - OPENINGS) * 7;
		SimpleContainer chest = new SimpleContainer(54);
		for (int i = 0; i < 54; i++) {
			chest.setItem(i, (step < OPENINGS ? pool : large).get(from + i));
		}
		client.gui.setScreen(new ContainerScreen(ChestMenu.sixRows(1, client.player.getInventory(), chest),
				client.player.getInventory(), Component.literal("Bench")));
		mouse(client, step >= OPENINGS ? 0 : -1);
		at = now;
		count = 0;
		return false;
	}

	/** Ставит курсор на ячейку сундука либо в угол ({@code slot} −1) — без участия настоящей мыши. */
	static void mouse(Minecraft client, int slot) throws Exception {
		double scale = client.getWindow().getGuiScale();
		// окно сундука 176×222, первая ячейка в нём на (8, 18), её середина — ещё по 8
		set(client.mouseHandler, "xpos",
				slot >= 0 ? ((client.getWindow().getGuiScaledWidth() - 176) / 2.0 + 16 + slot % 9 * 18) * scale : 2);
		set(client.mouseHandler, "ypos",
				slot >= 0 ? ((client.getWindow().getGuiScaledHeight() - 222) / 2.0 + 26 + slot / 9 * 18) * scale : 2);
	}

	private static void set(MouseHandler mouse, String field, double value) throws Exception {
		Field found = MouseHandler.class.getDeclaredField(field);
		found.setAccessible(true);
		found.setDouble(mouse, value);
	}
}
