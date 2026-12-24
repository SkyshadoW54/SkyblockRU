package ru.skyblockru.core;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Заголовок абзаца стоит СВОЕЙ строкой — «Full Set Bonus: Strong Blood (0/4)», «Refined Bonus».
 *
 * <p><b>Зачем</b> (24.12, снимок игрока — пояс Mithril Belt):
 * <pre>
 *   Hypixel:    Full Set Bonus: Dwarf Wannabe (4/4)
 *               Grants +30 Mining Speed and +5…
 *   на экране:  Бонус полного комплекта: Dwarf
 *               Wannabe (4/4) Даёт +30 Mining…
 * </pre>
 * Заголовок отделялся, только если его текст в абзаце СОВПАЛ с построчным переводом
 * той же строки. Имя бонуса они часто пишут по-разному («Недогном» и «Dwarf Wannabe»,
 * «Доп. скорость» и «Bonus Speed»), и заголовок стекал в описание: по корпусу 24.12 —
 * 110 абзацев в режиме full и 13 в обычном.
 *
 * <p>Сверять переводы незачем: строку заголовка прислал СЕРВЕР, и где она кончается,
 * видно по ней самой.
 * <ul>
 *   <li>БОНУС узнаём по словам: счётчик «(4/4)» перевод повторяет знак в знак; нет счётчика —
 *       границу показывает цвет или имя, оставшееся английским ({@link #end}).
 *   <li>ЛЮБОЙ ДРУГОЙ — по цвету сервера: первая строка целиком одного цвета, под ней другой
 *       цвет и новая фраза («Held Item: Quick Claw», «Foraging Wisdom Boost») — {@link #colored}
 *       и {@link #colorEnd}. По дампу 24.12 так слипались 80 подсказок режима full.
 * </ul>
 *
 * <p>Здесь чистая логика без Minecraft: её гоняет {@code tools/check_head_lines.py}.
 */
public final class HeadLine {

	/**
	 * Заголовки бонусов. Список, а не «что угодно Bonus:»: «Commission Bonus: 5%»
	 * и «Everburning Bonus: 7% extra speed on…» — подпись со значением и проза.
	 */
	private static final Pattern BONUS =
			Pattern.compile("(?:Full Set|\\d+-Piece Set|Tiered|Piece|Extra) Bonus: \\S.*");

	private static final Pattern COUNTER = Pattern.compile("\\(\\d+/\\d+\\)$");

	/** Конец предложения внутри «заголовка» — значит, до счётчика стоит проза. */
	private static final Pattern PROSE = Pattern.compile("[.!?…]\\s+\\p{Lu}");

	private static final Pattern SENTENCE = Pattern.compile("[.!?…][\"'»)]*$");

	/** Длиннее заголовков не бывает: самый длинный в корпусе — 64 знака. */
	private static final int LONGEST = 96;

	private HeadLine() {
	}

	/** Это заголовок бонуса? Строка — без §-кодов, как прислал сервер. */
	public static boolean isBonus(String line) {
		return line != null && BONUS.matcher(line.strip()).matches();
	}

	/**
	 * Заголовок ли первая строка — по цветам СЕРВЕРА.
	 *
	 * <p>Строка целиком одного цвета, не серого; следующая начинается ДРУГИМ цветом и новой
	 * фразой. Одного цвета мало: «§aGrants +5 Speed» над «§7while sneaking» — одна фраза,
	 * её выдаёт строчная буква.
	 */
	public static boolean colored(List<ParagraphColors.Piece> first, List<ParagraphColors.Piece> second,
			String below) {
		String tone = null;
		for (ParagraphColors.Piece piece : first) {
			if (piece.text().isBlank()) {
				continue;
			}
			if (tone != null && !tone.equals(piece.color())) {
				return false;
			}
			tone = piece.color();
		}
		if (tone == null || tone.isEmpty() || tone.equals("gray") || tone.equals("dark_gray") || !newPhrase(below)) {
			return false;
		}
		for (ParagraphColors.Piece piece : second) {
			if (!piece.text().isBlank()) {
				return !tone.equals(piece.color());
			}
		}
		return false;
	}

	/**
	 * Конец заголовка в РАЗМЕЧЕННОМ переводе: где кончился текст первого цвета.
	 *
	 * <p>⚠️ Считаем по ТЕКСТУ, а не по кодам: «§cВНИМАНИЕ!§7 §cПредмет расплывётся!§8 (Предмет…»
	 * между двумя красными кусками возвращается к серому, но серого текста там нет, и заголовок
	 * один. Дальше обязана начаться новая фраза: «§6Автоматоны§9 с магнитным носом…» — перевод
	 * вплёл заголовок в предложение, резать нечего.
	 *
	 * @return позиция в {@code translated} или -1
	 */
	public static int colorEnd(String translated) {
		String body = ParagraphColors.bodyCodeOf(translated);
		String tone = null;
		String now = "";
		int end = -1;
		int at = 0;
		for (; at < translated.length(); at++) {
			char symbol = translated.charAt(at);
			if (symbol == '§' && at + 1 < translated.length()) {
				at++;
				if ("klmno".indexOf(Character.toLowerCase(translated.charAt(at))) < 0) {
					now = translated.substring(at - 1, at + 1);
				}
				continue;
			}
			if (Character.isWhitespace(symbol)) {
				continue;
			}
			if (tone == null) {
				if (now.isEmpty() || now.equals(body)) {
					return -1;
				}
				tone = now;
			}
			if (!now.equals(tone)) {
				break;
			}
			end = at + 1;
		}
		if (end < 0 || at >= translated.length()) {
			return -1;
		}
		String head = LegacyText.strip(translated.substring(0, end)).strip();
		// «Этот предмет можно вернуть! Используй §e/reclaim…» — цвет сменился посреди фразы:
		// если внутри есть конец предложения, заголовок обязан кончаться таким же
		if (PROSE.matcher(head).find() && !SENTENCE.matcher(head).find()) {
			return -1;
		}
		return head.length() <= LONGEST && !head.endsWith(":") && newPhrase(translated.substring(at))
				? end : -1;
	}

	/** Текст начинает фразу: большая буква, число, знак, кавычка — но не строчная буква. */
	private static boolean newPhrase(String text) {
		String body = text == null ? "" : text.strip();
		return !body.isEmpty() && !Character.isLowerCase(body.codePointAt(0))
				&& ",.;:)!?%".indexOf(body.charAt(0)) < 0;
	}

	/**
	 * Где кончается заголовок БОНУСА в переводе, который с него НАЧИНАЕТСЯ.
	 *
	 * @param translated перевод абзаца, с §-кодами или без
	 * @param line       строка заголовка от сервера, без кодов
	 * @param own        её построчный перевод или null
	 * @param runs       сколько в ней цветных кусков («Springsneak» + «SNEAK» — два)
	 * @return позиция в {@code translated} сразу за заголовком или -1
	 */
	public static int end(String translated, String line, String own, int runs) {
		ParagraphColors.Undressed text = ParagraphColors.undress(translated);
		String plain = text.plain();
		String source = line.strip();
		Matcher counter = COUNTER.matcher(source);
		if (counter.find()) {
			int at = plain.indexOf(counter.group());
			if (at <= 0 || at > LONGEST || !headLike(plain.substring(0, at))) {
				return -1;
			}
			return text.where()[at + counter.group().length() - 1] + 1;
		}
		for (String head : variants(source, own)) {
			int length = prefix(plain, head);
			if (length > 0 && (length == plain.length() || !Character.isLetterOrDigit(plain.charAt(length)))) {
				return text.where()[length - 1] + 1;
			}
		}
		// ни счётчика, ни знакомого имени — остаётся цвет: заголовок покрашен иначе, чем тело
		List<Integer> ends = ParagraphColors.markedHeadEnds(translated);
		for (int i = Math.max(1, runs) - 1; i < ends.size(); i++) {
			int end = ends.get(i);
			String head = LegacyText.strip(translated.substring(0, end)).strip();
			// покрашена одна подпись («Бонус полного комплекта:») — имя ещё впереди
			if (head.length() <= LONGEST && headLike(head) && !head.endsWith(":")) {
				return end;
			}
		}
		return -1;
	}

	/**
	 * Где НАЧИНАЕТСЯ заголовок, стоящий в середине абзаца, — вместе со своими кодами.
	 *
	 * @param own  построчный перевод строки заголовка: из него берём подпись до двоеточия
	 * @param skip сколько значимых знаков пропустить (заголовок, с которого абзац начался)
	 * @return позиция в {@code translated} или -1
	 */
	public static int inside(String translated, String own, int skip) {
		int colon = own == null ? -1 : own.indexOf(':');
		if (colon <= 0) {
			return -1;
		}
		String label = LegacyText.strip(own.substring(0, colon + 1)).strip();
		ParagraphColors.Undressed text = ParagraphColors.undress(translated);
		int at = text.plain().indexOf(label, Math.max(1, skip));
		if (at <= 0) {
			return -1;
		}
		int place = text.where()[at];
		while (place >= 2 && translated.charAt(place - 2) == '§') {
			place -= 2;
		}
		return place;
	}

	/** Как заголовок может стоять в переводе: построчный перевод; его подпись с английским именем. */
	private static List<String> variants(String source, String own) {
		List<String> out = new ArrayList<>(2);
		int colon = own == null ? -1 : own.indexOf(':');
		if (colon > 0) {
			out.add(LegacyText.strip(own).strip());
			out.add(LegacyText.strip(own.substring(0, colon + 1)).strip()
					+ source.substring(source.indexOf(':') + 1));
		}
		return out;
	}

	private static boolean headLike(String head) {
		return head.indexOf(':') > 0 && !PROSE.matcher(head).find();
	}

	/** Сколько знаков {@code text} занимает {@code head} в его начале; пробелы — мягко. -1 — не начинается. */
	private static int prefix(String text, String head) {
		int at = 0;
		int i = 0;
		while (i < head.length()) {
			if (Character.isWhitespace(head.charAt(i))) {
				while (i < head.length() && Character.isWhitespace(head.charAt(i))) {
					i++;
				}
				int was = at;
				while (at < text.length() && Character.isWhitespace(text.charAt(at))) {
					at++;
				}
				if (at == was) {
					return -1;
				}
				continue;
			}
			if (at >= text.length() || text.charAt(at) != head.charAt(i)) {
				return -1;
			}
			at++;
			i++;
		}
		return at;
	}
}
