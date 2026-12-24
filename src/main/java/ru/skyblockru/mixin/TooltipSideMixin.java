package ru.skyblockru.mixin;

import net.minecraft.client.gui.GuiGraphicsExtractor;
//? if <26.4 {
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
//?} else
/*import net.minecraft.client.gui.components.inventory.SlotWidget;*/
import net.minecraft.world.inventory.Slot;
//? if >=26.4
/*import org.spongepowered.asm.mixin.Final;*/
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import ru.skyblockru.core.WikiPanel;

/**
 * Заказывает справку ОТДЕЛЬНЫМ окном сбоку от подсказки предмета.
 *
 * <p>Точка — место, где игра ставит подсказку предмета под курсором: на выходе
 * из него подсказка уже заказана, а справка для того же предмета уже приготовлена
 * {@code ItemTooltipCallback}. Проверено по байткоду:
 * <ul>
 *   <li>до 26.3 — {@code AbstractContainerScreen.extractTooltip}: читает
 *       {@code hoveredSlot} и зовёт {@code setTooltipForNextFrame};
 *   <li>с 26.4 у экрана нет ни того, ни другого: каждая ячейка — свой {@code SlotWidget},
 *       и подсказку ставит она сама. Ранние выходы («не под курсором», «в руке предмет»)
 *       стоят раньше {@code TAIL}, поэтому сюда доходит только показанная подсказка.
 * </ul>
 *
 * <p>⚠️ Здесь панель только ЗАКАЗЫВАЕТСЯ, а не рисуется. Подсказку предмета
 * игра выводит позже и последней, на новом слое — нарисованное здесь
 * оказалось бы ПОД ней (11.10, сборка SkyBlock Enhanced: справка пряталась
 * за подсказку). Рисует {@code DeferredTooltipMixin} — сразу после неё.
 *
 * <p>⚠️ Своё окно — не дописывание строк в чужую подсказку: подсказка
 * предмета остаётся ровно такой, какой была.
 */
//? if <26.4 {
@Mixin(AbstractContainerScreen.class)
public abstract class TooltipSideMixin {

	@Shadow
	protected Slot hoveredSlot;

	@Inject(method = "extractTooltip", at = @At("TAIL"))
	private void skyblockru$sidePanel(GuiGraphicsExtractor extractor,
	                                  int mouseX, int mouseY, CallbackInfo info) {
		Slot slot = this.hoveredSlot;
		if (slot == null || !slot.hasItem()) {
			return;
		}
		WikiPanel.request(extractor, slot.getItem(), mouseX, mouseY);
	}
}
//?} else {
/*@Mixin(SlotWidget.class)
public abstract class TooltipSideMixin {

	@Shadow
	@Final
	private Slot slot;

	@Inject(method = "extractTooltipForNextRenderPass", at = @At("TAIL"))
	private void skyblockru$sidePanel(GuiGraphicsExtractor extractor, CallbackInfo info) {
		if (this.slot.hasItem()) {
			WikiPanel.request(extractor, this.slot.getItem(), extractor.mouseX(), extractor.mouseY());
		}
	}
}
*///?}
