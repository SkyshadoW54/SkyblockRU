package ru.skyblockru.core;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Абзац-ШАБЛОН с дыркой имени: одна запись словаря на всю СЕМЬЮ абзацев.
 *
 * <p>⚠️ Зачем (13.12). Абзац искался только целиком или с обобщёнными
 * числами. А у тысяч абзацев внутри стоит ИМЯ — предмета, кролика, моба,
 * игрока: «Upgrades the item to a Wise Shadow Goggles ✪! This grants an
 * additional 2% stat bonus.» Каждое имя давало новый ключ, и одна фраза
 * требовала сотни переводов. Замер по корпусу: 27 729 непереведённых абзацев
 * в 2 633 таких семьях, и 6 229 из них закрываются шаблонами из УЖЕ готовых
 * переводов. Правилом regex это не закрыть: к склеенному абзацу движок
 * правила не применяет (notes/translation-workflow.md, 12.12).
 *
 * <p>Дырки в ключе:
 * <ul>
 *   <li>{@code {n}} — число, как у обычного шаблона абзаца;</li>
 *   <li>{@code {s}} — ник игрока (с рангом), как у построчных правил;</li>
 *   <li>{@code {x}} — имя: предмета, кролика, моба — любой непустой кусок.</li>
 * </ul>
 * Имя подставляется в перевод КАК ЕСТЬ: в обычном режиме имена не переводим.
 *
 * <p>⚠️ Старые jar такие ключи не понимают и просто никогда не находят:
 * настоящий абзац не содержит «{x}». Поэтому словарь с шаблонами можно
 * раздавать облаком и людям со старым jar — вреда нет, пользы тоже.
 *
 * <p>Класс без Minecraft: его гоняет сторож настоящей Java на корпусе
 * ({@code tools/check_paragraph_templates.py}).
 */
public final class ParagraphTemplates {

	/** Ник игрока с необязательным рангом — тот же, что {@code Translator.NAME_GROUP}. */
	static final String NAME = "((?:\\[[A-Za-z+]{2,10}\\]\\s*)?[A-Za-z0-9_]{3,16})";

	/** Число — тот же вид, что {@code Translator.NUMBER}: 1, 12.5, 1,250. */
	static final String NUMBER = "(\\d+(?:[.,]\\d+)*)";

	/** Имя — любой непустой кусок, как можно короче: дальше стоит текст шаблона. */
	static final String ANY = "(.+?)";

	private static final Pattern HOLE = Pattern.compile("\\{[nsx]}");

	/**
	 * Самый короткий допустимый кусок текста шаблона.
	 *
	 * <p>⚠️ Шаблон «{x}.» совпал бы с любым абзацем на точку. Ключ обязан нести
	 * собственный текст, иначе это не перевод фразы, а подмена чего угодно.
	 */
	static final int MIN_LITERAL = 8;

	private static final char SEP = (char) 1;

	private static final int CACHE_LIMIT = 20_000;

	private ParagraphTemplates() {
	}

	/** Ключ с дыркой имени — шаблон, а не точная запись. */
	public static boolean isTemplate(String key) {
		return key.contains("{x}") || key.contains("{s}");
	}

	/**
	 * Готовый шаблон.
	 *
	 * @param kinds   вид каждой дырки ключа по порядку: n, s или x
	 * @param anchor  текст ключа до первой дырки (пусто, если ключ с неё начинается)
	 * @param longest самый длинный кусок текста ключа — дешёвый отказ до регулярки
	 * @param weight  сколько в ключе своего текста: чем больше, тем шаблон точнее
	 */
	public record Template(String key, Pattern pattern, String kinds, String value,
	                       Set<String> only, String anchor, String longest, int weight) {

		boolean allows(String origin) {
			return only == null || (origin != null && only.contains(origin));
		}
	}

	/**
	 * Собирает шаблон или возвращает {@code null}, если запись кривая.
	 *
	 * <p>Кривая — значит в переводе другое число дырок каждого вида или в ключе
	 * слишком мало своего текста. Тогда лучше промолчать: лишняя дырка получила
	 * бы пустоту, недостающая потеряла бы имя.
	 */
	public static Template compile(String key, String value, Set<String> only) {
		if (key == null || value == null || !isTemplate(key)) {
			return null;
		}
		StringBuilder pattern = new StringBuilder("^");
		StringBuilder kinds = new StringBuilder();
		Matcher hole = HOLE.matcher(key);
		int last = 0;
		String anchor = "";
		String longest = "";
		int weight = 0;
		while (hole.find()) {
			String literal = key.substring(last, hole.start());
			if (last == 0) {
				anchor = literal;
			}
			if (literal.length() > longest.length()) {
				longest = literal;
			}
			weight += literal.length();
			pattern.append(Pattern.quote(literal));
			char kind = hole.group().charAt(1);
			pattern.append(kind == 'n' ? NUMBER : kind == 's' ? NAME : ANY);
			kinds.append(kind);
			last = hole.end();
		}
		String tail = key.substring(last);
		if (tail.length() > longest.length()) {
			longest = tail;
		}
		weight += tail.length();
		pattern.append(Pattern.quote(tail)).append('$');

		if (longest.trim().length() < MIN_LITERAL) {
			return null;
		}
		if (count(kinds, 'n') != countHoles(value, "{n}")
				|| count(kinds, 's') + count(kinds, 'x')
				!= countHoles(value, "{s}") + countHoles(value, "{x}")) {
			return null;
		}
		try {
			return new Template(key, Pattern.compile(pattern.toString()), kinds.toString(),
					value, only, anchor, longest, weight);
		} catch (java.util.regex.PatternSyntaxException exception) {
			return null;
		}
	}

	/**
	 * Примеряет шаблон к абзацу. {@code null} — не подошёл.
	 *
	 * <p>Числа и имена раскладываются в перевод КАЖДЫЙ ВИД ПО СВОЕМУ ПОРЯДКУ:
	 * первое число — в первую {n}, первое имя — в первую {x}/{s}. Так же
	 * {@code Translator.fillNumbers} раскладывает числа обычного шаблона.
	 */
	public static String apply(Template template, String source) {
		if (!source.startsWith(template.anchor())) {
			return null;
		}
		if (!source.contains(template.longest())) {
			return null;
		}
		Matcher matcher = template.pattern().matcher(source);
		if (!matcher.matches()) {
			return null;
		}
		List<String> numbers = new ArrayList<>();
		List<String> names = new ArrayList<>();
		String kinds = template.kinds();
		for (int i = 0; i < kinds.length(); i++) {
			(kinds.charAt(i) == 'n' ? numbers : names).add(matcher.group(i + 1));
		}
		Matcher holes = HOLE.matcher(template.value());
		StringBuilder out = new StringBuilder();
		int number = 0;
		int name = 0;
		while (holes.find()) {
			String put = holes.group().charAt(1) == 'n'
					? numbers.get(number++)
					: names.get(name++);
			holes.appendReplacement(out, Matcher.quoteReplacement(put));
		}
		holes.appendTail(out);
		return out.toString();
	}

	private static int count(CharSequence text, char kind) {
		int found = 0;
		for (int i = 0; i < text.length(); i++) {
			if (text.charAt(i) == kind) {
				found++;
			}
		}
		return found;
	}

	private static int countHoles(String text, String hole) {
		int found = 0;
		for (int at = text.indexOf(hole); at >= 0; at = text.indexOf(hole, at + hole.length())) {
			found++;
		}
		return found;
	}

	/** Первое слово строки — по нему ищется корзина шаблонов. */
	static String firstWord(String text) {
		int space = text.indexOf(' ');
		return space < 0 ? text : text.substring(0, space);
	}

	/**
	 * Набор шаблонов одного reload: собирается, запечатывается, публикуется.
	 *
	 * <p>⚠️ Перебирать все шаблоны на каждый абзац нельзя: подсказка
	 * перерисовывается каждый кадр. Поэтому корзины по первому слову (шаблон
	 * с текстом в начале обязан начинаться так же, как абзац) и кэш ответов,
	 * в том числе промахов. Кэш живёт ровно один reload: новый набор — новый кэш.
	 */
	public static final class Index {

		private final Map<String, Template> byKey = new LinkedHashMap<>();

		private Map<String, List<Template>> buckets = Map.of();

		private List<Template> loose = List.of();

		private final Map<String, String> cache = new ConcurrentHashMap<>();

		/** Запись с тем же ключом из словаря позже заменяет прежнюю — как у точных абзацев. */
		public void add(Template template) {
			byKey.put(template.key(), template);
		}

		public int size() {
			return byKey.size();
		}

		/**
		 * Раскладывает по корзинам. Внутри корзины — от точного к общему:
		 * шаблон с бо́льшим своим текстом идёт первым, иначе общий «{x} ✪!…»
		 * перехватил бы абзац, для которого есть более узкий шаблон.
		 */
		public Index seal() {
			Map<String, List<Template>> grouped = new HashMap<>();
			List<Template> rest = new ArrayList<>();
			Comparator<Template> specific = Comparator.comparingInt(Template::weight).reversed();
			for (Template template : byKey.values()) {
				String anchor = template.anchor();
				if (anchor.indexOf(' ') > 0) {
					grouped.computeIfAbsent(firstWord(anchor), word -> new ArrayList<>()).add(template);
				} else {
					rest.add(template);
				}
			}
			grouped.values().forEach(list -> list.sort(specific));
			rest.sort(specific);
			buckets = grouped;
			loose = rest;
			return this;
		}

		/** Перевод абзаца по шаблону или {@code null}. */
		public String lookup(String source, String origin) {
			if (byKey.isEmpty() || source == null || source.isEmpty()) {
				return null;
			}
			String cacheKey = origin + SEP + source;
			String cached = cache.get(cacheKey);
			if (cached != null) {
				return cached.isEmpty() ? null : cached;
			}
			String found = find(source, origin);
			if (cache.size() >= CACHE_LIMIT) {
				cache.clear();
			}
			cache.put(cacheKey, found == null ? "" : found);
			return found;
		}

		private String find(String source, String origin) {
			List<Template> bucket = buckets.get(firstWord(source));
			Template best = null;
			String bestText = null;
			// Корзина и «свободные» шаблоны (с дыркой в начале) — кто точнее,
			// тот и прав; при равенстве побеждает корзина.
			for (List<Template> list : bucket == null ? List.of(loose) : List.of(bucket, loose)) {
				for (Template template : list) {
					if (best != null && template.weight() <= best.weight()) {
						break;
					}
					if (!template.allows(origin)) {
						continue;
					}
					String text = apply(template, source);
					if (text != null) {
						best = template;
						bestText = text;
						break;
					}
				}
			}
			return bestText;
		}
	}
}
