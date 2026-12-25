package ru.skyblockru.core;

import java.util.List;

/**
 * Стыки внутри слипшегося куска подсказки: где кончилось одно описание и началось другое.
 *
 * <p><b>Зачем.</b> Абзац ищется целиком, от пустой строки до пустой строки. Но пустые строки
 * бывают не у всех: сундуки-магазины и часть модов их выбрасывают, а соседи дописывают к
 * описанию своё («◆ Not maxed: 5 (hold Shift)» сверху, «Come back at: Mon 25 12:30» снизу).
 * Кусок получается общий, такого ключа в словаре нет, и готовый перевод описания не
 * находился. Замер 25.12 по подсказкам всех источников: 73 тысячи показов строк оставались
 * английскими и ещё 59 тысяч переводились обрывками при готовом переводе абзаца.
 *
 * <p>Резать где попало нельзя: ключ «Grants +5 Defense.» найдётся и в середине чужой фразы.
 * Поэтому граница признаётся только там, где её поставил сервер:
 * <ul>
 *   <li>строка выше закончена — точкой, скобкой, двоеточием;</li>
 *   <li>или перенос сделан НАРОЧНО: первое слово следующей строки влезло бы в эту.</li>
 * </ul>
 * И в обоих случаях следующая строка начинается не со строчной буквы — фраза не продолжается.
 *
 * <p>Чистая логика без Minecraft: её гоняет {@code tools/check_paragraph_path.py}.
 */
public final class Seams {

	/** Чем кончается законченная строка. */
	private static final String CLOSING = ".!?:)]»\"”";

	/** Знаки пункта списка: пункты одного списка друг от друга не отрываем. */
	private static final String LIST_SIGNS = "-•▶●➤⋗■➜⊳‣›◆✔✖";

	/** Строки соседних модов: чем бы они ни кончались, наш текст они не продолжают. */
	private static final String FOREIGN_SIGNS = "◆›";

	private Seams() {
	}

	/** Самая длинная строка куска в знаках: на столько сервер готов растянуть строку. */
	public static int width(List<String> lines) {
		int width = 0;
		for (String line : lines) {
			width = Math.max(width, line.length());
		}
		return width;
	}

	/**
	 * Граница ли между двумя соседними строками.
	 *
	 * @param width ширина куска в знаках ({@link #width})
	 */
	public static boolean between(String above, String below, int width) {
		if (above.isEmpty() || below.isEmpty()) {
			return true;
		}
		if (Character.isLowerCase(below.codePointAt(0))) {
			return false;
		}
		if (CLOSING.indexOf(above.charAt(above.length() - 1)) >= 0
				|| FOREIGN_SIGNS.indexOf(above.charAt(0)) >= 0) {
			return true;
		}
		int space = below.indexOf(' ');
		int word = space < 0 ? below.length() : space;
		// запас в один знак: сервер меряет ширину не ровно в знаках
		return above.length() + 1 + word + 1 <= width;
	}

	/** Можно ли кончить часть {@code [from, to)} на строке {@code to - 1}. */
	public static boolean ends(List<String> lines, int from, int to, int width) {
		if (to >= lines.size()) {
			return true;
		}
		String next = lines.get(to);
		if (!between(lines.get(to - 1), next, width)) {
			return false;
		}
		if (next.isEmpty() || LIST_SIGNS.indexOf(next.charAt(0)) < 0) {
			return true;
		}
		// дальше идёт пункт того же списка, что начался внутри части, — рано
		for (int i = from; i < to; i++) {
			String line = lines.get(i);
			if (!line.isEmpty() && line.charAt(0) == next.charAt(0)) {
				return false;
			}
		}
		return true;
	}
}
