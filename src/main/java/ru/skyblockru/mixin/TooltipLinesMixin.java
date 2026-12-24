package ru.skyblockru.mixin;

//? if >=26.4
/*import com.llamalad7.mixinextras.injector.ModifyExpressionValue;*/
import net.minecraft.client.gui.components.Tooltip;
import org.spongepowered.asm.mixin.Mixin;
//? if >=26.4 {
/*import org.spongepowered.asm.mixin.injection.At;
import ru.skyblockru.hook.TextHooks;
*///?}

/**
 * Строки подсказки остаются такими, какими их прислал Hypixel и разложил перевод.
 *
 * <p>⚠️ С 26.4 игра САМА переносит подсказку предмета на ширине 170 пикселей:
 * {@code Tooltip.createForItem} спрашивает {@code TooltipDisplay.splitLines()}, а у предмета без
 * этого компонента там {@code true} (проверено по байткоду). У SkyBlock строки уже разбиты
 * сервером и бывают шире: «Бонус полного комплекта: Dwarf Wannabe (4/4)» — около 240 пикселей,
 * и игра снова рвала бы заголовок надвое, а ровно разложенный абзац превращала в лесенку.
 *
 * <p>Перенос снимаем, только пока подсказки переводим мы. Мод выключен или это не SkyBlock —
 * игра ведёт себя по-своему. До 26.4 переноса не было вовсе, и перехватывать нечего.
 */
@Mixin(Tooltip.class)
public abstract class TooltipLinesMixin {

	//? if >=26.4 {
	/*@ModifyExpressionValue(
			method = "createForItem(Ljava/util/List;Lnet/minecraft/network/chat/Component;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/client/gui/components/Tooltip;",
			at = @At(value = "INVOKE",
					target = "Lnet/minecraft/world/item/component/TooltipDisplay;splitLines()Z"))
	private static boolean skyblockru$keepLines(boolean split) {
		return split && !TextHooks.translatesTooltips();
	}
	*///?}
}
