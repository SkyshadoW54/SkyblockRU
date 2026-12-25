package skyrubench;

import net.fabricmc.api.ClientModInitializer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.network.chat.TextColor;
import net.minecraft.server.ServerScoreboard;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.decoration.ArmorStand;
import net.minecraft.world.entity.decoration.Mannequin;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.scores.DisplaySlot;
import net.minecraft.world.scores.Objective;
import net.minecraft.world.scores.PlayerTeam;
import net.minecraft.world.scores.ScoreHolder;
import net.minecraft.world.scores.criteria.ObjectiveCriteria;
import ru.skyblockru.config.RuConfig;
import ru.skyblockru.core.Diagnostics;
import ru.skyblockru.core.Hypixel;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Random;
import java.util.Set;

/**
 * Замер FPS в настоящем клиенте: одиночный мир, сцена «хаб», мод то включён, то выключен.
 *
 * <p>Запускает {@code tools/bench_game.py}; сам мод ни к чему не подключается. Режим — в
 * свойстве {@code bench.mode}: {@code fps}, {@code tips} (вывод всех подсказок),
 * {@code items} (все предметы игры, {@code tools/all_items.py}),
 * {@code profile} (профиль JFR), {@code look} (снимки экрана).
 *
 * <p>⚠️ Мод включаем и выключаем ВПЕРЕМЕШКУ, раундами по несколько секунд: ноутбук греется,
 * чанки догружаются, и два отдельных запуска сравнивали бы не мод, а погоду.
 */
public class Bench implements ClientModInitializer {
	private static final Path OUT = Path.of(System.getProperty("bench.out"));
	private static final String MODE = System.getProperty("bench.mode", "fps");
	private static final int TAGS = Integer.getInteger("bench.tags", 150);
	private static final int PEOPLE = Integer.getInteger("bench.people", 60);
	private static final int ROUNDS = Integer.getInteger("bench.rounds", 3);
	private static final long ROUND_NS = 3_500_000_000L;
	/** Первые доли секунды после переключения не считаем: кэши ещё от прежнего состояния. */
	private static final long SKIP_NS = 700_000_000L;
	/** Сколько ждём, пока мир построится: до этого кадр мерит генерацию чанков. */
	private static final long SETTLE_NS = Integer.getInteger("bench.settle", 32) * 1_000_000_000L;

	/** Строка дампа: куски «цвет, текст». */
	record Row(String src, String[][] pieces) {
	}

	private enum Step { MENU, LOADING, SETTLING, MEASURING, TOOLTIPS, LOOK, DONE }

	private static final List<Row> TAG_ROWS = new ArrayList<>();
	private static final List<Row> PANEL_ROWS = new ArrayList<>();
	private static final List<ArmorStand> STANDS = new ArrayList<>();
	private static final Set<Entity> OURS = Collections.newSetFromMap(new IdentityHashMap<>());
	private static final List<double[]> ON = new ArrayList<>();
	private static final List<double[]> OFF = new ArrayList<>();
	private static final Random RANDOM = new Random(3);
	private static final long[] TIMES = new long[1_000_000];

	private static Step step = Step.MENU;
	private static long since;
	private static long last;
	private static long lastChurn;
	private static int count;
	private static int round;
	private static int swept;
	private static boolean placed;

	@Override
	public void onInitializeClient() {
		try {
			for (String line : Files.readAllLines(Path.of(System.getProperty("bench.data"), "rows.tsv"))) {
				String[] cells = line.split("\t", -1);
				Row row = new Row(cells[0], pieces(cells[1]));
				if (cells[0].equals("name_tag")) {
					TAG_ROWS.add(row);
				} else if (cells[0].equals("scoreboard")) {
					PANEL_ROWS.add(row);
				}
			}
		} catch (Exception problem) {
			throw new IllegalStateException(problem);
		}
	}

	static String[][] pieces(String cell) {
		return Arrays.stream(cell.split("\u0002", -1)).map(piece -> piece.split("\u0003", 2))
				.filter(pair -> pair.length == 2).toArray(String[][]::new);
	}

	/** Собирает строку, как её прислал сервер. {@code salt} ≥ 0 меняет в ней числа. */
	static Component build(Row row, int salt) {
		MutableComponent out = Component.empty();
		for (String[] piece : row.pieces) {
			String name = piece[0].split("\\+")[0];
			TextColor color = name.isEmpty() ? null : TextColor.parseColor(name).result().orElse(null);
			out.append(Component.literal(salt < 0 ? piece[1] : bump(piece[1], salt))
					.setStyle(Style.EMPTY.withColor(color)));
		}
		return out;
	}

	private static String bump(String text, int salt) {
		StringBuilder out = new StringBuilder(text);
		for (int i = 0; i < out.length(); i++) {
			char c = out.charAt(i);
			boolean code = i > 0 && out.charAt(i - 1) == '§';
			boolean lastDigit = i + 1 == out.length() || !Character.isDigit(out.charAt(i + 1));
			if (!code && c >= '0' && c <= '9' && lastDigit) {
				out.setCharAt(i, (char) ('0' + (c - '0' + salt) % 10));
			}
		}
		return out.toString();
	}

	static void log(String format, Object... args) {
		String line = args.length == 0 ? format : String.format(Locale.ROOT, format, args);
		try {
			Files.writeString(OUT, line + "\n", StandardCharsets.UTF_8,
					StandardOpenOption.CREATE, StandardOpenOption.APPEND);
		} catch (Exception ignored) {
			// некуда писать — замер всё равно пропал
		}
	}

	static void enable(boolean on) {
		RuConfig.get().enabled = on;
	}

	/** Каждый кадр, поток отрисовки. */
	public static void frame(Minecraft client) {
		long now = System.nanoTime();
		long took = now - last;
		last = now;
		try {
			advance(client, now, took);
		} catch (Throwable problem) {
			log("ОШИБКА " + problem);
			problem.printStackTrace();
			finish(client);
		}
	}

	private static void go(Step next, long now) {
		step = next;
		since = now;
		count = 0;
	}

	private static void finish(Minecraft client) {
		step = Step.DONE;
		client.stop();
	}

	private static void advance(Minecraft client, long now, long took) throws Exception {
		long passed = now - since;
		switch (step) {
			case MENU -> {
				if (!client.isGameLoadFinished()) {
					since = now;
				} else if (passed > 2_000_000_000L) {
					go(Step.LOADING, now);
					openWorld(client);
				}
			}
			case LOADING -> {
				if (client.level != null && client.player != null) {
					go(Step.SETTLING, now);
				}
			}
			case SETTLING -> {
				if (MODE.equals("tips") && passed > 2_000_000_000L) {
					Tips.writeAll(client);
					finish(client);
					return;
				}
				if (MODE.equals("items") && passed > 2_000_000_000L) {
					Tips.writeItems(client);
					finish(client);
					return;
				}
				if (!placed && passed > 4_000_000_000L) {
					placed = true;
					placeScene(client);
				}
				if (MODE.equals("look") && passed > 9_000_000_000L) {
					go(Step.LOOK, now);
					return;
				}
				// ⚠️ Фигуры прошлых запусков догружаются вместе с чанками. Без уборки сцена
				// с каждым запуском тяжелела, и 132 FPS за вечер превратились в 61.
				if (swept < 3 && passed > (10 + 5L * swept) * 1_000_000_000L) {
					swept++;
					removeStrangers(client);
				}
				if (passed > SETTLE_NS) {
					if (MODE.equals("profile")) {
						Tips.profile(client);
						finish(client);
						return;
					}
					log("видеокарта: %s", com.mojang.blaze3d.systems.RenderSystem.getDevice()
							.getDeviceInfo().name());
					log("окно %dx%d, прорисовка %d, надписей %d, фигур %d", client.getWindow().getWidth(),
							client.getWindow().getHeight(), client.options.renderDistance().get(), TAGS, PEOPLE);
					enable(true);
					go(Step.MEASURING, now);
				}
			}
			case MEASURING -> {
				churn(client, now);
				if (passed > SKIP_NS && count < TIMES.length) {
					TIMES[count++] = took;
				}
				if (passed > ROUND_NS) {
					(round % 2 == 0 ? ON : OFF).add(stat(TIMES, count));
					round++;
					enable(round % 2 == 0);
					go(Step.MEASURING, now);
					if (round >= ROUNDS * 2) {
						report("лобби", ON, OFF);
						enable(true);
						// без этой строки «мод ничего не стоит» могло бы значить «мод молчал»
						log("мод работал: ворота %s, режим «%s», переведено строк %d",
								Hypixel.isActive() ? "открыты" : "ЗАКРЫТЫ", Hypixel.currentMode(),
								Diagnostics.hitTotal());
						Tips.price(client);
						go(Step.TOOLTIPS, now);
					}
				}
			}
			case TOOLTIPS -> {
				if (Tips.frames(client, now, took)) {
					finish(client);
				}
			}
			case LOOK -> {
				if (Look.frames(client, now)) {
					finish(client);
				}
			}
			case DONE -> {
			}
		}
	}

	/** Число кадров, средний, 99-й процентиль, худший — в миллисекундах. */
	static double[] stat(long[] times, int size) {
		long[] sorted = Arrays.copyOf(times, size);
		Arrays.sort(sorted);
		return new double[] {size, Arrays.stream(sorted).average().orElse(0) / 1e6,
				sorted[(int) (size * 0.99)] / 1e6, sorted[size - 1] / 1e6};
	}

	static void report(String what, List<double[]> on, List<double[]> off) {
		for (List<double[]> side : List.of(on, off)) {
			double[] mean = new double[4];
			for (double[] one : side) {
				for (int i = 0; i < 4; i++) {
					mean[i] += one[i] / side.size();
				}
			}
			log("%-34s мод %s: FPS %3.0f | кадр %.2f мс, 99%% быстрее %.1f, худший %.1f", what,
					side == on ? "ВКЛ " : "ВЫКЛ", 1000 / mean[1], mean[1], mean[2], mean[3]);
		}
	}

	private static void openWorld(Minecraft client) {
		if (Files.exists(client.gameDirectory.toPath().resolve("saves/bench/level.dat"))) {
			client.createWorldOpenFlows().openWorld("bench", () -> log("ОШИБКА мир не открылся"));
			return;
		}
		LevelSettings settings = new LevelSettings("bench", GameType.SPECTATOR,
				new LevelSettings.DifficultySettings(Difficulty.PEACEFUL, false, false), true,
				WorldDataConfiguration.DEFAULT);
		client.createWorldOpenFlows().createFreshLevel("bench", settings,
				new WorldOptions(20261224L, false, false),
				WorldPresets::createNormalWorldDimensions, new TitleScreen());
	}

	/** Двадцать раз в секунду меняем числа у десятой части надписей — здоровье и таймеры. */
	private static void churn(Minecraft client, long now) {
		if (now - lastChurn < 50_000_000L) {
			return;
		}
		lastChurn = now;
		int from = RANDOM.nextInt(10);
		client.getSingleplayerServer().execute(() -> {
			for (int i = from; i < STANDS.size(); i += 10) {
				STANDS.get(i).setCustomName(build(TAG_ROWS.get(i % TAG_ROWS.size()), RANDOM.nextInt(1000)));
			}
		});
	}

	private static void removeStrangers(Minecraft client) {
		IntegratedServer server = client.getSingleplayerServer();
		server.execute(() -> {
			List<Entity> gone = new ArrayList<>();
			for (Entity entity : server.overworld().getAllEntities()) {
				if ((entity instanceof ArmorStand || entity instanceof Mannequin) && !OURS.contains(entity)) {
					gone.add(entity);
				}
			}
			gone.forEach(Entity::discard);
		});
	}

	private static void placeScene(Minecraft client) {
		IntegratedServer server = client.getSingleplayerServer();
		server.execute(() -> {
			ServerLevel level = server.overworld();
			ServerPlayer player = server.getPlayerList().getPlayers().get(0);
			player.setGameMode(GameType.SPECTATOR);
			double y = 110;
			player.teleportTo(level, 0.5, y, 0.5, Set.of(), 0f, 12f, true);
			Random random = new Random(11);
			for (int i = 0; i < TAGS; i++) {
				ArmorStand stand = new ArmorStand(level, -14 + random.nextDouble() * 28,
						y - 5 + random.nextDouble() * 9, 9 + random.nextDouble() * 26);
				stand.setNoGravity(true);
				stand.setInvisible(true);
				stand.setCustomName(build(TAG_ROWS.get(i % TAG_ROWS.size()), -1));
				stand.setCustomNameVisible(true);
				OURS.add(stand);
				STANDS.add(stand);
				level.addFreshEntity(stand);
			}
			for (int i = 0; i < PEOPLE; i++) {
				Mannequin person = Mannequin.create(EntityTypes.MANNEQUIN, level);
				person.snapTo(-13 + random.nextDouble() * 26, y - 6, 8 + random.nextDouble() * 24, 180f, 0f);
				person.setNoGravity(true);
				OURS.add(person);
				level.addFreshEntity(person);
			}
			ServerScoreboard board = server.getScoreboard();
			Objective objective = board.getObjective("bench");
			if (objective == null) {
				objective = board.addObjective("bench", ObjectiveCriteria.DUMMY,
						Component.literal("SKYBLOCK"), ObjectiveCriteria.RenderType.INTEGER, false, null);
			}
			board.setDisplayObjective(DisplaySlot.SIDEBAR, objective);
			for (int i = 0; i < 15; i++) {
				String who = "§" + "0123456789abcdef".charAt(i);
				PlayerTeam team = board.getPlayerTeam("b" + i);
				if (team == null) {
					team = board.addPlayerTeam("b" + i);
				}
				team.setPlayerPrefix(build(PANEL_ROWS.get(i * 5 % PANEL_ROWS.size()), -1));
				board.addPlayerToTeam(who, team);
				board.getOrCreatePlayerScore(ScoreHolder.forNameOnly(who), objective).set(15 - i);
			}
		});
	}
}
