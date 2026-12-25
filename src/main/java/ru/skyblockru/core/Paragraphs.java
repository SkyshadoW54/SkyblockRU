package ru.skyblockru.core;

import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.network.chat.TextColor;

import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Абзацы подсказок: склеить разрезанную фразу, перевести целиком, разложить заново.
 *
 * <p><b>Зачем.</b> Hypixel присылает описание уже разрезанным на строки, и разрез
 * не совпадает с концом фразы: «…place gold» / «ore. Minions also…». Из-за этого
 * весь вечер лезли однотипные поломки — то материал разорван пополам, то
 * предложение кончается посреди строки, то у одного миньона перенос такой,
 * а у другого другой. Это не разные баги, а один: <b>строка от сервера — кусок
 * вёрстки, а не единица смысла</b>.
 *
 * <p>Плюс перевод получался хуже, чем мог: переводчику запрещалось двигать границу
 * переноса, то есть русскую фразу приходилось втискивать в границы английской.
 *
 * <p><b>Осторожность.</b> Определять «где тут проза, а где характеристики»
 * автоматически ненадёжно — проверено на корпусе, признаки путаются. Поэтому
 * абзац перекладывается ТОЛЬКО если для него есть готовый перевод в словаре.
 * Нет перевода — подсказка остаётся ровно такой, какой пришла, и сломать
 * нечего.
 *
 * <p>Ширину берём по САМОЙ ДЛИННОЙ строке ВСЕЙ подсказки — не одного абзаца.
 * Окно от этого не едет (такая ширина у него уже есть), зато короткий абзац
 * больше не зажимает русскую фразу в свои узкие рамки. Считали по абзацу —
 * «Стоимость: 18 монет» рассыпалось лесенкой на три строки под «Cost»/«18 Coins».
 */
public final class Paragraphs {

	/** Меньше двух строк — склеивать нечего. */
	private static final int MIN_LINES = 2;

	/**
	 * Строка-линия «--------------------------»: Hypixel рисует ею рамку
	 * вокруг перка министра БЕЗ пустых строк вокруг, и она склеивается с
	 * абзацем в один кусок (дамп 18.10, «Minister Finnegan»).
	 */
	private static final Pattern SEPARATOR = Pattern.compile("^-{5,}$");

	/** Строка состоит из одной линии — рамка, а не текст. */
	private static boolean separator(Component line) {
		return SEPARATOR.matcher(LegacyText.strip(line.getString()).trim()).matches();
	}

	/**
	 * Тот же кусок без линий по краям — или null, если резать нечего.
	 *
	 * <p>⚠️ Это ЗАПАСНОЙ ключ, а не замена: сперва спрашивается кусок целиком
	 * (в корпусе есть переводы с линиями в ключе — «Double Trouble», «GOATed»),
	 * и только без него — внутренность. Так перевод перка «Blooming Business»,
	 * купленный для меню мэра, находится и в подсказке министра, а линии
	 * остаются на месте. Копия признака — {@code make_paragraphs.trim_separators},
	 * сверяет {@code check_contract.py}.
	 */
	private static Run withoutSeparators(List<Component> lines, Run run) {
		int from = run.from();
		int to = run.to();
		while (from < to && separator(lines.get(from))) {
			from++;
		}
		while (to > from && separator(lines.get(to - 1))) {
			to--;
		}
		if ((from == run.from() && to == run.to()) || to - from < MIN_LINES) {
			return null;
		}
		return new Run(from, to);
	}

	/**
	 * Сколько разных цветов ещё считается «заголовок и описание».
	 * Больше — это разметка: таблица характеристик, список полей.
	 */
	private static final int MAX_HEADER_COLORS = 3;

	/** Запас в пикселях: без него последнее слово иногда не влезает. */
	private static final int WIDTH_SLACK = 2;

	/** Ширина, при которой строка не переносится: заголовок обязан остаться одной строкой. */
	private static final int ONE_LINE = 1 << 20;

	private Paragraphs() {
	}

	/** Кусок подсказки: подряд идущие непустые строки. */
	public record Run(int from, int to) {
		int size() {
			return to - from;
		}
	}

	/** Разбивает список строк на куски по пустым строкам. */
	public static List<Run> runs(List<Component> lines) {
		List<Run> found = new ArrayList<>();
		int start = -1;
		for (int i = 0; i < lines.size(); i++) {
			boolean blank = lines.get(i).getString().trim().isEmpty();
			if (blank) {
				if (start >= 0 && i - start >= MIN_LINES) {
					found.add(new Run(start, i));
				}
				start = -1;
			} else if (start < 0) {
				start = i;
			}
		}
		if (start >= 0 && lines.size() - start >= MIN_LINES) {
			found.add(new Run(start, lines.size()));
		}
		return found;
	}

	/**
	 * Ключ абзаца: строки, склеенные пробелом, без §-кодов.
	 *
	 * <p>Числа НЕ обобщаем: этим занимается сам {@link Translator} при поиске,
	 * и делать это дважды значило бы разойтись с ним в мелочах.
	 */
	public static String key(List<Component> lines, Run run) {
		StringBuilder text = new StringBuilder();
		for (int i = run.from(); i < run.to(); i++) {
			if (!text.isEmpty()) {
				text.append(' ');
			}
			text.append(LegacyText.strip(lines.get(i).getString()).trim());
		}
		return text.toString().trim();
	}

	/**
	 * Перекладывает переведённый абзац по строкам той же ширины.
	 *
	 * <p>⚠️ Цвета раздаются ПО КУСКАМ, а не заливаются цветом первой строки.
	 * Раньше ведущий код первой строки ставился в каждую новую, и подсказка
	 * питомца выходила такой: «§6Pursuit Повышает шанс поймать Trophy Fish
	 * ступеней GOLD и DIAMOND на 10%.» — всё золотое, подсветка чисел и
	 * названий пропала, заголовок слился с прозой. Теперь то, что уцелело
	 * в переводе дословно (число, процент, английское имя), красится своим
	 * прежним цветом, а остальное — цветом ТЕЛА абзаца ({@link ParagraphColors}).
	 *
	 * @param sample любая строка исходного абзаца — с неё берём базовый стиль
	 * @param source строки исходного абзаца целиком: из них берутся куски и цвета
	 */
	public static List<Component> wrap(String translated, int widthPx, Component sample,
			List<Component> source) {
		return wrapWith(translated, widthPx, sample, source, textWidth());
	}

	/**
	 * То же самое, но ширину строки СПРАШИВАЕТ, а не берёт у Minecraft.
	 *
	 * <p>⚠️ ЗАЧЕМ ВЫНЕСЕНО. Пока шрифт брался прямо здесь, весь абзацный путь
	 * нельзя было прогнать без игры: каждая часть по отдельности проверялась
	 * и давала верный цвет, а на экране цвет выходил чужой — то есть ошибка
	 * сидела в СВЯЗКЕ, и добраться до неё было нечем. Ровно так же когда-то
	 * развязали {@link ParagraphColors#wrap}: он принимает {@code ToWidth}
	 * и потому проверяем.
	 */
	public static List<Component> wrapWith(String translated, int widthPx, Component sample,
			List<Component> source, ParagraphColors.ToWidth widths) {
		return wrapWith(translated, widthPx, sample, source, widths, null);
	}

	/** То же, но цвет тела плоского куска известен точно (null — определить по частоте). */
	private static List<Component> wrapWith(String translated, int widthPx, Component sample,
			List<Component> source, ParagraphColors.ToWidth widths, Style knownBody) {
		Style style = dropHeadModifiers(styleOf(sample), source);

		// ⚠️ ПЕРЕВОД С РАЗМЕТКОЙ — самый точный путь, и он важнее всей механики ниже.
		//
		// Всё, что делает этот класс дальше, — попытка ВОССТАНОВИТЬ цвета, которых
		// в переводе нет: ключ абзаца строится из чистого текста (иначе словарь
		// не совпадёт), и купленные переводы тоже чистые. Отсюда потолок: цвет
		// возвращается только тем кускам, которые уцелели дословно, — числам
		// и английским именам, а переведённое слово подсветку теряет.
		//
		// Но если перевод несёт §-коды САМ, гадать не нужно вовсе: раскладываем
		// ровно по ним. Так уже устроены переводы чата из SkyHanni, и так же
		// будут выглядеть новые переводы абзацев, если переводить их с маркерами
		// цвета — тем же приёмом, каким уже прячутся иконки ({i1}, {i2}).
		if (LegacyText.hasCodes(translated)) {
			return wrapMarked(translated, widthPx, style, widths);
		}

		Map<String, Style> palette = new LinkedHashMap<>();
		List<ParagraphColors.Piece> pieces = piecesOf(source, style, palette);
		String body = knownBody == null
				? ParagraphColors.body(pieces) : knownBody.getColor().serialize();
		if (knownBody != null) {
			palette.putIfAbsent(body, style.withColor(knownBody.getColor()));
		}

		// Сперва цвета на весь абзац, и только потом перенос: иначе кусок,
		// разрезанный границей строки, не найдётся ни в одной половине.
		// Вместе с кусками отдаём и их переводы: цвет вернётся не только тому,
		// что уцелело дословно, но и переведённым словам, которые знает словарь.
		List<ParagraphColors.Piece> laid =
				ParagraphColors.layout(pieces, translated, body, aliases(pieces, body));
		Style bodyStyle = palette.getOrDefault(body, style);

		List<Component> out = new ArrayList<>();
		for (List<ParagraphColors.Piece> row
				: ParagraphColors.wrap(laid, widthPx + WIDTH_SLACK, widths)) {
			MutableComponent line = Component.empty().setStyle(bodyStyle);
			for (ParagraphColors.Piece piece : row) {
				line.append(Component.literal(piece.text())
						.setStyle(palette.getOrDefault(piece.color(), bodyStyle)));
			}
			out.add(line);
		}
		return out;
	}

	/**
	 * Как переведён каждый ПОДСВЕЧЕННЫЙ кусок — по нашему же словарю.
	 *
	 * <p>Это и есть ответ на «почему нельзя просто перенести цвета»: перенести
	 * можно, если знать, во что кусок превратился. Часть таких пар у нас уже
	 * есть — «Sea Creatures» → «морских существ» лежит в словаре, — и по ним
	 * цвет возвращается даже переведённому слову.
	 *
	 * <p>Спрашиваем ТОЛЬКО точный словарь ({@link Translator#lookup}), без
	 * правил и глоссария: правило может позвать само себя, а глоссарий вернёт
	 * полуфразу. Не нашлось — кусок просто останется цветом тела.
	 */
	private static Map<String, String> aliases(List<ParagraphColors.Piece> pieces, String body) {
		Map<String, String> out = new LinkedHashMap<>();
		for (ParagraphColors.Piece piece : pieces) {
			String core = piece.text().strip();
			if (core.length() < 3 || piece.color().equals(body) || out.containsKey(core)) {
				continue;
			}
			Translator.Match found = Translator.lookup(core, TextTranslator.SRC_ITEM_LORE, null);
			if (found != null && !found.text().isBlank()) {
				out.put(core, found.text());
			}
		}
		return out;
	}

	/**
	 * Раскладывает перевод, который САМ несёт §-коды: цвета берутся из него.
	 *
	 * <p>Ничего не угадываем и ничего не ищем в оригинале — разметка уже есть.
	 * Перенос идёт по словам, и цвет каждого куска переезжает на новую строку
	 * вместе с ним ({@link ParagraphColors#wrap}).
	 */
	private static List<Component> wrapMarked(String translated, int widthPx, Style base,
			ParagraphColors.ToWidth widths) {
		Map<String, Style> palette = new LinkedHashMap<>();
		List<ParagraphColors.Piece> pieces = new ArrayList<>();
		TextWalk.visit(LegacyText.parse(translated, base), (style, text) -> {
			if (!text.isEmpty()) {
				TextColor color = style.getColor();
				// ⚠️ Жирное слово цвета, который уже встречался, — ДРУГОЙ вид: по одному
				// цвету оно рисовалось обычным («§e§lПКМ» после «§eпредмет»).
				String name = (color == null ? "" : color.serialize())
						+ (style.isBold() ? "l" : "") + (style.isItalic() ? "o" : "")
						+ (style.isUnderlined() ? "n" : "") + (style.isStrikethrough() ? "m" : "")
						+ (style.isObfuscated() ? "k" : "");
				palette.putIfAbsent(name, style);
				pieces.add(new ParagraphColors.Piece(text, name));
			}
			return Optional.empty();
		}, base);

		List<Component> out = new ArrayList<>();
		for (List<ParagraphColors.Piece> row
				: ParagraphColors.wrap(pieces, widthPx + WIDTH_SLACK, widths)) {
			MutableComponent line = Component.empty().setStyle(base);
			for (ParagraphColors.Piece piece : row) {
				line.append(Component.literal(piece.text())
						.setStyle(palette.getOrDefault(piece.color(), base)));
			}
			out.add(line);
		}
		return out;
	}

	/**
	 * Заголовок абзаца отдельной строкой — или null, если отделять нельзя.
	 *
	 * <p>Признаки и обоснование — в {@link ParagraphColors#headerCut}. Здесь
	 * только сбор данных: цвет первой строки, цвет тела и то, как заголовок
	 * может выглядеть в переводе (сам по себе либо переведённый словарём).
	 *
	 * <p>Строку собираем ЗАНОВО, а не берём исходную: заголовок мог перевестись
	 * («Full Set Bonus:» -> «Бонус комплекта:»), и тогда на экране должен стоять
	 * перевод — но цветом оригинала.
	 */
	private static Component header(List<Component> lines, Run run, String translated,
			String origin, String item) {
		if (run.size() < 2) {
			return null;
		}
		Component made = headerByWords(lines, run, translated, origin, item);
		if (made == null) {
			made = bonusHead(lines.get(run.from()), translated, origin, item);
		}
		return made != null ? made : coloredHead(lines, run, translated);
	}

	/** Заголовок другого цвета, чем описание, — по строке СЕРВЕРА ({@link HeadLine#colored}). */
	private static Component coloredHead(List<Component> lines, Run run, String translated) {
		if (!LegacyText.hasCodes(translated)) {
			return null;
		}
		Component first = lines.get(run.from());
		Component second = lines.get(run.from() + 1);
		if (!HeadLine.colored(piecesOf(List.of(first), first.getStyle(), new LinkedHashMap<>()),
				piecesOf(List.of(second), second.getStyle(), new LinkedHashMap<>()),
				LegacyText.strip(second.getString()))) {
			return null;
		}
		int end = HeadLine.colorEnd(translated);
		return end <= 0 ? null : Component.literal(ParagraphColors.headWithSourceCodes(
						translated.substring(0, end), LegacyText.leadingCodes(first.getString())))
				.setStyle(firstPieceStyle(first));
	}

	/**
	 * Заголовок бонуса комплекта — по строке СЕРВЕРА, а не по совпадению переводов
	 * ({@link HeadLine}). Спрашиваем последним: где прежние признаки сработали,
	 * ничего не меняется.
	 */
	private static Component bonusHead(Component first, String translated, String origin, String item) {
		String line = LegacyText.strip(first.getString()).strip();
		if (!HeadLine.isBonus(line)) {
			return null;
		}
		int runs = 0;
		String previous = "gray";
		for (ParagraphColors.Piece piece : piecesOf(List.of(first), first.getStyle(), new LinkedHashMap<>())) {
			if (!piece.text().isBlank() && !piece.color().equals(previous)) {
				runs += piece.color().equals("gray") ? 0 : 1;
				previous = piece.color();
			}
		}
		Translator.Match own = Translator.lookup(line, origin, item);
		int end = HeadLine.end(translated, line, own == null ? null : own.text(), runs);
		if (end <= 0) {
			return null;
		}
		if (!LegacyText.hasCodes(translated)) {
			// кодов в переводе нет — цвета берём у самой строки: счётчик у неё бывает серым
			return wrap(translated.substring(0, end).strip(), ONE_LINE, first, List.of(first)).get(0);
		}
		return Component.literal(ParagraphColors.headWithSourceCodes(
						translated.substring(0, end), LegacyText.leadingCodes(first.getString())))
				.setStyle(firstPieceStyle(first));
	}

	/** Прежние признаки заголовка: совпадение со словарём и цвет. */
	private static Component headerByWords(List<Component> lines, Run run, String translated,
			String origin, String item) {
		Component first = lines.get(run.from());
		String head = LegacyText.strip(first.getString()).trim();
		if (head.isEmpty()) {
			return null;
		}
		List<String> variants = new ArrayList<>(2);
		variants.add(head);
		Translator.Match own = Translator.lookup(head, origin, item);
		if (own != null) {
			variants.add(own.text());
		}

		// ⚠️ У РАЗМЕЧЕННОГО перевода сравнивать текст бесполезно: он начинается
		// с §-кодов («§7§6Gold's Power§7 Повышает…»), а варианты чистые, и
		// startsWith не совпадёт НИКОГДА. Зато разметка уже сделала главное —
		// пометила заголовок своим цветом, значит граница известна точно.
		// Ровно та же развязка, что у приписки в конце (markedTailStart).
		if (LegacyText.hasCodes(translated)) {
			// ⚠️ Кандидатов НЕСКОЛЬКО: заголовок бывает двухцветным — имя
			// способности одним цветом, горячая клавиша другим
			// («§6Способность: Acupuncture§7 §e§lПКМ§7 Выпускает…»). Одна
			// позиция обрывала его на имени, сверка с переводом первой строки
			// не сходилась, и заголовок оставался слитым с описанием.
			// Какой кандидат верный, решает не длина, а СМЫСЛ — совпадение
			// с тем, что лежит в словаре.
			for (int end : ParagraphColors.markedHeadEnds(translated)) {
				Component made = headerAt(translated, end, variants, first);
				if (made != null) {
					return made;
				}
			}
			// ⚠️ У СЕРОГО заголовка кандидатов по цвету НЕТ ВОВСЕ, и это
			// не сбой разметки: «Growth V» Hypixel красит цветом ТЕЛА, значит
			// возврата к телу в переводе не будет — искать нечего.
			// («Aqua Affinity I» и «Protection V» синие, поэтому у них всё
			// работало, а «Growth V» и «Bank V» слипались с описанием —
			// это записано в граблях про цвет заголовков.)
			//
			// Тогда работает признак ПО ТЕКСТУ: перевод начинается с заголовка
			// дословно либо с его перевода из словаря. Имена зачарований мы
			// не переводим, поэтому для них он совпадает всегда.
			return headerByText(translated, variants, first);
		}

		Map<String, Style> palette = new LinkedHashMap<>();
		List<ParagraphColors.Piece> pieces = piecesOf(
				new ArrayList<>(lines.subList(run.from(), run.to())), first.getStyle(), palette);
		String body = ParagraphColors.body(pieces);
		return headerPlain(translated, variants, first, body);
	}

	/**
	 * Заголовок по ТЕКСТУ — для случая, когда цветом он не выделен.
	 *
	 * <p>Ищем в размеченном переводе начало, которое после снятия §-кодов
	 * совпадает с переводом первой строки. Режем сразу за ним, пропуская коды:
	 * иначе следующий кусок остался бы без своего цвета.
	 *
	 * <p>⚠️ Признак СТРОГИЙ: совпадение с тем, что лежит в словаре. Проза
	 * так не отрезается — у неё перевода первой строки нет, и вариантов
	 * для сверки не будет.
	 */
	private static Component headerByText(String translated, List<String> variants,
			Component first) {
		String plain = LegacyText.strip(translated);
		for (String variant : variants) {
			if (variant == null || variant.isBlank()) {
				continue;
			}
			String want = variant.strip();
			if (!sameText(plain.strip().startsWith(want) ? want : "", want)) {
				continue;
			}
			// переводим позицию из чистого текста в размеченный: считаем
			// столько же ЗНАЧИМЫХ символов, пропуская коды
			int seen = 0;
			int at = 0;
			while (at < translated.length() && seen < want.length()) {
				if (translated.charAt(at) == ChatFormatting.PREFIX_CODE && at + 1 < translated.length()) {
					at += 2;
					continue;
				}
				at++;
				seen++;
			}
			if (seen < want.length()) {
				continue;
			}
			// ⚠️ И здесь цвет из ОРИГИНАЛА: это путь для СЕРОГО заголовка,
			// где кандидатов по цвету нет вовсе, — а разметка перевода всё
			// равно несёт цвет того предмета, с которого её снимали.
			return Component.literal(ParagraphColors.headWithSourceCodes(
							translated.substring(0, at),
							LegacyText.leadingCodes(first.getString())))
					.setStyle(firstPieceStyle(first));
		}
		return null;
	}

	/**
	 * Один кандидат на заголовок: годится ли он.
	 *
	 * <p>⚠️ Пробелы сравниваем МЯГКО. В словаре лежит «Способность: Acupuncture
	 * &nbsp;ПКМ» с двойным пробелом (так шлёт Hypixel), а разметка ставит между
	 * кусками один. Строгая сверка знак в знак не сходилась НИ РАЗУ — та же
	 * грабля, что при разметке цветом, где схлопнутый пробел браковал половину
	 * пачки.
	 */
	private static Component headerAt(String translated, int end, List<String> variants,
			Component first) {
		if (end <= 0) {
			return null;
		}
		// ⚠️ Заголовок обязан быть СОРАЗМЕРЕН первой строке оригинала.
		//
		// Разметка красит не только заголовки: у прозы бывает покрашена первая
		// ФРАЗА целиком («§7§aТы подбираешь ящики на {n}% быстрее§7. §aТы строишь
		// баллисту…»), и по одному цвету её от заголовка не отличить — точка
		// уезжала в начало следующей строки. А вот совпадение с ПЕРВОЙ СТРОКОЙ
		// оригинала (или её переводом из словаря) отличает точно: у прозы такого
		// перевода нет.
		String cutText = LegacyText.strip(translated.substring(0, end)).trim();
		for (String variant : variants) {
			if (variant == null || variant.isBlank()) {
				continue;
			}
			if (sameText(cutText, variant)) {
				// ⚠️ Цвет заголовка берём У ОРИГИНАЛА: у Hypixel он бывает
				// ДАННЫМИ («§8Tiered Bonus (0/4)» против «§6… (2/2)»), а
				// разметка перевода помнит цвет чужого предмета.
				return Component.literal(ParagraphColors.headWithSourceCodes(
								translated.substring(0, end),
								LegacyText.leadingCodes(first.getString())))
						.setStyle(firstPieceStyle(first));
			}
			if (countedHead(cutText, variant)) {
				// ⚠️ Счётчик ДОБИРАЕМ в заголовок, а не оставляем описанию.
				//
				// Hypixel красит «(0/4)» цветом ТЕЛА, поэтому возврат к нему
				// приходится ПЕРЕД счётчиком — а на экране счётчик стоит
				// на строке заголовка. Отрезав по цвету, мы уносили его вниз
				// вместе с описанием: «Бонус полного комплекта: Shadow
				// Assassin» / «(0/4) Даёт +1❁ к силе…». Расширяем рез до конца
				// той части, что совпала с построчным переводом.
				int wider = tailEnd(translated, end, cutText, variant);
				return Component.literal(ParagraphColors.headWithSourceCodes(
								translated.substring(0, wider),
								LegacyText.leadingCodes(first.getString())))
						.setStyle(firstPieceStyle(first));
			}
		}
		return null;
	}

	/**
	 * Куда сдвинуть рез, чтобы забрать счётчик: конец хвоста в переводе.
	 *
	 * <p>Хвост берём из построчного перевода ({@code variant}) — то, что идёт
	 * после совпавшего заголовка, — и ищем его конец в размеченной строке,
	 * пропуская §-коды. Не нашли — оставляем прежний рез: лучше заголовок
	 * без счётчика, чем съеденное описание.
	 */
	private static int tailEnd(String translated, int end, String cutText, String variant) {
		String head = cutText.trim().replaceAll("\\s+", " ");
		String whole = variant.trim().replaceAll("\\s+", " ");
		if (!whole.startsWith(head)) {
			return end;
		}
		String tail = whole.substring(head.length()).trim();
		if (tail.isEmpty()) {
			return end;
		}
		// идём по переводу с позиции реза, сверяя знаки хвоста и пропуская коды
		int at = end;
		int matched = 0;
		while (at < translated.length() && matched < tail.length()) {
			char symbol = translated.charAt(at);
			if (symbol == '§' && at + 1 < translated.length()) {
				at += 2;
				continue;
			}
			char want = tail.charAt(matched);
			if (symbol == want) {
				matched++;
				at++;
				continue;
			}
			if (Character.isWhitespace(symbol)) {
				at++;
				continue;
			}
			if (Character.isWhitespace(want)) {
				matched++;
				continue;
			}
			return end;
		}
		return matched == tail.length() ? at : end;
	}

	/**
	 * Заголовок со СЧЁТЧИКОМ, который Hypixel красит цветом ТЕЛА.
	 *
	 * <p>«§6Full Set Bonus: True Dwarf §7(2/4)» — имя золотое, счётчик серый.
	 * Разметка перевода повторяет это, поэтому вырезается «Бонус полного
	 * комплекта: True Dwarf» БЕЗ счётчика, а построчный перевод строки идёт
	 * со счётчиком: «…True Dwarf (2/4)». Строгая сверка не сходилась, резка
	 * отменялась, и заголовок слипался с описанием — на экране «Бонус полного
	 * комплекта: True Dwarf (2/4) Даёт +50…».
	 *
	 * <p>⚠️ Ослабление УЗКОЕ и намеренно: принимаем префикс, только если
	 * остаток НЕ СОДЕРЖИТ БУКВ — то есть это счётчик, скобки или число.
	 * У прозы хвост всегда со словами, и она по-прежнему не режется.
	 */
	private static boolean countedHead(String cutText, String variant) {
		String head = cutText.trim().replaceAll("\\s+", " ");
		String whole = variant.trim().replaceAll("\\s+", " ");
		if (head.isEmpty() || head.length() >= whole.length() || !whole.startsWith(head)) {
			return false;
		}
		// ⚠️ Дырки убираем ДО проверки на буквы: в «({n}/{n})» стоит латинская
		// «n», и без этого остаток считался словом, а заголовок не резался.
		// Первая версия правки на этом и споткнулась — счётчик со ЗНАЧЕНИЕМ
		// («(2/4)») резался, а с ДЫРКОЙ («({n}/{n})») нет, хотя это одна
		// и та же строка до и после подстановки чисел.
		String tail = whole.substring(head.length()).replaceAll("\\{[ns]\\}", "");
		for (int i = 0; i < tail.length(); i++) {
			if (Character.isLetter(tail.charAt(i))) {
				return false;
			}
		}
		return true;
	}

	/** Пробелы схлопнуты: «Acupuncture  ПКМ» и «Acupuncture ПКМ» — одно и то же. */
	private static boolean sameText(String left, String right) {
		return left.trim().replaceAll("\s+", " ")
				.equals(right.trim().replaceAll("\s+", " "));
	}

	/**
	 * Заголовок у НЕразмеченного перевода — прежний путь по цвету и тексту.
	 */
	private static Component headerPlain(String translated, List<String> variants,
			Component first, String body) {
		int cut = ParagraphColors.headerCut(leadingColor(first), body, translated, variants);
		if (cut <= 0) {
			return null;
		}
		return Component.literal(translated.strip().substring(0, cut)).setStyle(firstPieceStyle(first));
	}

	/** Числа и подстановки в скелете строки — всё это «одно и то же место». */
	private static final Pattern SHAPE_NUMBER = Pattern.compile("\\{[ns]\\}|\\d[\\d,.]*");

	/** Слово в скелете: любое, лишь бы стояло на том же месте. */
	private static final Pattern SHAPE_WORD = Pattern.compile("[\\p{L}][\\p{L}'-]*");

	/**
	 * Форма строки: «47.4% ○ 652,431 votes | Diana» -> «#% ○ # W | W».
	 *
	 * <p>Смысл в том, чтобы РАЗНЫЕ строки одной таблицы дали ОДИН скелет:
	 * содержимое у них своё, а расстановка чисел и слов общая.
	 */
	private static String shapeOf(String line) {
		String text = SHAPE_NUMBER.matcher(LegacyText.strip(line).trim()).replaceAll("#");
		text = SHAPE_WORD.matcher(text).replaceAll("W");
		return text.replaceAll("\\s+", " ");
	}

	/**
	 * Похож ли кусок на ТАБЛИЦУ: три и более строк одной формы.
	 *
	 * <p>Порог держим высоким нарочно. Две одинаковые строки бывают и в прозе
	 * («Даёт +5 к силе.» / «Даёт +5 к защите.»), а вот три подряд — это уже
	 * столбцы. Плюс требуем, чтобы такая форма покрывала больше половины
	 * куска: иначе одна случайная пара утащила бы весь абзац.
	 *
	 * <p>⚠️ В скелете обязано быть ЧИСЛО. Без этого условия под правило попала
	 * бы обычная проза с одинаковым началом предложений, а таблицы без чисел
	 * в игре не встречаются — колонка всегда что-то считает.
	 */
	private static boolean looksLikeTable(List<Component> lines, Run run) {
		Map<String, Integer> shapes = new LinkedHashMap<>();
		int rows = 0;
		for (int i = run.from(); i < run.to(); i++) {
			String text = LegacyText.strip(lines.get(i).getString()).trim();
			if (text.isEmpty()) {
				continue;
			}
			rows++;
			shapes.merge(shapeOf(text), 1, Integer::sum);
		}
		if (rows < 3) {
			return false;
		}
		for (Map.Entry<String, Integer> shape : shapes.entrySet()) {
			if (shape.getValue() >= 3 && shape.getValue() * 10 >= rows * 6
					&& shape.getKey().indexOf('#') >= 0) {
				return true;
			}
		}
		return false;
	}

	/**
	 * Строка-заголовок зачарования: «Growth V», «Aqua Affinity I», «Bank V».
	 *
	 * <p>⚠️ Признак чисто механический — имя и римский уровень, БЕЗ ничего больше.
	 * Одиночную такую строку от имени предмета не отличить («Sharpness I» против
	 * «Sheep Minion I»), и в проекте это уже записано в граблях. Спасает то, что
	 * заголовок засчитывается только при ДВУХ И БОЛЕЕ таких строках в одном абзаце:
	 * у имени предмета такой формы не бывает, оно в абзаце одно и стоит первым.
	 *
	 * <p>Проверено на корпусе: под признак попали 47 разных строк в 43 абзацах,
	 * и все 47 — настоящие зачарования, ни одного ложного.
	 *
	 * <p>⚠️ За уровнем бывает СЧЁТЧИК: «Compact VII 103,406», «Champion IX 2.7M» —
	 * сколько набито до следующей ступени (25.12). Без него в признаке такое
	 * зачарование приклеивалось к предыдущему («Flowstate III … Compact VII …» —
	 * один ключ, перевода у него нет), а стоя первым не становилось секцией вовсе.
	 * Замер по блокам игроков: 9 257 показов, имён всего шесть (Compact, Cultivating,
	 * Expertise, Hecatomb, Champion, Toxophilite), и все — зачарования.
	 */
	private static final Pattern ENCHANT_HEAD =
			Pattern.compile("^([A-Z][A-Za-z' -]*)\\s[IVXLC]+(?: [\\d,.]+[kM]?)?$");

	/**
	 * Строка — заголовок зачарования?
	 *
	 * <p><b>Сперва спрашиваем ДАННЫЕ, а признак по форме оставляем запасным.</b>
	 * Hypixel кладёт в NBT предмета готовый список: {@code enchantments:
	 * {bane_of_arthropods:6, champion:10, sharpness:7}} — имена каноничные,
	 * уровни числами. Это факт от сервера, а не догадка по виду текста.
	 *
	 * <p>⚠️ Зачем это понадобилось. Признак «имя + римский уровень» ловит
	 * КОЛЛЕКЦИИ: «Ice IV», «Mushroom II», ступени миньонов и уровни выглядят
	 * ровно так же. В граблях записано, чем это кончилось — 179 абзацев разом
	 * потеряли соответствие, правку откатили, и там же сказано: «чинить надо
	 * с другой стороны». Вот она: у коллекции нет `enchantments`, и по данным
	 * она не пройдёт никогда.
	 *
	 * <p>⚠️ <b>Данные ДОБАВЛЯЮТ уверенности, но не отнимают её.</b> Пустой
	 * список НЕ означает «заголовков нет»: у 76 предметов из 87 собранных
	 * {@code enchantments} отсутствует вовсе, и трактуй мы это как запрет —
	 * любой предмет, чьи зачарования сервер не положил в NBT, перестал бы
	 * резаться на секции. Это регресс, а выигрыш недоказан: прежний признак
	 * на корпусе дал 47 попаданий из 47 без единого ложного.
	 *
	 * <p>Поэтому список работает как ФИЛЬТР и только когда он не пуст: если
	 * сервер перечислил зачарования предмета, то строка «Raw Mutton VIII»
	 * среди них не значится и заголовком не будет. Замер по живому дампу:
	 * строк вида «Имя IV», которые зачарованиями НЕ являются, — 1340
	 * (коллекции «Melon Slice VII», уровни «Farming Level XXIV», истребители
	 * «Revenant Horror III», эссенции). Прежний признак принимал их все.
	 *
	 * <p>⚠️ Сравниваем по БУКВАМ, без регистра и разделителей: в NBT лежит
	 * {@code bane_of_arthropods}, на экране «Bane of Arthropods VI», а
	 * {@code ULTIMATE_CHIMERA} показывается как «Ultimate Chimera V». Проверено
	 * на живых данных: из 44 имён в NBT сошлись с экраном все, что вообще
	 * встречались отдельными строками.
	 */
	private static boolean enchantHead(String line) {
		Matcher head = ENCHANT_HEAD.matcher(line);
		if (line.isEmpty() || !head.matches()) {
			return false;
		}
		Set<String> known = ENCHANTS.get();
		if (known == null || known.isEmpty()) {
			return true;
		}
		// ⚠️ Спрашиваем TermMatch.serverKnows, а не known.contains: сервер
		// пишет УЛЬТИМАТИВНЫЕ зачарования с префиксом («ultimate_wisdom»
		// против экранного «Wisdom II»), и прямая сверка их не находит.
		//
		// Игрок прислал нагрудник, где «Wisdom II» с описанием остались
		// английскими посреди переведённого блока: заголовком строка не
		// признавалась, секция не вырезалась, и КУПЛЕННЫЙ перевод —
		// он лежит в 96-paragraphs.json — не спрашивался ни разу.
		//
		// ⚠️ Это ТРЕТИЙ раз, когда правило про префикс доводят до одного места
		// и забывают про другое: сперва сверка словарей, потом справка по Alt,
		// теперь резка на секции. Признак живёт в TermMatch — звать надо его,
		// а не писать проверку заново.
		return TermMatch.serverKnows(known, bareName(head.group(1)));
	}

	/** Имя без регистра и разделителей: «Bane of Arthropods» -> «baneofarthropods». */
	public static String bareName(String name) {
		StringBuilder out = new StringBuilder(name.length());
		for (int i = 0; i < name.length(); i++) {
			char symbol = name.charAt(i);
			if (Character.isLetterOrDigit(symbol)) {
				out.append(Character.toLowerCase(symbol));
			}
		}
		return out.toString();
	}

	/**
	 * Перевод абзаца ПО ОТДЕЛЬНЫМ ЗАЧАРОВАНИЯМ — запасной путь, когда целого нет.
	 *
	 * <p><b>Зачем.</b> Абзац зачарований склеивается из НАБОРА, который стоит
	 * на предмете: «Bank V + Aqua Affinity I + Growth V + Protection V» — один
	 * ключ, а «Bank V + Growth VI + Protection VI + Rejuvenate V» — уже другой.
	 * Наборов столько, сколько игроки собрали, то есть ключ у каждого предмета
	 * почти свой. Покупать перевод на каждую комбинацию — путь без дна: корпус
	 * растёт бесконечно, а на экране всё равно английский, потому что именно
	 * этого набора мы ещё не видели.
	 *
	 * <p><b>Почему это ничего не стоит.</b> Переводы ОТДЕЛЬНЫХ зачарований уже
	 * куплены и лежат в корпусе своими абзацами: «Growth VI Grants +{n} ❤
	 * Health.», «Protection VI Grants +{n} ❈ Defense.» и так далее. Значит любую
	 * комбинацию можно собрать из готовых кусков, не заплатив ни разу.
	 *
	 * <p>⚠️ Путь именно ЗАПАСНОЙ: сюда попадаем только когда перевода всего
	 * абзаца нет. Пока он есть — работает как раньше, и 6128 оплаченных
	 * переводов ничего не теряют. Ключ каждой секции строится тем же
	 * {@link #key}, что и ключ абзаца, поэтому совпадает с корпусом без правок.
	 *
	 * <p>⚠️ Секция, для которой перевода нет, остаётся КАК ПРИШЛА — построчному
	 * проходу. В {@code made} идут только ГОТОВЫЕ строки (25.12): раньше туда
	 * попадал весь кусок, и построчный проход пропускал чужие строки. Стоило у
	 * предмета перевестись одному зачарованию, как соседние оставались английскими
	 * при готовом переводе («Heal 7.2❤ every time you hit a mob.»), а в сбор
	 * непереведённого не попадали. Замер по блокам игроков: 16 566 показов строк.
	 *
	 * <p>Ряды внутри секции — по записи {@link RowLayout}: пункты «ℏ …» и приписку
	 * «(0.5s Cooldown)» сервер ставит своими строками, а склейка сливала их в прозу.
	 *
	 * @param made сюда кладутся переведённые строки; оставленные серверу — нет
	 * @return строки куска или null, если перевести нечего
	 */
	private static List<Component> bySections(List<Component> lines, Run run,
			String origin, String item, int widthPx, Set<Component> made) {
		List<Integer> heads = new ArrayList<>();
		for (int i = run.from(); i < run.to(); i++) {
			String line = LegacyText.strip(lines.get(i).getString()).trim();
			if (enchantHead(line)) {
				heads.add(i);
			}
		}
		if (heads.size() < 2) {
			return null;
		}

		List<Component> out = new ArrayList<>();
		List<Component> fresh = new ArrayList<>();
		// Текст до первого заголовка — характеристики, а бывает и описание самой вещи.
		inParts(lines, new Run(run.from(), heads.get(0)), origin, item, widthPx, out, fresh);
		for (int h = 0; h < heads.size(); h++) {
			int from = heads.get(h);
			int to = h + 1 < heads.size() ? heads.get(h + 1) : run.to();
			Run part = new Run(from, to);
			String key = key(lines, part);
			Translator.Match found = key.isEmpty()
					? null : Translator.lookupParagraph(key, origin, item);
			List<Component> rows = rowed(lines, part, key, origin,
					found == null ? null : found.text(), widthPx, fresh);
			if (rows != null) {
				out.addAll(rows);
				continue;
			}
			if (found == null) {
				// у последнего зачарования в секцию попадает всё, что стоит ниже него
				inParts(lines, part, origin, item, widthPx, out, fresh);
				continue;
			}
			List<Component> source = new ArrayList<>(lines.subList(from, to));
			// Заголовок — своей строкой, как его прислал Hypixel; остальное переносим.
			String text = found.text();
			Component headLine = header(lines, part, text, origin, item);
			if (headLine != null) {
				out.add(headLine);
				fresh.add(headLine);
				text = restBody(text, headLine.getString());
			}
			if (!text.isBlank()) {
				List<Component> wrapped =
						ServerColors.keep(source, wrap(text, widthPx, lines.get(from), source));
				out.addAll(wrapped);
				fresh.addAll(wrapped);
			}
		}
		made.addAll(fresh);
		return fresh.isEmpty() ? null : out;
	}

	/**
	 * Абзац из нескольких зачарований — каждое своей строкой, как у Hypixel.
	 *
	 * <p>Обоснование и замеры — в {@link ParagraphColors#sections}. Здесь только
	 * сбор данных: какие строки абзаца являются заголовками, как каждый может
	 * выглядеть в переводе и каким стилем его красить.
	 *
	 * <p>⚠️ Цвет заголовка берём У ЕГО СТРОКИ, а не общий. В живом дампе
	 * «Aqua Affinity I» и «Protection V» синие, а «Bank V» и «Growth V» —
	 * СЕРЫЕ, как описания. То есть цветом заголовки не опознать и одним цветом
	 * их красить нельзя: надо отдать каждому стиль его собственной строки.
	 *
	 * @param headTaken первую строку уже забрал {@link #header} — второй раз её
	 *                  в заголовки не берём
	 * @return готовые строки или null, если это не абзац зачарований
	 */
	private static List<Component> sectioned(List<Component> lines, Run run, String text,
			String origin, String item, int widthPx, List<Component> original,
			boolean headTaken) {
		List<Component> heads = new ArrayList<>();
		List<List<String>> variants = new ArrayList<>();
		int first = run.from() + (headTaken ? 1 : 0);
		int total = 0;
		for (int i = run.from(); i < run.to(); i++) {
			String line = LegacyText.strip(lines.get(i).getString()).trim();
			if (!enchantHead(line)) {
				continue;
			}
			total++;
			if (i < first) {
				// этот заголовок уже вырезал header — второй раз не берём
				continue;
			}
			List<String> group = new ArrayList<>(2);
			group.add(line);
			Translator.Match own = Translator.lookup(line, origin, item);
			if (own != null) {
				group.add(own.text());
			}
			heads.add(lines.get(i));
			variants.add(group);
		}
		// ⚠️ Признак «это абзац ЗАЧАРОВАНИЙ» — не меньше двух заголовков — считаем
		// по ВСЕМУ абзацу, а режем только то, что осталось после header.
		//
		// Раньше порог стоял на списке ПОСЛЕ вычета забранного заголовка, и абзац
		// ровно из двух зачарований не резался вовсе: первое («Growth V») вставало
		// своей строкой, второе («Защита V») слипалось с описанием предыдущего —
		// «Даёт +75 ❤ к здоровью. Защита V Даёт +20 ❈ к защите.» На экране это
		// худший из видов: половина абзаца разложена верно, половина сплошняком,
		// и выглядит как случайный сбой.
		//
		// Ослабить сам признак нельзя: одиночная строка «Sharpness I» неотличима
		// от имени предмета «Sheep Minion I» — это записанная грабля, и правка
		// по ней уже стоила проекту 179 абзацев.
		if (total < 2 || heads.isEmpty()) {
			return null;
		}

		List<ParagraphColors.Section> found = ParagraphColors.sections(text, variants);
		// ⚠️ Порог найденных секций оставляем прежним там, где header ничего
		// не забирал: старый путь не меняется вовсе. А когда заголовок уже
		// отрезан, одной секции достаточно — их и осталось столько.
		if (found.size() < (headTaken ? 1 : 2)) {
			return null;
		}

		List<Component> out = new ArrayList<>();
		// Хвост описания, оставшийся ПЕРЕД первым найденным заголовком: он
		// принадлежит предыдущему зачарованию (или вступлению абзаца).
		int firstAt = found.get(0).at();
		if (firstAt > 0) {
			String intro = text.substring(0, firstAt).strip();
			if (!intro.isEmpty()) {
				out.addAll(wrap(intro, widthPx, lines.get(run.from()), original));
			}
		}
		for (int i = 0; i < found.size(); i++) {
			ParagraphColors.Section part = found.get(i);
			int bodyFrom = part.at() + part.length();
			int bodyTo = i + 1 < found.size() ? found.get(i + 1).at() : text.length();
			if (bodyFrom > text.length()) {
				break;
			}
			// ⚠️ Коды из имени снимаем: цвет его даёт строка сервера, а «§9…§7» внутри
			// литерала перебил бы его цветом чужого предмета.
			out.add(Component.literal(LegacyText.strip(
					text.substring(part.at(), Math.min(bodyFrom, text.length()))).strip())
					.setStyle(styleOf(heads.get(i))));
			if (bodyTo > bodyFrom) {
				String body = text.substring(bodyFrom, Math.min(bodyTo, text.length())).strip();
				if (!body.isEmpty()) {
					out.addAll(wrapPart(body, ParagraphColors.activeCode(text, bodyFrom), widthPx,
							heads.get(i), below(lines, run, heads, i), original));
				}
			}
		}
		return out.isEmpty() ? null : out;
	}

	/**
	 * ПРИМЕЧАНИЕ в конце абзаца — своей строкой, как его прислал Hypixel.
	 *
	 * <p>«§8The pet must be visible to apply the item!» стоит последней строкой
	 * под описанием и пустой строкой от него не отделено — значит для нас это
	 * тот же абзац. После склейки приписка втекала в текст сплошняком, и пауза,
	 * которую делал Hypixel, пропадала.
	 *
	 * <p>Режем уже НАЙДЕННЫЙ перевод, поэтому ключ не меняется. Признаки те же,
	 * что у заголовка: цвет отличается от тела и перевод кончается припиской.
	 */
	private static int footerStart(List<Component> lines, Run run, String translated,
			String origin, String item) {
		if (run.size() < 2) {
			return -1;
		}
		Component last = lines.get(run.to() - 1);
		String tail = LegacyText.strip(last.getString()).trim();
		if (tail.isEmpty()) {
			return -1;
		}
		List<String> variants = new ArrayList<>(2);
		variants.add(tail);
		Translator.Match own = Translator.lookup(tail, origin, item);
		if (own != null) {
			variants.add(own.text());
		}

		Map<String, Style> palette = new LinkedHashMap<>();
		List<ParagraphColors.Piece> pieces = piecesOf(
				new ArrayList<>(lines.subList(run.from(), run.to())),
				lines.get(run.from()).getStyle(), palette);
		String body = ParagraphColors.body(pieces);

		// ⚠️ РАЗМЕЧЕННЫЙ перевод режем по его же кодам, а не по тексту.
		//
		// Сравнение с вариантами тут не работает: перевод несёт §-коды
		// («…в любое время! §8Питомец должен быть виден…§7»), а варианты чистые,
		// и хвост не совпадает никогда. Зато разметка уже сделала главное —
		// пометила приписку своим цветом. Но цветом выделен и конец ОБЫЧНОЙ
		// фразы («…шанс поймать §3морских существ§7.»), и до 24.12 он уезжал
		// отдельной строкой: 560 резов из 922 стояли посреди предложения.
		if (LegacyText.hasCodes(translated)) {
			return markedTailStart(lines, run, translated);
		}

		int cut = ParagraphColors.footerCut(leadingColor(last), body, translated, variants);
		if (cut <= 0 || cut >= translated.strip().length()) {
			return -1;
		}
		return notAfterLabel(translated, translated.strip().length() - cut);
	}
	/**
	 * Отменяет рез приписки, если перед ним стоит ПОДПИСЬ.
	 *
	 * <p>⚠️⚠️ ЗАЧЕМ. Признак приписки — «хвост иного цвета до конца строки», —
	 * и у пары «подпись: значение» под него подходит САМО ЗНАЧЕНИЕ: Hypixel
	 * красит его отдельно всегда. Значение отрывалось от своей подписи
	 * и уезжало вниз:
	 * <pre>
	 *   Hypixel:   «Collection: Potato VI»   одной строкой
	 *   на экране: «Коллекция:» / «Potato VI»
	 * </pre>
	 * Подпись без значения не значит ничего, поэтому такой рез отменяем вовсе.
	 *
	 * <p>⚠️ Признак берём ТОТ ЖЕ, что уже стоит в переносе строк
	 * ({@link ParagraphColors#endsWithLabel}): двоеточие в конце слова. Своя
	 * копия разошлась бы при первой правке — в этом проекте так уже расходились
	 * знаки списка и алгоритм ключа абзаца.
	 *
	 * <p>⚠️ Настоящую приписку это не задевает: перед ней стоит конец
	 * предложения («…в любое время! §8Питомец должен быть виден»), а не
	 * двоеточие.
	 */
	private static int notAfterLabel(String translated, int at) {
		if (at <= 0) {
			return at;
		}
		String before = LegacyText.strip(translated.substring(0, at)).stripTrailing();
		return ParagraphColors.endsWithLabel(before) ? -1 : at;
	}

	/**
	 * Где кончается ЗАГОЛОВОК в размеченном переводе — или -1.
	 *
	 * <p>Зеркало {@link ParagraphColors#markedTail}: разметка ставит первым кодом цвет
	 * ТЕЛА, а заголовок помечает своим. Значит заголовок — это первый кусок
	 * иного цвета, и кончается он там, где цвет возвращается к телу.
	 *
	 * <p>⚠️ Возвращаем ПОЗИЦИЮ в строке, а не длину текста: в размеченной
	 * строке заголовок занимает больше знаков, чем его текст, — вместе
	 * с §-кодами. На этом уже обожглись с припиской: вычитая длину текста,
	 * получали хвост от последнего слова отдельной строкой.
	 */
	private static int markedHeadEnd(String translated) {
		// Логика живёт в ParagraphColors — там чистая логика без Minecraft,
		// и её можно прогнать настоящей Java БЕЗ игры (check_headers.py).
		// Пока правило сидело здесь, проверить его было нечем, и съехавший
		// заголовок находил игрок глазами на скриншоте.
		return ParagraphColors.markedHeadEnd(translated);
	}

	/** Знак препинания, с которого начался остаток после заголовка (перед ним бывают §-коды). */
	private static final Pattern STRAY_MARK = Pattern.compile("^((?:§.)*)([!?.…])(?=\\s|§|$)");

	/**
	 * Отрезает заголовок и возвращает остаток; заголовок кладёт в {@code out}.
	 *
	 * <p>⚠️ Построчный перевод заголовка бывает без «!», а в абзаце он с ним:
	 * «ПКМ — открыть банк» отрезалось, а «!» вставал отдельной строкой или
	 * прилипал к началу следующей. Знак отдаём заголовку.
	 */
	private static String takeHeader(List<Component> out, Component headLine, String text) {
		String rest = restBody(text, headLine.getString());
		java.util.regex.Matcher stray = STRAY_MARK.matcher(rest);
		if (stray.find()) {
			out.add(Component.empty().append(headLine)
					.append(Component.literal(stray.group(2)).setStyle(styleOf(headLine))));
			return (stray.group(1) + rest.substring(stray.end())).strip();
		}
		out.add(headLine);
		return rest;
	}

	/**
	 * Где в РАЗМЕЧЕННОМ переводе начинается приписка. Логика — в
	 * {@link ParagraphColors#markedTail}, здесь только данные оригинала: прислал ли
	 * Hypixel последнюю строку отдельной НАМЕРЕННО и с какого знака она начинается.
	 *
	 * <p>⚠️ Намеренно — это не «последняя строка другого цвета»: цветной конец фразы
	 * («…chance to catch / §cSea Creatures») переносится по ширине и тоже оказывается
	 * последней строкой. Поэтому спрашиваем ещё, почему кончилась предыдущая: концом
	 * предложения, двоеточием, либо раньше ширины — следующее слово в неё помещалось.
	 */
	private static int markedTailStart(List<Component> lines, Run run, String translated) {
		Component last = lines.get(run.to() - 1);
		Component before = lines.get(run.to() - 2);
		String tail = LegacyText.strip(last.getString()).trim();
		String above = LegacyText.strip(before.getString()).trim();
		String mark = markersOf(lines, new Run(run.to() - 1, run.to())).get(0);

		String color = leadingColor(before);
		// Строка над ней начата НЕ цветом прозы — это значение («150 Bingo Points» /
		// «Bingo Ring»), а не фраза, которую перенесли по ширине.
		boolean own = !mark.isEmpty() || above.endsWith(":") || ParagraphColors.endsSentence(above)
				|| !(color.isEmpty() || color.equals("gray") || color.equals("dark_gray")
						|| color.equals("white"));
		if (!own) {
			ParagraphColors.ToWidth text = textWidth();
			int widest = 0;
			for (int i = run.from(); i < run.to(); i++) {
				widest = Math.max(widest, text.of(LegacyText.strip(lines.get(i).getString()).trim()));
			}
			own = text.of(above + " " + tail.split("\\s+", 2)[0]) <= widest;
		}
		// Сколько цветных кусков в последней строке: «Coal» + «x10» — два, и рез
		// обязан встать перед обоими, а не перед счётчиком.
		int runs = 0;
		if (own) {
			String previous = null;
			for (ParagraphColors.Piece piece : piecesOf(List.of(last), last.getStyle(), new LinkedHashMap<>())) {
				// сам знак пункта («- ») красят цветом тела — он не в счёт
				if (piece.text().trim().equals(mark)) {
					continue;
				}
				// серое в последней строке — это проза («Gain §b+30% Ferocity»), а не приписка
				if (piece.color().equals(color) || piece.color().equals("gray")) {
					runs = 0;
					break;
				}
				if (!piece.color().equals(previous)) {
					runs++;
				}
				previous = piece.color();
			}
		}
		int at = ParagraphColors.markedTail(translated, runs, mark);
		// знак пункта — уже своя строка: подпись перед ним («Применено к:») рез не отменяет
		return at > 0 && !mark.isEmpty()
				&& LegacyText.strip(translated.substring(at)).stripLeading().startsWith(mark + " ")
				? at : notAfterLabel(translated, at);
	}

	/**
	 * Записывает раскраску абзаца в дамп — набор случаев для проверки без игры.
	 *
	 * <p>Это ровно тот приём, что уже спас правило склейки: логика вынесена
	 * в класс без Minecraft ({@link ParagraphColors}), а живые случаи копятся
	 * в дампе, и {@code tools/check_paragraph_colors.py} прогоняет по ним ту же
	 * логику ДО сборки. Без записи проверять было бы нечего: цвет живёт стилями
	 * компонента и в обычный дамп не попадает.
	 */
	private static void noteColors(String key, List<Component> original, Style base,
			String translated, String item) {
		Map<String, Style> palette = new LinkedHashMap<>();
		List<ParagraphColors.Piece> pieces = piecesOf(original, base, palette);
		List<String> colors = new ArrayList<>(pieces.size());
		List<String> texts = new ArrayList<>(pieces.size());
		for (ParagraphColors.Piece piece : pieces) {
			colors.add(piece.color());
			texts.add(piece.text());
		}
		UnknownStrings.recordParagraphColors(key, colors, texts, translated, item);
	}

	/**
	 * Куски исходного абзаца: текст и его цвет.
	 *
	 * <p>⚠️ Каждую строку сперва прогоняем через {@link LegacyText#parse}, и это
	 * не лишний шаг: цвет приходит ДВУМЯ путями. В боковой панели и чате Hypixel
	 * пишет §-код внутри текста, а подсказку предмета собирает сам Minecraft —
	 * там цвет лежит в стиле компонента. Разбор приводит оба пути к одному виду.
	 *
	 * @param palette попутно запоминаем, каким стилем красить цвет с таким именем:
	 *                разбирать имя обратно в {@code TextColor} не нужно
	 */
	/**
	 * Стиль строки — по её ПЕРВОМУ КУСКУ, а не по корню.
	 *
	 * <p>⚠️ {@code getStyle()} отдаёт стиль КОРНЯ компонента, а весь цвет
	 * и начертание Hypixel вешает на КУСКИ. В проекте это уже записано
	 * (из-за той же ошибки в {@code piecesOf} каждая строка давала один кусок,
	 * а описание «Automated Shipping» уезжало в фиолетовый) — но в резке
	 * секций осталось.
	 *
	 * <p>Чем это видно на экране: у корня цвета нет, поэтому серое описание
	 * зачарования выходило БЕЛЫМ, а флаги вроде жирности подхватывались
	 * по наследству от родителя — в оригинале их нет вовсе (проверено
	 * по {@code dump/paragraph-colors.json}: у «Bank V» все куски «gray»,
	 * пометки «+b» нет ни одной).
	 *
	 * <p>Пустая строка или строка без кусков — возвращаем корень, хуже
	 * от этого не станет.
	 */
	private static Style styleOf(Component line) {
		Style[] first = {null};
		TextWalk.visit(line, (style, text) -> {
			if (first[0] == null && !text.isBlank()) {
				first[0] = style;
			}
			return Optional.empty();
		}, Style.EMPTY);
		return first[0] == null ? line.getStyle() : first[0];
	}

	public static List<ParagraphColors.Piece> piecesOf(List<Component> source, Style base,
			Map<String, Style> palette) {
		List<ParagraphColors.Piece> out = new ArrayList<>();
		for (Component line : source) {
			// ⚠️ Обходим строку ПО КУСКАМ (visit), а не берём её текст целиком.
			// Сперва тут стояло LegacyText.parse(line.getString(), line.getStyle()) —
			// и это молча теряло все цвета: getString() склеивает текст без стилей,
			// а getStyle() отдаёт стиль КОРНЯ, а не кусков. Каждая строка давала
			// ровно один кусок, телом абзаца становился цвет корня, и описание
			// «Automated Shipping» уезжало в фиолетовый, которого в оригинале нет.
			TextWalk.visit(line, (style, text) -> {
				if (text.isBlank()) {
					return Optional.empty();
				}
				// §-коды внутри куска разбираем дополнительно: в подсказке цвет
				// приходит стилем, а в чате и панели — кодом внутри текста.
				TextWalk.visit(LegacyText.parse(text, style), (inner, part) -> {
					if (!part.isBlank()) {
						TextColor color = inner.getColor();
						String name = color == null ? "" : color.serialize();
						palette.putIfAbsent(name, inner);
						out.add(new ParagraphColors.Piece(part, name));
					}
					return Optional.empty();
				}, style);
				return Optional.empty();
			}, base);
		}
		return out;
	}


	/**
	 * Убирает из куска первую строку, если это ИМЯ ПРЕДМЕТА.
	 *
	 * <p>В подсказке имя стоит первой строкой и пустой строкой от описания
	 * не отделено — значит {@link #runs} склеит его с первым абзацем. А дальше
	 * беда: перенос абзаца размажет имя по прозе, оно потеряет свою строку
	 * и свой цвет. По именам ищут вещи на аукционе, трогать их нельзя вовсе.
	 *
	 * <p>Признак не гадательный: у подсказки предмета первая строка — это
	 * отображаемое имя, оно же приходит к нам в {@code item}.
	 *
	 * @return кусок без имени, либо null — если после имени переносить нечего
	 */
	private static Run nameAside(List<Component> lines, Run run, String item) {
		if (run.from() != 0 || item == null || item.isBlank()) {
			return run;
		}
		String first = LegacyText.strip(lines.get(0).getString()).trim();
		if (!first.equals(LegacyText.strip(item).trim())) {
			return run;
		}
		// ⚠️ ЗДЕСЬ ХОЧЕТСЯ СДЕЛАТЬ ИСКЛЮЧЕНИЕ ДЛЯ КНИГИ ЗАЧАРОВАНИЯ — НЕ НАДО.
		//
		// У книги имя предмета и заголовок абзаца совпадают («Aqua Affinity I»),
		// поэтому отрезание имени оставляет голое «Increases your underwater
		// mining rate.», а в корпусе абзац лежит ВМЕСТЕ с заголовком — перевод
		// есть, но мод его не спрашивает. Соблазн понятен: не отрезать имя,
		// если оно выглядит как «название + римский уровень».
		//
		// Пробовал — стало хуже. Под этот признак попадают предметы коллекций
		// («Ice IV», «Mushroom II»), уровни и миньоны: 179 абзацев разом
		// потеряли соответствие. Это та же грань, что уже записана в граблях:
		// «Sharpness I» и «Sheep Minion I» по одиночной строке не отличить.
		//
		// Чинить надо с другой стороны — переводом описаний зачарований
		// отдельными ключами (tools/split_enchant_sections.py), а не признаком
		// по форме имени.
		Run without = new Run(1, run.to());
		return without.size() >= MIN_LINES ? without : null;
	}

	/**
	 * Цвет, с которого строка НАЧИНАЕТСЯ.
	 *
	 * <p>⚠️ Цвет приходит ДВУМЯ путями, и знать надо оба.
	 *
	 * <p>В боковой панели и в чате Hypixel пишет §-код прямо в текст — это
	 * записано в граблях и проверено дампом. А вот подсказку предмета собирает
	 * сам Minecraft, и цвет там лежит в СТИЛЕ компонента; §-кодов может
	 * не быть вовсе. Мы смотрели только на коды — и в магазине пара
	 * «Cost» серый / «10 Coins» золотой выглядела одноцветной: кусок
	 * склеивался в абзац, а перенос красил всё серым цветом первой строки.
	 * Золото пропадало, и счётчик потери цвета об этом даже не знал.
	 *
	 * <p>Обе стороны приводим к одному виду — названию цвета, — иначе
	 * «§7Текст» и такой же серый из стиля считались бы разными цветами
	 * и абзацы перестали бы переводиться вообще.
	 *
	 * @return название цвета, либо "" — цвет по умолчанию
	 */
	/**
	 * Стиль ПЕРВОГО КУСКА строки, а не корня.
	 *
	 * <p>⚠️ {@code getStyle()} отдаёт стиль КОРНЯ компонента, и у подсказки он
	 * обычно пуст: цвет лежит на кусках. Именно поэтому заголовок «Tiered Bonus»
	 * оставался серым — стиль, которым мы его красили, не нёс цвета вовсе.
	 * Та же грабля уже стоила проекту фиолетового описания «Automated Shipping».
	 */
	private static Style firstPieceStyle(Component line) {
		return TextWalk.<Style>visit(line, (style, text) ->
						text.isBlank() ? Optional.empty() : Optional.of(style),
				Style.EMPTY).orElse(line.getStyle());
	}

	private static String leadingColor(Component line) {
		// §-код рисуется поверх стиля начиная со своего места, поэтому
		// ведущий код и есть цвет первой буквы.
		//
		// Через TextColor, а не через имя самого кода: так обе ветки дают
		// ОДНУ И ТУ ЖЕ строку для одного цвета, и «§7» не считается отличным
		// от серого, пришедшего стилем. Жирный и курсив сюда не попадают —
		// fromLegacyFormat отдаёт для них null, и мы идём дальше по коду.
		String codes = LegacyText.leadingCodes(line.getString());
		for (int i = 0; i + 1 < codes.length(); i += 2) {
			ChatFormatting format = ChatFormatting.getByCode(codes.charAt(i + 1));
			TextColor color = format == null ? null : TextColor.fromLegacyFormat(format);
			if (color != null) {
				return color.serialize();
			}
		}
		// кода нет — цвет пришёл стилем компонента
		return TextWalk.visit(line, (style, text) -> {
			if (text.isBlank()) {
				return Optional.empty();
			}
			TextColor color = style.getColor();
			return Optional.of(color == null ? "" : color.serialize());
		}, Style.EMPTY).orElse("");
	}

	/**
	 * Цвета строк куска, по одному на строку.
	 *
	 * <p>Отдельным шагом, потому что решение по ним принимает {@link ColorLayout},
	 * который про Minecraft не знает вовсе — и потому проверяется без игры.
	 */
	private static List<String> colorsOf(List<Component> lines, Run run) {
		List<String> out = new ArrayList<>(run.size());
		for (int i = run.from(); i < run.to(); i++) {
			// «!» на конце — внутри строки цвет МЕНЯЕТСЯ. Это отличает прозу
			// с подсвеченным словом от размеченной пары: у пары каждая строка
			// одноцветна целиком. Признак нужен решению, поэтому едет вместе
			// с цветом одной строкой — так его видит и запись в дамп.
			out.add(leadingColor(lines.get(i)) + (uniform(lines.get(i)) ? "" : "!"));
		}
		return out;
	}

	/**
	 * Абзац-СПИСОК: каждый пункт своей строкой, как его прислал Hypixel.
	 *
	 * <p><b>Зачем.</b> Список склеивать нельзя — пункты размажутся в сплошную
	 * строку. Но {@code apply} при отказе ВЫБРАСЫВАЛ найденный перевод совсем,
	 * и на живом корпусе так лежат мёртвым грузом 301 оплаченный перевод: на
	 * экране английский текст, за который заплачено.
	 *
	 * <p>Обоснование резки и замеры — в {@link ParagraphColors#listCuts}. Здесь
	 * только сбор данных: где маркеры и каким стилем красить каждый пункт.
	 *
	 * <p>⚠️ <b>Если ВСЕ строки переводятся построчно — не вмешиваемся.</b>
	 * Так устроен фильтр сортировки («▶ A to Z / Z to A / Lowest Rarity»):
	 * каждая его строка лежит в словаре отдельной записью, построчный путь
	 * переводит их точнее, и подменять его разрезанным абзацем незачем.
	 * Резка нужна там, где построчного перевода НЕТ — иначе строка останется
	 * английской, хотя перевод куплен.
	 *
	 * <p>⚠️ Стиль пункта берём У ЕГО СТРОКИ, а не общий на всех: у списка
	 * выбора выбранный пункт покрашен иначе прочих, и заливка одним цветом
	 * стёрла бы ровно тот признак, ради которого Hypixel его красит.
	 *
	 * @param markers знаки строк абзаца по порядку — те же, по которым
	 *                {@link ColorLayout} и отказал в склейке
	 * @return готовые строки или null, если резать нечего или незачем
	 */
	private static List<Component> listed(List<Component> lines, Run run, String text,
			List<String> markers, String origin, String item, int widthPx,
			List<Component> original) {
		boolean gap = false;
		for (int i = run.from(); i < run.to(); i++) {
			String line = LegacyText.strip(lines.get(i).getString()).strip();
			if (!line.isEmpty() && Translator.lookup(line, origin, item) == null) {
				gap = true;
				break;
			}
		}
		if (!gap) {
			return null;
		}

		// ⚠️ Режем ТОЛЬКО по тому знаку, из-за которого абзац и признан списком.
		// Брать все маркеры подряд нельзя: markersOf считает маркером любой
		// не-буквенный символ, и туда попадают «{» от дырки «{n}» и «(» от
		// скобки — резка по ним разложила бы пункты по случайным местам.
		// Поймала это проверка check_list_cuts.py: «ждали „{“, а кусок
		// начинается „n}:§e {n}%“».
		String mark = ColorLayout.repeatedMarker(markers);
		// ⚠️ Резать можно только по НАСТОЯЩЕМУ списочному знаку. Для отказа
		// в склейке годится любой повторяющийся («{» у строк «{n} частей:»,
		// «-» у дефиса), и это правильно: ошибка там дёшева — строки переведутся
		// построчно. А разрез по «{» уехал бы в середину фразы, потому что дырка
		// «{n}» встречается и там. Разницу объясняет ColorLayout.listMark.
		//
		// ⚠️ Но знаков у Hypixel больше, чем в наборе («- », «❤», «■», «❣», «➜»…), и
		// перевод такого списка выбрасывался молча. Режем и по ним — если знак
		// с пробелом стоит в переводе РОВНО столько раз, сколько пунктов с ним
		// в оригинале, и больше нигде в оригинале его нет (ColorLayout.countedMark).
		// Тогда лишнему вхождению посреди фразы взяться неоткуда.
		List<String> plain = new ArrayList<>(run.size());
		for (int i = run.from(); i < run.to(); i++) {
			plain.add(LegacyText.strip(lines.get(i).getString()).strip());
		}
		String shown = LegacyText.strip(text);
		boolean known = mark != null && ColorLayout.cutMark(mark);
		if (!known) {
			for (String marker : markers) {
				// без повтора годится только перечень, где знак у КАЖДОЙ строки
				if (mark == null && !ColorLayout.countedMark(marker, plain, shown)) {
					return null;
				}
			}
			if (mark != null && !ColorLayout.countedMark(mark, plain, shown)) {
				return null;
			}
			// Имена («- Bazaar (I-V)») в переводе стоят дословно: показывать нечего,
			// а свои цвета построчный путь сохранит точнее.
			boolean gain = false;
			for (String line : plain) {
				gain |= !line.isEmpty() && !shown.contains(line)
						&& Translator.lookup(line, origin, item) == null;
			}
			if (!gain) {
				return null;
			}
			// Над списком стоит ещё один блок («Source: / I-V: Mythological Event /
			// Applied To: / - Sword»): где он кончается в переводе, счёт знаков не
			// скажет, и вступление слиплось бы в одну кашу.
			int intro = 0;
			while (intro < markers.size() && markers.get(intro).isEmpty()) {
				intro++;
			}
			for (int i = 0; i + 1 < intro; i++) {
				if (plain.get(i).endsWith(":")) {
					return null;
				}
			}
		}
		// ⚠️ Режем по ВСЕМ списочным знакам куска, а не по одному повторяющемуся.
		//
		// Список бывает помечен ДВУМЯ знаками разом: у бонуса сезонов Hypixel
		// ставит «✦» текущему сезону и «✧» остальным трём. Беря только
		// повторяющийся, мы резали по «✧» и приклеивали текущий сезон к чужому
		// пункту — на экране «✧ Autumn» и «✦ Winter» слипались в одну строку.
		// Тот же случай, что «▶» у выбранного пункта фильтра, только знака два.
		//
		// Прочие знаки (буквы, «{», «-») сюда не попадают: каждый проходит
		// через cutMark, то есть должен быть маркером выбора или значком
		// приватной зоны.
		// ⚠️ Маркер ищем ВМЕСТЕ С ПРОБЕЛОМ, если он стоял за ним в оригинале.
		//
		// Знак «+» помечает пункт перечня («+ Start with a Grappling Hook»),
		// но он же значит «плюс» перед числом («+ +20✯ Magic Find»). Поиск
		// маркеров идёт ПО ПОРЯДКУ, каждый следующий правее предыдущего, —
		// и второй «+» внутри «+20» перехватывал очередь: разрез уезжал
		// в середину, на экране появлялся пустой пункт «+», число вставало
		// своей строкой, а хвост перечня слипался в одну кашу.
		// Игрок прислал это скриншотом меню привилегий Bingo.
		//
		// «Маркер + пробел» отличает их точно: у пункта за знаком идёт пробел,
		// у числа — цифра. Признак берём ИЗ ОРИГИНАЛА, а не угадываем.
		List<String> only = new ArrayList<>(markers.size());
		for (int i = 0; i < markers.size(); i++) {
			String marker = markers.get(i);
			if (!ColorLayout.cutMark(marker)
					&& (known || !ColorLayout.countedMark(marker, plain, shown))) {
				only.add("");
				continue;
			}
			String line = LegacyText.strip(lines.get(run.from() + i).getString()).strip();
			only.add(line.startsWith(marker + " ") ? marker + " " : marker);
		}

		List<Integer> cuts = ParagraphColors.listCuts(text, only);
		// Один маркер в самом начале резать нечего: пункт всего один.
		if (cuts.isEmpty() || (cuts.size() == 1 && cuts.get(0) == 0)) {
			return null;
		}

		List<Component> owners = new ArrayList<>();
		List<String> marks = new ArrayList<>();
		for (int i = 0; i < only.size() && run.from() + i < run.to(); i++) {
			if (!only.get(i).isEmpty()) {
				marks.add(only.get(i));
				owners.add(lines.get(run.from() + i));
			}
		}

		List<Component> out = new ArrayList<>();
		// Вступление перед первым пунктом («Примеры:», «Требование:») — своей строкой.
		int firstAt = cuts.get(0);
		if (firstAt > 0) {
			String intro = text.substring(0, firstAt).strip();
			if (!intro.isEmpty()) {
				// ⚠️ ВСТУПЛЕНИЕ СПИСКА тоже начинается с ЗАГОЛОВКА, и его надо
				// отделить своей строкой — как у обычного абзаца. У Hypixel
				// «Full Set Bonus: Vivacious Darkness (0/4)» стоит отдельно,
				// а описание («Costs 2⸎ Soulflow per 5s in combat…») под ним.
				// Без этого они слипались: резка списка делит только ПУНКТЫ,
				// а всё до первого маркера уходило одним куском.
				Component headLine = header(lines, run, intro, origin, item);
				if (headLine != null) {
					out.add(headLine);
					intro = restBody(intro, headLine.getString());
				}
				if (!intro.isBlank()) {
					out.addAll(wrap(intro, widthPx, lines.get(run.from()), original));
				}
			}
		}
		for (int i = 0; i < cuts.size(); i++) {
			int to = i + 1 < cuts.size() ? cuts.get(i + 1) : text.length();
			if (cuts.get(i) >= text.length()) {
				break;
			}
			String piece = text.substring(cuts.get(i), Math.min(to, text.length())).strip();
			if (piece.isEmpty()) {
				continue;
			}
			Component owner = i < owners.size() ? owners.get(i) : lines.get(run.from());
			// Первый пункт бывает заголовком с описанием под ним («ථ Lotus Sinker /
			// Materializes Lotus…»): заголовок — своей строкой, как у вступления.
			if (!known && i == 0 && firstAt == 0) {
				Component headLine = header(lines, run, piece, origin, item);
				if (headLine != null) {
					out.add(headLine);
					piece = restBody(piece, headLine.getString());
				}
				if (piece.isBlank()) {
					continue;
				}
			}
			// ⚠️ Знак пункта — цветом сервера («‣» тёмно-серый), текст за ним — цветом,
			// который действует в разметке: без этого весь пункт красился цветом знака.
			String sign = i < marks.size() ? marks.get(i) : "";
			if (LegacyText.hasCodes(piece) && !sign.isEmpty() && piece.startsWith(sign)) {
				// Значок и слово за ним одного цвета (« Mining Fortune» золотом) — не трогаем.
				String active = ownSign(owner) ? ParagraphColors.activeCode(text, cuts.get(i)) : "";
				piece = sign + active + piece.substring(sign.length());
				out.addAll(ownColors(below(lines, run, owners, i), wrap(piece, widthPx, owner, original)));
			} else {
				out.addAll(wrapPart(piece, ParagraphColors.activeCode(text, cuts.get(i)), widthPx,
						owner, below(lines, run, owners, i), original));
			}
		}
		return out.isEmpty() ? null : ServerColors.keep(original, out);
	}

	/**
	 * Кусок, вырезанный из СЕРЕДИНЫ перевода, — цветом, который там действовал.
	 *
	 * <p>Кусок с кодами получает действующий код вперёд. Кусок без кодов раскрашиваем
	 * по его СОБСТВЕННЫМ строкам (число «I» остаётся зелёным), но тело — действующим
	 * цветом: чаще всего встречающийся цвет трёх слов — это цвет числа.
	 *
	 * @param active действующий код; пусто — разметки нет, всё как раньше
	 * @param own    строки оригинала, из которых сделан этот кусок
	 */
	private static List<Component> wrapPart(String part, String active, int widthPx,
			Component sample, List<Component> own, List<Component> original) {
		if (active.isEmpty()) {
			return ownColors(own, wrap(part, widthPx, sample, original));
		}
		if (LegacyText.hasCodes(part)) {
			// свой цвет в начале куска сильнее; один модификатор («§l») цветом не считается
			return ownColors(own, wrap(active + part, widthPx, sample, original));
		}
		Style body = LegacyText.parse(active + "x", Style.EMPTY).getSiblings().stream()
				.map(Component::getStyle).filter(style -> style.getColor() != null).findFirst()
				.orElse(LegacyText.parse(active + "x", Style.EMPTY).getStyle());
		return ownColors(own, wrapWith(part, widthPx, sample, own.isEmpty() ? original : own, textWidth(),
				body.getColor() == null ? null : body));
	}

	/** Цвет чисел и имён куска — по ЕГО строкам: у соседнего пункта те же числа бывают другими. */
	private static List<Component> ownColors(List<Component> own, List<Component> wrapped) {
		return own.isEmpty() ? wrapped : ServerColors.keep(own, wrapped);
	}

	/** Знак в начале строки покрашен ОТДЕЛЬНО от текста за ним. */
	private static boolean ownSign(Component line) {
		List<String> colors = new ArrayList<>(2);
		TextWalk.visit(line, (style, text) -> {
			String rest = colors.isEmpty() ? text.strip() : text;
			if (!rest.isBlank() && colors.size() < 2) {
				String color = String.valueOf(style.getColor());
				colors.add(color);
				if (colors.size() == 1 && rest.length() > 1) {
					colors.add(color); // текст идёт тем же куском, что и знак
				}
			}
			return Optional.empty();
		}, Style.EMPTY);
		return colors.size() == 2 && !colors.get(0).equals(colors.get(1));
	}

	/** Строки оригинала от заголовка (или пункта) {@code index} до следующего. */
	private static List<Component> below(List<Component> lines, Run run, List<Component> marks,
			int index) {
		if (index >= marks.size()) {
			return List.of();
		}
		int from = -1;
		int to = run.to();
		for (int i = run.from(); i < run.to(); i++) {
			if (lines.get(i) == marks.get(index)) {
				from = i;
			} else if (from >= 0 && index + 1 < marks.size() && lines.get(i) == marks.get(index + 1)) {
				to = i;
				break;
			}
		}
		return from < 0 ? List.of() : new ArrayList<>(lines.subList(from, to));
	}

	/**
	 * Знак в начале каждой строки — если это НЕ буква и не цифра.
	 *
	 * <p>Одинаковый знак у нескольких строк («✔», «▶», «◼») означает СПИСОК,
	 * а список нельзя склеивать в абзац ни при каком цвете: перенос размажет
	 * пункты в сплошной текст. Буквы и цифры сюда не идут — под такое правило
	 * попала бы обычная проза.
	 */
	private static List<String> markersOf(List<Component> lines, Run run) {
		List<String> out = new ArrayList<>(run.size());
		for (int i = run.from(); i < run.to(); i++) {
			String text = LegacyText.strip(lines.get(i).getString()).trim();
			// ⚠️ За НАСТОЯЩИМ маркером идёт ПРОБЕЛ: «ථ Hook NONE», «✔ Talk to
			// the Farmhand». Без этого условия маркером считалась «[» у надписи
			// над мобом («[Lvl {n}] Frog Man») и «{» у строки таба («{s}»), —
			// то есть первый символ обычного текста. Замер по живым подсказкам:
			// условие убирает 83 ложных куска из 122, не теряя ни одного
			// настоящего списка.
			boolean marked = text.length() > 1 && isMarkerChar(text.charAt(0))
					&& text.charAt(1) == ' ';
			out.add(marked ? text.substring(0, 1) : "");
		}
		return out;
	}

	/**
	 * Годится ли символ в маркер строки.
	 *
	 * <p>⚠️ «Не буква и не цифра» — признак НЕПОЛНЫЙ. Hypixel берёт под значки
	 * буквы чужих алфавитов: у удочки крючок, леска и грузило помечены «ථ»
	 * (сингальская), «ꨃ» (чамская) и «࿉» (тибетский знак) — в его шрифте это
	 * картинки, а для Java первые две обычные БУКВЫ. Маркер не опознавался,
	 * три строки склеивались в две, и на экране выходило
	 * «◎ Крючок НЕТ ✧ Леска НЕТ / ◉ Грузило НЕТ» вместо трёх строк.
	 *
	 * <p>Расширяем узко: латиница, кириллица и цифры маркером не считаются
	 * по-прежнему — иначе под правило попала бы обычная проза.
	 */
	private static boolean isMarkerChar(char symbol) {
		if (Character.isDigit(symbol) || Character.isWhitespace(symbol)) {
			return false;
		}
		if (!Character.isLetter(symbol)) {
			return true;
		}
		Character.UnicodeScript script = Character.UnicodeScript.of(symbol);
		return script != Character.UnicodeScript.LATIN
				&& script != Character.UnicodeScript.CYRILLIC
				&& script != Character.UnicodeScript.COMMON;
	}

	/**
	 * Остаток перевода после отрезанного заголовка — СО СВОИМ цветом.
	 *
	 * <p>⚠️ Рез идёт по длине заголовка, и §-код, стоявший сразу за ним,
	 * уходит ВНУТРЬ заголовка. Остаток остаётся голым и красится базовым
	 * стилем, то есть цветом ПЕРВОЙ строки — а первой стоит заголовок:
	 * <pre>
	 *   перевод: §9Защита V§7 Даёт §a+20❈ к защите§7.
	 *   заголовок: «§9Защита V§7»      остаток: « Даёт §a+20…»  ← кода нет
	 *   на экране: «Даёт» СИНЕЕ, хотя у Hypixel «Grants» серое
	 * </pre>
	 * Возврат к телу как раз и есть последний код заголовка — его и ставим
	 * в начало остатка. У заголовка без возврата («§7Growth V») это тот же
	 * серый, так что правка ничего не меняет там, где и так было верно.
	 */
	private static String restBody(String translated, String head) {
		String rest = afterHead(translated, head);
		if (rest.isEmpty() || rest.startsWith(String.valueOf(ChatFormatting.PREFIX_CODE))) {
			return rest;
		}
		// ⚠️ Код возврата ищем в ИСХОДНОМ переводе, а не в строке заголовка.
		//
		// Заголовок к этому месту уже ПЕРЕКРАШЕН (ведущие коды сняты, чтобы цвет
		// пришёл от сервера), и его последний код может исчезнуть вовсе. Раньше
		// брали именно оттуда — и «Даёт» снова посинело у всех зачарований
		// с цветным заголовком: «§9Защита V§7 Даёт…» теряло тот самый §7.
		// В самом переводе он на месте, надо только знать границу.
		String source = translated.strip();
		int end = ParagraphColors.headEnd(source, head);
		String last = "";
		for (int i = 0; i + 1 < end; i++) {
			if (source.charAt(i) == ChatFormatting.PREFIX_CODE) {
				last = source.substring(i, i + 2);
			}
		}
		return last.isEmpty() ? rest : last + rest;
	}

	/**
	 * Что осталось от перевода после заголовка — считаем по ЗНАЧИМЫМ знакам.
	 *
	 * <p>⚠️ Раньше резали по ДЛИНЕ строки заголовка, и это сломалось, как только
	 * заголовок стал перекрашиваться: подмена ведущих кодов меняет длину, а рез
	 * остаётся прежним. У «§7§6Способность: Cleave» снятие четырёх знаков кода
	 * сдвинуло границу — и в описание уехал хвост слова:
	 * <pre>
	 *   Способность: Cleave
	 *   eave При ударе по существу…      &lt;- «Cl» осталось в заголовке
	 * </pre>
	 * Игрок прислал это скриншотом. Длина кодов вообще не должна влиять
	 * на границу, поэтому считаем ЗНАЧИМЫЕ знаки заголовка и пропускаем
	 * столько же в переводе, а коды по дороге проглатываем.
	 */
	private static String afterHead(String translated, String head) {
		return ParagraphColors.afterHead(translated, head);
	}

	/**
	 * Базовый стиль абзаца без ЖИРНОСТИ и КУРСИВА заголовка.
	 *
	 * <p>Базовый стиль берётся у ПЕРВОЙ строки — а первой обычно стоит
	 * заголовок, и у зачарований он жирный («§lWisdom V»). Дальше этот стиль
	 * применяется ко всему абзацу, и описание тоже выходит жирным: игрок
	 * прислал шлем, где так «поехал» весь текст под «Wisdom V».
	 *
	 * <p>Снимаем ТОЛЬКО когда помеченного меньше половины: у строки, целиком
	 * набранной жирным (предупреждения Hypixel), всё остаётся как было.
	 * Тот же приём и тот же порог, что у {@code TextTranslator.dropOddModifiers},
	 * где так же снимается зачёркивание рамки.
	 */
	private static Style dropHeadModifiers(Style base, List<Component> source) {
		if (!base.isBold() && !base.isItalic()) {
			return base;
		}
		int[] all = {0};
		int[] bold = {0};
		int[] italic = {0};
		for (Component line : source) {
			TextWalk.visit(line, (style, text) -> {
				String core = text.strip();
				if (core.isEmpty()) {
					return Optional.empty();
				}
				all[0] += core.length();
				if (style.isBold()) {
					bold[0] += core.length();
				}
				if (style.isItalic()) {
					italic[0] += core.length();
				}
				return Optional.empty();
			}, Style.EMPTY);
		}
		if (all[0] == 0) {
			return base;
		}
		Style out = base;
		if (base.isBold() && bold[0] * 2 < all[0]) {
			out = out.withBold(false);
		}
		if (base.isItalic() && italic[0] * 2 < all[0]) {
			out = out.withItalic(false);
		}
		return out;
	}

	/** Строка целиком одного цвета? */
	private static boolean uniform(Component line) {
		java.util.List<String> seen = new ArrayList<>();
		TextWalk.visit(line, (style, text) -> {
			if (!text.isBlank()) {
				TextColor color = style.getColor();
				seen.add(color == null ? "" : color.serialize());
			}
			return Optional.empty();
		}, Style.EMPTY);
		if (seen.stream().distinct().count() > 1) {
			return false;
		}
		// §-коды внутри текста visit не видит: цвет там живёт в самой строке
		String raw = line.getString();
		int codes = 0;
		for (int i = 0; i + 1 < raw.length(); i++) {
			if (raw.charAt(i) == ChatFormatting.PREFIX_CODE && TextColor.fromLegacyFormat(
					ChatFormatting.getByCode(raw.charAt(i + 1))) != null) {
				codes++;
			}
		}
		return codes <= (LegacyText.leadingCodes(raw).isEmpty() ? 0 : 1);
	}

	/** Ширина самой длинной строки абзаца — её и держим. */
	public static int width(List<Component> lines, Run run) {
		return widthWith(lines, run, lineWidth());
	}

	/** То же, но ширину СПРАШИВАЕТ — чтобы путь проверялся без игры. */
	public static int widthWith(List<Component> lines, Run run, WidthOf widths) {
		int widest = 0;
		// ⚠️ Ширину берём по ВСЕЙ подсказке, а не по одному абзацу.
		//
		// Раньше считали только строки самого абзаца — и короткий абзац зажимал
		// перевод в свои узкие рамки. Живой пример: в магазине «Cost» / «18 Coins»
		// две короткие строки, а «Стоимость: 18 монет» длиннее — и рассыпалось
		// на три строки лесенкой, хотя подсказка на экране широкая: её держат
		// имя предмета и строка про обмен.
		//
		// По всей подсказке — ровно тот компромисс, который нужен: окно НЕ едет
		// (эта ширина у него уже есть), но и втискивать русскую фразу в чужие
		// узкие границы больше не приходится. Ровно ради этого абзацы и делались.
		for (Component line : lines) {
			widest = Math.max(widest, widths.of(line));
		}
		return widest;
	}

	/** Ширина ГОТОВОЙ строки: у Minecraft это {@code font::width}. */
	public interface WidthOf {
		int of(Component line);
	}

	/**
	 * Переводит подсказку абзацами.
	 *
	 * <p>Возвращает строки, которые СДЕЛАЛ САМ. Пустой набор — ничего не заменили.
	 *
	 * <p>Зачем набор, а не просто «да/нет»: после нас по этим же строкам идёт
	 * построчный переводчик. Наш русский текст он, понятно, не переведёт, зато
	 * запишет в дамп как «непереведённое» — и дамп после большого прогона
	 * заполнится нашим же переводом, а счётчик непереведённого раздуется.
	 * Плюс при включённом glossaryPass глоссарий залез бы внутрь готовой фразы
	 * и подменил бы имя, которое мы нарочно оставили английским.
	 *
	 * <p>Сравниваем по ССЫЛКЕ, а не по индексу: замена меняет длину списка,
	 * и номера строк разъезжаются, а объект остаётся собой.
	 *
	 * <p>Идём с конца: при движении сверху вниз границы следующих кусков
	 * разъехались бы.
	 */
	public static Set<Component> apply(List<Component> lines, String origin, String item) {
		return apply(lines, origin, item, null);
	}

	/**
	 * То же, но с ДАННЫМИ о зачарованиях предмета из NBT.
	 *
	 * @param enchants нормализованные имена зачарований, которые сервер
	 *                 объявил у этого предмета, либо <b>null</b>, если NBT
	 *                 прочитать не удалось. Разница важна: пустой набор значит
	 *                 «зачарований нет» (и заголовков быть не может), а null —
	 *                 «не знаем», и тогда работает прежний признак по форме.
	 */
	public static Set<Component> apply(List<Component> lines, String origin, String item,
			Set<String> enchants) {
		ENCHANTS.set(enchants);
		try {
			return applyInner(lines, origin, item);
		} finally {
			ENCHANTS.remove();
		}
	}

	/**
	 * Зачарования текущего предмета — на время разбора одной подсказки.
	 *
	 * <p>Через ThreadLocal, а не параметром: признак заголовка спрашивают
	 * {@code bySections} и {@code sectioned} из глубины разбора, и тащить
	 * набор через шесть сигнатур значило бы переписать их все ради одного
	 * поля. Подсказка строится в клиентском потоке и целиком, поэтому
	 * значение живёт ровно один вызов и снимается в finally.
	 */
	private static final ThreadLocal<Set<String>> ENCHANTS = new ThreadLocal<>();

	/**
	 * Чем мерить ширину. {@code null} — брать у Minecraft, как в игре.
	 *
	 * <p>⚠️ ЗАЧЕМ. Абзацный путь нельзя было прогнать без игры: шрифт брался
	 * прямо внутри. Каждая часть по отдельности проверялась и давала верный
	 * цвет, а на экране он выходил чужой — значит ошибка сидела в СВЯЗКЕ,
	 * и увидеть её было нечем. Через это поле путь гоняется целиком
	 * настоящей Java: {@code tools/check_paragraph_path.py}.
	 *
	 * <p>Приём тот же, что у {@link #ENCHANTS}: ThreadLocal вместо протаскивания
	 * параметра через десяток вызовов.
	 */
	private static final ThreadLocal<Widths> WIDTHS = new ThreadLocal<>();

	/** Пара мерок: готовой строки и голого текста. */
	public record Widths(WidthOf line, ParagraphColors.ToWidth text) {
	}

	private static Set<Component> applyInner(List<Component> lines, String origin, String item) {
		return applyWith(lines, origin, item);
	}

	/** Прогнать путь со СВОЕЙ меркой ширины — для проверки без игры. */
	public static Set<Component> applyWith(List<Component> lines, String origin, String item,
			Widths widths) {
		WIDTHS.set(widths);
		try {
			return applyWith(lines, origin, item);
		} finally {
			WIDTHS.remove();
		}
	}

	/**
	 * Раскладывает абзац по записи «по рядам» ({@link RowLayout}).
	 *
	 * <p>Каждый ряд переносится отдельно и красится по СВОИМ строкам оригинала: у пары
	 * «подпись / значение» цвет значения не утекает в соседний ряд. Оставленный ряд
	 * («=») остаётся как пришёл — его переведёт построчный проход (в {@code made} он не
	 * попадает). Запись из одних оставленных рядов значит «не клеить»: строки абзаца
	 * не трогаем вовсе, но и обычный перевод абзаца не применяем.
	 *
	 * @param whole обычный перевод абзаца, если он найден: запись по рядам обязана быть
	 *              его разрезом ({@link RowLayout#cutOf}), иначе её перебил бы режим full
	 *              или свежая правка словаря
	 * @return {@code true}, если абзац разложен и дальше с ним делать нечего
	 */
	private static boolean byRows(List<Component> lines, Run run, String source, String origin,
			String whole, Set<Component> made) {
		List<Component> fresh = new ArrayList<>();
		List<Component> rows = rowed(lines, run, source, origin, whole, 0, fresh);
		if (rows == null) {
			return false;
		}
		if (fresh.isEmpty()) {
			// все ряды оставлены построчному проходу: абзац разобран, клеить его нельзя
			return true;
		}
		replace(lines, run, rows);
		made.addAll(fresh);
		return true;
	}

	/**
	 * Строки куска, разложенного по записи «по рядам», — общая часть для целого абзаца
	 * ({@link #byRows}) и для одного зачарования ({@link #bySections}).
	 *
	 * @param widthPx ширина переноса; 0 — по самому куску. ⚠️ Меряется только когда запись
	 *                НАШЛАСЬ: это перебор всех строк, а спрашивают нас на каждом абзаце
	 * @param fresh   сюда кладутся готовые строки; оставленные ряды в него не попадают
	 * @return все строки куска по порядку или {@code null}: записи нет либо она не легла
	 */
	private static List<Component> rowed(List<Component> lines, Run run, String source, String origin,
			String whole, int widthPx, List<Component> fresh) {
		if (!ru.skyblockru.config.RuConfig.get().paragraphRows) {
			return null;
		}
		RowLayout.Plan plan = RowLayout.parse(Translator.lookupParagraphRows(source, origin));
		if (plan == null || (whole != null && !RowLayout.cutOf(whole, plan.parts()))) {
			return null;
		}
		int[] counts = new int[run.size()];
		for (int i = 0; i < counts.length; i++) {
			counts[i] = RowLayout.tokens(LegacyText.strip(lines.get(run.from() + i).getString()));
		}
		int[] ends = RowLayout.group(counts, plan.sizes());
		if (ends == null) {
			return null;
		}
		int width = widthPx > 0 ? widthPx : width(lines, run);
		List<Component> out = new ArrayList<>();
		List<Component> ready = new ArrayList<>();
		int from = 0;
		for (int row = 0; row < ends.length; row++) {
			List<Component> rowLines = new ArrayList<>(
					lines.subList(run.from() + from, run.from() + ends[row]));
			from = ends[row];
			String part = plan.parts().get(row);
			if (plan.keep()[row] || part.isEmpty() || rowLines.isEmpty()) {
				out.addAll(rowLines);
				continue;
			}
			List<Component> wrapped = ServerColors.keep(rowLines, wrap(part, width, rowLines.get(0), rowLines));
			out.addAll(wrapped);
			ready.addAll(wrapped);
		}
		if (ready.isEmpty() && !plan.keepsAll()) {
			return null;
		}
		// строки за последним рядом (пустые) остаются на месте — их в записи нет
		out.addAll(lines.subList(run.from() + from, run.to()));
		fresh.addAll(ready);
		return out;
	}

	private static WidthOf lineWidth() {
		Widths w = WIDTHS.get();
		if (w != null) {
			return w.line();
		}
		Font font = Minecraft.getInstance().font;
		return font::width;
	}

	private static ParagraphColors.ToWidth textWidth() {
		Widths w = WIDTHS.get();
		if (w != null) {
			return w.text();
		}
		Font font = Minecraft.getInstance().font;
		return font::width;
	}

	/**
	 * Весь абзацный путь, но ширину он СПРАШИВАЕТ, а не берёт у Minecraft.
	 *
	 * <p>⚠️ Ради этого и вынесено: каждая часть пути по отдельности давала
	 * верный цвет, а на экране он выходил чужой — значит ошибка в связке,
	 * и увидеть её можно только прогнав путь ЦЕЛИКОМ. Теперь это делается
	 * настоящей Java без игры.
	 */
	private static Set<Component> applyWith(List<Component> lines, String origin, String item) {
		Set<Component> made = Collections.newSetFromMap(new IdentityHashMap<>());

		// ⚠️ Выключатель и «только на Hypixel/в SkyBlock» проверяем ЗДЕСЬ ТОЖЕ.
		//
		// Их проверял только построчный переводчик, а абзацы шли мимо — и после
		// /skyblockru off вся подсказка становилась английской, кроме абзацев,
		// которые упрямо оставались русскими. Игрок выключил перевод, а он
		// наполовину жив: выглядит как «мод сломался», а не как «я его выключил».
		if (!ru.skyblockru.config.RuConfig.get().enabled || !Hypixel.isActive()) {
			return made;
		}

		List<Run> runs = runs(lines);
		for (int r = runs.size() - 1; r >= 0; r--) {
			Run run = nameAside(lines, runs.get(r), item);
			if (run == null) {
				continue;
			}
			String source = key(lines, run);
			if (source.isEmpty()) {
				continue;
			}
			Translator.Match match = Translator.lookupParagraph(source, origin, item);
			if (match == null) {
				// Кусок в рамке из линий: без них ключ может быть уже куплен.
				Run inner = withoutSeparators(lines, run);
				if (inner != null) {
					String innerKey = key(lines, inner);
					Translator.Match innerMatch = innerKey.isEmpty()
							? null : Translator.lookupParagraph(innerKey, origin, item);
					if (innerMatch != null) {
						run = inner;
						source = innerKey;
						match = innerMatch;
					}
				}
			}
			// ⚠️ Цвета записываем ДО проверки перевода, а не после.
			//
			// Это ИСТОЧНИК ДАННЫХ для разметки, и собирать его надо для КАЖДОГО
			// абзаца, который Hypixel показал. Раньше запись стояла ниже, после
			// «перевод найден» — то есть цвета копились только там, где мод и так
			// справлялся, а для непереведённых их не было ВОВСЕ. Ровно они и нужны:
			// пока у абзаца нет разметки, мод вынужден угадывать цвет по уцелевшим
			// кускам, и переведённое слово подсветку теряет. Чем полнее этот файл,
			// тем меньше остаётся угадывания — и тем ближе «мод не гадает никогда».
			noteColors(source, new ArrayList<>(lines.subList(run.from(), run.to())),
					lines.get(run.from()).getStyle(),
					match == null ? "" : match.text(), item);
			// ⚠️ Смесь языков в АБЗАЦЕ замечаем здесь: построчный путь зовёт
			// noteMixed сам (TextTranslator), а абзацы шли мимо детектора —
			// «…к твоему тарифу Abiphone…» в режиме full никто не записывал,
			// и замер покрытия считал абзац закрытым (игрок, 11.10).
			if (match != null) {
				UnknownStrings.noteMixed(source, match.text());
			}
			// ⚠️ ПО РЯДАМ — раньше всего остального (0.2.42, RowLayout). Запись говорит
			// точно, где у абзаца ряды, и каждый переносится сам: ни склейка, ни отказ
			// «это список» / «это таблица», ни резка заголовка и приписки тут не нужны —
			// всё это догадки о том же самом. Нет записи или она не легла на строки —
			// идём прежним путём, ничего не теряя.
			if (byRows(lines, run, source, origin, match == null ? null : match.text(), made)) {
				continue;
			}
			if (match == null) {
				// ⚠️ ЗАПАСНОЙ ПУТЬ: абзаца целиком нет, но он мог быть склеен
				// из НЕСКОЛЬКИХ зачарований, и каждое переведено по отдельности
				// ещё когда-то. Комбинаций у игроков столько, что покупать
				// перевод на каждую бессмысленно, — а собрать из готовых кусков
				// можно даром.
				int widthPx = width(lines, run);
				List<Component> pieces = bySections(lines, run, origin, item, widthPx, made);
				if (pieces == null) {
					pieces = byParts(lines, run, origin, item, widthPx, made);
				}
				if (pieces != null) {
					replace(lines, run, pieces);
				}
				continue;
			}

			List<Component> ready = placed(lines, run, source, match.text(), origin, item, 0);
			if (ready == null) {
				continue;
			}
			replace(lines, run, ready);
			made.addAll(ready);
		}
		return made;
	}

	/** Ставит готовые строки на место куска. */
	private static void replace(List<Component> lines, Run run, List<Component> ready) {
		for (int i = run.to() - 1; i >= run.from(); i--) {
			lines.remove(i);
		}
		lines.addAll(run.from(), ready);
	}

	/**
	 * Готовые строки куска, у которого перевод НАЙДЕН, или {@code null} — его строки
	 * остаются построчному проходу (таблица, пара «подпись / значение», закрытый список).
	 *
	 * @param widthPx ширина переноса; 0 — по самому куску
	 */
	private static List<Component> placed(List<Component> lines, Run run, String source, String text,
			String origin, String item, int widthPx) {
		// ⚠️ РАЗНОЦВЕТНЫЙ кусок не трогаем.
		//
		// Перенос склеивает абзац в одну строку и красит её кодами ПЕРВОЙ
		// строки. У прозы это незаметно — она одноцветная. А у пары
		// «подпись / значение» цвета разные: в магазине «Cost» серый,
		// а «4 Coins» золотой, и после переноса золото пропадало.
		//
		// Признак хороший, потому что это ДАННЫЕ от сервера, а не догадка
		// по виду текста: разные ведущие цвета у соседних строк — верный
		// знак, что перед нами не проза, а размеченная пара. Такие строки
		// переведёт построчный проход, и каждая сохранит свой цвет.
		List<String> colors = colorsOf(lines, run);
		List<String> markers = markersOf(lines, run);
		ColorLayout.Verdict verdict = ColorLayout.decide(
				colors, markers, ru.skyblockru.config.RuConfig.get().mergeHeaderRuns);
		// ⚠️ ТАБЛИЦУ склеивать нельзя — даже когда перевод куплен.
		//
		// «47.4% ○ 652,431 votes | Diana» и ещё четыре такие строки — это
		// столбцы, а не проза. Списочного знака у них нет, цвет одинаковый,
		// поэтому обе прежние защиты их пропускали: кусок склеивался,
		// перенос раскладывал его по ширине, и имена уезжали к чужим
		// процентам — «479,359 голосов | / Finnegan 12.3% ○ 168,974».
		//
		// Признак — ПОВТОР ФОРМЫ, а не вид текста: у трёх и более строк
		// совпадает скелет (числа и слова заменены на метки). Проверено
		// на всём корпусе: 15 кусков из 6221, и все до одного таблицы —
		// прайсы, списки мудростей, результаты выборов.
		if (verdict.merge() && looksLikeTable(lines, run)) {
			verdict = new ColorLayout.Verdict(false, "строки одной формы — это таблица");
		}
		// Раскладку пишем ВСЕГДА, не только при отказе: файл нужен как набор
		// случаев для проверки, и «что склеилось и не сломалось» в нём
		// не менее важно, чем «что защитили».
		UnknownStrings.recordColors(colors, markers, verdict.merge(), verdict.reason(), source);
		if (!verdict.merge()) {
			// ⚠️ СПИСОК — не беда, а правильный отказ: склеив его, мы бы
			// размазали пункты в сплошную строку («▶ Без фильтра Обычный
			// Необычный Редкий…»), читать это невозможно. Жаловаться на
			// такое значит слать игроку предупреждение, в котором нечего
			// чинить, а от таких перестают читать и настоящие.
			//
			// ⚠️ Но и ВЫБРАСЫВАТЬ найденный перевод не надо, а раньше он
			// выбрасывался: «пункты переводятся построчно» верно не всегда.
			// Замер по корпусу: 301 абзац-список имеет купленный перевод,
			// и у 191 из них хоть одна строка построчно НЕ закрыта — на
			// экране она оставалась английской при оплаченном переводе.
			// Режем перевод обратно по маркерам (ParagraphColors.listCuts),
			// а где построчно закрыто всё — не вмешиваемся вовсе.
			if (verdict.reason().contains("список") || verdict.reason().contains("перечисление")) {
				return listed(lines, run, text, markers, origin, item, widthPx > 0 ? widthPx : width(lines, run),
						new ArrayList<>(lines.subList(run.from(), run.to())));
			}
			Diagnostics.colorGuard(source);
			return null;
		}
		List<Component> wrapped = laid(lines, run, text, origin, item, widthPx > 0 ? widthPx : width(lines, run));
		return wrapped.isEmpty() ? null : wrapped;
	}

	/**
	 * Перевод ЧАСТЕЙ куска — когда ни целого, ни секций зачарований у него нет.
	 *
	 * <p>Кусок бывает слипшимся: сундук-магазин и часть модов выбрасывают пустые строки, и
	 * описание оказывается под характеристиками («Gemstones: [⚔] / Tiered Bonus: Dominus …»), а
	 * соседи дописывают своё сверху и снизу. Ключа у такого куска нет, а у описания внутри —
	 * есть. Где стык, решает {@link Seams}; замеры — там же.
	 *
	 * @return строки куска или {@code null}, если ни одной части не нашлось
	 */
	private static List<Component> byParts(List<Component> lines, Run run, String origin, String item,
			int widthPx, Set<Component> made) {
		if (run.size() <= MIN_LINES) {
			return null; // часть была бы самим куском, а его уже спросили
		}
		List<Component> out = new ArrayList<>();
		List<Component> fresh = new ArrayList<>();
		inParts(lines, run, origin, item, widthPx, out, fresh);
		made.addAll(fresh);
		return fresh.isEmpty() ? null : out;
	}

	/** Строки куска в {@code out}: найденные части — переводом (они же в {@code fresh}), остальное как пришло. */
	private static void inParts(List<Component> lines, Run run, String origin, String item,
			int widthPx, List<Component> out, List<Component> fresh) {
		if (run.size() < MIN_LINES || !ru.skyblockru.config.RuConfig.get().paragraphParts) {
			out.addAll(lines.subList(run.from(), run.to()));
			return;
		}
		List<String> texts = new ArrayList<>(run.size());
		for (int i = run.from(); i < run.to(); i++) {
			texts.add(LegacyText.strip(lines.get(i).getString()).trim());
		}
		int fit = Seams.width(texts);
		int at = 0;
		while (at < texts.size()) {
			int next = at + 1;
			List<Component> part = null;
			if (texts.size() - at >= MIN_LINES
					&& (at == 0 || Seams.between(texts.get(at - 1), texts.get(at), fit))
					&& Translator.startsParagraph(texts.get(at), texts.get(at + 1))) {
				// от длинной части к короткой: у «Protection V …» и «Protection V … Rejuvenate V …» верна вторая
				for (int to = texts.size(); part == null && to - at >= MIN_LINES; to--) {
					if (Seams.ends(texts, at, to, fit)) {
						part = part(lines, new Run(run.from() + at, run.from() + to),
								String.join(" ", texts.subList(at, to)).trim(), origin, item, widthPx, fresh);
						next = to;
					}
				}
			}
			if (part == null) {
				out.add(lines.get(run.from() + at));
				at++;
			} else {
				out.addAll(part);
				at = next;
			}
		}
	}

	/** Одна часть куска: её строки (переводом либо нетронутые) или {@code null}, если перевода нет. */
	private static List<Component> part(List<Component> lines, Run run, String source, String origin,
			String item, int widthPx, List<Component> fresh) {
		Translator.Match found = Translator.lookupOwnParagraph(source, origin, item);
		List<Component> rows = rowed(lines, run, source, origin, found == null ? null : found.text(), widthPx, fresh);
		if (rows != null) {
			return rows;
		}
		if (found == null) {
			return null;
		}
		UnknownStrings.noteMixed(source, found.text());
		List<Component> ready = placed(lines, run, source, found.text(), origin, item, widthPx);
		if (ready == null) {
			return new ArrayList<>(lines.subList(run.from(), run.to()));
		}
		fresh.addAll(ready);
		return ready;
	}

	/** Найденный перевод абзаца — строками: заголовок, описание, приписка. */
	private static List<Component> laid(List<Component> lines, Run run, String text,
			String origin, String item, int widthPx) {
		return ServerColors.keep(new ArrayList<>(lines.subList(run.from(), run.to())),
				parted(lines, run, text, origin, item, widthPx));
	}

	private static List<Component> parted(List<Component> lines, Run run, String text,
			String origin, String item, int widthPx) {
		List<Component> parted = aroundBonus(lines, run, text, origin, item, widthPx);
		if (parted != null) {
			return parted;
		}
		// Отдаём ВСЕ строки абзаца, а не только первую: из них берутся цвета
		// кусков, иначе перевод зальётся одним цветом (см. ParagraphColors).
		List<Component> original = new ArrayList<>(lines.subList(run.from(), run.to()));
		// Заголовок оставляем СВОЕЙ строкой, как его прислал Hypixel:
		// «§bSharp Attitude» над описанием, а не внутри предложения.
		// Режем уже НАЙДЕННЫЙ перевод, поэтому ключ не меняется.
		List<Component> wrapped = new ArrayList<>();
		Component headLine = header(lines, run, text, origin, item);
		if (headLine != null) {
			text = takeHeader(wrapped, headLine, text);
		}
		// Приписку в конце тоже отделяем — до переноса, иначе она размажется
		// по строкам вместе с прозой и паузы не останется.
		// ⚠️ Режем по ПОЗИЦИИ, а не по длине текста приписки.
		//
		// В размеченном переводе приписка занимает больше знаков, чем её
		// текст: вместе с §-кодами. Вычитая длину текста, я оставлял хвост
		// от последнего слова — на экране получалось «время! Пи» отдельной
		// строкой, а следом полная приписка.
		int tailAt = footerStart(lines, run, text, origin, item);
		List<Component> footLines = null;
		if (tailAt > 0 && tailAt < text.length()) {
			// ⚠️⚠️ ПРИПИСКУ СОБИРАЕМ ТЕМИ ЖЕ КУСКАМИ, что и остальной абзац.
			//
			// Раньше стояло `LegacyText.parse(хвост, lines.get(to-1).getStyle())`,
			// и это МОЛЧА ТЕРЯЛО ЦВЕТ: `getStyle()` отдаёт стиль КОРНЯ
			// компонента, а цвета лежат на КУСКАХ. У строки
			// «[green Green Candy][dark_gray x16]» корень пуст, и два цветных
			// куска схлопывались в один — цвета корня, то есть цвета РЕДКОСТИ
			// предмета. На экране «Green Candy x16» выходило фиолетовым;
			// замер сканером — 14 подсказок.
			//
			// ⚠️ Это записанная грабля проекта, всплывшая в ТРЕТИЙ раз: та же
			// ошибка была в `piecesOf` («getString() склеивает текст без стилей,
			// getStyle() отдаёт стиль корня»). Тогда починили ОДНО МЕСТО.
			//
			// Заодно это снимает цену ошибки признака: даже если строку
			// приняли за приписку зря, свои цвета она сохранит.
			footLines = wrap(text.substring(tailAt), widthPx,
					lines.get(run.to() - 1),
					new ArrayList<>(lines.subList(run.to() - 1, run.to())));
			text = text.substring(0, tailAt).strip();
		}
		// ⚠️ Абзац из НЕСКОЛЬКИХ зачарований раскладываем ПО СЕКЦИЯМ, а не
		// сплошняком: у Hypixel каждое стоит своей строкой, а склейка втекала
		// заголовки в прозу («…при убийстве. Родство с водой I Увеличивает
		// скорость добычи под водой. Рост V Даёт…»). Режется уже НАЙДЕННЫЙ
		// перевод, поэтому ключ не меняется и платить заново не нужно.
		// Не наш случай — sectioned вернёт null, и всё идёт как раньше.
		List<Component> parts = sectioned(lines, run, text, origin, item,
				widthPx, original, headLine != null);
		if (parts != null) {
			wrapped.addAll(parts);
		} else {
			wrapped.addAll(wrap(text, widthPx, lines.get(run.from()), original));
		}
		if (footLines != null) {
			wrapped.addAll(footLines);
		}
		return wrapped;
	}

	/**
	 * Заголовок бонуса в СЕРЕДИНЕ абзаца: режем перевод перед ним и раскладываем обе части.
	 *
	 * <p>У брони Skeleton Master над «Full Set Bonus: Skeleton Master (0/4)» стоит ещё
	 * описание самой вещи, без пустой строки между ними. Для нас это один абзац, и заголовок
	 * втекал в прозу: «…не тратят стрелы. Бонус / полного комплекта: Скелет-мастер / (0/4)…».
	 *
	 * @return готовые строки или null, если такого заголовка нет или его место не нашлось
	 */
	private static List<Component> aroundBonus(List<Component> lines, Run run, String text,
			String origin, String item, int widthPx) {
		String top = LegacyText.strip(lines.get(run.from()).getString()).strip();
		if (run.size() == 1) {
			// от абзаца остался один заголовок: ниже описания нет, переносить его нельзя
			return HeadLine.isBonus(top)
					? wrap(text, ONE_LINE, lines.get(run.from()), List.of(lines.get(run.from()))) : null;
		}
		for (int i = run.from() + 1; i < run.to(); i++) {
			String line = LegacyText.strip(lines.get(i).getString()).strip();
			if (!HeadLine.isBonus(line)) {
				continue;
			}
			Translator.Match own = Translator.lookup(line, origin, item);
			int at = HeadLine.inside(text, own == null ? null : own.text(),
					HeadLine.isBonus(top) ? top.length() / 2 : 0);
			if (at <= 0) {
				return null;
			}
			String rest = text.substring(at);
			if (LegacyText.hasCodes(text) && !rest.startsWith(String.valueOf(ChatFormatting.PREFIX_CODE))) {
				rest = ParagraphColors.activeCode(text, at) + rest;
			}
			List<Component> out = new ArrayList<>(
					laid(lines, new Run(run.from(), i), text.substring(0, at).strip(), origin, item, widthPx));
			out.addAll(laid(lines, new Run(i, run.to()), rest, origin, item, widthPx));
			return out;
		}
		return null;
	}
}
