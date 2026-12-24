"""
Привратник миксинов обязан выбрать РОВНО ОДИН перехват надписей.

⚠️ Зачем. 01.08 мод перестал запускаться на 26.2 — не переводил плохо,
а НЕ СТАРТОВАЛ ВООБЩЕ: краш при инициализации игры.

    Mixin [skyblockru.mixins.json:GuiMixin] FAILED during APPLY
    @ModifyVariable could not find any targets matching 'setOverlayMessage'
    in net/minecraft/client/gui/Gui

Причина в признаке, который выглядел железным. `MixinGate` спрашивал
«есть ли класс `Gui`», и это ФАКТ, а не догадка, — только не тот факт:

    javap 26.2:    Gui — класс ЕСТЬ, setOverlayMessage НЕТ
                   Hud — setOverlayMessage, setTitle, setSubtitle
    javap 26.1.2:  Gui — setOverlayMessage ЕСТЬ
                   Hud — класса нет вовсе

В 26.2 существуют ОБА класса, и обёртка для 26.1 применилась туда, где ей
делать нечего. При `defaultRequire: 1` это критический отказ.

⚠️ Компиляция такого не ловит по устройству: цель миксина задана СТРОКОЙ
(`@Mixin(targets = ...)`) именно затем, чтобы сборка не требовала класс.
Значит проверять надо на БАЙТКОДЕ ИГРЫ — что этот сторож и делает, без
запуска игры.

⚠️ Карта «миксин -> класс и метод» читается ИЗ `MixinGate.java`, а не
держится копией: копии признаков в этом проекте расходились трижды,
и всякий раз молча.

Запуск:
  python tools/check_mixin_gate.py
"""

from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "src" / "main" / "java" / "ru" / "skyblockru" / "mixin" / "MixinGate.java"
LOOM = Path.home() / ".gradle" / "caches" / "fabric-loom" / "minecraftMaven"
CLIENTS = Path("C:/MultiMC/libraries/com/mojang/minecraft")

# «ru.skyblockru.mixin.HudMixin», new String[] {"net.minecraft.client.gui.Hud", "setOverlayMessage"}
ENTRY = re.compile(
    r'"(ru\.skyblockru\.mixin\.\w+)"\s*,\s*new\s+String\[\]\s*\{\s*'
    r'"([\w.]+)"\s*,\s*"(\w+)"\s*\}')


def find_java(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for base in (Path("C:/Program Files/Java"), Path("C:/Program Files/Eclipse Adoptium")):
        if base.exists():
            for path in sorted(base.glob(f"jdk*/bin/{name}.exe"), reverse=True):
                return str(path)
    return None


def gate_map() -> list[tuple[str, str, str]]:
    """Что привратник требует от каждого миксина — берём из его исходника."""
    if not GATE.exists():
        return []
    return ENTRY.findall(GATE.read_text(encoding="utf-8"))


def game_jars() -> list[tuple[str, Path]]:
    """
    Версии игры из кэша Loom: (версия, лучший jar).

    ⚠️ На одну версию Loom кладёт НЕСКОЛЬКО jar, и выбрать первый попавшийся —
    значит ослепнуть. Для 1.21.11 их четыре:
      * `minecraft-merged-deobf-1.21.11.jar`      — 45 классов, СЫРОЙ
      * `...-intermediary-...`                    — промежуточные имена, не наши
      * `minecraft-merged-1.21.11-loom.mappings…` — 10342 класса, ВОТ ЭТОТ
    Сторож брал первый по алфавиту, попадал на сырой и молча пропускал версию —
    ровно ту, на которой игра и упала.

    Поэтому берём jar с НАИБОЛЬШИМ числом классов под `net/minecraft/`,
    а intermediary отбрасываем: там имена не те, что в наших миксинах.
    """
    best: dict[str, tuple[int, Path]] = {}
    for jar in sorted(LOOM.rglob("minecraft-merged-*.jar")):
        # ⚠️ Отбрасываем чужие СИСТЕМЫ ИМЁН, а не только сырые jar:
        # intermediary — промежуточные имена, yarn — свои собственные.
        # Наши миксины написаны под официальные Mojang, и сверять надо с ними.
        # Первый заход брал jar с максимумом классов и попадал на yarn (10580
        # против 10342) — там `Gui` называется иначе, и сторож объявлял
        # «не применится ни один» на пустом месте.
        if "intermediary" in jar.name or "yarn" in jar.name:
            continue
        # версия без хвостовой точки от «.jar»: 1.21.11, а не «1.21.11.»
        version = re.match(r"minecraft-merged-(?:deobf-)?(\d+(?:\.\d+)*)", jar.name)
        if not version:
            continue
        try:
            with zipfile.ZipFile(jar) as z:
                named = sum(1 for n in z.namelist() if n.startswith("net/minecraft/"))
        except (zipfile.BadZipFile, OSError):
            continue
        key = version.group(1)
        if named > best.get(key, (0, jar))[0] or key not in best:
            best[key] = (named, jar)
    # ⚠️ Один наш jar едет и на версии, под которые НЕ собирали (26.4 -> 26.4.1),
    # и в кэше Loom их нет. С 26.1 игра поставляется необфусцированной, поэтому
    # годится официальный клиент, скачанный MultiMC.
    for jar in sorted(CLIENTS.glob("*/minecraft-*-client.jar")):
        version = jar.parent.name
        if version not in best and re.fullmatch(r"\d+(\.\d+)+", version) \
                and tuple(map(int, version.split("."))) >= (26, 1):
            best[version] = (0, jar)
    return sorted((v, jar) for v, (_, jar) in best.items())


def supported(game: str) -> bool:
    """Едет ли на эту версию игры хоть одна наша сборка (снятые версии в кэше остаются)."""
    import pack
    return any(pack.in_range(game, built_range(v) or f"~{v}") for v, _ in declared_versions())


def deobfuscated(jar: Path) -> bool:
    """
    Годится ли jar для замера — то есть разобран ли он по именам.

    ⚠️ Loom оставляет в кэше и СЫРОЙ jar: если setup не дошёл до конца (или
    версию просто скачали под другую сборку), внутри лежат классы `aad.class`,
    `aac.class`, а не `net/minecraft/...`. Мерить по такому — получить ровный
    список «класса нет» у ВСЕХ перехватов и объявить бедой то, чего нет.
    Я на это уже попался при замере порта на 1.21: вывод «в 1.21 переименовано
    всё» был бы неверным, спасла только проверка содержимого jar.
    """
    try:
        with zipfile.ZipFile(jar) as z:
            named = sum(1 for n in z.namelist() if n.startswith("net/minecraft/"))
        return named > 200
    except (zipfile.BadZipFile, OSError):
        return False


def has_method(javap: str, jar: Path, cls: str, method: str) -> bool | None:
    """True/False, либо None — если класса в этой версии нет вовсе."""
    done = subprocess.run([javap, "-classpath", str(jar), cls],
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode != 0:
        return None
    return bool(re.search(rf"\b{re.escape(method)}\s*\(", done.stdout))


TARGET_CLASS = re.compile(r"@Mixin\s*\(\s*(?:value\s*=\s*)?([A-Za-z_][\w.]*)\.class")
TARGET_STR = re.compile(r'@Mixin\s*\(\s*targets\s*=\s*"([^"]+)"')
# ⚠️ ОБЕ формы: `method = "x"` и `method = {"x", "y"}`. До 11.10 читалась только
# строка, и `EntityRendererMixin` — единственный с массивом целей (две версии
# игры в одном jar) — два сторожа из трёх пропускали МОЛЧА; держал его один
# `check_jar_coverage`. Нашёл агент ревизии, подтверждено чтением.
METHOD = re.compile(r'method\s*=\s*(?:"([^"]+)"|\{([^}]*)\})')


def method_names(body: str) -> list[str]:
    """Имена методов из всех `method = …` файла, без дескрипторов."""
    out: list[str] = []
    for single, many in METHOD.findall(body):
        for name in ([single] if single else re.findall(r'"([^"]+)"', many)):
            out.append(name.split("(")[0])
    return out
IMPORT = re.compile(r"^import\s+([\w.]+);", re.M)
MIXIN_DIR = ROOT / "src" / "main" / "java" / "ru" / "skyblockru" / "mixin"


def live_source(path: Path) -> str:
    """Исходник без комментариев: в них лежат javadoc и ветки Stonecutter для ДРУГИХ версий."""
    body = BLOCK_COMMENT.sub("", path.read_text(encoding="utf-8"))
    return re.sub(r"(?m)^\s*//.*$", "", body)


def missing_methods(body: str, text: str, name: str, cls: str) -> list[str]:
    """Перехваты, которым в классе не нашлось НИ ОДНОГО метода из перечисленных.

    `method = {"a", "b"}` — «какой есть»: на 26.2 рисует `extractRenderState`, с 26.4 —
    `extractContents`. Mixin пропускает отсутствующий и падает, только если нет ни одного.
    """
    out = []
    for inj in injectors(body):
        names = [m.partition("(")[0] for m in inj["methods"] if m != "<init>"]
        if names and not any(re.search(rf"(?<![\w$]){re.escape(n)}\s*\(", text) for n in names):
            out.append(f"{name}: {cls.split('.')[-1]}#{' | '.join(names)}")
    return out


def check_all_targets(javap: str, jars: list[tuple[str, Path]]) -> int:
    """
    ВСЕ строковые цели миксинов против байткода игры.

    ⚠️ Зачем отдельно от привратника. Он сторожил ровно два миксина —
    `Hud`/`Gui`, — и этого оказалось мало: на 1.21.11 игра упала на
    `TooltipSideMixin`, потому что метод там зовётся `renderTooltip`,
    а не `extractTooltip`.

    Сборка при этом прошла с НУЛЁМ ошибок, и не могла иначе: имя метода
    в `@Inject(method = "...")` — обычная СТРОКА, компилятор её не читает.
    Ровно та же слепота, что у `@Mixin(targets = "...")`, только шире:
    целей 21, а сторожил я две.
    """
    if not MIXIN_DIR.exists():
        return 0
    targets = []
    for src in sorted(MIXIN_DIR.glob("*Mixin.java")):
        body = live_source(src)
        imports = {i.rsplit(".", 1)[-1]: i for i in IMPORT.findall(body)}
        match = TARGET_STR.search(body)
        cls = match.group(1) if match else None
        if not cls:
            match = TARGET_CLASS.search(body)
            cls = imports.get(match.group(1), match.group(1)) if match else None
        if cls:
            targets.append((src.stem, cls, body))

    # ⚠️ Цели берём ИЗ ИСХОДНИКОВ АКТИВНОЙ версии, а для остальных — из того,
    # что Stonecutter развернул при сборке (`versions/<v>/build/generated`).
    # Сверять активный исходник с чужой версией — гарантированно получить
    # «не найдено» и приучить себя не смотреть на красное.
    active = active_version()
    print(f"\n=== СТРОКОВЫЕ ЦЕЛИ МИКСИНОВ: {len(targets)} миксинов,"
          f" активная версия {active or '?'} ===")
    print("    компиляция их НЕ проверяет — имя метода это строка")
    if not active:
        print("    активную версию не разобрал — пропускаю")
        return 0

    jar = next((j for v, j in jars if v == active and deobfuscated(j)), None)
    if jar is None:
        print(f"    нет разобранного jar для {active} — пропускаю")
        return 0

    missing = []
    for name, cls, body in targets:
        text = dump_private(javap, jar, cls)
        if text is None:
            continue          # класса нет — это забота привратника выше
        missing += missing_methods(body, text, name, cls)

    # ⚠️ Цели миксина, отключённого привратником, искать незачем: на 26.2
    # это был `GuiMixin` (снят с 26.1), и его методов там не было ПО ЗАМЫСЛУ.
    gated = {mixin.split(".")[-1] for mixin, _cls, _method in gate_map()}
    missing = [row for row in missing if row.split(":")[0] not in gated]

    if not missing:
        print(f"    все цели на месте")
        return 0
    print(f"    СЛОМАНО: целей не найдено — {len(missing)}")
    for row in missing:
        print(f"      {row}")
    print("    это значит, что игра упадёт при запуске: Mixin не найдёт, куда"
          " встраиваться")
    return 1


GATE_GENERATED = ("build", "generated", "stonecutter", "main", "java",
                  "ru", "skyblockru", "mixin", "MixinGate.java")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
APPLIES = re.compile(r"private static boolean applies\b.*?\n\t\}", re.S)
# ⚠️ Именно ВЫЗОВ `mc("1.21.11", "26.2")`, а не объявление `fun mc(vararg ...)`:
# без требования кавычки первым совпадением идёт объявление, и список выходит пуст.
MC_LIST = re.compile(r'mc\(\s*("[^)]*)\)')


def declared_versions() -> list[tuple[str, bool]]:
    """
    Версии из `settings.gradle.kts`: (версия, обфусцирована ли).

    ⚠️ Список читается ИЗ настроек сборки, а не держится копией: добавят версию —
    сторож увидит её сам. Признак обфускации там же и записан: `>=26.1` собирают
    `build-unobfuscated.gradle.kts`, всё что ниже — обфусцированное.
    """
    settings = ROOT / "settings.gradle.kts"
    if not settings.exists():
        return []
    found = MC_LIST.search(settings.read_text(encoding="utf-8"))
    if not found:
        return []
    out = []
    for raw in re.findall(r'"([^"]+)"', found.group(1)):
        parts = tuple(int(p) for p in re.findall(r"\d+", raw))
        out.append((raw, parts < (26, 1)))
    return out


def gate_asks_runtime(version: str, active: str | None) -> bool | None:
    """
    Спрашивает ли привратник РАНТАЙМ в сборке под эту версию.

    Активную версию Stonecutter оставляет в `src` как есть, остальным пишет
    развёрнутый исходник в `build/generated`. Неактивную ветку он закрывает
    блочным комментарием — по нему и видно, какая живая.

    Возвращает None, если под версию ещё не собирали и смотреть не на что.
    """
    path = (ROOT / "src" / "main" / "java" / "ru" / "skyblockru" / "mixin"
            / "MixinGate.java") if version == active \
        else ROOT.joinpath("versions", version, *GATE_GENERATED)
    if not path.exists():
        return None
    body = APPLIES.search(path.read_text(encoding="utf-8"))
    if not body:
        return None
    return "hasMethod(" in BLOCK_COMMENT.sub("", body.group(0))


def targets_from(directory: Path) -> list[tuple[str, str, str]]:
    """Цели миксинов из папки с исходниками: (миксин, класс, живой исходник)."""
    out = []
    for src in sorted(directory.glob("*Mixin.java")):
        body = live_source(src)
        imports = {i.rsplit(".", 1)[-1]: i for i in IMPORT.findall(body)}
        match = TARGET_STR.search(body)
        cls = match.group(1) if match else None
        if not cls:
            match = TARGET_CLASS.search(body)
            cls = imports.get(match.group(1), match.group(1)) if match else None
        if cls:
            out.append((src.stem, cls, body))
    return out


SHADOW = re.compile(r"@Shadow\b[^;{}]*?\b(\w+)\s*;", re.S)


def shadow_fields(directory: Path) -> list[tuple[str, str, list[str]]]:
    """Теневые ПОЛЯ миксинов: (миксин, целевой класс, поля)."""
    out = []
    for src in sorted(directory.glob("*Mixin.java")):
        body = live_source(src)
        imports = {i.rsplit(".", 1)[-1]: i for i in IMPORT.findall(body)}
        match = TARGET_STR.search(body)
        cls = match.group(1) if match else None
        if not cls:
            match = TARGET_CLASS.search(body)
            cls = imports.get(match.group(1), match.group(1)) if match else None
        if not cls:
            continue
        # ⚠️ Методы отсекаем: у них после имени идёт «(», а не «;».
        fields = [n for n in SHADOW.findall(body)]
        if fields:
            out.append((src.stem, cls, sorted(set(fields))))
    return out


def check_shadow(javap: str, jars: list[tuple[str, Path]], active: str | None) -> int:
    """
    Объявлено ли @Shadow-поле В САМОМ целевом классе.

    ⚠️ ЗАЧЕМ. Mixin ищет теневое поле ТОЛЬКО в целевом классе и в суперкласс
    НЕ ЗАГЛЯДЫВАЕТ. Компиляция об этом молчит — поле разрешается при загрузке
    класса, — и промах роняет игру у игрока на старте:

        InvalidMixinException: @Shadow field title was not located in the
        target class AbstractContainerScreen

    Ровно так упала сборка 05.09: поле `title` объявлено в `Screen`, а миксин
    целился в `AbstractContainerScreen`. Развязка — интерфейс `TitleSwap`:
    доступ к полю остаётся там, где поле видно.

    ⚠️ `javap -p` печатает ТОЛЬКО собственные члены класса, унаследованные
    не показывает, — это ровно тот вопрос, который задаёт Mixin.
    """
    print("\n=== ТЕНЕВЫЕ ПОЛЯ (@Shadow): каждая сборка на каждой своей версии игры ===")
    print("    поле обязано быть В САМОМ целевом классе — суперкласс Mixin не смотрит")
    import pack
    bad = 0
    for version, _ in declared_versions():
        directory, spec = sources_dir(version, active), built_range(version)
        if not directory.exists():
            print(f"   {version:9} под неё не собирали — пропускаю")
            continue
        for game, jar in jars:
            if deobfuscated(jar) and (pack.in_range(game, spec) if spec else game == version):
                bad += shadow_problems(javap, jar, directory, f"сборка {version} на игре {game}")
    return bad


def shadow_problems(javap: str, jar: Path, directory: Path, label: str) -> int:
    bad = 0
    watched = shadow_fields(directory)
    for mixin, cls, fields in watched:
        # ⚠️ НУЖЕН `-p`: без него javap печатает только ПУБЛИЧНЫЕ члены,
        # а теневые поля почти всегда private/protected. Первая версия
        # признака объявила сломанным работающий PlayerTabOverlayMixin —
        # ложная тревога, и поймало её то, что игра с ним запускается.
        # Записанное правило: прежде чем чинить код по красному сторожу,
        # проверь сторожа.
        text = dump_private(javap, jar, cls)
        if text is None:
            print(f"   {mixin:22} класса {cls} нет в этой версии -> skip")
            continue
        for field in fields:
            here = re.search(r"\b%s\s*;" % re.escape(field), text) is not None
            if not here:
                bad += 1
                print(f"   СЛОМАНО {mixin}: поля `{field}` НЕТ в {cls}")
                print("      Mixin упадёт при загрузке класса, игра не стартует.")
                print("      Лечится интерфейсом: доступ к полю — в миксине на том")
                print("      классе, где поле объявлено (см. core/TitleSwap).")
    if not bad:
        print(f"   {label:34} все теневые поля на месте ({len(watched)} миксинов)")
    return bad


def check_every_version(javap: str, jars: list[tuple[str, Path]], active: str | None) -> int:
    """
    Цели миксинов НА КАЖДОЙ собранной версии.

    ⚠️ Зачем отдельно от проверки активной версии. Порт на 1.21.x развёл
    двенадцать сборок, и у каждой Stonecutter подставляет СВОИ имена целей.
    Компиляция их не читает (это строки), а промах означает не «плохо
    переведено», а падение игры при запуске — так уже было на 1.21.11
    с `extractTooltip`.

    ⚠️ Смотрим РАЗВЁРНУТЫЕ исходники из `versions/<v>/build/generated`:
    именно они попадают в jar. Для активной версии их нет — там `src` as is.
    """
    versions = [v for v, _ in declared_versions()]
    if not versions:
        return 0
    print("\n=== ЦЕЛИ МИКСИНОВ НА КАЖДОЙ ВЕРСИИ ===")
    print("    имя метода в @Inject — строка; компиляция её не проверяет")
    bad = 0
    for version in versions:
        if version == active:
            directory = MIXIN_DIR
        else:
            directory = ROOT.joinpath("versions", version, "build", "generated",
                                      "stonecutter", "main", "java", "ru",
                                      "skyblockru", "mixin")
        if not directory.exists():
            print(f"   {version:9} под неё не собирали — пропускаю")
            continue
        jar = next((j for v, j in jars if v == version and deobfuscated(j)), None)
        if jar is None:
            print(f"   {version:9} нет разобранного jar игры в кэше Loom")
            continue

        gated = {mixin.split(".")[-1] for mixin, _cls, _method in gate_map()}
        missing = []
        for name, cls, body in targets_from(directory):
            if name in gated:
                continue          # это забота привратника
            text = dump_private(javap, jar, cls)
            if text is None:
                missing.append(f"{name}: нет класса {cls.split('.')[-1]}")
                continue
            missing += missing_methods(body, text, name, cls)
        if missing:
            bad += 1
            print(f"   {version:9} СЛОМАНО: {len(missing)} целей не найдено")
            for row in missing[:4]:
                print(f"      {row}")
        else:
            print(f"   {version:9} все цели на месте")
    return bad


def check_runtime_names(active: str | None) -> int:
    """
    ⚠️ Обфусцированной версии рантайм-проверка по именам Mojang ВРЁТ ВСЕГДА.

    Это и случилось на 1.21.11: привратник спрашивал байткод класса
    `net.minecraft.client.gui.Gui`, а Loom при сборке перевёл цели миксина
    в промежуточные имена — в рантайме класс зовётся `class_329`. Оба перехвата
    получали «нет», и крупные заголовки оставались английскими.

    ⚠️ Проверка выше этого НЕ ЛОВИТ И НЕ МОЖЕТ: она меряет по деобфусцированному
    jar из кэша Loom, то есть отвечает на вопрос «есть ли такой класс в игре»,
    а не «найдёт ли его привратник у ИГРОКА». Оба вопроса законны, но ответ
    на первый ничего не говорит про второй — на 1.21.11 он был бодрое «APPLY»
    при полностью выключенном перехвате.
    """
    versions = declared_versions()
    if not versions:
        print("\n=== ИМЕНА В РАНТАЙМЕ ===")
        print("    не разобрал список версий из settings.gradle.kts — пропускаю")
        return 0

    print("\n=== ИМЕНА В РАНТАЙМЕ: как привратник решает в каждой сборке ===")
    print("    обфусцированной версии спрашивать байткод по именам Mojang нельзя:"
          " в рантайме классы переименованы")
    bad = 0
    for version, obfuscated in versions:
        asks = gate_asks_runtime(version, active)
        kind = "обфусцирована" if obfuscated else "как есть"
        if asks is None:
            print(f"   {version:9} {kind:14} под неё не собирали — проверить нечем")
            continue
        how = "спрашивает рантайм" if asks else "выбор при сборке"
        if obfuscated and asks:
            bad += 1
            print(f"   {version:9} {kind:14} СЛОМАНО: {how}")
            print("      имена классов у игрока другие -> оба перехвата выключатся"
                  " молча, заголовки останутся английскими")
        elif not obfuscated and not asks:
            bad += 1
            print(f"   {version:9} {kind:14} СЛОМАНО: {how}")
            print("      26.4 и 26.4.1 идут ОДНИМ jar — выбрать можно только"
                  " в рантайме, иначе одна из версий получит чужой перехват")
        else:
            print(f"   {version:9} {kind:14} ок: {how}")
    return bad


INJECTORS = ("Inject", "ModifyExpressionValue", "ModifyVariable", "ModifyReturnValue",
             "Redirect", "WrapOperation", "WrapWithCondition", "ModifyArg", "ModifyArgs",
             "ModifyConstant")
STRING_LIT = re.compile(r'"((?:[^"\\]|\\.)*)"')


def balanced(text: str, start: int) -> str:
    """Текст между `(` в позиции start и парной `)`; скобки в строках не в счёт."""
    depth, i = 0, start
    while i < len(text):
        ch = text[i]
        if ch == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
        i += 1
    return text[start + 1:]


def strings_from(rest: str) -> list[str]:
    """Значение аннотации с начала `rest`: `"a"`, `"a" + "b"` или `{"a", "b"}`.

    Склеенная плюсом строка — ОДНА (так пишут длинный `target`), перечисление
    в фигурных скобках — несколько.
    """
    if rest.startswith("{"):
        return STRING_LIT.findall(rest[1:rest.index("}")])
    pieces, pos = [], 0
    while True:
        lit = re.match(r'\s*"((?:[^"\\]|\\.)*)"', rest[pos:])
        if not lit:
            break
        pieces.append(lit.group(1))
        pos += lit.end()
        plus = re.match(r"\s*\+", rest[pos:])
        if not plus:
            break
        pos += plus.end()
    return ["".join(pieces)] if pieces else []


def value_of(block: str, key: str) -> list[str]:
    """Строки ключа аннотации `key = …`; ключ `value` можно и не писать: `@At("TAIL")`."""
    found = re.search(rf"\b{key}\s*=\s*", block)
    if found:
        return strings_from(block[found.end():])
    if key == "value" and block.lstrip().startswith('"'):
        return strings_from(block.lstrip())
    return []


def injectors(body: str) -> list[dict]:
    """Каждая аннотация-перехват миксина: селекторы методов и точка `@At`."""
    out = []
    for m in re.finditer(r"@(%s)\s*\(" % "|".join(INJECTORS), body):
        block = balanced(body, m.end() - 1)
        at = re.search(r"@At\s*\(", block)
        at_block = balanced(block, at.end() - 1) if at else ""
        out.append({
            "kind": m.group(1),
            "methods": value_of(block, "method"),
            "at": (value_of(at_block, "value") or [""])[0],
            "target": (value_of(at_block, "target") or [""])[0],
        })
    return out


def class_members(javap: str, jar: Path, cls: str) -> list[tuple[str, str, str]] | None:
    """Методы класса по байткоду: (имя, дескриптор, код). None — класса нет."""
    done = subprocess.run([javap, "-c", "-p", "-s", "-classpath", str(jar), cls],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        return None
    members, name, desc, code = [], None, "", []
    for line in done.stdout.splitlines():
        if line.startswith("  ") and not line.startswith("   ") and line.strip():
            if name is not None:
                members.append((name, desc, "\n".join(code)))
            head = line.strip()
            match = re.search(r"([\w$<>]+)\s*\(", head)
            name, desc, code = (match.group(1) if match else None), "", []
            continue
        stripped = line.strip()
        if stripped.startswith("descriptor:") and name is not None and not desc:
            desc = stripped.split(":", 1)[1].strip()
        elif name is not None:
            code.append(stripped)
    if name is not None:
        members.append((name, desc, "\n".join(code)))
    return members


def selected(members: list[tuple[str, str, str]], selector: str) -> list[tuple[str, str, str]]:
    """Методы, которые выберет селектор Mixin: `имя` или `имя(дескриптор)`."""
    name, _, desc = selector.partition("(")
    desc = "(" + desc if desc else ""
    return [m for m in members if m[0] == name and (not desc or m[1] == desc)]


def injector_problems(members, inj: dict) -> str | None:
    """Почему этот перехват уронит игру на этой версии; None — всё в порядке.

    ⚠️ Mixin пропускает селектор, не нашедший метода (минимум совпадений по
    умолчанию 0), и падает, только если не нашлось НИ ОДНОГО. Перехват на
    ВЫЗОВ падает ещё и тогда, когда метод есть, а вызова внутри нет: на каждой
    точке `require = 1` из конфига.
    """
    methods = [s for s in inj["methods"] if s != "<init>"]
    if not methods:
        return None
    chosen = [m for s in methods for m in selected(members, s)]
    if not chosen:
        return f"нет ни одного метода из {', '.join(methods)}"
    if inj["at"] == "INVOKE" and inj["target"]:
        call = inj["target"].split(";", 1)[1] if ";" in inj["target"] else inj["target"]
        name, _, desc = call.partition("(")
        needle = f"{name}:({desc}"
        if not any(needle in code for _n, _d, code in chosen):
            where = ", ".join(sorted({n for n, _d, _c in chosen}))
            return f"в {where} нет вызова {name}({desc}"
    if inj["at"] == "FIELD" and inj["target"]:
        field = inj["target"].split(";", 1)[1] if ";" in inj["target"] else inj["target"]
        name = field.split(":", 1)[0]
        if not any(f"Field {name}:" in code or f".{name}:" in code
                   for _n, _d, code in chosen):
            return f"нет обращения к полю {name}"
    return None


def built_range(version: str) -> str | None:
    """Диапазон `minecraft` из СОБРАННОГО jar версии: на что он реально едет."""
    libs = ROOT / "versions" / version / "build" / "libs"
    jars = [p for p in libs.glob("skyblockru-*.jar")
            if not p.name.endswith(("-sources.jar", "-dev.jar"))] if libs.exists() else []
    if not jars:
        return None
    newest = max(jars, key=lambda p: p.stat().st_mtime)
    try:
        import json
        with zipfile.ZipFile(newest) as z:
            meta = json.loads(z.read("fabric.mod.json"))
        return str((meta.get("depends") or {}).get("minecraft", "")) or None
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def sources_dir(version: str, active: str | None) -> Path:
    if version == active:
        return MIXIN_DIR
    return ROOT.joinpath("versions", version, "build", "generated",
                        "stonecutter", "main", "java", "ru", "skyblockru", "mixin")


def coverage_problems(javap: str, game_jar: Path, directory: Path,
                      gate: list[tuple[str, str, str]]) -> list[str]:
    """Что из миксинов папки уронит игру на этом jar игры (пусто — ничего)."""
    problems = []
    for src in sorted(directory.glob("*Mixin.java")):
        # Закомментированное в jar не попадает: снимаем и javadoc, и строчные
        # комментарии — в них бывают упоминания `@Inject`, и ветки Stonecutter.
        body = BLOCK_COMMENT.sub("", src.read_text(encoding="utf-8"))
        body = re.sub(r"(?m)^\s*//.*$", "", body)
        imports = {i.rsplit(".", 1)[-1]: i for i in IMPORT.findall(body)}
        match = TARGET_STR.search(body)
        cls = match.group(1) if match else None
        if not cls:
            match = TARGET_CLASS.search(body)
            cls = imports.get(match.group(1), match.group(1)) if match else None
        if not cls:
            continue
        # ⚠️ Миксин за привратником применяется, только если в этой версии есть
        # его метод — так решает MixinGate в рантайме. Там, где он выключен,
        # его цели искать незачем.
        rule = next(((c, m) for g, c, m in gate if g.split(".")[-1] == src.stem), None)
        if rule and not has_method(javap, game_jar, rule[0], rule[1]):
            continue
        members = class_members(javap, game_jar, cls)
        if members is None:
            problems.append(f"{src.stem}: нет класса {cls}")
            continue
        for inj in injectors(body):
            why = injector_problems(members, inj)
            if why:
                problems.append(f"{src.stem} @{inj['kind']}: {why}")
    return problems


def check_jar_coverage(javap: str, jars: list[tuple[str, Path]], active: str | None) -> int:
    """
    Каждый собранный jar — против КАЖДОЙ версии игры, на которую он рассчитан.

    ⚠️ ЗАЧЕМ (11.10). Jar под 26.x один на 26.1–26.2, а прежние проверки
    сверяли его только с игрой 26.2. 0.2.40 перехватывал надписи над сущностями
    в `extractNameTags(…FDD)V`, которого в 26.1.x нет вовсе, — и на 26.1.2
    (сборка SkyBlock Enhanced) игра падала на старте:
        could not find any targets matching 'extractNameTags(...)'
    Сторож при этом печатал «все цели на месте»: он смотрел не ту версию
    и только ИМЕНА методов.

    Здесь проверяется то, на чём Mixin реально падает: нашёлся ли хоть один
    метод из селекторов перехвата и есть ли внутри нужный вызов. Версии берутся
    из диапазона `minecraft` СОБРАННОГО jar, а не из списка сборок.
    """
    import pack  # ленивый импорт: разбор диапазона один на проект (pack.in_range)

    versions = [v for v, _ in declared_versions()]
    print("\n=== ПЕРЕХВАТЫ НА ВСЕХ ВЕРСИЯХ, КУДА ЕДЕТ JAR ===")
    print("    метод найден И вызов внутри есть — иначе Mixin роняет игру на старте")
    gate = gate_map()
    bad = 0
    for version in versions:
        directory = sources_dir(version, active)
        if not directory.exists():
            print(f"   {version:9} под неё не собирали — пропускаю")
            continue
        spec = built_range(version)
        games = [(g, j) for g, j in jars
                 if deobfuscated(j) and (pack.in_range(g, spec) if spec else g == version)]
        if not games:
            print(f"   {version:9} нет разобранного jar игры ни для одной версии"
                  f" из «{spec or version}»")
            continue
        for game, game_jar in games:
            problems = coverage_problems(javap, game_jar, directory, gate)
            label = f"сборка {version} на игре {game}"
            if problems:
                bad += 1
                print(f"   СЛОМАНО {label}: {len(problems)}")
                for row in problems[:6]:
                    print(f"      {row}")
            else:
                print(f"   {label:34} все перехваты найдут свою точку")
    return bad


def active_version() -> str | None:
    """Активная версия Stonecutter — из строки `stonecutter active "26.2"`."""
    control = ROOT / "stonecutter.gradle.kts"
    if not control.exists():
        return None
    found = re.search(r'stonecutter\s+active\s+"([^"]+)"',
                      control.read_text(encoding="utf-8"))
    return found.group(1) if found else None


def dump_private(javap: str, jar: Path, cls: str) -> str | None:
    """То же, что dump, но СО ВСЕМИ членами: теневые поля обычно private."""
    done = subprocess.run([javap, "-p", "-classpath", str(jar), cls],
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return done.stdout if done.returncode == 0 else None


def dump(javap: str, jar: Path, cls: str) -> str | None:
    done = subprocess.run([javap, "-classpath", str(jar), cls],
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return done.stdout if done.returncode == 0 else None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    needs = gate_map()
    if not needs:
        print("СЛОМАНО: не разобрал карту NEEDS из MixinGate.java")
        print(f"  файл: {GATE}")
        print("  если формат карты поменялся — поправь ENTRY, а не копируй список")
        return 1
    print(f"привратник требует метод у {len(needs)} миксинов:")
    for mixin, cls, method in needs:
        print(f"   {mixin.split('.')[-1]:10} -> {cls}#{method}")

    javap = find_java("javap")
    if not javap:
        print("\nСЛОМАНО: не нашёл javap — без него проверять нечем")
        return 1

    jars = game_jars()
    if not jars:
        print(f"\nСЛОМАНО: в кэше Loom нет ни одного jar игры ({LOOM})")
        return 1

    bad = 0
    checked = 0
    for version, jar in jars:
        applied = []
        print(f"\n=== Minecraft {version} ===")
        if not supported(version):
            print("   мод сюда не едет (версия снята) — пропускаю")
            continue
        if not deobfuscated(jar):
            print("   пропускаю: jar в кэше СЫРОЙ (обфусцирован) — по нему"
                  " замер не делается")
            continue
        checked += 1
        for mixin, cls, method in needs:
            state = has_method(javap, jar, cls, method)
            if state is None:
                print(f"   {mixin.split('.')[-1]:10} класса {cls} нет  -> skip")
                continue
            print(f"   {mixin.split('.')[-1]:10} {cls} {'ИМЕЕТ' if state else 'без'}"
                  f" {method}  -> {'APPLY' if state else 'skip'}")
            if state:
                applied.append(mixin.split(".")[-1])
        if len(applied) == 1:
            print(f"   ок: применится ровно один — {applied[0]}")
        elif not applied:
            bad += 1
            print("   СЛОМАНО: не применится НИ ОДИН — надписи над хотбаром"
                  " останутся английскими, и молча")
        else:
            bad += 1
            print(f"   СЛОМАНО: применятся СРАЗУ ДВА — {', '.join(applied)}."
                  " При defaultRequire: 1 игра не запустится вовсе")

    bad += check_all_targets(javap, jars)
    bad += check_every_version(javap, jars, active_version())
    bad += check_jar_coverage(javap, jars, active_version())
    bad += check_shadow(javap, jars, active_version())
    bad += check_runtime_names(active_version())

    print()
    if bad:
        print(f"СЛОМАНО: {bad} версий выбирают перехват неверно")
        return 1
    print(f"СЛОМАНО: 0 — на всех {checked} проверенных версиях выбирается"
          f" ровно один перехват (в кэше версий: {len(jars)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
