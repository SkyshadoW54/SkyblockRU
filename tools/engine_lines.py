"""
Прогнать СВОИ строки через настоящий `Translator` (стенд `engine_ab`, без игры).

    python tools/engine_lines.py lines.tsv [on|off]

Строки файла — `область<TAB>текст` (область: chat, item_lore, scoreboard…),
второй аргумент — режим full (по умолчанию off). Нужны собранные классы
`versions/26.2/build/classes` — после правки кода сперва `build_all.py`;
словари берутся из `src/main/resources` как есть, сборка для них не нужна.

⚠️ Заведён 12.12, потому что `status.lookup` повторяет движок не целиком и
в спорном месте ответил НАОБОРОТ: для «[Bazaar] Your Sell Offer for 64x Jungle
Log was filled!» отдал победу старой точной «{s} Sell Offer…» из `90`, а движок
перебирает {s}-записи правилом на месте их пакета, и `60` (priority 20) идёт
раньше. Где вопрос «что увидит игрок» — спрашивать движок, а не инструмент.
"""
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_ab as ab  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    lines = Path(sys.argv[1]).resolve()
    full = sys.argv[2] if len(sys.argv) > 2 else "off"
    if full not in ("on", "off"):
        print("режим — on или off")
        return 1
    cp = ab.classpath()
    if cp is None:
        print("нет classpath (классы игры не найдены)")
        return 1
    with tempfile.TemporaryDirectory(prefix="engine_lines_") as tmp:
        work = Path(tmp)
        if not ab.compile_runner(work, cp):
            return 1
        out = ab.run(work, cp, ab.CLASSES, "lookup", lines, full, "probe")
        if out is None:
            return 1
        print(out.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
