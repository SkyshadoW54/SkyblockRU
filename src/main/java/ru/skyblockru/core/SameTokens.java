package ru.skyblockru.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Что дошло от сервера до перевода ДОСЛОВНО: числа, значки, английские имена.
 *
 * <p><b>Зачем.</b> Цвет такого места гадать не нужно — его прислал сервер. Прежний перенос
 * искал в переводе КУСОК оригинала целиком, и кусок терялся, стоило переводу что-то вставить
 * внутрь («§3+7α Sea Creature Chance» → «+7α к Sea Creature Chance»), а одинокая цифра
 * и повтор («(+20) (+20)») не переносились никогда. Чинили трижды и каждый раз МЕСТО:
 * значок, «❣», цифра. Здесь — признак: не кусок, а его неделимые части.
 *
 * <p>Пара считается доказанной, если место встретилось в оригинале и в переводе ОДИНАКОВОЕ
 * число раз (тогда k-е отвечает k-му) либо в оригинале оно всюду одного цвета. Иначе молчим:
 * цвет останется тем, каким его поставил словарь.
 *
 * <p>Чистая логика без Minecraft: её гоняет настоящая Java из {@code tools/check_server_colors.py}.
 */
public final class SameTokens {

	/** Знаки предложения: перевод ставит их по-своему, считать их по порядку нельзя. */
	private static final String SENTENCE = ".,!?:;\"'«»“”„‘’—–…%&~+-−";

	/** Перечень зачарований: «Growth V, Protection V, Thorns III». */
	private static final Pattern ENCHANT = Pattern.compile("\\s*[A-Z][A-Za-z' -]* [IVXLC]+\\s*");

	/** Сокращения времени: «7h» → «7 ч». */
	private static final Map<Character, List<String>> UNITS = Map.of(
			'd', List.of("д", "дн", "день", "дня", "дней"),
			'h', List.of("ч", "час", "часа", "часов"),
			'm', List.of("м", "мин", "минута", "минуты", "минут"),
			's', List.of("с", "сек", "секунда", "секунды", "секунд"));

	/** Связка между числом и его словом: «+5 к здоровью», «10% от здоровья», «+5 к характеристике Удача». */
	private static final Set<String> GLUE = Set.of("к", "ко", "от", "характеристике");

	/** Дальше идёт уже другая фраза: «5 в секунду», «3 и больше». */
	private static final Set<String> OWN_PHRASE = Set.of("в", "во", "на", "за", "с", "со", "из", "по", "и",
			"или", "при", "для", "у", "о", "об", "под", "над", "без", "через", "после", "до", "если", "когда",
			"пока", "что", "чтобы", "как", "а", "но", "не", "ни", "каждый", "каждую", "каждые", "каждое");

	private SameTokens() {
	}

	/** Неделимое место: число со знаком и «%», слово латиницей, один значок. */
	private record Token(int from, int to, char kind) {
	}

	/**
	 * Для каждого знака перевода — номер знака оригинала, чей вид он обязан повторить, или -1.
	 *
	 * @param source строки оригинала через перевод строки, без §-кодов
	 * @param made   строки перевода так же
	 * @param look   вид каждого знака оригинала: у одинаково нарисованных — одно число
	 * @param own    вид каждого знака перевода, теми же числами
	 */
	public static int[] match(String source, String made, int[] look, int[] own) {
		int[] out = new int[made.length()];
		int only = onlyLook(source, look, 0, source.length());
		Arrays.fill(out, only);
		if (only >= 0) {
			return out;
		}
		List<Token> theirs = tokens(source);
		List<Token> ours = tokens(made);
		int[] paired = new int[ours.size()];
		Arrays.fill(paired, -1);
		boolean[] used = new boolean[theirs.size()];
		pair(source, made, look, own, theirs, ours, paired, used, false);
		// «+5» стало «5»: то же число без знака — вторым проходом, среди оставшихся
		pair(source, made, look, own, theirs, ours, paired, used, true);

		int body = body(made, own);
		for (int k = 0; k < paired.length; k++) {
			if (paired[k] < 0) {
				continue;
			}
			Token to = ours.get(k);
			Token from = theirs.get(paired[k]);
			int skipTo = digitsAt(made, to);
			int skipFrom = digitsAt(source, from);
			for (int i = to.from(); i < to.to(); i++) {
				int at = skipFrom + i - skipTo;
				out[i] = Math.max(from.from(), Math.min(from.to() - 1, at));
			}
			if (to.kind() == 'n') {
				unit(source, from.to(), made, to.to(), out);
			}
			stuck(source, from, made, to, out);
			phrase(source, look, theirs, paired[k], used, made, own, to.to(), body, out);
			brackets(source, look, from, made, to, out);
		}
		enchantList(source, made, look, out);
		return out;
	}

	/**
	 * «§a5 XP Orbs» → «§a5 сфер опыта»: слова, которые сервер красит одним куском с числом или
	 * значком. Красим столько же русских слов сразу за местом; «к» и «от» в счёт не идут.
	 * Слово, которому словарь дал СВОЙ цвет, не трогаем: заливаем только цвет описания.
	 *
	 * <p>Начинает фразу только число («5», «2x») или значок. За именем порядок слов другой
	 * («Blessed Bonus» → «Бонус Blessed»), и число внутри имени («Magic 8 Ball») — тоже имя.
	 */
	private static void phrase(String source, int[] look, List<Token> theirs, int at, boolean[] used,
			String made, int[] own, int end, int body, int[] out) {
		Token head = theirs.get(at);
		if (head.kind() == 'w' && (head.from() == 0 || !digit(source.charAt(head.from() - 1)))
				|| at > 0 && theirs.get(at - 1).kind() == 'w' && look[theirs.get(at - 1).from()] == look[head.from()]
						&& source.substring(theirs.get(at - 1).to(), head.from()).isBlank()) {
			return;
		}
		int left = 0;
		for (int k = at + 1; k < theirs.size(); k++) {
			Token word = theirs.get(k);
			if (word.kind() != 'w' || used[k] || look[word.from()] != look[head.to() - 1]
					|| !source.substring(theirs.get(k - 1).to(), word.from()).isBlank()) {
				break;
			}
			left++;
		}
		int from = end;
		while (left > 0) {
			int start = from;
			while (start < made.length() && Character.isWhitespace(made.charAt(start))) {
				start++;
			}
			int stop = start;
			while (stop < made.length() && cyrillic(made.charAt(stop))) {
				stop++;
			}
			String word = made.substring(start, stop).toLowerCase(java.util.Locale.ROOT);
			if (start == from || word.isEmpty() || OWN_PHRASE.contains(word) || out[start] >= 0
					|| own[start] != body) {
				return;
			}
			// «Доп. шанс»: точка сокращения, а не конец предложения
			if (stop + 2 < made.length() && made.charAt(stop) == '.' && made.charAt(stop + 1) == ' '
					&& cyrillic(made.charAt(stop + 2)) && Character.isLowerCase(made.charAt(stop + 2))) {
				stop++;
			}
			from = stop;
			if (!GLUE.contains(word)) {
				Arrays.fill(out, end, stop, head.to() - 1);
				end = stop;
				left--;
			}
		}
	}

	/** «§8(max 20)» → «§8(макс. 20)»: скобка, у сервера одного вида, и у нас целиком такая. */
	private static void brackets(String source, int[] look, Token from, String made, Token to, int[] out) {
		int kind = "([{".indexOf(source.charAt(from.from()));
		if (kind < 0) {
			return;
		}
		char close = ")]}".charAt(kind);
		int theirs = source.indexOf(close, from.to());
		int ours = made.indexOf(close, to.to());
		// вложенная скобка — где чей конец, не знаем
		if (theirs < 0 || ours < 0 || made.lastIndexOf(source.charAt(from.from()), ours) != to.from()
				|| onlyLook(source, look, from.from(), theirs + 1) < 0) {
			return;
		}
		Arrays.fill(out, to.from(), ours + 1, from.from());
	}

	/** Цвет описания: каким набрано больше всего букв перевода. */
	private static int body(String made, int[] own) {
		Map<Integer, Integer> letters = new HashMap<>();
		int best = -1;
		for (int i = 0; i < own.length; i++) {
			if (Character.isLetter(made.charAt(i))
					&& letters.merge(own[i], 1, Integer::sum) > letters.getOrDefault(best, 0)) {
				best = own[i];
			}
		}
		return best;
	}

	/** Знак вплотную к месту («Auto-Smelt», «Wow!», «~5») — тот же, что стоял там у сервера. */
	private static void stuck(String source, Token from, String made, Token to, int[] out) {
		for (int i = to.to(), k = from.to(); i < made.length() && k < source.length()
				&& made.charAt(i) == source.charAt(k) && SENTENCE.indexOf(made.charAt(i)) >= 0; i++, k++) {
			out[i] = k;
		}
		for (int i = to.from() - 1, k = from.from() - 1; i >= 0 && k >= 0
				&& made.charAt(i) == source.charAt(k) && SENTENCE.indexOf(made.charAt(i)) >= 0; i--, k--) {
			out[i] = k;
		}
	}

	/** Отрезок оригинала нарисован одним видом — перевод обязан быть таким же. -1, если нет. */
	private static int onlyLook(String source, int[] look, int from, int to) {
		int first = -1;
		for (int i = from; i < to; i++) {
			if (Character.isWhitespace(source.charAt(i))) {
				continue;
			}
			if (first < 0) {
				first = i;
			} else if (look[i] != look[first]) {
				return -1;
			}
		}
		return first;
	}

	private static void pair(String source, String made, int[] look, int[] own, List<Token> theirs,
			List<Token> ours, int[] paired, boolean[] used, boolean bare) {
		Map<String, List<Integer>> from = new HashMap<>();
		for (int k = 0; k < theirs.size(); k++) {
			Token token = theirs.get(k);
			if (!used[k] && (!bare || token.kind() == 'n')) {
				from.computeIfAbsent(name(source, token, bare), key -> new ArrayList<>(2)).add(k);
			}
		}
		Map<String, List<Integer>> to = new LinkedHashMap<>();
		for (int k = 0; k < ours.size(); k++) {
			Token token = ours.get(k);
			if (paired[k] < 0 && (!bare || token.kind() == 'n')) {
				to.computeIfAbsent(name(made, token, bare), key -> new ArrayList<>(2)).add(k);
			}
		}
		for (Map.Entry<String, List<Integer>> entry : to.entrySet()) {
			List<Integer> mine = entry.getValue();
			List<Integer> known = from.get(entry.getKey());
			if (known == null) {
				continue;
			}
			boolean equal = known.size() == mine.size();
			// Числа, которых у нас БОЛЬШЕ, мы дописали сами («в 2 раза») — какое чьё, неизвестно.
			boolean ownDigits = entry.getKey().charAt(0) == 'n' && mine.size() > known.size();
			boolean same = sameLook(theirs, known, look);
			if (ownDigits || !same && !equal) {
				continue;
			}
			// перевод переставил места и уже раскрасил их теми же цветами — порядок знает он
			List<Integer> looks = looks(source, theirs, known, look);
			boolean moved = !same && sorted(looks).equals(sorted(looks(made, ours, mine, own)));
			for (int k = 0; k < mine.size(); k++) {
				int at = !equal ? 0 : moved ? looks.indexOf(own[digitsAt(made, ours.get(mine.get(k)))]) : k;
				paired[mine.get(k)] = known.get(at);
				used[known.get(at)] = true;
				if (moved) {
					looks.set(at, -1);
				}
			}
		}
	}

	private static String name(String text, Token token, boolean bare) {
		int from = bare ? digitsAt(text, token) : token.from();
		int to = bare && text.charAt(token.to() - 1) == '%' ? token.to() - 1 : token.to();
		return token.kind() + text.substring(from, to);
	}

	/** Где в числе начинаются цифры: перед ними бывает знак. */
	private static int digitsAt(String text, Token token) {
		return token.kind() == 'n' && !digit(text.charAt(token.from())) ? token.from() + 1 : token.from();
	}

	private static List<Integer> looks(String text, List<Token> tokens, List<Integer> group, int[] look) {
		List<Integer> out = new ArrayList<>(group.size());
		for (int k : group) {
			out.add(look[digitsAt(text, tokens.get(k))]);
		}
		return out;
	}

	private static List<Integer> sorted(List<Integer> looks) {
		List<Integer> out = new ArrayList<>(looks);
		out.sort(null);
		return out;
	}

	private static boolean sameLook(List<Token> tokens, List<Integer> group, int[] look) {
		Token first = tokens.get(group.get(0));
		for (int k : group) {
			Token next = tokens.get(k);
			for (int i = 0; i < Math.min(first.to() - first.from(), next.to() - next.from()); i++) {
				if (look[next.from() + i] != look[first.from() + i]) {
					return false;
				}
			}
		}
		return true;
	}

	/** «7h» → «7 ч»: сокращение красится вместе с числом. */
	private static void unit(String source, int from, String made, int to, int[] out) {
		if (from >= source.length() || from + 1 < source.length() && latin(source.charAt(from + 1))) {
			return;
		}
		List<String> known = UNITS.get(source.charAt(from));
		if (known == null) {
			return;
		}
		int start = to < made.length() && (made.charAt(to) == ' ' || made.charAt(to) == '\u00A0') ? to + 1 : to;
		int end = start;
		while (end < made.length() && cyrillic(made.charAt(end))) {
			end++;
		}
		if (known.contains(made.substring(start, end))) {
			Arrays.fill(out, to, end, from);     // вместе с пробелом: «7 ч» — одно место
		}
	}

	/**
	 * Перечень зачарований через запятую: имя переводится, а порядок — нет, поэтому k-й пункт
	 * отвечает k-му. Русское имя («Шипы III») иначе осталось бы без своего цвета.
	 */
	private static void enchantList(String source, String made, int[] look, int[] out) {
		String[] theirs = source.split(",", -1);
		String[] ours = made.split(",", -1);
		if (theirs.length < 2 || theirs.length != ours.length) {
			return;
		}
		for (String part : theirs) {
			if (!ENCHANT.matcher(part.replace('\n', ' ')).matches()) {
				return;
			}
		}
		int from = 0;
		int to = 0;
		for (int k = 0; k < theirs.length; k++) {
			int first = onlyLook(source, look, from, from + theirs[k].length());
			if (first >= 0) {
				Arrays.fill(out, to, to + ours[k].length(), first);
			}
			from += theirs[k].length() + 1;
			to += ours[k].length() + 1;
		}
	}

	private static List<Token> tokens(String text) {
		List<Token> out = new ArrayList<>();
		int i = 0;
		while (i < text.length()) {
			char c = text.charAt(i);
			if (digit(c) || sign(c) && i + 1 < text.length() && digit(text.charAt(i + 1))
					&& (i == 0 || !Character.isLetterOrDigit(text.charAt(i - 1)))) {
				int to = i + 1;
				while (to < text.length() && (digit(text.charAt(to))
						|| (text.charAt(to) == ',' || text.charAt(to) == '.')
								&& to + 1 < text.length() && digit(text.charAt(to + 1)))) {
					to++;
				}
				if (to < text.length() && text.charAt(to) == '%') {
					to++;
				}
				out.add(new Token(i, to, 'n'));
				i = to;
			} else if (latin(c)) {
				int to = i + 1;
				while (to < text.length() && (latin(text.charAt(to))
						|| (text.charAt(to) == '\'' || text.charAt(to) == '’')
								&& to + 1 < text.length() && latin(text.charAt(to + 1)))) {
					to++;
				}
				out.add(new Token(i, to, 'w'));
				i = to;
			} else if (Character.isWhitespace(c) || cyrillic(c)
					|| SENTENCE.indexOf(c) >= 0 && !bullet(text, i)) {
				i++;
			} else {
				int to = i + Character.charCount(text.codePointAt(i));
				out.add(new Token(i, to, 'i'));
				i = to;
			}
		}
		return out;
	}

	/** Дефис-пункт «- Bazaar (I-V)»: стоит первым в строке, за ним пробел. */
	private static boolean bullet(String text, int at) {
		if (text.charAt(at) != '-' || at + 1 >= text.length() || text.charAt(at + 1) != ' ') {
			return false;
		}
		int before = at - 1;
		while (before >= 0 && text.charAt(before) == ' ') {
			before--;
		}
		return before < 0 || text.charAt(before) == '\n';
	}

	private static boolean digit(char c) {
		return c >= '0' && c <= '9';
	}

	private static boolean sign(char c) {
		return c == '+' || c == '-' || c == '−';
	}

	/** Буква слова. Дальше U+024F латиница Hypixel — уже значки («ʬ»). */
	private static boolean latin(char c) {
		return c < '\u0250' && Character.isLetter(c);
	}

	private static boolean cyrillic(char c) {
		return c >= '\u0400' && c <= '\u052F';
	}
}
