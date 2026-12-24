package ru.skyblockru.core;

import java.util.Optional;

import net.minecraft.network.chat.FormattedText;
import net.minecraft.network.chat.Style;

/**
 * Обход текста по цветным кускам — ОДИН вызов на все версии игры.
 *
 * <p>⚠️ В 26.4 метод {@code FormattedText.visit(каждому, стиль)} переименован в
 * {@code visitUnbounded}, а имя {@code visit} досталось обходу с пределом в 65 536 кусков
 * и ещё одним аргументом. Вызовов у нас два с половиной десятка, поэтому развилка версий
 * стоит здесь, а не у каждого: зови {@code TextWalk.visit}, а не метод игры.
 */
public final class TextWalk {

	private TextWalk() {
	}

	public static <T> Optional<T> visit(FormattedText text, FormattedText.StyledContentConsumer<T> each,
			Style base) {
		//? if <26.4 {
		return text.visit(each, base);
		//?} else
		/*return text.visitUnbounded(each, base);*/
	}
}
