package ru.skyblockru.core;

import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * Последний шаг раскраски: числа, значки и имена, дошедшие до перевода дословно, — цветом СЕРВЕРА.
 *
 * <p>Стоит в конце каждого пути (строка, абзац, ряд, секция, список), поэтому не важно, чем
 * перевод раскрашен до него — кодами словаря или догадкой. Словарю остаются русские слова.
 * Какой знак какому отвечает, решает {@link SameTokens}.
 */
final class ServerColors {

	private ServerColors() {
	}

	/** Строки одним текстом: у каждого знака — стиль, каким он нарисован, и номер этого вида. */
	private record Flat(String text, Style[] styles, int[] look) {
	}

	static Component keep(Component source, Component made) {
		return keep(List.of(source), List.of(made)).get(0);
	}

	/** @return те же строки; менять нечего — тот же список, не копия */
	static List<Component> keep(List<Component> source, List<Component> made) {
		Map<List<Object>, Integer> seen = new HashMap<>();
		Flat from = flat(source, seen);
		Flat to = flat(made, seen);
		int[] twins = SameTokens.match(from.text(), to.text(), from.look(), to.look());

		boolean changed = false;
		for (int i = 0; i < twins.length; i++) {
			if (twins[i] < 0 || to.styles()[i] == null || from.look()[twins[i]] == to.look()[i]) {
				continue;
			}
			Style theirs = from.styles()[twins[i]];
			Style ours = to.styles()[i];
			// цвета нет — сервер прислал голый текст, красить не по чему
			if (theirs.getColor() == null) {
				continue;
			}
			to.styles()[i] = theirs.withClickEvent(ours.getClickEvent()).withHoverEvent(ours.getHoverEvent());
			changed |= !Character.isWhitespace(to.text().charAt(i));
		}
		return changed ? lines(to) : made;
	}

	private static List<Component> lines(Flat flat) {
		List<Component> out = new ArrayList<>();
		MutableComponent line = Component.empty();
		int from = 0;
		for (int i = 0; i <= flat.text().length(); i++) {
			boolean end = i == flat.text().length() || flat.styles()[i] == null;
			if (i > from && (end || !flat.styles()[i].equals(flat.styles()[from]))) {
				line.append(Component.literal(flat.text().substring(from, i)).setStyle(flat.styles()[from]));
				from = i;
			}
			if (end) {
				out.add(line);
				line = Component.empty();
				from = i + 1;
			}
		}
		return out;
	}

	private static Flat flat(List<Component> lines, Map<List<Object>, Integer> seen) {
		StringBuilder text = new StringBuilder();
		List<Style> styles = new ArrayList<>();
		for (int i = 0; i < lines.size(); i++) {
			if (i > 0) {
				text.append('\n');
				styles.add(null);        // граница строк — единственный знак без стиля
			}
			TextWalk.visit(lines.get(i), (style, part) -> {
				// цвет приходит двумя путями: стилем куска и §-кодом внутри текста
				if (LegacyText.hasCodes(part)) {
					TextWalk.visit(LegacyText.parse(part, style), (inner, piece) -> add(text, styles, inner, piece),
							Style.EMPTY);
				} else {
					add(text, styles, style, part);
				}
				return Optional.empty();
			}, Style.EMPTY);
		}
		int[] look = new int[styles.size()];
		Style last = null;
		for (int i = 0; i < look.length; i++) {
			Style style = styles.get(i);
			if (style == null) {
				look[i] = -1;
			} else {
				look[i] = style == last ? look[i - 1] : seen.computeIfAbsent(view(style), key -> seen.size());
			}
			last = style;
		}
		return new Flat(text.toString(), styles.toArray(new Style[0]), look);
	}

	private static Optional<Object> add(StringBuilder text, List<Style> styles, Style style, String part) {
		text.append(part);
		for (int i = 0; i < part.length(); i++) {
			styles.add(style);
		}
		return Optional.empty();
	}

	/** То, что видно глазом; ссылки и всплывающие подсказки — нет. */
	private static List<Object> view(Style style) {
		return List.of(style.getColor() == null ? "" : style.getColor().serialize(), style.isBold(), style.isItalic(),
				style.isUnderlined(), style.isStrikethrough(), style.isObfuscated());
	}
}
