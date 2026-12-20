package ru.skyblockru.core;

import java.util.ArrayList;
import java.util.List;

/**
 * Перевод абзаца ПО РЯДАМ: ряд оригинала остаётся рядом и с соседним не сливается.
 *
 * <p>⚠️ Зачем (20.12, версия 0.2.42). Найденный перевод абзаца мод перекладывает
 * заново по ширине: для связного текста это верно, а где Hypixel перенёс строку
 * НАМЕРЕННО (подпись и значение, имена столбиком, второй заголовок, строка под
 * описанием), склейка сливает ряды в одну строку — «Feast Flask x7 Carnival
 * Ticket x7», «Тип моба: Нежить Самый дюжий зомби.». Замер стендом по корпусу:
 * у 820 из 17 547 выложенных переводов (2,8% показов) ряды сливались, ещё 822
 * перевода (таблицы, перечни) мод не показывал вовсе — клеить их нельзя, а резать
 * нечем. Жёсткий перенос в середине абзаца прежний путь не хранит никогда.
 *
 * <p>Запись «по рядам» лежит в обычной секции {@code paragraphs}, но под ключом
 * с пометкой впереди: {@link #PREFIX} + ключ абзаца. Старый jar такой ключ не
 * строит и запись не находит — словарь можно раздавать облаком всем.
 *
 * <p>Значение: первая строка — размеры рядов В СЛОВАХ ключа через запятую,
 * дальше по строке на ряд — его перевод. Строка, начинающаяся с «=», — ряд
 * оставить как пришёл: его переведёт построчный проход (подпись, имя,
 * характеристика). За «=» стоит то, как этот ряд выглядит в целом переводе
 * абзаца: по нему запись сверяется с победившим переводом, и в нём же дырки
 * {n} этого ряда — числа абзаца раздаются в дырки значения ПОДРЯД, и без них
 * числа оставленного ряда уехали бы в следующий. Запись из одних оставленных
 * рядов значит «абзац не клеить вовсе»: все его строки переводятся построчно.
 * <pre>
 *   ⏎You've missed some Feast rewards from previous events! Feast Flask x{n} Carnival Ticket x{n}
 *   8,3,3
 *   Ты пропустил некоторые награды Feast с прошлых событий!
 *   =Feast Flask x{n}
 *   =Carnival Ticket x{n}
 * </pre>
 *
 * <p>⚠️ Почему размеры в словах, а не в строках. Одно и то же предложение у разных
 * источников разбито на строки по-разному, а ключ у них один. Граница ряда,
 * заданная числом слов, обязана попасть на конец строки ТОГО абзаца, что пришёл
 * сейчас; не попала — запись не применяется и абзац идёт прежним путём. Число
 * слов от подстановки чисел не зависит: «1,250» и «{n}» — одно слово.
 *
 * <p>Класс без Minecraft: его гоняет сторож настоящей Java
 * ({@code tools/check_rows.py}).
 */
public final class RowLayout {

	/** Пометка ключа записи «по рядам»: ⏎ (U+23CE). В тексте игры её нет. */
	public static final String PREFIX = "\u23CE";

	private RowLayout() {
	}

	/**
	 * Разобранная запись: размеры рядов в словах и перевод каждого ряда.
	 *
	 * @param sizes сколько слов ключа занимает каждый ряд
	 * @param parts перевод ряда; у оставленного ряда — как он стоит в целом переводе
	 *              (может быть пусто)
	 * @param keep  ряд оставить как пришёл: его переведёт построчный проход
	 */
	public record Plan(int[] sizes, List<String> parts, boolean[] keep) {

		/** Все ряды оставлены: абзац не клеить вовсе. */
		public boolean keepsAll() {
			for (boolean one : keep) {
				if (!one) {
					return false;
				}
			}
			return true;
		}
	}

	/**
	 * Разбирает значение записи. {@code null} — запись не по рядам или испорчена:
	 * вызывающий обязан пойти прежним путём, а не показывать её как есть.
	 */
	public static Plan parse(String value) {
		if (value == null) {
			return null;
		}
		int headEnd = value.indexOf('\n');
		if (headEnd <= 0) {
			return null;
		}
		String[] head = value.substring(0, headEnd).split(",", -1);
		if (head.length < 2) {
			return null;
		}
		int[] sizes = new int[head.length];
		for (int i = 0; i < head.length; i++) {
			String number = head[i].trim();
			if (number.isEmpty() || number.length() > 4) {
				return null;
			}
			int size = 0;
			for (int c = 0; c < number.length(); c++) {
				char digit = number.charAt(c);
				if (digit < '0' || digit > '9') {
					return null;
				}
				size = size * 10 + (digit - '0');
			}
			if (size < 1) {
				return null;
			}
			sizes[i] = size;
		}
		List<String> parts = new ArrayList<>(sizes.length);
		List<Boolean> kept = new ArrayList<>(sizes.length);
		int at = headEnd + 1;
		while (at <= value.length()) {
			int end = value.indexOf('\n', at);
			if (end < 0) {
				end = value.length();
			}
			String part = value.substring(at, end).strip();
			// «=» — ряд оставить как пришёл; за знаком — его вид в целом переводе
			boolean leave = part.isEmpty() || part.startsWith("=");
			kept.add(leave);
			parts.add(part.startsWith("=") ? part.substring(1).strip() : part);
			at = end + 1;
		}
		if (parts.size() != sizes.length) {
			return null;
		}
		boolean[] keep = new boolean[kept.size()];
		for (int i = 0; i < keep.length; i++) {
			keep[i] = kept.get(i);
		}
		return new Plan(sizes, parts, keep);
	}

	/** Сколько слов в строке: куски между пробелами, как их считает сборщик словаря. */
	public static int tokens(String line) {
		if (line == null) {
			return 0;
		}
		int count = 0;
		boolean inside = false;
		for (int i = 0; i < line.length(); i++) {
			boolean space = Character.isWhitespace(line.charAt(i));
			if (!space && !inside) {
				count++;
			}
			inside = !space;
		}
		return count;
	}

	/**
	 * Раскладывает ряды по строкам абзаца.
	 *
	 * @param lineTokens сколько слов в каждой строке пришедшего абзаца
	 * @param sizes      размеры рядов в словах
	 * @return для каждого ряда — номер строки, СЛЕДУЮЩЕЙ за его последней; или
	 *         {@code null}, если граница ряда не попала на конец строки либо
	 *         слов в абзаце не столько, сколько в записи
	 */
	public static int[] group(int[] lineTokens, int[] sizes) {
		if (lineTokens == null || sizes == null || sizes.length < 2) {
			return null;
		}
		int[] ends = new int[sizes.length];
		int line = 0;
		for (int row = 0; row < sizes.length; row++) {
			int left = sizes[row];
			while (left > 0 && line < lineTokens.length) {
				left -= lineTokens[line];
				line++;
			}
			if (left != 0) {
				return null;
			}
			ends[row] = line;
		}
		// пустые строки в хвосте не в счёт, а слова — в счёт: абзац длиннее записи
		for (int rest = line; rest < lineTokens.length; rest++) {
			if (lineTokens[rest] != 0) {
				return null;
			}
		}
		return ends;
	}

	/**
	 * Запись «по рядам» — та же самая фраза, что обычный перевод абзаца, только
	 * разрезанная? Спрашиваем, когда обычный перевод ЕСТЬ.
	 *
	 * <p>⚠️ Зачем. Обычный перевод выбирается по priority словарей: в режиме full
	 * побеждает режимный абзац, после правки корпуса — новый текст. Запись по
	 * рядам ищется раньше и перебила бы их молча: в режиме full на экране встал
	 * бы обычный перевод, после правки — старый. Поэтому она применяется, только
	 * если каждый её ряд дословно стоит в победившем переводе, по порядку
	 * (§-коды и пробелы не в счёт). Не стоит — прежний путь, без потери текста.
	 */
	public static boolean cutOf(String whole, List<String> parts) {
		if (whole == null || parts == null) {
			return false;
		}
		String flat = flat(whole);
		int from = 0;
		for (String part : parts) {
			String piece = flat(part);
			if (piece.isEmpty()) {
				continue;
			}
			int at = flat.indexOf(piece, from);
			if (at < 0) {
				return false;
			}
			from = at + piece.length();
		}
		return true;
	}

	/** Текст без §-кодов, пробелы схлопнуты: так сравниваем разрезанное с целым. */
	static String flat(String text) {
		StringBuilder out = new StringBuilder(text.length());
		boolean space = false;
		for (int i = 0; i < text.length(); i++) {
			char c = text.charAt(i);
			if (c == '\u00A7' && i + 1 < text.length()) {
				i++;
				continue;
			}
			if (Character.isWhitespace(c)) {
				space = out.length() > 0;
				continue;
			}
			if (space) {
				out.append(' ');
				space = false;
			}
			out.append(c);
		}
		return out.toString();
	}
}
