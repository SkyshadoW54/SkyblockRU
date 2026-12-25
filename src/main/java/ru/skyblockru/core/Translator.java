package ru.skyblockru.core;



import com.google.gson.Gson;

import com.google.gson.JsonObject;

import ru.skyblockru.SkyblockRuClient;

import ru.skyblockru.config.RuConfig;



import java.io.IOException;

import java.io.InputStream;

import java.io.InputStreamReader;

import java.nio.charset.StandardCharsets;

import java.nio.file.Files;

import java.nio.file.Path;

import java.util.ArrayList;

import java.util.Comparator;

import java.util.HashMap;

import java.util.HashSet;

import java.util.List;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import java.util.Set;

import java.util.regex.Matcher;

import java.util.regex.Pattern;

import java.util.stream.Stream;



/**

 * Словарь: держит все пакеты перевода и отвечает на вопрос

 * «как по-русски будет вот эта строка».

 *

 * <p>Порядок поиска:

 * <ol>

 *   <li>точное совпадение;</li>

 *   <li>шаблон с числами: «+5 Strength» ищется как «+{n} Strength»,

 *       числа потом подставляются обратно — один перевод закрывает все значения;</li>

 *   <li>регулярные выражения;</li>

 *   <li>глоссарий — замена знакомых терминов внутри незнакомой строки

 *       (переводит хотя бы частично).</li>

 * </ol>

 */

public final class Translator {



	/** Что именно сработало — нужно диагностике, чтобы было видно, чем живёт перевод. */

	public record Match(String text, String kind) {

	}



	/**

	 * Формы перековок: «Fortunate» → четыре рода. Заполняется из секции

	 * {@code reforges} включённых словарей; читает её {@link #reforgeForms}.

	 */

	private static volatile Map<String, String[]> REFORGES = new HashMap<>();



	/** Исключения рода для сборки названий: слово → m|f|n|p. */

	private static volatile Map<String, String> GENDERS = new HashMap<>();



	private static final Gson GSON = new Gson();



	/** Числа, включая дробные и с разделителями: 1, 12.5, 1,250 */

	private static final Pattern NUMBER = Pattern.compile("\\d+(?:[.,]\\d+)*");

	private static final Pattern PLACEHOLDER = Pattern.compile("\\{n}");



	/** Признак файла, сохранённого с двойным экранированием: в ключе лежит текст \\uXXXX. */

	private static final Pattern ESCAPED_LITERAL = Pattern.compile("\\\\u[0-9a-fA-F]{4}");



	/** Встроенные пакеты внутри jar — их список лежит в packs/index.json */

	private static final String BUILTIN_DIR = "/assets/skyblockru/packs/";



	/**

	 * Перевод вместе с областью применения.

	 *

	 * @param only где правило разрешено (item_lore, chat...); null — везде.

	 *             Нужно, чтобы ванильные названия работали в описаниях,

	 *             но не трогали заголовки предметов: по русскому названию

	 *             вещь не найти на аукционе.

	 */

	private record Entry(String value, Set<String> only) {

		boolean allows(String origin) {

			return only == null || (origin != null && only.contains(origin));

		}

	}



	/** Кто и как уже перевёл этот ключ — для жалобы на расхождение словарей. */

	private record Seen(String packId, String value) {

	}



	private record ScopedRule(Pattern pattern, String replacement, Set<String> only,

	                         boolean translateGroups, String anchor, String required) {

		boolean allows(String origin) {

			return only == null || (origin != null && only.contains(origin));

		}



		/**

		 * Дешёвый отказ ДО запуска регулярки.

		 *

		 * <p>Правило вида {@code ^Requires (.+)} не может совпасть со строкой,

		 * которая с «Requires » не начинается, — значит и Matcher создавать

		 * незачем. Проверка идёт по построению, поведение не меняется.

		 */

		boolean maybe(String source) {

			if (anchor != null && !source.startsWith(anchor)) {

				return false;

			}

			// ⚠️ ВТОРОЙ ОТСЕВ — по обязательной подстроке. Якоря нет у правил
			// вида «^(.+) ➜ (.+)$», а такие в словарях самые длинные и самые
			// многочисленные. Зато у них есть кусок, который обязан быть
			// в строке дословно, — по нему и отказываем, не создавая Matcher.
			return required == null || source.contains(required);}

	}



	/**

	 * Литеральное начало шаблона, если оно есть, иначе {@code null}.

	 *

	 * <p>⚠️ Замер 03.08 на 2368 живых правилах и 8000 строк из дампа: якорь

	 * есть у 60% правил, и отсев по нему ускоряет поиск РОВНО ВДВОЕ —

	 * 105 -> 53 мкс на строку. Дороже всего обход меню, где мод читает восемь

	 * предметов разом: 16.8 -> 8.5 мс, то есть из «пропущенный кадр» в «половина».

	 *

	 * <p>Разбор нарочно трусливый: набрав любой символ, имеющий в регулярках

	 * особый смысл, останавливаемся. Лучше пропустить правило в отсев

	 * (оно просто проверится как раньше), чем отбросить строку, которая

	 * на самом деле подходит.

	 */

	/**

	 * Кусок, который ОБЯЗАН встретиться в строке дословно, иначе {@code null}.

	 *

	 * <p>⚠️ ЗАЧЕМ ВТОРОЙ ОТСЕВ, когда есть якорь. Якорь берёт литерал
	 * с НАЧАЛА шаблона, а у правил вида {@code ^(.+) ➜ (Chapter …)} начало —
	 * это группа, и якоря нет вовсе. Такие правила проверялись полностью,
	 * хотя их можно отбросить одним {@code contains}.

	 *

	 * <p>⚠️ РАЗБОР ТРУСЛИВЫЙ, как у якоря: встретили что-то со особым
	 * смыслом — кусок закончен. Лучше не отсеять правило (проверится
	 * как раньше), чем отбросить строку, которая ему подходит.

	 *

	 * <p>⚠️ СИМВОЛ ПЕРЕД КВАНТИФИКАТОРОМ в кусок не берём — записанная
	 * грабля якоря: у {@code Starts? } литерал «Starts» необязателен.

	 */

	private static String requiredOf(String pattern) {

		String best = null;

		StringBuilder cur = new StringBuilder();

		int depth = 0;

		for (int i = 0; i < pattern.length(); i++) {

			char c = pattern.charAt(i);

			char next = i + 1 < pattern.length() ? pattern.charAt(i + 1) : 0;

			if (c == '\\') {

				// экранированный символ: буква после косой — это класс (\d, \w),
				// а знак — обычный символ
				if (next != 0 && !Character.isLetterOrDigit(next)
						&& next != '?' && next != '*') {

					char after = i + 2 < pattern.length() ? pattern.charAt(i + 2) : 0;

					if (after == '?' || after == '*' || after == '{') {

						best = longer(best, cur);

					} else {

						cur.append(next);

					}

				} else {

					best = longer(best, cur);

				}

				i++;

				continue;

			}

			if (c == '[') {

				best = longer(best, cur);

				while (i < pattern.length() && pattern.charAt(i) != ']') {

					i++;

				}

				continue;

			}

			if (c == '(') {

				best = longer(best, cur);

				depth++;

				continue;

			}

			if (c == ')') {

				depth = Math.max(0, depth - 1);

				best = longer(best, cur);

				continue;

			}

			if (c == '?' || c == '*' || c == '{' || c == '+') {

				// сам предыдущий символ становится необязательным
				if (cur.length() > 0) {

					cur.setLength(cur.length() - 1);

				}

				best = longer(best, cur);

				if (c == '{') {

					while (i < pattern.length() && pattern.charAt(i) != '}') {

						i++;

					}

				}

				continue;

			}

			if (c == '^' || c == '$' || c == '|' || c == '.') {

				best = longer(best, cur);

				continue;

			}

			if (depth == 0) {

				cur.append(c);

			}

		}

		best = longer(best, cur);

		// ⚠️ Короткий кусок отсеивает мало, а стоит столько же — берём от трёх
		// знаков. И только непробельный: пробел есть почти в каждой строке.
		if (best == null || best.trim().length() < 3) {

			return null;

		}

		return best;

	}



	private static String longer(String best, StringBuilder cur) {

		String candidate = cur.toString();

		cur.setLength(0);

		if (best == null || candidate.length() > best.length()) {

			return candidate;

		}

		return best;

	}



	private static String anchorOf(String pattern) {

		if (!pattern.startsWith("^")) {

			return null;

		}

		StringBuilder literal = new StringBuilder();

		for (int i = 1; i < pattern.length(); i++) {

			char symbol = pattern.charAt(i);

			if ("\\[](){}.*+?|$^".indexOf(symbol) >= 0) {

				break;

			}

			// ⚠️ СИМВОЛ ПЕРЕД КВАНТИФИКАТОРОМ НЕОБЯЗАТЕЛЕН, и в якорь его

			// брать нельзя: у "^Starts? in:" якорь выходил "Starts", и строка

			// "Start in: 2d 3h" отсеивалась ДО проверки — правило молча

			// не срабатывало. Замер 23.08: задето 5 правил, 4 из них живые

			// (таймеры событий).

			char next = i + 1 < pattern.length() ? pattern.charAt(i + 1) : 0;

			if (next == '?' || next == '*' || next == '{') {

				break;

			}

			literal.append(symbol);

		}

		// Короткий якорь почти ничего не отсекает, а проверку стоит.

		return literal.length() >= 3 ? literal.toString() : null;

	}



	// ⚠️ Все наборы ниже — volatile-ссылки, а не final-карты, которые чистят
	// на месте. `reload` собирает свежий набор в стороне (`Build`) и подменяет
	// ссылки одним махом; старые карты после этого никто не меняет, поэтому
	// читатель из другого потока (телеметрия) дочитывает свою ссылку без
	// ConcurrentModificationException. См. `publish` в reload.
	private static volatile List<TranslationPack> PACKS = new ArrayList<>();

	private static volatile Map<String, Entry> EXACT = new HashMap<>();

	private static volatile Map<String, Entry> TEMPLATES = new HashMap<>();

	private static volatile Map<String, Entry> GLOSSARY = new HashMap<>();



	/**

	 * Абзацы: вся фраза целиком -> перевод целиком.

	 *

	 * <p>Отдельно от {@link #EXACT}, потому что ищутся они по другому поводу

	 * (склеенный абзац, а не одна строка) и не должны мешать построчному

	 * переводу, если абзац не подошёл.

	 */

	private static volatile Map<String, Entry> PARAGRAPHS = new HashMap<>();

	/**
	 * Первые два слова каждого ключа абзаца — дешёвый отказ для поиска ЧАСТЕЙ куска.
	 *
	 * <p>Части ищет {@link Paragraphs}: у слипшегося куска ({@link Seams}) начал и концов
	 * много, и склеивать строку ради каждой пары незачем — почти ни одна строка таблицы
	 * характеристик абзац не начинает.
	 */
	private static volatile Set<String> PARAGRAPH_STARTS = Set.of();

	/**
	 * Абзацы-шаблоны с дыркой имени ({x}, {s}): одна запись на семью абзацев.
	 * Ищутся ПОСЛЕДНИМИ — после точного абзаца и шаблона по числам (13.12).
	 */
	private static volatile ParagraphTemplates.Index PARAGRAPH_TEMPLATES =
			new ParagraphTemplates.Index().seal();

	private static volatile List<ScopedRule> REGEX = new ArrayList<>();



	/**
	 * Правила {@link #REGEX}, разложенные для быстрого перебора, и память о его ответах.
	 *
	 * <p><b>Зачем (24.12).</b> Подсказку под курсором игра строит заново каждый кадр.
	 * Профиль живого клиента: 74 % её цены — перебор правил. Их 6 500, а подходит строке
	 * одно; 28 % уходило на вопрос «разрешено ли правило источнику», 17 % — на сравнение
	 * начала и обязательного куска. Память ответов при этом не работала там, где нужнее
	 * всего: у строки БЕЗ ЧИСЕЛ ключа не было, и её перебирали каждый кадр.
	 *
	 * <p>Что сделано: номера правил, разрешённых источнику, считаются один раз; у каждого
	 * правила есть ОТПЕЧАТОК обязательных кусков, и чужая строка отсеивается сравнением
	 * двух чисел. Без отпечатка остаются 45 правил.
	 *
	 * <p>⚠️ ПОРЯДОК ПЕРЕБОРА ПРЕЖНИЙ: побеждает первое совпадение, и переставить правила
	 * значило бы молча сменить перевод. Отпечаток умеет только ОТКАЗАТЬ, и отказ верен
	 * по построению: есть в строке кусок — есть и все его пары букв. Сторож —
	 * {@code check_prefilter.py}.
	 *
	 * <p>⚠️ Память живёт ВНУТРИ набора: поток телеметрии, начавший перебор по старым
	 * правилам, положит ответ в старую память, а не в новую.
	 */
	private static final class Rules {
		final ScopedRule[] all;
		/** По два числа на правило: пары букв его начала и обязательного куска. */
		final long[] prints;
		/** Источник → номера разрешённых ему правил, по порядку. */
		final Map<String, int[]> bySource = new ConcurrentHashMap<>();
		/**
		 * Что дал перебор для строки такого вида. Пустая строка значит «правил нет» —
		 * тоже полезный ответ: он избавляет от перебора так же, как найденный перевод.
		 */
		final Map<String, String> answers = new ConcurrentHashMap<>();

		Rules(List<ScopedRule> rules) {
			all = rules.toArray(new ScopedRule[0]);
			prints = new long[all.length * 2];
			for (int i = 0; i < all.length; i++) {
				for (String piece : new String[] {all[i].anchor(), all[i].required()}) {
					if (piece != null) {
						prints[i * 2] |= pairs(piece, 26);
						prints[i * 2 + 1] |= pairs(piece, 20);
					}
				}
			}
		}

		int[] allowed(String origin) {
			return bySource.computeIfAbsent(origin == null ? "" : origin, key ->
					java.util.stream.IntStream.range(0, all.length)
							.filter(i -> all[i].allows(origin)).toArray());
		}

		/** По биту на каждую пару соседних букв; {@code shift} выбирает, каких шесть бит взять. */
		static long pairs(String text, int shift) {
			long bits = 0;
			for (int i = 1; i < text.length(); i++) {
				bits |= 1L << ((text.charAt(i - 1) * 31 + text.charAt(i)) * 0x9E3779B9 >>> shift & 63);
			}
			return bits;
		}

		/** Отказ по отпечатку: в строке нет пары букв, без которой правило не подойдёт. */
		boolean refuses(int rule, long low, long high) {
			return (prints[rule * 2] & ~low) != 0 || (prints[rule * 2 + 1] & ~high) != 0;
		}

		void remember(String key, String answer) {
			// ⚠️ Переполнилась — начинаем заново. Раньше просто переставали запоминать,
			// и за долгую игру (ники в табе, проход телеметрии по всему дампу) память
			// забивалась чужим: каждая новая строка перебиралась заново каждый кадр.
			if (answers.size() >= RULE_CACHE_LIMIT) {
				answers.clear();
			}
			answers.put(key, answer);
		}
	}

	private static volatile Rules RULES = new Rules(List.of());

	private static final int RULE_CACHE_LIMIT = 20_000;

	/** Разделитель источника и строки в ключе кэша: в тексте не встречается. */
	private static final char SEP = (char) 1;



	/**

	 * Переводы, привязанные к предмету: имя предмета -> (строка -> перевод).

	 * Проверяются ПЕРЕД общим словарём и побеждают его.

	 */

	private static volatile Map<String, Map<String, String>> BY_ITEM = new HashMap<>();



	/** Глоссарий, отсортированный от длинных терминов к коротким. */
	private static volatile Terms glossarySorted = new Terms(List.of());

	/**
	 * Термины глоссария для быстрого обхода — тот же приём, что у {@link Rules}, и по той
	 * же причине: терминов 2 800, а в строке их ноль или один. Порядок обхода прежний.
	 */
	private static final class Terms {
		final List<Map.Entry<String, Entry>> all;
		final long[] prints;
		final Map<String, int[]> bySource = new ConcurrentHashMap<>();

		Terms(List<Map.Entry<String, Entry>> sorted) {
			all = sorted;
			prints = new long[all.size() * 2];
			for (int i = 0; i < all.size(); i++) {
				prints[i * 2] = Rules.pairs(all.get(i).getKey(), 26);
				prints[i * 2 + 1] = Rules.pairs(all.get(i).getKey(), 20);
			}
		}

		int[] allowed(String origin) {
			return bySource.computeIfAbsent(origin == null ? "" : origin, key ->
					java.util.stream.IntStream.range(0, all.size())
							.filter(i -> all.get(i).getValue().allows(origin)).toArray());
		}
	}

	/**
	 * Свежий набор словарей, который собирает {@link #reload}, пока старый
	 * ещё читают. Публикуется целиком, когда собран.
	 */
	private static final class Build {
		final List<TranslationPack> packs = new ArrayList<>();
		final Map<String, Entry> exact = new HashMap<>();
		final Map<String, Entry> templates = new HashMap<>();
		final Map<String, Entry> glossary = new HashMap<>();
		final Map<String, Entry> paragraphs = new HashMap<>();
		final Set<String> paragraphStarts = new HashSet<>();
		final ParagraphTemplates.Index paragraphTemplates = new ParagraphTemplates.Index();
		final List<ScopedRule> regex = new ArrayList<>();
		final Map<String, Map<String, String>> byItem = new HashMap<>();
		final Map<String, String[]> reforges = new HashMap<>();
		final Map<String, String> genders = new HashMap<>();
		final Map<String, String> optional = new java.util.LinkedHashMap<>();
		final Map<String, java.util.Set<String>> groups = new java.util.LinkedHashMap<>();
		final Map<String, OptionalMeta> optionalMeta = new HashMap<>();
	}

	/** Группа и умолчание необязательного словаря — чтобы ответить «включён ли» по id. */
	private record OptionalMeta(String group, boolean defaultEnabled) {
	}



	private static int loadedPacks;



	/** Нашлась ли папка словарей под язык клиента. Показывается в /skyblockru. */

	private static volatile boolean languagePacks;



	/**

	 * Язык, ПОД КОТОРЫЙ собран текущий набор словарей.

	 *

	 * <p>Нужен, чтобы заметить смену языка в настройках игры. Словари мод читает

	 * вручную, а не через менеджер ресурсов, поэтому сами они не перечитываются:

	 * игрок менял язык на русский уже в игре и получал полностью английский

	 * экран, хотя мод был жив и команды отвечали. Причина в логе была названа

	 * прямо («NO DICTIONARIES for language 'en_us'»), но искать её в логе —

	 * не работа игрока.

	 */

	private static volatile String loadedLanguage = "";



	/**

	 * Сменился ли язык клиента с момента загрузки словарей.

	 *

	 * <p>Сравнение строк, дешевле некуда — можно звать хоть каждый тик.

	 * Пустой ответ игнорируем: на раннем старте языкового менеджера ещё нет,

	 * и перезагрузка там только навредит.

	 *

	 * <p>⚠️ Сравниваем язык СЛОВАРЕЙ, а не клиента. С языком клиента вышло бы

	 * вечное «сменился»: у английского клиента он en_us, а словари собраны

	 * под ru_ru — и мод перечитывал бы 28 файлов каждую секунду, молча съедая

	 * кадры. Спрашивать надо ровно то, от чего зависит набор словарей.

	 */

	public static boolean languageChanged() {

		String now = dictionaryLanguage();

		return !now.isBlank() && !now.equals(loadedLanguage);

	}



	/**

	 * Необязательные словари, какие вообще нашлись: id -> описание.

	 *

	 * <p>Нужен, чтобы {@code /skyblockru packs} мог показать игроку, что можно

	 * включить. Без такого списка возможность есть, но о ней никто не узнает —

	 * а невидимая настройка всё равно что отсутствующая.

	 */

	private static volatile Map<String, String> OPTIONAL = new java.util.LinkedHashMap<>();



	/**

	 * Группы необязательных словарей: имя группы -> её словари.

	 *

	 * <p>Нужны, чтобы режим «переведено всё» включался ОДНОЙ командой, а не

	 * перечислением файлов, о которых игрок знать не обязан.

	 */

	private static volatile Map<String, java.util.Set<String>> GROUPS =

			new java.util.LinkedHashMap<>();



	/**

	 * Имя группы «переведено ВСЁ»: названия предметов, имена NPC, локации,

	 * зачарования, характеристики-жаргон.

	 *

	 * <p>Константа здесь, а не в команде: имя группы — договор между словарём

	 * (поле {@code "group"}) и движком, и у договора должно быть одно место.

	 */

	public static final String FULL_GROUP = "full";



	/** Список необязательных словарей: id -> описание. Пустой, пока не загрузились. */

	public static Map<String, String> optionalPacks() {

		return Map.copyOf(OPTIONAL);

	}



	private static volatile Map<String, OptionalMeta> OPTIONAL_META = Map.of();



	/**

	 * Включён ли необязательный словарь — по id, тем же законом, что

	 * {@link #packEnabled}: поштучный выбор, потом группа, потом умолчание.

	 *

	 * <p>⚠️ До 11.11 {@code /skyblockru packs} спрашивал только поштучный

	 * выбор и показывал «выкл» у словарей, включённых группой (режим full).

	 */

	public static boolean optionalEnabled(String id) {

		OptionalMeta meta = OPTIONAL_META.get(id);

		Boolean own = RuConfig.get().packs.get(id);

		if (meta == null) {

			return own != null && own;

		}

		Boolean whole = meta.group().isBlank() ? null : RuConfig.get().groups.get(meta.group());

		return TranslationPack.enabledBy(own, whole, meta.defaultEnabled());

	}



	/** Словари названной группы. Пустой набор — такой группы нет. */

	public static java.util.Set<String> packsOfGroup(String group) {

		return java.util.Set.copyOf(GROUPS.getOrDefault(group, java.util.Set.of()));

	}



	/**

	 * Включена ли группа целиком.

	 *

	 * <p>⚠️ Спрашиваем «все ли включены», а не «хоть один»: игрок мог оставить

	 * поштучный выбор с прежних времён, и тогда честный ответ — «не весь режим».

	 * Пустая группа выключена по построению: включать нечего.

	 */

	public static boolean groupEnabled(String group) {

		java.util.Set<String> ids = packsOfGroup(group);

		if (ids.isEmpty()) {

			return false;

		}

		Boolean whole = RuConfig.get().groups.get(group);

		if (whole != null) {

			return whole;

		}

		// Конфиг со старых времён: про группу там не сказано ничего, зато

		// сказано про каждый словарь. Отвечаем по ним — «включены ли ВСЕ»,

		// а не «хоть один»: поштучный выбор мог остаться с прежних версий.

		for (String id : ids) {

			if (!RuConfig.get().packs.getOrDefault(id, false)) {

				return false;

			}

		}

		return true;

	}



	/**

	 * Включить или выключить группу ЦЕЛИКОМ.

	 *

	 * <p>⚠️ Пишем состояние ГРУППЫ, а поштучные записи её словарей СНИМАЕМ.

	 * Иначе выбор остался бы поимённым, и добавленный завтра словарь снова

	 * оказался бы выключенным у всех, кто режим уже включил, — ровно та беда,

	 * ради которой группы и заведены.

	 */

	public static void setGroup(String group, boolean on) {

		RuConfig config = RuConfig.get();

		config.groups.put(group, on);

		for (String id : packsOfGroup(group)) {

			config.packs.remove(id);

		}

	}



	/**

	 * Перевести старый конфиг на состояние группы.

	 *

	 * <p>У тех, кто включал режим до этой правки, в конфиге лежит поимённый

	 * список — и добавленный позже словарь им не достался бы. Считаем режим

	 * включённым, если словари группы включены и их НЕСКОЛЬКО: один-два

	 * включают поштучно (так делали до появления режима), а три и больше —

	 * это уже «включил целиком».

	 *

	 * @return true, если конфиг изменился и его надо сохранить

	 */

	static boolean migrateGroups() {

		RuConfig config = RuConfig.get();

		boolean changed = false;

		for (Map.Entry<String, java.util.Set<String>> entry : GROUPS.entrySet()) {

			String group = entry.getKey();

			if (config.groups.containsKey(group)) {

				continue;

			}

			int on = 0;

			boolean anyOff = false;

			for (String id : entry.getValue()) {

				Boolean choice = config.packs.get(id);

				if (Boolean.TRUE.equals(choice)) {

					on++;

				} else if (Boolean.FALSE.equals(choice)) {

					anyOff = true;

				}

			}

			if (anyOff || on < 3) {

				continue;

			}

			config.groups.put(group, true);

			for (String id : entry.getValue()) {

				config.packs.remove(id);

			}

			SkyblockRuClient.LOG.info("[SkyblockRU] group \"{}\" was switched on pack "

					+ "by pack - remembering it as a whole", group);

			changed = true;

		}

		return changed;

	}



	/**

	 * Запомнить необязательный словарь: и в список, и в группу.

	 *

	 * <p>⚠️ ОДНО место на оба реестра нарочно. Словари читаются в двух циклах

	 * (встроенные и пользовательские), и две копии этой записи однажды разошлись

	 * бы: группа знала бы не про все свои файлы, а включалась бы «целиком».

	 */

	private static void noteOptional(Build into, TranslationPack pack) {

		into.optional.put(pack.id, pack.about);

		into.optionalMeta.put(pack.id, new OptionalMeta(pack.group, pack.defaultEnabled));

		if (!pack.group.isBlank()) {

			into.groups.computeIfAbsent(pack.group, key -> new java.util.LinkedHashSet<>())

					.add(pack.id);

		}

	}



	/** Включён ли необязательный словарь: сперва выбор игрока, потом умолчание файла. */

	public static boolean packEnabled(TranslationPack pack) {

		// Поштучный выбор сильнее группы: выключил словарь руками — он

		// останется выключенным, сколько ни включай режим целиком.

		Boolean own = RuConfig.get().packs.get(pack.id);

		Boolean whole = pack.group.isBlank() ? null : RuConfig.get().groups.get(pack.group);

		return TranslationPack.enabledBy(own, whole, pack.defaultEnabled);

	}



	private Translator() {

	}



	public static int packCount() {

		return loadedPacks;

	}



	public static int exactCount() {

		return EXACT.size() + TEMPLATES.size();

	}



	public static int templateCount() {

		return TEMPLATES.size();

	}



	public static int regexCount() {

		return REGEX.size();

	}



	public static int glossaryCount() {

		return GLOSSARY.size();

	}



	/** Тексты всех регулярок — диагностика по ним ищет правила, которые ни разу не совпали. */

	public static List<String> allRulePatterns() {

		return REGEX.stream().map(rule -> rule.pattern().pattern()).toList();

	}



	/** Перечитывает словари: встроенные в jar + пользовательские из config/skyblockru/packs. */

	public static synchronized void reload(Path userPacksDir) {

		// ⚠️ Общие карты НЕ чистим на месте: собираем свежий набор в стороне,
		// а подменяем ссылки одним махом в конце (см. ниже «публикуем»).
		Build fresh = new Build();



		List<String> problems = new ArrayList<>();

		// (OPTIONAL, GROUPS, REFORGES, GENDERS тоже собираются в `fresh`)



		String language = dictionaryLanguage();

		// Справка по терминам живёт рядом со словарями и подчиняется тому же

		// языку: нет файла под язык игрока — просто не будет подсказок.

		Wiki.load(language);

		// ⚠️ СЛОВАРЬ ИЗ ОБЛАКА ЗАМЕНЯЕТ ВСТРОЕННЫЙ, а не грузится рядом с ним.

		//

		// Пока он грузился рядом, облако умело только ДОПОЛНЯТЬ: записи exact

		// оно перекрывает по ключу, а вот удалить запись или заменить ПРАВИЛО

		// не могло. Правила перебираются до первого совпадения, и встроенное,

		// добавленное раньше, выигрывало у свежего — правка уезжала в облако

		// и молча не действовала. Замена снимает оба ограничения разом:

		// файл приходит целиком, значит в нём и удаления, и новые правила.

		//

		// ⚠️ Заменяем ТОЛЬКО то, что скачали сами (журнал downloaded-packs.txt).

		// Словарь, положенный игроком руками, встроенный не трогает — его

		// записи по-прежнему лишь перекрывают наши, как было всегда.

		Set<String> fromCloud = UpdateService.downloadedPackFiles();

		for (String name : builtinPackNames(language)) {

			String fileName = name.substring(name.lastIndexOf('/') + 1);

			if (fromCloud.contains(fileName)) {

				SkyblockRuClient.LOG.info(

						"[SkyblockRU] {} taken from cloud, builtin copy skipped", fileName);

				continue;

			}

			try (InputStream stream = Translator.class.getResourceAsStream(BUILTIN_DIR + name)) {

				if (stream == null) {

					problems.add("builtin pack not found: " + name);

					continue;

				}

				JsonObject json = GSON.fromJson(

						new InputStreamReader(stream, StandardCharsets.UTF_8), JsonObject.class);

				TranslationPack pack = TranslationPack.fromJson(name, json, problems);

				// Необязательные словари запоминаем ВСЕГДА, даже выключенные:

				// иначе /skyblockru packs не смог бы предложить их включить.

				if (!pack.defaultEnabled || RuConfig.get().packs.containsKey(pack.id)) {

					noteOptional(fresh, pack);

				}

				if (!packEnabled(pack)) {

					continue;

				}

				fresh.packs.add(pack);

			} catch (IOException | RuntimeException exception) {

				problems.add("builtin pack " + name + ": " + exception);

			}

		}



		// Пользовательские словари. Плоская папка читается всегда — так было

		// с самого начала, и ломать это нельзя. Подпапка с кодом языка —

		// для тех, кто держит рядом несколько языков.

		if (userPacksDir != null) {

			loadUserPacks(userPacksDir, problems, fresh);

			loadUserPacks(userPacksDir.resolve(language), problems, fresh);

		}



		// Меньший priority — важнее: такие пакеты применяем последними, чтобы они перекрыли остальные.

		fresh.packs.sort(Comparator.comparingInt((TranslationPack p) -> p.priority).reversed());



		// откуда пришёл ключ — чтобы в отчёте было видно, какие файлы спорят между собой

		Map<String, Seen> origin = new HashMap<>();

		// ⚠️ Записи с {s} — ТОЧНЫЕ записи по смыслу, и побеждать среди них должен
		// меньший priority, как у EXACT (put: последний пакет затирает). А они
		// уходили в REGEX в порядке пакетов, где побеждает ПЕРВОЕ совпадение,
		// то есть больший priority: 27 ручных строк режима full («[NPC] Киша:
		// Привет, {s}!» из 02-full-names) молча проигрывали 90-from-game и
		// 60-chat-rules (ревизия 11.10, стенд на Java). Повторный ключ ЗАМЕНЯЕТ
		// прежнее правило НА МЕСТЕ: порядок относительно правил пакетов не
		// меняется. ⚠️ Ставить {s}-правила впереди всех нельзя — проверено A/B
		// по дампу: в обычном режиме 66 строк чата ухудшились (цветное
		// «погиб от» из 60-chat-rules проигрывало сырому «был убит:» из
		// 90-from-game). В обычных словарях совпадающих {s}-ключей нет (544
		// ключа, 0 совпадений) — для людей вывод побайтово прежний.
		Map<String, Integer> nickAt = new HashMap<>();



		for (TranslationPack pack : fresh.packs) {

			for (Map.Entry<String, String> entry : pack.exact.entrySet()) {

				String key = entry.getKey();

				String value = entry.getValue();

				checkEntry(pack.id, key, value, origin, problems, pack.identityOk(key));



				if (key.contains("{s}")) {

					// Записи с ником игрока превращаем в регулярку прямо при

					// загрузке. Иначе они мертвы: обобщение по числам ({n})

					// ник не ловит, и 82 собранные строки так и лежали без

					// перевода, сколько их ни переводи.

					ScopedRule rule = templateRule(key, value, pack.only);

					if (rule == null) {

						problems.add(pack.id + ": \"" + key + "\" and \"" + value

								+ "\" have different placeholder counts - cannot build the rule");

					} else {

						Integer at = nickAt.get(key);

						if (at == null) {

							nickAt.put(key, fresh.regex.size());

							fresh.regex.add(rule);

						} else {

							fresh.regex.set(at, rule);

						}

					}

					continue;

				}

				if (key.contains("{n}")) {

					// шаблон написан руками: "+{n} Strength" -> "+{n} Сила"

					fresh.templates.put(key, new Entry(value, pack.only));

					continue;

				}

				fresh.exact.put(key, new Entry(value, pack.only));

				String template = toTemplate(key);

				String templateValue = template == null ? null : toTemplateValue(value);

				// ⚠️ Только если чисел в переводе СТОЛЬКО ЖЕ, сколько в ключе (11.11).

				// Иначе дырки съезжают: «Tier 2» -> «Второй уровень» давал шаблон

				// «Tier {n}» -> «Второй уровень», и «Tier 3» выходил вторым; реплика

				// Barry «The 2nd one is between 20,000 and 40,000» (три числа против

				// двух в переводе) раздала бы числа со сдвигом. Точная запись цела.

				if (template != null && holeCount(template) == holeCount(templateValue)) {

					// строку с конкретным числом обобщаем сами: "+5 Сила" закроет и "+7", и "+120"

					fresh.templates.putIfAbsent(template, new Entry(templateValue, pack.only));

				}

			}

			for (TranslationPack.RegexRule rule : pack.regex) {

				fresh.regex.add(new ScopedRule(rule.pattern(), rule.replacement(), pack.only,

						rule.translateGroups(), anchorOf(rule.pattern().pattern()),

						requiredOf(rule.pattern().pattern())));

			}

			pack.paragraphs.forEach((source, translation) -> {
				// ⚠️ Ключ с дыркой имени — шаблон семьи, а не точная запись:
				// в карте точных абзацев он мёртв (настоящий абзац «{x}» не содержит).
				if (ParagraphTemplates.isTemplate(source)) {
					ParagraphTemplates.Template template =
							ParagraphTemplates.compile(source, translation, pack.only);
					if (template == null) {
						problems.add(pack.id + ": paragraph template \"" + source
								+ "\" - placeholders differ from the translation or too little own text");
					} else {
						fresh.paragraphTemplates.add(template);
					}
					return;
				}
				fresh.paragraphs.put(source, new Entry(translation, pack.only));
				fresh.paragraphStarts.add(firstWords(
						source.startsWith(RowLayout.PREFIX) ? source.substring(RowLayout.PREFIX.length()) : source, ""));
			});

			pack.glossary.forEach((term, translation) ->

					fresh.glossary.put(term, new Entry(translation, pack.only)));

			pack.byItem.forEach((item, lines) ->

					fresh.byItem.computeIfAbsent(item, key -> new HashMap<>()).putAll(lines));

			pack.reforges.forEach(fresh.reforges::put);

			pack.genders.forEach(fresh.genders::put);

		}

		List<Map.Entry<String, Entry>> sorted = fresh.glossary.entrySet().stream()

				.sorted(Comparator.comparingInt((Map.Entry<String, Entry> e) -> e.getKey().length()).reversed())

				.toList();

		// ⚠️ ПУБЛИКУЕМ ОДНИМ МАХОМ; до этой строки читатели видят ПРЕЖНИЙ набор
		// целиком. Раньше reload чистил и заполнял общие карты на месте, а
		// lookup из потока телеметрии (Telemetry → UnknownStrings.forTelemetryBlocks)
		// в это время итерировал REGEX: стенд ревизии 11.10 — 21
		// ConcurrentModificationException на один reload; в игре отправка
		// пропускалась на 30 минут, а переведённые блоки уезжали как
		// «непереведённые». Старые карты после подмены никто не меняет, значит
		// читатель, взявший ссылку до неё, дочитает спокойно. Память ответов
		// живёт внутри набора правил ({@link Rules}) и сменяется вместе с ним.
		PACKS = fresh.packs;

		EXACT = fresh.exact;

		TEMPLATES = fresh.templates;

		GLOSSARY = fresh.glossary;

		PARAGRAPHS = fresh.paragraphs;
		PARAGRAPH_STARTS = fresh.paragraphStarts;

		PARAGRAPH_TEMPLATES = fresh.paragraphTemplates.seal();

		REGEX = fresh.regex;
		RULES = new Rules(fresh.regex);
		BY_ITEM = fresh.byItem;

		REFORGES = fresh.reforges;

		GENDERS = fresh.genders;

		OPTIONAL = fresh.optional;

		OPTIONAL_META = fresh.optionalMeta;

		GROUPS = fresh.groups;

		glossarySorted = new Terms(sorted);



		loadedPacks = PACKS.size();

		// ⚠️ Запоминаем, ПОД КАКОЙ ЯЗЫК собран этот набор словарей. По нему

		// клиент замечает, что игрок сменил язык в настройках, и перечитывает

		// сам — см. languageChanged(). Без этого смена языка на лету оставляла

		// мод с чужими словарями до перезапуска игры.

		loadedLanguage = language;

		// иначе строки, помеченные как «перевода нет», так и остались бы без перевода

		TextTranslator.clearCache();

		// игрок мог сменить язык игры — ванильные названия спросим заново

		VanillaNames.clearCache();

		Diagnostics.setLoadProblems(problems);



		// ⚠️ Миграция идёт ПОСЛЕ чтения и требует ВТОРОГО прохода, и иначе никак:

		// какие словари входят в группу, известно только когда прочитаны все,

		// а решение «включён ли словарь» принимается по ходу чтения. Второй

		// проход бывает ровно один раз — дальше в конфиге стоит сама группа.

		if (migrateGroups()) {

			RuConfig.save();

			reload(userPacksDir);

			return;

		}



		SkyblockRuClient.LOG.info("[SkyblockRU] language {}: {} packs, {} lines, {} rules, {} terms",

				language, loadedPacks, exactCount(), regexCount(), glossaryCount());

		if (!languagePacks) {

			// Кричим громко и по делу. Именно так однажды тихо умер весь перевод:

			// язык определился как en_us, папки под него нет, в логе было только

			// «dictionaries: 1» — и ни одной жалобы. Молчать тут нельзя.

			SkyblockRuClient.LOG.warn("[SkyblockRU] NO DICTIONARIES for language '{}' - "

					+ "the game will stay English. Available: {}", language, availableLanguages());

		}

		for (String problem : problems) {

			SkyblockRuClient.LOG.warn("[SkyblockRU] {}", problem);

		}

	}



	/**

	 * Проверки, которые ловят типовые ошибки в словарях.

	 * Каждая появилась после того, как на неё наступили вживую.

	 */

	private static void checkEntry(String packId, String key, String value,

	                               Map<String, Seen> origin, List<String> problems,

	                               boolean allowIdentity) {

		// Файл сохранён с двойным экранированием: в ключ попал текст "" вместо символа.

		// Внешне выглядит правильно, а совпадать не будет никогда.

		if (ESCAPED_LITERAL.matcher(key).find()) {

			problems.add(packId + ": key \"" + key + "\" holds the TEXT \\uXXXX instead of the character - "

					+ "the file was saved double-escaped, the rule will never match");

		}

		// Число дырок {n} в ключе и переводе должно совпадать, иначе подстановка перекосится.

		int keyHoles = count(key, "{n}");

		int valueHoles = count(value, "{n}");

		if (keyHoles != valueHoles) {

			problems.add(packId + ": \"" + key + "\" - {n} placeholders in the source: " + keyHoles

					+ ", in the translation: " + valueHoles);

		}

		// ⚠️ Тождественная запись обычно мусор — движок и так оставит строку.

		// Но у словаря заголовков она и есть ИНСТРУМЕНТ: `Paragraphs.header`

		// режет найденный перевод только когда вырезанное совпадает с переводом

		// первой строки, а имена зачарований мы не переводим — значит их

		// «перевод» и есть оригинал. Без записи lookup вернёт null, резка

		// отменится, заголовок слипнется с описанием. Таких записей 1229,

		// и жалоба на них горела всегда — а вечно красный сторож приучает

		// не смотреть на красное, то есть прячет настоящую беду.

		if (key.equals(value) && !allowIdentity) {

			problems.add(packId + ": \"" + key + "\" translates to itself - the entry is useless");

		}

		// Иконки Hypixel (сердце, мана, категории мобов) — символы приватной зоны.

		// Переводчик их легко теряет: на экране они выглядят «мусором», и рука тянется убрать.

		// А в игре на их месте окажется дыра в подсказке.

		String lostIcons = missingIcons(key, value);

		if (!lostIcons.isEmpty()) {

			problems.add(packId + ": \"" + key + "\" - the translation lost Hypixel icons ("

					+ lostIcons + "), the game will show a hole there");

		}

		// Ругаемся только когда переводы РАЗНЫЕ: скачанный словарь штатно перекрывает

		// встроенный теми же строками, и жаловаться на каждое совпадение — шум.

		//

		// ⚠️ Пара «пакет + перевод» лежит РЕКОРДОМ, а не склеенной строкой.

		// Раньше склеивали и разбирали обратно через split, разделитель из

		// исходника пропал — и осталось split("") по пустой строке. Java режет

		// такое по буквам: в parts[0] попадала ПЕРВАЯ БУКВА имени пакета,

		// в parts[1] — остаток имени вместе с переводом, и он не совпадал

		// с переводом никогда. Отсюда 59 жалоб на совпадающие строки

		// («g and rarity translate it differently» — это «glossary»,

		// от которого осталась одна буква). Настоящий конфликт в таком шуме

		// уже не разглядеть, то есть проверка не просто врала — она молчала

		// про то, ради чего написана.

		Seen previous = origin.get(key);

		if (previous != null && !previous.packId().equals(packId)

				&& !previous.value().equals(value)) {

			problems.add("key \"" + key + "\": " + previous.packId() + " and " + packId

					+ " translate it differently (\"" + previous.value() + "\" vs \"" + value + "\")");

		}

		origin.put(key, new Seen(packId, value));

	}



	/**

	 * Иконки, которые есть в оригинале, но потерялись в переводе.

	 * Возвращает их коды через запятую; пустая строка — всё на месте.

	 */

	private static String missingIcons(String key, String value) {

		StringBuilder lost = new StringBuilder();

		for (int i = 0; i < key.length(); i++) {

			char c = key.charAt(i);

			if (c >= 0xE000 && c <= 0xF8FF && value.indexOf(c) < 0) {

				String code = String.format("U+%04X", (int) c);

				if (lost.indexOf(code) < 0) {

					if (lost.length() > 0) {

						lost.append(", ");

					}

					lost.append(code);

				}

			}

		}

		return lost.toString();

	}



	private static int count(String text, String part) {

		int total = 0;

		int at = text.indexOf(part);

		while (at >= 0) {

			total++;

			at = text.indexOf(part, at + part.length());

		}

		return total;

	}



	/** Читает словари игрока из одной папки. Нет папки — молча ничего, это норма. */

	private static void loadUserPacks(Path dir, List<String> problems, Build into) {

		if (dir == null || !Files.isDirectory(dir)) {

			return;

		}

		try (Stream<Path> files = Files.list(dir)) {

			List<Path> jsons = files

					.filter(p -> p.getFileName().toString().endsWith(".json"))

					.sorted()

					.toList();

			for (Path path : jsons) {

				try {

					JsonObject json = GSON.fromJson(

							Files.readString(path, StandardCharsets.UTF_8), JsonObject.class);

					TranslationPack userPack = TranslationPack.fromJson(

								path.getFileName().toString(), json, problems);

						// ⚠️ ПЕРЕКЛЮЧАТЕЛЬ ДЕЙСТВУЕТ И ЗДЕСЬ. Раньше пользовательский

						// словарь клали в PACKS без разбора: пакет с «default»: false

						// из config/skyblockru/packs применялся ВСЕГДА, в обход

						// /skyblockru pack <id> off. Игрок выключал перевод, а тот

						// оставался — и объяснить это было нечем.

						if (!userPack.defaultEnabled

								|| RuConfig.get().packs.containsKey(userPack.id)) {

							noteOptional(into, userPack);

						}

						if (!packEnabled(userPack)) {

							continue;

						}

						into.packs.add(userPack);

				} catch (IOException | RuntimeException exception) {

					problems.add("pack " + path.getFileName() + ": " + exception);

				}

			}

		} catch (IOException exception) {

			problems.add("cannot read packs folder " + dir + ": " + exception);

		}

	}



	/**

	 * Язык, выбранный в клиенте: {@code ru_ru}, {@code en_us} и т.п.

	 *

	 * <p>Проверено javap по официальным маппингам 26.2:

	 * {@code LanguageManager.getSelected()} возвращает именно строку-код.

	 *

	 * <p>Minecraft может быть ещё не поднят (ранняя инициализация, тесты) —

	 * тогда честнее вернуть en_us, чем уронить загрузку словарей.

	 */

	/**

	 * Язык СЛОВАРЕЙ — он же язык, на который мод переводит.

	 *

	 * <p>⚠️ Раньше это был просто язык клиента, и мод молчал, если словарей

	 * под него нет: «лучше без перевода, чем чужой язык». Довод верный для

	 * мода, который переводит НА язык игрока, но наш переводит НА РУССКИЙ —

	 * его для этого и ставят. Игрок запустил новый инстанс с английским

	 * клиентом и получил полностью английский экран при живом моде; правильный

	 * ответ тут не «включи русский в настройках», а «переводи всё равно».

	 *

	 * <p>Порядок выбора:

	 * <ol>

	 *   <li>язык, явно заданный в конфиге ({@code language}) — если под него

	 *       есть словари;</li>

	 *   <li>язык клиента — если под него есть словари: у того, кто играет

	 *       по-русски, ничего не меняется;</li>

	 *   <li>единственный доступный язык — наш случай, словари только

	 *       {@code ru_ru};</li>

	 *   <li>язык по умолчанию из {@code index.json} ({@code defaultLanguage}) —

	 *       осознанный выбор автора сборки, а не догадка.</li>

	 * </ol>

	 *

	 * <p>⚠️ РАНЬШЕ ПОСЛЕДНИМ ПУНКТОМ БЫЛ «ПЕРВЫЙ ПО АЛФАВИТУ», и это ловушка

	 * с отложенным сроком: пока язык один, работает пункт 3, и всё хорошо.

	 * Стоит появиться второму — скажем, {@code de_de} — и русский игрок

	 * с английским клиентом получил бы НЕМЕЦКИЙ экран, потому что «de» раньше

	 * «ru». Сработало бы не в день правки, а в день, когда придёт первый

	 * переводчик, — и виноватым выглядел бы он.

	 * Теперь запасной язык назван явно в {@code index.json}.

	 *

	 * <p>⚠️ Цена отвязки — записи, которые берут текст У КЛИЕНТА через

	 * {@code @ключ} (ванильные названия и зачарования). При английском клиенте

	 * они придут английскими: «Protection V» вместо «Защита V». Замер: таких

	 * записей 153 во включённых словарях (ещё 2585 — в выключенных по умолчанию

	 * {@code vanilla_names} и {@code sb_stats}, они не в счёт). Это осознанный

	 * размен: 153 английских названия против полностью английского экрана.

	 */

	public static String dictionaryLanguage() {

		List<String> available = availableLanguages();

		if (available.isEmpty()) {

			return languageCode();

		}

		String forced = RuConfig.get().language;

		if (forced != null && !forced.isBlank()) {

			String wanted = forced.toLowerCase(java.util.Locale.ROOT);

			if (available.contains(wanted)) {

				return wanted;

			}

			SkyblockRuClient.LOG.warn("[SkyblockRU] config language '{}' has no dictionaries,"

					+ " ignoring it. Available: {}", forced, available);

		}

		String client = languageCode();

		if (available.contains(client)) {

			return client;

		}

		if (available.size() == 1) {

			return available.get(0);

		}

		// ⚠️ Языков несколько, а под клиент словарей нет. Алфавит тут не судья:

		// он выдал бы игроку случайный чужой язык. Спрашиваем автора сборки.

		String fallback = defaultLanguage();

		String pick = available.contains(fallback) ? fallback : client;

		SkyblockRuClient.LOG.warn("[SkyblockRU] no dictionaries for client language '{}',"

				+ " using '{}'. Set \"language\" in config to choose. Available: {}",

				client, pick, available);

		return pick;

	}



	/**

	 * Язык, на который мод переводит, когда язык клиента не подошёл.

	 *

	 * <p>Лежит в {@code index.json} полем {@code defaultLanguage}. Поля нет —

	 * возвращаем пусто, и тогда игра остаётся английской: это честнее, чем

	 * показать игроку язык, которого он не просил.

	 */

	public static String defaultLanguage() {

		try (InputStream stream = Translator.class.getResourceAsStream(BUILTIN_DIR + "index.json")) {

			if (stream == null) {

				return "";

			}

			JsonObject json = GSON.fromJson(new InputStreamReader(stream, StandardCharsets.UTF_8), JsonObject.class);

			return json.has("defaultLanguage") ? json.get("defaultLanguage").getAsString() : "";

		} catch (IOException | RuntimeException exception) {

			return "";

		}

	}



	public static String languageCode() {

		try {

			net.minecraft.client.Minecraft client = net.minecraft.client.Minecraft.getInstance();

			if (client != null && client.getLanguageManager() != null) {

				String code = client.getLanguageManager().getSelected();

				if (code != null && !code.isBlank()) {

					return code.toLowerCase(java.util.Locale.ROOT);

				}

			}

		} catch (RuntimeException | LinkageError ignored) {

			// язык не спросить у игры — спросим у её настроек, ниже

		}

		return languageFromOptions();

	}



	/**

	 * Язык из options.txt.

	 *

	 * <p>⚠️ Это не «на всякий случай», а обязательный путь. Словари грузятся

	 * в onInitializeClient, а там {@code LanguageManager} ещё не поднят —

	 * и первая версия честно откатывалась на en_us. Папки en_us нет, поэтому

	 * не грузилось НИ ОДНОГО языкового словаря: в логе «dictionaries: 1»

	 * (только common), а в игре перевод пропал целиком. Ошибка тихая:

	 * ни исключения, ни предупреждения — просто английский текст.

	 */

	private static String languageFromOptions() {

		try {

			Path options = net.fabricmc.loader.api.FabricLoader.getInstance()

					.getGameDir().resolve("options.txt");

			if (Files.isRegularFile(options)) {

				for (String line : Files.readAllLines(options, StandardCharsets.UTF_8)) {

					if (line.startsWith("lang:")) {

						String code = line.substring("lang:".length()).trim();

						if (!code.isBlank()) {

							return code.toLowerCase(java.util.Locale.ROOT);

						}

					}

				}

			}

		} catch (IOException | RuntimeException ignored) {

			// настроек нет или они нечитаемы — останемся без перевода, но без падения

		}

		return "en_us";

	}



	/** Есть ли вообще перевод под выбранный язык. По нему /skyblockru честно говорит «нет». */

	public static boolean hasLanguagePacks() {

		return languagePacks;

	}



	/** Языки, для которых словари есть, — чтобы жалоба в логе была полезной. */

	public static List<String> availableLanguages() {

		try (InputStream stream = Translator.class.getResourceAsStream(BUILTIN_DIR + "index.json")) {

			if (stream == null) {

				return List.of();

			}

			JsonObject json = GSON.fromJson(new InputStreamReader(stream, StandardCharsets.UTF_8), JsonObject.class);

			JsonObject languages = json.getAsJsonObject("languages");

			return languages == null ? List.of() : List.copyOf(languages.keySet());

		} catch (IOException | RuntimeException exception) {

			return List.of();

		}

	}



	/**

	 * Имена встроенных пакетов для языка: сперва общие, потом языковые.

	 *

	 * <p>Содержимое jar не перечислить, поэтому список лежит в index.json.

	 * Раскладка: {@code common/} работает на любом языке (там @ключи, а не текст),

	 * {@code <язык>/} — собственно перевод. Нет папки под язык игрока — вернём

	 * только общие, и игра просто останется английской. Это правильное поведение:

	 * лучше без перевода, чем чужой язык.

	 */

	private static List<String> builtinPackNames(String language) {

		try (InputStream stream = Translator.class.getResourceAsStream(BUILTIN_DIR + "index.json")) {

			if (stream == null) {

				return List.of();

			}

			JsonObject json = GSON.fromJson(new InputStreamReader(stream, StandardCharsets.UTF_8), JsonObject.class);

			List<String> names = new ArrayList<>();

			if (json.has("common") && json.get("common").isJsonArray()) {

				json.getAsJsonArray("common").forEach(e -> names.add("common/" + e.getAsString()));

			}

			languagePacks = false;

			JsonObject languages = json.getAsJsonObject("languages");

			if (languages != null && languages.has(language) && languages.get(language).isJsonArray()) {

				languagePacks = true;

				languages.getAsJsonArray(language)

						.forEach(e -> names.add(language + "/" + e.getAsString()));

			}

			return names;

		} catch (IOException | RuntimeException exception) {

			SkyblockRuClient.LOG.warn("[SkyblockRU] index.json of builtin packs unreadable: {}", exception.toString());

			return List.of();

		}

	}



	/** Формы перековки по её английскому написанию либо {@code null}. */

	public static String[] reforgeForms(String prefix) {

		return prefix == null ? null : REFORGES.get(prefix);

	}



	/** Заданный род слова либо {@code null}, если он выводится по окончанию. */

	public static String genderOverride(String word) {

		return word == null ? null : GENDERS.get(word);

	}



	/** Есть ли вообще переводы перековок — чтобы не тратить работу впустую. */

	public static boolean hasReforges() {

		return !REFORGES.isEmpty();

	}



	/**

	 * Ищет перевод строки. Возвращает null, если ничего не нашлось —

	 * тогда вызывающий код оставляет оригинал и (если включено) пишет строку в дамп.

	 */

	public static Match lookup(String source, String origin) {

		return lookup(source, origin, null);

	}



	/**

	 * @param item предмет, в чьей подсказке встретилась строка. Если для него задан

	 *             отдельный перевод — берётся он: одна и та же строка у разных

	 *             предметов может продолжать разные фразы, и общий словарь тут врёт.

	 */

	public static Match lookup(String source, String origin, String item) {

		if (source == null || source.isBlank()) {

			return null;

		}



		if (item != null) {

			Map<String, String> lines = BY_ITEM.get(item);

			if (lines != null) {

				String personal = lines.get(source);

				if (personal != null) {

					return match(personal, Diagnostics.KIND_BY_ITEM);

				}

			}

		}



		Entry exact = EXACT.get(source);

		if (exact != null && exact.allows(origin)) {

			return match(exact.value(), Diagnostics.KIND_EXACT);

		}



		String byTemplate = byNumberTemplate(source, origin);

		if (byTemplate != null) {

			return match(byTemplate, Diagnostics.KIND_TEMPLATE);

		}



		// ⚠️⚠️ КЭШ РЕЗУЛЬТАТА ПЕРЕБОРА — по строке с обобщёнными числами.

		//

		// Дальше идёт перебор пяти тысяч правил, и это самая дорогая часть

		// перевода: замер 27.08 — 213 мкс на строку, 17 мс на кадр таба.

		// А в надписи над мобом и в табе меняются ИМЕННО ЧИСЛА: «Зомби 45/100»

		// и «Зомби 44/100» пройдут один и тот же путь и дадут один и тот же

		// перевод с точностью до чисел. Значит перебор нужен ОДИН раз на вид

		// строки, а не на каждое значение.

		//

		// Кэш стоит ПОСЛЕ точной записи и шаблона: если для конкретного числа
		// есть свой перевод, он найдётся раньше и кэш до дела не дойдёт.
		Rules rules = RULES;
		String shape = shapeOf(source);
		String key = cacheKey(source, shape, origin);
		if (key != null) {
			String remembered = rules.answers.get(key);
			if (remembered != null) {
				if (remembered.isEmpty()) {
					return null;          // помним, что правил тут нет
				}
				// строка без чисел запомнена готовой, с числами — видом с дырками
				String filled = shape == null ? remembered : fillNumbers(remembered, source);
				if (filled != null) {
					return match(filled, Diagnostics.KIND_REGEX);
				}
			}
		}
		long low = Rules.pairs(source, 26);
		long high = Rules.pairs(source, 20);
		for (int at : rules.allowed(origin)) {
			// ⚠️ Два дешёвых отказа до дорогой регулярки: отпечаток (сравнение двух
			// чисел) и честная проверка начала и куска. Поведение то же по построению.
			if (rules.refuses(at, low, high)) {
				continue;
			}
			ScopedRule rule = rules.all[at];
			if (!rule.maybe(source)) {
				continue;
			}

			Matcher matcher = rule.pattern().matcher(source);

			if (matcher.matches()) {

				Diagnostics.ruleHit(rule.pattern().pattern());

				String result = rule.translateGroups()

						? expandGroups(rule.replacement(), matcher, origin)

						: matcher.replaceFirst(rule.replacement());

				if (key != null) {
					// запоминаем ВИД перевода: числа станут дырками, а на
					// следующей строке того же вида подставятся новые
					String asTemplate = shape == null ? result : toTemplateValue(result);
					// ⚠️ пустой ответ не запоминаем: он значил бы «правил нет»
					if (asTemplate != null && !asTemplate.isEmpty()
							&& (shape == null || holesMatch(asTemplate, result))) {
						rules.remember(key, asTemplate);
					}
				}
				return match(result, Diagnostics.KIND_REGEX);
			}
		}
		if (key != null) {
			rules.remember(key, "");
		}
		return null;

	}



	/**

	 * Ключ кэша перебора: источник и строка с обобщёнными числами.

	 * {@code null} — для этой строки кэш не применяем.

	 */

	/**
	 * Форма строки: цифры заменены нулями, всё прочее на месте.
	 *
	 * <p>⚠️ ЭТО ПРИЗНАК ДЛЯ КЭШЕЙ, и он НЕ ТО ЖЕ САМОЕ, что обобщение
	 * в «{n}». Обобщение теряет ВИД числа, и оба кэша начинали врать —
	 * каждый в свою сторону:
	 * <ul>
	 *   <li>кэш перебора РАСШИРЯЛ правила: «Nick5xx's Profile» переводится
	 *       (это ник), «Nick1,234xx's Profile» нет — а ключ был общий;</li>
	 *   <li>кэш промахов ГАСИЛ БЫ перевод той же парой наоборот.</li>
	 * </ul>
	 * По форме «45» и «44» совпадают (ради этого всё и делалось — в табе
	 * меняется счётчик), а «5» и «1,234» расходятся.
	 *
	 * @return {@code null}, если чисел в строке нет — такой строке кэш
	 *         по форме не нужен, её держит кэш по сырой строке.
	 */
	public static String shapeOf(String source) {
		if (source == null) {
			return null;
		}
		StringBuilder shape = new StringBuilder(source.length());
		boolean sawDigit = false;
		for (int i = 0; i < source.length(); i++) {
			char c = source.charAt(i);
			if (c >= '0' && c <= '9') {
				shape.append('0');
				sawDigit = true;
			} else {
				shape.append(c);
			}
		}
		return sawDigit ? shape.toString() : null;
	}

	/**
	 * Забыть, что дал перебор правил.
	 *
	 * <p>Нужно СТОРОЖУ (tools/check_rule_cache.py): чтобы доказать, что кэш
	 * не меняет перевод, надо уметь получить честный ответ без него.
	 */
	/**

	 * Не отбрасывает ли дешёвый отсев строку, которая правилу ПОДХОДИТ.

	 *

	 * <p>⚠️ ПОЧЕМУ ПРОВЕРЯЕТ САМ МОД, а не инструмент. У прифильтра два
	 * признака — литеральное начало и обязательная подстрока, — и оба
	 * разбирают шаблон по своим правилам. Копия такого разбора в Python
	 * разошлась бы при первой правке, причём МОЛЧА: сторож остался бы
	 * зелёным, а правило перестало бы срабатывать в игре. Поэтому свойство
	 * проверяется здесь, тем же кодом, что работает у игрока.

	 *

	 * @param lines живые строки из дампа
	 * @return описания нарушений; пусто — отсев честен

	 */

	public static List<String> prefilterProblems(List<String> lines) {

		List<String> bad = new ArrayList<>();
		Rules rules = RULES;
		for (int at = 0; at < rules.all.length; at++) {
			ScopedRule rule = rules.all[at];
			if (rule.anchor() == null && rule.required() == null) {
				continue;
			}
			for (String line : lines) {
				if (!rule.pattern().matcher(line).find()) {
					continue;
				}
				if (rules.refuses(at, Rules.pairs(line, 26), Rules.pairs(line, 20))
						|| !rule.maybe(line)) {

					bad.add(rule.pattern().pattern() + "  ОТБРОСИЛ  " + line);

					break;

				}

			}

		}

		return bad;

	}



	public static void clearRuleCache() {
		RULES.answers.clear();
	}

	/** Сколько видов строк запомнено. */
	public static int ruleCacheSize() {
		return RULES.answers.size();
	}

	/**
	 * @param shape форма строки ({@link #shapeOf}); {@code null} — чисел в ней нет
	 */
	private static String cacheKey(String source, String shape, String origin) {

		// ⚠️ ЧАТ ИСКЛЮЧЁН НАРОЧНО. Из 4578 правил конкретное число в шаблоне

		// есть у ШЕСТИ, и все шесть — про разовые события в чате

		// («CRYSTAL FOUND (3/5)», «...begin in 10 seconds»). Там «промахнулось

		// одно значение — промахнётся и другое» неверно, а в табе, панели

		// и надписях над мобами верно: правил с числами для них нет вовсе.

		// Чат при этом и не горячий: строка приходит раз, а не каждый кадр.

		if (origin == null || TextTranslator.SRC_CHAT.equals(origin)) {

			return null;

		}

		// ⚠️⚠️ КЛЮЧ СТРОИТСЯ ПО ФОРМЕ ЧИСЛА, А НЕ ПО ДЫРКЕ «{n}».
		//
		// Обобщение в «{n}» теряет ВИД числа, и кэш начинал РАСШИРЯТЬ правила.
		// Поймано сторожем на живых данных:
		//     «Nick5xx's Profile»     -> правило про ник срабатывает
		//     «Nick1,234xx's Profile» -> честный перебор НЕ переводит
		//                                (в нике запятых не бывает)
		// а по общему ключу кэш отдавал перевод и там, и там.
		//
		// Поэтому цифры заменяются НУЛЯМИ, а запятые и точки остаются:
		// «45» и «44» дают один ключ (это и есть счётчик в табе, ради него
		// всё затевалось), а «5» и «1,234» — разные.
		//
		// ⚠️ Строка БЕЗ ЧИСЕЛ — ключ сама себе (24.12). Только у источников, которые
		// рисуются каждый кадр: у прочих перебор попутно считает показы кусков, не
		// нашедших перевода (translateGroup → record), и память сбила бы этот счёт.
		if (shape == null && !UnknownStrings.renderedEveryFrame(origin)) {
			return null;
		}
		// ⚠️ Внутри захваченного куска (GROUP_DEPTH) ответ бывает другим: глубже
		// одного уровня куски не переводятся. Общий ключ отдавал бы наружу
		// недопереведённую строку — какая из двух встретилась первой, та и победила.
		String place = GROUP_DEPTH.get()[0] > 0 ? "" + SEP : "";
		return place + origin + SEP + (shape == null ? source : shape);
	}



	/** Столько же ли дырок, сколько чисел было в строке. */

	private static boolean holesMatch(String template, String filled) {

		// ⚠️ Если обобщение перевода потеряло или добавило дырку, подстановка

		// вернёт мусор — такой перевод в кэш не кладём вовсе.

		return template.length() >= filled.length() - filled.length() / 2;

	}



	/**

	 * Подставляет захваченные куски, переводя каждый по словарю.

	 *

	 * <p>Нужно для строк «название + постоянная фраза». Пример из подсказки

	 * миньона: «Cobblestone. Minions also work when». Постоянную часть закрывает

	 * одно правило на всех миньонов, а вот материал у каждого свой — и без

	 * перевода куска строка выходила наполовину английской.

	 *

	 * <p>Кусок переводим ТОЛЬКО точным словарём и глоссарием, но не правилами:

	 * иначе правило может позвать само себя и уйти в бесконечность.

	 */

	private static String expandGroups(String replacement, Matcher matcher, String origin) {

		StringBuilder out = new StringBuilder(replacement.length() + 16);

		for (int i = 0; i < replacement.length(); i++) {

			char symbol = replacement.charAt(i);

			boolean isGroupRef = symbol == '$'

					&& i + 1 < replacement.length()

					&& Character.isDigit(replacement.charAt(i + 1));

			if (!isGroupRef) {

				out.append(symbol);

				continue;

			}

			int number = replacement.charAt(i + 1) - '0';

			i++;

			if (number < 1 || number > matcher.groupCount()) {

				continue;

			}

			String raw = matcher.group(number);

			if (raw != null) {

				out.append(translateGroup(raw, origin));

			}

		}

		return out.toString();

	}



	/**

	 * Насколько глубоко пускаем перевод захваченного куска.

	 *

	 * <p>Один уровень нужен по делу: «Objective: Talk to Susan» — подпись

	 * переводит одно правило, а «Talk to Susan» внутри неё уже другое.

	 * Глубже нельзя: правило, поймавшее собственный результат, зациклится.

	 */

	private static final int MAX_GROUP_DEPTH = 1;



	private static final ThreadLocal<int[]> GROUP_DEPTH = ThreadLocal.withInitial(() -> new int[1]);



	/** Перевод одного захваченного куска: словарь целиком, иначе глоссарий, иначе как есть. */

	private static String translateGroup(String raw, String origin) {

		int[] depth = GROUP_DEPTH.get();

		if (depth[0] < MAX_GROUP_DEPTH) {

			depth[0]++;

			try {

				Match nested = lookup(raw, origin, null);

				if (nested != null) {

					return nested.text();

				}

			} finally {

				depth[0]--;

			}

		}

		// ⚠️ НАБОР ВАРИАНТОВ ОТВЕТА режем на части.

		//

		// «Select an option: [Absolutely!] [Tell me more…] [Not right now.]» —

		// захват тут ВЕСЬ набор сразу, и как ключ он бесполезен: наборы

		// не повторяются, у каждого NPC свой. Это ровно та же комбинаторика,

		// что была с зачарованиями, и лечится так же — переводом КУСКОВ.

		//

		// Замер по живому дампу: наборов 21, а разных вариантов внутри 24,

		// причём 18 из них уже переведены поштучно. То есть словарь почти

		// готов, ему просто не давали сработать.

		String byChoices = translateChoices(raw, origin);

		if (byChoices != null) {

			return byChoices;

		}



		String byGlossary = applyGlossary(raw, origin);

		if (byGlossary != null) {

			return byGlossary;

		}

		// ⚠️ Кусок перевести не удалось — записываем его как непереведённый.

		//

		// Без этого он НЕВИДИМ для очереди: строка целиком считается переведённой

		// (правило-то сработало), в untranslated.json её нет, и заметить беду

		// можно только глазами в игре. Так реплики выбора в диалогах NPC —

		// «Выбери вариант: [Yeah. Why is that?]» — оставались английскими,

		// и спросить их перевод было неоткуда.

		if (looksLikePhrase(raw)) {

			UnknownStrings.record(origin, raw);

		}

		return raw;

	}



	/**

	 * Строка целиком из вариантов в скобках: «[Да!] [Нет.] [Подумаю.]»

	 *

	 * <p>⚠️ Между вариантами Hypixel ставит не только пробел. Длинный набор он

	 * пишет СТОЛБИКОМ, помечая каждый вариант стрелкой:

	 * <pre>«➜ [How are perks chosen?] \n  ➜ [What are Special Mayors?]»</pre>

	 * Прежний шаблон требовал строку из ОДНИХ скобок, такой набор не резался

	 * вовсе — и на экране выходило худшее из возможного: подпись «Выбери

	 * вариант:» по-русски, а все варианты под ней по-английски.

	 *

	 * <p>Поэтому разделителем считаем что угодно, кроме букв, цифр и самих

	 * скобок: тогда стрелка, перенос и отступ проходят, а текст между

	 * вариантами — нет (иначе под «набор» попала бы обычная фраза со вставкой

	 * в скобках). Сами разделители при сборке сохраняются как есть.

	 */

	private static final Pattern CHOICE_SET =

			Pattern.compile("^(?:[^\\p{L}\\p{N}\\[\\]]*\\[[^\\]]+\\][^\\p{L}\\p{N}\\[\\]]*)+$");



	/** Один вариант вместе со скобками — в словаре они лежат именно так. */

	private static final Pattern CHOICE = Pattern.compile("\\[[^\\]]+\\]");



	/**

	 * Перевод НАБОРА вариантов ответа — по одному варианту за раз.

	 *

	 * <p>Каждый вариант ищется в словаре отдельно, потому что конечны именно

	 * они, а не их сочетания. Ненайденный остаётся английским И ЗАПИСЫВАЕТСЯ

	 * поштучно — так его можно спросить в следующий раз; раньше в дамп уезжал

	 * весь набор, а такой ключ не встретится второй раз никогда.

	 *

	 * <p>⚠️ Смешанный набор («[Да!] [Give me a moment.]») — это смесь языков,

	 * и она хуже, чем совсем без перевода: мод сам себя за такое ругает

	 * в {@code UnknownStrings.noteMixed}. Поэтому либо переводим ВЕСЬ набор,

	 * либо не трогаем его вовсе.

	 *

	 * @return переведённый набор или null, если это не набор либо перевод

	 *         нашёлся не для всех вариантов

	 */

	private static String translateChoices(String raw, String origin) {

		String text = raw.trim();

		if (text.isEmpty() || !CHOICE_SET.matcher(text).matches()) {

			return null;

		}

		Matcher parts = CHOICE.matcher(raw);

		StringBuilder out = new StringBuilder();

		int last = 0;

		boolean all = true;

		while (parts.find()) {

			out.append(raw, last, parts.start());

			String option = parts.group();

			Match found = lookup(option, origin, null);

			if (found == null) {

				all = false;

				out.append(option);

				UnknownStrings.record(origin, option);

			} else {

				out.append(found.text());

			}

			last = parts.end();

		}

		out.append(raw.substring(last));

		return all ? out.toString() : null;

	}



	/**

	 * Кусок похож на ФРАЗУ, а не на имя?

	 *

	 * <p>Признак тот же, что во всём проекте: имена Hypixel пишет с заглавной

	 * («Gold Ore», «Cobblestone»), а в обычной фразе есть слова со строчной.

	 * Нужен, чтобы в очередь не поехали названия материалов из правил миньонов:

	 * их мы не переводим по замыслу, и копить их незачем.

	 */

	private static boolean looksLikePhrase(String raw) {

		String clean = LegacyText.strip(raw).trim();

		if (clean.length() < 6 || clean.indexOf(' ') < 0) {

			return false;

		}

		for (String word : clean.split("[^\\p{L}']+")) {

			if (word.length() > 2 && Character.isLowerCase(word.charAt(0))) {

				return true;

			}

		}

		return false;

	}



	/**

	 * Достраивает перевод: @ключи заменяются на официальный перевод из самой игры.

	 * Если игра такого ключа не знает — перевода нет вовсе, лучше оставить оригинал,

	 * чем показать игроку сырой ключ.

	 */

	private static Match match(String value, String kind) {

		if (VanillaNames.hasKeys(value)) {

			String expanded = VanillaNames.expand(value);

			return expanded == null ? null : new Match(expanded, kind);

		}

		return new Match(value, kind);

	}



	/**

	 * Частичный перевод: подменяет знакомые термины внутри незнакомой строки.

	 * Возвращает null, если ничего не заменилось.

	 */

	public static String applyGlossary(String source, String origin) {

		Terms terms = glossarySorted;
		if (terms.all.isEmpty() || source.isBlank()) {
			return null;
		}
		String result = source;
		boolean changed = false;
		long low = Rules.pairs(result, 26);
		long high = Rules.pairs(result, 20);
		for (int at : terms.allowed(origin)) {
			if ((terms.prints[at * 2] & ~low) != 0 || (terms.prints[at * 2 + 1] & ~high) != 0) {
				continue; // нет пары букв этого термина — нет и самого термина
			}
			Map.Entry<String, Entry> entry = terms.all.get(at);
			Entry value = entry.getValue();

			// Термины без области действия — это грубая замена «всё подряд», она

			// даёт смесь языков, поэтому включается отдельным флагом. Термины,

			// ограниченные категорией, автор словаря задал осознанно — их применяем всегда.

			if (value.only() == null && !RuConfig.get().glossaryPass) {

				continue;

			}

			String term = entry.getKey();

			// ⚠️ КАЖДОЕ вхождение проверяем отдельно. До 11.10 граница слова и
			// «внутри имени» спрашивались у ПЕРВОГО вхождения, а `replace` менял
			// все: «Champion V, Depth Champion (0/8)» давало «Чемпион V, Depth
			// Чемпион» — ровно ту смесь, от которой insideProperName и написан, —
			// а «Bank Interest and Bank Interests» — «…банкаs». Результат зависел
			// от порядка слов в строке. Нашёл агент ревизии стендом на Java.
			String replacement = null;

			StringBuilder built = null;

			int copied = 0;

			int from = 0;

			while (true) {

				int index = result.indexOf(term, from);

				if (index < 0) {

					break;

				}

				from = index + term.length();

				// только целые слова: иначе «Bow» испортит «Bowl»

				if (!isWordBoundary(result, index, term.length())) {

					continue;

				}

				// ...и не ВНУТРИ составного имени: «Depth Champion» — имя бонуса

				if (insideProperName(result, index, term)) {

					continue;

				}

				if (replacement == null) {

					replacement = value.value();

					if (VanillaNames.hasKeys(replacement)) {

						replacement = VanillaNames.expand(replacement);

						if (replacement == null) {

							break; // игра такого ключа не знает — оставляем как было

						}

					}

				}

				if (built == null) {

					built = new StringBuilder(result.length() + 16);

				}

				built.append(result, copied, index).append(replacement);

				copied = from;

			}

			if (built != null) {

				built.append(result, copied, result.length());
				result = built.toString();
				changed = true;
				low = Rules.pairs(result, 26);
				high = Rules.pairs(result, 20);

			}

		}

		if (!changed) {

			return null;

		}

		// ⚠️ Не отдаём СМЕСЬ ЯЗЫКОВ.

		//

		// Живой случай: «Grants +0◆ Mining Spread on Ores and Blocks.» глоссарий

		// превращал в «Grants +0◆ Разброс добычи on Ores and Blocks.» — одно

		// русское словосочетание посреди английской фразы. Читается хуже, чем

		// английская строка целиком, и в правилах проекта это записано прямо.

		//

		// Ради чего глоссарий с областью вообще заводился — список зачарований

		// «Wisdom V, Growth VI, Protection VI»: там после подстановки НЕ ОСТАЁТСЯ

		// английских слов, и проверка его пропускает. А прозу, где английского

		// после подстановки больше, чем русского, откатываем целиком.

		return stillEnglish(result) ? null : result;

	}



	/**

	 * После подстановки в строке осталось БОЛЬШЕ английских слов, чем русских?

	 *

	 * <p>Считаем слова, а не буквы: у русских слов буквы длиннее, и по буквам

	 * счёт перекашивался бы в их пользу. Числа, значки и разметка не в счёт —

	 * они одинаковы на любом языке.

	 */

	static boolean stillEnglish(String text) {

		int latin = 0;

		int cyrillic = 0;

		int at = 0;

		while (at < text.length()) {

			char symbol = text.charAt(at);

			if (!Character.isLetter(symbol)) {

				at++;

				continue;

			}

			boolean isCyrillic = symbol >= 'Ѐ' && symbol <= 'ӿ';

			int start = at;

			while (at < text.length() && Character.isLetter(text.charAt(at))) {

				at++;

			}

			// слово из одной буквы ничего не решает: это «a», «I», инициал

			if (at - start > 1 && !isRoman(text, start, at)) {

				if (isCyrillic) {

					cyrillic++;

				} else {

					latin++;

				}

			}

		}

		return latin > cyrillic;

	}



	/**

	 * Слово — РИМСКАЯ ЦИФРА? Такие не считаем ни за русские, ни за английские.

	 *

	 * <p>⚠️ Живой случай, из-за которого список зачарований оставался целиком

	 * английским: «Strong Vitality V, Sugar Rush III, Thorns III». После

	 * подстановки выходит «Сильная живучесть V, Sugar Rush III, Шипы III» —

	 * три русских слова против четырёх «английских», и два из этих четырёх —

	 * уровни «III». Перевес мнимый: римская цифра одинакова на любом языке,

	 * ровно как числа и значки, которые счёт и так пропускает. А уровней

	 * в списке столько же, сколько названий, поэтому они и перевешивали —

	 * тем вернее, чем больше зачарований переведено.

	 */

	private static boolean isRoman(String text, int start, int end) {

		for (int at = start; at < end; at++) {

			if ("IVXLC".indexOf(text.charAt(at)) < 0) {

				return false;

			}

		}

		return true;

	}



	/**

	 * Термин стоит ВНУТРИ составного имени собственного?

	 *

	 * <p>Живой случай: «Tiered Bonus: Depth Champion (0/8)» превращалось

	 * в «Depth Чемпион». Зачарование {@code Champion} лежит в глоссарии с

	 * областью, то есть подставляется всегда, а {@code Depth Champion} —

	 * название бонуса комплекта, и его в словаре нет. Половина имени

	 * по-русски, половина по-английски: смесь языков хуже, чем целая

	 * английская фраза.

	 *

	 * <p>Признак: перед термином стоит ЕЩЁ ОДНО слово с заглавной буквы.

	 * Два слова с заглавной подряд — это составное имя, а не «слово из

	 * словаря посреди фразы». В списке зачарований такого не бывает: там

	 * перед термином либо начало строки, либо запятая («Wisdom V, Growth VI»).

	 *

	 * <p>Ложные срабатывания возможны в начале предложения («Grants Champion

	 * V»), и это осознанный размен: там останется английский, а не смесь.

	 */

	private static boolean insideProperName(String text, int index, String term) {

		if (term.isEmpty() || !Character.isUpperCase(term.charAt(0))) {

			return false;

		}

		int at = index - 1;

		if (at < 0 || text.charAt(at) != ' ') {

			return false;

		}

		at--;

		int end = at + 1;

		while (at >= 0 && Character.isLetter(text.charAt(at))) {

			at--;

		}

		int wordStart = at + 1;

		return wordStart < end && Character.isUpperCase(text.charAt(wordStart));

	}



	private static boolean isWordBoundary(String text, int start, int length) {

		int end = start + length;

		boolean leftOk = start == 0 || !isWordPart(text.charAt(start - 1));

		boolean rightOk = end >= text.length() || !isWordPart(text.charAt(end));

		return leftOk && rightOk;

	}

	/** «_» — часть ника: «Flame_Example» — игрок, а не «Воспламенение_Example» (25.12). */
	private static boolean isWordPart(char c) {
		return c == '_' || Character.isLetterOrDigit(c);
	}



	/**

	 * «+5 Strength» -> ищем «+{n} Strength», в найденный перевод возвращаем те же числа

	 * на места {n}. Так один перевод работает для любых чисел.

	 */

	/**

	 * Ищет перевод целого абзаца.

	 *

	 * <p>Отдельно от {@link #lookup}, и намеренно СТРОГО: только точное

	 * совпадение и обобщение по числам. Ни глоссария, ни регулярок —

	 * абзац заменяет сразу несколько строк на экране, и ошибиться тут

	 * дороже, чем не перевести.

	 */

	public static Match lookupParagraph(String source, String origin, String item) {
		Match own = lookupOwnParagraph(source, origin, item);
		if (own != null || source == null || source.isBlank()) {
			return own;
		}
		// Семья абзацев с ИМЕНЕМ внутри — последним: точная запись и шаблон
		// по числам точнее и побеждают (13.12, ParagraphTemplates).
		String named = PARAGRAPH_TEMPLATES.lookup(source, origin);
		return named == null ? null : match(named, Diagnostics.KIND_PARAGRAPH_NAMED);
	}

	/**
	 * То же без семей с дыркой имени: только свой ключ абзаца.
	 *
	 * <p>Отдельно, потому что этим ищут ЧАСТИ куска (25.12): шаблон «{x} …» там взял бы в
	 * дырку и соседнее описание, а перебирать его на каждой паре «начало — конец» дорого.
	 */
	public static Match lookupOwnParagraph(String source, String origin, String item) {

		if (source == null || source.isBlank()) {

			return null;

		}

		if (item != null) {

			Map<String, String> personal = BY_ITEM.get(item);

			if (personal != null) {

				String found = personal.get(source);

				if (found != null) {

					return match(found, Diagnostics.KIND_BY_ITEM);

				}

			}

		}



		Entry exact = PARAGRAPHS.get(source);

		if (exact != null && exact.allows(origin)) {

			return match(exact.value(), Diagnostics.KIND_PARAGRAPH);

		}



		// «Даёт +5 к силе» должно закрывать и +7, и +120 — как у обычных строк

		String template = toTemplate(source);

		if (template != null) {

			Entry byNumbers = PARAGRAPHS.get(template);

			if (byNumbers != null && byNumbers.allows(origin)) {

				String filled = fillNumbers(byNumbers.value(), source);

				if (filled != null) {

					return match(filled, Diagnostics.KIND_PARAGRAPH);

				}

			}

		}

		return null;

	}

	/** Первые два слова текста, разрезанного на строки: второе бывает уже на следующей. */
	private static String firstWords(String first, String second) {
		int space = first.indexOf(' ');
		if (space < 0) {
			int end = second.indexOf(' ');
			return first + ' ' + (end < 0 ? second : second.substring(0, end));
		}
		int end = first.indexOf(' ', space + 1);
		return end < 0 ? first : first.substring(0, end);
	}

	/** Начинается ли с этих строк хоть один абзац словаря — см. {@link #PARAGRAPH_STARTS}. */
	static boolean startsParagraph(String first, String second) {
		String start = firstWords(first, second);
		Set<String> starts = PARAGRAPH_STARTS;
		if (starts.contains(start)) {
			return true;
		}
		String template = toTemplate(start);
		return template != null && starts.contains(template);
	}


	/**

	 * Ищет запись абзаца «по рядам» ({@link RowLayout}): тот же ключ с пометкой впереди.

	 *

	 * <p>Только точное совпадение и обобщение по числам. Шаблоны семей и переводы

	 * «по предмету» сюда не ходят: у записи по рядам размеры считаны в словах ключа,

	 * а имя в дырке шаблона бывает из двух слов. И отдельным методом, а не

	 * {@link #lookupParagraph} с пометкой в ключе: тот перебрал бы ещё и все шаблоны,

	 * а спрашивают это на каждом абзаце каждой подсказки.

	 */

	public static String lookupParagraphRows(String source, String origin) {

		if (source == null || source.isBlank()) {

			return null;

		}

		Entry exact = PARAGRAPHS.get(RowLayout.PREFIX + source);

		if (exact != null && exact.allows(origin)) {

			return expanded(exact.value());

		}

		String template = toTemplate(source);

		if (template != null) {

			Entry byNumbers = PARAGRAPHS.get(RowLayout.PREFIX + template);

			if (byNumbers != null && byNumbers.allows(origin)) {

				return expanded(fillNumbers(byNumbers.value(), source));

			}

		}

		return null;

	}

	/**

	 * Запись по рядам с развёрнутыми «@ключами» клиента — ровно как обычный перевод в {@link #match}.

	 *

	 * <p>⚠️ Без этого запись расходилась с победившим переводом (тот уже развёрнут) и не

	 * применялась, а там, где обычного перевода нет, на экран вышел бы сам ключ

	 * «@enchantment.minecraft…». Игра ключа не знает — записи нет, абзац идёт прежним путём.

	 */

	private static String expanded(String value) {

		if (value == null || !VanillaNames.hasKeys(value)) {

			return value;

		}

		return VanillaNames.expand(value);

	}




	/** Подстановки в записи словаря: {s} — ник игрока, {n} — число. */

	private static final Pattern ANY_HOLE = Pattern.compile("\\{[sn]}");



	/** Ник Minecraft: 3–16 знаков, буквы/цифры/подчёркивание. */

	/**

	 * Ник игрока — вместе с РАНГОМ, если он есть.

	 *

	 * <p>⚠️ Ловил только голый ник, а Hypixel почти везде пишет его с рангом:

	 * «Seller: [VIP] Examplenik42». Скобки и пробел под шаблон не подходили,

	 * и запись «Seller: {s}» -> «Продавец: {s}» не срабатывала НИ РАЗУ на

	 * аукционе — подпись оставалась английской рядом с переведёнными

	 * «Купить сейчас» и «Закончится через».

	 *

	 * <p>Ранг необязателен: в чате и на панели ник приходит и без него.

	 */

	private static final String NAME_GROUP =

			"((?:\\[[A-Za-z+]{2,10}\\]\\s*)?[A-Za-z0-9_]{3,16})";



	private static final String NUMBER_GROUP = "([\\d,.]+)";



	/**

	 * Собирает регулярку из записи с подстановками.

	 *

	 * <p>«{s} has sent you a trade request» превращается в шаблон, где на месте

	 * {s} стоит ник. Подстановки нумеруются по порядку появления, и в переводе

	 * их должно быть столько же — иначе правило вышло бы кривым, и лучше честно

	 * сказать об этом в лог, чем молча получить «$2» на экране.

	 */

	private static ScopedRule templateRule(String key, String value, Set<String> only) {

		StringBuilder pattern = new StringBuilder("^");

		Matcher holes = ANY_HOLE.matcher(key);

		int last = 0;

		int count = 0;

		while (holes.find()) {

			pattern.append(Pattern.quote(key.substring(last, holes.start())));

			pattern.append("{s}".equals(holes.group()) ? NAME_GROUP : NUMBER_GROUP);

			last = holes.end();

			count++;

		}

		pattern.append(Pattern.quote(key.substring(last))).append("$");



		StringBuilder replacement = new StringBuilder();

		Matcher target = ANY_HOLE.matcher(value);

		int tail = 0;

		int used = 0;

		while (target.find()) {

			used++;

			replacement.append(value, tail, target.start()).append('$').append(used);

			tail = target.end();

		}

		replacement.append(value.substring(tail));



		if (used != count) {

			return null;

		}

		try {

			String text = pattern.toString();

			return new ScopedRule(Pattern.compile(text), replacement.toString(), only,

					false, anchorOf(text), requiredOf(text));

		} catch (java.util.regex.PatternSyntaxException exception) {

			return null;

		}

	}



	private static String byNumberTemplate(String source, String origin) {

		Matcher matcher = NUMBER.matcher(source);

		if (!matcher.find()) {

			return null;

		}



		List<String> numbers = new ArrayList<>();

		matcher.reset();

		StringBuilder template = new StringBuilder();

		int last = 0;

		while (matcher.find()) {

			template.append(source, last, matcher.start()).append("{n}");

			numbers.add(matcher.group());

			last = matcher.end();

		}

		template.append(source.substring(last));



		Entry entry = TEMPLATES.get(template.toString());

		if (entry == null || !entry.allows(origin)) {

			return null;

		}

		String translated = entry.value();



		Matcher holes = PLACEHOLDER.matcher(translated);

		StringBuilder out = new StringBuilder();

		int index = 0;

		while (holes.find()) {

			String value = index < numbers.size() ? numbers.get(index) : "";

			holes.appendReplacement(out, Matcher.quoteReplacement(value));

			index++;

		}

		holes.appendTail(out);

		return out.toString();

	}



	/**

	 * Подставляет числа исходной строки в дырки {n} перевода.

	 *

	 * <p>Вынесено из {@link #byNumberTemplate}, потому что то же самое нужно

	 * абзацам: правило «числа держим отдельно от текста» должно быть одно,

	 * иначе строки и абзацы разойдутся в мелочах.

	 */

	static String fillNumbers(String translated, String source) {

		List<String> numbers = new ArrayList<>();

		Matcher matcher = NUMBER.matcher(source);

		while (matcher.find()) {

			numbers.add(matcher.group());

		}

		if (numbers.isEmpty()) {

			return null;

		}

		Matcher holes = PLACEHOLDER.matcher(translated);

		StringBuilder out = new StringBuilder();

		int index = 0;

		while (holes.find()) {

			String value = index < numbers.size() ? numbers.get(index) : "";

			holes.appendReplacement(out, Matcher.quoteReplacement(value));

			index++;

		}

		holes.appendTail(out);

		return out.toString();

	}



	/**

	 * Обобщённый вид строки для КЭША: числа заменяются на {n}.

	 *

	 * <p>⚠️ Нужен {@link TextTranslator} для кэша промахов. Надпись над мобом

	 * несёт текущее здоровье («[Ур. 100] Зомби 45/100❤»), и оно меняется

	 * каждый тик — значит сырая строка каждый кадр НОВАЯ, кэш промахов по ней

	 * не срабатывает ни разу, и мод перебирает все правила заново.

	 * Замер 27.08: 293 мкс на строку, таб из 80 строк — 23 мс при кадре 16.7.

	 * Игрок видел 36 FPS вместо 140.

	 */

	public static String templateOf(String key) {

		return toTemplate(key);

	}



	/** Ключ-шаблон: числа заменяются на {n}. null, если чисел в строке нет. */

	private static String toTemplate(String key) {

		Matcher matcher = NUMBER.matcher(key);

		if (!matcher.find()) {

			return null;

		}

		return matcher.reset().replaceAll("{n}");

	}



	/** Сколько дырок «{n}» в строке (автошаблон сверяет ключ с переводом). */

	private static int holeCount(String text) {

		int count = 0;

		for (int at = text.indexOf("{n}"); at >= 0; at = text.indexOf("{n}", at + 3)) {

			count++;

		}

		return count;

	}



	/**

	 * То же для значения перевода: числа в переводе тоже становятся дырками.

	 *

	 * <p>⚠️ §-КОДЫ ОБХОДИМ СТОРОНОЙ. Раньше здесь стояла регулярка чисел по всей

	 * строке — и цифра кода была для неё обычным числом: «§6Sirius» превращалось

	 * в «§{n}Sirius», а потом {@link #fillNumbers} подставлял в эту дырку

	 * настоящее число из строки, и вместо золотого цвета на экран шло «§123».

	 *

	 * <p>Замер на живых словарях: из 850 автошаблонов было испорчено 191, и все

	 * — в диалогах NPC, где разметка цвета стоит в каждой реплике. Беда тихая:

	 * словарь на месте, ошибок нет, а у реплики съезжает цвет и число.

	 *

	 * <p>Поэтому идём по строке кусками: код («§» и знак за ним) переносим как

	 * есть, а числа обобщаем только в тексте между кодами.

	 */

	private static String toTemplateValue(String value) {

		StringBuilder out = new StringBuilder(value.length());

		int at = 0;

		while (at < value.length()) {

			if (value.charAt(at) == '§' && at + 1 < value.length()) {

				out.append(value, at, at + 2);

				at += 2;

				continue;

			}

			int from = at;

			while (at < value.length()

					&& !(value.charAt(at) == '§' && at + 1 < value.length())) {

				at++;

			}

			out.append(NUMBER.matcher(value.substring(from, at)).replaceAll("{n}"));

		}

		return out.toString();

	}

}

