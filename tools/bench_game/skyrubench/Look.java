package skyrubench;

import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.inventory.ContainerScreen;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetSubtitleTextPacket;
import net.minecraft.network.protocol.game.ClientboundSetTitleTextPacket;
import net.minecraft.network.protocol.game.ClientboundSetTitlesAnimationPacket;
import net.minecraft.network.protocol.game.ClientboundTabListPacket;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.BossEvent;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.inventory.ChestMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.scores.DisplaySlot;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Снимки экрана: каждое место, где мод подменяет текст, — чтобы глазами проверить новую версию игры.
 *
 * <p>Сторож {@code check_mixin_gate} видит, что перехват НАЙДЁТ точку; что на экране
 * получилось верно — видно только здесь.
 */
final class Look {
	/** Снимок: имя, ячейка под курсором (−1 — курсор в углу), включён ли мод. */
	private record Shot(String name, int slot, boolean on) {
	}

	private static final List<Shot> SHOTS = List.of(new Shot("1-hud", -1, true), new Shot("2-tab", -1, true),
			new Shot("3-left", 0, true), new Shot("4-right", 8, true), new Shot("5-low", 49, true),
			new Shot("6-long", 1, true), new Shot("7-off", 0, false), new Shot("8-pause", -1, true));

	private static List<ItemStack> items;
	private static int index = -1;
	private static long at;
	private static boolean taken;

	private Look() {
	}

	/** @return {@code true} — все снимки сделаны */
	static boolean frames(Minecraft client, long now) throws Exception {
		if (items == null) {
			items = Tips.load("look-items.tsv");
			hud(client);
		}
		if (index >= 0) {
			Shot shot = SHOTS.get(index);
			Tips.mouse(client, shot.slot);
			if (!taken && now - at > 1_500_000_000L) {
				taken = true;
				Screenshot.grab(client.gameDirectory, "look-" + shot.name + ".png",
						client.gameRenderer.mainRenderTarget(), 1, done -> Bench.log("снимок %s", shot.name));
			}
			if (now - at < 2_200_000_000L) {
				return false;
			}
			client.gui.setScreen(null);
			client.options.keyPlayerList.setDown(false);
		}
		if (++index >= SHOTS.size()) {
			return true;
		}
		Shot next = SHOTS.get(index);
		Bench.enable(next.on);
		client.options.keyPlayerList.setDown(next.name.endsWith("tab"));
		if (next.name.endsWith("pause")) {
			client.gui.setScreen(new PauseScreen(true));
		} else if (next.slot >= 0) {
			SimpleContainer chest = new SimpleContainer(54);
			for (int i = 0; i < 54; i++) {
				chest.setItem(i, items.get(i % items.size()));
			}
			chest.setItem(8, items.get(0));
			chest.setItem(49, items.get(0));
			client.gui.setScreen(new ContainerScreen(ChestMenu.sixRows(1, client.player.getInventory(), chest),
					client.player.getInventory(), Component.literal("Your Skills")));
		}
		Tips.mouse(client, next.slot);
		at = now;
		taken = false;
		return false;
	}

	/** Чат, полоса над хотбаром, заголовок, босс, таб — теми же путями, какими их шлёт сервер. */
	private static void hud(Minecraft client) throws Exception {
		Map<String, Component> rows = new HashMap<>();
		for (String line : Files.readAllLines(Path.of(System.getProperty("bench.data"), "look-hud.tsv"))) {
			String[] cells = line.split("\t", 2);
			rows.put(cells[0], Bench.build(new Bench.Row("", Bench.pieces(cells[1])), -1));
		}
		IntegratedServer server = client.getSingleplayerServer();
		server.execute(() -> {
			ServerPlayer player = server.getPlayerList().getPlayers().get(0);
			for (int i = 0; rows.containsKey("chat" + i); i++) {
				player.sendSystemMessage(rows.get("chat" + i));
			}
			player.sendOverlayMessage(rows.get("bar"));
			player.connection.send(new ClientboundSetTitlesAnimationPacket(0, 60, 0));
			player.connection.send(new ClientboundSetSubtitleTextPacket(rows.get("subtitle")));
			player.connection.send(new ClientboundSetTitleTextPacket(rows.get("title")));
			player.connection.send(new ClientboundTabListPacket(rows.get("header"), rows.get("footer")));
			server.getScoreboard().setDisplayObjective(DisplaySlot.LIST, server.getScoreboard().getObjective("bench"));
			ServerBossEvent boss = new ServerBossEvent(UUID.randomUUID(), rows.get("boss"),
					BossEvent.BossBarColor.PINK, BossEvent.BossBarOverlay.PROGRESS);
			boss.addPlayer(player);
		});
	}
}
