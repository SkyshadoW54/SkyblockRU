package ru.skyblockru.mixin;

import java.util.List;
import java.util.Map;
import java.util.Set;

import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodNode;
import org.spongepowered.asm.mixin.extensibility.IMixinConfigPlugin;
import org.spongepowered.asm.mixin.extensibility.IMixinInfo;
import org.spongepowered.asm.service.MixinService;

/**
 * Применять ли перехват надписей — решаем по тому, ЧТО ЕСТЬ В ЭТОЙ ВЕРСИИ ИГРЫ.
 *
 * <p><b>Зачем.</b> Надписи над хотбаром живут в классе {@code Hud}, и цель задана строкой:
 * переименует его Mojang — Mixin при {@code defaultRequire: 1} уронил бы игру на старте.
 * Привратник вместо этого выключает один перехват и ГРОМКО говорит об этом в лог.
 *
 * <p>⚠️ Проверяем НАЛИЧИЕ МЕТОДА, а не класса и не номер версии игры. Номер — догадка;
 * наличие класса — тоже факт, но НЕ ТОТ, и он уже стоил краша на старте: в 26.2 были и
 * {@code Hud} с нашими методами, и {@code Gui} без них, а обёртка для 26.1 спрашивала
 * только «есть ли {@code Gui}».
 *
 * <p>Обёрток было две: в 26.1 те же методы лежали в {@code Gui}. 26.1.x снята 24.12.2026
 * (SkyBlock туда не пускает), {@code GuiMixin} ушёл вместе с ней. Разъедутся версии снова —
 * добавить вторую обёртку и строку в {@link #NEEDS}: механика на это рассчитана.
 *
 * <p>⚠️ Смотрим через сервис Mixin, а не {@code Class.forName}: на этом этапе
 * классы игры ещё не загружены, и обычный поиск дал бы ложное «нет».
 *
 * <p><b>⚠️ На ОБФУСЦИРОВАННЫХ версиях (1.21.x) так спрашивать нельзя</b>:
 * Loom переводит цели миксина в промежуточные имена ({@code class_329}),
 * а строка {@code "net.minecraft.client.gui.Gui"} здесь остаётся как есть —
 * оба перехвата получали «нет», заголовки на 1.21.11 оставались английскими.
 * Там выбор делала сборка (условный блок Stonecutter в {@link #applies}). Его
 * убрали вместе с 1.21.11 (11.10.2026); вернётся обфусцированная версия —
 * вернуть и его (сторож — {@code check_mixin_gate.py}, «имена в рантайме»).
 *
 * <p>⚠️ Решение ПЕЧАТАЕТСЯ в лог, и молчаливого «оба выключены» быть не может.
 * Проверка, тихо вернувшая false, выключает перехват целиком — а надписи над
 * хотбаром просто останутся английскими, и искать причину будет не по чему.
 * Это записанное правило проекта: у любого отказа должен быть голос.
 */
public class MixinGate implements IMixinConfigPlugin {

	private static final org.slf4j.Logger LOG =
			org.slf4j.LoggerFactory.getLogger("SkyblockRU");

	/**
	 * Миксин -> целевой класс и МЕТОД, без которого он бессмыслен.
	 *
	 * <p>Метод один на все перехваты: {@code setTitle}, {@code setSubtitle}
	 * и боковая панель ({@code displayScoreboardSidebar})
	 * живут там же, где {@code setOverlayMessage} (проверено javap по обоим jar).
	 */
	private static final Map<String, String[]> NEEDS = Map.of(
			"ru.skyblockru.mixin.HudMixin",
			new String[] {"net.minecraft.client.gui.Hud", "setOverlayMessage"});

	/** Сработал ли хоть один из перехватов надписей — чтобы пожаловаться, если нет. */
	private static boolean overlayHooked;

	@Override
	public void onLoad(String mixinPackage) {
	}

	@Override
	public String getRefMapperConfig() {
		return null;
	}

	@Override
	public boolean shouldApplyMixin(String targetClassName, String mixinClassName) {
		String[] needed = NEEDS.get(mixinClassName);
		if (needed == null) {
			return true;
		}
		boolean ok = applies(needed);
		// ⚠️ Прежняя запись читалась как «метод есть -> skip» и сбивала с толку:
		// слово «has» было частью шаблона, а не результатом. Печатаем ЦЕЛЬ
		// и решение, не притворяясь, что нашли метод.
		LOG.info("overlay mixin {}: target {}#{} -> {}", mixinClassName,
				needed[0], needed[1], ok ? "APPLY" : "skip");
		overlayHooked |= ok;
		return ok;
	}

	/**
	 * Применять ли этот перехват надписей.
	 *
	 * <p>Один jar идёт на несколько версий игры (26.4 и 26.4.1), значит решить можно
	 * только в рантайме. Спрашиваем МЕТОД, от которого зависит перехват.
	 *
	 * <p>⚠️ Метод отдельный НАРОЧНО: его тело читает сторож
	 * {@code check_mixin_gate.py} («имена в рантайме») — убрать метод значит
	 * молча выключить проверку.
	 */
	private static boolean applies(String[] needed) {
		return hasMethod(needed[0], needed[1]);
	}

	@Override
	public void acceptTargets(Set<String> myTargets, Set<String> otherTargets) {
		// ⚠️ Зовётся ПОСЛЕ опроса всех миксинов конфига. Если перехват
		// не подошёл, надписи над хотбаром молча останутся английскими —
		// говорим об этом громко, пока причина ещё видна.
		if (!overlayHooked && !NEEDS.isEmpty()) {
			LOG.error("NO OVERLAY HOOK: Hud does not expose"
					+ " setOverlayMessage. Action bar and titles stay English."
					+ " Check the class names for this Minecraft version.");
		}
	}

	private static boolean hasMethod(String className, String method) {
		try {
			ClassNode node = MixinService.getService()
					.getBytecodeProvider()
					.getClassNode(className.replace('.', '/'));
			if (node == null || node.methods == null) {
				return false;
			}
			for (MethodNode found : node.methods) {
				if (method.equals(found.name)) {
					return true;
				}
			}
			return false;
		} catch (Exception | LinkageError ignored) {
			// класса в этой версии нет — значит миксин не наш
			return false;
		}
	}

	@Override
	public List<String> getMixins() {
		return null;
	}

	@Override
	public void preApply(String targetClassName, ClassNode targetClass,
			String mixinClassName, IMixinInfo mixinInfo) {
	}

	@Override
	public void postApply(String targetClassName, ClassNode targetClass,
			String mixinClassName, IMixinInfo mixinInfo) {
	}
}
